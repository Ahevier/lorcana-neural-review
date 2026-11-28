"""Source-only R7 metadata fixtures; execute on Air, never against models."""
import json
from pathlib import Path
import tempfile
import unittest

from observer.policy_only_reader import RUN, detail, run_report


class PolicyOnlyReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / 'planner/runs' / RUN
        self.folder.mkdir(parents=True)
        (self.folder / 'PLAN.md').write_text('R7 LOCAL POLICY-ONLY PLAN')
        self.r5 = self.root / 'planner/runs/argon-expert-selfplay-20261128'
        self.r5.mkdir()
        self.r6 = self.root / 'planner/runs/argon-frozen-critic-20261128'
        self.r6.mkdir()

    def put(self, name, value, folder=None):
        path = (folder or self.folder) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def test_missing_own_outputs_are_not_running_fitting_or_old_results(self):
        self.put('outputs/fit-pass12/train.stats.json',
                 {'format': 'lorcana-cardnet-train/1',
                  'training': {'steps': 2130, 'passes': 12, 'value_weight': 1,
                               'marker': 'R5_OLD_FIT_ONLY'}}, self.r5)
        self.put('analysis/development-summary.json', {'models': [
            dict(tag='pass12', step=12, valid=True, complete=True, games=384,
                 score=.6, lower95=.55, upper95=.65, model_sha256='a' * 64)]}, self.r6)
        data = detail(self.root, self.folder)
        a = data['argon']
        self.assertEqual(data['run']['id'], RUN)
        self.assertTrue(a['policy_only'])
        self.assertTrue(a['reused_development'])
        self.assertNotEqual(data['run']['process']['state'], 'running')
        self.assertTrue(all(not fit['available'] for fit in a['fits']))
        self.assertEqual(a['reused_data'], {})
        self.assertEqual(a['development_selection']['models'], [])
        self.assertEqual(a['accepted_checkpoint'], 'G8')
        self.assertFalse(a['deck_mutations'])
        self.assertFalse(a['strength_confirmed'])
        self.assertNotIn('R5_OLD_FIT_ONLY', json.dumps(a))

    def test_native_policy_only_loss_and_steps_are_diagnostics_not_strength(self):
        training = dict(steps=2130, passes=12, batch=512, q_weight=0, value_weight=0,
                        records={'decisions': 96500, 'train': 90861, 'held_out': 5639},
                        held_out_start={'policy_loss': 1.4, 'value_loss': .4},
                        held_out_end={'policy_loss': 1.1, 'value_loss': .3},
                        per_pass=[{'pass': 1, 'held_out': {'policy_loss': 1.3, 'value_loss': .39}}])
        self.put('outputs/fit-001/train.stats.json',
                 {'format': 'lorcana-cardnet-train/1', 'training': training})
        self.put('outputs/fit-001-check/result.json',
                 dict(format='lorcana-policy-only-generic-fit/1', complete=True,
                      value_weight=0, finite_weights=True, policy_ce=True, steps=2130))
        a = detail(self.root, self.folder)['argon']
        self.assertEqual(len(a['fits']), 1)
        fit = a['fits'][0]
        self.assertEqual(fit['tag'], 'pass12')
        self.assertTrue(fit['available'])
        self.assertEqual(fit['steps'], 2130)
        self.assertEqual(fit['training']['passes'], 12)
        self.assertEqual(fit['training']['value_weight'], 0)
        self.assertEqual(fit['training']['held_out_start']['policy_loss'], 1.4)
        self.assertEqual(fit['training']['held_out_end']['policy_loss'], 1.1)
        self.assertTrue(fit['result']['finite_weights'])
        self.assertEqual(a['runtime']['critic'], 'originalG8')
        self.assertEqual(a['runtime']['opening'], 'originalG8')
        self.assertFalse(a['strength_confirmed'])
        self.assertEqual(a['accepted_checkpoint'], 'G8')

    def test_current_complete_development_keeps_cached_controls_separate(self):
        def model(score, digest, path):
            return {'identity': {'bin_sha256': digest * 64},
                    'metrics': {'games': 384, 'deal_clusters': 96, 'score': score,
                                'lower95': score - .05, 'upper95': score + .05},
                    'score_report': {'path': path, 'sha256': digest * 64}}
        parent = model(.49, 'a', '/R6/outputs/development-parent/result.json')
        joint = model(.51, 'b', '/R6/outputs/development-pass12/result.json')
        self.put('outputs/development-001/result.json',
                 dict(format='lorcana-policy-only-development-games/1', complete=True,
                      valid=True, training=False, errors=0, unfinished=0, missing=0,
                      replay_failures=0, identity={'bin_sha256': 'c' * 64},
                      metrics={'games': 384, 'deal_clusters': 96, 'score': .54,
                               'lower95': .49, 'upper95': .59},
                      runtime={'critic_mode': 'originalG8'},
                      knowledge_validation={'complete': True, 'knowledge_failures': 0},
                      controls={'parent': parent, 'pass12': joint}))
        a = detail(self.root, self.folder)['argon']
        rows = a['development_selection']['models']
        expected = {'Original V6 · cached R6': (0, .49),
                    'Joint-loss pass12 · cached R6': (12, .51),
                    'Policy-only pass12 · R7': (12, .54)}
        self.assertEqual({row['tag'] for row in rows}, set(expected))
        for row in rows:
            self.assertTrue(row['measured'])
            self.assertEqual((row['step'], row['score']), expected[row['tag']])
        self.assertEqual(len(a['development_controls']), 2)
        self.assertIn('/R6/outputs/development-parent/result.json', json.dumps(a['development_controls']))
        self.assertIn('/R6/outputs/development-pass12/result.json', json.dumps(a['development_controls']))
        self.assertFalse(a['strength_confirmed'])

    def test_failed_own_gate_retains_g8_without_prior_confirmation_fallback(self):
        self.put('analysis/gate-score.json',
                 dict(valid=True, complete=True, passed=False, phase='gate', games=4032,
                      deal_clusters=1008, score=.49, one_sided95_lower=.47,
                      errors=0, unfinished=0, missing=0, replay_failures=0,
                      candidate={'weights': 'R7_OWN'}, runtime_sha256='R7-runtime'))
        self.put('analysis/confirmation-score.json',
                 {'valid': True, 'passed': True, 'score': .6,
                  'candidate': 'R6_ONLY_CONFIRMATION'}, self.r6)
        a = detail(self.root, self.folder)['argon']
        self.assertEqual(next(g for g in a['gates'] if g['id'] == 'gate')['score'], .49)
        self.assertNotIn('score', next(g for g in a['gates'] if g['id'] == 'confirmation'))
        self.assertNotIn('R6_ONLY_CONFIRMATION', json.dumps(a['gates']))
        self.assertFalse(a['strength_confirmed'])
        self.assertEqual(a['accepted_checkpoint'], 'G8')
        self.assertFalse(a['automatic_adoption'])

    def test_large_fixed_selection_and_report_keep_local_no_candidate_evidence(self):
        selection = {'padding': 'x' * (2 * 1024 * 1024 + 128),
                     'format': 'lorcana-argon-policy-only-game-selection/1',
                     'complete': True, 'valid': True, 'status': 'no_candidate',
                     'reason': 'R7_LARGE_FIXED_SELECTION_READ'}
        self.put('analysis/selected-candidate.json', selection)
        self.put('analysis/selection-backup.json', {'status': 'selected',
                 'candidate': 'NONCANONICAL_SELECTION_MUST_NOT_BE_USED'})
        (self.folder / 'SELECTION.md').write_text('R7 LOCAL POLICY-ONLY SELECTION')
        (self.r6 / 'PLAN.md').write_text('R6 PREVIOUS PLAN MARKER')
        a = detail(self.root, self.folder)['argon']
        self.assertEqual(a['selection']['status'], 'no_candidate')
        self.assertEqual(a['selection']['reason'], 'R7_LARGE_FIXED_SELECTION_READ')
        self.assertFalse(a['strength_confirmed'])
        report = run_report(self.root)
        if isinstance(report, bytes):
            report = report.decode('utf-8')
        self.assertIn('R7 LOCAL POLICY-ONLY PLAN', report)
        self.assertIn('R7 LOCAL POLICY-ONLY SELECTION', report)
        self.assertIn('R7_LARGE_FIXED_SELECTION_READ', report)
        self.assertNotIn('NONCANONICAL_SELECTION_MUST_NOT_BE_USED', report)
        self.assertNotIn('R6 PREVIOUS PLAN MARKER', report)


if __name__ == '__main__':
    unittest.main()
