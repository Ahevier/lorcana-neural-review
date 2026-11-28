"""Source/artifact binding checks only; no models are evaluated or games run."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

SPEC=importlib.util.spec_from_file_location('bound_runtime_tests',Path(__file__).with_name('fit_validation.py'))
S=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(S)


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value))
    return S.artifact(path)


class CoreRuntimeBinding(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.r=self.root/'r4';self.r1=self.root/'r1'
        for name,value in (('R',self.r),('R1',self.r1)):
            p=mock.patch.object(S,name,value);p.start();self.addCleanup(p.stop)
        old={'commit':'a'*40,'dirty':True,'crate':'planner','rustc':'rustc fixed','profile':'release'}
        new={**old,'commit':'b'*40,'dirty':False};self.old=old;self.new=new
        self.game=self.r1/'bin/eval_games';self.probe=self.r/'bin/chain_value_head_probe'
        for p in (self.game,self.probe):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(str(p).encode())
        self.encoder=self.root/'encoder.json';write(self.encoder,{})
        models=[];self.ids={}
        for role in ('g8','parent','original_v6'):
            p=self.root/role/'net.json';p.parent.mkdir();b=p.with_suffix('.bin');b.write_bytes(role.encode())
            write(p,{'bin':b.name,'bin_sha256':S.sha(b),'graph_sha256':'graph','config':{}})
            self.ids[role]=S.model_identity(p,self.encoder)
            models.append({'role':role,'path':str(p),'header_sha256':S.sha(p),'bin_path':str(b),
                           'bin_sha256':S.sha(b),'graph_sha256':'graph'})
        for name,role in (('G8_BIN_SHA256','g8'),('PARENT_BIN_SHA256','parent'),('ORIGINAL_V6_BIN_SHA256','original_v6')):
            p=mock.patch.object(S,name,self.ids[role]['bin_sha256']);p.start();self.addCleanup(p.stop)
        oldroot,newroot=self.root/'old',self.root/'new';files=[];core=[]
        for relative in ('crates/engine/src/lib.rs','crates/planner/src/az.rs','crates/planner/src/cardnet/model.rs'):
            for root in (oldroot,newroot):
                p=root/relative;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(relative)
            digest=S.sha(oldroot/relative);files.append({'file':relative,'sha256':digest})
            core.append({'file':relative,'game_path':str(oldroot/relative),'probe_path':str(newroot/relative),'sha256':digest})
        source=newroot/'crates/planner/src/bin/chain_value_head_probe.rs';source.parent.mkdir(parents=True);source.write_text('self critic entry point')
        om=write(self.root/'old-manifest.json',{'files':files})
        nm=write(self.root/'new-manifest.json',{'files':files+[{'file':str(source.relative_to(newroot)),'sha256':S.sha(source)}]})
        controls=[]
        for role in ('g8','parent'):
            identity={'candidate':S.probe_model(self.ids[role]),'critic':S.probe_model(self.ids[role]),
                      'engine':new,'settings':S.SETTINGS}
            folder=self.r/'outputs'/role
            run=write(folder/'run.json',{'format':'lorcana-value-head-development-probe/1','identity':identity})
            summary=write(folder/'summary.json',{'format':'lorcana-value-head-development-probe/1','identity':identity,
                'complete':True,'valid':True,'expected_cases':179,'completed_cases':179,'errors':0,'replay_failures':0})
            command=write(folder/'command.json',{'argv':[str(self.probe),'--net',self.ids[role]['net_file']],
                'input_hashes':{str(self.probe):S.sha(self.probe)}})
            wrapper=write(folder/'wrapper.json',{'format':'lorcana-argon-native-stage/1','complete':True,
                'binary_sha256':S.sha(self.probe),'command':command['path'],'command_sha256':command['sha256']})
            controls.append({'tag':role,'run':run,'summary':summary,'wrapper':wrapper})
        game_run=write(self.r1/'run.json',{'engine':old})
        build=write(self.root/'build.json',{'complete':True,'training_updates':0,'source_manifest':nm['path'],
            'source_manifest_sha256':nm['sha256'],'binaries':[S.artifact(self.probe)]})
        self.binding={'format':'lorcana-value-head-core-runtime-binding/1','complete':True,'valid':True,
            'allowed_engine_differences':['commit','dirty'],'game_runtime':{**S.artifact(self.game),'engine':old,'run':game_run},
            'probe_runtime':{**S.artifact(self.probe),'engine':new,'run':controls[0]['run']},
            'game_source_manifest':{**om,'source_root':str(oldroot)},'probe_source_manifest':{**nm,'source_root':str(newroot)},
            'source_files':core,'probe_source':S.artifact(source),'probe_build_result':build,
            'encoder':S.artifact(self.encoder),'models':models,'controls':controls}
        self.path=self.r/'inputs/core-runtime-binding.json'

    def validate(self):
        write(self.path,self.binding)
        return S.runtime_core_binding(self.path,{'engine':self.old,'binary_sha256':S.sha(self.game),
            'critic_mode':'candidate:self'},{'engine':self.new,'probe_binary_sha256':S.sha(self.probe),
            'settings':S.SETTINGS},'graph')

    def test_exact_core_bytes_bind_git_labels_without_rewriting_them(self):
        result=self.validate()
        self.assertNotEqual(result['value']['game_runtime']['engine'],result['value']['probe_runtime']['engine'])
        self.assertIn(str(self.root/'old-manifest.json'),result['input_paths'])

    def test_changed_core_hash_is_rejected(self):
        self.binding['source_files'][0]['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'core source bytes'):self.validate()

    def test_missing_core_file_cannot_pass_as_a_partial_binding(self):
        self.binding['source_files'].pop()
        with self.assertRaisesRegex(ValueError,'omitted'):self.validate()

    def test_profile_difference_is_not_an_allowed_git_label_change(self):
        self.binding['probe_runtime']['engine']={**self.new,'profile':'debug'}
        with self.assertRaisesRegex(ValueError,'beyond Git'):self.validate()

    def test_wrong_probe_hash_is_rejected(self):
        self.binding['probe_runtime']['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'changed core binding reference'):self.validate()

    def test_fixed_g8_critic_in_a_control_cannot_pass_as_self(self):
        control=self.binding['controls'][1]
        raw=S.load(control['run']['path']);raw['identity']['critic']=S.probe_model(self.ids['g8'])
        control['run']=write(Path(control['run']['path']),raw)
        summary=S.load(control['summary']['path']);summary['identity']=raw['identity']
        control['summary']=write(Path(control['summary']['path']),summary)
        with self.assertRaisesRegex(ValueError,'bound self-critic'):self.validate()


if __name__=='__main__':unittest.main()
