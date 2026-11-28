#!/usr/bin/env python3
"""One conditional, bounded full actor/external-critic fit and fresh fixed-meta gate.

No self-play, deck mutation, deployment or subsequent run is launched. The
specific deep_multi teacher must pass its completed independent check first.
"""
from __future__ import annotations
import argparse
import importlib.util
import json
import math
import os
from pathlib import Path
import signal
from statistics import NormalDist
import subprocess
import time

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parent / "meta-learning-repair-20261127"
TEACHER = HERE.parent / "meta-teacher-check-20261127"
spec = importlib.util.spec_from_file_location("actor_critic_original_metrics", ORIGINAL / "code/run.py")
BASE = importlib.util.module_from_spec(spec); spec.loader.exec_module(BASE)
spec = importlib.util.spec_from_file_location("actor_critic_model_validation", ORIGINAL / "followup/run.py")
PREVIOUS = importlib.util.module_from_spec(spec); spec.loader.exec_module(PREVIOUS)
Z_ONE_SIDED = NormalDist().inv_cdf(.95)

def load(path): return json.loads(Path(path).read_text())

def teacher_permission(state, result):
    """A stronger single-world teacher cannot substitute for the pinned one."""
    if state.get("stage") != "complete": return False, "teacher_check_not_complete"
    cond, score = result.get("condition", {}), result.get("score", {})
    if cond.get("id") != "deep_multi" or cond.get("a_sims") != 1024 or cond.get("a_redeals") != 4:
        return False, "required_deep_multi_condition_missing"
    lower = score.get("promotion_lower")
    if score.get("valid") is not True or score.get("games") != 576:
        return False, "teacher_check_invalid_or_incomplete"
    if not isinstance(lower, (int, float)) or not math.isfinite(lower) or lower <= .5:
        return False, "deep_multi_teacher_not_demonstrated_stronger"
    matches = [x for x in state.get("results", []) if x.get("condition", {}).get("id") == "deep_multi"]
    if len(matches) != 1 or matches[0] != result:
        return False, "teacher_state_and_score_disagree"
    return True, "completed_deep_multi_family_adjusted_lower_above_half"

def validate_fit(stats):
    t = stats.get("training", {})
    if (stats.get("save_reload_policy_bits_equal") is not True
            or stats.get("save_reload_actor_value_bits_equal") is not True
            or stats.get("init_unchanged") is not True):
        raise RuntimeError("Fit save/reload or initialization invariant failed")
    if (t.get("value_arrays") != ["wv", "bv"] or t.get("value_head_weights_bitwise_equal") is not True
            or t.get("config_unchanged") is not True or t.get("actor_value_invariance") is not False
            or t.get("value_head_sha256_before") != t.get("value_head_sha256_after")
            or not isinstance(t.get("value_head_sha256_before"), str) or len(t["value_head_sha256_before"]) != 64):
        raise RuntimeError("Frozen value-array/config invariant failed; actor values must remain unused")
    if (t.get("passes") != 8 or t.get("value_weight") != 0 or t.get("weight_decay") != 0
            or t.get("residual_decay") != 0 or t.get("residual_drop") != 0
            or t.get("actor_parameters_changed", 0) <= 0 or t.get("shared_parameters_changed", 0) <= 0):
        raise RuntimeError("Fit differs from the full-actor policy-only scope")
    result = {}
    for side in ("start", "end"):
        row = t.get("held_out_" + side, {})
        for key in ("policy_loss", "expected_accuracy"):
            v = row.get(key)
            if type(v) not in (int, float) or not math.isfinite(v) or v < 0 or (key == "expected_accuracy" and v > 1):
                raise RuntimeError("Missing/nonfinite actor validation: " + key)
        if type(row.get("decisions")) is not int or row["decisions"] <= 0:
            raise RuntimeError("No held-out actor decisions")
        result[side] = {k: row[k] for k in ("policy_loss", "expected_accuracy", "decisions")}
    if result["start"]["decisions"] != result["end"]["decisions"]:
        raise RuntimeError("The reserved fitting split changed")
    result["ce_improvement"] = result["start"]["policy_loss"] - result["end"]["policy_loss"]
    result["accuracy_gain_report_only"] = result["end"]["expected_accuracy"] - result["start"]["expected_accuracy"]
    return result

