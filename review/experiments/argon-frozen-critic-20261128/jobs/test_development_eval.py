"""R6 fixed-composition/schedule/budget/paired metadata tests; Air only."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v);return v
D=module('r6_development_test_subject',HERE/'development_eval.py')
M=module('r6_selector_test_subject',HERE/'select_games_candidate.py')

class Metadata(unittest.TestCase):
    def test_actor_is_unchanged_but_both_critic_and_openers_are_original_g8(self):
        actor=Path('/fixed/unchanged-r5.json');argv=D.eval_command(actor,Path('/fixed/native'))
        values=lambda key:argv[argv.index(key)+1]
        self.assertEqual(values('--a-net'),actor)
        for key in ('--a-value-net','--a-mulligan-net','--b-net','--b-value-net','--b-mulligan-net'):
            self.assertEqual(values(key),D.G8)
        self.assertEqual(values('--tasks'),D.D5.TASKS);self.assertEqual(values('--az-sims'),'64')
    def test_changed_reused_task_bytes_are_rejected(self):
        with patch.object(D,'sha',return_value='0'*64):
            with self.assertRaisesRegex(ValueError,'exact reused'):D.fixed_tasks()
    def cells(self,value):return {(p,s,a):(value,{}) for p in range(96) for s in (0,1) for a in (0,1)}
    def test_paired_effect_uses_96_deal_clusters_and_is_reporting_only(self):
        old=self.cells(.5);new=self.cells(.5)
        for key in new:
            if key[0]<48:new[key]=(1.,{})
        v=D.paired_effect(new,old)
        self.assertEqual(v['score_difference_frozen_minus_self'],.25)
        self.assertEqual(v['deal_clusters'],96);self.assertTrue(v['reporting_only'])
    def test_paired_effect_rejects_missing_cell(self):
        old=self.cells(.5);new=self.cells(.5);new.pop((0,0,0))
        with self.assertRaisesRegex(ValueError,'identical384'):D.paired_effect(new,old)
    def test_activation_requires_650_remaining_original_development_seconds(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve()/'r6'
            with patch.object(D,'R',root),patch.object(D,'r5_result',return_value={}),patch.object(D,'fixed_tasks',return_value={}),\
                 patch.object(D,'resource_snapshot',return_value={'remaining_category_seconds':{'development':649.9},'remaining_global_seconds':9000}):
                with self.assertRaisesRegex(ValueError,'less than650'):D.prepare(root/'prepared')
            self.assertFalse((root/'prepared').exists())
    def test_paired_improvement_does_not_replace_fixed_gameplay_ranking(self):
        a={'passes':1,'games':{'metrics':{'score':.54},'paired_self_critic':{'score_difference_frozen_minus_self':-.1}}}
        b={'passes':12,'games':{'metrics':{'score':.53},'paired_self_critic':{'score_difference_frozen_minus_self':.5}}}
        self.assertEqual(max([a,b],key=M.rank_key)['passes'],1)
        b['games']['metrics']['score']=.54
        self.assertEqual(max([a,b],key=M.rank_key)['passes'],1)

if __name__=='__main__':unittest.main()
