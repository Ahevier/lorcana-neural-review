#!/usr/bin/env python3
"""Prepare pinned full-policy stages with pre-fit development-game selection. Never queue or launch."""
from __future__ import annotations
import argparse
import importlib.util
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/argon-value-head-20261128'
R3=L/'planner/runs/argon-head-only-20261128'
R2=L/'planner/runs/argon-full-policy-20261128'
R1=L/'planner/runs/argon-repair-20261128'
OLD=L/'planner/runs/meta-learning-repair-20261127'
PYTHON=Path('/Users/alexhevier/.local/share/lorcana-python/3.13.3/bin/python3.13')
G8=OLD/'assets/g8/net-008.json'
ENC=OLD/'assets/encoder.json'
SOURCE_LABEL_SHA='02a574eaf19d682435c5f96e876e44a49e3636094e9670f366a53f57f874925a'
FIXED_CASE_SHA='881166ae341f2eafc315bc50c9bb1944fcc782f1e86460e9df8ad54679d36e6c'
FIXED_MANIFEST_SHA='c220fe3e009644f753deb12508ff526ec7f3a292aacfbe30b62609401ce68f1e'
G8_SHA='c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab'
DEVELOPMENT_VALIDATORS=(L/'planner/runs/air-learning-chain-20261127/jobs/paired_pilot_effect_v2.py',R1/'jobs/prepare_fixed_tasks.py',OLD/'data/bank-train.json',R/'jobs/teacher_check.py',R/'jobs/lifecycle.py',L/'planner/runs/air-learning-chain-20261127/jobs/onpolicy_supervised_job.py')
FROZEN_GAMES_BINARY=R1/'bin/eval_games'
AUTH='Alex: fix verified training and encoding issues on the Air; bounded fit only; no long run or promotion'
MASK=(1<<64)-1
_SPEC=importlib.util.spec_from_file_location('value_head_fit_validation',Path(__file__).with_name('fit_validation.py'))
V=importlib.util.module_from_spec(_SPEC);_SPEC.loader.exec_module(V)

def require(ok,why):
    if not ok:raise ValueError(why)
def load(p):return json.loads(Path(p).read_text())
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def lines(p):
    with Path(p).open() as f:return [json.loads(s) for s in f if s.strip()]
def mix64(x):
    z=(x+0x9E3779B97F4A7C15)&MASK;z=((z^(z>>30))*0xBF58476D1CE4E5B9)&MASK
    z=((z^(z>>27))*0x94D049BB133111EB)&MASK;return z^(z>>31)
def add(pins,path,expected=None):
    p=Path(path).resolve();require(p.is_file() and not p.is_symlink(),'missing/nonregular input: '+str(path))
    h=sha(p);require(expected is None or h==expected,'changed input: '+str(p));pins[str(p)]=h;return p
def add_model(pins,path):
    p=add(pins,path);h=load(p);b=h.get('bin');require(isinstance(b,str) and Path(b).name==b,'invalid model sidecar')
    add(pins,p.with_name(b),h.get('bin_sha256'));return p,h
def add_manifest_files(pins,items):
    for f in items:add(pins,f['path'],f['sha256'])
def add_original(pins,source):
    d=Path(source['directory']);add(pins,d/'run.json',source['run_sha256']);add(pins,d/'summary.json',source['summary_sha256'])
    if 'tasks' in source:add(pins,source['tasks'],source['tasks_sha256'])
    add_manifest_files(pins,source.get('record_files',[]));add_manifest_files(pins,source.get('game_files',[]))
    run=load(d/'run.json')
    for c in run.get('aggregation',{}).get('children',[]):
        child=Path(c['directory']);add(pins,child/'run.json',c['run_sha256']);add(pins,child/'summary.json',c['summary_sha256'])
