"""Read-only, bounded presentation of the fixed-meta-deck repair experiment."""
from datetime import datetime, timezone
from pathlib import Path
import re

from observer.activity import activity_for
from observer.transfer_reader import (read, obj, seq, number, text, safe, frame,
                                      source, cards, comparison, outcome)

RUN = "meta-learning-repair-20261127"
PREFIX = "mr27-"
MOMENT = re.compile(r"mr27-[0-9a-f]{20}\Z")
ARMS = ("control", "clean_multi")
FOLLOWUP_ARM = "policy_head"
SHARP_ARM = "sharp_head"
TERMINAL = {"complete", "completed", "stopped", "error", "time_limit", "blocked"}


def folder_for(root):
    base = Path(root).resolve()
    folder = base / "planner/runs" / RUN
    if folder.is_symlink() or not folder.resolve().is_relative_to(base):
        raise ValueError("Repair run must stay inside the lab")
    return folder


def valid_advantage(raw):
    raw = obj(raw)
    ci = seq(raw.get("interval95"))
    if raw.get("kind") == "paired_continuations":
        method = raw.get("method")
        exact = method == "clopper_pearson_paired_discordance_familywise"
        provenance = obj(raw.get("interval_derivation"))
        exact_valid = (provenance.get("status") == "binary_exact" and provenance.get("raw_outcomes_unchanged") is True
                       and bool(text(provenance.get("source_probe_file_sha256"))) and bool(text(provenance.get("source_probe_line_sha256")))
                       and type(raw.get("planned_pairs")) is int and raw["planned_pairs"] >= 128
                       and raw.get("paired_deals") == raw["planned_pairs"] and raw.get("games_each") == raw["planned_pairs"]
                       and raw.get("raw_interval_method") == "hoeffding_paired_familywise")
        return (raw.get("valid") is True and raw.get("paired") is True
                and (method == "hoeffding_paired_familywise" or exact and exact_valid)
                and number(raw.get("alpha_per_comparison"), 0) > 0
                and type(raw.get("max_branches")) is int and raw["max_branches"] >= 1
                and raw["alpha_per_comparison"] <= .05 / raw["max_branches"] + 1e-12
                and number(raw.get("paired_deals"), 0) >= 16
                and number(raw.get("games_each"), 0) >= 16
                and len(ci) == 2 and all(number(x) is not None for x in ci)
                and 0 < ci[0] <= ci[1] and number(raw.get("difference"), 0) > 0
                and bool(text(raw.get("continuation_checkpoint_sha"))))
    if raw.get("kind") == "terminal_proof":
        return (raw.get("valid") is True and raw.get("candidate_certified_win") is True
                and ((raw.get("baseline_terminal_nonwin") is True and raw.get("candidate_terminal_win") is True)
                     or (raw.get("baseline_certified_no_win") is True and raw.get("baseline_proof_universal") is True))
                and raw.get("same_position") is True and bool(text(raw.get("proof_hash"))))
    return False


def advantage(raw):
    raw = obj(raw)
    out = {k: raw[k] for k in ("kind", "valid", "paired", "games_each", "paired_deals", "baseline_score",
                               "candidate_score", "difference", "continuation_checkpoint_sha", "selection_rule",
                               "method", "alpha_per_comparison", "max_branches", "familywise_alpha", "continuation_sims",
                               "planned_pairs", "raw_interval_method",
                               "candidate_certified_win", "baseline_terminal_nonwin", "candidate_terminal_win",
                               "baseline_certified_no_win", "baseline_proof_universal", "same_position", "proof_hash")
           if k in raw and type(raw[k]) in (str, int, float, bool, type(None))}
    ci = raw.get("interval95")
    out["interval95"] = [number(x) for x in ci[:2]] if isinstance(ci, list) else []
    raw_ci = raw.get("raw_interval95")
    out["raw_interval95"] = [number(x) for x in raw_ci[:2]] if isinstance(raw_ci, list) else []
    provenance = obj(raw.get("interval_derivation"))
    out["interval_derivation"] = {k: provenance[k] for k in ("status", "planned_pairs", "max_cases", "family_alpha",
        "source_probe_file_sha256", "source_probe_line_sha256", "raw_outcomes_unchanged", "script_sha256",
        "positive", "negative", "ties", "pairs", "alpha_case", "component_interval_alpha", "component_tail_alpha")
        if k in provenance and type(provenance[k]) in (str, int, float, bool)}
    out["supported"] = valid_advantage(raw)
    return out


