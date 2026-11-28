from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import threading
import time
import unittest
import subprocess
from types import SimpleNamespace
from unittest.mock import patch
from observer import activity
from observer.activity import parse_processes, activity_for


class ActivityTests(unittest.TestCase):
    def snapshot(self, raw):
        return {"available": True, "verified_at": "2026-11-21", "processes": parse_processes(raw)}

    def test_run_output_is_live_but_input_checkpoint_is_not(self):
        s = self.snapshot("12 790.1 01:00 /target/az_selfplay --tasks /lab/runs/active/loop/tasks.jsonl --net /lab/runs/old/net.json --workers 8")
        current = activity_for(Path('/lab/runs/active'), s)
        self.assertEqual(current['state'], 'running')
        self.assertEqual(current['workers'], 8)
        self.assertEqual(current['phase'], 'self_play')
        self.assertEqual(activity_for(Path('/lab/runs/old'), s)['state'], 'not_running')

    def test_shell_log_watchers_and_substring_paths_are_not_live(self):
        s = self.snapshot("1 0.0 01:00 /bin/zsh -c 'cat /lab/runs/active/log'\n2 5.0 01:00 python3 -m planner.az_loop --run /lab/runs/active-extra/loop")
        self.assertEqual(activity_for(Path('/lab/runs/active'), s)['state'], 'not_running')

    def test_denied_snapshot_is_unknown(self):
        status = activity_for('/lab/runs/a', {"available": False, "verified_at": "today", "processes": []})
        self.assertEqual(status['state'], 'unknown')

    def test_cardnet_output_processes_keep_training_and_data_collection_distinct(self):
        cases = [('cardnet_train', 'training'), ('cardnet_practice', 'practice'),
                 ('cardnet_reencode', 'conversion'), ('scenario_suite', 'evaluation')]
        for binary, phase in cases:
            with self.subTest(binary=binary):
                s = self.snapshot(f'12 100.0 01:00 /bin/{binary} --out /lab/runs/cardnet-current/data --net /lab/runs/old/net.json')
                self.assertEqual(activity_for('/lab/runs/cardnet-current', s)['phase'], phase)
                self.assertEqual(activity_for('/lab/runs/old', s)['state'], 'not_running')

    def test_coordinator_and_worker_count_once_each(self):
        s = self.snapshot("12 0.2 01:00 /bin/python3 -B -m planner.az_loop --run /lab/runs/a/loop --workers 8\n13 700.0 01:00 /bin/az_selfplay --out /lab/runs/a/loop/gen/selfplay --workers 8")
        self.assertEqual(activity_for('/lab/runs/a', s)['process_count'], 2)
        self.assertEqual(activity_for('/lab/runs/a', s)['cpu_percent'], 700.2)

    def test_league_exp_is_output_identity_and_network_is_not(self):
        s = self.snapshot('12 4.0 01:00 python3 -B -m planner.meta_league run --exp /lab/runs/league --judge-az /lab/runs/old/net.json')
        self.assertEqual(activity_for('/lab/runs/league', s)['state'], 'running')
        self.assertEqual(activity_for('/lab/runs/old', s)['state'], 'not_running')

    def test_executed_night_coordinator_is_live_but_shell_mentions_are_not(self):
        raw = ('12 0.0 01:00 /bin/zsh /lab/runs/night-20261122/night.sh abcdefg\n'
               '13 0.0 01:00 /bin/zsh -c "cat /lab/runs/night-20261123/night.sh"\n'
               '14 0.0 01:00 /bin/zsh /lab/runs/other/night.sh')
        s = self.snapshot(raw)
        self.assertEqual(activity_for('/lab/runs/night-20261122', s)['state'], 'running')
        self.assertEqual(activity_for('/lab/runs/night-20261122', s)['phase'], 'coordinator')
        self.assertEqual(activity_for('/lab/runs/night-20261123', s)['state'], 'not_running')
        self.assertEqual(activity_for('/lab/runs/other', s)['state'], 'not_running')

    def test_discovery_driver_is_live_but_output_reporters_are_not(self):
        run = '/lab/runs/deck-transfer-20261126'
        driver = self.snapshot(f'12 0.1 01:00 python3 {run}/code/discovery.py --lane pro')
        self.assertEqual(activity_for(run, driver)['state'], 'running')
        watcher = self.snapshot(f'13 0.1 01:00 python3 {run}/reporting/report.py --watch')
        self.assertEqual(activity_for(run, watcher)['state'], 'not_running')


