#!/usr/bin/env python3
"""Validate all24 expert shards and stage byte-identical CNRs; never simulate."""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import shutil
import struct

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/argon-expert-selfplay-20261128'
PARSER=L/'planner/runs/argon-repair-20261128/jobs/collect_learning_examples.py'
NATIVE='lorcana-expert-selfplay-data/1'
FORMAT='lorcana-expert-selfplay-aggregate/1'
G8='c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab'
V6='d4f76987e6f13de6ce367c686d170a34db01aaf6488036d41773ae53aedb0dc1'
G8_HEADER='e8a50b26f24a29abe3ca1d8585a33b2459c3df89c1817b3382ec33199f4c7412'
V6_HEADER='aa17107092cbf349748d7b14fe94adb113c66c7a51c102a05bca20e4c3fa9522'
BANK='7556db367a0474feb690320035463c060f7609fb9171959b526727a83ee9a557'
ENC='1b2576e8aa3875d3b86b52cb89da6c0818e94e3b64ba62a8119742297f16a89f'
GRAPH='385e8f58db8b4a317bf5d9e68ae26c5863a6a45b40412c1cfcd8625fc21a7a81'
START=98_230_000_000
HELD={'Amber/Sapphire','Amethyst/Emerald','Ruby/Steel'}

def require(ok,why):
    if not ok:raise ValueError(why)
def load(path):return json.loads(Path(path).read_text())
def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def rows(path):
    with Path(path).open() as f:
        for line in f:
            if line.strip():yield json.loads(line)
def atomic(path,value):
    path=Path(path);tmp=path.with_name(path.name+'.tmp')
    tmp.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n');tmp.replace(path)
def no_eval(path):
    p=Path(path).resolve()
    require(not any((a/'EVAL_ONLY').exists() for a in [p,*p.parents]),'evaluation-only input refused')
    return p
def artifact(path):
    p=no_eval(path);require(p.is_file() and not Path(path).is_symlink(),'missing/nonregular input: '+str(path))
    return {'path':str(p),'sha256':sha(p)}
def checked(item):
    p=Path(item['path']);require(p.is_absolute() and artifact(p)['sha256']==item['sha256'],'immutable input changed: '+str(p))
    return p.resolve()