def add_data(pins,data):
    d=Path(data).resolve();run=load(add(pins,d/'run.json'));summary=load(add(pins,d/'summary.json'))
    require(run.get('format')=='lorcana-full-policy-data/1' and run.get('training_data') is True
            and run.get('complete') is True and summary.get('complete') is True
            and summary.get('format')=='lorcana-full-policy-data/1' and run.get('verify') is True and run.get('policy_updates')==0 and summary.get('valid') is True
            and run.get('deck_mutations') is False and run.get('deck_search') is False,
            'assembled verified training data required')
    require(all(summary.get(k)==0 for k in ('errors','unfinished','missing_games','verify_failed')),'incomplete data')
    add(pins,run['tasks'],run['tasks_sha256']);add_manifest_files(pins,summary['record_files'])
    labels=summary['labels_file'];require(labels['sha256']==SOURCE_LABEL_SHA,'R4 requires exact unchanged R2 labels');add(pins,labels['path'],labels['sha256'])
    add_original(pins,run['source_original'])
    sd=run['source_data'];d0=Path(sd['directory'])
    add(pins,d0/'run.json',sd['run_sha256']);oldsummary=load(add(pins,d0/'summary.json',sd['summary_sha256']))
    require(oldsummary['record_files']==summary['record_files'],'full policy changed original CNR')
    add(pins,oldsummary['labels_file']['path'],sd['labels_sha256'])
    for shard in run.get('shard_inputs',[]):
        d=Path(shard['directory']);add(pins,d/'PLAN.json',shard['plan_sha256']);add(pins,d/'summary.json',shard['summary_sha256'])
        if 'labels_file' in shard:add(pins,shard['labels_file']['path'],shard['labels_file']['sha256'])
    return run,summary,Path(labels['path']).resolve()
def add_cases(pins,cases):
    p=add(pins,cases,FIXED_CASE_SHA);mp=add(pins,str(p)+'.manifest.json',FIXED_MANIFEST_SHA);m=load(mp)
    require(m.get('format')=='lorcana-repair-development-cases/1' and m.get('complete') is True
            and m.get('case_file_sha256')==sha(p),'fixed development cases required')
    add(pins,m['labels_file'],m['labels_file_sha256']);add(pins,m['source_run'],m['source_run_sha256'])
    add_original(pins,m['original_source']);return m
