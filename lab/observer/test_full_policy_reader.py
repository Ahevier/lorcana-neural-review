import json
import math
from pathlib import Path
import tempfile
import unittest
from observer.full_policy_reader import detail, completed_gate, completed_teacher, run_report, RUN, G8_SHA


class FullPolicyReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / 'planner/runs' / RUN
        self.folder.mkdir(parents=True)

    def put(self, name, value):
        p = self.folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value))

    def test_missing_outputs_are_not_training(self):
        d = detail(self.root, self.folder)
        self.assertFalse(d['capabilities']['training_metrics'])
        self.assertFalse(d['argon']['strength_confirmed'])
        self.assertEqual(d['argon']['accepted_checkpoint'], 'G8')
        self.assertEqual(d['argon']['development_selection']['status'], 'not_measured')
        self.assertEqual(d['argon']['development_selection']['models'], [])

    def test_teacher_pass_is_not_learner_pass(self):
        self.put('analysis/teacher-score.json', dict(valid=True, complete=True, qualifies_for_collection=True,
                 score=.60, games=384, deal_clusters=96, one_sided95_lower=.55, errors=0,
                 unfinished=0, missing=0, replay_failures=0, model={'bin_sha256': G8_SHA}))
        a = detail(self.root, self.folder)['argon']
        self.assertTrue(a['teacher_check']['passed'])
        self.assertFalse(a['strength_confirmed'])

    def test_partial_teacher_output_does_not_qualify(self):
        self.assertFalse(completed_teacher({'qualifies_for_collection': True, 'score': .60, 'games': 384}))

    def test_partial_or_invalid_game_block_does_not_pass(self):
        self.assertFalse(completed_gate({'passed': True, 'valid': True, 'score': .6, 'games': 384}, 'gate'))

    def test_confirmation_requires_same_selected_model(self):
        def block(phase, candidate):
            return dict(valid=True, passed=True, phase=phase, games=4032, deal_clusters=1008,
                        score=.55, one_sided95_lower=.53, errors=0, unfinished=0, missing=0,
                        replay_failures=0, candidate=candidate, runtime_sha256='same')
        self.put('analysis/selected-candidate.json', {'candidate': {'weights': 'a'}})
        self.put('analysis/gate-score.json', block('gate', {'weights': 'a'}))
        self.put('analysis/confirmation-score.json', block('confirmation', {'weights': 'b'}))
        self.assertFalse(detail(self.root, self.folder)['argon']['strength_confirmed'])
        self.put('analysis/confirmation-score.json', block('confirmation', {'weights': 'a'}))
        self.assertTrue(detail(self.root, self.folder)['argon']['strength_confirmed'])

    def development_row(self, **changes):
        return dict(dict(tag='step0064', step=64, valid=True, complete=True, games=384,
                         score=.55, lower95=.50, upper95=.60, model_sha256='a' * 64), **changes)

    def test_development_games_are_visible_without_becoming_strength_proof(self):
        self.put('analysis/development-summary.json', {'models': [
            self.development_row(tag='init', step=None, score=.49, lower95=.44, upper95=.54),
            self.development_row()]})
        a = detail(self.root, self.folder)['argon']
        development = a['development_selection']
        self.assertEqual(development['measured_models'], 2)
        self.assertEqual([r['step'] for r in development['models']], [0, 64])
        self.assertIsNone(development['models'][0]['source_step'])
        self.assertEqual(development['phase'], 'development_selection')
        self.assertFalse(development['independent_proof'])
        self.assertFalse(a['strength_confirmed'])
        self.assertEqual(a['accepted_checkpoint'], 'G8')

    def test_partial_invalid_or_unbound_development_results_are_not_charted(self):
        for defect in ({'valid': False}, {'complete': False}, {'games': 383},
                       {'model_sha256': ''}, {'score': None}, {'step': 65},
                       {'lower95': .56}, {'upper95': 1.1}):
            with self.subTest(defect=defect):
                self.put('analysis/development-summary.json', {'models': [self.development_row(**defect)]})
                d = detail(self.root, self.folder)['argon']['development_selection']
                self.assertEqual(len(d['models']), 1)
                self.assertFalse(d['models'][0]['measured'])
                self.assertEqual(d['status'], 'not_measured')

    def test_report_includes_development_game_selection_protocol(self):
        (self.folder / 'SELECTION_GAMES_PROTOCOL.md').write_text('FIXED DEVELOPMENT GAME SELECTION PROTOCOL')
        self.assertIn('FIXED DEVELOPMENT GAME SELECTION PROTOCOL', run_report(self.root))


