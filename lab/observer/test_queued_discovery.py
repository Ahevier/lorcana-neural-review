"""Queue liveness and fresh replay isolation, using synthetic metadata only."""
import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from observer.discovery_examples import QUEUED_RUN, moments_index, moment_detail
from observer.reader import list_runs, run_detail
from observer.activity import parse_processes


class QueuedDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.run = self.root/'planner/runs'/QUEUED_RUN
        self.run.mkdir(parents=True)
        self.write('protocol.json', {'format':'lorcana-rust-discovery-protocol/1','status':'queued','decks':{'deck_search':True}})
        self.write('queue-status.json', {'stage':'queued','message':'Waiting for the parent final checks.'})

    def write(self, name, value):
        path = self.run/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def test_queue_heartbeat_never_claims_running(self):
        self.write('lane/air/remote-observation.json', {'observed_epoch':time.time(),'owned_child_alive':True})
        d = run_detail(self.root, QUEUED_RUN)
        self.assertEqual(d['run']['status'], 'queued')
        self.assertEqual(d['run']['process']['state'], 'not_running')
        self.assertEqual(d['discovery_report'], {})
        self.assertFalse(d['capabilities']['current_replays'])

    def test_active_run_stays_recommended_over_new_queue(self):
        active = self.root/'planner/runs/current-learning'
        active.mkdir()
        (active/'protocol.json').write_text(json.dumps({'format':'lorcana-rust-learning-protocol/1'}))
        snapshot = {'available':True,'verified_at':'now','processes':[{'paths':[str(active)],'phase':'training','cpu_percent':10,'workers':1}]}
        with patch('observer.reader.process_snapshot', return_value=snapshot):
            result = list_runs(self.root)
        self.assertEqual(result['recommended_run_id'], 'current-learning')

    def test_only_fresh_owned_remote_process_marks_running(self):
        self.write('queue-status.json', {'stage':'running'})
        self.write('lane/air/remote-observation.json', {'observed_epoch':time.time(),'owned_child_alive':True})
        self.assertEqual(run_detail(self.root, QUEUED_RUN)['run']['process']['state'], 'running')
        self.write('lane/air/remote-observation.json', {'observed_epoch':time.time()-500,'owned_child_alive':True})
        self.assertEqual(run_detail(self.root, QUEUED_RUN)['run']['process']['state'], 'unknown')

    def test_new_replay_is_confined_and_private_hand_redacted(self):
        mid = 'ad27-'+'a'*20
        replay = {'format':'lorcana-concept-replay/1','id':mid,'title':'A recorded play','source':{'run':QUEUED_RUN},'frames':[{'player':0,'hand':[{'name':'PRIVATE','player':1}],'opponent_hand':['PRIVATE']}],'actions':[]}
        self.write('observer/replays/'+mid+'.json', replay)
        result = moment_detail(self.root, mid)
        self.assertNotIn('PRIVATE', json.dumps(result))
        self.assertEqual(result['source_run'], QUEUED_RUN)
        self.assertEqual(moments_index(self.root, QUEUED_RUN)['moments'], [])
        replay['source']['run']='deck-transfer-20261126'
        self.write('observer/replays/'+mid+'.json', replay)
        with self.assertRaises(FileNotFoundError): moment_detail(self.root, mid)

    def test_report_monitor_not_recognized_as_discovery(self):
        base = str(self.run)
        monitor = f'100 1.0 00:10 python3 {base}/reporting/monitor.py'
        driver = f'101 1.0 00:10 python3 {base}/code/discovery.py'
        self.assertEqual(parse_processes(monitor), [])
        self.assertEqual(len(parse_processes(driver)), 1)


if __name__=='__main__': unittest.main()