def recognition(raw):
    raw = obj(raw); cert = obj(raw.get('certificate'))
    if raw.get('scope') != 'RAW_NETWORK_NO_SEARCH' or raw.get('claim') != 'immediate_quest_recognition_only' or cert.get('kind') != 'public_immediate_quest':
        return {}
    change = ('improved_recognition' if cert.get('candidate_hit') is True and cert.get('baseline_hit') is False else
              'regressed_recognition' if cert.get('candidate_hit') is False and cert.get('baseline_hit') is True else 'unchanged_recognition')
    return {'scope': raw['scope'], 'claim': raw['claim'], 'change': change,
            'baseline_hit': cert.get('baseline_hit'), 'candidate_hit': cert.get('candidate_hit'),
            'winning_actions': [{'index': x.get('index'), 'label': text(x.get('label'))} for x in seq(cert.get('winning_actions'))[:128] if isinstance(x, dict)]}


def concepts_index(root):
    folder = folder_for(root)
    data = obj(read(folder, "observer/concepts.json", {}))
    rows = []
    for e in seq(data.get("examples"))[:128]:
        if not isinstance(e, dict) or not MOMENT.fullmatch(text(e.get("id"))):
            continue
        mid = e["id"]
        if e.get("replay") != f"observer/replays/{mid}.json" or safe(folder, e["replay"]) is None:
            continue
        proof = advantage(e.get("advantage"))
        recog = recognition(e.get('recognition'))
        status = "validated" if proof["supported"] else "changed_decision" if obj(e.get("comparison")).get("changed") else "observed_sequence"
        if recog.get('change') in {'improved_recognition','regressed_recognition'}:
            status = 'recognition_improved' if recog['change'] == 'improved_recognition' else 'recognition_regressed'
        rows.append({"id": mid, "title": text(e.get("title")), "family": text(e.get("concept")),
                     "concept": text(e.get("concept")), "status": status, "description": text(e.get("summary")),
                     "summary": text(e.get("summary")), "source_run": RUN, "source": source(e.get("source")),
                     "phase": "evaluation_examples", "kind": "game_replay", "available_steps": number(e.get("available_steps")),
                     "focus_ply": number(e.get("focus_ply")), "outcome": outcome(e.get("outcome")),
                     "comparison": comparison(e.get("comparison")), "advantage": proof,
                     "recognition": recog,
                     "cards": cards(e.get("cards")), "checkpoint_names": [text(v, 200) for v in seq(e.get("checkpoint_names"))[:8]]})
    return {"format": "lorcana-learning-moments/1", "moments": rows, "requested_run": RUN,
            "updated_at": data.get("updated_at"), "status": data.get("status", "awaiting_examples"),
            "notes": ["Current-run, same-position checkpoint comparisons; no previous experiment is substituted.",
                      "A supported advantage needs paired continuation outcomes or a certified win that the baseline action cannot finish this turn.",
                      "Examples are selected illustrations. They do not establish a population-wide score for a skill."]}


def concept_detail(root, mid):
    if not isinstance(mid, str) or not MOMENT.fullmatch(mid):
        raise ValueError("Invalid repair replay id")
    folder = folder_for(root)
    raw = obj(read(folder, f"observer/replays/{mid}.json", {}))
    if raw.get("format") != "lorcana-concept-replay/1" or raw.get("id") != mid or obj(raw.get("source")).get("run") != RUN:
        raise FileNotFoundError("Repair replay is incomplete")
    frames = raw.get("frames", [])
    if not isinstance(frames, list) or not frames or len(frames) > 2048:
        raise ValueError("Invalid repair frames")
    index = concepts_index(root)
    row = next((x for x in index["moments"] if x["id"] == mid), None)
    if row is None:
        raise FileNotFoundError("Repair replay is not published")
    actions = [{k: a[k] for k in ("ply", "player", "label", "kind", "card", "before_frame", "after_frame", "turn")
                if k in a and type(a[k]) in (str, int, float, bool, type(None))}
               for a in seq(raw.get("actions"))[:2048] if isinstance(a, dict)]
    c = comparison(raw.get("comparison"))
    return {"format": "lorcana-learning-moments/1", **row, "frames": [frame(f) for f in frames], "actions": actions,
            "available_steps": len(frames), "focus_ply": number(raw.get("focus_ply")),
            "setup_ply": number(raw.get("setup_ply")), "effect_ply": number(raw.get("effect_ply")),
            "generated_at": text(raw.get("generated_at")), "comparison": c, "comparisons": [c] if c.get("available") else [],
            "source": source(raw.get("source")), "explanation": text(raw.get("summary")),
            "facts": [text(v) for v in seq(raw.get("facts"))[:32] if isinstance(v, str)],
            "limitations": [text(v) for v in seq(raw.get("limitations"))[:32] if isinstance(v, str)] + index["notes"]}


