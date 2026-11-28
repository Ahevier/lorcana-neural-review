"""Bounded, read-only presentation of the two-Mac coherent-deck experiment.

No learner or engine is loaded. Only small producer artifacts and bounded log
tails are read; final task files and raw self-play records are never opened.
"""
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re

from observer.activity import activity_for, process_snapshot

RUN = "meta-transfer-20261125"
CONTINUE_RUN = "air-g8-continue-20261126"
RUNS = {RUN: "mt26-", CONTINUE_RUN: "ag26-"}
MOMENT = re.compile(r"(?:mt26|ag26)-[0-9a-f]{20}\Z")
MAX_JSON = 8 * 1024 * 1024
MAX_LOG = 16384
MAX_MOMENTS = 128
FRESH_REMOTE = 90
TERMINAL = {"complete", "stopped", "error"}


def obj(value):
    return value if isinstance(value, dict) else {}


def seq(value):
    return value if isinstance(value, list) else []


def number(value, default=None):
    return value if type(value) in (int, float) and math.isfinite(value) else default


def text(value, limit=2000):
    return value[:limit] if isinstance(value, str) else ""


def safe(folder, relative):
    if not isinstance(relative, str) or Path(relative).is_absolute():
        return None
    base = folder.resolve()
    path = base / relative
    try:
        if not path.resolve().is_relative_to(base):
            return None
        current = base
        for bit in Path(relative).parts:
            current = current / bit
            if current.is_symlink():
                return None
        return path if path.is_file() else None
    except (OSError, RuntimeError):
        return None


def read(folder, relative, default=None, limit=MAX_JSON):
    p = safe(folder, relative)
    if p is None:
        return default
    try:
        with p.open("rb") as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            return default
        return json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (OSError, ValueError, UnicodeError):
        return default


def history(folder, relative):
    p = safe(folder, relative)
    if p is None:
        return []
    try:
        with p.open("rb") as stream:
            raw = stream.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            return []
        rows = []
        for line in raw.splitlines()[:64]:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
        return rows
    except OSError:
        return []


def log_tail(folder, relative):
    p = safe(folder, relative)
    if p is None:
        return ""
    try:
        with p.open("rb") as stream:
            stream.seek(0, 2)
            stream.seek(max(0, stream.tell() - MAX_LOG))
            return stream.read(MAX_LOG).decode("utf-8", "replace")
    except OSError:
        return ""


def iso(epoch):
    try:
        return datetime.fromtimestamp(epoch, timezone.utc).isoformat() if number(epoch) is not None else None
    except (ValueError, OSError, OverflowError):
        return None


def stage_label(stage):
    if stage.startswith("training_gen_"):
        return "Playing and learning from generation " + stage.rsplit("_", 1)[-1].lstrip("0")
    if stage.startswith("gate-"):
        return "Checking the candidate against " + ("A005" if "A005" in stage else "the accepted checkpoint")
    return {"final-vs-A005": "Final reporting-only transfer test", "complete": "Finished",
            "paused_on_battery": "Paused on battery", "error": "Stopped after an error",
            "stopped": "Stopped", "adaptive_ready": "Preparing the next generation", "ready": "Preparing"}.get(stage, stage.replace("_", " "))


def remote_process(folder, now):
    observed = obj(read(folder, "air/remote-observation.json", {}))
    epoch = number(observed.get("observed_epoch"))
    age = max(0, now - epoch) if epoch is not None else None
    alive = observed.get("owned_child_alive")
    fresh = age is not None and epoch <= now + 5 and age <= FRESH_REMOTE
    return {"state": "running" if fresh and alive is True else "not_running" if fresh and alive is False else "unknown",
            "method": "remote_owned_child_snapshot", "verified_at": iso(epoch),
            "age_seconds": age, "stale": not fresh}


