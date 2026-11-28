"""Staged read-only adapter for one approved original-source R6 diagnostic."""
import hashlib
from pathlib import Path

from observer.transfer_reader import cards, comparison, frame, obj, read, safe, source, text

RUN = "argon-frozen-critic-20261128"
MID = "afc28-193280000060-126"
ARTIFACT = "reporting/proof-replay-001/prepared-example.json"
EVIDENCE = "reporting/proof-case-evidence.json"
NOTE = ("Original G8 source replay and fixed development diagnostic. Unguarded 64-simulation search "
        "changes from EndTurn to the known winning quest; both guarded players already choose that quest. "
        "This is not a new candidate game, additional deployed win, raw-network comparison or learned combo.")


def _current(root):
    root = Path(root).resolve()
    folder = root / "planner/runs" / RUN
    if folder.is_symlink() or not folder.resolve().is_relative_to(root):
        return {}, {}
    data, evidence = obj(read(folder, ARTIFACT, {}, limit=256 * 1024)), obj(read(folder, EVIDENCE, {}, limit=64 * 1024))
    selected_path = safe(folder, "analysis/selected-candidate.json")
    if selected_path is None:
        return {}, {}
    try:
        with selected_path.open("rb") as stream:
            selected_raw = stream.read(8 * 1024 * 1024 + 1)
    except OSError:
        return {}, {}
    selected = obj(read(folder, "analysis/selected-candidate.json", {}, limit=8 * 1024 * 1024))
    actor = obj(obj(evidence.get("runtime_identity")).get("candidate_actor"))
    probes = obj(data.get("recorded_probe_comparison"))
    old, new = obj(probes.get("g8")), obj(probes.get("candidate_pass12_with_original_g8_critic"))
    valid = (len(selected_raw) <= 8 * 1024 * 1024
             and hashlib.sha256(selected_raw).hexdigest() == obj(obj(evidence.get("bound_metadata")).get("selection")).get("sha256")
             and selected.get("format") == "lorcana-argon-frozen-critic-game-selection/1"
             and selected.get("valid") is True and selected.get("complete") is True and selected.get("status") == "selected"
             and obj(selected.get("candidate")).get("bin_sha256") == actor.get("bin_sha256")
             and isinstance(actor.get("bin_sha256"), str)
             and data.get("format") == "lorcana-frozen-critic-proof-replay-prepared/1"
             and data.get("run") == RUN and data.get("case_id") == "arp28-193280000060-126"
             and data.get("scope") == "fixed_development_diagnostic"
             and data.get("replay_scope") == "original_source_development_diagnostic"
             and obj(data.get("settings")).get("sims") == 64
             and obj(data.get("settings")).get("critic") == "originalG8"
             and obj(old.get("unguarded_search")).get("move") == "EndTurn"
             and obj(new.get("unguarded_search")).get("legal_index") == 7
             and all(obj(p.get("guarded_search")).get("legal_index") == 7 for p in (old, new))
             and all(data.get(k) is False for k in ("gameplay_strength_claim", "learned_combo_claim", "raw_network_improvement_claim"))
             and obj(data.get("source")).get("replay_verified") is True
             and all(obj(data.get("source")).get(k) == v for k, v in (("game", 193280000060), ("ply", 126), ("player", 0)))
             and isinstance(data.get("frames"), list) and len(data["frames"]) == 2
             and obj(data.get("action")).get("kind") == "quest"
             and obj(data.get("action")).get("legal_index") == 7 and bool(text(data.get("chosen_quest_card"))))
    return (data, evidence) if valid else ({}, {})


def _row(data, evidence):
    card = text(data["chosen_quest_card"], 200)
    actual_source = obj(data["source"])
    original = obj(actual_source.get("original_source"))
    provenance = source({"run": RUN, "game": 193280000060, "ply": 126, "focus_ply": 126, "player": 0,
                         "replay_verified": True, "played_checkpoint": "Original G8 source game",
                         "compared_checkpoint": "R6 pass12 actor + original G8 critic, same saved position",
                         "record_sha256": actual_source.get("record_sha256"), "task_sha256": actual_source.get("task_sha256"),
                         "source_record_file": obj(original.get("game_file")).get("path"),
                         "source_record_line": original.get("source_line"),
                         "engine_commit": obj(actual_source.get("engine")).get("commit")})
    settings = obj(data.get("settings"))
    common = {"available": True, "position_ply": 126, "simulations": 64,
              "cpuct": settings.get("cpuct"), "fpu": settings.get("fpu"), "noise": False,
              "source_recorded_action": text(obj(data.get("action")).get("label"))}
    changed = comparison({**common, "changed": True,
                          "baseline": {"checkpoint": "G8 · unguarded search", "action": "End turn", "move_index": 10},
                          "candidate": {"checkpoint": "R6 pass12 + G8 critic · unguarded search", "action": "Quest with " + card, "move_index": 7},
                          "interpretation": "Stored same-state, same-seed 64-simulation choices before the finishing guard; no new search is run."})
    guarded = comparison({**common, "changed": False,
                          "baseline": {"checkpoint": "G8 · guarded", "action": "Quest with " + card, "move_index": 7},
                          "candidate": {"checkpoint": "R6 pass12 + G8 critic · guarded", "action": "Quest with " + card, "move_index": 7},
                          "interpretation": "Both guarded players already choose the certified finish. This example adds no deployed win."})
    return {"id": MID, "title": "Take the available winning quest before the guard",
            "summary": NOTE, "description": NOTE, "source_run": RUN, "source": provenance,
            "status": "changed_decision", "phase": "development_illustration", "kind": "game_replay",
            "family": "Known finish before the guard", "concept": "Known finish before the guard",
            "available_steps": 2, "focus_ply": 126, "cards": cards([card]), "comparison": changed,
            "comparisons": [changed, guarded], "gameplay_strength_claim": False, "benefit_established": False}


def moments_index(root):
    data, evidence = _current(root)
    return {"format": "lorcana-learning-moments/1", "requested_run": RUN,
            "moments": [_row(data, evidence)] if data else [],
            "status": "ready" if data else "awaiting_examples", "notes": [NOTE]}


def moment_detail(root, moment_id):
    if moment_id != MID:
        raise ValueError("Invalid fixed R6 diagnostic id")
    data, evidence = _current(root)
    if not data:
        raise FileNotFoundError("Approved R6 diagnostic replay is not available")
    action = {k: v for k, v in obj(data.get("action")).items()
              if k in ("ply", "player", "label", "kind", "card") and type(v) in (str, int)}
    action.update(before_frame=0, after_frame=1)
    return {"format": "lorcana-learning-moments/1", **_row(data, evidence),
            "frames": [frame(f) for f in data["frames"]], "actions": [action],
            "replay_scope": "recorded_decision_window", "setup_ply": 126, "effect_ply": 126, "outcome": {},
            "facts": ["G8's unguarded search selected EndTurn; the candidate selected the known winning quest.",
                      "Both finishing guards selected the same winning quest.",
                      "The two frames show the original source game's actual quest, not an R6 candidate continuation."],
            "limitations": [text(v) for v in data.get("limitations", [])[:12] if isinstance(v, str)] + [NOTE]}
