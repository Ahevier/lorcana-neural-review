"""Bounded, standard-library-only readers; never import or invoke experiment code.

``root`` is the lab directory. Only direct children of planner/runs are runs.
Referenced model, deck-source, evaluation and game-record paths are never followed.
File timestamps describe recorded activity, not whether a process is alive.
"""
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
import json
import math
from itertools import combinations
from pathlib import Path
import re
from observer.activity import activity_for, process_snapshot
from observer.az_reader import is_az_run, az_detail
from observer.cardnet_reader import is_cardnet_run, cardnet_detail
from observer.air_eval_reader import is_air_eval_run, air_eval_detail

FORMAT = "lorcana-observer/1"
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}\Z")
LEARNING = {"lorcana-rust-learning-protocol/1", "rust-learning-protocol/1", "lorcana-fixed-meta-repair-protocol/1"}
ROUNDROBIN = {"lorcana-rust-roundrobin/1", "rust-roundrobin/1"}
DISCOVERY = {"lorcana-rust-discovery-protocol/1"}
META = {"lorcana-meta-league-protocol/1"}
EVENT_TYPES = {"deck_created", "deck_comparison_completed", "generation_completed",
               "checkpoint_created", "interaction_nominated", "interaction_tested",
               "rules_verified", "run_started", "run_finished", "warning",
               "package_proposed", "package_practice_completed", "package_assessed",
               "package_sequence_observed"}
PACKAGE_EVENTS = {"package_proposed", "package_practice_completed", "package_assessed",
                  "package_sequence_observed"}
MAX_JSON = 8 * 1024 * 1024
MAX_TAIL = 512 * 1024
MAX_ROWS = 10000
INKS = ("Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel")
PILOT_LOG_TAIL = 8192
PILOT_GAMES = re.compile(r"([0-9][0-9,]*)/([0-9][0-9,]*)\s+games(?:\s*\[([0-9][0-9,.]*)\s+games/hour\])?")


def _now():
    return datetime.now(timezone.utc).isoformat()


def _object(value):
    return value if isinstance(value, dict) else {}


def _base(root):
    root = Path(root).resolve()
    runs = (root / "planner" / "runs").resolve()
    if not runs.is_relative_to(root):
        raise ValueError("Run directory escapes the project root.")
    return root, runs


def _run_dir(root, run_id):
    if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id) or run_id in {".", ".."}:
        raise ValueError("Invalid run id: expected one direct child name.")
    root, base = _base(root)
    p = base / run_id
    if p.is_symlink() or not p.resolve().is_relative_to(base):
        raise ValueError("Run path must be a confined direct directory, not a symlink.")
    if not p.is_dir():
        raise FileNotFoundError(run_id)
    return root, p


def _file(folder, relative, warnings):
    p = folder / relative
    try:
        safe = p.resolve().is_relative_to(folder.resolve())
    except (OSError, RuntimeError):
        safe = False
    if not safe:
        warnings.append(f"Ignored unsafe path: {relative}")
        return None
    return p if p.is_file() else None


