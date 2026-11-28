#!/usr/bin/env python3
"""R6 uses the exact archived R1 G8-critic probe; metadata/validation only unless explicitly run."""
from __future__ import annotations
import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/argon-frozen-critic-20261128'
R1=L/'planner/runs/argon-repair-20261128'
R3=L/'planner/runs/argon-head-only-20261128'
R5=L/'planner/runs/argon-expert-selfplay-20261128'
C=L/'planner/runs/air-learning-chain-20261127'
OLD=L/'planner/runs/meta-learning-repair-20261127'
PROBE_BINARY=R1/'bin/chain_repair_probe'
PROBE_BINARY_SHA256='edefa35500f58fd30f0bc3d57163024c8ab554a777725162fe980facaeb32764'
PROBE_SOURCE=L/'worktrees/argon-repair-20261128/crates/planner/src/bin/chain_repair_probe.rs'
PROBE_SOURCE_SHA256='113794e70ad92a3abcd88868b3e939aabe7ac90cfc81d7f7f5c3e6585e1eb083'
SOURCE_MANIFEST=R1/'inputs/source-manifest.json'
SOURCE_MANIFEST_SHA256='295aae454112a7e33bc08028527b0100ecd543e43737af826126a7e985f3c29c'
CASE_PATH=R1/'inputs/development-cases.jsonl'
G8=OLD/'assets/g8/net-008.json'
ENC=OLD/'assets/encoder.json'
BINDING=R/'inputs/core-runtime-binding.json'
FORMAT='lorcana-frozen-critic-core-runtime-binding/1'
sys.path.insert(0,str(R5/'jobs'))
from resource_budget import BudgetJob, declaration


def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
S=module('r6_original_g8_probe_validation',R3/'jobs/fit_validation.py')
V5=module('r6_unchanged_expert_fit_validation',R5/'jobs/fit_validation.py')
require,load,sha,artifact=S.require,S.load,S.sha,S.artifact
read_cases,probe_model,model_identity=S.read_cases,S.probe_model,S.model_identity
FIXED_CASE_SHA,FIXED_MANIFEST_SHA=S.FIXED_CASE_SHA,S.FIXED_MANIFEST_SHA