def progress(folder, lane, state):
    saved = obj(read(folder, lane + "/progress.json", {}))
    stage = text(state.get("stage"))
    match = re.fullmatch(r"training_gen_([0-9]+)", stage)
    gen = int(match[1]) if match else None
    completed = number(saved.get("games_completed"))
    planned = number(saved.get("games_planned"))
    speed = number(saved.get("games_per_hour"))
    if lane == "pro" and gen is not None:
        a = obj(state.get("adaptive", state.get("adaptation")))
        branch = a.get("branch", "original")
        local = gen - int(number(a.get("branch_start_global"), 1)) + 1
        loop = "pro/recovery/loop" if branch == "recovery" else "pro/loop"
        tail = log_tail(folder, f"{loop}/gen-{local:03}/selfplay.log")
        found = re.findall(r"([0-9]+)/([0-9]+) games\s+\[([0-9.]+) games/hour\]", tail)
        if found:
            completed, planned, speed = int(found[-1][0]), int(found[-1][1]), float(found[-1][2])
    # A producer progress snapshot from an earlier stage is not current evidence.
    if lane == "air" and saved.get("stage") not in (None, stage):
        completed = planned = speed = None
    return {"current_generation": gen, "current_games_completed": completed,
            "current_games_planned": planned, "selfplay_games_per_hour": speed,
            "progress_observed_at": saved.get("at")}


def transfer_detail(root, folder, snapshot=None):
    if folder.name not in RUNS:
        return None
    run_id = folder.name
    snapshot = process_snapshot() if snapshot is None else snapshot
    now = datetime.now(timezone.utc).timestamp()
    protocol = obj(read(folder, "protocol.json", {}))
    amendment = obj(read(folder, "adaptive/PROTOCOL.json", {}))
    bank = obj(read(folder, "data/summary.json", {}))
    groups = obj(bank.get("groups"))
    lanes = []
    lane_names = (("air", "MacBook Air"),) if run_id == CONTINUE_RUN else (("pro", "MacBook Pro"), ("air", "MacBook Air"))
    for lane, name in lane_names:
        s = obj(read(folder, lane + "/status.json", {}))
        a = obj(s.get("adaptive", s.get("adaptation")))
        rows = history(folder, lane + "/gens.jsonl")
        if not rows and lane == "pro":
            rows = history(folder, lane + "/loop/gens.jsonl")
        losses = []
        for g in rows:
            t = obj(g.get("train"))
            before, after = obj(t.get("held_out_start")), obj(t.get("held_out_end"))
            losses.append({"generation": g.get("gen"), "branch": g.get("branch", "original"),
                           "policy_loss_before": number(before.get("policy_loss")), "policy_loss_after": number(after.get("policy_loss")),
                           "value_loss_before": number(before.get("value_loss")), "value_loss_after": number(after.get("value_loss")),
                           "top1_before": number(before.get("top1_agree")), "top1_after": number(after.get("top1_agree")),
                           "decisions": number(t.get("records"))})
        p = progress(folder, lane, s)
        p.update(completed_generations=number(s.get("completed_generations"), len(rows)),
                 games_completed_total=sum(number(obj(g.get("selfplay")).get("games"), 0) for g in rows),
                 decisions_total=sum(number(obj(g.get("selfplay")).get("decisions"), 0) for g in rows),
                 latest_checkpoint=s.get("learner"))
        process = activity_for(folder / lane, snapshot) if lane == "pro" else remote_process(folder, now)
        promotions = {x.get("generation") for x in seq(s.get("promotions")) if isinstance(x, dict)}
        checks = []
        for e in seq(s.get("evaluations"))[:32]:
            if not isinstance(e, dict):
                continue
            match = re.search(r"gate-g([0-9]+)", text(e.get("name")))
            g = int(match[1]) if match else s.get("completed_generations")
            checks.append({"name": e.get("name"), "generation": g, "games": e.get("games"),
                           "score": number(e.get("score")), "interval": [number(e.get("lower")), number(e.get("upper"))],
                           "accepted": g in promotions if match and text(e.get("name")).endswith("-vs-best") else None,
                           "selection_used": bool(match and text(e.get("name")).endswith("-vs-best")),
                           "phase": "held_out" if text(e.get("name")).startswith("final-") else "training_gate", "valid": e.get("valid"),
                           "candidate": e.get("candidate"), "opponent": e.get("opponent"),
                           "candidate_plays_withheld": e.get("candidate_plays_withheld")})
        label = stage_label(text(s.get("stage")))
        if (text(s.get("stage")).startswith("training_gen_") and p.get("current_games_planned")
                and p.get("current_games_completed") == p["current_games_planned"]):
            label = "Updating the neural network · generation " + str(p["current_generation"])
        lanes.append({"id": lane, "name": name, "stage": s.get("stage"), "stage_label": label,
                      "updated_at": s.get("updated_at"), "process": process, "progress": p, "losses": losses,
                      "branch": a.get("branch", "original"), "learning_rate": a.get("lr", .0001),
                      "recovery_used": a.get("recovery_used", False), "checks": checks,
                      "decisions": seq(a.get("decisions"))[:64], "best_checkpoint": s.get("best"),
                      "learner_checkpoint": s.get("learner"), "error": s.get("error"), "stop_reason": s.get("stop_reason"),
                      "transfer_delta": obj(s.get("transfer_delta")), "final_skipped": s.get("final_skipped")})
    pairs = []
    for split, group in (("training", "train"), ("held_out", "heldout")):
        for pair, count in obj(obj(groups.get(group)).get("by_pair")).items():
            pairs.append({"inks": pair.split("/"), "split": split, "decks": count,
                          "practice_per_generation": 640 if split == "training" else None})
    index = concepts_index(root, run_id)
    return {"format": "lorcana-meta-transfer-observer/1", "run_id": run_id,
            "title": "Air G8: continuing the strongest learner" if run_id == CONTINUE_RUN else "Learning to play coherent decks", "updated_at": datetime.now(timezone.utc).isoformat(),
            "deadline": amendment.get("deadline", protocol.get("deadline")),
            "training_deadline": iso(amendment.get("training_deadline_epoch", protocol.get("training_deadline_epoch"))), "training_sims": 1024, "match_sims": 64,
            "deck_search": False, "training_decks": obj(groups.get("train")).get("decks"),
            "training_families": obj(groups.get("train")).get("families"),
            "training_cards": obj(groups.get("train")).get("cards"), "catalog_cards": bank.get("pool_cards"),
            "heldout_decks": obj(groups.get("heldout")).get("decks"), "lanes": lanes, "pairs": pairs,
            "sampling": {"description": "Equal practice for each of twelve ink pairs; sample a family, then a coherent source deck.",
                         "opponents": "Both seats use coherent source lists, with rotating ink-pair matchups and shuffled deals.",
                         "per_pair_practice": "640 player-game appearances per training pair per generation."},
            "final": {"games_per_lane": 6000, "candidate_on_withheld_games": 3000, "per_withheld_pair": 1000,
                      "scope": "Existing withheld-pair decks against existing training-pair decks; report playing withheld decks separately from facing them.",
                      "deckbuilding": False, "reporting_only": True},
            "concepts": {"count": len(index["moments"]), "status": index.get("status"), "updated_at": index.get("updated_at"),
                         "observed_sequences": sum(e.get("status") == "observed_sequence" for e in index["moments"]),
                         "changed_decisions": sum(e.get("status") == "changed_decision" for e in index["moments"]),
                         "index_url": "/api/moments?run=" + run_id},
            "fixed_opponent_controls": [{"lane":l["id"], "name":l["name"], **l["transfer_delta"]} for l in lanes if l["transfer_delta"].get("format") == "lorcana-fixed-opponent-transfer-delta/1"],
            "final_control_planned": run_id == CONTINUE_RUN,
            "report_url": "/api/run-report?id=" + run_id}


