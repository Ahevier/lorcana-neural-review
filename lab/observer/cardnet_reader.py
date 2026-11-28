"""Read CardNet's saved progress without importing or controlling training.

Only small, named metadata files are read. Tests and final held-out positions
are never opened. Source presence is distinguished from demonstrated learning.
"""
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re

from observer.activity import activity_for

FORMAT = "lorcana-observer/1"
NAME = re.compile(r"cardnet-(?:boot|fresh|continue|compare|comparison|reader)[A-Za-z0-9_.-]*\Z")
GEN = re.compile(r"gen-(\d{3,6})\Z")
MAX_JSON = 8 * 1024 * 1024
MAX_TEXT = 128 * 1024
ARMS = [
    {"id": "tokens", "name": "Original reader", "reader": "tokens", "practice": False},
    {"id": "tokens-practice", "name": "Original reader + practice", "reader": "tokens", "practice": True},
    {"id": "parts", "name": "Shared meanings", "reader": "parts", "practice": False},
    {"id": "parts-practice", "name": "Shared meanings + practice", "reader": "parts", "practice": True},
]


def _obj(v):
    return v if isinstance(v, dict) else {}


def _number(v):
    return v if type(v) in (int, float) and math.isfinite(v) and v >= 0 else None


def _safe(root, relative):
    p = Path(root) / relative
    try:
        return p if not Path(root).is_symlink() and p.resolve().is_relative_to(Path(root).resolve()) and p.is_file() else None
    except (OSError, RuntimeError):
        return None


def _text(root, relative, warnings, tail=False):
    p = _safe(root, relative)
    if p is None:
        return ""
    try:
        with p.open("rb") as f:
            if tail:
                f.seek(0, 2)
                f.seek(max(0, f.tell() - MAX_TEXT))
            raw = f.read(MAX_TEXT + 1)
        if len(raw) > MAX_TEXT:
            warnings.append("CardNet text read capped: " + str(relative))
        return raw[:MAX_TEXT].decode("utf-8", errors="replace")
    except OSError:
        warnings.append("Unable to read CardNet metadata: " + str(relative))
        return ""


def _json(root, relative, warnings):
    p = _safe(root, relative)
    if p is None:
        return {}
    try:
        with p.open("rb") as f:
            raw = f.read(MAX_JSON + 1)
        if len(raw) > MAX_JSON:
            warnings.append("CardNet JSON read capped: " + str(relative))
            return {}
        return _obj(json.loads(raw, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x))))
    except (OSError, UnicodeError, ValueError):
        warnings.append("Unreadable or partial CardNet metadata: " + str(relative))
        return {}


def _stamp(root, relative):
    p = _safe(root, relative)
    return datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat() if p else None


def is_cardnet_run(folder):
    p = Path(folder)
    return bool(not p.is_symlink() and NAME.fullmatch(p.name) and _safe(p, "README.md"))


def _history(folder, warnings, first=1, last=512):
    rows = []
    for prefix in ("selfplay", "loop"):
        base = folder / prefix
        try:
            if base.is_symlink() or not base.resolve().is_relative_to(folder.resolve()) or not base.is_dir():
                continue
            children = sorted(base.iterdir(), key=lambda p: p.name)[:512]
        except OSError:
            continue
        for gen in children:
            m = GEN.fullmatch(gen.name)
            if gen.is_symlink() or not m or not first <= int(m[1]) <= last:
                continue
            relative = f"{prefix}/{gen.name}/" + ("summary.json" if prefix == "selfplay" else "selfplay/summary.json")
            d = _json(folder, relative, warnings)
            games = _number(d.get("completed"))
            if games is None:
                continue
            rows.append({"generation": int(m[1]), "games": games,
                         "recorded_at": _stamp(folder, relative),
                         "errors": _number(d.get("errors")),
                         "unfinished": _number(d.get("ply_limit")),
                         "games_per_hour": _number(d.get("games_per_hour")),
                         "decisions": _number(d.get("decisions_recorded"))})
    return sorted({r["generation"]: r for r in rows}.values(), key=lambda r: r["generation"])


