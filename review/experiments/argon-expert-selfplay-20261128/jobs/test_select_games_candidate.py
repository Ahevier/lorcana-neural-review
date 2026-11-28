"""Fixed expert-development selection rules; run on Air, no inference."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
SPEC=importlib.util.spec_from_file_location('expert_selector_test_subject',HERE/'select_games_candidate.py')
M=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(M)

class DecisionRules(unittest.TestCase):
    def setUp(self):
        self.cases={'win-a':{'kind':'proof'},'win-b':{'kind':'proof'},'pair':{'kind':'verified_teacher'}}
        self.g8={'identity':{'bin_sha256':'g8'},'rows':{'win-a':{'score':1},'win-b':{'score':1}}}
        self.parent={'identity':{'bin_sha256':'v6'},'metrics':{'score':.51}}
    def candidate(self,score=.54,passes=4):
        return {'identity':{'bin_sha256':'trained'},'passes':passes,'games':{'metrics':{'score':score}},
                'probe':{'rows':{'win-a':{'score':1},'win-b':{'score':1},'pair':{'score':-1}},
                         'metrics':{'unguarded_proof':0,'policy_loss':999}}}
    def test_strictly_beats_both_half_and_original_parent(self):
        self.assertTrue(M.eligibility(self.candidate(),self.g8,self.parent,self.cases)['eligible'])
        self.assertFalse(M.eligibility(self.candidate(.51),self.g8,self.parent,self.cases)['eligible'])
        low_parent=copy.deepcopy(self.parent);low_parent['metrics']['score']=.49
        self.assertFalse(M.eligibility(self.candidate(.5),self.g8,low_parent,self.cases)['eligible'])
    def test_one_guarded_proof_drop_cannot_be_hidden_by_aggregate_gain(self):
        c=self.candidate(.9);c['probe']['rows']['win-b']['score']=0
        c['probe']['metrics']['unguarded_proof']=96
        v=M.eligibility(c,self.g8,self.parent,self.cases)
        self.assertFalse(v['eligible']);self.assertEqual(v['guarded_proof_drop_case_ids'],['win-b'])
    def test_ranking_uses_games_then_smallest_pass_count_only(self):
        one,four,twelve=(self.candidate(.54,p) for p in (1,4,12))
        one['probe']['metrics']['policy_loss']=99999
        twelve['probe']['metrics']['policy_loss']=0
        self.assertEqual(max([four,twelve,one],key=M.rank_key)['passes'],1)
        twelve['games']['metrics']['score']=.541
        self.assertEqual(max([four,twelve,one],key=M.rank_key)['passes'],12)
    def test_control_model_is_not_an_eligible_trained_candidate(self):
        c=self.candidate();c['identity']['bin_sha256']='v6'
        self.assertFalse(M.eligibility(c,self.g8,self.parent,self.cases)['eligible'])

class GameEvidence(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.p=self.root/'score.json';self.p.write_text('{}')
        self.identity={'net_file':'/fixed/candidate.json'}
        self.result={'identity':self.identity,'metrics':{'games':384,'deal_clusters':96,'score':.55},
            'runtime':{'critic_mode':'candidate:self'},'evidence':[M.S.artifact(self.p)],
            'knowledge_validation':{'complete':True,'knowledge_failures':0,'replay_failures':0,
                                    'audits':[M.S.artifact(self.p)]}}
    def tearDown(self):self.tmp.cleanup()
    def checked(self,value):
        with patch.object(M.G,'read_score',return_value=value):
            return M.checked_games(self.p,self.identity,self.p,self.p)
    def test_explicit_knowledge_audit_is_required(self):
        self.assertEqual(self.checked(copy.deepcopy(self.result))['metrics']['games'],384)
        bad=copy.deepcopy(self.result);del bad['knowledge_validation']
        with self.assertRaisesRegex(ValueError,'explicit complete'):self.checked(bad)
    def test_audit_failure_or_nonself_critic_rejected(self):
        bad=copy.deepcopy(self.result);bad['knowledge_validation']['knowledge_failures']=1
        with self.assertRaisesRegex(ValueError,'knowledge audit'):self.checked(bad)
        bad=copy.deepcopy(self.result);bad['runtime']['critic_mode']='originalG8'
        with self.assertRaisesRegex(ValueError,'candidate critic'):self.checked(bad)
    def test_missing_deal_or_changed_audit_artifact_rejected(self):
        bad=copy.deepcopy(self.result);bad['metrics']['games']=383
        with self.assertRaisesRegex(ValueError,'384'):self.checked(bad)
        bad=copy.deepcopy(self.result);bad['knowledge_validation']['audits'][0]['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'artifact changed'):self.checked(bad)

if __name__=='__main__':unittest.main()
