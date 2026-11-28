"""Bounded, read-only adapter for this project's empirical meta-league records.

Never imports training code, runs a game, or follows paths supplied by a protocol.
The equilibrium is scoped to the found decks and fixed judge, not the full game.
"""
from collections import Counter
from datetime import datetime, timezone
import hashlib
from itertools import combinations
import json
import math
from pathlib import Path
import re

from observer.cards import card_catalog

META_FORMAT = "lorcana-meta-league-protocol/1"
INKS = ("Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel")
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}\Z")
MAX_JSON = 8 * 1024 * 1024
MAX_ROWS = 10000
MAX_MATCHUPS = 2000
MAX_EVENTS = 1000
MAX_TAIL = 512 * 1024


def _now():
    return datetime.now(timezone.utc).isoformat()


def _obj(value):
    return value if isinstance(value, dict) else {}


def _number(value, minimum=None, maximum=None):
    if type(value) not in (int, float) or not math.isfinite(value):
        return None
    if minimum is not None and value < minimum or maximum is not None and value > maximum:
        return None
    return value


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _rows(value, limit=MAX_ROWS):
    return [r for r in value[:limit] if isinstance(r, dict)] if isinstance(value, list) else []


def _folder(root, folder):
    root = Path(root).resolve()
    base = root / "planner/runs"
    folder = Path(folder)
    if not folder.is_absolute() and len(folder.parts) == 1:
        folder = base / folder
    if (not RUN_ID.fullmatch(folder.name) or folder.name in {".", ".."}
            or folder.is_symlink() or not folder.is_dir()
            or folder.resolve().parent != base.resolve() or not base.resolve().is_relative_to(root)):
        raise ValueError("Meta run must be a confined direct child of planner/runs.")
    return root, folder.resolve()


def _file(folder, name, warnings):
    path = folder / name
    try:
        if not path.resolve().is_relative_to(folder) or path.is_symlink():
            warnings.append("Ignored unsafe meta path: " + name)
            return None
        return path if path.is_file() else None
    except (OSError, RuntimeError):
        warnings.append("Unable to resolve meta path: " + name)
        return None


def _read(folder, name, warnings, digests=None):
    path = _file(folder, name, warnings)
    if path is None:
        return {}
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_JSON + 1)
        if len(raw) > MAX_JSON:
            warnings.append("Ignored oversized meta file: " + name)
            return {}
        expected = _obj(digests).get(name)
        if expected and hashlib.sha256(raw).hexdigest() != expected:
            warnings.append("Ignored uncommitted or changed meta snapshot: " + name)
            return {}
        value = json.loads(raw, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, UnicodeError) as exc:
        warnings.append(f"Unreadable or partial meta {name}: {type(exc).__name__}")
        return {}