class RelativeProcessPathTests(unittest.TestCase):
    RAW = '46605 752.0 01:00 /bin/az_selfplay --tasks tasks/gen-006/tasks.jsonl --out selfplay/gen-006 --workers 8'

    def collect(self, cwd_output, returncode=0):
        with patch.object(activity.subprocess, 'run', side_effect=[
                SimpleNamespace(stdout=self.RAW), SimpleNamespace(stdout=cwd_output, returncode=returncode)]) as run:
            rows = activity._collect_processes()
        return rows, run

    def test_relative_flags_stay_relative_in_pure_parser(self):
        rows = parse_processes(self.RAW)
        self.assertEqual(rows[0]['paths'], ['tasks/gen-006/tasks.jsonl', 'selfplay/gen-006'])
        self.assertNotIn('cwd_verified', rows[0])

    def test_verified_process_cwd_associates_the_correct_run(self):
        rows, run = self.collect('p46605\nfcwd\nn/lab/runs/cardnet-boot\n')
        s = {'available': True, 'verified_at': 'now', 'processes': rows}
        self.assertEqual(activity_for('/lab/runs/cardnet-boot', s)['state'], 'running')
        self.assertEqual(activity_for('/lab/runs/cardnet-boot', s)['workers'], 8)
        self.assertEqual(activity_for('/lab/runs/other', s)['state'], 'not_running')
        self.assertTrue(rows[0]['cwd_verified'])
        self.assertEqual(run.call_args_list[1].args[0],
                         ['/usr/sbin/lsof', '-a', '-p', '46605', '-d', 'cwd', '-Fn'])

    def test_another_working_directory_does_not_use_observer_directory(self):
        rows, _ = self.collect('p46605\nfcwd\nn/lab/runs/another-run\n')
        s = {'available': True, 'verified_at': 'now', 'processes': rows}
        self.assertEqual(activity_for('/lab/runs/cardnet-boot', s)['state'], 'not_running')
        self.assertEqual(activity_for('/lab/runs/another-run', s)['state'], 'running')

    def test_failed_cwd_lookup_is_unknown_not_a_false_negative(self):
        with patch.object(activity.subprocess, 'run', side_effect=[
                SimpleNamespace(stdout=self.RAW), subprocess.TimeoutExpired('lsof', 2)]):
            rows = activity._collect_processes()
        self.assertEqual(rows[0]['paths'][1], 'selfplay/gen-006')
        s = {'available': True, 'verified_at': 'now', 'processes': rows}
        self.assertEqual(activity_for('/lab/runs/cardnet-boot', s)['state'], 'unknown')

    def test_unrequested_process_cwd_is_not_accepted(self):
        rows, _ = self.collect('p999\nfcwd\nn/lab/runs/cardnet-boot\n')
        self.assertTrue(rows[0]['relative_paths_unresolved'])
        self.assertNotIn('cwd_verified', rows[0])

    def test_absolute_outputs_do_not_run_lsof(self):
        raw = self.RAW.replace('tasks/gen-006/tasks.jsonl', '/lab/run/tasks.jsonl').replace('selfplay/gen-006', '/lab/run/selfplay')
        with patch.object(activity.subprocess, 'run', return_value=SimpleNamespace(stdout=raw)) as run:
            rows = activity._collect_processes()
        self.assertEqual(run.call_count, 1)
        self.assertEqual(rows[0]['paths'][1], '/lab/run/selfplay')

    def test_one_batch_has_a_hard_process_limit(self):
        rows = [{'pid': p, 'paths': ['out']} for p in range(100, 140)]
        with patch.object(activity.subprocess, 'run', return_value=SimpleNamespace(stdout='', returncode=1)) as run:
            activity._resolve_process_cwds(rows)
        self.assertEqual(run.call_count, 1)
        requested = run.call_args.args[0][3].split(',')
        self.assertEqual(len(requested), activity.MAX_CWD_PROCESSES)
        self.assertTrue(all(r['relative_paths_unresolved'] for r in rows))


