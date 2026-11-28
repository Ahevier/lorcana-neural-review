#!/usr/bin/env python3
"""One bounded fixed-meta arm: self-play, fit, fresh paired gate; never deck search.

An arm is launched exactly once. Both arms read identical immutable task files;
they own separate records, networks and process groups. No implicit resume,
second generation, website deployment or follow-on run is permitted here.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import statistics
import subprocess
import time

RUN = Path(__file__).resolve().parent.parent
PROMOTION_Z = 1.959963984540054  # one-sided alpha .025 per arm, two planned arms
WITHHELD = {"Amber/Sapphire", "Amethyst/Emerald", "Ruby/Steel"}


def stamp(): return datetime.now(timezone.utc).isoformat()


def load(path): return json.loads(Path(path).read_text())


def rows(path):
    with Path(path).open() as stream:
        return [json.loads(line) for line in stream if line.strip()]


def atomic(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def rooted(root, name):
    p = (root / name).resolve()
    if not p.is_relative_to(root): raise ValueError("Input path escaped its isolated run")
    return p


def verify_inputs(root):
    manifest = load(root / "input-manifest.json")
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        raise RuntimeError("A nonempty frozen input manifest is required")
    names = set()
    for row in files:
        path = rooted(root, row["file"])
        if not path.is_file() or digest(path) != row["sha256"]:
            raise RuntimeError("Frozen input changed: " + row["file"])
        names.add(row["file"])
    required = {"protocol.json", "code/run.py", "data/bank-train.json", "tasks/gen-001/tasks.jsonl", "gate/tasks.jsonl",
                "assets/g8/net-008.json", "assets/g8/net-008.bin", "assets/encoder.json", "assets/encoder.bin",
                "bin/az_selfplay", "bin/cardnet_train", "bin/eval_games"}
    if not required <= names: raise RuntimeError("The frozen manifest omits required inputs")
    return digest(root / "input-manifest.json")


def assert_fixed_tasks(root, tasks, role):
    """Every task must be an unchanged provided source list on a training pair."""
    bank = load(root / "data/bank-train.json")
    allowed = {d["name"]: (d["ink_pair"], d["cards"]) for d in bank["decks"]}
    pairs = {d["ink_pair"] for d in bank["decks"]}
    if len(pairs) != 12 or pairs & WITHHELD: raise RuntimeError("Invalid fixed training bank")
    tasks = rows(tasks); seen = set(); starts = defaultdict(set)
    for task in tasks:
        deal = task.get("deal", {})
        if deal.get("role") != role: raise RuntimeError("Task role does not match its declared stage")
        for side in (0, 1):
            name = deal["decks"][side]
            if name not in allowed or allowed[name] != (deal["ink_pairs"][side], task["decks"][side]):
                raise RuntimeError("A task mutated or replaced a provided deck")
        key = (task["pair"], task["start"])
        if key in seen: raise RuntimeError("Duplicate task cell")
        seen.add(key); starts[task["pair"]].add(task["start"])
    if not tasks or any(v != {0, 1} for v in starts.values()):
        raise RuntimeError("Every deal requires both starting players")
    return tasks


def cluster_stats(records):
    groups = defaultdict(list)
    for row in records: groups[str(row["pair"])].append(row["score"])
    cluster_means = [statistics.mean(v) for v in groups.values()]
    score = statistics.mean(r["score"] for r in records) if records else .5
    se = statistics.stdev(cluster_means) / math.sqrt(len(cluster_means)) if len(cluster_means) > 1 else .5
    return {"games": len(records), "clusters": len(groups), "score": score,
            "lower": max(0, score - 1.96 * se), "upper": min(1, score + 1.96 * se),
            "promotion_lower": max(0, score - PROMOTION_Z * se),
            "cluster_sizes": sorted({len(v) for v in groups.values()})}


def score_eval(out, tasks):
    summary, task_rows = load(out / "summary.json"), rows(tasks)
    expected = {(t["pair"], int(t["start"]), side) for t in task_rows for side in (0, 1)}
    lookup = {str(t["pair"]): t for t in task_rows}
    cells = set(); records = []; by_pair = defaultdict(list); by_start = defaultdict(list); bad = 0
    for path in sorted(out.glob("eval-*.jsonl")):
        for game in rows(path):
            if game.get("status") != "completed" or game.get("verified") is not True:
                bad += 1; continue
            pair = game.get("pair", game.get("seed"))
            side = int(game["a_seat"]); start = int(game.get("starting_player", game.get("start", 0)))
            cell = (pair, start, side)
            if cell in cells: bad += 1; continue
            cells.add(cell)
            if game.get("winner_side") in ("a", "b"):
                score = float(game["winner_side"] == "a")
            elif game.get("outcome") == "draw": score = .5
            else: bad += 1; continue
            row = {"pair": pair, "score": score}; records.append(row)
            task = lookup.get(str(pair))
            if task is None: bad += 1; continue
            by_pair[task["deal"]["ink_pairs"][side]].append(row)
            by_start["first" if side == start else "second"].append(row)
    result = cluster_stats(records)
    valid = not (bad or summary.get("errors") or summary.get("unfinished") or summary.get("verify", {}).get("failed"))
    result.update(valid=valid and cells == expected and result["cluster_sizes"] == [4],
                  invalid_rows=bad, expected_games=len(expected), summary=summary,
                  by_ink_pair={k: cluster_stats(v) for k, v in sorted(by_pair.items())},
                  by_starting_seat={k: cluster_stats(v) for k, v in sorted(by_start.items())},
                  uncertainty="Paired-deal cluster means; all four pilot-role/starting-seat cells required")
    return result


class Stop(Exception): pass


class Runner:
    def __init__(self, args):
        self.a = args; self.root = args.run_root.resolve(); self.out = self.root / "arms" / args.arm
        self.protocol = load(self.root / "protocol.json"); self.settings = self.protocol["settings"]
        if self.protocol.get("deck_mutations") is not False:
            raise RuntimeError("Deck mutations must be explicitly disabled")
        if int(self.settings.get("generations", self.protocol.get("comparison", {}).get("generations", 1))) != 1 or int(self.settings["selfplay_games"]) != 768:
            raise RuntimeError("This bounded repair permits one generation and 768 self-play games per arm")
        options = {x["id"]: x for x in self.protocol["arms"]}
        self.arm = options[args.arm]
        if set(options) != {"control", "clean_multi"}: raise RuntimeError("Only the two pinned arms are allowed")
        expected = {"control": (1, .25), "clean_multi": (4, 0.)}[args.arm]
        if (self.arm["redeals"], self.arm["eps"]) != expected:
            raise RuntimeError("Arm teacher settings differ from the declared comparison")
        self.manifest_sha = verify_inputs(self.root)
        paths = self.protocol.get("paths", {})
        self.init = rooted(self.root, paths.get("init", "assets/g8/net-008.json"))
        self.encoder = rooted(self.root, paths.get("encoder", "assets/encoder.json"))
        self.bin = rooted(self.root, paths.get("bin_dir", "bin"))
        self.tasks = self.root / "tasks/gen-001/tasks.jsonl"; self.gate_tasks = self.root / "gate/tasks.jsonl"
        if len(assert_fixed_tasks(self.root, self.tasks, "training")) != 768:
            raise RuntimeError("Expected 768 self-play tasks")
        if len(assert_fixed_tasks(self.root, self.gate_tasks, "promotion_gate")) * 2 != 4032:
            raise RuntimeError("Expected 4,032 gate games")
        if {x["pair"] for x in rows(self.tasks)} & {x["pair"] for x in rows(self.gate_tasks)}:
            raise RuntimeError("Training and promotion deal seeds overlap")
        self.started = time.time(); self.deadline = min(float(args.deadline), self.started + min(5400, float(self.settings.get("max_seconds", 5400))))
        if self.deadline <= self.started: raise RuntimeError("The fixed deadline has passed")
        self.training_deadline = self.deadline - float(self.settings.get("reserve_seconds", 1800))
        if self.training_deadline <= self.started: raise RuntimeError("No bounded training time remains before evaluation reserve")
        self.stop_requested = False; self.child = None; self.awake = None
        self.out.mkdir(parents=True, exist_ok=True)
        # Atomic exclusive launch identity, never resume or overwrite an earlier run.
        with (self.out / "launch.json").open("x") as stream:
            json.dump({"pid": os.getpid(), "arm": args.arm, "at": stamp(), "deadline_epoch": self.deadline,
                       "input_manifest_sha256": self.manifest_sha}, stream, indent=2)
            stream.write("\n")
        self.state = {"format": "lorcana-fixed-meta-repair-status/1", "arm": args.arm,
                      "pid": os.getpid(), "started_at": stamp(), "deadline_epoch": self.deadline,
                      "training_deadline_epoch": self.training_deadline, "deck_mutations": False,
                      "generations_planned": 1, "completed_generations": 0, "selfplay_completed": 0,
                      "selfplay_planned": 768, "init": str(self.init), "best": str(self.init),
                      "checkpoint": None, "evaluation": None, "promotion": False,
                      "child_pid": None, "input_manifest_sha256": self.manifest_sha}
        for sig in (signal.SIGTERM, signal.SIGINT): signal.signal(sig, self.on_signal)
        self.write("ready")
        atomic(self.out / "best.json", {"path": str(self.init), "reason": "Frozen G8; no candidate has passed its fresh gate", "published": False})

    def on_signal(self, *_): self.stop_requested = True

    def write(self, stage=None, **updates):
        if stage: self.state["stage"] = stage
        self.state.update(updates, updated_at=stamp(), updated_epoch=time.time())
        atomic(self.out / "status.json", self.state)

    def event(self, kind, **data):
        row = {"schema": "lorcana-discovery-event/1", "kind": kind, "type": kind,
               "event_id": f"{self.a.arm}-{time.time_ns()}", "at": stamp(), "arm": self.a.arm,
               "phase": "training", "data": data, **data}
        with (self.out / "events.jsonl").open("a") as f: f.write(json.dumps(row) + "\n")

    def stop_reason(self, deadline):
        if self.stop_requested: return "signal received"
        if (self.root / "STOP").exists() or (self.out / "STOP").exists(): return "STOP file"
        if time.time() >= deadline: return "deadline reached"
        return None

    def on_ac(self):
        x = subprocess.run(["/usr/bin/pmset", "-g", "batt"], capture_output=True, text=True, timeout=5)
        if x.returncode: raise RuntimeError("Cannot verify AC power")
        return "AC Power" in x.stdout

    def check(self, deadline):
        reason = self.stop_reason(deadline)
        if reason: raise Stop(reason)
        if not self.on_ac(): raise Stop("AC power disconnected")

    def terminate_child(self):
        if self.child is None or self.child.poll() is not None: return
        try: os.killpg(self.child.pid, signal.SIGTERM)
        except ProcessLookupError: pass
        try: self.child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try: os.killpg(self.child.pid, signal.SIGKILL)
            except ProcessLookupError: pass
            self.child.wait(timeout=5)

    def process(self, cmd, stage, deadline, log):
        self.check(deadline); self.event("stage_started", stage=stage, command=[str(x) for x in cmd])
        log.parent.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy(); env["CARDNET_RESIDUAL"] = "on"; env["PYTHONUNBUFFERED"] = "1"
        with log.open("a") as f:
            f.write(stamp() + " " + json.dumps([str(x) for x in cmd]) + "\n"); f.flush()
            self.child = subprocess.Popen([str(x) for x in cmd], cwd=self.root, stdin=subprocess.DEVNULL,
                                           stdout=f, stderr=subprocess.STDOUT, env=env, start_new_session=True)
            self.write(stage, child_pid=self.child.pid, command=[str(x) for x in cmd], stage_started_epoch=time.time())
            try:
                last_ac = 0.
                while self.child.poll() is None:
                    reason = self.stop_reason(deadline)
                    if reason: raise Stop(reason)
                    now = time.time()
                    if now - last_ac >= 10:
                        self.check(deadline); last_ac = now; self.write()
                    time.sleep(.5)
                if self.child.returncode: raise RuntimeError(f"{stage} exited {self.child.returncode}; inspect {log}")
            finally:
                self.terminate_child(); self.child = None; self.write(child_pid=None)
        self.event("stage_completed", stage=stage)

    def selfplay_command(self, out):
        return [self.bin / "az_selfplay", "--tasks", self.tasks, "--out", out, "--net", self.init,
                "--encoder", self.encoder, "--workers", self.a.workers, "--sims", self.settings["training_sims"],
                "--fast-sims", 0, "--full-prob", 1, "--cpuct", 1.5, "--fpu", .2, "--alpha", 1,
                "--eps", self.arm["eps"], "--redeal", "known", "--redeals", self.arm["redeals"],
                "--temp-moves", 15, "--mulligan", "value", "--max-plies", 3000,
                "--made-by", "Fixed provided meta decks; bounded target-teacher repair; no mutation"]

    def train_command(self, data, out, stats):
        s = self.settings
        return [self.bin / "cardnet_train", "--init", self.init, "--out", out, "--data", data,
                "--stats", stats, "--passes", s["passes"], "--batch", s["batch"], "--lr", s["lr"],
                "--wd", s["wd"], "--q-weight", s["q_weight"], "--value-weight", s.get("value_weight", 1),
                "--threads", self.a.workers, "--seed", 20261127, "--held-out-every", 20,
                "--residual-decay", s["residual_decay"], "--residual-drop", s["residual_drop"],
                "--generation", 1, "--made-by", f"Bounded fixed-meta target repair: {self.a.arm}; no deployment"]

    def eval_command(self, candidate, out):
        return [self.bin / "eval_games", "--tasks", self.gate_tasks, "--out", out,
                "--workers", self.a.workers, "--encoder", self.encoder,
                "--a", "az", "--a-net", candidate, "--a-encoder", self.encoder,
                "--a-redeal", "known", "--a-mulligan", "value", "--name-a", self.a.arm,
                "--b", "az", "--b-net", self.init, "--b-encoder", self.encoder,
                "--b-redeal", "known", "--b-mulligan", "value", "--name-b", "frozen-G8",
                "--az-sims", 64, "--az-cpuct", .75, "--az-fpu", .2, "--max-plies", 3000]

    def run(self):
        try:
            self.check(self.training_deadline)
            self.awake = subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())],
                                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.write(caffeinate_pid=self.awake.pid)
            generation = self.out / "gen-001"; selfplay = generation / "selfplay"
            self.process(self.selfplay_command(selfplay), "selfplay", self.training_deadline, generation / "selfplay.log")
            summary = load(selfplay / "summary.json")
            validate_selfplay(summary, 768)
            self.write(selfplay_completed=summary["games"], selfplay=summary)
            checkpoint = self.out / "checkpoints/net-001.json"; stats = generation / "train.stats.json"
            self.process(self.train_command(selfplay, checkpoint, stats), "fitting", self.training_deadline, generation / "train.log")
            self.write(completed_generations=1, checkpoint=str(checkpoint), training=load(stats))
            verify_inputs(self.root)
            eval_out = self.out / "eval/gate"
            self.process(self.eval_command(checkpoint, eval_out), "promotion_gate", self.deadline, self.out / "eval/gate.log")
            score = score_eval(eval_out, self.gate_tasks)
            atomic(eval_out / "score.json", score)
            if not score["valid"] or score["games"] != 4032:
                raise RuntimeError("Incomplete or invalid gate; no model can be promoted")
            passed = score["promotion_lower"] > .5
            result = {"format": "lorcana-fixed-meta-repair-result/1", "arm": self.a.arm, "at": stamp(),
                      "checkpoint": str(checkpoint), "incumbent": str(self.init), "score": score,
                      "promotion": passed, "promotion_z": PROMOTION_Z,
                      "promotion_alpha_one_sided": .025, "deck_mutations": False,
                      "website_deployment": False, "next_run": None,
                      "claim": "Playing strength gate only; gameplay skill improvements need separate paired replay evidence."}
            atomic(self.out / "result.json", result)
            if passed:
                atomic(self.out / "best.json", {"path": str(checkpoint), "reason": "Complete fresh paired gate; adjusted lower bound >50%",
                                                "score": score, "published": False})
            self.write("complete", evaluation=score, promotion=passed,
                       best=str(checkpoint if passed else self.init), finished_at=stamp())
            self.event("arm_complete", promotion=passed, score=score)
        except Stop as e:
            self.write("stopped", stop_reason=str(e), finished_at=stamp())
            self.event("arm_stopped", reason=str(e))
        except Exception as e:
            self.write("error", error=str(e), finished_at=stamp())
            self.event("arm_error", error=str(e)); raise
        finally:
            self.terminate_child()
            if self.awake is not None and self.awake.poll() is None:
                self.awake.terminate()
                try: self.awake.wait(timeout=3)
                except subprocess.TimeoutExpired: self.awake.kill(); self.awake.wait()


def validate_selfplay(summary, expected):
    if summary.get("games") != expected or summary.get("completed", 0) + summary.get("draws", 0) != expected:
        raise RuntimeError("Incorrect or incomplete self-play count")
    if summary.get("errors") or summary.get("ply_limit") or summary.get("verify_failed"):
        raise RuntimeError("Self-play errors or replay failures; no fitting")
    if summary.get("decisions_recorded", 0) <= 0: raise RuntimeError("No searched decisions were recorded")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run-root", type=Path, default=RUN)
    p.add_argument("--arm", required=True, choices=("control", "clean_multi"))
    p.add_argument("--deadline", required=True, type=float)
    p.add_argument("--workers", type=int, default=8)
    a = p.parse_args()
    if not 1 <= a.workers <= 8: p.error("Use one to eight workers")
    Runner(a).run()


if __name__ == "__main__": main()
