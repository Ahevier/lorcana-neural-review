#!/usr/bin/env python3
"""One existing-trainer ablation: exact R7 policy-only recipe with generic wd0."""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import struct
import sys

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-no-weight-decay-20261128'
R5=L/'planner/runs/argon-expert-selfplay-20261128';C=L/'planner/runs/air-learning-chain-20261127'
R7=L/'planner/runs/argon-policy-only-20261128'
def module(name,path):
    s=importlib.util.spec_from_file_location(name,path);v=importlib.util.module_from_spec(s);s.loader.exec_module(v);return v
V=module('r8_existing_artifact_functions',R5/'jobs/fit_validation.py')
require,load,sha,artifact=V.require,V.load,V.sha,V.artifact
INIT=V.F.INIT;ENC=L/'planner/runs/meta-learning-repair-20261127/assets/encoder.json'
DATA=R5/'data/expert';BIN=R5/'bin/cardnet_train'
BIN_SHA='dfce19dfcbac5d2622d5528cdb406cccce70ac503c9c284e5d8933b4b402abc7'
SUMMARY_SHA='e4a44269097ff2dd75971ac1c3865c97acdcef102cbc654561165c575171f7d6'
REFERENCE=R7/'prepared-requests/r7-003-policy-only-fit/command.json'
REFERENCE_SHA='1ba8c5a86b498e7f64f83cec028f11973199ad35bacce4d76ce4e3fc3d5dcf2f'
COMMAND_FORMAT='lorcana-no-weight-decay-fit-command/1';FORMAT='lorcana-no-weight-decay-generic-fit/1'

def atomic(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+'.tmp')
    tmp.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n');tmp.replace(path)
def flag(argv,key):
    require(argv.count(key)==1,'ambiguous recipe flag: '+key);return argv[argv.index(key)+1]
def pins_of(paths):return {a['path']:a['sha256'] for a in map(artifact,paths)}
def check_pins(pins):
    require(isinstance(pins,dict) and pins,'immutable input pins missing')
    for path,digest in pins.items():require(artifact(path)['sha256']==digest,'immutable input changed: '+path)

def corpus():
    require(sha(DATA/'summary.json')==SUMMARY_SHA,'canonical expert aggregate changed')
    s=load(DATA/'summary.json');require(s==load(DATA/'run.json') and s.get('format')=='lorcana-expert-selfplay-aggregate/1'
        and s.get('complete') is True and s.get('valid') is True and s.get('training_data') is True
        and s.get('games')==768 and s.get('records')==s.get('decisions')==96500
        and s['generic_split']['train']==90861 and s['generic_split']['held_out']==5639,'wrong complete expert corpus/split')
    files=s['record_files'];seen=set()
    for item in files:
        p=Path(item['path']).resolve();require(p.parent==DATA.resolve() and p.suffix=='.cnr' and p not in seen
            and sha(p)==item['sha256']==item['source_sha256'],'changed/noncanonical CNR file')
        require(not any((parent/'EVAL_ONLY').exists() for parent in [p,*p.parents]),'evaluation-only training input refused')
        seen.add(p)
    require(seen==set(DATA.glob('*.cnr')) and sum(x['records'] for x in files)==96500,'extra/missing/partial generic corpus')
    return s

def expected_argv(out):
    require(sha(REFERENCE)==REFERENCE_SHA and sha(BIN)==BIN_SHA,'frozen reference recipe/trainer changed')
    argv=list(load(REFERENCE)['argv']);require(Path(argv[0]).resolve()==BIN.resolve()
        and Path(flag(argv,'--init')).resolve()==INIT.resolve() and Path(flag(argv,'--data')).resolve()==DATA.resolve()
        and flag(argv,'--passes')=='12' and flag(argv,'--value-weight')=='0'
        and flag(argv,'--wd')=='0.0001' and flag(argv,'--residual-decay')=='1'
        and flag(argv,'--residual-drop')=='0.25','reference is not the completed R7 pass12 policy-only recipe')
    for key,value in (('--wd','0'),('--out',str(Path(out)/'net.json')),('--stats',str(Path(out)/'train.stats.json'))):
        argv[argv.index(key)+1]=value
    return argv

