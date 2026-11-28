#!/usr/bin/env python3
"""R8 one-wd0-fit adapter for the unchanged archived original-G8-critic probe."""
from __future__ import annotations
import argparse
import importlib.util
import json
import os
from pathlib import Path

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/argon-no-weight-decay-20261128'
R6=L/'planner/runs/argon-frozen-critic-20261128'
R5=L/'planner/runs/argon-expert-selfplay-20261128'
R7=L/'planner/runs/argon-policy-only-20261128'
C=L/'planner/runs/air-learning-chain-20261127'

def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
F=module('r8_unchanged_frozen_probe',R6/'jobs/frozen_probe.py')
B=module('r8_shared_cumulative_budget',R/'jobs/resource_budget.py')
S=F.S
require,load,sha,artifact,atomic=F.require,F.load,F.sha,F.artifact,F.atomic
read_cases,model_identity,probe_model=F.read_cases,F.model_identity,F.probe_model
FIXED_CASE_SHA,FIXED_MANIFEST_SHA=F.FIXED_CASE_SHA,F.FIXED_MANIFEST_SHA
PROBE_BINARY,PROBE_BINARY_SHA256=F.PROBE_BINARY,F.PROBE_BINARY_SHA256
CASE_PATH,G8,ENC=F.CASE_PATH,F.G8,F.ENC
runtime_core_binding=F.runtime_core_binding


def read_probe_group(folders,expected,cases_list,cases,case_path,case_manifest,g8,initial,run_root=R,binary=PROBE_BINARY):
    return F.read_probe_group(folders,expected,cases_list,cases,case_path,case_manifest,g8,initial,run_root,binary)


