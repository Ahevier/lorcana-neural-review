"""Fixed generic recipe/scope/resource checks; Air-only execution."""
import copy
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
SPEC=importlib.util.spec_from_file_location('fit_fixture_subject',HERE/'fit_expert.py')
F=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(F)

def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value));return path

class FixedRecipe(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.patch=patch.object(F,'R',self.root);self.patch.start()
        self.resource=write(self.root/'prepared-requests/r5-fit-01/resource.json',
            {'format':'lorcana-expert-resource-job/1','job_id':'r5-fit-01','category':'fit','max_seconds':600})
    def tearDown(self):self.patch.stop();self.tmp.cleanup()
    def test_resource_identity_and_cap_are_immutable(self):
        self.assertEqual(F.fit_resource(self.resource)['job_id'],'r5-fit-01')
        v=json.loads(self.resource.read_text());v['max_seconds']=601;write(self.resource,v)
        with self.assertRaisesRegex(ValueError,'exactly600'):F.fit_resource(self.resource)
        v['max_seconds']=600;v['job_id']='r5-other';write(self.resource,v)
        with self.assertRaisesRegex(ValueError,'resource declaration'):F.fit_resource(self.resource)
    def command(self):
        argv=['/fixed/cardnet_train','--init',str(F.INIT.resolve()),'--data','/fixed/expert',
              '--out','/fixed/out/net.json','--stats','/fixed/out/train.stats.json','--passes','4']
        for k,v in F.FIXED.items():argv.extend((k,v))
        return {'format':F.FORMAT,'passes':4,'argv':argv,'max_seconds':600,'resource_category':'fit',
                'deck_mutations':False,'deck_search':False,'promote':False,'automatic_long_run':False}
    def test_q_weight_must_use_actual_outcome_and_rejects_extra_flags(self):
        value=self.command();value['argv'][value['argv'].index('--q-weight')+1]='1'
        with self.assertRaisesRegex(ValueError,'--q-weight'):F.validate_command(value)
        value=self.command();value['argv']+=['--practice','/unexpected/practice.cnr']
        with self.assertRaisesRegex(ValueError,'undeclared'):F.validate_command(value)
    def test_repair_checkpoint_cannot_replace_original_v6_initialization(self):
        value=self.command();value['argv'][value['argv'].index('--init')+1]='/fixed/repair-selected/net.json'
        with self.assertRaisesRegex(ValueError,'init/pass'):F.validate_command(value)
    def test_steps_use_full_train_scope_with_positive_rust_rounding(self):
        self.assertEqual(F.expected_steps(1,256),1)
        self.assertEqual(F.expected_steps(4,1000),8)
        self.assertEqual(F.expected_steps(12,1000),23)

class GenericResult(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve();self.out=self.root/'fit';self.out.mkdir()
        self.init=write(self.root/'initial.json',{'config':{'move_nums':188},'reader':{'kind':'parts'}})
        self.patch=patch.object(F,'INIT',self.init);self.patch.start()
        self.value={'native_out':str(self.out),'passes':4,'expected_train':95,'expected_held_out':5,
                    'expected_steps':1,'record_scope':{'usable_expected':100}}
        self.source={'records':100,'record_files':[{'path':str(self.root/'expert.cnr'),'records':100}]}
        self.training={'passes':4,'batch':512,'lr':.0001,'wd':.0001,'q_weight':0.,'value_weight':1.,
            'threads':2,'seed':98330000000,'held_out_every':20,'steps':1,
            'reader':{'residual_decay':1,'residual_drop':.25},
            'records':{'decisions':100,'usable':100,'train':95,'held_out':5,'train_assisted':0,
                       'files':[{'file':str(self.root/'expert.cnr'),'records':100}]}}
        self.save()
    def tearDown(self):self.patch.stop();self.tmp.cleanup()
    def save(self,weights=None):
        (self.out/'net.bin').write_bytes(weights if weights is not None else struct.pack('<3f',.1,.2,.3))
        write(self.out/'net.json',{'config':{'move_nums':188},'reader':{'kind':'parts'},
            'graph_sha256':F.A.GRAPH,'move_contract':'role-participants/6','bin_sha256':F.sha(self.out/'net.bin')})
        write(self.out/'train.stats.json',{'format':'lorcana-cardnet-train/1','out':str(self.out/'net.json'),
            'out_sha256':F.sha(self.out/'net.json'),'bin_sha256':F.sha(self.out/'net.bin'),
            'practice_share':0,'training':self.training})
    def test_complete_finite_generic_result_reports_actual_sampling_scope(self):
        v=F.verify_result(self.value,self.source)
        self.assertTrue(v['finite_weights']);self.assertEqual(v['training_draws_total'],512)
        self.assertIn('does not record per-state',v['draw_scope'])
    def test_silent_partial_corpus_and_wrong_value_target_rejected(self):
        self.training['records']['usable']=99;self.save()
        with self.assertRaisesRegex(ValueError,'skipped'):F.verify_result(self.value,self.source)
        self.training['records']['usable']=100;self.training['q_weight']=1.;self.save()
        with self.assertRaisesRegex(ValueError,'objective'):F.verify_result(self.value,self.source)
    def test_nonfinite_output_weights_rejected_even_with_matching_hashes(self):
        self.save(struct.pack('<f',float('nan')))
        with self.assertRaisesRegex(ValueError,'nonfinite'):F.verify_result(self.value,self.source)

if __name__=='__main__':unittest.main()
