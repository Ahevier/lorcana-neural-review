"""Present small exported repair examples; never open models, games or corpora."""
from pathlib import Path
import re

from observer.transfer_reader import cards, comparison, frame, number, obj, read, safe, seq, source, text

RUN = "argon-full-policy-20261128"
MOMENT = re.compile(r"afp28-[0-9a-f]{20}\Z")


def folder_for(root):
    root = Path(root).resolve()
    folder = root / "planner/runs" / RUN
    if folder.is_symlink() or not folder.resolve().is_relative_to(root):
        raise ValueError("Repair examples must stay inside the lab")
    return folder


def moments_index(root):
    folder = folder_for(root)
    data = obj(read(folder, "observer/learning-examples.json", {}, limit=2 * 1024 * 1024))
    selected = obj(read(folder, "analysis/selected-candidate.json", {}, limit=2 * 1024 * 1024))
    current = (data.get("format") == "lorcana-full-policy-learning-examples/1"
               and data.get("run") == RUN and data.get("complete") is True
               and selected.get("valid") is True and selected.get("status") == "selected"
               and selected.get("format") == "lorcana-argon-full-policy-game-selection/1"
               and data.get("selected_step") == selected.get("selected_step")
               and data.get("candidate_bin_sha256") == obj(selected.get("candidate")).get("bin_sha256")
               and isinstance(data.get("candidate_bin_sha256"), str))
    result = []
    for row in seq(data.get("examples"))[:3] if current else []:
        row = obj(row)
        mid = text(row.get("id"), 80)
        if (not MOMENT.fullmatch(mid) or row.get("replay") != "observer/replays/" + mid + ".json"
                or safe(folder, row["replay"]) is None or obj(row.get("source")).get("run") != RUN):
            continue
        result.append({"id": mid, "title": text(row.get("title")), "description": text(row.get("summary")),
                       "summary": text(row.get("summary")), "family": text(row.get("concept")),
                       "concept": text(row.get("concept")), "source_run": RUN, "source": source(row.get("source")),
                       "status": "changed_decision", "phase": "development_illustration", "kind": "game_replay",
                       "available_steps": number(row.get("available_steps")), "focus_ply": number(row.get("focus_ply")),
                       "cards": cards(row.get("cards")), "comparison": comparison(row.get("comparison")),
                       "gameplay_strength_claim": False, "benefit_established": False})
    return {"format": "lorcana-learning-moments/1", "moments": result, "requested_run": RUN,
            "updated_at": text(data.get("updated_at")), "status": "ready" if result else "awaiting_examples",
            "notes": ["Fixed development diagnostics illustrate the model selected using development games; these are not independent final tests.",
                      "The replay follows the actual G8 source game. Candidate alternatives are compared at one position, not simulated here.",
                      "An unguarded finish improvement can occur while the guarded player was already choosing a certified win."]}


def moment_detail(root, moment_id):
    if not isinstance(moment_id, str) or not MOMENT.fullmatch(moment_id):
        raise ValueError("Invalid repair replay id")
    index = moments_index(root)
    row = next((v for v in index["moments"] if v["id"] == moment_id), None)
    raw = obj(read(folder_for(root), "observer/replays/" + moment_id + ".json", {}, limit=2 * 1024 * 1024))
    if (row is None or raw.get("format") != "lorcana-concept-replay/1" or raw.get("id") != moment_id
            or obj(raw.get("source")).get("run") != RUN
            or raw.get("replay_scope") != "recorded_decision_window"):
        raise FileNotFoundError("Current repair replay is incomplete")
    frames = seq(raw.get("frames"))
    if not 1 <= len(frames) <= 8:
        raise ValueError("Invalid repair board window")
    actions = [{k: v[k] for k in ("ply", "player", "label", "kind", "before_frame", "after_frame", "turn")
                if k in v and type(v[k]) in (str, int, float, bool, type(None))}
               for v in seq(raw.get("actions"))[:7] if isinstance(v, dict)]
    comparisons = [comparison(v) for v in seq(raw.get("comparisons"))[:3] if isinstance(v, dict)]
    return {"format": "lorcana-learning-moments/1", **row,
            "frames": [frame(v) for v in frames], "actions": actions,
            "available_steps": len(frames), "focus_ply": number(raw.get("focus_ply")),
            "setup_ply": number(raw.get("setup_ply")), "effect_ply": number(raw.get("effect_ply")),
            "replay_scope": "recorded_decision_window", "comparisons": comparisons,
            "comparison": comparison(raw.get("comparison")), "source": source(raw.get("source")),
            "generated_at": text(raw.get("generated_at")), "outcome": {},
            "explanation": text(raw.get("summary")),
            "facts": [text(v) for v in seq(raw.get("facts"))[:16] if isinstance(v, str)],
            "limitations": [text(v) for v in seq(raw.get("limitations"))[:16] if isinstance(v, str)] + index["notes"],
            "gameplay_strength_claim": False, "benefit_established": False}
