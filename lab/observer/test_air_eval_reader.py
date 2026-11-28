import json
from pathlib import Path
import tempfile
import unittest

from observer.air_eval_reader import air_eval_detail, is_air_eval_run, snapshot
from observer.reader import list_runs, run_detail


class AirEvaluationReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.folder = self.root / 'planner/runs/air-checkpoint-skills-20261126'
        self.folder.mkdir(parents=True)
        self.write('protocol.json', {'format': 'lorcana-air-checkpoint-skills/1',
                                    'authorized_at': '2026-11-26T19:53:54+00:00',
                                    'deadline_eastern': '2026-11-26T17:53:54-05:00',
                                    'scope': 'Frozen checkpoint development comparison',
                                    'settings': {'sims': 64}})
        self.write('jobs.json', {'jobs': [{'id': 'checkpoint-air-pro', 'a': 'air-g8', 'b': 'pro-g10',
                                         'purpose': 'checkpoint', 'primary': True, 'target_games': 4032}]})

    def write(self, relative, value):
        path = self.folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def test_dispatch_distinguishes_development_selection_from_held_out_and_training(self):
        self.assertTrue(is_air_eval_run(self.folder))
        result = run_detail(self.root, self.folder.name)
        self.assertEqual(result['run']['kind'], 'air_evaluation')
        self.assertEqual(result['run']['phase'], 'development')
        self.assertTrue(result['run']['checkpoint_selection'])
        self.assertFalse(result['run']['training'])
        self.assertEqual(result['training'], [])
        self.assertFalse(any('do not train or select' in warning for warning in result['warnings']))
        listed = list_runs(self.root)['runs']
        self.assertEqual(listed[0]['id'], self.folder.name)

    def test_remote_progress_uses_actual_unique_game_counts(self):
        self.write('status.json', {'stage': 'running', 'current_job': 'checkpoint-air-pro',
                                   'updated_at': '2026-11-26T20:10:00Z',
                                   'jobs': {'checkpoint-air-pro': {'status': 'running', 'games_recorded': 768}}})
        self.write('results.json', {'jobs': [{'id': 'checkpoint-air-pro', 'records_seen': 600}]})
        result = air_eval_detail(self.root, self.folder, [])
        self.assertEqual(result['run']['progress']['games_completed'], 768)
        self.assertEqual(result['run']['progress']['games_planned'], 4032)
        self.assertTrue(result['air_evaluation']['jobs'][0]['active'])
        self.assertEqual(result['run']['process']['state'], 'remote_snapshot')
        self.assertNotIn('alive', result['run']['process'])

    def test_completion_and_partial_validity_are_separate(self):
        self.write('status.json', {'stage': 'complete', 'jobs': {
            'checkpoint-air-pro': {'status': 'complete', 'games_recorded': 4032}}})
        self.write('results.json', {'jobs': [{'id': 'checkpoint-air-pro', 'records_seen': 4032,
                                            'completed_planned_target': False, 'issues': {'engine_error': 1}}],
                                    'recommendation': {'checkpoint': 'air-g8', 'status': 'retain_incumbent'}})
        result = run_detail(self.root, self.folder.name)
        self.assertEqual(result['run']['status'], 'completed')
        self.assertFalse(result['air_evaluation']['jobs'][0]['measurement']['completed_planned_target'])
        self.assertEqual(result['air_evaluation']['recommendation']['checkpoint'], 'air-g8')

    def test_skill_snapshots_never_expose_hidden_zones_or_opponent_hand(self):
        value = {'viewer': 0, 'players': [
            {'hand': ['Known card'], 'board': [], 'deck': ['SECRET DECK'], 'inkwell': ['SECRET INK']},
            {'hand': ['SECRET HAND'], 'board': [], 'deck': ['SECRET ORDER'], 'inkwell': ['SECRET INK']}],
                 'hidden_state': 'SECRET REFEREE'}
        clean = snapshot(value)
        self.assertNotIn('SECRET', json.dumps(clean))
        self.assertEqual(clean['players'][0]['hand'], ['Known card'])
        self.assertIsNone(clean['players'][1]['hand'])

    def test_constructed_examples_include_real_saved_steps_and_scope(self):
        self.write('skills/summary.json', {'positions': 1, 'rows': []})
        skills = self.folder / 'skills'
        initial = {'viewer': 0, 'players': [{'hand': ['Known card'], 'board': []}, {'hand': None, 'board': []}]}
        case = {'case': 'finish-0000', 'family': 'known_draw', 'complete_immediate_win_set': False,
                'recipe': {'construction': 'Known top card then a winning play', 'initial_snapshot': initial},
                'independently_verified_witness': [{'snapshot': initial},
                                                   {'action': 'Play', 'label': 'Play the finisher', 'snapshot': initial}]}
        decision = {'case': 'finish-0000', 'model': 'air-g8', 'mode': 'raw', 'steps': 1,
                    'first_move_terminal_win': None, 'alternative_failure_not_established': True,
                    'trace': [{'move': 'Play', 'label': 'Play the finisher', 'snapshot': initial}]}
        (skills / 'cases.jsonl').write_text(json.dumps(case) + '\n')
        (skills / 'decisions.jsonl').write_text(json.dumps(decision) + '\n')
        result = run_detail(self.root, self.folder.name)
        example = result['air_evaluation']['examples'][0]
        self.assertTrue(example['constructed'])
        self.assertFalse(example['selection_allowed'])
        self.assertEqual(example['decisions'][0]['trace'][0]['label'], 'Play the finisher')
        self.assertIsNone(example['decisions'][0]['first_move_terminal_win'])
        self.assertTrue(example['decisions'][0]['alternative_failure_not_established'])


if __name__ == '__main__':
    unittest.main()
