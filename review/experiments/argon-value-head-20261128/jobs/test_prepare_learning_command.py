"""Source preparation checks only; no requests are launched or queued."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('value_prepare_tests', HERE / 'prepare_learning_command.py')
P = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(P)


class PreparationContract(unittest.TestCase):
    def test_default_parent_and_fresh_development_schedule(self):
        args = P.parser().parse_args(['fit', '--id', 'r4-fit-fixture'])
        self.assertEqual(args.parent_selection, P.R3 / 'analysis/selected-candidate.json')
        self.assertEqual(args.data, P.R2 / 'data/final')
        self.assertEqual(args.run_root, P.R)

    def test_control_init_means_r3_selected_not_original_v6(self):
        with mock.patch.object(P, 'load', return_value={'candidate': {'net_file': '/tmp/exact-r3-parent.json'}}) as load:
            selected = P.model_path('init', {'actor_initialization': {'path': '/tmp/old-v6.json'}})
        self.assertEqual(selected, Path('/tmp/exact-r3-parent.json').resolve())
        load.assert_called_once_with(P.R3 / 'analysis/selected-candidate.json')

    def test_sampling_counts_states_uniformly_without_proof_oversampling(self):
        with tempfile.TemporaryDirectory() as tmp:
            labels = Path(tmp) / 'labels.jsonl'
            games = [g for g in range(100) if P.mix64(g // 2) % 5 != 0][:3]
            labels.write_text(''.join(json.dumps({'game': g, 'ply': 1, 'kind': kind}) + '\n'
                for g, kind in zip(games, ['full_teacher', 'full_teacher', 'proof'])))
            value = P.sampling_expectations(labels, max_steps=1, batch=3)
            self.assertEqual(value['training_by_kind'], {'full_teacher': 2, 'proof': 1})
            self.assertEqual(value['expected_draws_by_kind_at_maximum'], {'full_teacher': 2., 'proof': 1.})


if __name__ == '__main__': unittest.main()
