"""Pure saved-artifact tests; no native execution or neural inference."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import replay_knowledge as K


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value)+'\n')


class KnowledgeArtifactTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.native=self.root/'shard/native';self.audit=self.root/'shard/knowledge-audit'
        self.native.mkdir(parents=True);self.audit.mkdir()
        self.tasks=self.root/'shard/tasks.jsonl';self.tasks.write_text(json.dumps({'game':20})+'\n')
        self.game_engine={'commit':'frozen games','dirty':True}
        self.audit_engine={'commit':'auditor build','dirty':True}
        self.binary=self.root/'bin/chain_eval_knowledge';self.binary.parent.mkdir();self.binary.write_bytes(b'never executed auditor')
        self.game_binary=self.root/'old/eval_games';self.game_binary.parent.mkdir();self.game_binary.write_bytes(b'never executed game runtime')
        self.base=self.root/'base-binding.json';write(self.base,{'game_runtime':{'path':str(self.game_binary),'sha256':K.sha(self.game_binary),'engine':self.game_engine}})
        refs={}
        for key in ('source_manifest','build_result','control'):
            path=self.root/(key+'.json');write(path,{'fixture':key});refs[key]=K.artifact(path)
        self.binding=self.root/'binding.json';write(self.binding,{'format':'lorcana-expert-core-runtime-binding/1','complete':True,'valid':True,
            'base_binding':K.artifact(self.base),'auditor':{'executable':K.artifact(self.binary),'engine':self.audit_engine,**refs}})
        write(self.native/'run.json',{'engine':self.game_engine});write(self.native/'summary.json',{})
        (self.native/'EVAL_ONLY').write_text('evaluation only\n')
        self.game_file=self.native/'eval-00.jsonl'
        self.game_file.write_text(''.join(json.dumps({'game':40+s,'task_game':20,'a_seat':s,'plies':3})+'\n' for s in (0,1)))
        command=list(map(str,[self.binary,'--tasks',self.tasks,'--eval-dir',self.native,'--out',self.audit]))
        provenance={'argv':command,'native_inherits_supervisor_group':True,'process_group':123,'wrapper_pid':123,'service_id':'air-fixture','job_id':'r5-fixture'}
        write(self.audit.parent/'knowledge-command.json',provenance);write(self.native.parent/'games-command.json',dict(provenance,argv=['never-run-games']))
        files=[self.tasks,self.native/'run.json',self.native/'summary.json',self.native/'EVAL_ONLY',self.game_file]
        self.result={'format':'lorcana-eval-knowledge-audit/1','complete':True,'valid':True,'finished':True,
            'expected_games':2,'games':2,'verified_games':2,**{k:0 for k in K.ZERO_FIELDS},
            'model_loading':False,'search':False,'training':False,'deck_mutations':False,'promotion':False,
            'evaluation_directory':str(self.native),'tasks':K.artifact(self.tasks),'source_files':[K.artifact(p) for p in files],
            'auditor_binary':K.artifact(self.binary),'auditor_engine':self.audit_engine,'evaluated_engine':self.game_engine,'command':command,
            'rows':[{'game':40+s,'task_game':20,'a_seat':s,'valid':True,'final_checked':True,'final_know_errors':0,
                     'knowledge_failures':0,'replay_failures':0,'failing_states':[],'replay_error':None,
                     'state_checks':4,'source_file':str(self.game_file),'source_line':s+1} for s in (0,1)]}
        self.write_result()
        for name,value in (('BINDING',self.binding),('AUDIT_BIN',self.binary)):
            p=patch.object(K,name,value);p.start();self.addCleanup(p.stop)

    def write_result(self,value=None):write(self.audit/'result.json',self.result if value is None else value)
    def check(self):return K.validate_knowledge_audit(self.audit,self.tasks,self.native,2)

    def test_exact_complete_replay_is_bound_to_runtime_sources_and_group(self):
        result=self.check();self.assertEqual(result['knowledge_validation']['knowledge_failures'],0)
        self.assertEqual(result['auditor_runtime']['engine'],self.audit_engine)
        self.assertEqual(result['evaluated_runtime']['engine'],self.game_engine)
        self.assertIn(str(self.game_file),result['input_paths'])
        self.assertEqual(result['knowledge_validation']['audits'],[K.artifact(self.audit/'result.json')])

    def test_any_summary_failure_or_incomplete_count_is_rejected(self):
        for key,value in [('complete',False),('valid',False),('finished',False),('games',1),('verified_games',1),*[(k,1) for k in K.ZERO_FIELDS]]:
            with self.subTest(key=key):
                self.write_result(dict(self.result,**{key:value}))
                with self.assertRaisesRegex(ValueError,'incomplete or nonzero'):self.check()

    def test_final_only_or_per_ply_knowledge_error_fails_even_with_zero_summary(self):
        for key,value in [('final_checked',False),('final_know_errors',1),('knowledge_failures',1),('failing_states',[{'state':'final'}]),('state_checks',3)]:
            x=copy.deepcopy(self.result);x['rows'][0][key]=value;self.write_result(x)
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'per-game'):self.check()

    def test_saved_game_mutation_invalidates_the_audit(self):
        self.game_file.write_text(self.game_file.read_text()+'\n')
        with self.assertRaisesRegex(ValueError,'complete saved-game'):self.check()

    def test_missing_or_extra_saved_file_is_rejected(self):
        (self.native/'eval-01.jsonl').write_text('')
        with self.assertRaisesRegex(ValueError,'complete saved-game'):self.check()

    def test_missing_or_duplicate_per_game_audits_fail(self):
        x=copy.deepcopy(self.result);x['rows'].pop();self.write_result(x)
        with self.assertRaisesRegex(ValueError,'per-game audit evidence'):self.check()
        x=copy.deepcopy(self.result);x['rows'][1]=x['rows'][0];self.write_result(x)
        with self.assertRaisesRegex(ValueError,'duplicate/unknown'):self.check()

    def test_unreviewed_auditor_or_changed_game_engine_fails(self):
        x=dict(self.result,auditor_engine={'commit':'other'});self.write_result(x)
        with self.assertRaisesRegex(ValueError,'auditor binary/engine'):self.check()
        x=dict(self.result,evaluated_engine={'commit':'other'});self.write_result(x)
        with self.assertRaisesRegex(ValueError,'saved-game engine'):self.check()

    def test_audit_cannot_run_in_another_supervisor_group_or_job(self):
        path=self.audit.parent/'knowledge-command.json';value=json.loads(path.read_text());value['job_id']='r5-other';write(path,value)
        with self.assertRaisesRegex(ValueError,'same supervised group'):self.check()

    def test_audit_command_cannot_include_models_or_different_inputs(self):
        x=copy.deepcopy(self.result);x['command'].extend(['--model','unrelated']);self.write_result(x)
        with self.assertRaisesRegex(ValueError,'fixed replay-only invocation'):self.check()

    def test_changed_auditor_or_source_binding_artifact_fails(self):
        self.binary.write_bytes(b'changed binary')
        with self.assertRaisesRegex(ValueError,'source evidence changed'):self.check()


if __name__=='__main__':unittest.main()
