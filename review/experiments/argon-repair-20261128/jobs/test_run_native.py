import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import run_native as N

class CommandValidation(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();(self.root/'bin').mkdir()
        self.binary=self.root/'bin/chain_repair_data';self.binary.write_bytes(b'fixture binary')
        self.side=self.root/'net.bin';self.side.write_bytes(b'fixture weights')
        self.net=self.root/'net.json';self.net.write_text(json.dumps({'bin':'net.bin','bin_sha256':N.sha(self.side)}))
        self.patch=patch.object(N,'R',self.root);self.patch.start();self.addCleanup(self.patch.stop)
        self.cmd={'format':'lorcana-argon-native-command/1','argv':[str(self.binary),'--net',str(self.net)],
                  'input_hashes':{str(p):N.sha(p) for p in (self.binary,self.net,self.side)},
                  'deck_mutations':False,'deck_search':False,'promote':False,'automatic_long_run':False}
    def test_valid_explicit_binary_and_sidecar(self):
        self.assertEqual(N.validate_command(self.cmd)[1],self.binary)
    def test_unpinned_binary_is_rejected(self):
        del self.cmd['input_hashes'][str(self.binary)]
        with self.assertRaisesRegex(ValueError,'binary is not explicitly pinned'):N.validate_command(self.cmd)
    def test_unpinned_model_argument_is_rejected(self):
        del self.cmd['input_hashes'][str(self.net)]
        with self.assertRaisesRegex(ValueError,'file argument is not pinned'):N.validate_command(self.cmd)
    def test_unpinned_sidecar_is_rejected(self):
        del self.cmd['input_hashes'][str(self.side)]
        with self.assertRaisesRegex(ValueError,'sidecar is not pinned'):N.validate_command(self.cmd)
    def test_disagreeing_sidecar_hash_is_rejected(self):
        self.cmd['input_hashes'][str(self.side)]='0'*64
        with self.assertRaisesRegex(ValueError,'hashes differ'):N.validate_command(self.cmd)
    def test_mutation_or_longrun_flags_are_rejected(self):
        for flag in ('deck_mutations','deck_search','promote','automatic_long_run'):
            cmd=copy.deepcopy(self.cmd);cmd[flag]=True
            with self.subTest(flag=flag),self.assertRaises(ValueError):N.validate_command(cmd)
    def test_unapproved_binary_is_rejected(self):
        self.cmd['argv'][0]='/bin/sh'
        with self.assertRaisesRegex(ValueError,'approved isolated'):N.validate_command(self.cmd)

if __name__=='__main__':unittest.main()
