#!/usr/bin/env python3
"""Finite metadata sequencer for only the 24 root-authorized frozen shards."""
import hashlib,json,os,subprocess,sys,time
from pathlib import Path
from resource_budget import resource_snapshot
from run_native import R,L,sha
C=L/'planner/runs/air-learning-chain-20261127'
MAP_SHA='607f67d95f7a66709c9b25bbeecf7e1a884824f70129ad204d03f1f12190dc84'

def read(p):return json.loads(Path(p).read_text())
def atomic(p,v):
    p.parent.mkdir(parents=True,exist_ok=True);temp=p.with_name(p.name+'.tmp');temp.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n');temp.replace(p)
def alive(pid):
    if not pid:return False
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False

def validated(item):
    native=Path(item['native_output']);wrapper=Path(item['wrapper_output'])
    if (wrapper/'FAILED.json').exists():raise RuntimeError('native collection failed: '+item['job'])
    if not (wrapper/'result.json').exists():return None
    w=read(wrapper/'result.json');run=read(native/'run.json');s=read(native/'summary.json')
    assert w['complete'] and w['command_sha256']==item['command']['sha256'] and w['binary_sha256']=='dbcb7051529ff6c4050ec7eda126ffb99037a849cbf8a4bb5878c0d537ac33eb'
    assert run['complete'] and s['complete'] and s['valid'] and s['games']==s['expected_games']==s['completed']==s['verified_games']==32
    assert all(s[k]==0 for k in ['errors','unfinished','missing_games','verify_failed','knowledge_failures'])
    assert run['command']==read(item['command']['path'])['argv'] and run['tasks_sha256']=='b008dae2ab20b96c793652d50fc39fab77751a78416e6252f8d9411fa27b5d00'
    assert run['teacher']['bin_sha256']=='c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab' and run['reference_v6']['bin_sha256']=='d4f76987e6f13de6ce367c686d170a34db01aaf6488036d41773ae53aedb0dc1'
    assert run['shard_index']==item['shard'] and run['shards']==24 and run['record_files']==s['record_files'] and run['game_files']==s['game_files']
    ids=[]
    for f in s['record_files']+s['game_files']:assert sha(f['path'])==f['sha256']
    for f in s['game_files']:
        for line in Path(f['path']).read_text().splitlines():
            g=json.loads(line);assert g['verified'] and g['recorded'] and g['status']in('completed','draw');ids.append(g['game'])
    assert len(ids)==len(set(ids))==32 and set(ids)==set(item['game_ids'])
    return dict(shard=item['shard'],games=32,records=s['decisions'],native_wall_seconds=s['wall_seconds'],complete=True,valid=True,summary=dict(path=str(native/'summary.json'),sha256=sha(native/'summary.json')))

def main():
    output=R/'driver';output.mkdir(exist_ok=False);atomic(output/'START.json',dict(started_epoch=time.time(),pid=os.getpid(),scope='metadata only; original24 prepared collector requests, never fit/evaluate',command_map_sha256=MAP_SHA))
    deadline=time.monotonic()+4800
    try:
        mpath=R/'inputs/production-command-map.json';assert sha(mpath)==MAP_SHA;m=read(mpath);assert len(m['commands'])==24
        while True:
            if (R/'STOP').exists():raise RuntimeError('R5 STOP requested')
            if time.monotonic()>deadline:raise RuntimeError('finite metadata driver deadline reached')
            assert sha(mpath)==MAP_SHA
            service=read(C/'service/status.json');snapshot=resource_snapshot();done=[]
            for item in m['commands']:
                v=validated(item)
                if v is None:break
                done.append(v)
            complete=len(done)==24
            status=dict(format='lorcana-expert-selfplay-status/1',observed_epoch=time.time(),stage='corpus-complete-awaiting-aggregate'if complete else'fixed-expert-collection',active_job=service.get('job_id'),supervisor_alive=alive(service.get('pid')),owned_child_alive=alive(service.get('child_pid')),production_collection_authorized=True,collection_games_completed=32*len(done),collection_games_planned=768,collection_records_completed=sum(x['records']for x in done),collection_shards_complete=len(done),collection_shards_planned=24,collection_shards=done,resource_seconds=snapshot['total_seconds'],collection_resource_seconds=snapshot['category_seconds']['collection'],training_updates=0,weights_updated=0,accepted_bot='G8',accepted_checkpoint='G8',strength_qualified=False,deck_mutations=False,deck_search=False,promotion=False,automatic_long_run=False)
            atomic(R/'status.json',status)
            if complete:
                atomic(output/'COMPLETE.json',dict(complete=True,games=768,records=status['collection_records_completed'],shards=done,resource=snapshot,training_updates=0));return
            item=m['commands'][len(done)];job=item['job']
            states=[state for state in ['pending','running','done','rejected']if (C/'service/queue'/state/(job+'.json')).exists()]
            if 'rejected'in states or 'done'in states:raise RuntimeError('incomplete/rejected original shard; no automatic retry: '+job)
            if not states and not service.get('job_id'):
                for field in ['command','request','resource']:
                    a=item[field];assert sha(a['path'])==a['sha256']
                subprocess.run([sys.executable,str(R/'jobs/launch.py'),'--request',item['request']['path']],check=True)
                print('queued '+job,flush=True)
            time.sleep(2)
    except BaseException as e:
        atomic(output/'FAILED.json',dict(complete=False,reason=str(e),failed_epoch=time.time(),automatic_retry=False));(R/'STOP').write_text('Collection sequencer stopped: '+str(e)+'\n');raise

if __name__=='__main__':main()