def choose_fit(fits):
    if len(fits) != 3 or {x["lr"] for x in fits} != {.0001, .0003, .001}:
        raise RuntimeError("All three declared learning rates must finish before selection")
    reference = fits[0]["validation"]["start"]
    if any(x["validation"]["start"] != reference for x in fits):
        raise RuntimeError("Fits did not start with identical G8/data validation")
    eligible = [x for x in fits if x["validation"]["ce_improvement"] >= .001 - 1e-12]
    return min(eligible, key=lambda x: (x["validation"]["end"]["policy_loss"], x["lr"])) if eligible else None

def promoted(score):
    point, lower = score.get("score"), score.get("promotion_lower")
    return (score.get("valid") is True and score.get("games") == 4032
            and isinstance(point, (int, float)) and math.isfinite(point) and .52 <= point <= 1
            and isinstance(lower, (int, float)) and math.isfinite(lower) and .5 < lower <= 1)

def validate_runtime_provenance(summary, init, encoder, actor=None):
    header, binary = PREVIOUS.model_paths(init)
    model = load(header)
    expected = {'net_file': str(init), 'net_sha256': BASE.digest(header),
                'bin_sha256': BASE.digest(binary), 'encoder_sha256': BASE.digest(encoder)}
    az = summary.get('settings', {}).get('az', {})
    guard = az.get('immediate_win_guard', {})
    if (guard.get('enabled') is not True or guard.get('version') != 'certified-winning-turn/2'
            or guard.get('max_nodes') != 1024 or guard.get('max_depth') != 32
            or az.get('sims') != 64 or az.get('cpuct') != .75):
        raise RuntimeError('Runtime search/guard differs from the declared public-bot setting')
    for side in ('a', 'b'):
        identity = summary.get('sides', {}).get(side, {})
        critic = identity.get('value_scorer', {})
        opening = identity.get('mulligan_scorer', {})
        if any(critic.get(k) != v for k,v in expected.items()):
            raise RuntimeError('Runtime did not use the pinned external G8 critic on side '+side)
        if critic.get('extra_hidden_information') is not False or critic.get('graph_sha256') != model.get('graph_sha256'):
            raise RuntimeError('Runtime critic graph/knowledge provenance differs')
        if any(opening.get(k) != v for k,v in expected.items()):
            raise RuntimeError('Runtime did not use the pinned G8 opening chooser on side '+side)
        if actor is not None:
            policy_path = actor if side == 'a' else init
            if identity.get('scorer', {}).get('bin_sha256') != BASE.digest(PREVIOUS.model_paths(policy_path)[1]):
                raise RuntimeError('Runtime actor policy identity differs on side '+side)
    return True

