"""Read-only replay/report presentation for the bounded deck-transfer run."""
from pathlib import Path
import re
from observer.transfer_reader import obj, read, safe, text, number, source, cards, frame, comparison

RUN = "deck-transfer-20261126"
QUEUED_RUN = "air-deck-discovery-20261127"
RUNS = {RUN: "dt26-", QUEUED_RUN: "ad27-"}
MID = re.compile(r"(?:dt26|ad27)-[0-9a-f]{20}\Z")


def folder(root, run_id=RUN):
    if run_id not in RUNS:
        raise ValueError("Unsupported discovery run")
    root = Path(root).resolve()
    result = root / "planner/runs" / run_id
    if result.is_symlink() or not result.resolve().is_relative_to(root):
        raise ValueError("Discovery output must remain within the lab")
    return result


def metadata(raw, run_id=RUN):
    return {"id": raw["id"], "title": text(raw.get("title")),
            "family": text(raw.get("concept", raw.get("family"))), "concept": text(raw.get("concept")),
            "status": text(raw.get("status", "observed_sequence")),
            "description": text(raw.get("summary", raw.get("description"))),
            "summary": text(raw.get("summary")), "source_run": run_id,
            "source": source(raw.get("source")), "phase": "discovery_examples",
            "kind": "game_replay", "cards": cards(raw.get("cards")),
            "available_steps": number(raw.get("available_steps"))}


def moments_index(root, run_id=RUN):
    value = obj(read(folder(root, run_id), "observer/concepts.json", {}))
    examples = value.get("examples", []) if value.get("format") == "lorcana-concept-examples/1" else []
    rows = []
    for raw in examples[:128] if isinstance(examples, list) else []:
        if (not isinstance(raw, dict) or not MID.fullmatch(text(raw.get("id")))
                or not raw["id"].startswith(RUNS[run_id])):
            continue
        if raw.get("replay") != "observer/replays/" + raw["id"] + ".json":
            continue
        rows.append(metadata(raw, run_id))
    return {"format": "lorcana-learning-moments/1", "moments": rows, "requested_run": run_id,
            "updated_at": value.get("updated_at"), "status": value.get("status", "awaiting_examples"),
            "notes": ["Recorded games from this deckbuilding experiment; the pilots remain frozen.",
                      "Observed card use does not by itself prove a beneficial interaction.",
                      "No new neural-network weight learning occurs in this phase."]}


def moment_detail(root, mid):
    if not isinstance(mid, str) or not MID.fullmatch(mid):
        raise ValueError("Invalid discovery replay id")
    run_id = next(run for run, prefix in RUNS.items() if mid.startswith(prefix))
    raw = obj(read(folder(root, run_id), "observer/replays/" + mid + ".json", {}))
    if (raw.get("format") != "lorcana-concept-replay/1" or raw.get("id") != mid
            or obj(raw.get("source")).get("run") != run_id):
        raise FileNotFoundError("Discovery replay is not published")
    frames, actions = raw.get("frames", []), raw.get("actions", [])
    if not isinstance(frames, list) or not frames or len(frames) > 2048:
        raise ValueError("Invalid discovery replay frames")
    actions = [{k: a[k] for k in ("ply", "player", "label", "kind", "card", "before_frame", "after_frame", "turn")
                if k in a and type(a[k]) in (str, int, float, bool, type(None))}
               for a in actions[:2048] if isinstance(a, dict)] if isinstance(actions, list) else []
    c = comparison(raw.get("comparison"))
    s = source(raw.get("source"))
    for key in ("played_checkpoint", "played_model_sha256", "compared_checkpoint", "deck_id", "package_id", "played_weights_sha256"):
        if isinstance(obj(raw.get("source")).get(key), str):
            s[key] = text(raw["source"][key])
    result = {"format": "lorcana-learning-moments/1", **metadata(raw, run_id), "source": s,
              "frames": [frame(f) for f in frames], "actions": actions, "comparison": c,
              "comparisons": [c] if c.get("available") else [],
              "facts": [text(x) for x in raw.get("facts", [])[:32] if isinstance(x, str)],
              "limitations": [text(x) for x in raw.get("limitations", [])[:32] if isinstance(x, str)] + moments_index(root, run_id)["notes"]}
    for key in ("focus_ply", "setup_ply", "effect_ply"):
        result[key] = number(raw.get(key))
    result["outcome"] = {k: v for k, v in obj(raw.get("outcome")).items()
                         if k in ("winner", "perspective_player", "won") and type(v) in (int, bool, type(None))}
    return result


def morning_report(root, run_id=RUN):
    p = safe(folder(root, run_id), "REPORT.md")
    if p is None:
        raise FileNotFoundError("Discovery report has not been published")
    with p.open("rb") as stream:
        raw = stream.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("Discovery report exceeds the presentation bound")
    return raw


def matchups(root, run_id=RUN):
    """Keep development measurements distinct from final checks in the map."""
    value = obj(read(folder(root, run_id), "observer/matchups.json", {}, limit=16 * 1024 * 1024))
    rows = value.get("rows", []) if value.get("schema") == "lorcana-discovery-matchups/1" else []
    keys = {"id", "lane", "round", "stage", "deck_a", "deck_b", "pilot_id", "phase", "score", "games",
            "wins", "losses", "draws", "errors", "unfinished", "interval", "valid", "score_definition",
            "fitness_used", "pair", "opponent_pair", "out_dir"}
    return [{k: row[k] for k in keys if k in row} for row in rows[:10000] if isinstance(row, dict)
            and isinstance(row.get("deck_a"), str) and isinstance(row.get("deck_b"), str)
            and row.get("phase") in ("training", "held_out")]
