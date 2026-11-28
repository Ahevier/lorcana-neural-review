#!/usr/bin/env python3
"""AC-only persistent queue of bounded diagnostic jobs; no long-run launcher.

Queue protocol: write a complete JSON to a temporary file, then rename it into
queue/pending/ID.json. Fields: id, kind (read_only|evaluation|short_training),
argv (no shell), cwd, timeout_seconds (1..1800), immutable_inputs ({absolute
file: sha256}), deck_mutations:false, deck_search:false, promote:false.
short_training also requires training_permission (a pinned JSON with this job's
ID and approved:true); this is scoped permission, not checkpoint promotion.
Include every executable, imported source, model, manifest, and data input in
immutable_inputs. Each executable/script argument that is an existing file is
required to be pinned. Jobs must write only beneath their designated outputs.

No source editing commands, shell commands, automatic retries, automatic
checkpoint promotion or long training are supported. Long training requires a
different launcher after the main session accepts a fresh paired G8 win.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
import uuid

FORMAT = "lorcana-air-bounded-supervisor/1"
KINDS = {"read_only", "evaluation", "short_training"}
MAX_SECONDS = 1800


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp-" + uuid.uuid4().hex)
    with temp.open("x") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def load(path):
    return json.loads(Path(path).read_text())


def validate_job(job):
    if not isinstance(job, dict):
        raise ValueError("Job must be an object")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", job.get("id", "")):
        raise ValueError("Invalid job ID")
    if job.get("kind") not in KINDS:
        raise ValueError("Only bounded diagnosis, evaluation, or permitted short training")
    for flag in ("deck_mutations", "deck_search", "promote"):
        if job.get(flag) is not False:
            raise ValueError(flag + " must be explicitly false")
    seconds = job.get("timeout_seconds")
    if type(seconds) not in (int, float) or not math.isfinite(seconds) or not 1 <= seconds <= MAX_SECONDS:
        raise ValueError("Every job needs a finite hard timeout of 1..1800 seconds")
    argv = job.get("argv")
    if not isinstance(argv, list) or not argv or any(not isinstance(v, str) or not v or "\0" in v for v in argv):
        raise ValueError("argv must be a nonempty list of strings")
    executable = Path(argv[0])
    if not executable.is_absolute() or not executable.is_file():
        raise ValueError("Executable must be an existing absolute file")
    if executable.name in {"sh", "bash", "zsh", "fish", "osascript", "env", "sudo", "ssh", "rsync", "git", "rm", "cp", "mv", "launchctl"}:
        raise ValueError("Queue supports direct diagnostic programs, not shell/system mutators")
    if executable.name.startswith("python") and any(v in {"-c", "-m", "-"} for v in argv[1:]):
        raise ValueError("Python jobs must use a pinned script file")
    cwd = Path(job.get("cwd", ""))
    if not cwd.is_absolute() or not cwd.is_dir():
        raise ValueError("cwd must be an existing absolute directory")
    files = job.get("immutable_inputs")
    if not isinstance(files, dict) or not files:
        raise ValueError("Pin all executable/source/model/data input hashes")
    canonical_files = {}
    for name, digest in files.items():
        path = Path(name)
        if not path.is_absolute() or path.is_symlink() or not path.is_file():
            raise ValueError("Immutable input must be an absolute regular file: " + name)
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("Invalid input hash: " + name)
        canonical = str(path.resolve(strict=True))
        if canonical in canonical_files and canonical_files[canonical] != digest:
            raise ValueError("Conflicting hashes for aliases of the same input: " + name)
        canonical_files[canonical] = digest
    # Catch accidentally unpinned runtime scripts and binaries; task builders
    # remain responsible for transitive imports and inputs named inside files.
    for arg in argv:
        path = Path(arg) if Path(arg).is_absolute() else cwd / arg
        if path.is_file() and str(path.resolve(strict=True)) not in canonical_files:
            raise ValueError("File argument is not pinned: " + str(path))
    if job["kind"] == "short_training":
        permission = Path(job.get("training_permission", ""))
        if not permission.is_absolute() or not permission.is_file() or str(permission.resolve(strict=True)) not in canonical_files:
            raise ValueError("Short training needs a pinned, scoped permission file")
        value = load(permission)
        if (value.get("format") != "lorcana-bounded-training-permission/1"
                or value.get("job_id") != job["id"] or value.get("approved") is not True
                or value.get("deck_mutations") is not False
                or value.get("automatic_long_run") is not False):
            raise ValueError("Short-training permission does not authorize this bounded job")
    return job


def verify_inputs(job):
    for name, digest in job["immutable_inputs"].items():
        path = Path(name)
        if path.is_symlink() or not path.is_file() or sha(path) != digest:
            raise ValueError("Frozen input changed: " + name)


def ac_power():
    try:
        result = subprocess.run(["/usr/bin/pmset", "-g", "batt"], capture_output=True, text=True, timeout=5, check=True)
        return "'AC Power'" in result.stdout
    except (OSError, subprocess.SubprocessError):
        return False  # Unknown power state never authorizes heavy work.


def process_birth(pid):
    try:
        return subprocess.run(["/bin/ps", "-p", str(pid), "-o", "lstart="],
                              capture_output=True, text=True, check=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def signal_group(pid, sig):
    try:
        os.killpg(pid, sig)
    except ProcessLookupError:
        pass


def stop_child(child):
    # A stopped process must be continued to handle SIGTERM.
    signal_group(child.pid, signal.SIGCONT)
    signal_group(child.pid, signal.SIGTERM)
    try:
        child.wait(timeout=10)
    except subprocess.TimeoutExpired:
        signal_group(child.pid, signal.SIGKILL)
        child.wait(timeout=10)
    # Also clean up descendants whose parent exited before the controller.
    signal_group(child.pid, signal.SIGKILL)


class Supervisor:
    def __init__(self, root, poll=5, queue_poll=15):
        self.root = Path(root).resolve()
        self.poll, self.queue_poll = poll, queue_poll
        self.service = uuid.uuid4().hex
        self.stop = False
        self.child = None
        self.awake = None
        self.lock = None
        self.status = {"format": FORMAT, "service_id": self.service,
                       "pid": os.getpid(), "deck_mutations": False,
                       "deck_search": False, "promotion": False,
                       "automatic_long_run": False, "child_pid": None}

    def event(self, event, **fields):
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / "events.jsonl").open("a") as stream:
            stream.write(json.dumps({"epoch": time.time(), "service_id": self.service,
                                     "event": event, **fields}, sort_keys=True) + "\n")

    def write(self, stage, **fields):
        self.status.update(stage=stage, updated_epoch=time.time(), **fields)
        atomic(self.root / "status.json", self.status)

    def acquire(self):
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = (self.root / "controller.lock").open("a+")
        try:
            fcntl.flock(self.lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.lock.close()
            self.lock = None
            raise RuntimeError("An Air supervisor already owns this queue")
        for state in ("pending", "running", "done", "rejected"):
            (self.root / "queue" / state).mkdir(parents=True, exist_ok=True)
        atomic(self.root / "service.json", self.status)

    def release(self):
        if self.lock is not None:
            fcntl.flock(self.lock.fileno(), fcntl.LOCK_UN)
            self.lock.close()
            self.lock = None

    def signalled(self, *_):
        self.stop = True

    def requested_stop(self):
        return self.stop or (self.root / "STOP").exists()

    def awake_on_ac(self, powered):
        if powered and self.awake is None:
            # -s affects system sleep on AC only; no -d/display assertion.
            self.awake = subprocess.Popen(["/usr/bin/caffeinate", "-s", "-w", str(os.getpid())],
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif not powered and self.awake is not None:
            self.awake.terminate()
            self.awake.wait(timeout=5)
            self.awake = None

    def recover(self):
        for jobpath in sorted((self.root / "queue/running").glob("*.json")):
            record = self.root / "jobs" / jobpath.stem / "execution.json"
            if not record.exists():
                raise RuntimeError("Unfinished claim without child metadata: " + str(jobpath))
            value = load(record)
            pid = value.get("child_pid")
            if type(pid) is int and process_birth(pid):
                if value.get("format") != FORMAT or process_birth(pid) != value.get("child_birth") or os.getpgid(pid) != pid:
                    raise RuntimeError("Cannot establish ownership of earlier child; manual review required")
                signal_group(pid, signal.SIGCONT)
                signal_group(pid, signal.SIGTERM)
                time.sleep(1)
                # Recheck identity before escalating after restart.
                if process_birth(pid) == value.get("child_birth"):
                    signal_group(pid, signal.SIGKILL)
            value.update(outcome="interrupted_controller_restart", finished_epoch=time.time())
            atomic(record, value)
            os.replace(jobpath, self.root / "queue/done" / jobpath.name)
            self.event("recovered_interrupted_job", job_id=jobpath.stem)

    def claim(self):
        for path in sorted((self.root / "queue/pending").glob("*.json")):
            dest = self.root / "queue/running" / path.name
            if any((self.root / "queue" / stage / path.name).exists() for stage in ("done", "rejected", "running")):
                self.event("duplicate_job_rejected", filename=path.name)
                os.replace(path, self.root / "queue/rejected" / (path.stem + "-duplicate-" + uuid.uuid4().hex + ".json"))
                continue
            os.replace(path, dest)  # Exclusive controller makes this an atomic claim.
            return dest
        return None

    def execute(self, path):
        job = None
        out = self.root / "jobs" / path.stem
        out.mkdir(parents=True, exist_ok=False)
        record = {"format": FORMAT, "service_id": self.service, "job_sha256": sha(path),
                  "claimed_epoch": time.time(), "child_pid": None}
        atomic(out / "execution.json", record)
        terminal = "rejected"
        try:
            job = validate_job(load(path))
            if job["id"] != path.stem:
                raise ValueError("Filename must equal job ID")
            verify_inputs(job)
            record.update(job_id=job["id"], immutable_inputs=job["immutable_inputs"],
                          deadline_epoch=time.time() + job["timeout_seconds"],
                          input_stats={name: [Path(name).stat().st_size, Path(name).stat().st_mtime_ns]
                                       for name in job["immutable_inputs"]})
            self.write("running", job_id=job["id"], job_output=str(out), deadline_epoch=record["deadline_epoch"])
            self.event("job_started", job_id=job["id"], job_sha256=record["job_sha256"])
            env = os.environ.copy()
            env.update(CARDNET_RESIDUAL="on", AIR_LAB_SERVICE_ID=self.service, AIR_LAB_JOB_ID=job["id"])
            while not ac_power():
                self.awake_on_ac(False)
                if self.requested_stop():
                    raise InterruptedError("STOP requested before launch")
                if time.time() >= record["deadline_epoch"]:
                    raise TimeoutError("Hard deadline reached while waiting for AC before launch")
                self.write("paused_on_battery", child_pid=None)
                time.sleep(self.poll)
            if self.requested_stop():
                raise InterruptedError("STOP requested before launch")
            with (out / "stdout.log").open("wb") as stdout, (out / "stderr.log").open("wb") as stderr:
                self.child = subprocess.Popen(job["argv"], cwd=job["cwd"], env=env,
                                              stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                              start_new_session=True)
                record.update(child_pid=self.child.pid, child_birth=process_birth(self.child.pid),
                              started_epoch=time.time())
                atomic(out / "execution.json", record)
                self.write("running", child_pid=self.child.pid)
                paused = False
                while self.child.poll() is None:
                    if self.requested_stop():
                        raise InterruptedError("STOP requested")
                    if time.time() >= record["deadline_epoch"]:
                        raise TimeoutError("Hard wall-clock job deadline reached (includes battery pauses)")
                    # Rehashing huge CNR shards every 5 seconds wastes compute.
                    # Full hashes bracket execution; file stat signatures catch
                    # in-flight source changes on each poll.
                    current = {name: (Path(name).stat().st_size, Path(name).stat().st_mtime_ns)
                               for name in job["immutable_inputs"]}
                    if any(list(v) != record["input_stats"][name] for name, v in current.items()):
                        verify_inputs(job)
                        raise RuntimeError("Frozen input metadata changed while job was running")
                    powered = ac_power()
                    self.awake_on_ac(powered)
                    if not powered and not paused:
                        signal_group(self.child.pid, signal.SIGSTOP)
                        paused = True
                        self.write("paused_on_battery", child_pid=self.child.pid)
                        self.event("job_paused_on_battery", job_id=job["id"])
                    elif powered and paused:
                        signal_group(self.child.pid, signal.SIGCONT)
                        paused = False
                        self.write("running", child_pid=self.child.pid)
                        self.event("job_resumed_on_ac", job_id=job["id"])
                    time.sleep(self.poll)
                record["returncode"] = self.child.returncode
                signal_group(self.child.pid, signal.SIGKILL)  # Never leave descendants running.
                self.child = None
            verify_inputs(job)
            if sha(path) != record["job_sha256"]:
                raise RuntimeError("Claimed queue job changed during execution")
            record["outcome"] = "complete" if record["returncode"] == 0 else "failed"
            terminal = "done"
        except Exception as exc:
            record.update(outcome="stopped" if isinstance(exc, InterruptedError) else "timed_out" if isinstance(exc, TimeoutError) else "failed",
                          error=type(exc).__name__ + ": " + str(exc))
            terminal = "done" if self.child is not None or "returncode" in record else "rejected"
        finally:
            if self.child is not None:
                stop_child(self.child)
                record["returncode"] = self.child.returncode
                self.child = None
            record["finished_epoch"] = time.time()
            atomic(out / "execution.json", record)
            os.replace(path, self.root / "queue" / terminal / path.name)
            self.event("job_finished", job_id=path.stem, outcome=record["outcome"], error=record.get("error"))
            self.write("job_finished", child_pid=None, last_job_id=path.stem,
                       last_outcome=record["outcome"], deadline_epoch=None)

    def run(self):
        self.acquire()
        try:
            for sig in (signal.SIGINT, signal.SIGTERM):
                signal.signal(sig, self.signalled)
            self.recover()
            self.event("service_started")
            while not self.requested_stop():
                powered = ac_power()
                self.awake_on_ac(powered)
                if not powered:
                    self.write("paused_on_battery", child_pid=None)
                    time.sleep(self.queue_poll)
                    continue
                path = self.claim()
                if path is None:
                    self.write("waiting_for_next_bounded_job", child_pid=None, job_id=None)
                    time.sleep(self.queue_poll)
                else:
                    self.execute(path)
            self.write("stopped", child_pid=None)
            self.event("service_stopped")
        finally:
            if self.child is not None:
                stop_child(self.child)
                self.child = None
            self.awake_on_ac(False)
            self.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent / "service")
    args = parser.parse_args()
    try:
        Supervisor(args.root).run()
    except Exception as exc:
        print(type(exc).__name__ + ": " + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