class ActorCritic(BASE.Runner):
    def __init__(self, args):
        self.a = args; self.a.arm = "full_actor_g8_critic"; self.root = HERE; self.out = HERE
        self.protocol = load(HERE / "PLAN.json")
        expected = {"format": "lorcana-fixed-meta-actor-critic/1", "deck_mutations": False, "deck_search": False, "automatic_long_run": False,
                    "automatic_deployment": False, "batch": 512,
                    "no_new_selfplay": True, "new_selfplay_games": 0, "max_seconds": 1800,
                    "gate_reserve_seconds": 720, "passes": 8, "gate_games": 4032,
                    "gate_sims": 64, "cpuct": .75, "value_arrays": ["wv", "bv"],
                    "weight_decay": 0, "residual_decay": 0, "residual_drop": 0, "value_weight": 0,
                    "learning_rates": [.0001, .0003, .001], "winning_turn_guard": True,
                    "winning_turn_nodes": 1024, "winning_turn_depth": 32}
        if any(self.protocol.get(k) != v for k, v in expected.items()): raise RuntimeError("Pinned full-actor plan differs from bounded scope")
        self.started = time.time(); self.deadline = self.started + 1800
        if args.deadline is not None: self.deadline = min(self.deadline, args.deadline)
        self.training_deadline = self.deadline - 720
        if self.training_deadline <= self.started: raise RuntimeError("No fitting budget before the 12-minute gate reserve")
        self.init = Path(self.protocol["initial_checkpoint"])
        if self.init.resolve() != (ORIGINAL / "assets/g8/net-008.json").resolve(): raise RuntimeError("Unexpected initialization")
        for key in ("external_critic_checkpoint", "opening_checkpoint"):
            if Path(self.protocol.get(key, "")).resolve() != self.init.resolve(): raise RuntimeError("Only frozen G8 may supply value/opening decisions")
        self.encoder = ORIGINAL / "assets/encoder.json"; self.binary = HERE / "bin/cardnet_actor_repair"
        self.eval_binary = HERE / "bin/eval_games"; self.gate_tasks = HERE / "gate/tasks.jsonl"
        self.source = ORIGINAL / "arms/clean_multi/gen-001/selfplay"
        self.stop_requested = False; self.child = None; self.awake = None; self.manifest_sha = None
        with (HERE / "launch.json").open("x") as f:
            json.dump({"pid": os.getpid(), "started_epoch": self.started, "deadline_epoch": self.deadline,
                       "training_deadline_epoch": self.training_deadline, "plan_sha256": BASE.digest(HERE / "PLAN.json")}, f, indent=2); f.write("\n")
        self.state = {"format": "lorcana-meta-actor-critic-status/1", "pid": os.getpid(), "started_at": BASE.stamp(),
                      "deadline_epoch": self.deadline, "training_deadline_epoch": self.training_deadline,
                      "deck_mutations": False, "deck_search": False, "new_selfplay_games": 0,
                      "fits_completed": 0, "fits": [], "promotion": False, "best": str(self.init),
                      "automatic_deployment": False, "automatic_long_run": False, "child_pid": None}
        for sig in (signal.SIGTERM, signal.SIGINT): signal.signal(sig, self.on_signal)
        self.write("ready")

    def condition(self):
        try:
            state, result = load(TEACHER / "status.json"), load(TEACHER / "deep_multi/score.json")
        except (OSError, ValueError): return False, "teacher_check_unavailable", None
        allowed, reason = teacher_permission(state, result)
        return allowed, reason, result

    def prepare_inputs(self):
        BASE.verify_inputs(ORIGINAL)
        teacher_plan = load(TEACHER / "PLAN.json")
        if teacher_plan.get("checkpoint") != str(self.init) or teacher_plan.get("b_sims") != 64 or teacher_plan.get("cpuct_both") != 1.5:
            raise RuntimeError("Teacher check did not use the pinned G8 comparison")
        teacher_files = load(TEACHER / "input-manifest.json").get("files", {})
        if not isinstance(teacher_files, dict) or not teacher_files: raise RuntimeError("Teacher frozen input manifest is absent")
        for name, expected in teacher_files.items():
            if BASE.digest(Path(name)) != expected: raise RuntimeError("Teacher check frozen input changed: " + name)
        BASE.validate_selfplay(load(self.source / "summary.json"), 768)
        self.records = sorted(self.source.glob("obs-*.cnr"))
        if len(self.records) != 8 or any(p.is_symlink() or not p.is_file() or p.stat().st_size == 0 or p.resolve().parent != self.source.resolve() for p in self.records):
            raise RuntimeError("All eight completed original clean CNR shards are required")
        tasks = BASE.assert_fixed_tasks(ORIGINAL, self.gate_tasks, "promotion_gate")
        if len(tasks) * 2 != 4032: raise RuntimeError("Fresh gate needs exactly 4,032 games")
        fresh = {x["pair"] for x in tasks}
        for path in (ORIGINAL / "tasks/gen-001/tasks.jsonl", ORIGINAL / "gate/tasks.jsonl",
                     ORIGINAL / "followup/gate/tasks.jsonl", ORIGINAL / "followup/sharp-gate/tasks.jsonl", TEACHER / "tasks.jsonl"):
            if path.exists() and fresh & {x["pair"] for x in BASE.rows(path)}: raise RuntimeError("Fresh gate reuses earlier deal seeds")
        if min(fresh) != 96_300_000_000: raise RuntimeError("Unexpected fresh gate seed block")
        PREVIOUS.model_paths(self.init)
        files = [HERE / "PLAN.json", Path(__file__).resolve(), self.binary, self.eval_binary, self.gate_tasks,
                 ORIGINAL / "input-manifest.json", ORIGINAL / "code/run.py", ORIGINAL / "followup/run.py",
                 ORIGINAL / "data/bank-train.json", self.encoder, self.encoder.with_suffix(".bin"),
                 self.source / "summary.json", *PREVIOUS.model_paths(self.init), *self.records,
                 TEACHER / "PLAN.json", TEACHER / "input-manifest.json", TEACHER / "status.json",
                 TEACHER / "summary.json", TEACHER / "deep_multi/score.json"]
        files += [Path(name) for name in teacher_files]
        self.pinned_files = sorted(set(files))
        value = {"format": "lorcana-meta-actor-critic-inputs/1", "files": self.input_entries(),
                 "source": "Only original completed clean self-play CNR and G8; no gate or diagnostic records", "deck_mutations": False}
        path = HERE / "input-manifest.json"
        if path.exists():
            if load(path) != value: raise RuntimeError("Pre-existing frozen actor/critic inputs differ")
        else:
            with path.open("x") as f: json.dump(value, f, indent=2); f.write("\n")
        self.manifest_sha = BASE.digest(path); self.write(input_manifest_sha256=self.manifest_sha)

    def input_entries(self):
        return [{"file": str(p.resolve()), "sha256": BASE.digest(p), "bytes": p.stat().st_size} for p in self.pinned_files]

    def verify_actor_inputs(self):
        BASE.verify_inputs(ORIGINAL)
        if load(HERE / "input-manifest.json")["files"] != self.input_entries(): raise RuntimeError("Frozen actor/critic inputs changed")

    def fit_command(self, lr, folder):
        return [self.binary, "--init", self.init, "--data", *self.records, "--out", folder / "net.json",
                "--stats", folder / "stats.json", "--passes", 8, "--lr", lr,
                "--threads", self.a.workers, "--seed", 20261127, "--batch", 512, "--held-out-every", 20]

    def gate_command(self, checkpoint, folder):
        return [self.eval_binary, "--tasks", self.gate_tasks, "--out", folder, "--workers", self.a.workers,
                "--encoder", self.encoder, "--a", "az", "--a-net", checkpoint, "--a-encoder", self.encoder,
                "--a-redeal", "known", "--a-value-net", self.init, "--a-mulligan", "value", "--a-mulligan-net", self.init, "--name-a", "full_actor_g8_critic",
                "--b", "az", "--b-net", self.init, "--b-encoder", self.encoder, "--b-redeal", "known",
                "--b-mulligan", "value", "--b-value-net", self.init, "--b-mulligan-net", self.init, "--name-b", "frozen-G8",
                "--az-sims", 64, "--az-cpuct", .75, "--az-fpu", .2, "--max-plies", 3000,
                "--winning-turn-nodes", 1024, "--winning-turn-depth", 32]

    def finish_without_gate(self, status, reason, **extra):
        result = {"format": "lorcana-meta-actor-critic-result/1", "status": status, "reason": reason, "promotion": False,
                  "gate_opened": False, "best": str(self.init), "deck_mutations": False, "new_selfplay_games": 0,
                  "website_deployment": False, "next_run": None, **extra}
        BASE.atomic(HERE / "result.json", result); self.write("complete", result=result, reason=reason, finished_at=BASE.stamp())

    def run(self):
        try:
            self.check(self.training_deadline)
            allowed, reason, teacher = self.condition()
            self.write(teacher_condition={"allowed": allowed, "reason": reason, "result": teacher})
            if not allowed:
                self.finish_without_gate("teacher_condition_not_met", reason); return
            self.prepare_inputs()
            self.awake = subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())], stdin=subprocess.DEVNULL,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.write(caffeinate_pid=self.awake.pid)
            fits = []
            for lr, label in zip(self.protocol["learning_rates"], ("lr-1e-4", "lr-3e-4", "lr-1e-3")):
                self.verify_actor_inputs(); folder = HERE / "fits" / label
                self.process(self.fit_command(lr, folder), "fitting_" + label, self.training_deadline, folder / "fit.log")
                stats = load(folder / "stats.json"); validation = validate_fit(stats)
                if stats.get("init") != str(self.init) or stats["training"].get("lr") != lr: raise RuntimeError("Unexpected fit initialization/LR")
                if stats.get('init_sha256') != BASE.digest(self.init) or stats.get('init_bin_sha256') != BASE.digest(PREVIOUS.model_paths(self.init)[1]):
                    raise RuntimeError('Fit initialization fingerprints differ')
                recorded = {str(Path(x["file"]).resolve()): x["sha256"] for x in stats.get("data", [])}
                if recorded != {str(p.resolve()): BASE.digest(p) for p in self.records}: raise RuntimeError("Fit read undeclared CNR data")
                checkpoint = folder / "net.json"; PREVIOUS.model_paths(checkpoint)
                fits.append({"lr": lr, "checkpoint": str(checkpoint), "stats": str(folder / "stats.json"), "validation": validation})
                self.write(fits=fits, fits_completed=len(fits))
            selected = choose_fit(fits)
            BASE.atomic(HERE / "selection.json", {"fits": fits, "selected": selected, "used_match_results": False, "rule": self.protocol["selection"]})
            if selected is None:
                self.finish_without_gate("no_ce_improvement", "No fit reduced held-out policy CE by at least .001", fits=fits); return
            self.verify_actor_inputs(); checkpoint = Path(selected["checkpoint"])
            self.write("fit_selected", checkpoint=str(checkpoint), selected_fit=selected)
            gate = HERE / "eval/gate"
            self.process(self.gate_command(checkpoint, gate), "promotion_gate", self.deadline, HERE / "eval/gate.log")
            BASE.PROMOTION_Z = Z_ONE_SIDED; score = BASE.score_eval(gate, self.gate_tasks)
            validate_runtime_provenance(score.get('summary', {}), self.init, self.encoder, checkpoint)
            score.update(promotion_z=Z_ONE_SIDED, promotion_alpha_one_sided=.05, minimum_point_score=.52, frozen_opening_checkpoint=str(self.init), external_critic_checkpoint=str(self.init), winning_turn_guard=True)
            BASE.atomic(gate / "score.json", score)
            if score.get("valid") is not True or score.get("games") != 4032: raise RuntimeError("Invalid/incomplete actor/critic gate; retain G8")
            passed = promoted(score)
            result = {"format": "lorcana-meta-actor-critic-result/1", "status": "complete", "score": score, "promotion": passed,
                      "selected_fit": selected, "fits": fits, "checkpoint": str(checkpoint), "best": str(checkpoint if passed else self.init),
                      "teacher_condition": teacher, "external_critic_checkpoint": str(self.init), "actor_value_used": False, "winning_turn_guard": True, "deck_mutations": False, "new_selfplay_games": 0,
                      "website_deployment": False, "automatic_long_run": False, "next_run": None}
            BASE.atomic(HERE / "result.json", result)
            BASE.atomic(HERE / "best.json", {"path": result["best"], "published": False, "promotion": passed})
            self.write("complete", evaluation=score, promotion=passed, best=result["best"], finished_at=BASE.stamp())
        except BASE.Stop as e:
            self.write("stopped", stop_reason=str(e), finished_at=BASE.stamp())
        except Exception as e:
            self.write("error", error=str(e), finished_at=BASE.stamp()); raise
        finally:
            self.terminate_child()
            if self.awake is not None and self.awake.poll() is None:
                self.awake.terminate()
                try: self.awake.wait(timeout=3)
                except subprocess.TimeoutExpired: self.awake.kill(); self.awake.wait()

def main():
    p = argparse.ArgumentParser(description=__doc__); p.add_argument("--workers", type=int, default=8); p.add_argument("--deadline", type=float)
    a = p.parse_args()
    if not 1 <= a.workers <= 8: p.error("one to eight workers required")
    ActorCritic(a).run()

if __name__ == "__main__": main()
