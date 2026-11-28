#!/usr/bin/env python3
"""Prepare/run one bounded existing generic-trainer invocation; no trainer math."""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import struct

HERE=Path(__file__).resolve().parent
SPEC=importlib.util.spec_from_file_location('expert_corpus_metadata',HERE/'aggregate_expert.py')
A=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(A)
L,R=A.L,A.R
INIT=L/'planner/runs/argon-repair-20261128/assets/v6-init/net.json'
FORMAT='lorcana-expert-generic-fit-command/1'
FIXED={'--batch':'512','--lr':'0.0001','--wd':'0.0001','--q-weight':'0','--value-weight':'1',
       '--residual-decay':'1','--residual-drop':'0.25','--practice-share':'0','--threads':'2',
       '--seed':'98330000000','--held-out-every':'20'}
require,load,sha,artifact,checked,atomic=A.require,A.load,A.sha,A.artifact,A.checked,A.atomic

def flag(argv,name):
    pos=[i for i,x in enumerate(argv) if x==name]
    require(len(pos)==1 and pos[0]+1<len(argv),'missing/duplicate flag: '+name);return argv[pos[0]+1]
def add(pins,path,expected=None):
    item=artifact(path);require(expected is None or item['sha256']==expected,'immutable input changed')
    pins[item['path']]=item['sha256'];return Path(item['path'])
def add_model(pins,path):
    p=add(pins,path);h=load(p);b=h.get('bin')
    require(isinstance(b,str) and Path(b).name==b,'unsafe model sidecar')
    add(pins,p.with_name(b),h['bin_sha256']);return h

def corpus(folder,pins):
    folder=Path(folder).resolve();run=load(add(pins,folder/'run.json'));summary=load(add(pins,folder/'summary.json'))
    require(run==summary and run.get('format')==A.FORMAT and run.get('complete') is True
            and run.get('valid') is True and run.get('training_data') is True
            and all(run.get(k)==768 for k in ('games','expected_games','completed','verified_games'))
            and run.get('policy_updates')==0 and all(run.get(k)==0 for k in
                ('errors','unfinished','missing_games','verify_failed','knowledge_failures')),
            'complete validated768-game expert aggregate required')
    require(run.get('cnr_format')=='lorcana-cardnet-records/5' and run.get('move_contract')=='role-participants/6'
            and all(run.get(k) is False for k in ('deck_mutations','deck_search','promotion','automatic_long_run')),
            'wrong full expert record contract')
    require(run.get('source_identity',{}).get('teacher',{}).get('bin_sha256')==A.G8
            and run['source_identity']['reference_v6']['bin_sha256']==A.V6,'legacy/nonexpert corpus refused')
    files=run.get('record_files');require(isinstance(files,list) and files,'expert CNR files missing')
    expected=set();total=0
    for f in files:
        p=add(pins,f['path'],f['sha256']);source=add(pins,f['source_path'],f['source_sha256'])
        require(p.parent==folder and p.suffix=='.cnr' and f['sha256']==f['source_sha256']
                and p not in expected and type(f['records'])is int and f['records']>=0,
                'CNR staging is not exact unique byte-identical copies')
        expected.add(p);total+=f['records']
    require(set(folder.glob('*.cnr'))==expected and total==run.get('records')==run.get('decisions'),
            'generic trainer would load an extra/missing/partial corpus')
    for item in run.get('source_inputs',[]):add(pins,item['path'],item['sha256'])
    for item in (run['tasks'],run['tasks_manifest'],run['cnr_decoder']):add(pins,item['path'],item['sha256'])
    scope=run.get('record_scope',{});split=run.get('generic_split',{})
    require(scope.get('usable_expected')==total and scope.get('all_retained_rows_have_positive_target_weight') is True
            and split.get('every')==20 and type(split.get('train'))is int and split['train']>0
            and split['train']+split.get('held_out',-1)==total,'declared generic record scope/split incomplete')
    return run