def apply_transfer(root, folder, result, snapshot=None):
    data = transfer_detail(root, folder, snapshot)
    if data is None:
        return result
    result["transfer"] = data
    states = [l["process"]["state"] for l in data["lanes"]]
    state = "running" if "running" in states else "not_running" if all(x == "not_running" for x in states) else "unknown"
    result["run"]["process"] = {"state": state, "method": "local_and_remote_lane_snapshots",
                               "verified_at": data["updated_at"], "lanes": {l["id"]: l["process"] for l in data["lanes"]}}
    result["run"]["progress"]["current_lanes"] = [{"lane": l["id"], "stage": l["stage"], **l["progress"]} for l in data["lanes"]]
    result.setdefault("capabilities", {}).update(current_transfer=True, current_replays=data["concepts"]["count"] > 0)
    return result


def run_folder(root, run_id=RUN):
    if run_id not in RUNS:
        raise ValueError("Unsupported coherent-deck run")
    base = Path(root).resolve()
    folder = base / "planner/runs" / run_id
    if folder.is_symlink() or not folder.resolve().is_relative_to(base):
        raise ValueError("Current run must stay inside the lab")
    return folder


def concepts_index(root, run_id=RUN):
    folder = run_folder(root, run_id)
    data = obj(read(folder, "observer/concepts.json", {}))
    examples = data.get("examples", []) if data.get("format") == "lorcana-concept-examples/1" else []
    rows = []
    for e in examples[:MAX_MOMENTS] if isinstance(examples, list) else []:
        if (not isinstance(e, dict) or not MOMENT.fullmatch(text(e.get("id")))
                or not text(e.get("id")).startswith(RUNS[run_id])):
            continue
        mid = e["id"]
        if e.get("replay") != f"observer/replays/{mid}.json":
            continue
        if safe(folder, e["replay"]) is None:
            continue
        status = e.get("status") if e.get("status") in ("observed_sequence", "changed_decision") else "observed_sequence"
        rows.append({"id": mid, "title": text(e.get("title")), "family": text(e.get("concept")),
                     "concept": text(e.get("concept")), "status": status,
                     "description": text(e.get("summary", e.get("description"))), "summary": text(e.get("summary")),
                     "source_run": run_id, "source": source(e.get("source")), "phase": "training_examples",
                     "kind": "game_replay", "available_steps": number(e.get("available_steps")),
                     "focus_ply": number(e.get("focus_ply")), "outcome": outcome(e.get("outcome")),
                     "comparison": comparison(e.get("comparison")),
                     "cards": cards(e.get("cards")), "checkpoint_names": [text(v, 200) for v in seq(e.get("checkpoint_names"))[:8]]})
    return {"format": "lorcana-learning-moments/1", "moments": rows, "requested_run": run_id,
            "updated_at": data.get("updated_at"), "status": data.get("status", "ready" if rows else "awaiting_examples"),
            "notes": ["Actual training-game examples from this experiment; no historical diagnostic fallback.",
                      "An observed sequence shows what happened. A changed decision on the same position does not establish that the new decision is better.",
                      "The examples are selected illustrations, not a representative score of concept mastery."]}


