"""One-change recipe and canonical dataset boundaries; metadata only, Air."""
import copy
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
SPEC=importlib.util.spec_from_file_location('r8_fit_metadata_test_subject',HERE/'fit_expert.py')
F=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(F)

class FixedAblation(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.binary=self.root/'cardnet_train';self.binary.write_bytes(b'never executed')
        self.reference=self.root/'reference.json'
        self.argv=[str(self.binary),'--init',str(F.INIT),'--data',str(F.DATA),'--passes','12',
            '--value-weight','0','--wd','0.0001','--residual-decay','1','--residual-drop','0.25',
            '--q-weight','0','--batch','512','--seed','98330000000',
            '--out','/old/net.json','--stats','/old/stats.json']
        self.reference.write_text(json.dumps({'argv':self.argv}))
        self.patches=[patch.object(F,'BIN',self.binary),patch.object(F,'BIN_SHA',F.sha(self.binary)),
            patch.object(F,'REFERENCE',self.reference),patch.object(F,'REFERENCE_SHA',F.sha(self.reference))]
        for p in self.patches:p.start()
    def tearDown(self):
        for p in self.patches:p.stop()
        self.tmp.cleanup()
    def test_only_generic_wd_and_output_paths_differ_from_exact_reference(self):
        got=F.expected_argv(self.root/'new')
        changed=[i for i,(a,b) in enumerate(zip(self.argv,got)) if a!=b]
        self.assertEqual(changed,[self.argv.index('--wd')+1,self.argv.index('--out')+1,self.argv.index('--stats')+1])
        self.assertEqual(F.flag(got,'--value-weight'),'0');self.assertEqual(F.flag(got,'--passes'),'12')
        self.assertEqual(F.flag(got,'--wd'),'0');self.assertEqual(F.flag(got,'--residual-decay'),'1')
        self.assertEqual(F.flag(got,'--residual-drop'),'0.25')
        self.assertEqual(F.flag(got,'--q-weight'),'0')
    def test_changed_reference_hash_or_non12pass_recipe_rejected(self):
        self.reference.write_text('changed')
        with self.assertRaisesRegex(ValueError,'reference recipe'):F.expected_argv(self.root/'new')
        bad=list(self.argv);bad[bad.index('--passes')+1]='4';self.reference.write_text(json.dumps({'argv':bad}))
        with patch.object(F,'REFERENCE_SHA',F.sha(self.reference)):
            with self.assertRaisesRegex(ValueError,'pass12'):F.expected_argv(self.root/'new')
    def corpus_fixture(self):
        data=self.root/'expert';data.mkdir();cnr=data/'shard-000.cnr';cnr.write_bytes(b'canonical fixture, not executed')
        s={'format':'lorcana-expert-selfplay-aggregate/1','complete':True,'valid':True,'training_data':True,
            'games':768,'records':96500,'decisions':96500,'generic_split':{'train':90861,'held_out':5639},
            'record_files':[{'path':str(cnr),'sha256':F.sha(cnr),'source_sha256':F.sha(cnr),'records':96500}]}
        for name in ('run.json','summary.json'):(data/name).write_text(json.dumps(s))
        return data
    def test_extra_or_missing_cnr_cannot_silently_change_scope(self):
        data=self.corpus_fixture()
        with patch.object(F,'DATA',data),patch.object(F,'SUMMARY_SHA',F.sha(data/'summary.json')):
            self.assertEqual(F.corpus()['records'],96500)
            (data/'extra.cnr').write_bytes(b'extra')
            with self.assertRaisesRegex(ValueError,'extra/missing'):F.corpus()
    def test_eval_only_marker_still_excludes_actual_training_data(self):
        data=self.corpus_fixture();(data/'EVAL_ONLY').write_text('never train')
        with patch.object(F,'DATA',data),patch.object(F,'SUMMARY_SHA',F.sha(data/'summary.json')):
            with self.assertRaisesRegex(ValueError,'evaluation-only'):F.corpus()
    def test_unused_value_sentinel_accepts_exact_wv_and_bv_only(self):
        h={'arrays':{'wv':[0,2],'bv':[2,1]}};a=struct.pack('<4f',.25,-.5,.125,9.)
        b=struct.pack('<4f',.25,-.5,.125,10.)
        v=F.unused_value_sentinel(h,h,a,b)
        self.assertTrue(v['bitwise_unchanged']);self.assertEqual(v['initial_sha256'],v['final_sha256'])
    def test_unused_value_sentinel_rejects_either_coefficient_or_signed_zero_change(self):
        h={'arrays':{'wv':[0,2],'bv':[2,1]}};a=struct.pack('<3f',.25,-.5,0.)
        for b in (struct.pack('<3f',.251,-.5,0.),struct.pack('<3f',.25,-.5,-0.)):
            with self.assertRaisesRegex(ValueError,'changed despite'):F.unused_value_sentinel(h,h,a,b)

if __name__=='__main__':unittest.main()