def _events(folder, warnings):
    path = _file(folder, "observer/events.jsonl", warnings)
    if path is None:
        return []
    try:
        with path.open("rb") as stream:
            stream.seek(0, 2)
            offset = max(0, stream.tell() - MAX_TAIL)
            stream.seek(offset)
            lines = stream.read(MAX_TAIL).splitlines()
        if offset:
            lines = lines[1:]
            warnings.append("Only the bounded meta event tail was read; history comes from committed state.")
        result, skipped = [], 0
        for line in lines[-MAX_EVENTS:]:
            try:
                row = json.loads(line, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
                if (not isinstance(row, dict) or row.get("schema") != "lorcana-discovery-event/1"
                        or row.get("phase") != "training" or not isinstance(row.get("data"), dict)
                        or not isinstance(row.get("event_id"), str) or not isinstance(row.get("at"), str)
                        or not isinstance(row.get("type"), str)):
                    raise ValueError("Unsupported meta event")
                result.append(row)
            except (ValueError, UnicodeError):
                skipped += 1
        if skipped:
            warnings.append(f"Skipped {skipped} malformed, partial or non-training meta events.")
        return result
    except OSError:
        warnings.append("Unable to read meta event tail.")
        return []


def _pair(inks):
    if (isinstance(inks, list) and len(inks) == 2 and all(isinstance(ink, str) and ink in INKS for ink in inks)
            and len(set(inks)) == 2):
        return "/".join(sorted(inks))
    return None


def _decks(root, state, raw, registry, warnings):
    definitions = card_catalog(root)
    committed = set(x for x in state.get("deck_ids", []) if isinstance(x, str)) if isinstance(state.get("deck_ids"), list) else None
    active = set(x for x in state.get("active", []) if isinstance(x, str)) if isinstance(state.get("active"), list) else set()
    extra = {r["id"]: r for r in _rows(registry.get("decks")) if isinstance(r.get("id"), str)}
    mix = _obj(state.get("mix"))
    values = _rows(raw.get("decks"))
    if not values:
        # Canonical observer registry is a presentation fallback, never an engine import.
        values = _rows(registry.get("decks"))
    if isinstance(raw.get("decks"), list) and len(raw["decks"]) > MAX_ROWS:
        warnings.append(f"Meta deck registry capped at {MAX_ROWS} rows.")
    result = []
    for row in values:
        did = row.get("id")
        if not isinstance(did, str) or committed is not None and did not in committed:
            continue
        public = extra.get(did, {})
        presented_names = {r.get("id"): r.get("name") for r in _rows(public.get("cards"), 1000)
                           if isinstance(r.get("id"), str) and isinstance(r.get("name"), str)}
        cards = []
        counts = row.get("counts")
        source = [{"id": c, "count": n} for c, n in counts.items()] if isinstance(counts, dict) else row.get("cards", [])
        for item in _rows(source, 1000):
            cid, count = item.get("id"), item.get("count", 1)
            if not isinstance(cid, str) or type(count) is not int or count < 1:
                warnings.append("Ignored malformed card count in meta deck " + did)
                continue
            name = item.get("name") or _obj(definitions.get(cid)).get("name") or presented_names.get(cid) or cid
            cards.append({"id": cid, "name": str(name), "count": count})
        meta = {k: row[k] for k in ("generation", "parent_ids", "description", "source", "operator", "score", "scores",
                                  "censored", "legality", "inks", "origin", "groups", "package_id", "diff",
                                  "pilot_id", "created_under_pilot", "assessment_pilot") if k in row}
        meta.update({k: public[k] for k in ("open_questions", "engine_notes", "created_under_pilot", "inkable_copies", "engine_limits") if k in public})
        weight = _number(mix.get(did), 0, 1)
        result.append({**meta, "id": did, "name": row.get("name", did), "cards": sorted(cards, key=lambda c: c["name"]),
                       "active": did in active, "status": "active" if did in active else "inactive",
                       "recorded_status": row.get("status"), "phase": "training",
                       "mix_weight": weight if weight is not None else 0, "equilibrium_weight": weight if weight is not None else 0,
                       "nursery_until": _obj(state.get("nursery")).get(did)})
    return result


def _matchups(raw, active, warnings, pilot_id="fixed judge"):
    cells, rows = {}, []
    if len(raw) > 50000:
        warnings.append("Meta matches capped at 50000 deck pairs.")
    for key, deals in list(raw.items())[:50000]:
        if not isinstance(key, str) or key.count("\t") != 1 or not isinstance(deals, dict):
            continue
        a, b = key.split("\t")
        if a == b:
            continue
        wins, games, count = 0, 0, 0
        for value in list(deals.values())[:MAX_ROWS]:
            if (not isinstance(value, list) or len(value) != 2
                    or type(value[0]) is not int or type(value[1]) is not int
                    or not 0 <= value[0] <= value[1] or value[1] < 1):
                continue
            wins += value[0]
            games += value[1]
            count += 1
        if not games:
            continue
        cells[(a, b)] = wins, games, count
        if a in active and b in active and len(rows) < MAX_MATCHUPS:
            rows.append({"deck_a": a, "deck_b": b, "wins": wins, "losses": games-wins,
                         "games": games, "scored_games": games, "deals": count, "score": wins/games,
                         "draws": None, "errors": None, "unfinished": None, "interval": None,
                         "phase": "training", "pilot_id": pilot_id,
                         "denominator": "Scored wins + losses from recorded deals; other outcome totals are not present here."})
    return cells, rows


def _score(did, mix, cells):
    total, coverage = 0.0, 0.0
    for other, weight in mix.items():
        if _number(weight, 0, 1) is None or weight <= 0:
            continue
        if other == did:
            score = 0.5
        elif (did, other) in cells:
            w, n, _ = cells[(did, other)]; score = w/n
        elif (other, did) in cells:
            w, n, _ = cells[(other, did)]; score = 1-w/n
        else:
            continue
        total += weight*score
        coverage += weight
    return (total/coverage if coverage else None), coverage


def _coverage(decks, state, cells, history):
    indexed = {d["id"]: d for d in decks}
    incident_games, trials, probes, protected = Counter(), Counter(), Counter(), Counter()
    for (a, b), (_, n, _) in cells.items():
        for pair in {_pair(_obj(indexed.get(d)).get("inks")) for d in (a, b)} - {None}:
            incident_games[pair] += n
    for d in decks:
        pair = _pair(d.get("inks"))
        if pair and d.get("package_id"):
            trials[pair] += 1
    for probe in _rows(state.get("probes")):
        if isinstance(probe.get("pair"), str):
            probes[probe["pair"]] += 1
    generation = max((r.get("generation", -1) for r in history if _count(r.get("generation")) is not None), default=None)
    for did, until in _obj(state.get("nursery")).items():
        if _count(until) is not None and generation is not None and until >= generation:
            if pair := _pair(_obj(indexed.get(did)).get("inks")):
                protected[pair] += 1
    latest = history[-1] if history else {}
    children = _obj(state.get("pair_children"))
    rows = []
    for inks in combinations(INKS, 2):
        key = "/".join(inks)
        rows.append({"inks": list(inks), "recorded": key in children or key in incident_games,
                     "proposed_decks": _count(children.get(key)), "protected_decks": protected[key],
                     "comparison_games": incident_games.get(key), "package_trials": trials[key],
                     "practice_trials": probes[key], "practice_games": None, "completed_practice_games": None,
                     "generations_assessed": sum(bool(_obj(g.get("allocation")).get(key)) for g in history),
                     "latest_score": _number(_obj(latest.get("pair_promise")).get(key), 0, 1), "interval": None,
                     "equilibrium_weight": _number(_obj(latest.get("mix_by_pair")).get(key), 0, 1)})
    return {"schema": "lorcana-pair-coverage/1", "generation": generation, "rows": rows,
            "comparison_games_meaning": "Scored games incident to this ink pair; a cross-pair game contributes to both rows."}


def meta_detail(root, folder, warnings=None):
    """Normalize a confined meta-league folder into the observer detail contract."""
    warnings = warnings if warnings is not None else []
    root, folder = _folder(root, folder)
    protocol = _read(folder, "protocol.json", warnings)
    if protocol.get("format") != META_FORMAT:
        raise ValueError("Unsupported meta-league protocol.")
    state = _read(folder, "state.json", warnings)
    judge_raw = _obj(protocol.get("judge"))
    judge = {k: judge_raw[k] for k in ("name", "kind", "why", "net", "checkpoint", "folder",
                                      "encoder", "redeal", "mulligan", "opening", "search", "sha256")
             if k in judge_raw}
    judge.update(id=judge_raw.get("name"), fixed=True)
    decks_raw = _read(folder, "decks-state.json", warnings, state.get("digests"))
    registry = _read(folder, "observer/decks.json", warnings)
    # If a declared committed deck snapshot fails its digest, do not fall back to
    # a potentially newer presentation snapshot and combine different generations.
    if not decks_raw and "decks-state.json" in _obj(state.get("digests")):
        registry = {}
    decks = _decks(root, state, decks_raw, registry, warnings)
    events = _events(folder, warnings)
    history = sorted(_rows(state.get("generations")), key=lambda r: r.get("generation", -1) if _count(r.get("generation")) is not None else -1)
    history = [{**r, "phase": "training"} for r in history if _count(r.get("generation")) is not None]
    meter = [{**r, "phase": "training"} for r in _rows(state.get("meter"))]
    probes = [{**r, "phase": "training"} for r in _rows(state.get("probes"))]
    active = {d["id"] for d in decks if d["active"]}
    matches = _read(folder, "matches.json", warnings, state.get("digests"))
    cells, matchups = _matchups(matches, active, warnings, judge.get("id") or "fixed judge")
    mix = {k: v for k, v in _obj(state.get("mix")).items() if _number(v, 0, 1) is not None}
    generation = max((g["generation"] for g in history), default=None)
    for d in decks:
        if d["active"]:
            score, coverage = _score(d["id"], mix, cells)
            d["current_meta_score"] = {"score": score, "coverage": coverage, "interval": None,
                                       "generation": generation, "pilot_id": _obj(protocol.get("judge")).get("name"),
                                       "derived": True, "what": "Against the current recorded empirical mix; read-only aggregation of scored matches."}
    decks.sort(key=lambda d: (-d["equilibrium_weight"], not d["active"], d["id"]))
    indexed = {d["id"]: d for d in decks}
    mix_rows = [{"deck_id": did, "weight": weight, "inks": indexed.get(did, {}).get("inks", [])}
                for did, weight in sorted(mix.items(), key=lambda x: -x[1])]
    complete = state.get("finished") is True
    last_generation = history[-1] if history else {}
    progress = {"generations_completed": generation, "generations_total": _obj(protocol.get("settings")).get("max_generations"),
                "games_completed": _count(state.get("games_total")), "candidate_decks": len(decks),
                "current_population": sorted(active), "population_size": len(active),
                "completion_recorded": complete, "rounds_completed": generation,
                "pilot_phases_completed": 0, "judge_fixed": True, "apprentice_probes": len(probes),
                "exploitability": _number(state.get("exploitability"), 0),
                "equilibrium_support": _count(last_generation.get("support")), "active_decks": len(active),
                "stop_reason": state.get("status"), "activity": None if complete else "Completion not recorded; process liveness is not inferred."}
    pool = _obj(protocol.get("pool"))
    scope = {k: pool[k] for k in ("usable_cards", "excluded_cards", "scope", "open_questions", "excluded") if k in pool}
    limitations = [x for x in protocol.get("limitations", []) if isinstance(x, str)] if isinstance(protocol.get("limitations"), list) else []
    limitations += ["Training-side empirical equilibrium of found decks under one fixed judge; no held-out improvement claim.",
                    "A deck's recorded score belongs to its recorded generation; current_meta_score is a separate read-only aggregation without a new confidence interval."]
    if pool.get("excluded_cards"):
        warnings.append(f"Restricted card pool: {pool.get('usable_cards', 'unknown')} usable, {pool['excluded_cards']} excluded; not full-Core discovery.")
    warnings.append("Meta-league standings and equilibrium weights are training-side, fixed-judge results, not tournament or full-meta proof.")
    mtimes = [p.stat().st_mtime for name in ("state.json", "protocol.json", "observer/events.jsonl") if (p := _file(folder, name, warnings))]
    run = {"id": folder.name, "name": protocol.get("name", folder.name), "kind": "meta_league",
           "purpose": protocol.get("purpose"), "experiment_scope": protocol.get("scope"),
           "status": "completed" if complete else "incomplete", "stop_reason": state.get("status"),
           "created": protocol.get("created"), "updated_at": datetime.fromtimestamp(max(mtimes), timezone.utc).isoformat() if mtimes else None,
           "deck_search": True, "phase": "training", "evaluation_only": False, "progress": progress,
           "engine_commit": _obj(protocol.get("build")).get("final_engine") or _obj(_obj(protocol.get("build")).get("engine")).get("commit"),
           "scope": scope, "verdict": None}
    training = [{**r, "round": r["generation"], "games_completed": r.get("games"), "pilot_id": _obj(protocol.get("judge")).get("name")} for r in history]
    return {"format": "lorcana-observer/1", "generated_at": _now(), "run": run,
            "curves": [], "champions": [], "training": training, "decks": decks, "events": events,
            "matchups": matchups, "packages": [], "discoveries": [], "handoff": None,
            "pair_coverage": _coverage(decks, state, cells, history),
            "meta": {"mix": mix_rows, "history": history, "meter": meter, "probes": probes,
                     "exploitability": _number(state.get("exploitability"), 0),
                     "judge": judge,
                     "phase": "training", "limitations": limitations, "scored_match_pairs": len(cells)},
            "capabilities": {"learning_curves": False, "training_metrics": bool(training), "champions": False,
                             "deck_compositions": bool(decks), "events": bool(events), "deck_evolution": bool(history),
                             "interaction_hypotheses": False, "interaction_tests": False, "rules_verification": False,
                             "matchups": bool(matchups), "combo_packages": False, "combo_trials": False,
                             "combo_sequences": False, "ink_pair_coverage": True, "equilibrium_meta": bool(mix)},
            "warnings": list(dict.fromkeys(warnings))}
