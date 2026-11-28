"""Run on the Air: python3 -m unittest discover -s THIS_DIRECTORY -p test_supervisor.py.

All child programs are tiny temporary fixtures; no production training runs.
"""
import importlib.util
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("air_supervisor", Path(__file__).with_name("supervisor.py"))
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.script = self.root / "fixture.py"
        self.script.write_text("print('bounded fixture')\n")
        self.python = str(Path(sys.executable).resolve())
        self.service = S.Supervisor(self.root / "service", poll=.01, queue_poll=.01)
        self.service.acquire()

    def tearDown(self):
        self.service.release()
        self.temp.cleanup()

    def job(self, **updates):
        job = {"id": "fixture", "kind": "evaluation", "argv": [self.python, str(self.script)],
               "cwd": str(self.root), "timeout_seconds": 2,
               "immutable_inputs": {self.python: S.sha(self.python), str(self.script): S.sha(self.script)},
               "deck_mutations": False, "deck_search": False, "promote": False}
        job.update(updates)
        return job

    def enqueue(self, job):
        path = self.service.root / "queue/pending" / (job["id"] + ".json")
        S.atomic(path, job)
        return path

    def execute(self, job):
        self.enqueue(job)
        claimed = self.service.claim()
        with patch.object(S, "ac_power", return_value=True), patch.object(self.service, "awake_on_ac"):
            self.service.execute(claimed)
        return S.load(self.service.root / "jobs" / job["id"] / "execution.json")

    def test_valid_bounded_job(self):
        S.validate_job(self.job())

    def test_long_or_ungated_mutation_or_promotion_rejected(self):
        for updates in ({"kind": "long_training"}, {"timeout_seconds": 1801},
                        {"timeout_seconds": float("nan")}, {"timeout_seconds": True},
                        {"deck_mutations": True}, {"deck_search": True}, {"promote": True}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                S.validate_job(self.job(**updates))

    def test_shell_and_inline_python_rejected(self):
        for argv in (["/bin/sh", "-c", "true"], [self.python, "-c", "print(1)"],
                     [self.python, "-m", "arbitrary"]):
            with self.subTest(argv=argv), self.assertRaises(ValueError):
                S.validate_job(self.job(argv=argv))

    def test_unpinned_script_rejected(self):
        job = self.job()
        del job["immutable_inputs"][str(self.script)]
        with self.assertRaisesRegex(ValueError, "not pinned"):
            S.validate_job(job)

    def test_parent_directory_alias_matches_pinned_target_in_both_directions(self):
        alias = self.root / "parent-alias"
        alias.symlink_to(self.root, target_is_directory=True)
        aliased_script = alias / self.script.name
        job = self.job(argv=[self.python, str(aliased_script)])
        S.validate_job(job)
        S.verify_inputs(job)
        job = self.job()
        digest = job["immutable_inputs"].pop(str(self.script))
        job["immutable_inputs"][str(aliased_script)] = digest
        S.validate_job(job)
        S.verify_inputs(job)

    def test_alias_does_not_authorize_an_unpinned_target(self):
        other = self.root / "other.py"
        other.write_text("print('unapproved')\n")
        alias = self.root / "parent-alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "not pinned"):
            S.validate_job(self.job(argv=[self.python, str(alias / other.name)]))

    def test_conflicting_hashes_for_same_canonical_input_rejected(self):
        alias = self.root / "parent-alias"
        alias.symlink_to(self.root, target_is_directory=True)
        job = self.job()
        job["immutable_inputs"][str(alias / self.script.name)] = "0" * 64
        with self.assertRaisesRegex(ValueError, "Conflicting hashes"):
            S.validate_job(job)

    def test_short_training_requires_scoped_permission(self):
        with self.assertRaises(ValueError):
            S.validate_job(self.job(kind="short_training"))
        permit = self.root / "permission.json"
        S.atomic(permit, {"format": "lorcana-bounded-training-permission/1", "job_id": "fixture",
                         "approved": True, "deck_mutations": False, "automatic_long_run": False})
        job = self.job(kind="short_training", training_permission=str(permit))
        job["immutable_inputs"][str(permit)] = S.sha(permit)
        S.validate_job(job)
        job["id"] = "other"
        with self.assertRaises(ValueError):
            S.validate_job(job)

    def test_hash_change_rejected(self):
        job = self.job()
        self.script.write_text("print('different')\n")
        with self.assertRaisesRegex(ValueError, "Frozen input changed"):
            S.verify_inputs(job)

    def test_exclusive_controller(self):
        other = S.Supervisor(self.service.root)
        with self.assertRaisesRegex(RuntimeError, "already owns"):
            other.acquire()

    def test_atomic_claim_and_no_repeat(self):
        self.enqueue(self.job())
        path = self.service.claim()
        self.assertEqual(path.parent.name, "running")
        self.assertFalse((self.service.root / "queue/pending/fixture.json").exists())
        self.assertIsNone(self.service.claim())
        os.replace(path, self.service.root / "queue/done" / path.name)
        self.enqueue(self.job())
        self.assertIsNone(self.service.claim())
        self.assertEqual(len(list((self.service.root / "queue/rejected").glob("*.json"))), 1)

    def test_executes_once_with_logs_and_metadata(self):
        result = self.execute(self.job())
        self.assertEqual(result["outcome"], "complete")
        self.assertEqual(result["returncode"], 0)
        self.assertIn("bounded fixture", (self.service.root / "jobs/fixture/stdout.log").read_text())
        self.assertTrue((self.service.root / "queue/done/fixture.json").exists())
        self.assertIsNone(self.service.claim())
        self.assertFalse(self.service.status["automatic_long_run"])

    def test_timeout_terminates_owned_group(self):
        self.script.write_text("import time\ntime.sleep(20)\n")
        result = self.execute(self.job(timeout_seconds=1))
        self.assertEqual(result["outcome"], "timed_out")
        self.assertIsNone(self.service.child)
        self.assertNotEqual(result["returncode"], 0)

    def test_stop_is_not_a_success(self):
        self.script.write_text("import time\ntime.sleep(20)\n")
        (self.service.root / "STOP").touch()
        result = self.execute(self.job())
        self.assertEqual(result["outcome"], "stopped")
        self.assertIsNone(self.service.child)

    def test_battery_stops_then_ac_resumes_only_owned_child(self):
        self.script.write_text("import time\ntime.sleep(.1)\n")
        self.enqueue(self.job())
        path = self.service.claim()
        calls = []
        real_signal = S.signal_group
        def recorder(pid, sig):
            calls.append((pid, sig))
            return real_signal(pid, sig)
        with patch.object(S, "ac_power", side_effect=[True, False, True] + [True] * 100), \
             patch.object(self.service, "awake_on_ac"), patch.object(S, "signal_group", side_effect=recorder):
            self.service.execute(path)
        result = S.load(self.service.root / "jobs/fixture/execution.json")
        self.assertEqual(result["outcome"], "complete")
        self.assertIn((result["child_pid"], signal.SIGSTOP), calls)
        self.assertIn((result["child_pid"], signal.SIGCONT), calls)
        self.assertEqual({pid for pid, _ in calls}, {result["child_pid"]})

    def test_unknown_power_pauses(self):
        with patch.object(S.subprocess, "run", side_effect=OSError("unavailable")):
            self.assertFalse(S.ac_power())

    def test_restart_missing_metadata_blocks_instead_of_launching_more(self):
        self.enqueue(self.job())
        self.service.claim()
        with self.assertRaisesRegex(RuntimeError, "without child metadata"):
            self.service.recover()

    def test_restart_finished_pid_does_not_kill_unrelated_process(self):
        self.enqueue(self.job())
        self.service.claim()
        record = self.service.root / "jobs/fixture/execution.json"
        S.atomic(record, {"format": S.FORMAT, "child_pid": 9999999, "child_birth": "old"})
        with patch.object(S, "process_birth", return_value=""), patch.object(S, "signal_group") as kill:
            self.service.recover()
            kill.assert_not_called()
        self.assertEqual(S.load(record)["outcome"], "interrupted_controller_restart")


if __name__ == "__main__":
    unittest.main()
