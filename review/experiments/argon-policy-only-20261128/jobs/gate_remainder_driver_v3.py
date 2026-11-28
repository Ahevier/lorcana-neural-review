#!/usr/bin/env python3
"""Finite, time-condition-only continuation of the root-approved R7 gate."""
from pathlib import Path
import json,hashlib,subprocess,time,os
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-policy-only-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128';C=L/'planner/runs/air-learning-chain-20261127/service';PYTHON='/Users/alexhevier/.local/share/lorcana-python/3.13.3/bin/python3.13'
def load(p):return json.loads(Path(p).read_text())
def sha(p):return hashlib.file_digest(Path(p).open('rb'),'sha256').hexdigest()
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,indent=2,sort_keys=True)+chr(10))
def alive(pid):
 try:os.kill(pid,0);return True
 except ProcessLookupError:return False
selection=load(R/'analysis/selected-candidate.json');selection_sha=sha(R/'analysis/selected-candidate.json')
assert selection_sha=='b50a265d02e1916d901d2a555163c8be6e40f4e669bdfa46e9dced6f863bbc6c'
helper=R/'jobs/prepare_gate_remaining.py';assert sha(helper)=='05d662138ed2b162959fe7a4a1e8d827720485ee4661be4f8d64e132d270a814'
last_status_epoch=0;last_status_job=None
def status(job,stage='fresh-gate'):
 global last_status_epoch,last_status_job
 if time.time()-last_status_epoch<10 and job==last_status_job:return
 last_status_epoch=time.time();last_status_job=job
 shards=[]
 for i in range(12):
  folder=R/'outputs'/('gate-%02d'%i);result=load(folder/'result.json') if (folder/'result.json').exists() else {};n=0
  if result.get('complete') is True:n=result['games']
  else:
   for p in (folder/'native').glob('eval-*.jsonl'):
    with p.open('rb') as stream:
     for chunk in iter(lambda:stream.read(1048576),b''):n+=chunk.count(b'\n')
  shards.append(dict(shard=i,completed_games=n,planned_games=336,complete=result.get('complete') is True))
 e=load(C/'jobs'/job/'execution.json') if job and (C/'jobs'/job/'execution.json').exists() else {};s=load(R/'status.json');total=sum(x['completed_games'] for x in shards)
 s.update(observed_epoch=time.time(),stage=stage,active_job=job,supervisor_alive=alive(20101),owned_child_alive=bool(e.get('child_pid')) and alive(e['child_pid']),gate_shards=shards,gate_shards_planned=12,gate_shards_completed=sum(x['complete'] for x in shards),gate_games_completed=total,gate_games_planned=4032,new_gameplay_games=384+total,accepted_checkpoint='G8',deck_mutations=False,promotion=False)
 save(R/'status.json',s)
def run_packet(packet,score=False):
 job=packet['job_id'];req=Path(packet['request']['path']);assert sha(req)==packet['request']['sha256']
 if not any((C/'queue'/s/(job+'.json')).exists() for s in ['pending','running','done','rejected']):subprocess.run([PYTHON,str(R5/'jobs/launch.py'),'--request',str(req)],check=True)
 for _ in range(90):
  if (R/'STOP').exists():raise RuntimeError('R7 STOP')
  status(job,'scoring-full-gate' if score else 'fresh-gate');p=C/'jobs'/job/'execution.json';v=load(p) if p.exists() else {}
  if v.get('finished_epoch') is not None:
   if v.get('outcome')!='complete' or v.get('returncode')!=0:raise RuntimeError('outer gate failed '+job)
   result=load(Path(packet['output'])/'result.json')
   assert result.get('complete') is True and result.get('candidate')==selection['candidate'] and result.get('selection_sha256')==selection_sha and result.get('phase')=='gate',job
   if not score:
    assert result.get('games')==336 and result.get('critic_mode')=='originalG8',job
    assert result.get('knowledge_validation',{}).get('complete') is True and result['knowledge_validation'].get('knowledge_failures')==0 and result['knowledge_validation'].get('replay_failures')==0,job
   print(json.dumps(dict(job_id=job,complete=True,games=result.get('games'))),flush=True);return result
  time.sleep(2)
 raise RuntimeError('finite remainder wait exhausted '+job)
try:
 # The unchanged preparer below independently validates all three original outer jobs/native audits.
 mapfile=R/'inputs/gate-remaining-map-v2.json'
 if not mapfile.exists():subprocess.run([PYTHON,str(helper),'--stage','shards','--out',str(mapfile)],check=True)
 assert sha(mapfile)=='f006a5d6993e2032dd97ecc39dbb1ac4f2516821418532f61f2161ee77d902a8'
 mapping=load(mapfile);assert mapping['timing_condition_satisfied'] is True and mapping['actual_gate_remaining']>=1155 and mapping['actual_global_remaining']>=1155 and len(mapping['packets'])==9
 print(json.dumps(dict(remaining_map_sha256=sha(mapfile),actual_gate_remaining=mapping['actual_gate_remaining'],actual_global_remaining=mapping['actual_global_remaining'],future_declared_seconds=1155)),flush=True)
 for packet in mapping['packets']:run_packet(packet)
 scoremap=R/'inputs/gate-score-map-v2.json';subprocess.run([PYTHON,str(helper),'--stage','score','--out',str(scoremap)],check=True)
 sm=load(scoremap);assert len(sm['packets'])==1
 run_packet(sm['packets'][0],score=True)
 verdict=load(R/'analysis/gate-score.json');assert verdict.get('complete') is True and verdict.get('valid') is True and verdict.get('games')==4032
 status(None,'gate-passed-awaiting-root-review' if verdict['passed'] else 'gate-failed')
 save(R/'outputs/gate-remainder-driver-result.json',dict(complete=True,games=4032,passed=verdict['passed'],confirmation_started=False,promotion=False));print(json.dumps({k:verdict.get(k) for k in ['complete','valid','games','score','lower95','upper95','one_sided95_lower','passed','errors','unfinished','missing','replay_failures','knowledge_failures']}),flush=True)
except BaseException as exc:
 save(R/'outputs/gate-remainder-driver-FAILED.json',dict(complete=False,reason=str(exc)));status(None,'gate-failed-operationally');raise
