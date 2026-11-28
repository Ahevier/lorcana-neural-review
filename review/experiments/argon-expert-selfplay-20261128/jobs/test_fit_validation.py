"""Minimal expert selection/explicit runtime-extension fixtures; Air only."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
SPEC=importlib.util.spec_from_file_location('expert_fit_validation_test_subject',HERE/'fit_validation.py')
V=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(V)

def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value));return path

class FitAndSelection(unittest.TestCase):
    def test_nonprescribed_generic_pass_recipe_rejected_before_reading_model(self):
        with tempfile.TemporaryDirectory() as d:
            p=write(Path(d)/'result.json',{'format':'lorcana-expert-generic-fit/1','complete':True,'passes':2})
            with self.assertRaisesRegex(ValueError,'nonprescribed'):V.read_fit(p,Path(d)/'encoder.json')
    def test_selection_requires_every_finite_fit(self):
        candidate={'net_file':'/fixed/model.json','bin_sha256':'trained'}
        value={'format':V.FORMAT,'complete':True,'valid':True,'status':'selected','selected_passes':4,
            'candidate':candidate,'decision_before_fresh_gate':True,'gameplay_strength_claim':False,
            'runtime_contract':{'critic':'candidate:self','mulligan':'originalG8','sims':64},
            'deck_mutations':False,'deck_search':False,'promotion':False,'automatic_long_run':False,
            'candidates':[{'passes':1},{'passes':4}]}
        with tempfile.TemporaryDirectory() as d:
            p=write(Path(d)/'selected.json',value)
            with patch.object(V,'model_identity',return_value=candidate):
                with self.assertRaisesRegex(ValueError,'omitted'):V.read_selection(p,Path(d)/'encoder.json')

class ProvenanceFirewall(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.eval=self.root/'evaluation';self.eval.mkdir();(self.eval/'EVAL_ONLY').write_text('reporting only')
        self.control=write(self.eval/'control.json',{'complete':True})
        self.learning=write(self.root/'learning.json',{'training_data':True})
        self.command={'input_hashes':{str(self.learning):V.sha(self.learning)},
                      'provenance_hashes':{str(self.control):V.sha(self.control)}}
    def tearDown(self):self.tmp.cleanup()
    def test_eval_only_provenance_is_hashed_without_entering_learning_inputs(self):
        refs=V.provenance_artifacts(self.command)
        self.assertEqual(refs,[V.artifact(self.control)])
        V.pinned(self.command,self.control,'control unpinned')
        self.assertNotIn(str(self.control),self.command['input_hashes'])
        with self.assertRaisesRegex(ValueError,'evaluation-only'):
            V.F.A.artifact(self.control)
    def test_eval_only_corpus_is_still_rejected_by_unchanged_generic_validator(self):
        write(self.eval/'run.json',{});write(self.eval/'summary.json',{})
        with self.assertRaisesRegex(ValueError,'evaluation-only'):V.F.corpus(self.eval,{})
    def test_changed_and_missing_provenance_files_fail_closed(self):
        self.control.write_text('changed')
        with self.assertRaisesRegex(ValueError,'changed or missing'):V.provenance_artifacts(self.command)
        self.control.unlink()
        with self.assertRaisesRegex(ValueError,'changed or missing'):V.provenance_artifacts(self.command)
    def test_contradictory_duplicate_pin_is_rejected(self):
        self.command['input_hashes'][str(self.control)]='0'*64
        with self.assertRaisesRegex(ValueError,'contradictory'):V.provenance_artifacts(self.command)
        with self.assertRaisesRegex(ValueError,'control unpinned'):V.pinned(self.command,self.control,'control unpinned')
    def test_missing_pin_is_not_satisfied_by_file_existence(self):
        self.command['provenance_hashes']={}
        with self.assertRaisesRegex(ValueError,'control unpinned'):V.pinned(self.command,self.control,'control unpinned')

class SupervisorEvidence(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.rpatch=patch.object(V,'R',self.root/'r5');self.spatch=patch.object(V,'SERVICE',self.root/'service')
        self.rpatch.start();self.spatch.start();self.job='r5-fit-test'
        learning=write(self.root/'training.json',{});control=write(self.root/'evaluation/control.json',{})
        (control.parent/'EVAL_ONLY').write_text('reporting only')
        resource=write(V.R/'prepared-requests'/self.job/'resource.json',{'job_id':self.job,'category':'fit'})
        self.command={'resource':{'job_id':self.job},'input_hashes':{str(learning):V.sha(learning),str(resource):V.sha(resource)},
            'provenance_hashes':{str(control):V.sha(control)}}
        self.command_path=write(V.R/'prepared-requests'/self.job/'command.json',self.command)
        request=write(V.R/'prepared-requests'/self.job/'request.json',{'job_id':self.job})
        pins={**self.command['input_hashes'],**self.command['provenance_hashes'],
              str(self.command_path):V.sha(self.command_path),str(request):V.sha(request)}
        self.execution={'format':'lorcana-air-bounded-supervisor/1','job_id':self.job,
            'claimed_epoch':100.,'finished_epoch':110.,'outcome':'complete','returncode':0,'immutable_inputs':pins}
        self.path=write(V.SERVICE/'jobs'/self.job/'execution.json',self.execution)
    def tearDown(self):self.spatch.stop();self.rpatch.stop();self.tmp.cleanup()
    def test_completed_outer_job_binds_both_pin_maps_and_original_request(self):
        v=V.supervisor_execution(self.command,self.command_path)
        self.assertEqual(v['execution'],V.artifact(self.path));self.assertIn('request',v)
    def test_inner_completion_cannot_override_failed_or_unfinished_outer_job(self):
        write(self.root/'inner/result.json',{'complete':True})
        self.execution['outcome']='failed';write(self.path,self.execution)
        with self.assertRaisesRegex(ValueError,'did not complete'):V.supervisor_execution(self.command,self.command_path)
        self.execution['outcome']='complete';self.execution['finished_epoch']=None;write(self.path,self.execution)
        with self.assertRaisesRegex(ValueError,'did not complete'):V.supervisor_execution(self.command,self.command_path)
    def test_missing_provenance_pin_or_changed_command_is_not_admitted(self):
        key=next(iter(self.command['provenance_hashes']));digest=self.execution['immutable_inputs'].pop(key);write(self.path,self.execution)
        with self.assertRaisesRegex(ValueError,'actual supervisor'):V.supervisor_execution(self.command,self.command_path)
        self.execution['immutable_inputs'][key]=digest;write(self.path,self.execution);self.command_path.write_text('changed')
        with self.assertRaisesRegex(ValueError,'exact generic-fit command'):V.supervisor_execution(self.command,self.command_path)

class RuntimeExtension(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve();self.r5=self.root/'r5';self.r4=self.root/'r4'
        self.rpatch=patch.object(V,'R',self.r5);self.r4patch=patch.object(V,'R4',self.r4);self.rpatch.start();self.r4patch.start()
        self.base_path=write(self.r4/'inputs/core-runtime-binding.json',{})
        self.real_sha=V.sha
        self.shapatch=patch.object(V,'sha',side_effect=lambda p:
            'f0a514a44831e91bddd65b447f5d11b9adbc0e7a8b46e571825f5dbaa9d383f1'
            if Path(p).resolve()==self.base_path else self.real_sha(p));self.shapatch.start()
        self.source=self.root/'source';self.source.mkdir();files=[]
        for i in range(770):
            p=self.source/f'core-{i:04}.rs';p.write_text(str(i));files.append({'file':p.name,'sha256':self.real_sha(p)})
        collector_source=self.source/'crates/planner/src/bin/chain_expert_selfplay.rs'
        collector_source.parent.mkdir(parents=True);collector_source.write_text('fixture collector')
        extension={'file':str(collector_source.relative_to(self.source)),'sha256':self.real_sha(collector_source)}
        old_manifest=write(self.root/'old-manifest.json',{'files':files})
        self.manifest=write(self.r5/'inputs/source-manifest.json',{'source_root':str(self.source),'files':files+[extension]})
        self.engine={'commit':'c'*40,'dirty':False,'crate':'lorcana-planner 0.1.0','profile':'release (opt-level 3)',
                     'rustc':'rustc fixture'}
        self.base={'game_source_manifest':V.artifact(old_manifest),'probe_source_manifest':V.artifact(old_manifest),
            'probe_runtime':{'engine':self.engine},'encoder':{'path':str(self.root/'encoder.json'),'sha256':'unused'}}
        self.basemock=patch.object(V.S,'runtime_core_binding',return_value={'artifact':V.artifact(self.base_path),
            'value':self.base,'input_paths':[str(old_manifest)]});self.basemock.start()
        self.path=self.r5/'inputs/core-runtime-binding.json'
        self.data={'format':'lorcana-expert-core-runtime-binding/1','valid':True,'complete':True,
            'base_binding':{'path':str(self.base_path),
                'sha256':'f0a514a44831e91bddd65b447f5d11b9adbc0e7a8b46e571825f5dbaa9d383f1'},
            'source_manifest':V.artifact(self.manifest)}
        write(self.path,self.data)
    def tearDown(self):
        self.basemock.stop();self.shapatch.stop();self.rpatch.stop();self.r4patch.stop();self.tmp.cleanup()
    def test_changed_core_bytes_rejected_before_executable_or_model_work(self):
        (self.source/'core-0001.rs').write_text('changed')
        with self.assertRaisesRegex(ValueError,'artifact changed'):V.runtime_core_binding(self.path)
    def test_omitted_or_changed_core_manifest_member_rejected(self):
        manifest=json.loads(self.manifest.read_text());manifest['files'][0]['sha256']='0'*64;write(self.manifest,manifest)
        self.data['source_manifest']=V.artifact(self.manifest);write(self.path,self.data)
        with self.assertRaisesRegex(ValueError,'frozen core source'):V.runtime_core_binding(self.path)
    def test_wrong_profile_rejected_without_normalizing_build_identity(self):
        build=write(self.root/'build.json',{'complete':True,'training_updates':0,
            'source_manifest':V.artifact(self.manifest),'unchanged_original_core_files':770,
            'compiler':{'profile':'debug'}})
        self.data['build_result']=V.artifact(build);write(self.path,self.data)
        with self.assertRaisesRegex(ValueError,'profile differs'):V.runtime_core_binding(self.path)
    def executable_fixture(self):
        compiler={'profile':self.engine['profile']}
        for key in ('rustc','cargo'):
            p=self.root/key;p.write_bytes(key.encode());compiler[key]=str(p);compiler[key+'_sha256']=V.sha(p)
        log=self.root/'version.log';log.write_text(self.engine['rustc']+'\n')
        compiler.update(version_log=str(log),version_log_sha256=V.sha(log))
        components={};binaries=[]
        for key,name in (('collector','chain_expert_selfplay'),('trainer','cardnet_train')):
            p=self.r5/'bin'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(name.encode())
            components[key]={'executable':V.artifact(p),'engine':dict(self.engine)};binaries.append(V.artifact(p))
        build=write(self.root/'build.json',{'complete':True,'training_updates':0,
            'source_manifest':V.artifact(self.manifest),'unchanged_original_core_files':770,
            'compiler':compiler,'binaries':binaries})
        self.data.update(components);self.data['build_result']=V.artifact(build);write(self.path,self.data)
    def test_changed_actual_trainer_engine_rejected(self):
        self.executable_fixture();self.data['trainer']['engine']['dirty']=True;write(self.path,self.data)
        with self.assertRaisesRegex(ValueError,'actual compiler/runtime differs'):V.runtime_core_binding(self.path)
    def test_changed_trainer_executable_hash_rejected(self):
        self.executable_fixture();self.data['trainer']['executable']['sha256']='0'*64;write(self.path,self.data)
        with self.assertRaisesRegex(ValueError,'artifact changed'):V.runtime_core_binding(self.path)

if __name__=='__main__':unittest.main()