def expected_steps(passes,n_train):return max(1,(passes*n_train+256)//512)
def fit_resource(path):
    item=artifact(path);v=load(item['path']);p=Path(item['path'])
    require(v.get('format')=='lorcana-expert-resource-job/1' and v.get('category')=='fit'
            and v.get('max_seconds')==600 and isinstance(v.get('job_id'),str)
            and p==R.resolve()/'prepared-requests'/v['job_id']/'resource.json',
            'pinned fit resource declaration must allow exactly600 supervised seconds')
    return dict(item,job_id=v['job_id'],category='fit',max_seconds=600)

def prepare(passes,data,command_path,out=None,binary=None,build_result=None,resource=None):
    require(passes in (1,4,12),'only predeclared1/4/12pass recipes allowed')
    command_path=Path(command_path).resolve();require(not command_path.exists(),'prepared command already exists')
    out=Path(out).resolve() if out else R/'outputs'/f'fit-pass{passes:02}'
    require(not out.exists(),'native fit output already exists')
    pins={};source=corpus(data,pins);h=add_model(pins,INIT)
    require(sha(INIT)==A.V6_HEADER and h.get('bin_sha256')==A.V6 and h.get('move_contract')=='role-participants/6'
            and h.get('graph_sha256')==A.GRAPH and h.get('config',{}).get('move_nums')==188,
            'fit must start from exact original migrated V6, not a repair checkpoint')
    binary=add(pins,binary or R/'bin/cardnet_train');require(binary.name=='cardnet_train','only existing generic trainer allowed')
    require(build_result is not None,'reviewed generic-trainer build metadata required')
    build=load(add(pins,build_result));require(build.get('complete') is True
        and any(Path(x.get('path','')).resolve()==binary and x.get('sha256')==sha(binary) for x in build.get('binaries',[])),
        'generic trainer binary is not bound to complete reviewed build')
    if build.get('source_manifest'):
        core=build['source_manifest'];require(isinstance(core,dict),'reviewed build source manifest identity missing')
        add(pins,core['path'],core['sha256'])
    require(resource is not None,'pinned fit resource declaration required before command review')
    budget=fit_resource(resource);add(pins,budget['path'],budget['sha256'])
    for p in (Path(__file__),HERE/'aggregate_expert.py',HERE/'resource_budget.py',HERE/'lifecycle.py',
              L/'planner/runs/air-learning-chain-20261127/jobs/onpolicy_supervised_job.py',
              R/'PLAN.md',R/'SELECTION.md',R/'DATA_CONTRACT.md'):add(pins,p)
    argv=[str(binary),'--init',str(INIT.resolve()),'--data',str(Path(data).resolve()),
          '--out',str(out/'net.json'),'--stats',str(out/'train.stats.json'),'--passes',str(passes)]
    for key,value in FIXED.items():argv.extend((key,value))
    value={'format':FORMAT,'passes':passes,'argv':argv,'input_hashes':dict(sorted(pins.items())),
        'native_out':str(out),'corpus_summary':artifact(Path(data)/'summary.json'),
        'build_result':artifact(build_result),'max_seconds':600,'resource_category':'fit','resource':budget,
        'expected_records':source['records'],'expected_train':source['generic_split']['train'],
        'expected_held_out':source['generic_split']['held_out'],
        'expected_steps':expected_steps(passes,source['generic_split']['train']),
        'record_scope':source['record_scope'],'ready_for_root_review':True,'queued':False,'launched':False,
        'deck_mutations':False,'deck_search':False,'promote':False,'automatic_long_run':False}
    command_path.parent.mkdir(parents=True,exist_ok=True);atomic(command_path,value);return value

def validate_command(value):
    require(value.get('format')==FORMAT and value.get('passes') in (1,4,12)
            and value.get('max_seconds')==600 and value.get('resource_category')=='fit'
            and all(value.get(k) is False for k in ('deck_mutations','deck_search','promote','automatic_long_run')),
            'wrong fixed generic fit command')
    argv=value.get('argv');require(isinstance(argv,list) and argv and all(isinstance(x,str) for x in argv),'invalid argv')
    require(Path(argv[0]).name=='cardnet_train' and Path(flag(argv,'--init')).resolve()==INIT.resolve()
            and flag(argv,'--passes')==str(value['passes']),'wrong generic trainer/init/pass recipe')
    for key,wanted in FIXED.items():require(flag(argv,key)==wanted,'generic recipe changed: '+key)
    expected={'--init','--data','--out','--stats','--passes',*FIXED}
    require(len(argv)==1+2*len(expected) and set(argv[1::2])==expected,'undeclared or duplicate generic trainer flags')
    pins=value.get('input_hashes');require(isinstance(pins,dict) and pins,'command input hashes missing')
    for path,digest in pins.items():checked({'path':path,'sha256':digest})
    resource=value.get('resource');require(isinstance(resource,dict)
        and fit_resource(resource['path'])==resource and pins.get(resource['path'])==resource['sha256'],
        'fit resource declaration was not pinned through command review')
    require(pins.get(str(Path(argv[0]).resolve()))==sha(argv[0]),'generic binary was not pinned')
    native=Path(value['native_out']).resolve()
    require(Path(flag(argv,'--out')).resolve()==native/'net.json'
            and Path(flag(argv,'--stats')).resolve()==native/'train.stats.json','native outputs differ')
    data=Path(flag(argv,'--data')).resolve();fresh={};source=corpus(data,fresh)
    require(all(pins.get(p)==h for p,h in fresh.items()) and value['corpus_summary']==artifact(data/'summary.json'),
            'corpus or transitive data was not pinned through command review')
    require(source['records']==value.get('expected_records') and source['generic_split']['train']==value.get('expected_train')
            and source['generic_split']['held_out']==value.get('expected_held_out')
            and expected_steps(value['passes'],value['expected_train'])==value.get('expected_steps'),
            'generic fit scope differs from the full corpus')
    return argv,source

def verify_result(value,source):
    out=Path(value['native_out']);stats=load(out/'train.stats.json');training=stats.get('training',{})
    require(stats.get('format')=='lorcana-cardnet-train/1' and Path(stats['out']).resolve()==out/'net.json'
            and stats.get('out_sha256')==sha(out/'net.json') and stats.get('bin_sha256')==sha(out/'net.bin'),
            'generic trainer output identities differ')
    settings={'passes':value['passes'],'batch':512,'lr':.0001,'wd':.0001,'q_weight':0.,'value_weight':1.,
              'threads':2,'seed':98330000000,'held_out_every':20}
    require(all(training.get(k)==v for k,v in settings.items()) and training.get('reader',{}).get('residual_decay')==1
            and training['reader'].get('residual_drop')==.25 and stats.get('practice_share')==0,
            'generic trainer did not use the reviewed full objective/regularization')
    records=training.get('records',{});require(records.get('decisions')==records.get('usable')==source['records']
        and records.get('train')==value['expected_train'] and records.get('held_out')==value['expected_held_out']
        and records.get('train_assisted')==0,'generic trainer silently skipped/reweighted the declared corpus')
    actual={(str(Path(x['file']).resolve()),x['records']) for x in records.get('files',[])}
    expected={(x['path'],x['records']) for x in source['record_files']}
    require(actual==expected and len(records.get('files',[]))==len(expected),'trainer file scope differs from staged corpus')
    require(training.get('steps')==value['expected_steps'],'generic optimizer step count differs')
    def finite_tree(v):
        if isinstance(v,float):return math.isfinite(v)
        if isinstance(v,dict):return all(finite_tree(x) for x in v.values())
        if isinstance(v,list):return all(finite_tree(x) for x in v)
        return True
    require(finite_tree(training),'nonfinite generic training statistics')
    header=load(out/'net.json');initial=load(INIT)
    require(header.get('config')==initial.get('config') and header.get('reader')==initial.get('reader')
            and header.get('graph_sha256')==A.GRAPH and header.get('move_contract')=='role-participants/6'
            and header.get('bin_sha256')==sha(out/'net.bin'),'generic fit changed architecture or output model identity')
    with (out/'net.bin').open('rb') as f:
        while True:
            block=f.read(1024*1024)
            if not block:break
            require(len(block)%4==0 and all(math.isfinite(x[0]) for x in struct.iter_unpack('<f',block)),
                    'nonfinite/truncated float32 output weights')
    return {'stats':artifact(out/'train.stats.json'),'header':artifact(out/'net.json'),'weights':artifact(out/'net.bin'),
        'training_steps':training['steps'],'training_draws_total':training['steps']*512,
        'draw_scope':'actual aggregate draws only; generic trainer does not record per-state/per-color draw counts',
        'record_scope':value['record_scope'],'training_records':records,'finite_weights':True}

def run(command_path,wrapper_out):
    wrapper_out=Path(wrapper_out).resolve();require(not wrapper_out.exists(),'wrapper output already exists')
    value=load(command_path);argv,source=validate_command(value)
    require(os.environ.get('AIR_LAB_JOB_ID')==value['resource']['job_id'],
            'fit command is not running under its exact pinned supervisor resource job')
    require(not Path(value['native_out']).exists(),'refuse to overwrite any fit candidate/failure')
    # Same wrapper PID/process group; BudgetJob also owns the600sec fit/global
    # cumulative budget. No nested wrapper or direct unsupervised native launch.
    from resource_budget import BudgetJob
    wrapper_out.mkdir(parents=True);job=BudgetJob(wrapper_out,600,category='fit',root=R)
    try:
        job.check();job.run(argv,'native');validate_command(value);evidence=verify_result(value,source)
        result={'format':'lorcana-expert-generic-fit/1','complete':True,'passes':value['passes'],
            'command':artifact(command_path),'corpus_summary':value['corpus_summary'],**evidence,
            'generic_trainer_unchanged':True,'policy_ce':True,'value_target':'actual expert game outcome z; q_weight0',
            'deck_mutations':False,'deck_search':False,'promotion':False,'automatic_long_run':False}
        atomic(wrapper_out/'result.json',result);return result
    except BaseException as exc:
        atomic(wrapper_out/'FAILED.json',{'complete':False,'reason':str(exc),'preserved_native_out':value['native_out']});raise
    finally:job.close()

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='stage',required=True)
    prep=sub.add_parser('prepare');prep.add_argument('--passes',type=int,choices=(1,4,12),required=True)
    prep.add_argument('--data',type=Path,default=R/'data/expert');prep.add_argument('--command',type=Path,required=True)
    prep.add_argument('--native-out',type=Path);prep.add_argument('--binary',type=Path);prep.add_argument('--build-result',type=Path,required=True)
    prep.add_argument('--resource',type=Path,required=True)
    execute=sub.add_parser('run');execute.add_argument('--command',type=Path,required=True);execute.add_argument('--out',type=Path,required=True)
    a=p.parse_args();value=prepare(a.passes,a.data,a.command,a.native_out,a.binary,a.build_result,a.resource) if a.stage=='prepare' else run(a.command,a.out)
    print(json.dumps({'format':value['format'],'passes':value['passes'],'complete':value.get('complete'),
                      'prepared_only':a.stage=='prepare','launched_by_prepare':False}))
if __name__=='__main__':main()