def prepare(command_path,resource_path,out=None):
    command_path=Path(command_path).resolve();out=Path(out).resolve() if out else R/'outputs/fit-001'
    require(not command_path.exists() and not out.exists(),'refuse existing command/model output')
    s=corpus();initial=V.original_identity(ENC);resource=load(resource_path)
    require(resource.get('format')=='lorcana-r8-resource-job/1' and resource.get('category')=='fit'
        and resource.get('max_seconds')==300 and Path(resource_path).resolve()==R/'prepared-requests'/resource['job_id']/'resource.json',
        'exact300-second R8 fit resource required')
    paths=[DATA/'summary.json',DATA/'run.json',INIT,INIT.with_name(load(INIT)['bin']),ENC,BIN,REFERENCE,
        Path(resource_path),Path(__file__),R/'PLAN.md',R/'SELECTION.md',R/'jobs/resource_budget.py',
        R7/'jobs/resource_budget.py',R5/'jobs/resource_budget.py',R5/'jobs/lifecycle.py',C/'jobs/onpolicy_supervised_job.py']
    paths.extend(Path(x['path']) for x in s['record_files'])
    value={'format':COMMAND_FORMAT,'argv':expected_argv(out),'native_out':str(out),
        'input_hashes':pins_of(paths),'provenance_hashes':{},'resource':dict(artifact(resource_path),**resource),
        'initialization':initial,'corpus_summary':artifact(DATA/'summary.json'),'reference_command':artifact(REFERENCE),
        'sole_learning_change':{'generic_wd':[0.0001,0]},'passes':12,'max_seconds':300,
        'training_records':96500,'train':90861,'held_out':5639,'steps':2130,
        'deck_mutations':False,'deck_search':False,'promotion':False,'automatic_long_run':False}
    atomic(command_path,value);return value

def validate_command(value):
    require(value.get('format')==COMMAND_FORMAT and value.get('passes')==12 and value.get('max_seconds')==300
        and value.get('sole_learning_change')=={'generic_wd':[0.0001,0]}
        and value.get('argv')==expected_argv(value['native_out'])
        and value.get('initialization')==V.original_identity(ENC),'one-change generic-wd0 recipe differs')
    check_pins(value['input_hashes']);V.provenance_artifacts(value);corpus()
    declared=value.get('resource',{});resource=load(declared['path'])
    require(resource.get('format')=='lorcana-r8-resource-job/1' and resource.get('category')=='fit'
        and resource.get('max_seconds')==300 and resource.get('job_id')==declared.get('job_id')
        and Path(declared['path']).resolve()==R/'prepared-requests'/resource['job_id']/'resource.json'
        and sha(declared['path'])==declared.get('sha256'),'exact current R8 fit resource differs')
    V.pinned(value,declared['path'],'fit resource was not pinned')
    for path in [DATA/'summary.json',DATA/'run.json',INIT,INIT.with_name(load(INIT)['bin']),ENC,BIN,REFERENCE,
                 *[Path(x['path']) for x in load(DATA/'summary.json')['record_files']]]:
        V.pinned(value,path,'actual learning input was not pinned')
    return value['argv']

def unused_value_sentinel(initial,header,initial_raw,raw):
    before=bytearray();after=bytearray()
    for name in ('wv','bv'):
        i,n=initial['arrays'][name];j,m=header['arrays'][name]
        require(n==m and n>0,'unused value-head layout differs')
        a=initial_raw[4*i:4*(i+n)];b=raw[4*j:4*(j+m)]
        require(len(a)==len(b)==4*n and a==b,'unused '+name+' changed despite value_weight0 and generic wd0')
        before.extend(a);after.extend(b)
    return {'arrays':['wv','bv'],'bitwise_unchanged':True,
        'initial_sha256':hashlib.sha256(before).hexdigest(),'final_sha256':hashlib.sha256(after).hexdigest()}

