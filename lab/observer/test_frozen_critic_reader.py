"""Source-only synthetic R6 observer tests, prepared for Air execution."""
import json
from pathlib import Path
import tempfile
import unittest

from observer.frozen_critic_reader import RUN, detail, run_report


class FrozenCriticReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / 'planner/runs' / RUN
        self.folder.mkdir(parents=True)
        (self.folder / 'PLAN.md').write_text('R6 LOCAL FROZEN-CRITIC PLAN')
        self.previous = self.root / 'planner/runs/argon-expert-selfplay-20261128'
        self.previous.mkdir()

    def put(self, name, value, folder=None):
        p = (folder or self.folder) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value))

    def activation(self):
        return dict(format='lorcana-frozen-critic-activation/1', complete=True,
                    reused_development=True, new_development_deals=False,
                    training=False, new_budget=False, development_allowance_seconds=650)

    def test_missing_outputs_do_not_infer_running_training_or_r5_fit_results(self):
        self.put('outputs/fit-pass01/train.stats.json',
                 {'format': 'lorcana-cardnet-train/1',
                  'training': {'steps': 100, 'held_out_end': {'policy_loss': .2},
                               'marker': 'R5_ONLY_FIT_ARTIFACT'}}, self.previous)
        self.put('analysis/development-summary.json', {'models': [
            dict(tag='pass01', step=100, valid=True, complete=True, games=384,
                 score=.6, lower95=.55, upper95=.65, model_sha256='a' * 64)]}, self.previous)
        data = detail(self.root, self.folder)
        a = data['argon']
        self.assertEqual(data['run']['id'], RUN)
        self.assertTrue(a['frozen_critic'])
        self.assertFalse(a['activated'])
        self.assertFalse(a['new_fit'])
        self.assertTrue(a['reused_development'])
        self.assertNotEqual(data['run']['process']['state'], 'running')
        self.assertEqual(a['development_selection']['models'], [])
        self.assertEqual(a['paired_effects'], [])
        self.assertEqual(a['examples'], [])
        self.assertEqual(a['accepted_checkpoint'], 'G8')
        self.assertFalse(a['strength_confirmed'])
        self.assertNotIn('R5_ONLY_FIT_ARTIFACT', json.dumps(a))

    def test_own_activation_development_and_paired_critic_effect_are_visible(self):
        self.put('inputs/activation.json', self.activation())
        paired = dict(games=384, deal_clusters=96,
                      score_difference_frozen_minus_self=.05, lower95=.01, upper95=.09,
                      reporting_only=True, reused_development=True,
                      randomness='Same starting deals and initial side seeds; later consumption may diverge.')
        report = dict(format='lorcana-frozen-critic-development-games/1',
                      complete=True, valid=True, training=False, tag='pass01', passes=1,
                      identity={'bin_sha256': 'b' * 64},
                      metrics={'games': 384, 'deal_clusters': 96, 'score': .54,
                               'lower95': .49, 'upper95': .59},
                      runtime={'critic_mode': 'originalG8'},
                      knowledge_validation={'complete': True, 'knowledge_failures': 0},
                      paired_self_critic=paired, errors=0, unfinished=0, missing=0,
                      replay_failures=0)
        self.put('outputs/development-pass01/result.json', report)
        self.put('outputs/development-pass01/native/run.json',
                 {'games': 384, 'settings': {'critic_mode': 'originalG8'}})
        a = detail(self.root, self.folder)['argon']
        self.assertTrue(a['activated'])
        self.assertTrue(a['activation']['reused_development'])
        self.assertFalse(a['activation']['new_development_deals'])
        self.assertFalse(a['new_fit'])
        for key, value in dict(actor='unchanged R5 checkpoint', critic='originalG8',
                               opening='originalG8').items():
            self.assertEqual(a['runtime'][key], value)
        models = a['development_selection']['models']
        self.assertEqual(len(models), 1)
        self.assertTrue(models[0]['measured'])
        self.assertEqual(models[0]['score'], .54)
        self.assertEqual(models[0]['model_sha256'], 'b' * 64)
        effect = a['paired_effects'][0]
        self.assertEqual(effect['tag'], 'pass01')
        self.assertEqual(effect['score_difference_frozen_minus_self'], .05)
        self.assertTrue(effect['reporting_only'])
        self.assertTrue(effect['reused_development'])
        self.assertFalse(a['strength_confirmed'])
        parent = dict(report, tag='parent', passes=None,
                      metrics={'games': 384, 'deal_clusters': 96, 'score': 194 / 384,
                               'lower95': .45, 'upper95': .56},
                      paired_self_critic=dict(paired, score_difference_frozen_minus_self=0))
        self.put('outputs/development-parent/result.json', parent)
        parent_row = next(row for row in detail(self.root, self.folder)['argon']['development_selection']['models']
                          if row['tag'] == 'parent')
        self.assertTrue(parent_row['measured'])
        self.assertEqual(parent_row['step'], 0)
        self.assertEqual(parent_row['score'], 194 / 384)

    def test_failed_own_gate_keeps_g8_and_does_not_reuse_r5_confirmation(self):
        self.put('analysis/gate-score.json',
                 dict(valid=True, complete=True, passed=False, phase='gate', games=4032,
                      deal_clusters=1008, score=.49, one_sided95_lower=.47,
                      errors=0, unfinished=0, missing=0, replay_failures=0,
                      candidate={'weights': 'R6_OWN_CANDIDATE'}, runtime_sha256='own-runtime'))
        self.put('analysis/confirmation-score.json',
                 {'passed': True, 'score': .6, 'candidate': 'R5_ONLY_CONFIRMATION'}, self.previous)
        a = detail(self.root, self.folder)['argon']
        self.assertEqual(next(g for g in a['gates'] if g['id'] == 'gate')['score'], .49)
        self.assertNotIn('score', next(g for g in a['gates'] if g['id'] == 'confirmation'))
        self.assertFalse(a['strength_confirmed'])
        self.assertEqual(a['accepted_checkpoint'], 'G8')
        self.assertFalse(a['automatic_adoption'])
        self.assertFalse(a['new_fit'])
        self.assertNotIn('R5_ONLY_CONFIRMATION', json.dumps(a))

    def test_report_reads_only_local_r6_plan_and_selection(self):
        (self.folder / 'SELECTION.md').write_text('R6 LOCAL FROZEN-CRITIC SELECTION')
        (self.previous / 'PLAN.md').write_text('R5 PREVIOUS PLAN MARKER')
        (self.previous / 'SELECTION.md').write_text('R5 PREVIOUS SELECTION MARKER')
        report = run_report(self.root)
        if isinstance(report, bytes):
            report = report.decode('utf-8')
        self.assertIn('R6 LOCAL FROZEN-CRITIC PLAN', report)
        self.assertIn('R6 LOCAL FROZEN-CRITIC SELECTION', report)
        self.assertNotIn('R5 PREVIOUS PLAN MARKER', report)
        self.assertNotIn('R5 PREVIOUS SELECTION MARKER', report)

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
