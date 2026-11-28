#!/usr/bin/env python3
"""Finite metadata sequencer for exactly the first three approved R7 gate jobs."""
from pathlib import Path
import json,hashlib,subprocess,time,os,importlib.util
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-policy-only-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128';C=L/'planner/runs/air-learning-chain-20261127/service';PYTHON='/Users/alexhevier/.local/share/lorcana-python/3.13.3/bin/python3.13'
def load(p):return json.loads(Path(p).read_text())
def sha(p):return hashlib.file_digest(Path(p).open('rb'),'sha256').hexdigest()
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,indent=2,sort_keys=True)+chr(10))
def alive(pid):
 try:os.kill(pid,0);return True
 except ProcessLookupError:return False
mapfile=R/'inputs/gate-command-map.json';assert sha(mapfile)=='6c32515118aad519453d40230a69ed9f2ce00556b4f32f2bbd81b76a44e63e24';mapping=load(mapfile);selection=load(R/'analysis/selected-candidate.json')
def status(job,stage='fresh-gate'):
 shards=[]
 for i in range(12):
  folder=R/'outputs'/('gate-%02d'%i);result=load(folder/'result.json') if (folder/'result.json').exists() else {}
  n=0
  for p in (folder/'native').glob('eval-*.jsonl'):
   for line in p.open():
    try:json.loads(line);n+=1
    except json.JSONDecodeError:pass
  shards.append(dict(shard=i,completed_games=n,planned_games=336,complete=result.get('complete') is True))
 e=load(C/'jobs'/job/'execution.json') if job and (C/'jobs'/job/'execution.json').exists() else {}
 s=load(R/'status.json');total=sum(x['completed_games'] for x in shards)
 s.update(observed_epoch=time.time(),stage=stage,active_job=job,supervisor_alive=alive(20101),owned_child_alive=bool(e.get('child_pid')) and alive(e['child_pid']),gate_shards=shards,gate_shards_planned=12,gate_shards_completed=sum(x['complete'] for x in shards),gate_games_completed=total,gate_games_planned=4032,new_gameplay_games=384+total,accepted_checkpoint='G8',deck_mutations=False)
 save(R/'status.json',s)
try:
 for packet in mapping['packets'][:3]:
  job=packet['job_id'];req=Path(packet['request']['path']);assert sha(req)==packet['request']['sha256']
  if not any((C/'queue'/s/(job+'.json')).exists() for s in ['pending','running','done','rejected']):subprocess.run([PYTHON,str(R5/'jobs/launch.py'),'--request',str(req)],check=True)
  for _ in range(90):
   if (R/'STOP').exists():raise RuntimeError('R7 STOP')
   status(job);p=C/'jobs'/job/'execution.json';v=load(p) if p.exists() else {}
   if v.get('finished_epoch') is not None:
    if v.get('outcome')!='complete' or v.get('returncode')!=0:raise RuntimeError('outer gate failed '+job)
    result=load(Path(packet['output'])/'result.json')
    assert result.get('complete') is True and result.get('games')==336 and result.get('candidate')==selection['candidate'] and result.get('selection_sha256')==mapping['selection']['sha256'] and result.get('phase')=='gate' and result.get('critic_mode')=='originalG8',job
    assert result.get('knowledge_validation',{}).get('complete') is True and result['knowledge_validation'].get('knowledge_failures')==0 and result['knowledge_validation'].get('replay_failures')==0,job
    print(json.dumps(dict(job_id=job,complete=True,games=336)),flush=True);break
   time.sleep(2)
  else:raise RuntimeError('finite first3 wait exhausted '+job)
 s=importlib.util.spec_from_file_location('r7_first3_actual_budget',R/'jobs/resource_budget.py');B=importlib.util.module_from_spec(s);s.loader.exec_module(B);budget=B.resource_snapshot();save(R/'analysis/resource-after-first3.json',budget);status(None,'gate-first3-complete-cap-transition')
 save(R/'outputs/gate-first3-driver-result.json',dict(complete=True,validated_shards=3,games=1008,remaining_gate_seconds=budget['remaining_category_seconds']['gate'],remaining_global_seconds=budget['remaining_global_seconds'],new_games_launched=0,promotion=False));print(json.dumps(dict(complete=True,remaining_gate_seconds=budget['remaining_category_seconds']['gate'],remaining_global_seconds=budget['remaining_global_seconds'])),flush=True)
except BaseException as exc:
 save(R/'outputs/gate-first3-driver-FAILED.json',dict(complete=False,reason=str(exc)));status(None,'gate-failed-operationally');raise