def _read(folder, relative, warnings, limit=MAX_JSON):
    p = _file(folder, relative, warnings)
    if p is None:
        return None
    try:
        with p.open("rb") as fh:
            raw = fh.read(limit + 1)
        if len(raw) > limit:
            warnings.append(f"Ignored oversized file: {relative}")
            return None
        return json.loads(raw, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    except (OSError, ValueError, UnicodeError) as exc:
        warnings.append(f"Unreadable or partial {relative}: {type(exc).__name__}")
        return None


def _tail(folder, relative, warnings, count=1000, schema=None):
    p = _file(folder, relative, warnings)
    if p is None:
        return []
    try:
        with p.open("rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            offset = max(0, size - MAX_TAIL)
            fh.seek(offset)
            raw = fh.read(MAX_TAIL)
        lines = raw.splitlines()
        if offset:
            lines = lines[1:]  # The first byte may be in the middle of a line.
        rows, bad = [], 0
        for line in lines[-count:]:
            try:
                row = json.loads(line, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
                if not isinstance(row, dict):
                    raise ValueError("not object")
                if schema and (row.get("schema") != schema or row.get("phase") not in {"training", "held_out"}
                               or not isinstance(row.get("data"), dict) or not row.get("event_id")
                               or not row.get("at") or not isinstance(row.get("type"), str)):
                    raise ValueError("event schema")
                rows.append(row)
            except (ValueError, UnicodeError):
                bad += 1
        if bad:
            warnings.append(f"Skipped {bad} malformed or partial lines in {relative}.")
        if offset:
            warnings.append(f"Only the bounded tail of {relative} was read.")
        return rows
    except OSError as exc:
        warnings.append(f"Unable to read {relative}: {type(exc).__name__}")
        return []


def _rows(value, phase, warnings, label):
    if value is None:
        return []
    if not isinstance(value, list):
        warnings.append(f"Ignored malformed {label}: expected an array.")
        return []
    if len(value) > MAX_ROWS:
        warnings.append(f"{label} capped at {MAX_ROWS} rows.")
    return [{**r, "phase": r.get("phase", phase)} for r in value[:MAX_ROWS] if isinstance(r, dict)]


def _protocol(folder, warnings):
    for name in ("protocol.json", "run.json"):
        d = _read(folder, name, warnings)
        if isinstance(d, dict) and isinstance(d.get("format"), str) and d["format"] in LEARNING | ROUNDROBIN | DISCOVERY | META:
            return d
    return None


def _report(folder, warnings):
    for name in ("report/report.json", "report.json"):
        d = _read(folder, name, warnings)
        if isinstance(d, dict):
            return d
    return {}


def _checkpoints(folder, protocol, warnings):
    result = []
    arms = protocol.get("arms", [])
    for arm in arms[:32] if isinstance(arms, list) else []:
        name = arm.get("name") if isinstance(arm, dict) else None
        if not isinstance(name, str) or not RUN_ID.fullmatch(name):
            continue
        parent = folder / "arms" / name
        if not parent.resolve().is_relative_to(folder.resolve()) or not parent.is_dir():
            continue
        checkpoints = []
        for p in sorted(parent.glob("ckpt-*/checkpoint.json"))[:1000]:
            row = _read(folder, str(p.relative_to(folder)), warnings)
            if isinstance(row, dict):
                checkpoints.append(p.parent.name)
        result.append({"name": name, "rounds_completed": len(checkpoints),
                       "rounds_total": _object(protocol.get("budget")).get("rounds"),
                       "checkpoints": checkpoints})
    return result


def _mtime(folder):
    # Fixed metadata locations only; no recursive traversal of game/evaluation logs.
    stamps = []
    for relative in ("protocol.json", "run.json", "ledger.jsonl", "launcher.log",
                     "report/report.json", "report.json", "observer/events.jsonl", "observer/decks.json",
                     "observer/packages.json", "observer/pair-coverage.json"):
        p = folder / relative
        try:
            if p.resolve().is_relative_to(folder.resolve()) and p.is_file():
                stamps.append(p.stat().st_mtime)
        except OSError:
            pass
    return datetime.fromtimestamp(max(stamps), timezone.utc).isoformat() if stamps else None


def _pilot_progress(folder, protocol, warnings):
    """Read only fixed, confined pilot-log tails; timestamps are recorded activity."""
    pilots = protocol.get("pilots", [])
    pilots = pilots if isinstance(pilots, list) else []
    planned = _object(protocol.get("schedule")).get("games_per_pilot")
    planned = planned if type(planned) is int and planned >= 0 else None
    rows, stamps, names = [], [], set()
    if len(pilots) > 32:
        warnings.append("Pilot progress capped at 32 named logs.")
    for pilot in pilots[:32]:
        name = pilot.get("name") if isinstance(pilot, dict) else pilot
        if not isinstance(name, str) or not RUN_ID.fullmatch(name) or name in {".", ".."}:
            warnings.append("Ignored an unsafe pilot log name.")
            continue
        if name in names:
            continue
        names.add(name)
        row = {"name": name, "games_completed": 0, "games_planned": planned,
               "games_per_hour": None, "last_recorded_at": None}
        relative = f"pilots/{name}.log"
        path = _file(folder, relative, warnings)
        if path is not None:
            try:
                with path.open("rb") as stream:
                    stream.seek(0, 2)
                    offset = max(0, stream.tell() - PILOT_LOG_TAIL)
                    stream.seek(offset)
                    raw = stream.read(PILOT_LOG_TAIL)
                stamp = path.stat().st_mtime
                stamps.append(stamp)
                row["last_recorded_at"] = datetime.fromtimestamp(stamp, timezone.utc).isoformat()
                lines = raw.decode("utf-8", errors="replace").splitlines()
                for line in reversed(lines[1:] if offset else lines):
                    match = PILOT_GAMES.search(line)
                    if match is None:
                        continue
                    try:
                        completed, total = (int(x.replace(",", "")) for x in match.group(1, 2))
                    except ValueError:
                        warnings.append(f"Ignored invalid game counts in {relative}.")
                        continue
                    if completed > total:
                        warnings.append(f"Ignored invalid game counts in {relative}.")
                        continue
                    row["games_completed"] = completed
                    if planned is None:
                        row["games_planned"] = total
                    elif total != planned:
                        warnings.append(f"Pilot log total differs from the protocol: {relative}.")
                    if match.group(3):
                        try:
                            rate = float(match.group(3).replace(",", ""))
                            if rate >= 0 and rate < float("inf"):
                                row["games_per_hour"] = rate
                        except ValueError:
                            pass
                    break
            except OSError:
                warnings.append(f"Unable to read bounded {relative} tail.")
        rows.append(row)
    latest = datetime.fromtimestamp(max(stamps), timezone.utc).isoformat() if stamps else None
    return rows, latest


def _pool_scope(folder, protocol, warnings):
    pool = _object(protocol.get("pool"))
    scope = {k: pool[k] for k in ("usable_cards", "excluded_cards") if k in pool}
    reported = pool.get("excluded_cards")
    if type(reported) is int and reported >= 0:
        scope["reported_excluded_cards"] = reported
    # This correction applies only to the declared known-issue name filter, not
    # arbitrary sampling or restrictions that happen to use similar counters.
    if not pool.get("known_issues") or not isinstance(pool.get("excluded_rule"), str):
        return scope
    snapshot = _read(folder, "pool.json", warnings)
    counts = _object(_object(snapshot).get("catalog_counts"))
    names = _object(_object(snapshot).get("excluded")).get("cards")
    if isinstance(names, dict):
        scope["excluded_issue_names"] = len(names)
    catalog = counts.get("executable_cards")
    usable = pool.get("usable_cards")
    valid = (type(catalog) is int and type(usable) is int and type(reported) is int
             and 0 <= usable <= catalog and isinstance(names, dict)
             and len(names) == reported and catalog - usable <= len(names))
    if not valid:
        warnings.append("Catalog exclusions could not be reconciled with pool.json; the excluded counter remains protocol-reported, not a verified catalog count.")
        return scope
    actual = catalog - usable
    scope.update(catalog_cards=catalog, excluded_cards=actual,
                 excluded_outside_catalog=len(names) - actual)
    return scope


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _discovery_progress(protocol, events, checkpoints, snapshot=None):
    """Adapt the bounded event tail; final totals outrank partial-tail sums."""
    training = {e["event_id"]: e for e in events if e["phase"] == "training"}
    generations = {}
    created = {}
    finished = {}
    for event in training.values():
        data = event["data"]
        if event["type"] == "generation_completed" and _count(data.get("generation")) is not None:
            generations[data["generation"]] = data
        elif event["type"] == "checkpoint_created":
            key = data.get("checkpoint_id", data.get("checkpoint"))
            if isinstance(key, str) and key:
                created[key] = data
        elif event["type"] == "run_finished":
            finished = data
    continuation = _object(protocol.get("continuation"))
    base = _count(continuation.get("base_generation"))
    snapshot = _object(snapshot)
    if snapshot.get("format") != "lorcana-training-continuation-result/1" or snapshot.get("phase") != "training":
        snapshot = {}
    completed = _count(finished.get("generations_completed"))
    if completed is None:
        completed = max(max(generations, default=base or 0), _count(snapshot.get("generations_completed")) or 0)
    games = _count(finished.get("games_total"))
    games_source = "run_finished"
    if games is None:
        cumulative = [(g, _count(row.get("games_total"))) for g, row in generations.items()
                      if _count(row.get("games_total")) is not None]
        snap_generation = _count(snapshot.get("generations_completed"))
        snap_games = _count(snapshot.get("games_total"))
        if snap_generation is not None and snap_games is not None:
            cumulative.append((snap_generation, snap_games))
        if cumulative:
            games = max(cumulative)[1]
            games_source = "cumulative_training_record"
        else:
            games = sum(_count(row.get("games_completed")) or 0 for row in generations.values())
            games_source = "event_tail_sum"
    progress = {
        "generations_completed": completed,
        "generations_recorded": len(generations),
        "generations_planned": _count(_object(protocol.get("settings")).get("generations")),
        "deck_comparison_games": games,
        "deck_comparison_games_source": games_source,
        "pilot_phases_completed": _count(finished.get("pilot_phases_completed")),
    }
    if base is not None:
        additional = _count(finished.get("additional_generations_completed"))
        progress.update(base_generation=base, additional_generations_completed=(
            additional if additional is not None else max(0, completed - base)),
            additional_generations_planned=_count(continuation.get("additional_generations")))
    if not checkpoints:
        progress["rounds_completed"] = len(created)
    return progress


def _discovery_training(events):
    rows = {}
    for event in events:
        if event["phase"] != "training" or event["type"] != "checkpoint_created":
            continue
        data = event["data"]
        checkpoint = data.get("checkpoint_id", data.get("checkpoint"))
        if not isinstance(checkpoint, str) or not checkpoint:
            continue
        gate = _object(data.get("gate"))
        interval = gate.get("interval")
        valid_interval = (isinstance(interval, list) and len(interval) == 2
                          and all(type(v) in (int, float) and 0 <= v <= 1 and math.isfinite(v) for v in interval)
                          and interval[0] <= interval[1])
        score = gate.get("score")
        valid_score = type(score) in (int, float) and 0 <= score <= 1 and math.isfinite(score)
        arm = data.get("arm")
        rows[checkpoint] = {
            "arm": arm if isinstance(arm, str) and arm else checkpoint.rpartition("/")[0] or "main",
            "round": _count(data.get("round")), "checkpoint": checkpoint,
            "parent": data.get("parent_id", data.get("parent")),
            "selfplay_games": _count(data.get("training_games")),
            "rows": _count(data.get("training_rows", data.get("rows"))),
            "pilot_phase": _count(data.get("pilot_phase")),
            "generation": _count(data.get("generation")),
            "gate_score": score if valid_score else None,
            "gate_lo": interval[0] if valid_interval else None,
            "gate_hi": interval[1] if valid_interval else None,
            "gate_accepted": gate.get("accepted") if type(gate.get("accepted")) is bool else None,
            "champion_after": data.get("champion_after"),
            "phase": "training", "source_event_id": event["event_id"],
        }
    return list(rows.values())


def _event_warnings(protocol, events):
    result = []
    capabilities = [_object(protocol.get("capabilities"))]
    for event in events:
        data = event["data"]
        if event["type"] == "warning" and isinstance(data.get("reason"), str) and data["reason"].strip():
            result.append(data["reason"].strip())
        elif event["type"] == "run_finished" and isinstance(data.get("limitations"), list):
            result.extend(value for value in data["limitations"] if isinstance(value, str) and value.strip())
        elif event["type"] == "run_started":
            capabilities.append(_object(data.get("capabilities")))
    if any(c.get("interaction_nomination") is False for c in capabilities):
        if any(c.get("package_proposals") is True for c in capabilities):
            result.append("Causal interaction tests are disabled; ontology package proposals are enabled.")
        else:
            result.append("Interaction nomination is disabled for this run.")
    return result


def _roundrobin_complete(protocol, report):
    pilots = protocol.get("pilots")
    if not isinstance(pilots, list) or not pilots:
        return False
    names = [p.get("name") if isinstance(p, dict) else p for p in pilots]
    if any(not isinstance(name, str) or not RUN_ID.fullmatch(name) for name in names):
        return False
    planned = _count(_object(protocol.get("schedule")).get("games_per_pilot"))
    counts, results = _object(report.get("counts")), _object(report.get("pilots"))
    return (report.get("quick_look") is False and report.get("not_run") == []
            and planned is not None and planned > 0
            and all(name in results and _count(_object(counts.get(name)).get("games")) == planned
                    for name in names))


def _summary(folder, p, report, events, checkpoints, warnings):
    rr = p.get("format") in ROUNDROBIN
    deck_search = _object(p.get("decks")).get("deck_search", p.get("deck_search"))
    if p.get("format") in DISCOVERY and deck_search is None:
        deck_search = True
    if rr:
        deck_search = False
    verdict = report.get("verdict")
    explicit = p.get("status") or report.get("status")
    finished = [e for e in events if e.get("type") == "run_finished"]
    complete = explicit in ("completed", "complete") or (isinstance(verdict, dict) and verdict.get("complete") is True)
    if finished:
        complete = finished[-1]["data"].get("status", "completed") in ("completed", "complete", "finished")
    final_roundrobin = rr and _roundrobin_complete(p, report)
    complete = complete or final_roundrobin
    status = "completed" if complete else "incomplete"
    budget = _object(p.get("budget"))
    per_arm = budget.get("rounds")
    progress = {"arms": checkpoints, "rounds_completed": sum(a["rounds_completed"] for a in checkpoints),
                "rounds_total": per_arm * len(checkpoints) if type(per_arm) is int and checkpoints else None,
                "rounds_per_arm": per_arm, "completion_recorded": complete,
                "activity": "started; completion not recorded" if any(e.get("type") == "run_started" for e in events) and not complete else None}
    if p.get("format") in DISCOVERY:
        progress.update(_discovery_progress(p, events, checkpoints,
                                           _read(folder, "training-summary.json", warnings)))
    pilot_activity = None
    if rr:
        schedule = _object(p.get("schedule"))
        pilot_count = len(p.get("pilots", [])) if isinstance(p.get("pilots"), list) else 0
        pilot_progress, pilot_activity = _pilot_progress(folder, p, warnings)
        if final_roundrobin:
            for row in pilot_progress:
                row["games_completed"] = report["counts"][row["name"]]["games"]
        per_pilot = schedule.get("games_per_pilot")
        progress.update(games_per_pilot=per_pilot, pilots=pilot_count,
                        pilot_progress=pilot_progress,
                        games_completed=sum(row["games_completed"] for row in pilot_progress),
                        games_planned=per_pilot * pilot_count if type(per_pilot) is int and per_pilot >= 0 else None)
    scope = _pool_scope(folder, p, warnings)
    return {"id": folder.name, "name": p.get("name", folder.name),
            "experiment_scope": p.get("scope"), "purpose": p.get("purpose"),
            "kind": "roundrobin" if rr else "discovery" if deck_search is True else "learning",
            "status": status, "created": p.get("created"),
            "updated_at": max((stamp for stamp in (_mtime(folder), pilot_activity) if stamp), default=None),
            "engine_commit": p.get("final_engine") or _object(_object(p.get("build")).get("engine")).get("commit"),
            "deck_search": deck_search, "progress": progress, "verdict": verdict,
            "phase": "held_out" if rr else "training", "evaluation_only": rr or bool(p.get("evaluation_only")),
            "scope": scope}


@lru_cache(maxsize=4)
def _labels_cached(filename, modified, size):
    # The public catalog is optional and loaded only when compositions are requested.
    with Path(filename).open("rb") as fh:
        raw = fh.read(48 * 1024 * 1024 + 1)
    if len(raw) > 48 * 1024 * 1024:
        return {}, {}
    d = json.loads(raw)
    if not isinstance(d, dict):
        raise ValueError("Catalog is not an object.")
    cards = d.get("definitions", {})
    if "@graph" in d:
        cards = {n["@id"]: n.get("program", {}).get("@value", {}) for n in d["@graph"] if n.get("@type") == "ExecutableCard"}
    labels = {str(cid): c.get("label", str(cid)) for cid, c in cards.items() if isinstance(c, dict)}
    return labels, {label: cid for cid, label in labels.items()}


def _labels(root, warnings):
    for rel in ("output/core/executable.json", "output/core/executable-graph.jsonld"):
        p = _file(root, rel, warnings)
        if p:
            try:
                stat = p.stat()
                return _labels_cached(str(p), stat.st_mtime_ns, stat.st_size)
            except (OSError, ValueError, TypeError, KeyError):
                warnings.append(f"Unable to read public card labels from {rel}.")
    return {}, {}


def _decks(root, folder, warnings, preferred_ids=()):
    raw = _read(folder, "observer/decks.json", warnings, limit=32 * 1024 * 1024)
    if raw is not None and (not isinstance(raw, dict) or raw.get("schema") != "lorcana-discovery-decks/1"):
        warnings.append("Ignored observer/decks.json with an unsupported schema.")
        raw = None
    if raw is None:
        raw = _read(folder, "decks.json", warnings)
    values = raw.get("decks", []) if isinstance(raw, dict) else raw if isinstance(raw, list) else []
    if not isinstance(values, list):
        warnings.append("Ignored malformed decks: expected an array.")
        return []
    labels, reverse = _labels(root, warnings) if values else ({}, {})
    out = []
    indexed = list(enumerate(values))
    if len(indexed) > MAX_ROWS:
        preferred = set(preferred_ids)
        keep = {i for i, row in indexed if isinstance(row, dict) and str(row.get("id")) in preferred}
        keep = set(sorted(keep)[-MAX_ROWS:])
        for i, _ in reversed(indexed):
            if len(keep) >= MAX_ROWS:
                break
            keep.add(i)
        indexed = [(i, row) for i, row in indexed if i in keep]
        warnings.append(f"Deck registry capped at {MAX_ROWS} rows; current population and recent candidates take priority.")
    for i, row in indexed:
        if isinstance(row, list):
            row = {"cards": row}
        if not isinstance(row, dict):
            continue
        cards = row.get("cards", row.get("deck", []))
        cards = [{"id": k, "count": v} for k, v in cards.items()] if isinstance(cards, dict) else cards
        if not isinstance(cards, list):
            continue
        counts, names = Counter(), {}
        for card in cards[:10000]:
            if isinstance(card, (str, int)) and not isinstance(card, bool):
                key = str(card); name = labels.get(key, key); cid = reverse.get(key, key); n = 1
            elif isinstance(card, dict):
                name = card.get("name", card.get("label"))
                if name is not None and not isinstance(name, str):
                    continue
                cid = card.get("id", reverse.get(name, name)); n = card.get("count", 1)
                if not isinstance(cid, (str, int)) or isinstance(cid, bool):
                    continue
                cid = str(cid); name = name or labels.get(cid, cid)
            else:
                continue
            if type(n) is not int or n <= 0:
                warnings.append(f"Ignored invalid count in deck {i}.")
                continue
            counts[cid] += n; names[cid] = str(name)
        meta = {k: row[k] for k in ("name", "parent_ids", "generation", "phase", "created", "fitness", "status",
                                   "score", "scores", "censored", "operator", "description", "inks", "legality",
                                   "open_questions", "source", "created_under_pilot", "engine_limits") if k in row}
        out.append({**meta, "id": str(row.get("id", row.get("name", f"deck-{i}"))),
                    "cards": [{"id": cid, "name": names[cid], "count": n} for cid, n in sorted(counts.items())]})
    return out


def _legacy_progress(folder, warnings):
    """Only small metadata tails; never game records, seeds, or observation logs."""
    steps = _tail(folder, "ledger.jsonl", warnings, count=25)
    public = ("step", "arm", "round", "checkpoint", "status", "started", "ended", "seconds")
    result = {"recent_steps": [{k: row[k] for k in public if k in row} for row in steps]}
    for relative in ("launcher.log", "run.log"):
        p = _file(folder, relative, warnings)
        if p is None:
            continue
        try:
            with p.open("rb") as fh:
                fh.seek(0, 2); size = fh.tell(); offset = max(0, size - 16384)
                fh.seek(offset); lines = fh.read(16384).decode("utf-8", errors="replace").splitlines()
            result["log_tail"] = [line[:1000] for line in (lines[1:] if offset else lines)[-12:]]
            result["log_source"] = relative
            break
        except OSError:
            warnings.append(f"Unable to read bounded {relative} tail.")
    return result


def _packages(root, folder, warnings):
    """Read the complete bounded package registry, never infer combos from wins.

    The snapshot is independent of the event tail. A graph-derived package is a
    hypothesis; even an assessed deck does not establish that its sequence ran
    or that the package caused a win. Preserve provenance for inspection.
    """
    raw = _read(folder, "observer/packages.json", warnings)
    if raw is None:
        return []
    if not isinstance(raw, dict) or raw.get("schema") != "lorcana-combo-packages/1":
        warnings.append("Ignored observer/packages.json with an unsupported schema.")
        return []
    values = raw.get("packages")
    if not isinstance(values, list):
        warnings.append("Ignored malformed package registry: expected an array.")
        return []
    if len(values) > 1000:
        warnings.append("Package registry capped at 1000 rows.")
    labels, _ = _labels(root, warnings) if values else ({}, {})
    result, ids = [], set()
    for row in values[:1000]:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
            warnings.append("Ignored package without a stable string id.")
            continue
        if row["id"] in ids:
            warnings.append("Ignored duplicate package id: " + row["id"])
            continue
        cards = row.get("cards")
        valid_cards = isinstance(cards, list) and 2 <= len(cards) <= 60
        names = set()
        if valid_cards:
            for card in cards:
                if (not isinstance(card, dict) or not isinstance(card.get("id"), str)
                        or not card["id"] or card["id"] in names
                        or type(card.get("count", 1)) is not int or not 1 <= card.get("count", 1) <= 4
                        or not isinstance(card.get("name", labels.get(card.get("id"), card.get("id"))), str)):
                    valid_cards = False
                    break
                names.add(card["id"])
        if not valid_cards:
            warnings.append("Ignored malformed cards in package " + row["id"] + ".")
            continue
        attempts = row.get("attempts", [])
        if not isinstance(attempts, list):
            warnings.append("Ignored malformed attempts in package " + row["id"] + ".")
            attempts = []
        # Copy public output only; never follow a producer-supplied replay path.
        public = {key: row[key] for key in (
            "id", "family", "description", "chain", "evidence", "preconditions", "limitations",
            "source", "status", "phase", "statistics", "execution", "official_sources", "inks",
            "family_key", "min_copies", "created", "updated") if key in row}
        public["cards"] = [{**card, "name": card.get("name", labels.get(card["id"], card["id"])),
                            "count": card.get("count", 1)} for card in cards]
        public["attempts"] = [attempt for attempt in attempts[:1000] if isinstance(attempt, dict)]
        if len(attempts) > 1000:
            warnings.append("Attempts capped at 1000 for package " + row["id"] + ".")
        result.append(public)
        ids.add(row["id"])
    return result


def _handoff(root, warnings):
    """One fixed, confined supervisor snapshot; never execute or follow its paths."""
    value = _read(root, "output/experiments/combo-next/QUEUE.json", warnings, limit=64 * 1024)
    if value is None:
        return None
    valid = (isinstance(value, dict) and value.get("schema") == "lorcana-run-queue/1"
             and isinstance(value.get("status"), str)
             and value.get("status") in {"waiting", "preparing", "running", "completed", "attention", "cancelled"}
             and isinstance(value.get("at"), str) and bool(value["at"])
             and all(isinstance(value.get(key), str) and RUN_ID.fullmatch(value[key])
                     and value[key] not in {".", ".."} for key in ("parent_run", "target_run"))
             and isinstance(value.get("message"), str) and len(value["message"]) <= 4000
             and type(value.get("target_available")) is bool)
    if not valid:
        warnings.append("Ignored malformed combo run queue snapshot.")
        return None
    public = {key: value[key] for key in (
        "schema", "status", "at", "parent_run", "target_run", "message", "target_available")}
    budget = _object(value.get("budget"))
    public["budget"] = {key: budget[key] for key in ("hours", "generations", "workers")
                        if type(budget.get(key)) in (int, float) and 0 < budget[key] <= 10 ** 9
                        and math.isfinite(budget[key])}
    for key in ("supervisor_pid", "child_pid"):
        if type(value.get(key)) is int and value[key] > 0:
            public[key] = value[key]
    deadline = value.get("parent_deadline_unix")
    if type(deadline) in (int, float) and 0 < deadline < 10 ** 12 and math.isfinite(deadline):
        public["parent_deadline_unix"] = deadline
    if value.get("active_run") in (value["parent_run"], value["target_run"]):
        public["active_run"] = value["active_run"]
    return public


def _pair_coverage(folder, warnings):
    """Allocation and actual games stay distinct; missing rows are unknown."""
    value = _read(folder, "observer/pair-coverage.json", warnings, limit=128 * 1024)
    if value is None:
        return None
    if (not isinstance(value, dict) or value.get("schema") != "lorcana-pair-coverage/1"
            or not isinstance(value.get("rows"), list)):
        warnings.append("Ignored malformed ink-pair coverage snapshot.")
        return None
    found = {}
    keys = ("protected_decks", "proposed_decks", "practice_games", "completed_practice_games",
            "comparison_games", "generations_assessed", "package_trials")
    for row in value["rows"][:100]:
        inks = row.get("inks") if isinstance(row, dict) else None
        if (not isinstance(inks, list) or len(inks) != 2 or any(ink not in INKS for ink in inks)
                or inks[0] == inks[1]):
            warnings.append("Ignored invalid ink pair in coverage snapshot.")
            continue
        pair = tuple(sorted(inks))
        if pair in found:
            warnings.append("Ignored duplicate ink pair in coverage snapshot: " + "/".join(pair))
            continue
        result = {"inks": list(pair), "recorded": True, **{key: _count(row.get(key)) for key in keys}}
        score = row.get("latest_score")
        result["latest_score"] = score if type(score) in (int, float) and 0 <= score <= 1 else None
        interval = row.get("interval")
        valid_interval = (isinstance(interval, list) and len(interval) == 2
                          and all(type(v) in (int, float) and 0 <= v <= 1 for v in interval)
                          and interval[0] <= interval[1])
        result["interval"] = interval if valid_interval else None
        found[pair] = result
    rows = []
    for pair in combinations(INKS, 2):
        rows.append(found.get(pair, {"inks": list(pair), "recorded": False,
                    **{key: None for key in keys}, "latest_score": None, "interval": None}))
    return {"schema": "lorcana-pair-coverage/1", "rows": rows,
            "updated": value.get("updated") if isinstance(value.get("updated"), str) else None,
            "generation": _count(value.get("generation"))}


def _detail(root, folder, p, warnings):
    handoff = _handoff(root, warnings)
    report = _report(folder, warnings)
    events = _tail(folder, "observer/events.jsonl", warnings, schema="lorcana-discovery-event/1")
    unknown = {e["type"] for e in events} - EVENT_TYPES
    if unknown:
        warnings.append("Unknown event types retained: " + ", ".join(sorted(unknown)))
    checkpoints = _checkpoints(folder, p, warnings)
    run = _summary(folder, p, report, events, checkpoints, warnings)
    run["progress"].update(_legacy_progress(folder, warnings))
    curves = _rows(report.get("curves"), "held_out", warnings, "curves")
    training = _rows(report.get("training"), "training", warnings, "training")
    if p.get("format") in DISCOVERY and not training:
        training = _discovery_training(events)
    champions = _rows(report.get("champions"), "held_out", warnings, "champions")
    population = next((e["data"]["population"] for e in reversed(events)
                       if e["type"] == "generation_completed" and isinstance(e["data"].get("population"), list)), [])
    decks = _decks(root, folder, warnings, population)
    packages = _packages(root, folder, warnings)
    pair_coverage = _pair_coverage(folder, warnings)
    if p.get("format") in DISCOVERY:
        run["progress"]["candidate_decks"] = len(decks)
    discoveries = [e for e in events if e["type"] in {"interaction_nominated", "interaction_tested", "rules_verified"} | PACKAGE_EVENTS]
    matchups = _rows(report.get("matchups", report.get("matrix")), "held_out", warnings, "matchups")
    if p.get("format") in DISCOVERY and not matchups:
        matchups = [{**e["data"], "phase": "held_out", "source_event_id": e["event_id"]}
                    for e in events if e["phase"] == "held_out" and e["type"] == "deck_comparison_completed"
                    and isinstance(e["data"].get("deck_a"), str) and isinstance(e["data"].get("deck_b"), str)]
    warnings.extend(_event_warnings(p, events))
    types = {e["type"] for e in events}
    training_types = {e["type"] for e in events if e["phase"] == "training"}
    scope = run["scope"]
    if scope.get("excluded_cards", 0):
        warnings.append(f"Restricted card pool: {scope.get('usable_cards', 'unknown')} usable, {scope['excluded_cards']} excluded; not full-Core discovery.")
    if run["evaluation_only"]:
        warnings.append("Evaluation-only results; these records do not train or select learners or decks.")
    if not run["deck_search"]:
        warnings.append("Deck search is not enabled in this run; fixed-deck results are not deck evolution.")
    caps = {"learning_curves": bool(curves), "training_metrics": bool(training), "champions": bool(champions),
            "deck_compositions": bool(decks), "events": bool(events),
            "deck_evolution": run["deck_search"] is True and ("deck_created" in training_types or any("generation" in d and d.get("phase") == "training" for d in decks)),
            "interaction_hypotheses": "interaction_nominated" in types, "interaction_tests": "interaction_tested" in types,
            "rules_verification": "rules_verified" in types, "matchups": bool(matchups),
            "training_interaction_hypotheses": "interaction_nominated" in training_types,
            "training_interaction_tests": "interaction_tested" in training_types,
            "combo_packages": bool(packages),
            "combo_trials": any(row["attempts"] for row in packages),
            "combo_sequences": "package_sequence_observed" in types,
            "ink_pair_coverage": pair_coverage is not None}
    return {"format": FORMAT, "generated_at": _now(), "run": run, "handoff": handoff, "curves": curves, "training": training,
            "champions": champions, "decks": decks, "packages": packages, "pair_coverage": pair_coverage,
            "events": events, "discoveries": discoveries,
            "matchups": matchups, "capabilities": caps, "warnings": list(dict.fromkeys(warnings))}


def _queued_discovery_status(folder, summary, warnings):
    """Queue state is explicit; a reporting heartbeat never proves execution."""
    if folder.name != "air-deck-discovery-20261127":
        return summary
    queue = _object(_read(folder, "queue-status.json", warnings))
    stage = queue.get("stage", "queued")
    summary["queue"] = queue
    summary["status"] = ("completed" if stage in {"complete", "completed"} else
                         stage if stage in {"queued", "starting", "blocked", "stopped", "error", "running"}
                         else "queued")
    summary["progress"]["activity"] = queue.get("message") or "Waiting for the parent learning run and final checks."
    summary["process"] = {"state": "not_running", "processes": [], "source": "explicit_queue_state"}
    if stage == "running":
        remote = _object(_read(folder, "lane/air/remote-observation.json", warnings))
        epoch = remote.get("observed_epoch")
        fresh = type(epoch) in (int, float) and -5 <= datetime.now(timezone.utc).timestamp() - epoch <= 90
        summary["process"] = {"state": "running" if fresh and remote.get("owned_child_alive") is True else "unknown",
                              "processes": [], "source": "air_owned_process_observation",
                              "verified_at": datetime.fromtimestamp(epoch, timezone.utc).isoformat() if fresh else None}
    return summary


def run_detail(root: Path, run_id: str) -> dict:
    root, folder = _run_dir(root, run_id)
    warnings = []
    from observer.argon_reader import is_argon_run, argon_detail
    if is_argon_run(folder):
        return argon_detail(root, folder, warnings)
    from observer.chain_reader import is_chain_run, chain_detail
    if is_chain_run(folder):
        return chain_detail(root, folder, warnings)
    if is_air_eval_run(folder):
        return air_eval_detail(root, folder, warnings)
    from observer.night_reader import is_night_run, read_night
    if is_cardnet_run(folder):
        return cardnet_detail(root, folder, warnings)
    if is_night_run(folder):
        return read_night(root, run_id)
    if is_az_run(folder):
        result = az_detail(root, folder, warnings)
        result["run"]["process"] = activity_for(folder)
        return result
    p = _protocol(folder, warnings)
    if p is None:
        if warnings:
            return {"format": FORMAT, "generated_at": _now(), "run": {"id": run_id, "name": run_id,
                    "kind": "unknown", "status": "unknown", "created": None, "updated_at": _mtime(folder),
                    "engine_commit": None, "deck_search": None, "progress": {}, "verdict": None},
                    **{k: [] for k in ("curves", "training", "champions", "decks", "packages", "events", "discoveries", "matchups")},
                    "capabilities": {}, "handoff": _handoff(root, warnings), "pair_coverage": None, "warnings": warnings}
        raise ValueError("Unsupported run format.")
    if p.get("format") in META:
        from observer.meta_reader import meta_detail
        result = meta_detail(root, folder, warnings)
    else:
        result = _detail(root, folder, p, warnings)
    result["run"]["process"] = activity_for(folder)
    if folder.name == "meta-learning-repair-20261127":
        from observer.repair_reader import apply_repair
        result = apply_repair(root, folder, result)
    if folder.name in {"meta-transfer-20261125", "air-g8-continue-20261126"}:
        from observer.transfer_reader import apply_transfer
        result = apply_transfer(root, folder, result)
    if folder.name in {"deck-transfer-20261126", "air-deck-discovery-20261127"}:
        from observer.discovery_examples import moments_index as discovery_moments, matchups as discovery_matchups
        result["discovery_report"] = _read(folder, "report.json", warnings) or {}
        result["matchups"] = discovery_matchups(root, folder.name)
        result["capabilities"]["matchups"] = bool(result["matchups"])
        result["capabilities"]["current_replays"] = bool(discovery_moments(root, folder.name)["moments"])
        _queued_discovery_status(folder, result["run"], warnings)
    if folder.name in {"meta-transfer-20261125", "deck-transfer-20261126"}:
        from observer.learning_story import learning_story
        result["learning_story"] = learning_story(root)
    return result


def list_runs(root: Path) -> dict:
    root, base = _base(root)
    warnings, runs = [], []
    snapshot = process_snapshot()
    from observer.night_reader import is_night_run, read_night
    if base.is_dir():
        for folder in sorted(base.iterdir(), key=lambda p: p.name):
            if not RUN_ID.fullmatch(folder.name) or folder.is_symlink() or not folder.is_dir():
                continue
            local = []
            from observer.argon_reader import is_argon_run, argon_detail
            if is_argon_run(folder):
                runs.append(argon_detail(root, folder, local)['run'])
                continue
            from observer.chain_reader import is_chain_run, chain_detail
            if is_chain_run(folder):
                runs.append(chain_detail(root,folder,local)['run'])
                continue
            if is_air_eval_run(folder):
                result = air_eval_detail(root, folder, local)
                runs.append(result["run"])
                warnings.extend(f"{folder.name}: {w}" for w in result.get("warnings", []))
                continue
            if is_cardnet_run(folder):
                result = cardnet_detail(root, folder, local, snapshot=snapshot)
                runs.append(result["run"])
                warnings.extend(f"{folder.name}: {w}" for w in result.get("warnings", []))
                continue
            if is_night_run(folder):
                result = read_night(root, folder.name, snapshot=snapshot)
                runs.append(result["run"])
                warnings.extend(f"{folder.name}: {w}" for w in result.get("warnings", []))
                continue
            if is_az_run(folder):
                result = az_detail(root, folder, local)
                summary = result["run"]
                summary["process"] = activity_for(folder, snapshot)
                runs.append(summary)
                warnings.extend(f"{folder.name}: {w}" for w in local)
                continue
            p = _protocol(folder, local)
            if p is None:
                warnings.extend(f"{folder.name}: {w}" for w in local)
                continue
            if p.get("format") in META:
                from observer.meta_reader import meta_detail
                summary = meta_detail(root, folder, local)["run"]
            else:
                report = _report(folder, local)
                events = _tail(folder, "observer/events.jsonl", local, schema="lorcana-discovery-event/1")
                summary = _summary(folder, p, report, events, _checkpoints(folder, p, local), local)
            summary["process"] = activity_for(folder, snapshot)
            if folder.name == "meta-learning-repair-20261127":
                from observer.repair_reader import apply_repair
                summary = apply_repair(root, folder, {"run": summary}, snapshot)["run"]
            if folder.name in {"meta-transfer-20261125", "air-g8-continue-20261126"}:
                from observer.transfer_reader import apply_transfer
                summary = apply_transfer(root, folder, {"run": summary}, snapshot)["run"]
            _queued_discovery_status(folder, summary, local)
            runs.append(summary)
            warnings.extend(f"{folder.name}: {w}" for w in local)
    # An overnight campaign and its active child share the same last record.
    # Prefer their combined view on ties without pinning an old night above
    # newer independent experiments.
    runs.sort(key=lambda r: (r.get("process", {}).get("state") == "running",
                             r.get("status") not in {"queued", "starting", "blocked"},
                             r.get("updated_at") or "", r.get("kind") == "night"), reverse=True)
    return {"format": FORMAT, "generated_at": _now(), "runs": runs,
            "recommended_run_id": runs[0]["id"] if runs else None,
            "warnings": list(dict.fromkeys(warnings))}