def _coverage(root, folder, readme, docs, warnings):
    split = _json(folder, "split.json", warnings)
    counts = _obj(split.get("counts"))
    # The current split is public design metadata, never final test positions.
    if not split:
        split = _json(root, "worktrees/py-mechanisms/planner/cardnet_mech/split.json", warnings)
        counts = _obj(split.get("counts"))
    mech = _json(root, "worktrees/py-mechanisms/planner/cardnet_mech/mechanisms.json", warnings)
    cov = _obj(mech.get("coverage"))
    buildable = re.search(r"([\d,]+) combinations build, ([\d,]+) in at least 3 kinds", docs)
    exclusions = split.get("excluded_cards")
    return {
        "catalog_cards": _number(cov.get("cards")) or _number(_obj(mech.get("core_pool")).get("cards")),
        "abilities_with_fact_fraction": _number(cov.get("share")),
        "combinations": _number(counts.get("combinations")),
        "buildable_combinations": int(buildable[1].replace(",", "")) if buildable else None,
        "multi_kind_combinations": int(buildable[2].replace(",", "")) if buildable else None,
        "validation_combinations": _number(counts.get("validation")),
        "final_combinations": _number(counts.get("final")),
        "temporary_holdout_count": len(exclusions) if isinstance(exclusions, list) else None,
        "excluded_cards": [c for c in exclusions if isinstance(c, str)] if isinstance(exclusions, list) else [],
    }


def _prior(root, warnings):
    d = _json(root, "planner/runs/cardnet-fresh-20261123/result.json", warnings)
    rows = []
    for key, name in (("vs_champion_random_equal_sims", "T36 vs champion · equal search"),
                      ("vs_champion_equal_time", "T36 vs champion · equal time")):
        r = _obj(d.get(key))
        if _number(r.get("point")) is not None:
            rows.append({"name": name, "win_rate": r["point"], "interval": r.get("interval95"),
                         "games": r.get("finished_games"),
                         "note": "Earlier token-reader run; NOT ADOPTED because its information-use requirement was not met. This is not a result for the new reader."})
    return rows


def _comparison(folder, warnings):
    """Optional public telemetry, never infer scores from logs or test fixtures.

    observer/comparison.json: {format: lorcana-cardnet-comparison/1,
    status: queued|running|completed|paused, results: [{arm, generation,
    score, interval: [lo, hi] or null, games, phase, checkpoint?, opponent?}]}.
    Scores are fractions. Each row keeps its metric/phase; source paths are
    display text and are never followed.
    """
    d = _json(folder, "observer/comparison.json", warnings)
    if not d:
        return None
    if d.get("format") != "lorcana-cardnet-comparison/1":
        warnings.append("Unsupported CardNet comparison telemetry format")
        return None
    rows = []
    for r in d.get("results", [])[:1024] if isinstance(d.get("results"), list) else []:
        if not isinstance(r, dict) or r.get("arm") not in {a["id"] for a in ARMS}:
            continue
        score = _number(r.get("score"))
        generation, games = _number(r.get("generation")), _number(r.get("games"))
        if score is None or score > 1 or generation is None or games is None or r.get("phase") not in {
                "development", "training_gate", "held_out", "monitoring"}:
            warnings.append("Ignored malformed CardNet comparison result")
            continue
        ci = r.get("interval")
        if not (isinstance(ci, list) and len(ci) == 2 and all(_number(v) is not None and v <= 1 for v in ci)
                and ci[0] <= ci[1]):
            ci = None
        row = {"arm": r["arm"], "generation": generation, "score": score, "win_rate": score,
               "interval": ci, "games": games, "phase": r["phase"]}
        row.update({k: str(r[k])[:1000] for k in ("checkpoint", "opponent", "metric", "source") if isinstance(r.get(k), str)})
        rows.append(row)
    return {"status": d.get("status") if d.get("status") in {"queued", "running", "completed", "paused"} else "unknown",
            "arms": ARMS, "results": rows}


