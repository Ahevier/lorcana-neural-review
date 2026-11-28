"""Selection decisions use complete gameplay evidence; no model execution."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('value_game_selector', HERE / 'select_games_candidate.py')
N = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(N)


def candidate(score, step=32, proof=1, mse=100.):
    return {'identity': {'bin_sha256': 'candidate'}, 'step': step,
            'probe': {'rows': {'p': {'score': proof}}},
            'games': {'metrics': {'score': score}}, 'value_mse': mse}


class ValueSelection(unittest.TestCase):
    def setUp(self):
        self.g8 = {'identity': {'bin_sha256': 'g8'}, 'rows': {'p': {'score': 1}}}
        self.parent = {'identity': {'bin_sha256': 'parent'}, 'metrics': {'score': .52}}
        self.cases = {'p': {'kind': 'proof'}}

    def test_mse_cannot_select_or_rescue_a_gameplay_loser(self):
        self.assertFalse(N.eligibility(candidate(.51, mse=0.), self.g8, self.parent, self.cases)['eligible'])
        self.assertTrue(N.eligibility(candidate(.56, mse=100.), self.g8, self.parent, self.cases)['eligible'])
        self.assertGreater(N.rank_key(candidate(.56, 64, mse=100.)), N.rank_key(candidate(.55, 32, mse=0.)))

    def test_game_tie_selects_earliest_and_parent_tie_does_not_qualify(self):
        self.assertGreater(N.rank_key(candidate(.56, 32)), N.rank_key(candidate(.56, 64)))
        self.assertFalse(N.eligibility(candidate(.52), self.g8, self.parent, self.cases)['eligible'])
        self.parent['metrics']['score'] = .49
        self.assertFalse(N.eligibility(candidate(.5), self.g8, self.parent, self.cases)['eligible'])

    def test_deployed_guarded_proof_regression_blocks_game_winner(self):
        result = N.eligibility(candidate(.8, proof=0), self.g8, self.parent, self.cases)
        self.assertFalse(result['eligible']); self.assertEqual(result['guarded_proof_drop_case_ids'], ['p'])

    def test_fixed_g8_critic_cannot_pass_as_value_learning_runtime(self):
        identity = {'bin_sha256': 'candidate'}
        report = {'identity': identity, 'metrics': {'games': 384, 'deal_clusters': 96, 'score': .6},
                  'runtime': {'critic_mode': 'originalG8'}, 'evidence': []}
        with mock.patch.object(N.G, 'read_score', return_value=report):
            with self.assertRaisesRegex(ValueError, 'non-self critic'):
                N.checked_games('/tmp/score.json', identity, '/tmp/tasks', '/tmp/manifest')

    def test_fresh_gate_cannot_precede_development_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root / 'analysis').mkdir(); (root / 'analysis/gate-score.json').write_text('{}')
            with self.assertRaisesRegex(ValueError, 'fresh gate results'):
                N.S.assert_gate_unopened(root)


if __name__ == '__main__': unittest.main()
