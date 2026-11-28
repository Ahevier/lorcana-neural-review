#!/usr/bin/env python3
"""Explicit bounded Air repair stages. No automatic promotion or long run."""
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
R=L/'planner/runs/argon-repair-20261128'
W=L/'worktrees/argon-repair-20261128'
OLD=L/'planner/runs/meta-learning-repair-20261127'
CHAIN=L/'planner/runs/air-learning-chain-20261127'
sys.path.insert(0,str(CHAIN/'jobs'))
from onpolicy_supervised_job import SupervisedJob

def require(ok,why):
    if not ok: raise RuntimeError(why)
def load(p): return json.loads(Path(p).read_text())
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def atomic(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_name(p.name+'.tmp');t.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n');t.replace(p)
def module(name,p):
    spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def rows(p):
    with Path(p).open() as f:return [json.loads(s) for s in f if s.strip()]

def strength_passes(games,score,one_sided_lower):
    return (games==4032 and type(score) in (int,float) and type(one_sided_lower) in (int,float)
            and math.isfinite(score) and math.isfinite(one_sided_lower)
            and .52<=score<=1 and .5<one_sided_lower<=1)

def validate_confirmation(prior,policy,baseline,runtime_sha):
    require(prior.get('format')=='lorcana-argon-repair-fresh-strength/1'
            and prior.get('phase')=='gate' and prior.get('valid') is True
            and prior.get('passed') is True
            and strength_passes(prior.get('games'),prior.get('score'),prior.get('one_sided95_lower'))
            and all(prior.get(k)==0 for k in ('errors','unfinished','missing','replay_failures')),
            'confirmation requires a complete qualifying independent gate')
    require(prior.get('candidate')==policy and prior.get('baseline')==baseline,
            'confirmation requires the unchanged candidate and G8 baseline')
    require(prior.get('runtime_sha256')==runtime_sha,'confirmation runtime changed after its gate')

class RepairJob(SupervisedJob):
    def check(self):
        super().check()
        require(not (R/'STOP').exists(),'repair stop requested')

PHASES={'gate':(98_110_000_000,'argon-repair:gate-001',1008),
        'confirmation':(98_120_000_000,'argon-repair:confirmation-001',1008),
        'migration':(98_100_000_000,'argon-repair:migration-diagnostic',96),
        'calibration':(98_090_000_000,'argon-repair:G8-runtime-calibration',24)}
G8=OLD/'assets/g8/net-008.json'
ENC=OLD/'assets/encoder.json'

def check_source():
    p=R/'inputs/source-manifest.json'
    x=load(p)
    for e in x['files']:
        q=W/e['file'];require(q.is_file() and sha(q)==e['sha256'],'frozen source changed: '+str(q))
    return sha(p)

def prepare(job,out,a):
    p=module('argon_fixed_tasks',R/'jobs/prepare_fixed_tasks.py')
    bank=OLD/'data/bank-train.json';groups=p.read_bank(bank)
    plans=[]
    for phase,(seed,sample,deals) in PHASES.items():
        plans.append(p.write_tasks(R/'tasks'/phase/'all.jsonl',groups,deals,seed,sample,'promotion_gate'))
    atomic(out/'result.json',{'complete':True,'bank_sha256':sha(bank),'plans':plans,'deck_mutations':False,'deck_search':False})

def build(job,out,a):
    source_hash=check_source()
    tool=L/'tools/rust-1.83.0/bin'
    os.environ.update(CARGO_HOME=str(L/'tools/cargo-home'),RUSTC=str(tool/'rustc'),CARGO_NET_OFFLINE='true',CARGO_TERM_COLOR='never')
    cargo=str(tool/'cargo')
    # One build/test owner; all native checks remain on the Air.
    os.chdir(W)
    if a.stage in ('test','core'):
        job.run([cargo,'test','--release','--offline','--locked','-p','lorcana-planner','--lib','-j4'],'planner-lib')
        if a.stage=='core':
            job.run([cargo,'test','--release','--offline','--locked','-p','lorcana-planner','--test','cardnet_v6','-j4'],'v6-integration')
            job.run([cargo,'test','--release','--offline','--locked','-p','lorcana-planner','--bin','chain_onpolicy_fit_v3','--bin','chain_repair_data','-j4'],'repair-bins')
        else:
            job.run([cargo,'test','--release','--offline','--locked','-p','lorcana-planner',
                 '--test','cardnet_model','--test','cardnet_parts','--test','cardnet_obs','--test','cardnet_pilot',
                 '--test','az_moves_v2','--test','az_moves_v5','--test','az_redeal_known',
                 '--test','cardnet_v6','-j4'],'encoding-integration')
            job.run([cargo,'test','--release','--offline','--locked','-p','lorcana-planner',
                 '--bin','chain_onpolicy_fit_v3','--bin','chain_repair_data','--bin','chain_repair_probe','-j4'],'repair-bins')
        job.run([cargo,'test','--release','--offline','--locked','-p','lorcana-engine','--lib','-j4'],'engine-readers')
    else:
        names=['eval_games','cardnet_migrate_v6','chain_repair_data','chain_onpolicy_fit_v3','chain_repair_probe']
        cmd=[cargo,'build','--release','--offline','--locked','-p','lorcana-planner','-j4']
        for n in names:cmd+=['--bin',n]
        job.run(cmd,'release-build')
        (R/'bin').mkdir(exist_ok=True)
        for n in names:
            dest=R/'bin'/n;require(not dest.exists(),'refuse binary overwrite: '+str(dest));shutil.copy2(W/'target/release'/n,dest)
    require(check_source()==source_hash,'source identity changed during checks')
    atomic(out/'result.json',{'complete':True,'stage':a.stage,'source_manifest_sha256':source_hash,
                            'deck_mutations':False,'promotion':False})

def migrate(job,out,a):
    dest=R/'assets/v6-init/net.json';dest.parent.mkdir(parents=True,exist_ok=True)
    job.run([R/'bin/cardnet_migrate_v6','--init',G8,'--out',dest],'migrate')
    require(sha(G8.with_suffix('.bin'))=='c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab','G8 changed')
    atomic(out/'result.json',{'complete':True,'source':str(G8),'source_bin_sha256':sha(G8.with_suffix('.bin')),
                            'candidate':str(dest),'header_sha256':sha(dest),'deck_mutations':False,'promotion':False})

def eval_command(tasks,out,candidate):
    return [R/'bin/eval_games','--tasks',tasks,'--out',out,'--workers','4','--encoder',ENC,
            '--a','az','--a-net',candidate,'--a-encoder',ENC,'--a-redeal','known',
            '--a-value-net',G8,'--a-mulligan','value','--a-mulligan-net',G8,'--name-a','argon-repair-candidate',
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
    return result

def eval_shard(job,out,a):
    S=module('argon_eval_validation',CHAIN/'jobs/paired_pilot_effect_v2.py')
    require(0<=a.shard<a.shards<=48,'invalid disjoint shard')
    candidate=Path(a.candidate).resolve()
    require(candidate.is_file(),'missing candidate')
    if a.phase=='confirmation':
        prior=load(R/'analysis/gate-score.json')
        validate_confirmation(prior,S.model_identity(candidate,ENC),S.model_identity(G8,ENC),sha(R/'bin/eval_games'))
    if a.phase in ('gate','confirmation'):
        selected=load(R/'analysis/selected-candidate.json')
        require(selected['candidate']==S.model_identity(candidate,ENC),'fresh evaluation candidate was not selected beforehand')
    all_tasks=phase_tasks(a.phase)
    # Split whole original deals, retaining both starts and every physical seat.
    chosen=[t for t in all_tasks if (t['pair']-PHASES[a.phase][0])%a.shards==a.shard]
    require(bool(chosen),'empty evaluation shard')
    task_path=out/'tasks.jsonl';task_path.write_text(''.join(json.dumps(t,separators=(',',':'))+'\n' for t in chosen))
    native=out/'native';job.run(eval_command(task_path,native,candidate),'games')
    policy=S.model_identity(candidate,ENC);base=S.model_identity(G8,ENC)
    by_game,_=S.validate_tasks(chosen,len(chosen)*2,require_twelve=False)
    run=load(native/'run.json');S.validate_run(run,sha(task_path),len(chosen)*2,policy,base,R/'bin/eval_games')
    cells=S.read_eval(native,by_game,run,len(chosen)*2)
    atomic(out/'result.json',{'complete':True,'phase':a.phase,'shard':a.shard,'shards':a.shards,
          'games':len(cells),'candidate':policy,'baseline':base,'runtime_sha256':sha(R/'bin/eval_games'),
          'tasks_sha256':sha(task_path),'native':str(native),'deck_mutations':False,'promotion':False})

def score(job,out,a):
    S=module('argon_score_validation',CHAIN/'jobs/paired_pilot_effect_v2.py')
    candidate=Path(a.candidate).resolve();policy=S.model_identity(candidate,ENC);base=S.model_identity(G8,ENC)
    all_tasks=phase_tasks(a.phase);by_game,_=S.validate_tasks(all_tasks,len(all_tasks)*2)
    cells={};source=[]
    for i in range(a.shards):
        folder=R/'outputs'/f'{a.phase}-{i:02d}';meta=load(folder/'result.json')
        require(meta.get('complete') is True and meta['candidate']==policy and meta['baseline']==base
                and meta['runtime_sha256']==sha(R/'bin/eval_games') and meta['shard']==i and meta['shards']==a.shards,
                'incomplete/changed evaluation shard')
        require(meta.get('phase')==a.phase and meta.get('tasks_sha256')==sha(folder/'tasks.jsonl'),
                'evaluation shard task identity changed')
        ts=rows(folder/'tasks.jsonl')
        require(all(by_game.get(t['game'])==t for t in ts),'shard changed the frozen full task contents')
        lookup,_=S.validate_tasks(ts,len(ts)*2,require_twelve=False)
        native=Path(meta['native']);run=load(native/'run.json')
        S.validate_run(run,sha(folder/'tasks.jsonl'),len(ts)*2,policy,base,R/'bin/eval_games')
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
    result={'format':'lorcana-argon-repair-fresh-strength/1','phase':a.phase,'valid':True,'games':len(cells),
            'deal_clusters':len(groups),'score':m,'standard_error':se,'lower95':max(0,m-1.959963984540054*se),
            'upper95':min(1,m+1.959963984540054*se),'one_sided95_lower':lower,'passed':passed,
            'candidate':policy,'baseline':base,'runtime_sha256':sha(R/'bin/eval_games'),'shards':source,
            'errors':0,'unfinished':0,'missing':0,'replay_failures':0,'deck_mutations':False,'deck_search':False,
            'promotion':False,'automatic_long_run':False,'interpretation':'One independent block; never pooled or used for fitting.'}
    atomic(out/'result.json',result);atomic(R/'analysis'/f'{a.phase}-score.json',result)
    print(json.dumps({k:result[k] for k in ('phase','games','score','one_sided95_lower','passed')}),flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage',choices=('prepare','core','test','build','migrate','eval','score'))
    p.add_argument('--out',type=Path,required=True);p.add_argument('--phase',choices=PHASES,default='gate')
    p.add_argument('--candidate',default=str(R/'assets/v6-init/net.json'))
    p.add_argument('--shard',type=int,default=0);p.add_argument('--shards',type=int,default=12)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False);job=RepairJob(a.out,1720)
    try:
        job.check();{'prepare':prepare,'core':build,'test':build,'build':build,'migrate':migrate,'eval':eval_shard,'score':score}[a.stage](job,a.out,a)
    except BaseException as e:
        atomic(a.out/'FAILED.json',{'complete':False,'reason':str(e),'promotion':False});raise
    finally:job.close()

if __name__=='__main__':main()