class HeadOnlyReaderTests(unittest.TestCase):
    """R3 uses its own allowlisted outputs; no R2 result is a fallback."""
    HEAD_RUN = 'argon-head-only-20261128'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / 'planner/runs' / self.HEAD_RUN
        self.folder.mkdir(parents=True)
        self.previous = self.root / 'planner/runs' / RUN
        self.previous.mkdir()

    def put(self, folder, name, value):
        p = folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value))

    def test_r3_uses_own_fit_scope_and_development_results(self):
        freeze = dict(trainable_arrays=['wp', 'bp'], trainable_parameters=128,
                      frozen_parameters=4096, matches_baseline=True)
        self.put(self.folder, 'outputs/fit-001/result.json',
                 dict(optimizer_steps=64, training_started=True, parameter_freeze=freeze,
                      nonpolicy_arrays_bitwise_unchanged=True))
        self.put(self.folder, 'analysis/development-summary.json', {'models': [
            dict(tag='step0064', step=64, valid=True, complete=True, games=384,
                 score=.54, lower95=.49, upper95=.59, model_sha256='b' * 64)]})
        data = detail(self.root, self.folder)
        a = data['argon']
        self.assertEqual(data['run']['id'], self.HEAD_RUN)
        self.assertEqual(a['run_id'], self.HEAD_RUN)
        self.assertTrue(a['head_only'])
        self.assertTrue(a['full_policy'])
        self.assertEqual(a['fit']['optimizer_steps'], 64)
        for key, value in freeze.items():
            self.assertEqual(a['head_scope'][key], value)
        self.assertTrue(a['head_scope']['nonpolicy_arrays_bitwise_unchanged'])
        self.assertEqual(a['development_selection']['measured_models'], 1)
        self.assertEqual(a['development_selection']['models'][0]['model_sha256'], 'b' * 64)
        self.assertFalse(a['strength_confirmed'])
        self.assertEqual(a['accepted_checkpoint'], 'G8')
        self.assertFalse(a['deck_mutations'])

    def test_r2_outputs_do_not_appear_in_r3(self):
        self.put(self.previous, 'analysis/teacher-score.json',
                 dict(valid=True, complete=True, qualifies_for_collection=True, score=.60,
                      games=384, deal_clusters=96, one_sided95_lower=.55, errors=0,
                      unfinished=0, missing=0, replay_failures=0, model={'bin_sha256': G8_SHA}))
        self.put(self.previous, 'analysis/gate-score.json',
                 dict(valid=True, passed=False, phase='gate', games=4032, deal_clusters=1008,
                      score=.49, one_sided95_lower=.47, errors=0, unfinished=0,
                      missing=0, replay_failures=0, candidate={'weights': 'R2_ONLY'}))
        self.put(self.previous, 'outputs/fit-001/result.json',
                 dict(optimizer_steps=512, training_started=True))
        self.put(self.previous, 'analysis/development-summary.json', {'models': [
            dict(tag='step0512', step=512, valid=True, complete=True, games=384,
                 score=.60, lower95=.55, upper95=.65, model_sha256='a' * 64)]})
        a = detail(self.root, self.folder)['argon']
        self.assertEqual(a['teacher_check'], {})
        self.assertEqual(a['examples'], [])
        self.assertEqual(a['fit'], {})
        self.assertEqual(a['development_selection']['models'], [])
        self.assertTrue(all('score' not in gate for gate in a['gates']))
        self.assertNotIn('R2_ONLY', json.dumps(a))
        self.assertFalse(a['strength_confirmed'])
        self.assertEqual(a['accepted_checkpoint'], 'G8')

    def test_r3_report_reads_only_its_local_plan_and_selection(self):
        (self.folder / 'PLAN.md').write_text('R3 LOCAL HEAD-ONLY PLAN')
        (self.folder / 'SELECTION.md').write_text('R3 LOCAL SELECTION')
        (self.previous / 'PLAN.md').write_text('R2 PREVIOUS PLAN MARKER')
        (self.previous / 'SELECTION.md').write_text('R2 PREVIOUS SELECTION MARKER')
        report = run_report(self.root, run_id=self.HEAD_RUN)
        self.assertIn('R3 LOCAL HEAD-ONLY PLAN', report)
        self.assertIn('R3 LOCAL SELECTION', report)
        self.assertNotIn('R2 PREVIOUS PLAN MARKER', report)
        self.assertNotIn('R2 PREVIOUS SELECTION MARKER', report)

    def test_report_rejects_unsupported_run_ids(self):
        for run_id in ('another-run', '../argon-head-only-20261128',
                       '/tmp/argon-head-only-20261128'):
            with self.subTest(run_id=run_id):
                with self.assertRaises(ValueError):
                    run_report(self.root, run_id=run_id)