def apply_repair(root, folder, result, snapshot=None):
    if folder.name != RUN:
        return result
    saved = obj(read(folder, "report.json", {}))
    protocol = obj(read(folder, "protocol.json", {}))
    arms = []
    followup = obj(read(folder, "followup/protocol.json", {}))
    followup_active = safe(folder, "arms/policy_head/status.json") is not None or followup.get("status") == "running"
    active = (*ARMS, FOLLOWUP_ARM) if followup_active else ARMS
    sharp = obj(read(folder, "followup/sharp-protocol.json", {}))
    sharp_active = safe(folder, "arms/sharp_head/status.json") is not None or sharp.get("status") == "running"
    if sharp_active:
        active = (*active, SHARP_ARM)
    for key in active:
        state = obj(read(folder, f"arms/{key}/status.json", {}))
        row = next((a for a in seq(saved.get("arms")) if obj(a).get("id") == key), {})
        observed = obj(read(folder, f"arms/{key}/remote-observation.json", {}))
        epoch = number(observed.get("observed_epoch"))
        fresh = epoch is not None and -5 <= datetime.now(timezone.utc).timestamp() - epoch <= 90
        process = activity_for(folder / "arms" / key, snapshot)
        if fresh:
            process = {"state": "running" if observed.get("owned_child_alive") is True else "not_running",
                       "method": "remote_owned_child_snapshot", "verified_at": datetime.fromtimestamp(epoch, timezone.utc).isoformat()}
        arms.append({**obj(row), "id": key, "name": obj(row).get("name") or ("Best-move targets, preserved value/opening" if key == SHARP_ARM else "Policy repair: retain G8 value/opening" if key == FOLLOWUP_ARM else "Current teacher" if key == "control" else "Clean multi-world teacher"),
                     "evidence_phase": "conditional_followup" if key in (FOLLOWUP_ARM, SHARP_ARM) else "original_comparison", "status": state, "process": process})
    moments = concepts_index(root)
    master = obj(read(folder, "status.json", {}))
    closeout = obj(read(folder, 'CLOSEOUT.json', {}))
    launched = obj(read(folder, "launch.json", {}))
    epoch = number(master.get("deadline_epoch"), number(launched.get("deadline_epoch")))
    deadline = protocol.get("deadline") or (datetime.fromtimestamp(epoch, timezone.utc).isoformat() if epoch is not None else None)
    diag_state = obj(read(folder, 'diagnostics/frozen-opening/status.json', {}))
    diag_observed = obj(read(folder, 'diagnostics/frozen-opening/remote-observation.json', {}))
    diag_epoch = number(diag_observed.get('observed_epoch'))
    diag_fresh = diag_epoch is not None and -5 <= datetime.now(timezone.utc).timestamp() - diag_epoch <= 90
    diag_process = {'state': 'running' if diag_fresh and diag_observed.get('owned_child_alive') is True else 'not_running' if diag_fresh else 'unknown', 'method': 'remote_owned_diagnostic_snapshot'}
    diagnostic = {'status': diag_state, 'process': diag_process, 'progress': obj(read(folder, 'diagnostics/frozen-opening/live-progress.json', {})),
                  'results': [{**obj(read(folder, f'diagnostics/frozen-opening/{key}/score.json', {})), 'arm': key} for key in ARMS]}
    teacher_folder = Path(root).resolve() / 'planner/runs/meta-teacher-check-20261127'
    teacher = {}
    if not teacher_folder.is_symlink() and teacher_folder.resolve().is_relative_to(Path(root).resolve()):
        plan = obj(read(teacher_folder, 'PLAN.json', {}))
        if plan.get('format') == 'lorcana-meta-teacher-quality-check/1':
            teacher = {'run_id': 'meta-teacher-check-20261127', 'plan': plan,
                       'status': obj(read(teacher_folder, 'status.json', {})),
                       'summary': obj(read(teacher_folder, 'summary.json', {})),
                       'progress': obj(read(teacher_folder, 'progress.json', {})),
                       'training': False, 'deck_mutations': False, 'adoption': False}
    margin_folder = Path(root).resolve() / 'planner/runs/meta-margin-repair-20261127'
    margin = {}
    if not margin_folder.is_symlink() and margin_folder.resolve().is_relative_to(Path(root).resolve()):
        margin_plan = obj(read(margin_folder, 'PLAN.json', {}))
        if margin_plan.get('format') == 'lorcana-fixed-meta-margin-repair/1':
            margin = {'run_id': 'meta-margin-repair-20261127', 'plan': margin_plan,
                      'status': obj(read(margin_folder, 'status.json', {})),
                      'result': obj(read(margin_folder, 'result.json', {})),
                      'selection': obj(read(margin_folder, 'selection.json', {})),
                      'progress': obj(read(margin_folder, 'progress.json', {})),
                      'deployment_condition': obj(read(margin_folder, 'deployment-condition.json', {})),
                      'deployment_summary': obj(read(margin_folder, 'deployment-summary.json', {})),
                      'deck_mutations': False, 'new_selfplay_games': 0}
    actor_folder = Path(root).resolve() / 'planner/runs/meta-actor-critic-20261127'
    actor = {}
    if not actor_folder.is_symlink() and actor_folder.resolve().is_relative_to(Path(root).resolve()):
        actor_plan = obj(read(actor_folder, 'PLAN.json', {}))
        if actor_plan.get('format') == 'lorcana-fixed-meta-actor-critic/1':
            actor = {'run_id': 'meta-actor-critic-20261127', 'plan': actor_plan,
                     'status': obj(read(actor_folder, 'status.json', {})),
                     'result': obj(read(actor_folder, 'result.json', {})),
                     'selection': obj(read(actor_folder, 'selection.json', {})),
                     'progress': obj(read(actor_folder, 'progress.json', {})),
                     'deck_mutations': False, 'new_selfplay_games': 0}
    data = {"run_id": RUN, "updated_at": saved.get("updated_at"), "deadline": deadline,
            "deck_mutations": False, "arms": arms, "training": seq(saved.get("training")),
            "followup": followup if followup_active else None,
            "sharp_followup": sharp if sharp_active else None,
            "frozen_opening": diagnostic if diag_state else None,
            "raw_finish": obj(read(folder, 'diagnostics/finish-comparison.json', {})),
            "instinct": obj(read(folder, 'diagnostics/instinct/summary.json', {})),
            "teacher_quality": teacher,
            "margin_repair": margin,
            "actor_critic": actor,
            "closeout": closeout,
            "findings_available": safe(folder, 'FINDINGS.md') is not None,
            "findings_url": '/api/run-findings?id=' + RUN,
            "curves": seq(saved.get("curves")), "gameplay": obj(saved.get("gameplay")),
            "examples": moments["moments"], "report_url": "/api/run-report?id=" + RUN}
    result["repair"] = data
    summary = result["run"]
    summary["deck_search"] = False
    summary["progress"]["activity"] = "Fixed provided meta decks; deck mutations off. Comparing learning targets and actual play against G8."
    phases = [a["status"].get("phase", a["status"].get("stage", "preparing")) for a in arms]
    summary["status"] = ("completed" if closeout.get('stage') == 'complete_no_promotion' else
                         "running" if diag_process['state'] == 'running' else
                         "completed" if master.get("stage") in {"complete", "completed"} else
                         "evidence_pending" if master.get("stage") == "evidence_pending" else
                         "stopped" if master.get("stage") in TERMINAL else
                         "running" if any(a["process"].get("state") == "running" for a in arms) else "preparing")
    states = [a["process"].get("state") for a in arms]
    if diag_state:
        states.append(diag_process['state'])
    summary["process"] = {"state": "running" if "running" in states else "not_running" if all(x == "not_running" for x in states) else "unknown",
                          "method": "repair_arm_snapshots", "arms": {a["id"]: a["process"] for a in arms}}
    if closeout.get('stage') == 'complete_no_promotion':
        summary['process'] = {'state': 'not_running', 'method': 'verified_completed_closeout'}
    if saved.get("updated_at"):
        summary["updated_at"] = saved["updated_at"]
    result.setdefault("capabilities", {}).update(current_repair=True, current_replays=bool(moments["moments"]),
                                                  deck_evolution=False, training_interaction_hypotheses=False)
    return result


def run_report(root):
    p = safe(folder_for(root), "REPORT.md")
    if p is None:
        raise FileNotFoundError("Repair report not published")
    with p.open("rb") as stream:
        data = stream.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise ValueError("Repair report exceeds presentation limit")
    return data


def findings_report(root):
    p = safe(folder_for(root), 'FINDINGS.md')
    if p is None:
        raise FileNotFoundError('Findings are not published yet')
    with p.open('rb') as stream:
        data = stream.read(2 * 1024 * 1024 + 1)
    if len(data) > 2 * 1024 * 1024:
        raise ValueError('Findings exceed presentation limit')
    return data