def cardnet_detail(root, folder, warnings, snapshot=None):
    root, folder = Path(root).resolve(), Path(folder)
    if not is_cardnet_run(folder) or folder.resolve().parent != root / "planner/runs":
        raise ValueError("Unsupported or unsafe CardNet run")
    readme = _text(folder, "README.md", warnings)
    docs_path = "worktrees/planner-cards/docs/CARDNET.md"
    docs = _text(root, docs_path, warnings)
    chain = _text(folder, "chain.log", warnings, tail=True)
    messages = [s.strip() for s in chain.splitlines() if s.strip()]
    last_message = messages[-1] if messages else None
    result = _json(folder, "result.json", warnings)
    process = activity_for(folder, snapshot)
    boot = folder.name.startswith("cardnet-boot")
    historical = folder.name.startswith(("cardnet-fresh", "cardnet-continue"))
    histories = _history(folder, warnings, last=16 if folder.name.startswith("cardnet-fresh") else 512)
    if folder.name.startswith("cardnet-continue") and not histories:
        # T37 explicitly continued T36's loop in its original directory.
        continued = root / "planner/runs/cardnet-fresh-20261123"
        if is_cardnet_run(continued):
            histories = _history(continued, warnings, first=17, last=40)
    plan_games = re.search(r"([\d,]+) (?:in all|games in all|games, roughly)", readme)
    planned_games = int(plan_games[1].replace(",", "")) if plan_games else None
    plan_gens = re.search(r"--gens\s+(\d+)", readme)
    generations_planned = int(plan_gens[1]) if plan_gens else None
    if boot and planned_games is None:
        m = re.search(r"([\d,]+) games", readme)
        planned_games = int(m[1].replace(",", "")) if m else None
    total = sum(r["games"] for r in histories)
    if not histories and _number(result.get("games")) is not None:
        total = result["games"]
    errors = sum(r["errors"] or 0 for r in histories) if histories else _number(result.get("errors"))
    complete = result.get("state") in ("complete", "completed") or result.get("status") in ("complete", "completed")
    if boot and planned_games and total >= planned_games and result:
        complete = True
    stopped = bool(last_message and re.search(
        r"\bstopped\b|\bpaused\b|being corrected|fatal error|(?:run|generation|re-encode) failed|ended with status [1-9]",
        last_message, re.I))
    waiting = bool(last_message and re.search(r"waiting.*(?:AC|power)|on battery", last_message, re.I))
    if historical:
        stage = "previous_run"
        stage_title = "Earlier CardNet learning run"
        explanation = "These are earlier token-reader results. The shared-meaning reader comparison is a separate experiment."
    elif boot:
        stage = "bootstrap" if total or process["state"] == "running" or complete else "preparing"
        stage_title = "Starting data collected" if complete else "Collecting shared starting games" if stage == "bootstrap" else "Preparing shared starting games"
        explanation = "The existing champion plays generated decks to give all four comparison versions the same starting data. These games do not evolve decks or demonstrate learning by the new reader."
    else:
        stage, stage_title = "comparison", "Comparing readers and practice"
        explanation = "Four versions separate the effect of shared card meanings from the effect of generated combo practice. Deck evolution is a later stage."
    status = "completed" if complete else "paused" if stopped and process["state"] != "running" else "waiting" if waiting and process["state"] != "running" else "incomplete"
    stages = [
        {"id": "build", "title": "Build the learning tools", "status": "available" if docs else "unknown", "description": "Reader, mechanism map, legal combo positions and teacher. Source presence is not proof of learning."},
        {"id": "bootstrap", "title": "Collect shared starting games", "status": "completed" if boot and complete else status if boot else "not_recorded", "description": "Champion-generated training data shared by all four versions; decks do not evolve."},
        {"id": "comparison", "title": "Measure actual learning", "status": "incomplete" if stage == "comparison" else "not_started", "description": "Original/shared-meaning reader, each with and without practice. Fresh games and development transfer tests measure learning."},
        {"id": "discovery", "title": "Evolve full-Core decks", "status": "not_started", "description": "Restore temporary holdouts, then use a usable pilot to evolve decks across all 15 ink pairs. No new decklists from this phase are recorded here yet."},
    ]
    build_specs = [
        ("Shared card reader", "worktrees/planner-cards/crates/planner/src/cardnet/parts.rs"),
        ("Mechanism map and held-out split", "worktrees/py-mechanisms/planner/combo_split.py"),
        ("Legal combo positions", "worktrees/planner-cards/crates/planner/src/scenarios/combos.rs"),
        ("Teacher and practice records", "worktrees/planner-cards/crates/planner/src/teacher.rs"),
    ]
    build = [{"name": name, "status": "available" if _safe(root, path) else "not_recorded",
              "note": "Implementation source is present. Test-pass counts and learning are separate evidence." if _safe(root, path) else "Implementation evidence is not available to this observer."} for name, path in build_specs]
    coverage = _coverage(root, folder, readme, docs, warnings)
    sources = [{"label": "Run plan", "path": str(folder / "README.md")},
               {"label": "Recorded run status", "path": str(folder / "chain.log")},
               {"label": "CardNet design and comparison contract", "path": str(root / docs_path)}]
    comparison = {"status": "not_started" if boot else "historical" if historical else "incomplete", "arms": ARMS, "results": []}
    if not boot and not historical:
        comparison = _comparison(folder, warnings) or comparison
        stages[2]["status"] = comparison["status"]
        if comparison["status"] in {"completed", "paused"}:
            status = comparison["status"]
    cardnet = {"stage": stage, "stage_title": stage_title, "explanation": explanation, "stages": stages,
               "bootstrap": {"planned_games": planned_games, "completed_games": total, "generations_done": len(histories),
                             "generations_planned": generations_planned, "errors": errors, "history": histories,
                             "last_message": last_message},
               "comparison": comparison,
               "coverage": coverage, "build": build, "prior_results": _prior(root, warnings), "sources": sources,
               "notes": ["Recognising at least one mapped fact in an ability is not complete card understanding.",
                         "Transfer tests are screened by champion deep search. Candidate networks do not select the test set; the reference pilot is still fallible.",
                         "Temporary holdout cards belong to this comparison only. The planned discovery phase restores the full eligible Core pool.",
                         "Live process evidence is separate from file timestamps. Missing metrics remain unrecorded."]}
    stamps = [_stamp(folder, f) for f in ("README.md", "chain.log", "result.json", "observer/comparison.json")]
    stamps.extend(row.get("recorded_at") for row in histories)
    run = {"id": folder.name, "name": stage_title, "kind": "cardnet", "status": status,
           "phase": "training", "evaluation_only": False, "deck_search": False,
           "purpose": explanation, "experiment_scope": "CardNet learning-to-discovery pipeline",
           "updated_at": max((s for s in stamps if s), default=None), "created": None,
           "process": process, "scope": {"temporary_holdouts": coverage["temporary_holdout_count"]},
           "progress": {"games_completed": total, "games_planned": planned_games}, "verdict": result.get("decision")}
    detail = {"format": FORMAT, "generated_at": datetime.now(timezone.utc).isoformat(), "run": run,
              "cardnet": cardnet, "capabilities": {"deck_evolution": False, "deck_search": False, "cardnet": True},
              "warnings": warnings}
    detail.update({key: [] for key in ("curves", "training", "champions", "decks", "packages", "events", "discoveries", "matchups")})
    return detail
