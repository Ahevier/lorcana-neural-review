"""Synthetic R5 observer tests prepared as source for Air execution only."""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from observer.expert_reader import RUN, completed_collection, detail, run_report

G8_SHA = 'c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab'


class ExpertReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / 'planner/runs' / RUN
        self.folder.mkdir(parents=True)
        (self.folder / 'PLAN.md').write_text('R5 LOCAL EXPERT-SELFPLAY PLAN')

    def put(self, name, value, folder=None):
        p = (folder or self.folder) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value))

    def collection(self, **changes):
        value = dict(format='lorcana-expert-selfplay-data/1', valid=True, complete=True,
                     training_data=True, expected_games=96, games=96, completed=96,
                     verified_games=96, decisions=1200, errors=0, unfinished=0,
                     missing_games=0, verify_failed=0, knowledge_failures=0,
                     teacher={'bin_sha256': G8_SHA})
        value.update(changes)
        return value

    def test_missing_native_outputs_remain_prepared_even_with_fresh_status(self):
        self.put('status.json', dict(stage='collecting_expert_games',
                 observed_epoch=datetime.now(timezone.utc).timestamp(),
                 supervisor_alive=True, owned_child_alive=True, ac_power=True))
        data = detail(self.root, self.folder)
        a = data['argon']
        self.assertEqual(data['run']['id'], RUN)
        self.assertTrue(a['expert_selfplay'])
        self.assertTrue(a['prepared_only'])
        self.assertNotEqual(data['run']['status'], 'running')
        self.assertNotEqual(data['run']['process']['state'], 'running')
        self.assertFalse(a['collection']['ready'])
        self.assertTrue(all(not row['available'] for row in a['fits']))
        self.assertEqual(a['accepted_checkpoint'], 'G8')
        self.assertEqual(a['examples'], [])
        self.assertFalse(a['deck_mutations'])
        self.assertFalse(a['strength_confirmed'])

    def test_collection_requires_exact_complete_knowledge_safe_g8_games(self):
        self.assertTrue(completed_collection(self.collection()))
        defects = [dict(format='wrong'), dict(valid=False), dict(complete=False),
                   dict(training_data=False), dict(expected_games=0), dict(games=95),
                   dict(completed=95), dict(verified_games=95), dict(errors=1),
                   dict(unfinished=1), dict(missing_games=1), dict(verify_failed=1),
                   dict(knowledge_failures=1), dict(teacher={'bin_sha256': 'b' * 64})]
        for defect in defects:
            with self.subTest(defect=defect):
                self.assertFalse(completed_collection(self.collection(**defect)))
        aggregate = self.collection(format='lorcana-expert-selfplay-aggregate/1',
                                    expected_games=768, games=768, completed=768, verified_games=768)
        self.assertTrue(completed_collection(aggregate, aggregate=True))
        self.assertFalse(completed_collection(self.collection(), aggregate=True))
        self.assertFalse(completed_collection(dict(aggregate, expected_games=96), aggregate=True))
        self.put('data/expert/summary.json', aggregate)
        a = detail(self.root, self.folder)['argon']
        self.assertTrue(a['collection']['ready'])
        self.assertEqual(a['collection']['completed_games'], 768)
        self.assertEqual(a['collection']['records'], 1200)
        self.assertFalse(a['strength_confirmed'])

    def test_generic_native_training_stats_preserve_steps_and_loss_without_strength_claim(self):
        training = dict(steps=16, batch=128, records=512, q_weight=0,
                        per_pass=[{'pass': 1, 'policy_loss': .9, 'value_loss': .2}],
                        held_out_start={'policy_loss': 1.2, 'value_loss': .4},
                        held_out_end={'policy_loss': 1.0, 'value_loss': .3})
        self.put('outputs/fit-pass01/train.stats.json',
                 {'format': 'lorcana-cardnet-train/1', 'training': training})
        a = detail(self.root, self.folder)['argon']
        fit = next(row for row in a['fits'] if row['tag'] == 'pass01')
        self.assertTrue(fit['available'])
        self.assertEqual(fit['steps'], 16)
        self.assertEqual(fit['training']['q_weight'], 0)
        self.assertEqual(fit['training']['per_pass'][0]['policy_loss'], .9)
        self.assertEqual(fit['training']['held_out_start']['policy_loss'], 1.2)
        self.assertEqual(fit['training']['held_out_end']['policy_loss'], 1.0)
        self.assertFalse(next(row for row in a['fits'] if row['tag'] == 'pass04')['available'])
        self.assertFalse(a['strength_confirmed'])
        self.assertEqual(a['accepted_checkpoint'], 'G8')

    def test_failed_own_gate_retains_g8_and_never_falls_back_to_r4(self):
        previous = self.root / 'planner/runs/argon-value-head-20261128'
        previous.mkdir()
        self.put('outputs/fit-001/result.json', {'optimizer_steps': 1024}, previous)
        self.put('analysis/teacher-score.json', {'score': .6, 'valid': True}, previous)
        self.put('analysis/gate-score.json', {'score': .6, 'passed': True,
                 'candidate': 'R4_ONLY_ARTIFACT'}, previous)
        self.put('analysis/gate-score.json', dict(valid=True, complete=True, passed=False,
                 phase='gate', games=4032, deal_clusters=1008, score=.49,
                 one_sided95_lower=.47, errors=0, unfinished=0, missing=0,
                 replay_failures=0, candidate={'weights': 'R5_OWN_CANDIDATE'}))
        a = detail(self.root, self.folder)['argon']
        own_gate = next(row for row in a['gates'] if row['id'] == 'gate')
        self.assertEqual(own_gate['score'], .49)
        self.assertFalse(own_gate['passed'])
        self.assertTrue(all(not row['available'] for row in a['fits']))
        self.assertEqual(a['examples'], [])
        self.assertEqual(a['accepted_checkpoint'], 'G8')
        self.assertFalse(a['strength_confirmed'])
        self.assertNotIn('R4_ONLY_ARTIFACT', json.dumps(a))
        report = run_report(self.root)
        if isinstance(report, bytes):
            report = report.decode('utf-8')
        self.assertIn('R5 LOCAL EXPERT-SELFPLAY PLAN', report)
        self.assertNotIn('R4_ONLY_ARTIFACT', report)

    def test_large_fixed_selection_report_retains_no_candidate_status(self):
        decision = dict(complete=True, valid=True, status='no_candidate',
                        padding='x' * (2 * 1024 * 1024 + 1))
        self.put('analysis/selected-candidate.json', decision)
        data = detail(self.root, self.folder)['argon']
        self.assertEqual(data['selection']['status'], 'no_candidate')
        self.assertFalse(data['strength_confirmed'])
        self.assertEqual(data['accepted_checkpoint'], 'G8')
        self.put('status.json', decision)
        self.assertEqual(detail(self.root, self.folder)['argon']['status'], {})


if __name__ == '__main__':
    unittest.main()
