#!/usr/bin/env python3
"""Air-only, metadata-only preparation for one original-source diagnostic replay.

This file never invokes a model, search, engine, subprocess or HTTP endpoint.
The separately approved unchanged helper does legal replay on Air. No live
observer index is written; the final small artifact awaits root review.
"""
import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "proof-case-evidence.json"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path):
    return json.loads(Path(path).read_text())


def write_new(path, value):
    with Path(path).open("x") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


def checked(entry):
    path = Path(entry["path"])
    require(sha(path) == entry["sha256"], "Artifact changed: " + str(path))
    return path


def select(out):
    evidence = load(EVIDENCE)
    for entry in evidence["bound_metadata"].values():
        checked(entry)
    source = evidence["original_source"]
    records = checked(source["game_file"])
    tasks = checked(source["tasks"])
    raw_record = records.read_text().splitlines()[source["source_line"] - 1]
    record = json.loads(raw_record)
    game, ply, mover = (evidence[k] for k in ("game", "ply", "mover"))
    require(record["game"] == game, "Original source line/game mismatch")
    require(len(record["moves"]) == ply + 1 and record["moves"][ply] == 7,
            "Source does not end with the exact recorded certified quest; stop for review")
    require(record["winner"] == mover, "Original source winner differs")
    matches = []
    with tasks.open() as stream:
        for raw in stream:
            if raw.strip() and json.loads(raw)["game"] == game:
                matches.append(raw.rstrip("\n"))
    require(len(matches) == 1, "Need exactly one original complete task")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    (out / "records.jsonl").write_text(raw_record + "\n")
    (out / "tasks.jsonl").write_text(matches[0] + "\n")
    write_new(out / "manifest.json", {
        "format": "lorcana-frozen-critic-proof-replay-bundle/1",
        "evidence": {"path": str(EVIDENCE), "sha256": sha(EVIDENCE)},
        "game": game, "ply": ply, "mover": mover,
        "record_sha256": sha(out / "records.jsonl"),
        "task_sha256": sha(out / "tasks.jsonl"),
        "replay_scope": "original_source_development_diagnostic",
        "moves_or_setup_changed": False, "live_publication": False,
    })


def extract(bundle, traces, approval):
    bundle = Path(bundle)
    manifest = load(bundle / "manifest.json")
    evidence = load(checked(manifest["evidence"]))
    require(sha(bundle / "records.jsonl") == manifest["record_sha256"]
            and sha(bundle / "tasks.jsonl") == manifest["task_sha256"], "Bundle changed")
    approval = load(approval)
    require(approval.get("format") == "lorcana-proof-replay-approval/1"
            and approval.get("approved") is True
            and approval.get("run") == "argon-frozen-critic-20261128"
            and approval.get("model_arguments") == []
            and approval.get("search_arguments") == [], "Explicit model-free root approval required")
    checked(approval["helper"])
    checked(approval["core_runtime_binding"])
    raw = [json.loads(line) for line in Path(traces).read_text().splitlines() if line.strip()]
    require(len(raw) == 1, "Need exactly one replay")
    trace = raw[0]
    record = json.loads((bundle / "records.jsonl").read_text())
    game, ply, mover = (evidence[k] for k in ("game", "ply", "mover"))
    require(trace.get("format") == "lorcana-concept-raw-replay/1"
            and trace.get("replay_verified") is True and trace.get("game") == game
            and trace.get("source") == record and trace.get("winner") == mover
            and trace.get("engine") == approval.get("replay_engine")
            and trace.get("comparisons") == [], "Replay/source/engine mismatch or model comparison present")
    actions = trace["actions"]
    action = actions[ply]
    require(len(actions) == ply + 1 and action["ply"] == ply
            and action["kind"] == "quest" and action["legal_index"] == 7
            and action["legal_count"] == 11 and action["player"] == mover,
            "Actual replay does not match the stored finishing quest")
    frames = trace["views"][mover][ply:ply + 2]
    require(len(frames) == 2 and frames[0]["ply"] == ply and frames[1]["ply"] == ply + 1,
            "Incomplete board window")
    require(frames[1]["lore"][mover] >= 20, "Expected quest did not produce winning lore")
    frame_keys = ("id", "ply", "player", "active", "actor", "turn", "lore", "ink", "board",
                  "hand", "players", "opponent_hand_count", "note")
    public_action = {k: action[k] for k in ("ply", "player", "label", "kind", "card", "legal_index",
                                            "legal_count", "before_frame", "after_frame")}
    write_new(bundle / "prepared-example.json", {
        "format": "lorcana-frozen-critic-proof-replay-prepared/1",
        "run": "argon-frozen-critic-20261128", "case_id": evidence["case_id"],
        "title": "Taking the available finishing quest before the guard",
        "scope": "fixed_development_diagnostic", "replay_scope": "original_source_development_diagnostic",
        "source": {"game": game, "ply": ply, "player": mover, "replay_verified": True,
                   "original_source": evidence["original_source"], "record_sha256": manifest["record_sha256"],
                   "task_sha256": manifest["task_sha256"], "engine": trace["engine"]},
        "frames": [{k: f[k] for k in frame_keys if k in f} for f in frames],
        "action": public_action, "chosen_quest_card": action["card"],
        "recorded_probe_comparison": evidence["recorded_probe_comparison"],
        "settings": evidence["settings"], "limitations": evidence["limitations"],
        "live_publication": False, "gameplay_strength_claim": False,
        "learned_combo_claim": False, "raw_network_improvement_claim": False,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    choose = sub.add_parser("select")
    choose.add_argument("--out", required=True)
    export = sub.add_parser("extract")
    export.add_argument("--bundle", required=True)
    export.add_argument("--traces", required=True)
    export.add_argument("--approval", required=True)
    args = parser.parse_args()
    if args.command == "select":
        select(args.out)
    else:
        extract(args.bundle, args.traces, args.approval)


if __name__ == "__main__":
    main()