def source(raw):
    raw = obj(raw)
    keys = ("lane", "generation", "branch", "game", "ply", "focus_ply", "model_sha256", "modelhash", "checkpoint",
            "record_sha256", "task_sha256", "record", "task", "replay_verified", "engine_commit", "perspective",
            "played_checkpoint", "played_model_sha256", "played_weights_sha256", "compared_checkpoint", "selection",
            "source_record_file", "source_record_line", "source_record_line_sha256", "source_task_file", "player", "run")
    return {k: raw[k] for k in keys if k in raw and type(raw[k]) in (str, int, float, bool, type(None))}


def cards(raw):
    out = []
    for c in raw[:120] if isinstance(raw, list) else []:
        if isinstance(c, str):
            out.append({"card": text(c, 200), "name": text(c, 200)})
        elif isinstance(c, dict):
            out.append({k: text(c[k], 300) for k in ("id", "name", "card", "role") if isinstance(c.get(k), str)})
    return out


def outcome(raw):
    raw = obj(raw)
    return {k: raw[k] for k in ("winner", "perspective_player", "won", "draw", "lore", "turns")
            if k in raw and type(raw[k]) in (str, int, float, bool, type(None))}


def frame(raw):
    raw = obj(raw)
    me = raw.get("player") if raw.get("player") in (0, 1) else 0
    out = {k: raw[k] for k in ("id", "label", "turn", "ply", "active", "actor", "note")
           if k in raw and type(raw[k]) in (str, int, float, bool, type(None))}
    out["player"] = me
    out["lore"] = [number(x) for x in raw.get("lore", [])[:2]] if isinstance(raw.get("lore"), list) else []
    out["ink"] = [{"total": number(obj(x).get("total")), "ready": number(obj(x).get("ready"))}
                  for x in raw.get("ink", [])[:2]] if isinstance(raw.get("ink"), list) else []
    out["board"] = []
    for c in raw.get("board", [])[:80] if isinstance(raw.get("board"), list) else []:
        c = obj(c)
        out["board"].append({k: c[k] for k in ("slot", "display_index", "name", "card", "player", "exerted", "drying", "damage",
                                              "strength", "willpower", "lore", "under_count", "location")
                             if k in c and type(c[k]) in (str, int, float, bool, type(None))})
    own_hand = raw.get("hand", [])
    out["hand"] = cards([c for c in own_hand if not isinstance(c, dict) or c.get("player", me) == me]) if isinstance(own_hand, list) else []
    out["players"] = [{k: p[k] for k in ("player", "lore", "ink_total", "ink_ready", "hand_count", "deck_count")
                       if k in p and type(p[k]) in (int, float, type(None))}
                      for p in raw.get("players", [])[:2] if isinstance(p, dict)] if isinstance(raw.get("players"), list) else []
    out["opponent_hand_count"] = next((number(p.get("hand_count")) for p in out["players"]
                                       if p.get("player") == 1 - me), number(raw.get("opponent_hand_count")))
    return out


