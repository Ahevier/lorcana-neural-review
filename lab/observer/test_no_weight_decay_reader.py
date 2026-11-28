"""Synthetic R8 fixtures, prepared as source only for Air execution."""
import json
from pathlib import Path
import tempfile
import unittest

from observer.policy_only_reader import detail
from observer.moments import moments_index

RUN = 'argon-no-weight-decay-20261128'
R7 = 'argon-policy-only-20261128'


class NoWeightDecayReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / 'planner/runs' / RUN
        self.folder.mkdir(parents=True)
        (self.folder / 'PLAN.md').write_text('R8 LOCAL GENERIC-WD0 PLAN')
        self.previous = self.root / 'planner/runs' / R7
        self.previous.mkdir()

    def put(self, name, value, folder=None):
        path = (folder or self.folder) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def test_missing_own_fit_remains_prepared_without_old_fit_fallback(self):
        self.put('outputs/fit-001/train.stats.json',
                 {'format': 'lorcana-cardnet-train/1',
                  'training': {'passes': 12, 'value_weight': 0, 'wd': .0001, 'steps': 2130,
                               'marker': 'R7_ONLY_OLD_FIT'}}, self.previous)
        self.put('outputs/fit-001-check/result.json',
                 {'format': 'lorcana-policy-only-generic-fit/1', 'complete': True,
                  'finite_weights': True, 'value_weight': 0}, self.previous)
        data = detail(self.root, self.folder)
        a = data['argon']
        self.assertEqual(data['run']['id'], RUN)
        self.assertTrue(a['policy_only'])
        self.assertTrue(a['no_weight_decay'])
        self.assertTrue(a['prepared_only'])
        self.assertNotEqual(data['run']['process']['state'], 'running')
        self.assertTrue(all(not row['available'] for row in a['fits']))
        self.assertEqual(a['examples'], [])
        self.assertEqual(moments_index(self.root, RUN)['moments'], [])
        self.assertEqual(a['accepted_checkpoint'], 'G8')
        self.assertFalse(a['strength_confirmed'])
        self.assertNotIn('R7_ONLY_OLD_FIT', json.dumps(a))

    def test_actual_wd0_fit_and_value_sentinel_do_not_establish_strength(self):
        training = dict(passes=12, steps=2130, batch=512, value_weight=0, q_weight=0, wd=0,
                        reader={'residual_decay': 1, 'residual_drop': .25},
                        held_out_start={'policy_loss': 1.4, 'value_loss': .4},
                        held_out_end={'policy_loss': 1.1, 'value_loss': .3})
        sentinel = dict(arrays=['wv', 'bv'], bitwise_unchanged=True,
                        initial_sha256='a' * 64, final_sha256='a' * 64)
        self.put('outputs/fit-001/train.stats.json',
                 {'format': 'lorcana-cardnet-train/1', 'training': training})
        self.put('outputs/fit-001-check/result.json',
                 dict(format='lorcana-no-weight-decay-generic-fit/1', complete=True,
                      finite_weights=True, value_weight=0, generic_wd=0, residual_decay=1,
                      residual_drop=.25, steps=2130, unused_value_head_sentinel=sentinel))
        a = detail(self.root, self.folder)['argon']
        fit = a['fits'][0]
        self.assertTrue(fit['available'])
        self.assertTrue(fit['verified_complete'])
        self.assertEqual(fit['steps'], 2130)
        self.assertEqual(fit['training']['wd'], 0)
        self.assertEqual(fit['training']['value_weight'], 0)
        self.assertEqual(fit['training']['reader']['residual_decay'], 1)
        self.assertEqual(fit['training']['reader']['residual_drop'], .25)
        self.assertEqual(fit['result']['unused_value_head_sentinel'], sentinel)
        self.assertEqual(fit['training']['held_out_end']['policy_loss'], 1.1)
        self.assertEqual(a['sole_learning_change']['generic_wd'], [.0001, 0])
        self.assertEqual(a['runtime']['critic'], 'originalG8')
        self.assertEqual(a['runtime']['opening'], 'originalG8')
        self.assertFalse(a['strength_confirmed'])
        self.assertEqual(a['accepted_checkpoint'], 'G8')

    def test_own_development_is_separate_from_cached_wd_point0001_r7(self):
        def control(score, digest, path):
            return {'identity': {'bin_sha256': digest * 64},
                    'metrics': {'games': 384, 'deal_clusters': 96, 'score': score,
                                'lower95': score - .05, 'upper95': score + .05},
                    'score_report': {'path': path, 'sha256': digest * 64}}
        self.put('outputs/development-001/result.json',
                 dict(format='lorcana-no-weight-decay-development-games/1', complete=True,
                      valid=True, training=False, errors=0, unfinished=0, missing=0,
                      replay_failures=0, identity={'bin_sha256': 'd' * 64},
                      metrics={'games': 384, 'deal_clusters': 96, 'score': .54,
                               'lower95': .49, 'upper95': .59},
                      runtime={'critic_mode': 'originalG8'},
                      knowledge_validation={'complete': True, 'knowledge_failures': 0},
                      controls={
                          'parent': control(.49, 'a', '/R6/development-parent/result.json'),
                          'pass12': control(.51, 'b', '/R6/development-pass12/result.json'),
                          'r7': control(.50, 'c', '/R7/development-001/result.json')}))
        a = detail(self.root, self.folder)['argon']
        rows = a['development_selection']['models']
        by_tag = {row['tag']: row for row in rows}
        self.assertEqual(set(by_tag), {'Original V6 · cached R6', 'Joint-loss pass12 · cached R6',
                                     'Policy-only wd0.0001 · cached R7', 'Policy-only wd0 · R8'})
        self.assertTrue(all(row['measured'] for row in rows))
        self.assertEqual(by_tag['Policy-only wd0.0001 · cached R7']['score'], .50)
        self.assertEqual(by_tag['Policy-only wd0 · R8']['score'], .54)
        old = next(row for row in a['development_controls'] if row['tag'] == 'r7')
        self.assertTrue(old['cached'])
        self.assertEqual(old['source_run'], R7)
        self.assertFalse(a['strength_confirmed'])

    def test_terminal_no_candidate_and_failed_gate_are_failed_with_g8_retained(self):
        self.put('analysis/selected-candidate.json',
                 dict(format='lorcana-argon-no-weight-decay-game-selection/1',
                      complete=True, valid=True, status='no_candidate', candidate=None))
        data = detail(self.root, self.folder)
        self.assertEqual(data['run']['status'], 'failed')
        self.assertEqual(data['argon']['accepted_checkpoint'], 'G8')
        self.assertFalse(data['argon']['strength_confirmed'])
        self.put('analysis/selected-candidate.json',
                 dict(format='lorcana-argon-no-weight-decay-game-selection/1', complete=True,
                      valid=True, status='selected', candidate={'bin_sha256': 'd' * 64}))
        self.put('analysis/gate-score.json',
                 dict(valid=True, complete=True, passed=False, phase='gate', campaign=RUN,
                      critic_mode='originalG8', knowledge_failures=0, games=4032,
                      deal_clusters=1008, score=.49, one_sided95_lower=.47,
                      errors=0, unfinished=0, missing=0, replay_failures=0,
                      candidate={'bin_sha256': 'd' * 64}, runtime_sha256='R8-runtime'))
        self.put('analysis/confirmation-score.json',
                 {'passed': True, 'score': .6, 'candidate': 'R7_ONLY_CONFIRMATION'}, self.previous)
        data = detail(self.root, self.folder)
        a = data['argon']
        self.assertEqual(data['run']['status'], 'failed')
        self.assertEqual(a['accepted_checkpoint'], 'G8')
        self.assertFalse(a['strength_confirmed'])
        self.assertFalse(a['automatic_adoption'])
        self.assertFalse(a['deck_mutations'])
        self.assertEqual(a['examples'], [])
        self.assertNotIn('score', next(g for g in a['gates'] if g['id'] == 'confirmation'))


if __name__ == '__main__':
    unittest.main()
