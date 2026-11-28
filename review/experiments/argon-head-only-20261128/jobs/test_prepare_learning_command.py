"""Artifact-only request preparation checks; no native execution or queue writes."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

P=Path(__file__).resolve().parent/'prepare_learning_command.py'
SPEC=importlib.util.spec_from_file_location('prepare_argon_learning',P)
H=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(H)

def write(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v)+'\n')

def records(p,vs):
    Path(p).write_text(''.join(json.dumps(v)+'\n' for v in vs))

class RequestPreparationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.r=Path(self.tmp.name).resolve();self.d=self.r/'data';self.d.mkdir()
        for name in ['PLAN.md','DATA_CONTRACT.md','SELECTION.md','jobs/fit_validation.py','jobs/select_games_candidate.py','jobs/development_eval.py','jobs/launch.py','jobs/run_native.py']:
            p=self.r/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('immutable fixture '+name+'\n')
        self.dev=self.r/'tasks/development/all.jsonl';self.dev.parent.mkdir(parents=True)
        records(self.dev,[{'pair':p,'start':st,'game':p*2+st}for p in range(98_170_000_000,98_170_000_096)for st in(0,1)])
        self.devmanifest=self.dev.with_name('manifest.json');write(self.devmanifest,{'sha256':H.sha(self.dev),'deals':96,
                  'seed_range':[98_170_000_000,98_170_000_095],'sample_seed':'argon-head-only:development-001',
                  'evaluation_games':384,'deck_mutations':False})
        self.validators=[]
        for name in ['paired-validator.py','fixed-tasks.py','source-bank.json']:
            p=self.r/name;p.write_text('fixture dependency '+name);self.validators.append(p)
        pv=mock.patch.object(H,'DEVELOPMENT_VALIDATORS',self.validators);pv.start();self.addCleanup(pv.stop)
        self.gamebin=self.r/'bin/eval_games';self.gamebin.parent.mkdir(parents=True);self.gamebin.write_bytes(b'fixed game runtime')
        pb=mock.patch.object(H,'FROZEN_GAMES_BINARY',self.gamebin);pb.start();self.addCleanup(pb.stop)
        self.py=self.r/'python';self.py.write_bytes(b'interpreter fixture')
        self.enc=self.r/'encoder.json';write(self.enc,{'schema':'fixture'})
        self.g8=self.model('g8',b'G8 fixture',False);self.init=self.model('init',b'V6 fixture',True)
        patch=mock.patch.object(H,'G8_SHA',H.sha(self.g8.with_suffix('.bin')));patch.start();self.addCleanup(patch.stop)
        patch2=mock.patch.object(H,'R2',self.r);patch2.start();self.addCleanup(patch2.stop)
        patch1=mock.patch.object(H,'R1',self.r);patch1.start();self.addCleanup(patch1.stop)
        self.orig=self.r/'original';write(self.orig/'run.json',{});write(self.orig/'summary.json',{})
        self.tasks=self.d/'tasks.jsonl';self.tasks.write_text('immutable tasks fixture\n')
        self.cnr=self.d/'obs.cnr';self.cnr.write_bytes(b'canonical carrier record fixture')
        gs=[g for g in range(100) if H.mix64(g//2)%5!=0];dv=next(g for g in range(100) if H.mix64(g//2)%5==0)
        self.labels=self.d/'labels.jsonl';records(self.labels,[{'game':gs[0],'ply':3,'kind':'proof'},
                  {'game':gs[1],'ply':4,'kind':'full_teacher'},{'game':dv,'ply':5,'kind':'full_teacher'}])
        self.original={'directory':str(self.orig),'run_sha256':H.sha(self.orig/'run.json'),
                       'summary_sha256':H.sha(self.orig/'summary.json'),'record_files':[],'game_files':[]}
        self.init_identity={'path':str(self.init),'header_sha256':H.sha(self.init),'bin_sha256':H.sha(self.init.with_suffix('.bin'))}
        self.run={'format':'lorcana-full-policy-data/1','complete':True,'training_data':True,'verify':True,'policy_updates':0,
                  'deck_mutations':False,'deck_search':False,'source_original':self.original,'tasks':str(self.tasks),
                  'tasks_sha256':H.sha(self.tasks),'actor_initialization':self.init_identity}
        self.v6=self.r/'source-v6';write(self.v6/'run.json',{'source_original':self.original})
        write(self.v6/'summary.json',{'record_files':[{'path':str(self.cnr),'sha256':H.sha(self.cnr),'records':3}],
              'labels_file':{'path':str(self.labels),'sha256':H.sha(self.labels),'records':3}})
        self.run['source_data']={'directory':str(self.v6),'run_sha256':H.sha(self.v6/'run.json'),
                                 'summary_sha256':H.sha(self.v6/'summary.json'),'labels_sha256':H.sha(self.labels)}
        self.run['shard_inputs']=[]
        write(self.d/'run.json',self.run)
        write(self.d/'summary.json',{'format':'lorcana-full-policy-data/1','complete':True,'valid':True,'errors':0,'unfinished':0,'missing_games':0,'verify_failed':0,
              'record_files':[{'path':str(self.cnr),'sha256':H.sha(self.cnr),'records':3}],
              'labels_file':{'path':str(self.labels),'sha256':H.sha(self.labels),'records':3}})
        self.cases=self.r/'inputs/development-cases.jsonl';self.cases.parent.mkdir();self.cases.write_text('{"fixed_case":true}\n')
        self.manifest={'format':'lorcana-repair-development-cases/1','complete':True,'case_file_sha256':H.sha(self.cases),
                       'labels_file':str(self.labels),'labels_file_sha256':H.sha(self.labels),
                       'source_run':str(self.d/'run.json'),'source_run_sha256':H.sha(self.d/'run.json'),
                       'original_source':self.original,'actor_initialization':self.init_identity,
                       'checkpoint':{'path':str(self.g8)}}
        write(str(self.cases)+'.manifest.json',self.manifest)
        pl=mock.patch.object(H,'SOURCE_LABEL_SHA',H.sha(self.labels));pl.start();self.addCleanup(pl.stop)
        pc=mock.patch.object(H,'FIXED_CASE_SHA',H.sha(self.cases));pc.start();self.addCleanup(pc.stop)
        pm=mock.patch.object(H,'FIXED_MANIFEST_SHA',H.sha(str(self.cases)+'.manifest.json'));pm.start();self.addCleanup(pm.stop)
        for name in ['chain_repair_probe','chain_full_policy_head_fit']:
            p=self.r/'bin'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'native fixture '+name.encode())
    def model(self,name,b,v6):
        p=self.r/'assets'/name/'net.json';p.parent.mkdir(parents=True,exist_ok=True);p.with_suffix('.bin').write_bytes(b)
        write(p,{'bin':'net.bin','bin_sha256':H.sha(p.with_suffix('.bin')),'move_contract':'role-participants/6'if v6 else None});return p
    def args(self,stage,name):
        return H.parser().parse_args([stage,'--id',name,'--run-root',str(self.r),'--data',str(self.d),
                    '--cases',str(self.cases),'--development-tasks',str(self.dev),'--development-manifest',str(self.devmanifest),'--python',str(self.py),'--g8',str(self.g8),'--encoder',str(self.enc)])
    def test_fit_request_has_exact_budget_authorization_and_transitive_pins(self):
        report=H.create(self.args('fit','fit-request'))
        self.assertFalse(report['queued']);self.assertFalse(report['launched'])
        request=H.load(report['request']);command=H.load(Path(report['request']).with_name('command.json'))
        self.assertEqual(request['kind'],'short_training');self.assertEqual(request['training_authorization'],H.AUTH)
        argv=command['argv'];self.assertEqual(argv[argv.index('--max-steps')+1],'1024');self.assertEqual(argv[argv.index('--threads')+1],'2')
        self.assertEqual(argv[argv.index('--max-seconds')+1],'1600')
        for p in [self.cases,Path(str(self.cases)+'.manifest.json'),self.r/'SELECTION.md',self.r/'jobs/fit_validation.py',
                  self.cnr,self.labels,self.init,self.init.with_suffix('.bin'),self.enc,self.dev,self.devmanifest,
                  self.r/self.r/'jobs/select_games_candidate.py',self.r/'jobs/development_eval.py',self.gamebin,*self.validators]:self.assertEqual(command['input_hashes'][str(p)],H.sha(p))
        self.assertFalse((self.r/'service/queue').exists());self.assertEqual(request['timeout_seconds'],1800)
    def test_sampling_counts_use_all_training_rows_without_oversampling(self):
        result=H.sampling_expectations(self.labels)
        self.assertEqual(result['training_records'],2);self.assertEqual(result['development_records'],1)
        self.assertEqual(result['maximum_training_draws'],131072)
        self.assertEqual(result['expected_draws_by_kind_at_maximum'],{'proof':65536.,'full_teacher':65536.})
    def test_case_generation_is_not_an_available_stage(self):
        with self.assertRaises(SystemExit):self.args('cases','case-request')
        self.assertFalse((self.r/'prepared-requests/case-request').exists())
    def test_changed_labels_refuse_to_prepare_fit(self):
        with self.labels.open('a')as f:f.write('\n')
        with self.assertRaisesRegex(ValueError,'changed input'):H.create(self.args('fit','changed-labels'))
        self.assertFalse((self.r/'prepared-requests/changed-labels').exists())
    def test_request_bundle_cannot_be_overwritten(self):
        args=self.args('fit','fixed-bundle');report=H.create(args);before=H.sha(report['request'])
        with self.assertRaisesRegex(ValueError,'overwrite'):H.create(args)
        self.assertEqual(before,H.sha(report['request']))

    def test_changed_development_schedule_is_refused_before_request_creation(self):
        with self.dev.open('a')as f:f.write('\n')
        with self.assertRaisesRegex(ValueError,'fixed development-game schedule differs'):H.create(self.args('fit','changed-development'))
        self.assertFalse((self.r/'prepared-requests/changed-development').exists())
    def test_missing_start_in_development_schedule_is_refused(self):
        values=H.lines(self.dev);records(self.dev,values[:-1]);m=H.load(self.devmanifest);m['sha256']=H.sha(self.dev);write(self.devmanifest,m)
        with self.assertRaisesRegex(ValueError,'192 two-start tasks'):H.create(self.args('fit','missing-development'))

if __name__=='__main__':unittest.main()