def comparison(raw):
    raw = obj(raw)
    out = {k: raw[k] for k in ("available", "position_ply", "simulations", "seed", "cpuct", "fpu", "noise", "changed", "interpretation", "reason",
                             "repeat_stable", "source_recorded_action")
           if k in raw and type(raw[k]) in (str, int, float, bool, type(None))}
    for side in ("baseline", "candidate"):
        v = obj(raw.get(side))
        out[side] = {k: v[k] for k in ("checkpoint", "model_sha256", "generation", "action", "label", "move_index", "value", "score", "seed", "share", "visits")
                     if k in v and type(v[k]) in (str, int, float, bool, type(None))}
        moves = v.get("top_moves", [])
        out[side]["top_moves"] = [{k: m[k] for k in ("action", "label", "visits", "share")
                                   if k in m and type(m[k]) in (str, int, float, type(None))}
                                  for m in moves[:64] if isinstance(m, dict)] if isinstance(moves, list) else []
    if isinstance(raw.get("repeat"), dict):
        # One explicit repeat is enough; do not recurse through arbitrary input.
        repeated = dict(raw["repeat"])
        repeated.pop("repeat", None)
        out["repeat"] = comparison(repeated)
    return out


def concept_detail(root, moment_id):
    if not isinstance(moment_id, str) or not MOMENT.fullmatch(moment_id):
        raise ValueError("Invalid current replay id")
    run_id = CONTINUE_RUN if moment_id.startswith("ag26-") else RUN
    index = concepts_index(root, run_id)
    row = next((x for x in index["moments"] if x["id"] == moment_id), None)
    raw = obj(read(run_folder(root, run_id), f"observer/replays/{moment_id}.json", {}))
    if raw.get("format") != "lorcana-concept-replay/1" or raw.get("id") != moment_id:
        raise FileNotFoundError("Current learning replay is incomplete")
    if row is None:
        # Recent examples rotate out of the bounded index, but already published
        # morning-report links must keep opening their immutable replay files.
        if obj(raw.get("source")).get("run") != run_id:
            raise FileNotFoundError("Archived replay does not identify this experiment")
        status = raw.get("status") if raw.get("status") in ("observed_sequence", "changed_decision") else "observed_sequence"
        row = {"id": moment_id, "title": text(raw.get("title")), "family": text(raw.get("concept")),
               "concept": text(raw.get("concept")), "status": status,
               "description": text(raw.get("summary")), "summary": text(raw.get("summary")),
               "source_run": run_id, "phase": "training_examples", "kind": "game_replay",
               "cards": cards(raw.get("cards")), "checkpoint_names": [], "archived": True}
    frames = raw.get("frames", [])
    if not isinstance(frames, list) or not frames or len(frames) > 2048:
        raise ValueError("Invalid replay frames")
    actions = raw.get("actions", [])
    actions = [{k: a[k] for k in ("ply", "player", "label", "kind", "card", "before_frame", "after_frame", "turn")
                if k in a and type(a[k]) in (str, int, float, bool, type(None))}
               for a in actions[:2048] if isinstance(a, dict)] if isinstance(actions, list) else []
    c = comparison(raw.get("comparison"))
    return {"format": "lorcana-learning-moments/1", **row, "frames": [frame(f) for f in frames], "actions": actions,
            "available_steps": len(frames), "focus_ply": number(raw.get("focus_ply")),
            "setup_ply": number(raw.get("setup_ply")), "effect_ply": number(raw.get("effect_ply")),
            "outcome": outcome(raw.get("outcome")), "generated_at": text(raw.get("generated_at")),
            "comparison": c, "comparisons": [c] if c.get("available") else [],
            "source": source(raw.get("source", row.get("source"))),
            "explanation": text(raw.get("explanation", raw.get("summary"))),
            "facts": [text(v) for v in raw.get("facts", [])[:32] if isinstance(v, str)] if isinstance(raw.get("facts"), list) else [],
            "limitations": [text(v) for v in raw.get("limitations", [])[:32] if isinstance(v, str)] + index["notes"]
            if isinstance(raw.get("limitations"), list) else index["notes"]}


def morning_report(root, run_id):
    if run_id not in RUNS:
        raise ValueError("No current report for that run")
    p = safe(run_folder(root, run_id), "MORNING_REPORT.md")
    if p is None:
        raise FileNotFoundError("Morning report is not published yet")
    with p.open("rb") as stream:
        raw = stream.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("Report is larger than the presentation limit")
    return raw