def atomic(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_name(path.name+'.tmp')
    temp.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n');temp.replace(path)


def checked(item):
    p=Path(item['path']);require(p.is_absolute() and p.is_file() and not p.is_symlink()
        and sha(p)==item['sha256'],'frozen-probe binding artifact changed: '+str(p));return p.resolve()


def prepare_binding(out=BINDING):
    """Construct a reviewable binding from existing immutable evidence; no model execution."""
    out=Path(out).resolve();require(out==BINDING.resolve() and not out.exists(),'new fixed R6 binding path required')
    base=V5.runtime_core_binding(R5/'inputs/core-runtime-binding.json')
    old=load(base['value']['base_binding']['path'])
    require(sha(PROBE_BINARY)==PROBE_BINARY_SHA256 and sha(PROBE_SOURCE)==PROBE_SOURCE_SHA256
        and sha(SOURCE_MANIFEST)==SOURCE_MANIFEST_SHA256,'archived original G8-critic probe/source changed')
    controls=[]
    for tag in ('g8','init'):
        native=R1/'outputs'/f'probe-{tag}-00';wrapper=R1/'outputs'/f'probe-{tag}-00-check/result.json'
        controls.append(dict(tag=tag,wrapper=artifact(wrapper),run=artifact(native/'run.json'),
                             summary=artifact(native/'summary.json'),cases=artifact(native/'cases.jsonl')))
    result=dict(format=FORMAT,complete=True,valid=True,base_binding=base['artifact'],
        probe_runtime=dict(executable=artifact(PROBE_BINARY),source=artifact(PROBE_SOURCE),
            source_manifest=artifact(SOURCE_MANIFEST),engine=load(controls[0]['run']['path'])['identity']['engine']),
        game_runtime=old['game_runtime'],historical_controls=controls,
        abi=dict(record_format='lorcana-cardnet-records/5',move_contract='role-participants/6',
            supported_actor_moves=[4,6],case_file_sha256=FIXED_CASE_SHA,case_manifest_sha256=FIXED_MANIFEST_SHA,
            graph_sha256=V5.F.A.GRAPH,encoder_sha256=V5.F.A.ENC),
        critic_mode='originalG8',current_actors_unchanged=True,new_native_code=False,
        interpretation='Exact archived executable and raw IDs retained. R5 byte-coverage proof includes every original R1 source/ABI definition; this is not the SELF-critic probe.')
    atomic(out,result);return runtime_core_binding(out)


def runtime_core_binding(path=BINDING,game_runtime=None,probe_common=None,graph_sha256=None,command=None):
    """Extend, never relabel, the unchanged R5 SELF source proof."""
    path=Path(path).resolve();require(path==BINDING.resolve(),'unexpected R6 binding path')
    value=load(path);require(value.get('format')==FORMAT and value.get('complete') is True
        and value.get('valid') is True and value.get('critic_mode')=='originalG8','incomplete/wrong R6 probe binding')
    require(checked(value['base_binding'])==(R5/'inputs/core-runtime-binding.json').resolve(),
            'R6 does not extend the exact R5 binding')
    # Passing a frozen critic mode to this old validator would incorrectly try
    # to relabel its SELF contract. Validate its original contract independently.
    base=V5.runtime_core_binding(value['base_binding']['path'])
    old=load(base['value']['base_binding']['path'])
    game=old['game_runtime'];require(value.get('game_runtime')==game,'frozen raw game runtime changed')
    refs={path,*map(Path,base['input_paths'])}
    runtime=value['probe_runtime'];binary=checked(runtime['executable']);source=checked(runtime['source']);manifest_path=checked(runtime['source_manifest'])
    require(binary==PROBE_BINARY.resolve() and runtime['executable']['sha256']==PROBE_BINARY_SHA256
        and source==PROBE_SOURCE.resolve() and runtime['source']['sha256']==PROBE_SOURCE_SHA256
        and manifest_path==SOURCE_MANIFEST.resolve() and runtime['source_manifest']['sha256']==SOURCE_MANIFEST_SHA256,
        'probe executable/source/manifest is not the exact archived original G8-critic build')
    require(old['game_source_manifest']['path']==str(manifest_path)
        and old['game_source_manifest']['sha256']==SOURCE_MANIFEST_SHA256,
        'archived probe does not share the reviewed game source/ABI manifest')
    manifest=load(manifest_path);mapping={x['file']:x['sha256'] for x in manifest['files']}
    covered=load(checked(base['value']['source_manifest']));covered_map={x['file']:x['sha256'] for x in covered['files']}
    require(len(mapping)==770 and all(covered_map.get(k)==v for k,v in mapping.items())
        and mapping.get('crates/planner/src/bin/chain_repair_probe.rs')==PROBE_SOURCE_SHA256,
        'R5 core/ABI proof does not contain every exact original probe source definition')
    refs.update((binary,source,manifest_path));controls=value.get('historical_controls')
    require(isinstance(controls,list) and {x.get('tag') for x in controls}=={'g8','init'} and len(controls)==2,
            'archived G8 and V6 ABI controls missing')
    for control in controls:
        for name in ('wrapper','run','summary','cases'):refs.add(checked(control[name]))
        wrapper,run,summary=(load(control[k]['path']) for k in ('wrapper','run','summary'))
        require(wrapper.get('format')=='lorcana-argon-native-stage/1' and wrapper.get('complete') is True
            and wrapper.get('binary_sha256')==PROBE_BINARY_SHA256,'historical probe executable evidence changed')
        identity=run.get('identity',{})
        require(identity==summary.get('identity') and identity.get('engine')==runtime['engine']==game['engine']
            and identity.get('settings')==S.SETTINGS and identity.get('case_file_sha256')==FIXED_CASE_SHA
            and identity.get('case_manifest_sha256')==FIXED_MANIFEST_SHA
            and summary.get('complete') is True and summary.get('valid') is True
            and summary.get('expected_cases')==summary.get('completed_cases')==179
            and summary.get('errors')==summary.get('replay_failures')==0,
            'historical probe did not use the original raw engine/critic/ABI/full fixed cases')
        expected_bin=V5.G8_BIN_SHA256 if control['tag']=='g8' else V5.ORIGINAL_V6_BIN_SHA256
        require(identity.get('candidate',{}).get('bin_sha256')==expected_bin,'historical probe actor control changed')
        case_list,case_map,_=read_cases(CASE_PATH)
        historical=S.rows(control['cases']['path'])
        require(len(historical)==179 and {r.get('case_id') for r in historical}==set(case_map),
                'historical probe control does not cover exact full fixed cases')
        for row in historical:S.validate_row(row,case_map[row['case_id']])
        command_path=Path(wrapper['command']);require(sha(command_path)==wrapper['command_sha256'],
                'historical probe command identity changed')
        recorded=load(command_path)
        require(Path(recorded['argv'][0]).resolve()==binary and run.get('command')==recorded['argv'],
                'historical control used another probe executable/command')
        refs.add(command_path.resolve())
    expected_abi=dict(record_format='lorcana-cardnet-records/5',move_contract='role-participants/6',supported_actor_moves=[4,6],
        case_file_sha256=FIXED_CASE_SHA,case_manifest_sha256=FIXED_MANIFEST_SHA,
        graph_sha256=V5.F.A.GRAPH,encoder_sha256=V5.F.A.ENC)
    require(value.get('abi')==expected_abi,'frozen probe CNR/model/encoder ABI contract changed')
    if graph_sha256 is not None:require(graph_sha256==expected_abi['graph_sha256'],'R6 graph differs')
    if game_runtime is not None:
        require(game_runtime.get('binary_sha256')==game['sha256'] and game_runtime.get('engine')==game['engine']
            and game_runtime.get('critic_mode')=='originalG8','frozen-critic game runtime differs')
    if probe_common is not None:
        require(probe_common.get('probe_binary_sha256')==PROBE_BINARY_SHA256
            and probe_common.get('engine')==runtime['engine'] and probe_common.get('settings')==S.SETTINGS,
            'current probe runtime/critic differs from archived binding')
    if command is not None:
        for p in refs:S.pinned(command,p,'R6 source/core/probe evidence was not pinned')
    return dict(artifact=artifact(path),value=value,input_paths=sorted(map(str,refs)),base_binding=base['artifact'])


def read_probe_group(folders,expected,cases_list,cases,case_path,case_manifest,g8,initial,run_root=R,binary=PROBE_BINARY):
    require(Path(binary).resolve()==PROBE_BINARY.resolve() and sha(binary)==PROBE_BINARY_SHA256,
            'SELF or rebuilt probe cannot substitute for archived frozen-G8 probe')
    require(sha(case_path)==FIXED_CASE_SHA and sha(str(case_path)+'.manifest.json')==FIXED_MANIFEST_SHA
        and len(cases_list)==179,'exact full179 frozen cases required')
    result=S.read_probe_group(folders,expected,cases_list,cases,case_path,case_manifest,g8,initial,run_root,binary)
    binding=runtime_core_binding(probe_common=result['common'],graph_sha256=expected['graph_sha256'])
    for folder in folders:
        wrapper=S.check_wrapper(folder,'chain_repair_probe',run_root,binary)
        run=load(wrapper['native']/'run.json');require(run.get('command')==wrapper['command']['argv'],'actual archived probe command differs')
        trace=load(Path(folder)/'native-command.json')
        require(trace.get('argv')==run['command'] and trace.get('native_inherits_supervisor_group') is True
            and trace.get('wrapper_pid')==trace.get('process_group') and trace.get('service_id') and trace.get('job_id'),
            'frozen probe lacks same-group supervision provenance')
        runtime_core_binding(command=wrapper['command'])
    result['core_binding']=binding['artifact'];return result


def add(pins,path,digest=None):
    item=artifact(path);require(digest is None or item['sha256']==digest,'fixed native input differs');pins[item['path']]=item['sha256'];return Path(item['path'])

def admitted_model(net):
    net=Path(net).resolve()
    if net==G8.resolve():
        identity=model_identity(net,ENC)
        require(identity['bin_sha256']==V5.G8_BIN_SHA256 and identity['encoder_sha256']==V5.F.A.ENC
            and identity['graph_sha256']==V5.F.A.GRAPH,'original G8 control changed')
        return identity,None,'g8'
    if net==V5.F.INIT.resolve():return V5.admitted_candidate(net,None,ENC)
    for passes in (1,4,12):
        if net==(R5/'outputs'/f'fit-pass{passes:02}'/'net.json').resolve():
            return V5.admitted_candidate(net,R5/'outputs'/f'fit-pass{passes:02}-check/result.json',ENC)
    raise ValueError('only exact unchanged G8/V6/R5-pass1/4/12 actors are in scope')


def prepare_command(net,command_path,native_out,resource_path,stage):
    command_path,native_out=Path(command_path).resolve(),Path(native_out).resolve()
    require(not command_path.exists() and not native_out.exists(),'refuse existing command/native output')
    cases_list,cases,manifest=read_cases(CASE_PATH)
    require(sha(CASE_PATH)==FIXED_CASE_SHA and sha(str(CASE_PATH)+'.manifest.json')==FIXED_MANIFEST_SHA and len(cases_list)==179,
        'fixed179case set changed')
    expected,passes,tag=admitted_model(net)
    net=Path(expected['net_file'])
    require(expected['bin_sha256'] in (V5.G8_BIN_SHA256,V5.ORIGINAL_V6_BIN_SHA256) or passes in (1,4,12),
            'R6 probes admit only unchanged G8/V6/R5 actors')
    budget=declaration(load(resource_path)['job_id'],root=R5)
    require(Path(budget['path'])==Path(resource_path).resolve() and budget['category']=='development'
        and budget['max_seconds']==10,'probe must pin exactly10 total supervised seconds')
    binding=runtime_core_binding();pins={}
    for p in [*map(Path,binding['input_paths']),CASE_PATH,Path(str(CASE_PATH)+'.manifest.json'),Path(manifest['labels_file']),Path(manifest['source_run']),
              Path(__file__),R3/'jobs/fit_validation.py',R5/'jobs/fit_validation.py',R5/'jobs/resource_budget.py',R5/'jobs/lifecycle.py',C/'jobs/onpolicy_supervised_job.py',R/'PLAN.md',R/'SELECTION.md',Path(resource_path)]:add(pins,p)
    for identity in (expected,model_identity(G8,ENC),model_identity(V5.F.INIT,ENC)):
        p=add(pins,identity['net_file']);add(pins,p.with_name(load(p)['bin']));add(pins,identity['encoder_file'])
    original=manifest['original_source'];source=Path(original['directory'])
    for name,digest in (('run.json',original['run_sha256']),('summary.json',original['summary_sha256'])):add(pins,source/name,digest)
    old_run,old_summary=load(source/'run.json'),load(source/'summary.json')
    for item in original['game_files']+old_summary['record_files']:add(pins,item['path'],item['sha256'])
    for child in old_run.get('aggregation',{}).get('children',[]):
        for name,key in (('run.json','run_sha256'),('summary.json','summary_sha256')):add(pins,Path(child['directory'])/name,child[key])
    argv=list(map(str,[PROBE_BINARY,'--cases',CASE_PATH,'--original-source',source,'--net',net,'--g8',G8,'--encoder',ENC,
        '--out',native_out,'--max-seconds','8','--shard-index','0','--shards','1']))
    result=dict(format='lorcana-argon-native-command/1',stage=stage,argv=argv,input_hashes=dict(sorted(pins.items())),
        resource_category='development',resource=budget,model=expected,passes=passes,tag=tag,
        deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
    atomic(command_path,result);return result


def run_command(command_path,out):
    command_path,out=Path(command_path).resolve(),Path(out).resolve();require(not out.exists(),'new wrapper output required')
    command=load(command_path);argv=command.get('argv',[])
    require(command.get('format')=='lorcana-argon-native-command/1' and argv and Path(argv[0]).resolve()==PROBE_BINARY.resolve()
        and command.get('resource_category')=='development' and all(command.get(k) is False for k in ('deck_mutations','deck_search','promote','automatic_long_run')),
        'not an explicit frozen-G8 probe command')
    flags={'--cases','--original-source','--net','--g8','--encoder','--out','--max-seconds','--shard-index','--shards'}
    require(len(argv)==1+2*len(flags) and set(argv[1::2])==flags
        and S.flag(argv,'--max-seconds')=='8' and S.flag(argv,'--shard-index')=='0' and S.flag(argv,'--shards')=='1'
        and S.same_path(S.flag(argv,'--cases'),CASE_PATH) and S.same_path(S.flag(argv,'--g8'),G8)
        and S.same_path(S.flag(argv,'--encoder'),ENC)
        and not Path(S.flag(argv,'--out')).exists(),'probe command changed full-case/budget/output contract')
    require(command['model']==model_identity(S.flag(argv,'--net'),ENC),'probe actor identity differs from reviewed command')
    budget=command['resource'];require(os.environ.get('AIR_LAB_JOB_ID')==budget['job_id'],'probe resource job/environment differs')
    def verify():
        for p,digest in command['input_hashes'].items():require(sha(p)==digest,'pinned probe input changed: '+p)
        require(sha(PROBE_BINARY)==PROBE_BINARY_SHA256 and budget==declaration(budget['job_id'],root=R5)
            and budget['category']=='development' and budget['max_seconds']==10,'frozen probe runtime/resource differs')
    verify();out.mkdir(parents=True);job=BudgetJob(out,9,category='development',root=R5)
    try:
        job.check();job.run(argv,'native');verify();job.check()
        atomic(out/'result.json',dict(format='lorcana-argon-native-stage/1',complete=True,command=str(command_path),command_sha256=sha(command_path),
            binary_sha256=sha(PROBE_BINARY),stage=command['stage'],deck_mutations=False,deck_search=False,promotion=False,automatic_long_run=False))
    except BaseException as exc:atomic(out/'FAILED.json',dict(complete=False,reason=str(exc),promotion=False));raise
    finally:job.close()


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    b=sub.add_parser('prepare-binding');b.add_argument('--out',type=Path,default=BINDING)
    a=sub.add_parser('prepare');a.add_argument('--net',type=Path,required=True);a.add_argument('--command',type=Path,required=True);a.add_argument('--native-out',type=Path,required=True);a.add_argument('--resource',type=Path,required=True);a.add_argument('--stage',required=True)
    e=sub.add_parser('eval');e.add_argument('--command',type=Path,required=True);e.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    if args.action=='prepare-binding':prepare_binding(args.out)
    elif args.action=='prepare':prepare_command(args.net,args.command,args.native_out,args.resource,args.stage)
    else:run_command(args.command,args.out)
if __name__=='__main__':main()