def prepare_command(fit_result,command_path,native_out,resource_path,stage):
    command_path,native_out=Path(command_path).resolve(),Path(native_out).resolve()
    require(not command_path.exists() and not native_out.exists(),'new probe command/output required')
    V=module('r8_single_policy_fit',R/'jobs/fit_expert.py');fit=V.read_fit(fit_result,ENC)
    require(fit['passes']==12,'only the one fixed12-pass R8 fit is admitted')
    identity=fit['identity'];cases,_,manifest=read_cases(CASE_PATH)
    require(len(cases)==179 and sha(CASE_PATH)==FIXED_CASE_SHA
        and sha(str(CASE_PATH)+'.manifest.json')==FIXED_MANIFEST_SHA,'full unchanged179 cases required')
    resource=B.declaration(load(resource_path)['job_id'],root=R)
    require(Path(resource['path'])==Path(resource_path).resolve() and resource['category']=='development'
        and resource['max_seconds']==10,'R8 probe requires exactly10 cumulative-development seconds')
    binding=runtime_core_binding();pins={}
    def add(path,digest=None):return F.add(pins,path,digest)
    def evidence(value):
        if isinstance(value,dict):
            if isinstance(value.get('path'),str) and Path(value['path']).is_absolute() and isinstance(value.get('sha256'),str):
                add(value['path'],value['sha256'])
            for child in value.values():evidence(child)
        elif isinstance(value,list):
            for child in value:evidence(child)
    evidence(fit['evidence'])
    fit_command=load(fit['evidence']['command']['path'])
    for key in ('input_hashes','provenance_hashes'):
        for path,digest in fit_command.get(key,{}).items():add(path,digest)
    for path in [*map(Path,binding['input_paths']),CASE_PATH,Path(str(CASE_PATH)+'.manifest.json'),
        Path(manifest['labels_file']),Path(manifest['source_run']),Path(__file__),R/'jobs/fit_expert.py',
        R/'jobs/resource_budget.py',R7/'jobs/resource_budget.py',R5/'jobs/resource_budget.py',R5/'jobs/lifecycle.py',C/'jobs/onpolicy_supervised_job.py',
        R6/'jobs/frozen_probe.py',R6/'jobs/strength_eval.py',F.R3/'jobs/fit_validation.py',
        R/'PLAN.md',R/'SELECTION.md',Path(resource_path)]:add(path)
    for model in (identity,model_identity(G8,ENC),model_identity(V.INIT,ENC)):
        path=add(model['net_file']);add(path.with_name(load(path)['bin']));add(model['encoder_file'])
    original=manifest['original_source'];source=Path(original['directory'])
    for name,key in (('run.json','run_sha256'),('summary.json','summary_sha256')):add(source/name,original[key])
    old_run,old_summary=load(source/'run.json'),load(source/'summary.json')
    for item in original['game_files']+old_summary['record_files']:add(item['path'],item['sha256'])
    for child in old_run.get('aggregation',{}).get('children',[]):
        for name,key in (('run.json','run_sha256'),('summary.json','summary_sha256')):add(Path(child['directory'])/name,child[key])
    argv=list(map(str,[PROBE_BINARY,'--cases',CASE_PATH,'--original-source',source,'--net',identity['net_file'],
        '--g8',G8,'--encoder',ENC,'--out',native_out,'--max-seconds','8','--shard-index','0','--shards','1']))
    result=dict(format='lorcana-argon-native-command/1',stage=stage,argv=argv,input_hashes=dict(sorted(pins.items())),
        resource_category='development',resource=resource,model=identity,fit_result=artifact(fit_result),
        deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
    atomic(command_path,result);return result


def run_command(command_path,out):
    command_path,out=Path(command_path).resolve(),Path(out).resolve();require(not out.exists(),'new probe wrapper output required')
    value=load(command_path);argv=value.get('argv',[])
    flags={'--cases','--original-source','--net','--g8','--encoder','--out','--max-seconds','--shard-index','--shards'}
    require(value.get('format')=='lorcana-argon-native-command/1' and value.get('resource_category')=='development'
        and len(argv)==19 and set(argv[1::2])==flags and Path(argv[0]).resolve()==PROBE_BINARY.resolve()
        and S.flag(argv,'--max-seconds')=='8' and S.flag(argv,'--shard-index')=='0' and S.flag(argv,'--shards')=='1'
        and S.same_path(S.flag(argv,'--cases'),CASE_PATH) and S.same_path(S.flag(argv,'--g8'),G8)
        and S.same_path(S.flag(argv,'--encoder'),ENC) and not Path(S.flag(argv,'--out')).exists()
        and all(value.get(k) is False for k in ('deck_mutations','deck_search','promote','automatic_long_run')),
        'not the fixed archived full179-case R8 probe command')
    resource=value['resource'];require(os.environ.get('AIR_LAB_JOB_ID')==resource['job_id'],'R8 probe job/environment differs')
    def verify():
        for path,digest in value['input_hashes'].items():require(sha(path)==digest,'pinned R8 probe input changed: '+path)
        require(sha(PROBE_BINARY)==PROBE_BINARY_SHA256 and resource==B.declaration(resource['job_id'],root=R)
            and resource['category']=='development' and resource['max_seconds']==10,'archived runtime/R8 resource changed')
        require(value['model']==model_identity(S.flag(argv,'--net'),ENC),'R8 probe actor changed')
    verify();out.mkdir(parents=True);job=B.BudgetJob(out,9,category='development',root=R)
    try:
        job.check();job.run(argv,'native');verify();job.check()
        atomic(out/'result.json',dict(format='lorcana-argon-native-stage/1',complete=True,command=str(command_path),command_sha256=sha(command_path),
            binary_sha256=sha(PROBE_BINARY),stage=value['stage'],deck_mutations=False,deck_search=False,promotion=False,automatic_long_run=False))
    except BaseException as exc:atomic(out/'FAILED.json',dict(complete=False,reason=str(exc),promotion=False));raise
    finally:job.close()


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    a=sub.add_parser('prepare');a.add_argument('--fit-result',type=Path,required=True);a.add_argument('--command',type=Path,required=True)
    a.add_argument('--native-out',type=Path,required=True);a.add_argument('--resource',type=Path,required=True);a.add_argument('--stage',required=True)
    e=sub.add_parser('eval');e.add_argument('--command',type=Path,required=True);e.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    if a.action=='prepare':prepare_command(a.fit_result,a.command,a.native_out,a.resource,a.stage)
    else:run_command(a.command,a.out)
if __name__=='__main__':main()