class ValueOnlyReaderTests(unittest.TestCase):
    """R4 reports value fitting separately from policy fit and game strength."""
    VALUE_RUN = 'argon-value-head-20261128'
    HEAD_RUN = 'argon-head-only-20261128'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / 'planner/runs' / self.VALUE_RUN
        self.folder.mkdir(parents=True)
        self.previous = self.root / 'planner/runs' / self.HEAD_RUN
        self.previous.mkdir()

    def put(self, folder, name, value):
        p = folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value))

    def test_value_fit_rows_keep_value_error_distinct_from_policy_reference_ce(self):
        fit = {'optimizer_steps': 64, 'training_started': True,
               'start': {'training': {'full_teacher': {
                   'value_mse': .16, 'value_rmse': .4, 'policy_reference_cross_entropy': 1.75,
                   'raw_policy_mismatched_records': 0, 'max_abs_logit_difference': 0}},
                         'validation': {'proof': {
                   'value_mse': .25, 'value_rmse': .5, 'policy_reference_cross_entropy': .7}}},
               'snapshots': [
                   {'step': 32, 'train': {'full_teacher': {
                       'value_mse': .04, 'value_rmse': .2, 'policy_reference_cross_entropy': 2.4}}},
                   {'step': 64, 'training': {'proof': {
                       'value_mse': .01, 'value_rmse': .1, 'policy_reference_cross_entropy': .8}}}]}
        self.put(self.folder, 'outputs/fit-001/result.json', fit)
        a = detail(self.root, self.folder)['argon']
        rows = a['value_fit_metrics']
        baseline = next(r for r in rows if r['update'] == 0 and r['kind'] == 'full_teacher')
        self.assertEqual(baseline['value_mse'], .16)
        self.assertEqual(baseline['value_rmse'], .4)
        self.assertEqual(baseline['policy_reference_cross_entropy'], 1.75)
        self.assertEqual(baseline['raw_policy_mismatched_records'], 0)
        self.assertEqual(baseline['max_abs_logit_difference'], 0)
        self.assertEqual(next(r for r in rows if r['update'] == 32)['value_mse'], .04)
        self.assertEqual(next(r for r in rows if r['update'] == 64)['value_mse'], .01)
        self.assertTrue(all('split' in row for row in rows))
        from observer.full_policy_reader import value_fit_metrics
        finite_rows = value_fit_metrics({'start': {'training': {'full_teacher': {
            'value_mse': float('inf'), 'value_rmse': .2,
            'policy_reference_cross_entropy': float('nan'),
            'raw_policy_mismatched_records': 0, 'max_abs_logit_difference': float('inf')}}}})
        self.assertTrue(all(math.isfinite(value) for row in finite_rows for value in row.values()
                            if type(value) in (int, float)))
        self.assertFalse(a['strength_confirmed'])

    def test_r4_exposes_own_value_head_scope_and_candidate_critic_runtime(self):
        freeze = dict(trainable_arrays=['wv', 'bv'], trainable_parameters=65,
                      frozen_parameters=4096, matches_baseline=True)
        self.put(self.folder, 'outputs/fit-001/result.json',
                 dict(optimizer_steps=32, training_started=True, parameter_freeze=freeze,
                      nonvalue_arrays_bitwise_unchanged=True))
        self.put(self.folder, 'analysis/development-summary.json', {'models': [
            dict(tag='parent', step=None, valid=True, complete=True, games=384,
                 score=.51, lower95=.46, upper95=.56, model_sha256='d' * 64)]})
        data = detail(self.root, self.folder)
        a = data['argon']
        self.assertEqual(data['run']['id'], self.VALUE_RUN)
        self.assertEqual(a['run_id'], self.VALUE_RUN)
        self.assertEqual(a['prior_run'], self.HEAD_RUN)
        self.assertTrue(a['value_only'])
        self.assertTrue(a['head_only'])
        self.assertTrue(a['full_policy'])
        self.assertEqual(a['fit']['optimizer_steps'], 32)
        for key, value in freeze.items():
            self.assertEqual(a['head_scope'][key], value)
        self.assertTrue(a['head_scope']['nonvalue_arrays_bitwise_unchanged'])
        self.assertEqual({k: a['runtime'][k] for k in ('critic', 'opening', 'actor')},
                         {'critic': 'candidate:self', 'opening': 'G8', 'actor': 'candidate'})
        self.assertEqual(a['development_selection']['models'][0]['step'], 0)
        self.assertTrue(a['development_selection']['models'][0]['measured'])
        self.assertEqual(a['accepted_checkpoint'], 'G8')
        self.assertFalse(a['automatic_adoption'])
        self.assertFalse(a['deck_mutations'])

    def test_r3_artifacts_do_not_fill_missing_r4_results(self):
        self.put(self.previous, 'outputs/fit-001/result.json',
                 {'optimizer_steps': 1024, 'training_started': True,
                  'parameter_freeze': {'trainable_arrays': ['um', 'uh', 'bp', 'wp']}})
        self.put(self.previous, 'analysis/teacher-score.json', {'score': .6, 'valid': True})
        self.put(self.previous, 'analysis/gate-score.json',
                 {'score': .49, 'passed': False, 'candidate': 'R3_ONLY_ARTIFACT'})
        self.put(self.previous, 'analysis/development-summary.json', {'models': [
            {'tag': 'step1024', 'step': 1024, 'valid': True, 'complete': True, 'games': 384,
             'score': .6, 'lower95': .55, 'upper95': .65, 'model_sha256': 'c' * 64}]})
        a = detail(self.root, self.folder)['argon']
        self.assertEqual(a['fit'], {})
        self.assertEqual(a['value_fit_metrics'], [])
        self.assertEqual(a['teacher_check'], {})
        self.assertEqual(a['examples'], [])
        self.assertEqual(a['development_selection']['models'], [])
        self.assertTrue(all('score' not in gate for gate in a['gates']))
        self.assertNotIn('R3_ONLY_ARTIFACT', json.dumps(a))
        self.assertFalse(a['strength_confirmed'])

    def test_r4_report_uses_its_local_plan_and_selection(self):
        (self.folder / 'PLAN.md').write_text('R4 LOCAL VALUE-HEAD PLAN')
        (self.folder / 'SELECTION.md').write_text('R4 LOCAL VALUE SELECTION')
        (self.previous / 'PLAN.md').write_text('R3 EARLIER PLAN MARKER')
        (self.previous / 'SELECTION.md').write_text('R3 EARLIER SELECTION MARKER')
        report = run_report(self.root, run_id=self.VALUE_RUN)
        self.assertIn('R4 LOCAL VALUE-HEAD PLAN', report)
        self.assertIn('R4 LOCAL VALUE SELECTION', report)
        self.assertNotIn('R3 EARLIER PLAN MARKER', report)
        self.assertNotIn('R3 EARLIER SELECTION MARKER', report)


if __name__ == '__main__':
    unittest.main()