def sampling_expectations(labels,max_steps=1024,batch=128):
    train=Counter();dev=Counter();seen=set()
    for r in lines(labels):
        k=(r['game'],r['ply']);require(k not in seen,'duplicate semantic label');seen.add(k)
        require(r['kind'] in ('proof','full_teacher'),'unknown label kind')
        (dev if mix64(r['game']//2)%5==0 else train)[r['kind']]+=1
    n=sum(train.values());draws=max_steps*batch
    return {'training_records':n,'development_records':sum(dev.values()),'training_by_kind':dict(train),
            'development_by_kind':dict(dev),'maximum_optimizer_updates':max_steps,'batch':batch,
            'maximum_training_draws':draws,'expected_draws_per_training_record':draws/n if n else None,
            'expected_draws_by_kind_at_maximum':{k:draws*v/n for k,v in train.items()} if n else {},
            'expected_never_drawn_training_records_at_maximum':n*(1-1/n)**draws if n else None,
            'sampling':'uniform over all training-state records with replacement; no cohort oversampling',
            'interpretation':'expectations at maximum budget, not actual draws; fitter reports actual draw counts and may stop sooner'}
def model_path(tag,manifest):
    if tag=='g8':return Path(manifest['checkpoint'].get('path') or manifest['checkpoint']['net']).resolve()
    if tag=='init':return Path(load(R3/'analysis/selected-candidate.json')['candidate']['net_file']).resolve()
    return Path(tag).resolve()
def add_parent(pins,path,encoder):
    lineage=V.parent_lineage(path,encoder)
    for item in (lineage['selection'],lineage['fit'],*lineage['artifacts']):add(pins,item['path'],item['sha256'])
    add_model(pins,lineage['identity']['net_file'])
    original=Path(lineage['initialization']['path']);add_model(pins,original)
    return lineage
def add_admissible_fit(pins,result,net=None):
    fit=load(add(pins,result));require(fit.get('format')=='lorcana-value-head-fit/1' and fit.get('complete') is True and fit.get('nonvalue_arrays_bitwise_unchanged') is True
            and fit.get('raw_policy_bitwise_unchanged') is True and fit.get('trainable_arrays')==['wv','bv']
            and fit.get('parameter_freeze',{}).get('matches_baseline') is True,'complete bounded value-head fit required')
    found=[]
    for w in fit.get('admissible_snapshots',[]):
        p,h=add_model(pins,w['path']);require(sha(p)==w['header_sha256'] and h['bin_sha256']==w['bin_sha256'],'archived snapshot changed')
        found.append(p)
    require(net is None or Path(net).resolve() in found,'model is not an admissible archived snapshot')
    return fit

def collect_probe_wrapper(pins,folder):
    p=Path(folder).resolve();result=load(add(pins,p/'result.json'))
    require(result.get('format')=='lorcana-argon-native-stage/1' and result.get('complete') is True,'complete probe wrapper required')
    command=load(add(pins,result['command'],result['command_sha256']))
    for name,h in command['input_hashes'].items():add(pins,name,h)
    argv=command['argv'];require(Path(argv[0]).name=='chain_value_head_probe','not a probe wrapper')
    require(argv.count('--out')==1,'ambiguous native probe output');native=Path(argv[argv.index('--out')+1]).resolve()
    summary=load(add(pins,native/'summary.json'));add(pins,native/'run.json');add(pins,native/'cases.jsonl')
    require(summary.get('complete') is True and summary.get('valid') is True,'complete native probe required')
    return p

def add_development_tasks(pins,path,manifest):
    p=add(pins,path);mp=add(pins,manifest);m=load(mp)
    require(m.get('sha256')==sha(p) and m.get('seed_range')==[98_200_000_000,98_200_000_095]
            and m.get('sample_seed')=='argon-value-head:development-001'
            and m.get('deals')==96 and m.get('evaluation_games')==384
            and m.get('deck_mutations') is False,'fixed development-game schedule differs')
    tasks=lines(p);require(len(tasks)==192,'development needs192 two-start tasks')
    cells=set()
    for t in tasks:
        pair,start=t.get('pair'),t.get('start')
        require(type(pair)is int and 98_200_000_000<=pair<=98_200_000_095 and start in (0,1)
                and t.get('game')==pair*2+start,'development task seed/start identity differs')
        require((pair,start)not in cells,'duplicate development task');cells.add((pair,start))
    require(cells=={(p,s)for p in range(98_200_000_000,98_200_000_096)for s in(0,1)},'development task cells missing')
    return m

def add_games_score_inputs(pins,path):
    # Scorer writes an immutable report binding all transitively validated files.
    # The new selector imports the scorer and independently recomputes every cell.
    p=add(pins,path);report=load(p)
    require(report.get('complete') is True and report.get('valid') is True,'complete development score required')
    evidence=report.get('source_files')
    require(isinstance(evidence,list) and evidence,'development score lacks transitive source files')
    for item in evidence:add(pins,item['path'],item['sha256'])

def create(args):
    root=Path(args.run_root).resolve();job_id=args.id
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}',job_id) is not None,'invalid explicit unique job id')
    bundle=Path(args.bundle_dir).resolve() if args.bundle_dir else root/'prepared-requests'/job_id
    require(not bundle.exists(),'refuse to overwrite prepared request bundle')
    require(not (root/'STOP').exists(),'repair STOP requested')
    pins={};add(pins,Path(__file__));add(pins,root/'PLAN.md');add(pins,R2/'DATA_CONTRACT.md');add(pins,root/'SELECTION.md')
    add(pins,root/'CORE_BINDING.md')
    add(pins,root/'jobs/fit_validation.py');add(pins,root/'jobs/select_games_candidate.py');add(pins,root/'SELECTION.md');add(pins,root/'jobs/development_eval.py');add(pins,root/'jobs/launch.py');add(pins,root/'jobs/run_native.py')
    py=add(pins,args.python);enc=add(pins,args.encoder);g8,g8h=add_model(pins,args.g8)
    require(g8h.get('bin_sha256')==G8_SHA,'accepted G8 changed')
    parent=add_parent(pins,args.parent_selection,enc)
    binding=V.runtime_core_binding(root/'inputs/core-runtime-binding.json',graph_sha256=parent['identity']['graph_sha256'])
    for path in binding['input_paths']:add(pins,path)
    cases=Path(args.cases).resolve();wrapper=Path(args.wrapper_out).resolve() if args.wrapper_out else root/'outputs'/(job_id+'-check')
    require(not wrapper.exists(),'wrapper output already exists')
    for path in DEVELOPMENT_VALIDATORS:add(pins,path)
    add(pins,FROZEN_GAMES_BINARY)
    add(pins,root/'bin/chain_value_head_probe')
    add_development_tasks(pins,args.development_tasks,args.development_manifest)
    expected=None;native_command=None
    if args.stage=='fit':
        run,summary,labels=add_data(pins,args.data);manifest=add_cases(pins,cases)
        require(manifest['labels_file_sha256']==run['source_data']['labels_sha256'],'fit data differs from fixed cases')
        require(manifest['original_source']==run['source_original'],'cases/data original trajectories differ')
        init,h=add_model(pins,parent['identity']['net_file'])
        require(h.get('move_contract')=='role-participants/6','V6 R3 selected initialization required')
        binary=add(pins,root/'bin/chain_value_head_fit')
        native_out=Path(args.native_out).resolve() if args.native_out else root/'outputs/fit-001'
        require(not native_out.exists(),'fit output already exists')
        argv=[str(binary),'--init',str(init),'--parent-selection',str(Path(args.parent_selection).resolve()),'--source',str(Path(args.data).resolve()),'--labels',str(labels),
              '--out',str(native_out),'--threads','2','--seed','98320000000','--max-steps','1024','--max-seconds','1600']
        expected=sampling_expectations(labels);kind='short_training'
    elif args.stage=='probe':
        manifest=add_cases(pins,cases);init=Path(manifest['actor_initialization'].get('path') or manifest['actor_initialization']['net']);init,_=add_model(pins,init)
        net=model_path(args.net,manifest);net,_=add_model(pins,net)
        if net not in (g8,Path(parent['identity']['net_file']).resolve()):require(args.fit_result is not None,'candidate probe needs bounded fit result');add_admissible_fit(pins,args.fit_result,net)
        require(0<=args.shard_index<args.shards,'invalid disjoint probe shard')
        binary=add(pins,root/'bin/chain_value_head_probe')
        native_out=Path(args.native_out).resolve() if args.native_out else root/'outputs'/job_id
        require(not native_out.exists(),'probe output already exists; use a separately explicit resume command')
        source=Path(manifest['original_source']['directory']).resolve()
        argv=[str(binary),'--cases',str(cases),'--original-source',str(source),'--net',str(net),
              '--g8',str(g8),'--encoder',str(enc),'--out',str(native_out),'--max-seconds','1600',
              '--shard-index',str(args.shard_index),'--shards',str(args.shards)]
        kind='evaluation'
    else:
        require(args.fit_result is not None and args.fit_wrapper is not None,'selection requires fit result and wrapper')
        manifest=add_cases(pins,cases);init=Path(manifest['actor_initialization'].get('path') or manifest['actor_initialization']['net']);add_model(pins,init)
        fit=add_admissible_fit(pins,args.fit_result)
        fit_wrapper=Path(args.fit_wrapper).resolve();fitmeta=load(add(pins,fit_wrapper/'result.json'))
        require(fitmeta.get('complete') is True,'fit wrapper incomplete')
        fitcmd=load(add(pins,fitmeta['command'],fitmeta['command_sha256']))
        for name,h in fitcmd['input_hashes'].items():add(pins,name,h)
        require(args.g8_probe and args.initial_probe,'selection requires both complete probe controls')
        require(args.initial_games_score is not None,'selection requires development-game initialization control')
        add_games_score_inputs(pins,args.initial_games_score)
        for score in args.snapshot_games_score:add_games_score_inputs(pins,score)
        selected=Path(args.selected_out).resolve() if args.selected_out else root/'analysis/selected-candidate.json'
        require(not selected.exists(),'selection already fixed')
        binary=add(pins,root/'bin/chain_value_head_probe')
        argv=[str(py),str(root/'jobs/select_games_candidate.py'),'--fit-result',str(Path(args.fit_result).resolve()),
              '--fit-wrapper',str(fit_wrapper),'--cases',str(cases),'--encoder',str(enc),'--probe-binary',str(binary),
              '--protocol',str(root/'SELECTION.md'),'--development-tasks',str(Path(args.development_tasks).resolve()),'--development-manifest',str(Path(args.development_manifest).resolve()),'--initial-games-score',str(Path(args.initial_games_score).resolve()),'--run-root',str(root),'--out',str(selected)]
        for flag,folders in [('--g8-probe',args.g8_probe),('--initial-probe',args.initial_probe),('--snapshot-probe',args.snapshot_probe)]:
            for folder in folders:argv +=[flag,str(collect_probe_wrapper(pins,folder))]
        for score in args.snapshot_games_score:argv += ['--snapshot-games-score',str(Path(score).resolve())]
        native_out=selected;kind='evaluation'
    request_argv=argv
    if args.stage!='select':
        native_command={'format':'lorcana-argon-native-command/1','stage':job_id,'argv':argv,
                        'input_hashes':dict(sorted(pins.items())),'deck_mutations':False,'deck_search':False,
                        'promote':False,'automatic_long_run':False}
        command_path=bundle/'command.json'
        request_argv=[str(py),str(root/'jobs/run_native.py'),'--command',str(command_path),'--out',str(wrapper),'--max-seconds','1720']
    request={'id':job_id,'kind':kind,'argv':request_argv,'cwd':str(root/'jobs'),'timeout_seconds':1800,
             'immutable_paths':sorted(pins),'deck_mutations':False,'deck_search':False,'promote':False,'automatic_long_run':False}
    if kind=='short_training':request['training_authorization']=AUTH
    if native_command is not None:request['immutable_paths'].append(str(bundle/'command.json'))
    bundle.mkdir(parents=True,exist_ok=False)
    if native_command is not None:(bundle/'command.json').write_text(json.dumps(native_command,indent=2,sort_keys=True)+'\n')
    request_path=bundle/'request.json';request_path.write_text(json.dumps(request,indent=2,sort_keys=True)+'\n')
    report={'format':'lorcana-value-head-prepared-learning-request/1','prepared':True,'queued':False,'launched':False,
            'stage':args.stage,'request':str(request_path),'request_sha256':sha(request_path),
            'native_output':str(native_out),'wrapper_output':str(wrapper) if native_command is not None else None,
            'launch_argv':[str(py),str(root/'jobs/launch.py'),'--request',str(request_path)],
            'expected_sampling':expected,'deck_mutations':False,'deck_search':False,'promotion':False,'automatic_long_run':False}
    (bundle/'PREPARED.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n');return report

def parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage',choices=('fit','probe','select'));p.add_argument('--id',required=True)
    p.add_argument('--data',type=Path,default=R2/'data/final')
    p.add_argument('--parent-selection',type=Path,default=R3/'analysis/selected-candidate.json')
    p.add_argument('--cases',type=Path,default=R1/'inputs/development-cases.jsonl')
    p.add_argument('--development-tasks',type=Path,default=R/'tasks/development/all.jsonl')
    p.add_argument('--development-manifest',type=Path,default=R/'tasks/development/manifest.json')
    p.add_argument('--initial-games-score',type=Path);p.add_argument('--snapshot-games-score',type=Path,action='append',default=[])
    p.add_argument('--native-out',type=Path);p.add_argument('--wrapper-out',type=Path);p.add_argument('--bundle-dir',type=Path)
    p.add_argument('--net',default='init');p.add_argument('--fit-result',type=Path);p.add_argument('--fit-wrapper',type=Path)
    p.add_argument('--shard-index',type=int,default=0);p.add_argument('--shards',type=int,default=1)
    p.add_argument('--g8-probe',type=Path,action='append',default=[]);p.add_argument('--initial-probe',type=Path,action='append',default=[])
    p.add_argument('--snapshot-probe',type=Path,action='append',default=[]);p.add_argument('--selected-out',type=Path)
    p.add_argument('--python',type=Path,default=PYTHON);p.add_argument('--g8',type=Path,default=G8);p.add_argument('--encoder',type=Path,default=ENC)
    p.add_argument('--run-root',type=Path,default=R)
    return p

if __name__=='__main__':print(json.dumps(create(parser().parse_args()),indent=2))
