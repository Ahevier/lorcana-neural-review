import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import run_native as N


class HeadOnlyNativeBoundaryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.r, self.r1 = root / 'r3', root / 'r1'
        for folder in (self.r / 'bin', self.r1 / 'bin'):
            folder.mkdir(parents=True)
        for name, value in (('R', self.r), ('R1', self.r1)):
            patch = mock.patch.object(N, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def command(self, path):
        path.write_bytes(b'pinned fixture executable')
        return dict(format='lorcana-argon-native-command/1', argv=[str(path)],
                    input_hashes={str(path): hashlib.sha256(path.read_bytes()).hexdigest()},
                    deck_mutations=False, deck_search=False, promote=False, automatic_long_run=False)

    def test_only_head_fit_binary_is_explicitly_allowed(self):
        for name in ('chain_full_policy_head_fit',):
            N.validate_command(self.command(self.r / 'bin' / name))

    def test_only_exact_frozen_r1_probe_path_is_allowed(self):
        N.validate_command(self.command(self.r1 / 'bin/chain_repair_probe'))
        with self.assertRaises(ValueError):
            N.validate_command(self.command(self.r1 / 'bin/eval_games'))

    def test_binary_without_its_own_pin_is_rejected(self):
        command = self.command(self.r / 'bin/chain_full_policy_head_fit')
        command['input_hashes'] = {'/unrelated': 'unused'}
        with self.assertRaises(ValueError):
            N.validate_command(command)

    def test_transitive_model_sidecar_is_required(self):
        command = self.command(self.r / 'bin/chain_full_policy_head_fit')
        model = self.r / 'net.json'
        model.write_text(json.dumps({'bin': 'net.bin'}))
        command['argv'].extend(['--init', str(model)])
        command['input_hashes'][str(model)] = N.sha(model)
        with self.assertRaises(ValueError):
            N.validate_command(command)

    def test_full_policy_fitter_is_not_accepted_in_head_only_job(self):
        with self.assertRaises(ValueError):
            N.validate_command(self.command(self.r / 'bin/chain_full_policy_fit'))
