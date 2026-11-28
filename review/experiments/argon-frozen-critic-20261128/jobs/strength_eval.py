#!/usr/bin/env python3
"""R6 adaptation of tested R5 fresh-strength scoring; no fitting or promotion."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import sys

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/argon-frozen-critic-20261128'
R5=L/'planner/runs/argon-expert-selfplay-20261128'
R1=L/'planner/runs/argon-repair-20261128'
BIN=R1/'bin/eval_games'
RUNTIME_SHA='b1523f093479911282fd75e4adc851432ea893518875b84bc4bd179b75f074af'
G8_SHA='c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab'
OLD=L/'planner/runs/meta-learning-repair-20261127'
CHAIN=L/'planner/runs/air-learning-chain-20261127'
sys.path.insert(0,str(R5/'jobs'))
CRITIC_MODE='originalG8'

def require(ok,why):
    if not ok: raise RuntimeError(why)
def load(p): return json.loads(Path(p).read_text())
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def atomic(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_name(p.name+'.tmp');t.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n');t.replace(p)
def module(name,p):
    spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
BUDGET=module('r6_existing_r5_budget',R5/'jobs/resource_budget.py')
AUDIT=module('r6_existing_r5_replay_knowledge',R5/'jobs/replay_knowledge.py')
BudgetJob=BUDGET.BudgetJob
AUDIT_BIN,validate_knowledge_audit=AUDIT.AUDIT_BIN,AUDIT.validate_knowledge_audit
def rows(p):
    with Path(p).open() as f:return [json.loads(s) for s in f if s.strip()]

def strength_passes(games,score,one_sided_lower):
    return (games==4032 and type(score) in (int,float) and type(one_sided_lower) in (int,float)
            and math.isfinite(score) and math.isfinite(one_sided_lower)
            and .52<=score<=1 and .5<one_sided_lower<=1)

def validate_confirmation(prior,policy,baseline,runtime_sha):
    require(prior.get('format')=='lorcana-argon-repair-fresh-strength/1'
            and prior.get('campaign')=='argon-frozen-critic-20261128'
            and prior.get('complete') is True and prior.get('phase')=='gate' and prior.get('valid') is True
            and prior.get('passed') is True
            and strength_passes(prior.get('games'),prior.get('score'),prior.get('one_sided95_lower'))
            and all(prior.get(k)==0 for k in ('errors','unfinished','missing','replay_failures','knowledge_failures')),
            'confirmation requires a complete qualifying independent gate')
    require(prior.get('candidate')==policy and prior.get('baseline')==baseline,
            'confirmation requires the unchanged candidate and G8 baseline')
    require(prior.get('runtime_sha256')==runtime_sha,'confirmation runtime changed after its gate')
    require(prior.get('critic_mode')==CRITIC_MODE,'confirmation frozen-G8 critic composition differs from its gate')
    for item in prior.get('source_files',[]):require(sha(item['path'])==item['sha256'],'qualifying gate source evidence changed')

PHASES={'gate':(98_280_000_000,'argon-frozen-critic:gate-001',1008),
        'confirmation':(98_290_000_000,'argon-frozen-critic:confirmation-001',1008)}
SHARDS=12
G8=OLD/'assets/g8/net-008.json'
ENC=OLD/'assets/encoder.json'

def eval_command(tasks,out,candidate):
    return [BIN,'--tasks',tasks,'--out',out,'--workers','4','--encoder',ENC,
            '--a','az','--a-net',candidate,'--a-encoder',ENC,'--a-redeal','known',
            '--a-value-net',G8,'--a-mulligan','value','--a-mulligan-net',G8,'--name-a','frozen-critic-candidate',
            '--b','az','--b-net',G8,'--b-encoder',ENC,'--b-redeal','known','--b-value-net',G8,
            '--b-mulligan','value','--b-mulligan-net',G8,'--name-b','accepted-G8',
            '--az-sims','64','--az-cpuct','.75','--az-fpu','.2','--max-plies','3000',
            '--winning-turn-nodes','1024','--winning-turn-depth','32']

def phase_tasks(phase):
    path=R/'tasks'/phase/'all.jsonl';manifest=load(path.with_name('manifest.json'))
    seed,sample,deals=PHASES[phase]
    require(manifest.get('sha256')==sha(path) and manifest.get('role')=='promotion_gate'
            and manifest.get('seed_range')==[seed,seed+deals-1] and manifest.get('sample_seed')==sample
            and manifest.get('evaluation_games')==4*deals and manifest.get('deck_mutations') is False,
            'full task plan changed')
    result=rows(path);require(len(result)==2*deals,'wrong full task budget')
    bank=load(OLD/'data/bank-train.json')
    allowed={d['name']:(d['ink_pair'],d['cards']) for d in bank['decks']}
    for task in result:
        require(task['deal']['role']=='promotion_gate','wrong task role')
        for side in (0,1):
            require(allowed.get(task['deal']['decks'][side])==(task['deal']['ink_pairs'][side],task['decks'][side]),
                    'task changed a supplied source deck')
    seed,sample,deals=PHASES[phase]
    require({t['pair']for t in result}==set(range(seed,seed+deals)),'wrong independent deal seed block')
    return result

def runtime():
    require(sha(BIN)==RUNTIME_SHA,'frozen R1 gameplay binary changed')
    require(sha(G8.with_name(load(G8)['bin']))==G8_SHA,'accepted G8 checkpoint changed')
    return RUNTIME_SHA

def frozen_engine():
    return load(R1/'outputs/gate-00/native/run.json')['engine']

def recheck_lineage(value):
    if isinstance(value,dict):
        if isinstance(value.get('path'),str) and isinstance(value.get('sha256'),str):
            require(sha(value['path'])==value['sha256'],'selection lineage artifact changed: '+value['path'])
        for child in value.values():recheck_lineage(child)
    elif isinstance(value,list):
        for child in value:recheck_lineage(child)

def read_selected(path):
    value=load(path)
    require(value.get('format')=='lorcana-argon-frozen-critic-game-selection/1' and value.get('complete') is True
        and value.get('valid') is True and value.get('status')=='selected'
        and value.get('selected_passes') in (1,4,12)
        and value.get('decision_before_fresh_gate') is True and value.get('gameplay_strength_claim') is False
        and value.get('runtime_contract')=={'critic':'originalG8','mulligan':'originalG8','sims':64},
        'complete frozen-G8 development selection required')
    recheck_lineage(value)
    V=module('r6_unchanged_fit_admission',R5/'jobs/fit_validation.py')
    require(value['candidate']==V.model_identity(value['candidate']['net_file'],ENC),'selected actor bytes changed')
    candidates=value.get('candidates',[])
    require(len(candidates)==3 and sorted(c['passes'] for c in candidates)==[1,4,12],'selection lacks a fixed finite actor')
    chosen=[c for c in candidates if c['passes']==value['selected_passes']]
    require(len(chosen)==1 and chosen[0]['identity']==value['candidate'] and chosen[0]['eligibility']['eligible'] is True,
        'selected model is not an eligible unchanged R5 fit')
    fitted=V.read_fit(chosen[0]['fit']['result']['path'],ENC)
    require(fitted['identity']==value['candidate'] and fitted['passes']==value['selected_passes'],
        'selected actor is not the actual complete R5 fit')
    eligible=[c for c in candidates if c['eligibility']['eligible']]
    best=max(eligible,key=lambda c:(c['metrics']['score'],-c['passes']))
    require(best['identity']==value['candidate'] and value['selected_metrics']==best['metrics'],
        'selected actor differs from fixed gameplay/pass ranking')
    return value

def selected_identity(candidate,S):
    # Generic-fit/corpus/source ancestry is one shared validator, never copied
    # from the unrelated R4 value-only lineage or inferred from a filename.
    selected_path=R/'analysis/selected-candidate.json'
    selected=read_selected(selected_path)
    policy=S.model_identity(candidate,ENC)
    require(selected.get('format')=='lorcana-argon-frozen-critic-game-selection/1'
            and selected.get('complete') is True and selected.get('valid') is True
            and selected.get('status')=='selected' and selected.get('decision_before_fresh_gate') is True
            and selected.get('selected_passes') in (1,4,12)
            and selected.get('candidate')==policy and selected.get('promotion') is False,
            'fresh evaluation requires the unchanged game-selected generic-fit candidate')
    require(selected.get('runtime_contract')=={'critic':'originalG8','mulligan':'originalG8','sims':64},
            'selected player does not require frozen G8 critic/openers')
    require(selected.get('actual_engine_identities',{}).get('games')==frozen_engine(),
            'selected gameplay engine differs from frozen R1 runtime')
    binding=selected.get('core_runtime_binding',{})
    require(Path(binding.get('path','')).resolve()==(R/'inputs/core-runtime-binding.json').resolve()
            and sha(binding['path'])==binding.get('sha256'),'selected source-core binding changed')
    recheck_lineage(selected)
    module('r6_frozen_strength_binding',R/'jobs/frozen_probe.py').runtime_core_binding(
        R/'inputs/core-runtime-binding.json',graph_sha256=policy['graph_sha256'])
    return policy,sha(selected_path)

def validate_native(S,run,task_path,games,policy,base,native):
    S.validate_run(run,sha(task_path),games,policy,base,BIN)
    require(run.get('command')==list(map(str,eval_command(task_path,native,Path(policy['net_file'])))),
            'native full command differs')
    require(run.get('engine')==frozen_engine() and run.get('workers')==4,'frozen engine/workers differ')
    provenance=load(native.parent/'games-command.json')
    require(provenance.get('argv')==run['command'] and provenance.get('native_inherits_supervisor_group') is True
            and provenance.get('process_group')==provenance.get('wrapper_pid')
            and provenance.get('service_id') and provenance.get('job_id'), 'supervised command provenance differs')
    return validate_knowledge_audit(native.parent/'knowledge-audit',task_path,native,games)

def source_artifacts(paths):
    return [{'path':str(Path(p).resolve()),'sha256':sha(p)}for p in sorted(set(map(Path,paths)))]

def eval_shard(job,out,a):
    S=module('argon_eval_validation',CHAIN/'jobs/paired_pilot_effect_v2.py')
    require(a.shards==SHARDS and 0<=a.shard<a.shards,'exact fixed12 disjoint shards required')
    runtime()
    candidate=Path(a.candidate).resolve()
    require(candidate.is_file(),'missing candidate')
    policy,selection_sha=selected_identity(candidate,S)
    if a.phase=='confirmation':
        prior=load(R/'analysis/gate-score.json')
        validate_confirmation(prior,S.model_identity(candidate,ENC),S.model_identity(G8,ENC),sha(BIN))
    all_tasks=phase_tasks(a.phase)
    # Split whole original deals, retaining both starts and every physical seat.
    chosen=[t for t in all_tasks if (t['pair']-PHASES[a.phase][0])%a.shards==a.shard]
    require(bool(chosen),'empty evaluation shard')
    task_path=out/'tasks.jsonl';task_path.write_text(''.join(json.dumps(t,separators=(',',':'))+'\n' for t in chosen))
    native=out/'native';job.run(eval_command(task_path,native,candidate),'games')
    job.run([AUDIT_BIN,'--tasks',task_path,'--eval-dir',native,'--out',out/'knowledge-audit'],'knowledge')
    policy=S.model_identity(candidate,ENC);base=S.model_identity(G8,ENC)
    by_game,_=S.validate_tasks(chosen,len(chosen)*2,require_twelve=False)
    run=load(native/'run.json');audit=validate_native(S,run,task_path,len(chosen)*2,policy,base,native)
    cells=S.read_eval(native,by_game,run,len(chosen)*2)
    atomic(out/'result.json',{'complete':True,'phase':a.phase,'shard':a.shard,'shards':a.shards,
          'games':len(cells),'candidate':policy,'baseline':base,'runtime_sha256':sha(BIN),
          'critic_mode':CRITIC_MODE,'knowledge_validation':audit['knowledge_validation'],'auditor_runtime':audit['auditor_runtime'],'tasks_sha256':sha(task_path),'selection_sha256':selection_sha,'native':str(native),'deck_mutations':False,'promotion':False})

def score(job,out,a):
    require(a.shards==SHARDS,'exact fixed12 disjoint shards required')
    S=module('argon_score_validation',CHAIN/'jobs/paired_pilot_effect_v2.py')
    runtime()
    candidate=Path(a.candidate).resolve();policy,selection_sha=selected_identity(candidate,S);base=S.model_identity(G8,ENC)
    if a.phase=='confirmation':validate_confirmation(load(R/'analysis/gate-score.json'),policy,base,RUNTIME_SHA)
    all_tasks=phase_tasks(a.phase);by_game,_=S.validate_tasks(all_tasks,len(all_tasks)*2)
    cells={};source=[];audit_evidence=[];audits=[]
    for i in range(a.shards):
        folder=R/'outputs'/f'{a.phase}-{i:02d}';meta=load(folder/'result.json')
        require(meta.get('complete') is True and meta['candidate']==policy and meta['baseline']==base
                and meta['runtime_sha256']==sha(BIN) and meta.get('critic_mode')==CRITIC_MODE and meta.get('selection_sha256')==selection_sha and meta['shard']==i and meta['shards']==a.shards,
                'incomplete/changed evaluation shard')
        require(meta.get('phase')==a.phase and meta.get('tasks_sha256')==sha(folder/'tasks.jsonl'),
                'evaluation shard task identity changed')
        ts=rows(folder/'tasks.jsonl')
        require(all(by_game.get(t['game'])==t for t in ts),'shard changed the frozen full task contents')
        lookup,_=S.validate_tasks(ts,len(ts)*2,require_twelve=False)
        native=Path(meta['native']);run=load(native/'run.json')
        require(native.resolve()==(folder/'native').resolve(),'native shard folder changed')
        audit=validate_native(S,run,folder/'tasks.jsonl',len(ts)*2,policy,base,native)
        require(meta.get('knowledge_validation')==audit['knowledge_validation'] and meta.get('auditor_runtime')==audit['auditor_runtime'],
                'saved shard replay-knowledge audit identity changed')
        audit_evidence.extend(audit['evidence']);audits.extend(audit['knowledge_validation']['audits'])
        found=S.read_eval(native,lookup,run,len(ts)*2)
        require(not set(cells)&set(found),'overlapping evaluation cells');cells.update(found)
        source.append({'path':str(folder/'result.json'),'sha256':sha(folder/'result.json')})
    expected={(t['pair'],t['start'],s) for t in all_tasks for s in (0,1)}
    require(set(cells)==expected and len(cells)==4*PHASES[a.phase][2],'missing full evaluation cells')
    groups=defaultdict(list)
    for (pair,start,seat),(value,row) in cells.items():groups[pair].append(value)
    require({len(v) for v in groups.values()}=={4},'every deal needs all four cells')
    means=[statistics.mean(v) for v in groups.values()];m=statistics.mean(means)
    se=statistics.stdev(means)/math.sqrt(len(means));z=statistics.NormalDist().inv_cdf(.95)
    lower=max(0,m-z*se);passed=strength_passes(len(cells),m,lower)
    source_files=[R/'analysis/selected-candidate.json',R/'tasks'/a.phase/'all.jsonl',R/'tasks'/a.phase/'manifest.json',OLD/'data/bank-train.json',BIN,ENC,Path(__file__),R5/'jobs/resource_budget.py',R5/'jobs/lifecycle.py',CHAIN/'jobs/onpolicy_supervised_job.py',CHAIN/'jobs/paired_pilot_effect_v2.py',R1/'jobs/prepare_fixed_tasks.py',R1/'outputs/gate-00/native/run.json',R/'PLAN.md',R/'SELECTION.md',R/'inputs/core-runtime-binding.json',R/'jobs/frozen_probe.py',R/'jobs/development_eval.py',R5/'jobs/fit_validation.py',R5/'jobs/replay_knowledge.py',AUDIT_BIN]
    for p in (candidate,G8):source_files.extend([p,p.with_name(load(p)['bin'])])
    for i in range(a.shards):
        folder=R/'outputs'/f'{a.phase}-{i:02d}';native=folder/'native'
        source_files.extend([folder/'result.json',folder/'tasks.jsonl',folder/'games-command.json',native/'run.json',native/'summary.json',native/'EVAL_ONLY',*native.glob('eval-*.jsonl')])
    if a.phase=='confirmation':source_files.append(R/'analysis/gate-score.json')
    source_files.extend(Path(x['path']) for x in audit_evidence)
    require(len(audits)==a.shards and len({x['path'] for x in audits})==a.shards,'each strength shard requires its own complete replay-knowledge audit')
    artifacts=source_artifacts(source_files)
    result={'format':'lorcana-argon-repair-fresh-strength/1','campaign':'argon-frozen-critic-20261128','complete':True,'phase':a.phase,'valid':True,'games':len(cells),
            'deal_clusters':len(groups),'score':m,'standard_error':se,'lower95':max(0,m-1.959963984540054*se),
            'upper95':min(1,m+1.959963984540054*se),'one_sided95_lower':lower,'passed':passed,
            'candidate':policy,'baseline':base,'runtime_sha256':sha(BIN),'critic_mode':CRITIC_MODE,'selection_sha256':selection_sha,'shards':source,'source_files':artifacts,
            'errors':0,'unfinished':0,'missing':0,'replay_failures':0,
            'knowledge_failures':0,'knowledge_validation':{'complete':True,'knowledge_failures':0,'replay_failures':0,'audits':audits},
            'knowledge_check_scope':'Separate frozen replay auditor checks initial/every-ply/final knowledge with exact source coverage; saved game binary unchanged.','deck_mutations':False,'deck_search':False,
            'promotion':False,'automatic_long_run':False,'interpretation':'One independent block; never pooled or used for fitting.'}
    for item in artifacts:require(sha(item['path'])==item['sha256'],'strength evidence changed before report write')
    if job is not None:job.check()
    require(not (R/'analysis'/f'{a.phase}-score.json').exists(),'refuse to replace an independent strength verdict')
    atomic(out/'result.json',result);atomic(R/'analysis'/f'{a.phase}-score.json',result)
    print(json.dumps({k:result[k] for k in ('phase','games','score','one_sided95_lower','passed')}),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage',choices=('eval','score'))
    p.add_argument('--out',type=Path,required=True);p.add_argument('--phase',choices=PHASES,default='gate')
    p.add_argument('--candidate',type=Path)
    p.add_argument('--shard',type=int,default=0);p.add_argument('--shards',type=int,default=SHARDS)
    p.add_argument('--max-seconds',type=int,required=True)
    a=p.parse_args();require(a.candidate is not None,'explicit selected candidate required');require(0<a.max_seconds<=1500,'bounded wrapper deadline required');a.out.mkdir(parents=True,exist_ok=False);job=BudgetJob(a.out,a.max_seconds,category=a.phase,root=R5)
    try:
        job.check();{'eval':eval_shard,'score':score}[a.stage](job,a.out,a);job.check()
    except BaseException as e:
        atomic(a.out/'FAILED.json',{'complete':False,'reason':str(e),'promotion':False});raise
    finally:job.close()

if __name__=='__main__':main()
