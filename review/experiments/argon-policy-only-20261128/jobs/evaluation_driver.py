#!/usr/bin/env python3
"""Finite metadata controller for exactly the approved R7 evaluation and selection."""
from pathlib import Path
import json,subprocess,time,os,hashlib,importlib.util
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-policy-only-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128';R6=L/'planner/runs/argon-frozen-critic-20261128';C=L/'planner/runs/air-learning-chain-20261127/service';PYTHON='/Users/alexhevier/.local/share/lorcana-python/3.13.3/bin/python3.13'
def load(p):return json.loads(Path(p).read_text())
def sha(p):return hashlib.file_digest(Path(p).open('rb'),'sha256').hexdigest()
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,indent=2,sort_keys=True)+chr(10))
def alive(pid):
 try:os.kill(pid,0);return True
 except ProcessLookupError:return False

def status(stage,job):
 s=load(R/'status.json');e=load(C/'jobs'/job/'execution.json') if job and (C/'jobs'/job/'execution.json').exists() else {}
 rows=sum(sum(1 for _ in p.open()) for p in (R/'outputs/development-001/native').glob('eval-*.jsonl'))
 s.update(observed_epoch=time.time(),stage=stage,active_job=job,supervisor_alive=alive(20101),owned_child_alive=bool(e.get('child_pid')) and alive(e['child_pid']),fit_status='complete; finite2130updates',weights_updated=2130,new_gameplay_games=rows,development_games_completed=rows,development_games_planned=384,accepted_checkpoint='G8')
 save(R/'status.json',s)
def queue(request):
 subprocess.run([PYTHON,str(R5/'jobs/launch.py'),'--request',str(request)],check=True)
def wait(job,folder):
 for _ in range(240):
  if (R/'STOP').exists():raise RuntimeError('R7 STOP')
  status('development' if 'development' in job else 'probe' if 'probe' in job else 'selecting',job)
  p=C/'jobs'/job/'execution.json'
  if p.exists():
   v=load(p)
   if v.get('finished_epoch') is not None:
    if v.get('outcome')!='complete' or v.get('returncode')!=0:raise RuntimeError('outer job failed: '+job)
    result=load(folder/'result.json')
    if result.get('complete') is not True or (folder/'FAILED.json').exists():raise RuntimeError('incomplete wrapper '+job)
    return result
  time.sleep(1)
 raise RuntimeError('finite metadata controller timeout '+job)
try:
 wait('r7-005-development',R/'outputs/development-001')
 queue(R/'prepared-requests/r7-006-candidate-probe/request.json');wait('r7-006-candidate-probe',R/'outputs/candidate-probe-001-check')
 folder=R/'prepared-requests/r7-007-selection';folder.mkdir(parents=True,exist_ok=False);resource=folder/'resource.json'
 save(resource,dict(format='lorcana-r7-resource-job/1',job_id='r7-007-selection',category='preparation',max_seconds=60,global_cap_seconds=10800))
 fit=load(R/'prepared-requests/r7-003-policy-only-fit/command.json');probe=load(R/'prepared-requests/r7-006-candidate-probe/command.json')
 pins=set(fit['input_hashes'])|set(fit['provenance_hashes'])|set(probe['input_hashes'])|{str(R/'jobs/run_selection.py'),str(resource),str(R/'outputs/fit-001-check/result.json'),str(R/'outputs/development-001/result.json'),str(R/'outputs/candidate-probe-001-check/result.json')}
 dev=load(R/'outputs/development-001/result.json');pins.update(x['path'] for x in dev['source_files'])
 g8=load(R6/'analysis/selected-candidate.json')['controls']['original_g8']['probes'][0]
 for x in g8.values():
  if isinstance(x,dict) and isinstance(x.get('path'),str):
   if sha(x['path'])!=x['sha256']:raise RuntimeError('cached originalG8 probe evidence changed')
   pins.add(x['path'])
 gc=load(g8['command']['path']);pins.update(gc['input_hashes'])
 for folder2 in [R/'outputs/candidate-probe-001',R/'outputs/candidate-probe-001-check',R6/'outputs/proof-g8',R6/'outputs/proof-g8-check']:
  pins.update(str(x) for x in folder2.iterdir() if x.is_file())
 request=folder/'request.json';save(request,dict(id='r7-007-selection',kind='read_only',argv=[PYTHON,str(R/'jobs/run_selection.py')],cwd=str(R/'jobs'),timeout_seconds=60,source_manifest=str(R5/'inputs/source-manifest.json'),immutable_paths=sorted(pins),deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False))
 queue(request);result=wait('r7-007-selection',R/'outputs/selection-check-001');status('selected-awaiting-root-review' if result['status']=='selected' else 'no-candidate',None)
 save(R/'outputs/evaluation-driver-result.json',dict(complete=True,selection_status=result['status'],new_phases=0,promotion=False));print(json.dumps(result),flush=True)
except BaseException as exc:
 save(R/'outputs/evaluation-driver-FAILED.json',dict(complete=False,reason=str(exc)));status('evaluation-failed',None);raise
