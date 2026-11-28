"""Artifact-only value-head contract checks; no inference, games or fitting."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('value_contract_tests', HERE / 'fit_validation.py')
S = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(S)


def write_model(folder, changed=None):
    folder.mkdir(parents=True)
    arrays = {}; blob = bytearray()
    for name in S.ALL_ARRAYS:
        count = 128 if name == 'wv' else 1
        arrays[name] = [len(blob) // 4, count]
        blob.extend(struct.pack('<' + 'f' * count, *([1.] * count)))
    if changed:
        blob[arrays[changed][0] * 4 + 3] ^= 0x80
    binary = folder / 'net.bin'; binary.write_bytes(blob)
    path = folder / 'net.json'
    path.write_text(json.dumps({'bin': 'net.bin', 'bin_sha256': hashlib.sha256(blob).hexdigest(), 'arrays': arrays}))
    return path


def recipe():
    return {'format': 'lorcana-value-head-fit-plan/1', 'move_contract': 'role-participants/6',
            'steps_maximum': 1024, 'batch': 128, 'learning_rate': .0001, 'threads': 2,
            'checkpoints': S.CHECKPOINTS, 'trainable_arrays': ['wv', 'bv'],
            'effective_loss': 'value_mse_only', 'policy_gradients_to_trainable_arrays': False,
            'q_weight': 1., 'value_weight': 1., 'deck_mutations': False, 'deck_search': False,
            'target_rule': 'full_teacher=mean4 root_value;proof=+1;mover perspective;no carrier root_value/z',
            'policy_target_rule': 'exact original R2 .95 teacher+.05 original V6; proof original V6 conditioned on all certified wins; constant diagnostic CE only'}


class ValueContracts(unittest.TestCase):
    def test_only129_value_parameters_can_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            parent = S.frozen_file_state(write_model(root / 'parent'))
            value_update = S.frozen_file_state(write_model(root / 'value', 'wv'))
            self.assertEqual(parent['trainable_parameters'], 129)
            self.assertEqual(parent['chunks'], value_update['chunks'])
            for name in ('um', 'wp', 'w1', 'efull'):
                changed = S.frozen_file_state(write_model(root / name, name))
                self.assertNotEqual(parent['chunks'], changed['chunks'])

    def test_effective_mse_targets_are_teacher_q_not_carrier_result(self):
        S.value_recipe(recipe())
        for field, value in [('q_weight', 0), ('effective_loss', 'policy_ce'),
                             ('target_rule', 'use game z'), ('trainable_arrays', ['um', 'uh'])]:
            with self.subTest(field=field):
                bad = recipe(); bad[field] = value
                with self.assertRaises(ValueError): S.value_recipe(bad)

    def test_policy_parity_and_finite_value_metrics_are_required(self):
        c = {'records': 1, 'value_mse': .1, 'value_rmse': .3, 'value_mae': .2,
             'prediction_mean': .1, 'target_mean': .2,
             'raw_policy_mismatched_records': 0, 'max_abs_logit_difference': 0.}
        good = {'proof': copy.deepcopy(c), 'full_teacher': copy.deepcopy(c)}
        S.value_metrics(good)
        for key, value in [('raw_policy_mismatched_records', 1), ('max_abs_logit_difference', 1e-8),
                           ('value_mse', float('nan'))]:
            bad = copy.deepcopy(good); bad['full_teacher'][key] = value
            with self.assertRaises(ValueError): S.value_metrics(bad)

    def test_parent_selection_path_cannot_silently_switch_lineages(self):
        with self.assertRaisesRegex(ValueError, 'parent selection path/hash'):
            S.parent_lineage('/tmp/unrelated-selected-candidate.json', '/tmp/encoder.json')

    def test_frozen_hash_report_must_cover_every_nonvalue_array(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = S.frozen_file_state(write_model(Path(tmp) / 'parent'))
            report = {'trainable_arrays': ['wv', 'bv'], 'frozen_arrays': S.FROZEN_ARRAYS,
                      'trainable_parameters': 129, 'frozen_parameters': state['frozen_parameters'],
                      'hash_order': S.HASH_ORDER, 'matches_baseline': True,
                      'baseline_frozen_sha256': 'a' * 64, 'current_frozen_sha256': 'a' * 64}
            S.validate_freeze_report(report, report, state)
            bad = copy.deepcopy(report); bad['frozen_arrays'] = [x for x in S.FROZEN_ARRAYS if x != 'um']
            with self.assertRaises(ValueError): S.validate_freeze_report(bad, report, state)


if __name__ == '__main__': unittest.main()