class SnapshotConcurrencyTests(unittest.TestCase):
    def setUp(self):
        with activity._lock:
            activity._cached = None
            activity._cached_at = 0.0
            activity._refresh_done_at = 0.0
            activity._refresh_pending = False
            activity._refresh_thread = None
        self.release = threading.Event()

    def tearDown(self):
        self.release.set()
        worker = activity._refresh_thread
        if worker is not None:
            worker.join(timeout=2)
            self.assertFalse(worker.is_alive(), 'Fixture collector was not released')

    def test_blocked_collector_never_blocks_requests_and_only_one_worker(self):
        entered, calls = threading.Event(), []
        def blocked():
            calls.append(1)
            entered.set()
            self.release.wait(timeout=2)
            return []
        with patch.object(activity, '_collect_processes', side_effect=blocked):
            start = time.monotonic()
            first = activity.process_snapshot()
            self.assertLess(time.monotonic() - start, .2)
            self.assertFalse(first['available'])
            self.assertTrue(entered.wait(timeout=1))
            with ThreadPoolExecutor(max_workers=8) as pool:
                futures = [pool.submit(activity.process_snapshot) for _ in range(16)]
                rows = [f.result(timeout=.3) for f in futures]
            self.assertTrue(all(not r['available'] for r in rows))
            self.assertEqual(len(calls), 1)
            self.assertTrue(activity._refresh_thread.daemon)
            self.release.set()
            activity._refresh_thread.join(timeout=1)
            self.assertTrue(activity.process_snapshot()['available'])

    def test_finished_refresh_is_cached_with_actual_observation_time(self):
        rows = parse_processes('12 10.0 01:00 /bin/az_selfplay --out /lab/run/gen --workers 8')
        with patch.object(activity, '_collect_processes', return_value=rows) as collect:
            activity.process_snapshot()
            activity._refresh_thread.join(timeout=1)
            snapshot = activity.process_snapshot()
            self.assertTrue(snapshot['available'])
            self.assertIsNotNone(snapshot['verified_at'])
            self.assertEqual(activity_for('/lab/run', snapshot)['state'], 'running')
            self.assertEqual(collect.call_count, 1)

    def test_stale_cache_becomes_unknown_while_one_refresh_is_blocked(self):
        now = time.monotonic()
        with activity._lock:
            activity._cached = {'available': True, 'verified_at': 'old evidence', 'processes': []}
            activity._cached_at = now - 16
            activity._refresh_done_at = now - 6
        def blocked():
            self.release.wait(timeout=2)
            return []
        with patch.object(activity, '_collect_processes', side_effect=blocked) as collect:
            snapshot = activity.process_snapshot()
            self.assertFalse(snapshot['available'])
            self.assertIsNone(snapshot['verified_at'])
            self.assertEqual(snapshot['last_observed_at'], 'old evidence')
            self.assertEqual(activity_for('/lab/run', snapshot)['state'], 'unknown')
            activity.process_snapshot()
            self.assertEqual(collect.call_count, 1)
            self.release.set()
            activity._refresh_thread.join(timeout=1)

    def test_recent_prior_evidence_stays_available_during_refresh(self):
        now = time.monotonic()
        with activity._lock:
            activity._cached = {'available': True, 'verified_at': 'six seconds ago', 'processes': []}
            activity._cached_at = now - 6
            activity._refresh_done_at = now - 6
        def blocked():
            self.release.wait(timeout=2)
            return []
        with patch.object(activity, '_collect_processes', side_effect=blocked):
            snapshot = activity.process_snapshot()
            self.assertTrue(snapshot['available'])
            self.assertEqual(snapshot['verified_at'], 'six seconds ago')
            self.assertTrue(snapshot['refresh_pending'])
            self.release.set()
            activity._refresh_thread.join(timeout=1)

    def test_slow_collection_cannot_relabel_old_data_as_fresh(self):
        clock = {'now': 100.0}
        def slow():
            clock['now'] = 116.0
            return []
        with patch.object(activity.time, 'monotonic', side_effect=lambda: clock['now']), \
             patch.object(activity, '_collect_processes', side_effect=slow):
            activity.process_snapshot()
            activity._refresh_thread.join(timeout=1)
            snapshot = activity.process_snapshot()
            self.assertFalse(snapshot['available'])
            self.assertIsNone(snapshot['verified_at'])
            self.assertEqual(snapshot['age_seconds'], 16)

    def test_collection_failure_is_unknown_not_not_running(self):
        with patch.object(activity, '_collect_processes', side_effect=OSError('denied')):
            activity.process_snapshot()
            activity._refresh_thread.join(timeout=1)
            snapshot = activity.process_snapshot()
            self.assertFalse(snapshot['available'])
            self.assertEqual(activity_for('/lab/run', snapshot)['state'], 'unknown')


if __name__ == '__main__':
    unittest.main()