def verify_outputs(value):
    out=Path(value['native_out']);stats=load(out/'train.stats.json');t=stats.get('training',{});h=load(out/'net.json')
    settings={'passes':12,'batch':512,'lr':.0001,'wd':0.,'q_weight':0.,'value_weight':0.,
              'threads':2,'seed':98330000000,'held_out_every':20,'steps':2130}
    require(stats.get('format')=='lorcana-cardnet-train/1' and stats.get('command')==value['argv']
        and all(t.get(k)==v for k,v in settings.items()) and stats.get('practice_share')==0
        and t['reader']['residual_decay']==1 and t['reader']['residual_drop']==.25,'actual generic objective/recipe differs')
    rows=t.get('records',{});expected=load(DATA/'summary.json')['record_files']
    require(rows.get('decisions')==rows.get('usable')==96500 and rows.get('train')==90861
        and rows.get('held_out')==5639 and rows.get('train_assisted')==0
        and {(x['file'],x['records']) for x in rows['files']}=={(x['path'],x['records']) for x in expected}
        and len(rows['files'])==len(expected),'native trainer silently changed corpus scope')
    initial=load(INIT);require(h.get('config')==initial['config'] and h.get('reader')==initial['reader']
        and h.get('graph_sha256')==initial['graph_sha256'] and h.get('move_contract')=='role-participants/6'
        and h.get('bin_sha256')==sha(out/'net.bin') and stats.get('out_sha256')==sha(out/'net.json')
        and stats.get('bin_sha256')==sha(out/'net.bin'),'output architecture/model hashes differ')
    raw=(out/'net.bin').read_bytes();require(len(raw)==INIT.with_name(initial['bin']).stat().st_size
        and len(raw)%4==0 and all(math.isfinite(x[0]) for x in struct.iter_unpack('<f',raw)),'nonfinite/truncated model weights')
    sentinel=unused_value_sentinel(initial,h,INIT.with_name(initial['bin']).read_bytes(),raw)
    def finite(v):
        if isinstance(v,float):return math.isfinite(v)
        if isinstance(v,dict):return all(finite(x) for x in v.values())
        if isinstance(v,list):return all(finite(x) for x in v)
        return True
    require(finite(t),'nonfinite generic training statistics')
    return {'header':artifact(out/'net.json'),'weights':artifact(out/'net.bin'),'stats':artifact(out/'train.stats.json'),
        'identity':V.model_identity(out/'net.json',ENC),'finite_weights':True,'steps':2130,'total_draws':1090560,
        'unused_value_head_sentinel':sentinel}

def read_fit(result_path,encoder=ENC):
    v=load(result_path);require(v.get('format')==FORMAT and v.get('complete') is True
        and not (Path(result_path).parent/'FAILED.json').exists(),'complete generic-wd0 fit required')
    V.recheck_artifacts(v['command']);command=load(v['command']['path']);validate_command(command)
    actual=verify_outputs(command);require(all(v.get(k)==x for k,x in actual.items()),'fit result differs from actual generic outputs')
    job=command['resource']['job_id'];execution=C/'service/jobs'/job/'execution.json';e=load(execution)
    require(e.get('format')=='lorcana-air-bounded-supervisor/1' and e.get('job_id')==job
        and e.get('outcome')=='complete' and e.get('returncode')==0 and e.get('finished_epoch') is not None,
        'outer generic-wd0 fit did not complete successfully')
    for mapping in (command['input_hashes'],command.get('provenance_hashes',{})):
        require(all(e['immutable_inputs'].get(p)==h for p,h in mapping.items()),'outer supervisor did not pin both input maps')
    for p in (Path(v['command']['path']),R/'prepared-requests'/job/'request.json'):
        require(e['immutable_inputs'].get(str(p.resolve()))==sha(p),'outer command/request pin differs')
    evidence={'result':artifact(result_path),'command':v['command'],'supervisor':artifact(execution),
        'corpus':command['corpus_summary'],'initialization':command['initialization'],
        'header':actual['header'],'weights':actual['weights'],'stats':actual['stats']}
    return {'identity':actual['identity'],'passes':12,'evidence':evidence}

def run(command_path,out):
    v=load(command_path);argv=validate_command(v);out=Path(out).resolve()
    require(not out.exists() and not Path(v['native_out']).exists() and os.environ.get('AIR_LAB_JOB_ID')==v['resource']['job_id'],
        'new exact supervised fit job/output required')
    sys.path.insert(0,str(R/'jobs'));BudgetJob=module('r8_explicit_cumulative_budget',R/'jobs/resource_budget.py').BudgetJob
    out.mkdir(parents=True);job=BudgetJob(out,300,category='fit',root=R)
    try:
        job.check();job.run(argv,'native');validate_command(v);actual=verify_outputs(v)
        result={'format':FORMAT,'complete':True,'command':artifact(command_path),**actual,
            'policy_ce':True,'value_weight':0,'generic_wd':0,'residual_decay':1,'residual_drop':.25,
            'deck_mutations':False,'promotion':False,'automatic_long_run':False}
        atomic(out/'result.json',result);job.check();return result
    except BaseException as exc:atomic(out/'FAILED.json',{'complete':False,'reason':str(exc)});raise
    finally:job.close()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('stage',choices=('prepare','run'))
    p.add_argument('--command',type=Path,required=True);p.add_argument('--resource',type=Path);p.add_argument('--out',type=Path)
    a=p.parse_args()
    if a.stage=='prepare':require(a.resource is not None,'resource required');v=prepare(a.command,a.resource,a.out)
    else:require(a.out is not None,'wrapper output required');v=run(a.command,a.out)
    print(json.dumps({'format':v['format'],'complete':v.get('complete'),'promotion':False}))
if __name__=='__main__':main()
