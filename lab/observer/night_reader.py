"""Read-only composition of the recorded overnight pilot/deck campaign.

Scripts and README files are read as data, never executed. Referenced network
paths are display metadata only. Missing later blocks remain queued.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from observer.activity import activity_for, process_snapshot
from observer.az_reader import az_detail, is_az_run
from observer.meta_reader import meta_detail

FORMAT = "lorcana-observer/1"
NIGHT = re.compile(r"night-([0-9]{8})\Z")
MAX_JSON = 512 * 1024
MAX_TEXT = 64 * 1024


def _obj(value):
    return value if isinstance(value, dict) else {}


def _scalar(value):
    for _ in range(2):
        if isinstance(value, list) and len(value) == 1:
            value = value[0]
    return value


def _safe(folder, relative):
    path = folder / relative
    try:
        return path if not folder.is_symlink() and path.resolve().is_relative_to(folder.resolve()) and path.is_file() else None
    except (OSError, RuntimeError):
        return None


def _text(folder, relative, warnings, tail=False):
    path = _safe(folder, relative)
    if path is None:
        return ""
    try:
        with path.open("rb") as stream:
            if tail:
                stream.seek(0, 2)
                stream.seek(max(0, stream.tell() - MAX_TEXT))
            raw = stream.read(MAX_TEXT + (not tail))
        if len(raw) > MAX_TEXT:
            warnings.append(f"Night metadata capped: {relative}")
        return raw[:MAX_TEXT].decode("utf-8", errors="replace")
    except OSError:
        warnings.append(f"Unable to read night metadata: {relative}")
        return ""


def _json(folder, relative, warnings):
    path = _safe(folder, relative)
    if path is None:
        return {}
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_JSON + 1)
        if len(raw) > MAX_JSON:
            raise ValueError("oversized")
        value = json.loads(raw, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
        if not isinstance(value, dict):
            raise ValueError("not an object")
        return value
    except (OSError, ValueError, UnicodeError):
        warnings.append(f"Unreadable, oversized or partial night metadata: {relative}")
        return {}


def _stamp(folder, relative):
    path = _safe(folder, relative)
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat() if path else None
    except OSError:
        return None


def is_night_run(folder):
    folder = Path(folder)
    if folder.is_symlink() or not folder.is_dir() or not NIGHT.fullmatch(folder.name):
        return False
    try:
        datetime.strptime(NIGHT.fullmatch(folder.name)[1], "%Y%m%d")
    except ValueError:
        return False
    readme = _text(folder, "README.md", [])
    script = _text(folder, "night.sh", [])
    return "Block A" in readme and "Block B" in readme and "league-az-" in script


def _folder(root, run_id):
    root = Path(root).resolve()
    base = (root / "planner" / "runs").resolve()
    if not base.is_relative_to(root) or not isinstance(run_id, str) or not NIGHT.fullmatch(run_id):
        raise ValueError("Expected a confined night-YYYYMMDD campaign.")
    folder = base / run_id
    if folder.is_symlink() or folder.resolve().parent != base or not is_night_run(folder):
        raise ValueError("Unsupported or unsafe night campaign.")
    return root, base, folder


def _child(root, base, run_id, kind, warnings):
    folder = base / run_id
    if not folder.exists():
        return None
    if folder.is_symlink() or folder.resolve().parent != base:
        warnings.append(f"Ignored unsafe night child: {run_id}")
        return None
    try:
        if kind == "pilot":
            if not is_az_run(folder):
                return None
            return az_detail(root, folder)
        return meta_detail(root, folder)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        warnings.append(f"Child outputs not ready: {run_id} ({type(exc).__name__})")
        return None


def _tag(rows, run_id):
    return [{**row, "source_run_id": run_id} for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _champion(folder, pilot_id, az, warnings):
    record = _json(folder, "champion.json", warnings)
    initial = _obj(az.get("config")).get("init")
    if isinstance(record.get("name"), str) and isinstance(record.get("net"), str):
        tests = record.get("progress_tests", [])
        tests = tests if isinstance(tests, list) else []
        promoted = any(isinstance(test, dict) and test.get("verdict") == "STRONGER" for test in tests)
        promotions = az.get("promotions", [])
        promotions = promotions if isinstance(promotions, list) else []
        promoted |= any(isinstance(test, dict) and test.get("promoted") is True
                        for test in promotions)
        starting = record["net"] == initial or not promoted
        return {**record, "source_run_id": pilot_id, "source": "champion.json",
                "confirmation": "starting" if starting else "progress_test", "confirmed": True}
    if not isinstance(initial, str) or not initial:
        return None
    return {"name": Path(initial).stem,
            "net": initial, "source_run_id": pilot_id, "source": "README.md / loop/loop.json",
            "confirmation": "starting", "confirmed": True,
            "note": "Starting champion; no successful campaign promotion has been recorded."}


def _candidate(az, pilot_id, champion):
    history = az.get("history", [])
    completed = [r.get("generation") for r in history if isinstance(r, dict) and type(r.get("generation")) is int]
    if not completed:
        return None
    number = max(completed)
    name = f"v3-net-{number:03d}"
    net_tail = f"loop/nets/net-{number:03d}.json"
    recorded_net = _obj(champion).get("net")
    confirmed = isinstance(recorded_net, str) and recorded_net.endswith("/" + net_tail)
    return {"name": name, "generation": number, "source_run_id": pilot_id,
            "source": net_tail, "confirmed": confirmed,
            "note": "Latest trained weights; a completed generation alone is not a promotion."}


def _activity(folder, snapshot):
    return activity_for(folder, snapshot)


def _stage(stage_id, label, run_id, detail, activity, description, option_kind=None):
    run = _obj(_obj(detail).get("run"))
    return {"id": stage_id, "label": label, "run_id": run_id,
            "status": run.get("status", "queued"), "activity": activity,
            "progress": run.get("progress", {}),
            "stop_reason": run.get("stop_reason") if run.get("status") == "completed" else None,
            "description": description, "option_kind": option_kind}


def read_night(root, run_id, snapshot=None):
    root, base, folder = _folder(root, run_id)
    warnings = []
    suffix = NIGHT.fullmatch(run_id)[1]
    pilot_id = "az-v3-" + suffix
    league_ids = ["league-az-" + suffix, "league-az-" + suffix + "-rep"]
    log = _text(folder, "night.log", warnings, tail=True)
    readme = _text(folder, "README.md", warnings)
    done = bool(re.search(r"(?:^|\n)\d\d:\d\d:\d\d night: done(?:\n|$)", log))
    deadline_clock = re.search(r"before (\d\d:\d\d)", readme)
    clock = deadline_clock[1] if deadline_clock else "08:45"
    day = datetime.strptime(suffix, "%Y%m%d").date().isoformat()
    deadline = f"{day}T{clock}:00-05:00"
    pilot = _child(root, base, pilot_id, "pilot", warnings)
    leagues = {rid: value for rid in league_ids if (value := _child(root, base, rid, "league", warnings))}
    snapshot = process_snapshot() if snapshot is None else snapshot
    coordinator = _activity(folder, snapshot)
    activities = {rid: _activity(base / rid, snapshot) for rid in [pilot_id] + list(leagues)}
    az = _obj(_obj(pilot).get("az"))
    champion = _champion(base / pilot_id, pilot_id, az, warnings)
    latest = _candidate(az, pilot_id, champion)
    tests = _tag(az.get("progress_tests", []), pilot_id)
    # Block C's pilot challenge is written beside the coordinator, not the AZ tests.
    for path in sorted(folder.glob("P3-*.result.json"))[:8]:
        result = _json(folder, path.name, warnings)
        if result:
            point = _scalar(result.get("point"))
            interval = _scalar(result.get("interval95"))
            if type(point) not in (int, float) or not 0 <= point <= 1:
                warnings.append(f"Ignored malformed block C challenge score: {path.name}")
                continue
            if not isinstance(interval, list) or len(interval) != 2 or any(type(v) not in (int, float) for v in interval) or not 0 <= interval[0] <= interval[1] <= 1:
                interval = None
            tests.append({"id": path.stem, "candidate_checkpoint": "v3-net-024", "checkpoint": "v3-net-024",
                          "opponent": str(result.get("match", "")).split("__vs__")[-1],
                          "generation": 24, "round": 24, "score": point, "bootstrap": interval, "interval": interval,
                          "games": result.get("finished_games"), "verdict": result.get("verdict"),
                          "summary": result.get("summary"), "validity": result.get("validity"),
                          "phase": "training_gate", "selection_used": True, "measurement_kind": "promotion",
                          "source": path.name, "source_run_id": run_id})
    third = _json(folder, "seg3-champion.json", warnings)
    if isinstance(third.get("name"), str) and isinstance(third.get("net"), str):
        champion = {**third, "source_run_id": run_id, "source": "seg3-champion.json",
                    "confirmation": "progress_test" if third.get("verdict") == "STRONGER"
                        else _obj(champion).get("confirmation", "starting"), "confirmed": True}
        latest = _candidate(az, pilot_id, champion)
    stops = []
    a_reason = _obj(_json(base / pilot_id, "champion.json", warnings)).get("stopped_because")
    A = _stage("A", "Improve the pilot", pilot_id, pilot, activities[pilot_id],
               "Eight-generation segments, then a champion challenge; at most two segments and no new segment after 02:30.")
    if "block A done:" in log or leagues or done:
        A.update(status="completed", stop_reason=a_reason or "Coordinator recorded block A done.")
    if a_reason:
        A["stop_reason"] = a_reason
        if not ("block A done:" in log or leagues or done):
            # run.sh records its champion before its reporting-only V4 check.
            # That file ends training, not necessarily the complete pilot block.
            A["status"] = "incomplete"
        stops.append({"stage": "A", "reason": a_reason, "source": pilot_id + "/champion.json"})
    elif "block A stopped without champion.json" in log:
        A.update(status="failed", stop_reason="Coordinator recorded block A stopped without champion.json.")
        stops.append({"stage": "A", "reason": A["stop_reason"], "source": "night.log"})
    B = _stage("B", "Evolve decks", league_ids[0], leagues.get(league_ids[0]),
               activities.get(league_ids[0], {"state": "unknown"}),
               "Fixed-judge deck league; check the declared plateau rule after generation 15 and stop by the campaign clock.")
    if league_ids[0] not in leagues and f"league {league_ids[0]}:" in log:
        B["status"] = "failed" if f"league {league_ids[0]}: init failed" in log else "incomplete"
    C = _stage("C", "Use remaining time", None, None, {"state": "unknown"},
               "Only with at least 75 minutes left: another pilot segment if A did not plateau, otherwise a replicate league.",
               "conditional")
    if "block C: pilot segment 3" in log:
        C.update(run_id=pilot_id, option_kind="pilot", status="completed" if third else "incomplete",
                 activity=activities[pilot_id], progress=_obj(_obj(pilot).get("run")).get("progress", {}))
    elif "block C: a replicate league" in log or league_ids[1] in leagues:
        C = _stage("C", "Replicate the deck league", league_ids[1], leagues.get(league_ids[1]),
                   activities.get(league_ids[1], {"state": "unknown"}), C["description"], "replicate_league")
    elif "block C: not started" in log:
        C.update(status="skipped", stop_reason=next((line.strip() for line in reversed(log.splitlines())
                                                     if "block C: not started" in line), None))
    if "block C: seg3.sh failed" in log:
        C.update(status="failed", stop_reason="Coordinator recorded the additional pilot segment failed.")
    stages = [A, B, C]
    for stage in stages:
        rid = stage["run_id"]
        if rid in leagues:
            plateau = _json(base / rid, "plateau.json", warnings)
            reason = plateau.get("reason") or stage.get("stop_reason")
            if reason:
                stage["stop_reason"] = reason
                stops.append({"stage": stage["id"], "reason": reason, "source": rid + "/state.json or plateau.json"})
        if rid:
            exits = re.findall(r"league " + re.escape(rid) + r" ended \(exit ([0-9]+)\)", log)
            if exits and int(exits[-1]) != 0:
                stage.update(status="failed", stop_reason=f"Coordinator recorded league exit {exits[-1]}.")
                stops.append({"stage": stage["id"], "reason": stage["stop_reason"], "source": "night.log"})
        if stage.get("stop_reason") and stage["id"] == "C":
            stops.append({"stage": "C", "reason": stage["stop_reason"], "source": "night.log"})
    active = next((s["id"] for s in reversed(stages) if s["status"] not in {"queued", "completed", "skipped", "failed"}
                   and s["activity"].get("state") == "running"), None)
    primary_id = next((rid for rid in reversed(league_ids) if rid in leagues), None)
    primary = leagues.get(primary_id, {})
    evidence = []
    def fact(kind, title, detail, phase, source, source_run_id):
        evidence.append({"kind": kind, "title": title, "detail": detail, "phase": phase,
                         "source": source, "source_run_id": source_run_id})
    history = az.get("history", [])
    if history:
        fact("training", f"{len(history)} pilot generations recorded",
             "Self-play training updated candidate weights; completed training alone does not establish stronger play.",
             "training", "loop/gens.jsonl", pilot_id)
    for test in tests[-12:]:
        fact("champion_challenge", f"{test.get('candidate_checkpoint', test.get('checkpoint', 'Candidate'))}: {test.get('verdict', 'result recorded')}",
             test.get("summary") or f"Score {test.get('score')} against {test.get('opponent')}; interpret its interval and validity together.",
             test.get("phase", "training_gate"), test.get("source", "tests/"), test.get("source_run_id", pilot_id))
    if not tests:
        fact("pending", "No champion challenge result recorded yet",
             "The imported starting champion remains in force; latest weights are candidates.",
             "training_gate", "tests/", pilot_id)
    for rid, detail in leagues.items():
        progress = detail["run"].get("progress", {})
        fact("deck_evolution", f"{progress.get('active_decks', 0)} active decks in {rid}",
             "Standings are training-side empirical results under this league's fixed judge; equilibrium weight is not a win rate or tournament share.",
             "training", "state.json", rid)
    if not leagues:
        fact("pending", "Deck evolution has not produced league outputs yet",
             "Queued stages and generated self-play samples are not strongest-deck discoveries.",
             "training", "night.log", run_id)
    fact("limit", "No new combo is certified by this dashboard",
         "No behavioral strategy or synergy is inferred from losses, deck frequency or scores alone; explicit interaction tests and rules verification are required.",
         "reporting", "README.md", run_id)
    running = [row for row in list(activities.values()) + [coordinator] if row.get("state") == "running"]
    activity = {"state": "running" if running else "not_running" if done and snapshot.get("available") else "unknown",
                "verified_at": snapshot.get("verified_at"), "method": "child_process_snapshot"}
    if running:
        activity.update(cpu_percent=round(sum(r.get("cpu_percent", 0) for r in running), 1),
                        process_count=sum(r.get("process_count", 0) for r in running))
    stamps = [s for s in [_stamp(folder, name) for name in ("README.md", "night.log", "seg3-champion.json")] if s]
    if stamp := _stamp(base / pilot_id, "champion.json"):
        stamps.append(stamp)
    stamps += [d["run"]["updated_at"] for d in [pilot] + list(leagues.values()) if d and d["run"].get("updated_at")]
    headline = "Night campaign completed" if done else (next((s["label"] for s in stages if s["id"] == active), "Night campaign: recorded progress"))
    summary = "; ".join(f"{s['id']}: {s['status']}" for s in stages)
    run = {"id": run_id, "name": "Overnight pilot and deck discovery", "kind": "night",
           "status": "completed" if done else "incomplete", "created": _stamp(folder, "README.md"),
           "updated_at": max(stamps, default=None), "deck_search": bool(leagues), "phase": "training",
           "evaluation_only": False, "activity": activity, "process": activity,
           "progress": {"stages_completed": sum(s["status"] in {"completed", "skipped"} for s in stages),
                        "stages_total": 3, "active_stage": active, "completion_recorded": done,
                        "games_completed": sum(_obj(d["run"].get("progress")).get("games_completed", 0) or 0
                                               for d in [pilot] + list(leagues.values()) if d),
                        "child_run_ids": [pilot_id] + list(leagues)},
           "scope": {**_obj(_obj(primary.get("run")).get("scope") or _obj(_obj(pilot).get("run")).get("scope")),
                     "meta_claim": False}, "verdict": None}
    curves = _tag(_obj(pilot).get("curves", []), pilot_id)
    training = _tag(_obj(pilot).get("training", []), pilot_id)
    for rid, detail in leagues.items():
        training += _tag(detail.get("training", []), rid)
    champions = _tag(_obj(pilot).get("champions", []), pilot_id)
    capabilities = {**_obj(_obj(pilot).get("capabilities")), **_obj(primary.get("capabilities")),
                    "night_campaign": True, "learning_curves": bool(curves), "training_metrics": bool(training),
                    "champions": bool(champions) or _obj(champion).get("confirmation") == "progress_test"}
    for detail in [pilot] + list(leagues.values()):
        if detail:
            warnings.extend(detail.get("warnings", []))
    warnings.append("Recorded files show progress, not process liveness. Strength tests, monitoring and training-side deck standings have different scopes.")
    night = {"pilot_run_id": pilot_id, "league_run_ids": league_ids, "active_stage": active,
             "stages": stages, "confirmed_champion": champion, "latest_candidate": latest,
             "progress_tests": tests, "learning_evidence": evidence, "stop_reasons": stops,
             "deadline": deadline, "headline": headline, "summary": summary,
             "coordinator_activity": coordinator,
             "links": [{"label": "Pilot loop", "run_id": pilot_id}] +
                      [{"label": "Deck league" if i == 0 else "Replicate league", "run_id": rid} for i, rid in enumerate(league_ids)],
             "leagues": [{"run_id": rid, "run": detail["run"], "meta": detail.get("meta", {})} for rid, detail in leagues.items()]}
    return {"format": FORMAT, "generated_at": datetime.now(timezone.utc).isoformat(), "run": run, "night": night,
            "az": az, "meta": primary.get("meta"), "pair_coverage": primary.get("pair_coverage"),
            "curves": curves, "training": training, "champions": champions,
            "decks": _tag(primary.get("decks", []), primary_id), "events": _tag(primary.get("events", []), primary_id),
            "matchups": _tag(primary.get("matchups", []), primary_id), "discoveries": [], "packages": [],
            "capabilities": capabilities, "warnings": list(dict.fromkeys(warnings))}


def discover(root, snapshot=None):
    root = Path(root).resolve()
    base = root / "planner" / "runs"
    if not base.is_dir() or not base.resolve().is_relative_to(root):
        return []
    return [read_night(root, path.name, snapshot)["run"] for path in sorted(base.glob("night-*"))[:32]
            if is_night_run(path)]