def parser_module(path=PARSER):
    spec=importlib.util.spec_from_file_location('existing_cnr5_decoder',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
def cnr_payloads(path):
    with Path(path).open('rb') as f:
        while True:
            prefix=f.read(4)
            if not prefix:break
            require(len(prefix)==4,'partial CNR length prefix')
            size=struct.unpack('<I',prefix)[0];require(24<=size<=8*1024*1024,'invalid CNR payload size')
            raw=f.read(size);require(len(raw)==size,'truncated CNR payload');yield raw

def task_lookup(path):
    tasks=list(rows(path));expected={(p,s) for p in range(START,START+384) for s in (0,1)}
    require(len(tasks)==768,'full768 prospective training tasks required')
    lookup={};colors=Counter()
    for t in tasks:
        p,s=t.get('pair'),t.get('start');g=t.get('game')
        require((p,s) in expected and type(g)is int and g==2*p+s and g not in lookup,'duplicate/out-of-block source task')
        require(t.get('deal',{}).get('role')=='training','nontraining source task')
        ink=t['deal'].get('ink_pairs');require(isinstance(ink,list) and len(ink)==2 and not HELD.intersection(ink),'held-out/invalid ink pair')
        colors.update(ink);lookup[g]=t
    require(len(colors)==12 and set(colors.values())=={128},'production tasks lack exact balanced12-pair player-game coverage')
    return tasks,lookup,colors

def validate_policy(p):
    require(p.get('sims')==1024 and p.get('cpuct')==.75 and abs(p.get('fpu',0)-.2)<1e-7
            and p.get('redeal')=='known' and p.get('hidden_worlds')==1
            and p.get('independent_four_world_teacher') is False and p.get('noise') is False
            and p.get('temperature_moves')==0 and p.get('fast_sims')==0 and p.get('full_prob')==1
            and p.get('critic')=='originalG8' and p.get('opening')=='originalG8'
            and p.get('all_card_actions') is True
            and p.get('guard',{}).get('max_nodes')==1024 and p['guard'].get('max_depth')==32
            and p['guard'].get('enabled') is True,'collector is not fixed both-seat G8expert1024')

def validate_record(raw,r,game):
    ply=r['ply'];per=game['expert_selfplay']['per_ply'];require(0<=ply<len(per),'record has no source ply')
    v=per[ply];n=r['legal'];order=v.get('legal_index');counts=v.get('policy_counts_in_legal_order')
    require(v.get('recorded') is True and v.get('ply')==ply and v.get('mover')==r['mover']
            and v.get('legal')==n and r['origin']==0 and len(r['moves'])==n
            and len(r['scalars'])==235 and all(len(m['nums'])==188 for m in r['moves']),
            'source CNR is not complete V6 self-play')
    require(isinstance(order,list) and sorted(order)==list(range(n)) and isinstance(counts,list) and len(counts)==n
            and all(type(x)is int and 0<=x<=65535 for x in counts),'incomplete legal map/weights')
    require([m['visits'] for m in r['moves']]==[counts[i] for i in order]
            and order[r['played']]==v.get('actual_legal_index'),'policy or actual expert action changed')
    winner=game.get('winner');z=0. if winner is None else 1. if winner==r['mover'] else -1.
    require(r['z']==z and v.get('actual_z')==z and math.isfinite(r['root_value'])
            and -1<=r['root_value']<=1,'CNR outcome/root diagnostic is invalid')
    zero=raw[:19]+bytes(4)+raw[23:]
    require(hashlib.sha256(zero).hexdigest()==v.get('zero_outcome_record_payload_sha256'),
            'payload differs from native checked zero-outcome record')
    wins=v.get('certified_winning_legal_indices',[])
    if wins:
        require(len(set(wins))==len(wins) and all(type(i)is int and 0<=i<n for i in wins)
                and counts==[60000 if i in wins else 0 for i in range(n)],'whole proof policy set changed')
        return 'proof'
    if v.get('actual_puct_simulations')==0:
        require(n==1 and counts==[1],'forced-single record has fabricated search visits');return 'forced_single'
    require(v.get('actual_puct_simulations')==1024 and v.get('hidden_worlds_for_main_search')==1
            and v.get('actual_root_edge_visit_budget')==1023 and sum(counts)==1023,'ordinary expert policy does not contain real1023visits')
    return 'searched'

def aggregate(tasks_path,manifest_path,shards,out,decoder_path=PARSER):
    out=Path(out).resolve();require(not out.exists(),'refuse existing aggregate output')
    task_id=artifact(tasks_path);manifest_id=artifact(manifest_path);manifest=load(manifest_path)
    require(manifest.get('sha256')==task_id['sha256'],'task manifest hash changed')
    tasks,lookup,color_games=task_lookup(tasks_path)
    require(len(shards)==24,'exactly24 source shard directories required')
    decoder_id=artifact(decoder_path);decoder=parser_module(decoder_path)
    seen_shards=set();games={};records=set();original_cnr=[];inputs=[task_id,manifest_id,decoder_id]
    counts=Counter();color_records=Counter();split_counts=Counter();common=None;shard_inputs=[]
    for directory in shards:
        directory=no_eval(directory);rid=artifact(directory/'run.json');sid=artifact(directory/'summary.json')
        run,summary=load(rid['path']),load(sid['path']);i=run.get('shard_index')
        require(run.get('format')==NATIVE and summary.get('format')==NATIVE and run.get('complete') is True
                and summary.get('complete') is True and summary.get('valid') is True,'incomplete or wrong native shard')
        require(type(i)is int and 0<=i<24 and i not in seen_shards and run.get('shards')==summary.get('shards')==24
                and summary.get('shard_index')==i and run.get('full_source_tasks')==768,'overlapping or wrong shard assignment')
        seen_shards.add(i);expected={t['game'] for j,t in enumerate(tasks) if j%24==i}
        require(len(expected)==32 and all(summary.get(k)==32 for k in ('games','expected_games','completed','verified_games'))
                and run.get('expected_games')==32,'shard lacks its32 complete declared games')
        require(all(summary.get(k)==0 for k in ('errors','unfinished','missing_games','verify_failed','knowledge_failures')),'source shard has game/replay/knowledge errors')
        require(all(run.get(k) is False and summary.get(k) is False for k in ('deck_mutations','deck_search','promotion','automatic_long_run'))
                and run.get('training_data') is True and run.get('policy_updates')==summary.get('policy_updates')==0
                and run.get('verify') is True and run.get('cnr_format')=='lorcana-cardnet-records/5'
                and run.get('move_contract')=='role-participants/6','wrong source training/record contract')
        require(run.get('tasks_sha256')==summary.get('tasks_sha256')==task_id['sha256']
                and Path(run['tasks']).resolve()==Path(task_id['path']),'source task file changed')
        require(run.get('record_files')==summary.get('record_files') and run.get('game_files')==summary.get('game_files'),'native source manifests disagree')
        validate_policy(run['policy']);require(run['teacher']['bin_sha256']==G8 and run['reference_v6']['bin_sha256']==V6
                and run['teacher']['header_sha256']==G8_HEADER and run['reference_v6']['header_sha256']==V6_HEADER
                and run['teacher']['encoder_sha256']==run['reference_v6']['encoder_sha256']==ENC
                and run['teacher']['graph_sha256']==run['reference_v6']['graph_sha256']==GRAPH
                and run['source_bank']['sha256']==BANK,'source models/bank/encoder/graph differ')
        identity={k:run[k] for k in ('teacher','reference_v6','policy','tasks','tasks_sha256','source_bank','source_core_manifest','native_binary','engine','move_contract','cnr_format')}
        require(common is None or identity==common,'source shards use different teacher/runtime/inputs');common=identity
        for name in ('source_bank','source_core_manifest','native_binary'):
            require(isinstance(run.get(name),dict),'source core/executable manifest missing');checked(run[name]);inputs.append(run[name])
        require(Path(run['native_binary']['path']).name=='chain_expert_selfplay','legacy relabel/carrier source refused')
        for model in (run['teacher'],run['reference_v6']):
            hpath=checked({'path':model['path'],'sha256':model['header_sha256']});h=load(hpath)
            require(Path(h.get('bin','')).name==h.get('bin') and h.get('bin_sha256')==model['bin_sha256'],'unsafe or changed source model')
            for item in ({'path':str(hpath),'sha256':model['header_sha256']},{'path':str(hpath.with_name(h['bin'])),'sha256':model['bin_sha256']},
                         {'path':model['encoder'],'sha256':model['encoder_sha256']}):checked(item);inputs.append(item)
        local={};expected_rows=set()
        for item in run['game_files']:
            path=checked(item);inputs.append(item)
            for game in rows(path):
                gid=game.get('game');t=lookup.get(gid)
                require(gid in expected and gid not in games and gid not in local and t is not None
                        and game.get('pair')==t['pair'] and game.get('start')==t['start'] and game.get('seed')==t['seed']
                        and game.get('verified') is True and game.get('recorded') is True
                        and game.get('status') in ('completed','draw'),'duplicate/incorrect/incomplete source game')
                per=game.get('expert_selfplay',{}).get('per_ply')
                require(isinstance(per,list) and len(per)==game.get('plies')
                        and all(v.get('ply')==j for j,v in enumerate(per)),'per-ply source evidence incomplete')
                keys={(gid,v['ply']) for v in per if v.get('recorded') is True}
                require(len(keys)==game.get('decisions'),'source game record count differs')
                expected_rows.update(keys);local[gid]=game
                counts['mulligan_unrecorded']+=sum(v.get('recorded') is False for v in per)
        require(set(local)==expected,'source game shard missing/extra tasks')
        local_seen=set();nrecords=0
        for item in run['record_files']:
            path=checked(item);inputs.append(item);count=0
            require(path.suffix=='.cnr' and not any(x['path']==str(path) for x in original_cnr),'duplicate/non-CNR source file')
            for raw in cnr_payloads(path):
                r=decoder.decode_record(raw);key=(r['game'],r['ply'])
                require(key in expected_rows and key not in records and key not in local_seen,'duplicate/unexpected (game,ply) CNR record')
                kind=validate_record(raw,r,local[r['game']]);local_seen.add(key);counts[kind]+=1
                split_counts['held_out' if (((r['game']//2)*2654435761)&0xffffffff)%20==0 else 'train']+=1
                color_records[lookup[r['game']]['deal']['ink_pairs'][r['mover']]]+=1;count+=1
            require(count==item.get('records'),'source CNR file count differs')
            original_cnr.append({'path':str(path),'sha256':item['sha256'],'records':count,'shard_index':i});nrecords+=count
        require(local_seen==expected_rows and nrecords==summary.get('decisions'),'source CNR coverage is not exact')
        records.update(local_seen);games.update(local);inputs.extend((rid,sid))
        shard_inputs.append({'directory':str(directory),'run':rid,'summary':sid,'shard_index':i})
    require(seen_shards==set(range(24)) and set(games)==set(lookup),'complete768-game source coverage required')
    for item in inputs:checked(item)
    out.mkdir(parents=True);staged=[]
    try:
        for item in sorted(original_cnr,key=lambda x:(x['shard_index'],x['path'])):
            path=Path(item['path']);destination=out/f"shard-{item['shard_index']:03}--{path.name}"
            require(not destination.exists(),'staged CNR filename collision');shutil.copyfile(path,destination)
            require(sha(destination)==item['sha256'],'staged CNR bytes differ from native source')
            staged.append({'path':str(destination),'sha256':item['sha256'],'records':item['records'],
                           'source_path':str(path),'source_sha256':item['sha256']})
        for item in inputs:checked(item)
        manifest={'format':FORMAT,'complete':True,'valid':True,'training_data':True,'policy_updates':0,'games':768,
            'expected_games':768,'completed':768,'verified_games':768,'decisions':len(records),'records':len(records),
            'record_files':staged,'source_record_files':original_cnr,'source_shards':shard_inputs,'source_identity':common,
            'tasks':task_id,'tasks_manifest':manifest_id,'source_inputs':inputs,'cnr_decoder':decoder_id,
            'cnr_format':'lorcana-cardnet-records/5','move_contract':'role-participants/6','counts':dict(counts),
            'player_games_by_ink_pair':dict(color_games),'records_by_mover_ink_pair':dict(color_records),
            'generic_split':{'every':20,'rule':'(((game/2)*2654435761) mod2^32) mod20==0',**dict(split_counts)},
            'record_scope':{'usable_expected':len(records),'origins':'all SelfPlay/0','all_retained_rows_have_positive_target_weight':True,
                'forced_single_rows':'included: CE0, actual-outcome value trained','mulligans':'not neural records; source replay retained',
                'action_cap':'none: ALL legal rows retained, including >64','practice_share':0},
            'uniqueness':'exact game tasks and decoded (game,ply) checked across every source CNR; staged bytes unchanged',
            'staging':'byte-identical flat copies; no concatenation, re-encoding or target rewrite',
            'value_target':'actual expert final outcome z, mover perspective; q_weight0 mandatory',
            'errors':0,'unfinished':0,'missing_games':0,'verify_failed':0,'knowledge_failures':0,
            'deck_mutations':False,'deck_search':False,'promotion':False,'automatic_long_run':False}
        atomic(out/'run.json',manifest);atomic(out/'summary.json',manifest)
        return manifest
    except BaseException as exc:
        atomic(out/'FAILED.json',{'complete':False,'reason':str(exc)});raise

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--tasks',type=Path,required=True)
    p.add_argument('--manifest',type=Path,required=True);p.add_argument('--shard',type=Path,action='append',required=True)
    p.add_argument('--out',type=Path,default=R/'data/expert');a=p.parse_args()
    result=aggregate(a.tasks,a.manifest,a.shard,a.out);print(json.dumps({'complete':True,'games':result['games'],'records':result['records']}))
if __name__=='__main__':main()
