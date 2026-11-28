#!/usr/bin/env python3
"""Prepare the fixed one-development/one-probe map; never queue or run it."""
from pathlib import Path
import importlib.util,json,hashlib
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-no-weight-decay-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128';R1=L/'planner/runs/argon-repair-20261128'
PYTHON='/Users/alexhevier/.local/share/lorcana-python/3.13.3/bin/python3.13'
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def write(path,v):
 path.parent.mkdir(parents=True,exist_ok=True)
 if path.exists():raise FileExistsError(path)
 path.write_text(json.dumps(v,indent=2,sort_keys=True)+chr(10))
def artifact(path):
 path=Path(path).resolve();return dict(path=str(path),sha256=hashlib.file_digest(path.open('rb'),'sha256').hexdigest())
F=module('r8_prepare_evaluation_fit',R/'jobs/fit_expert.py');P=module('r8_prepare_evaluation_probe',R/'jobs/frozen_probe.py');B=module('r8_prepare_evaluation_budget',R/'jobs/resource_budget.py')
fitpath=R/'outputs/fit-001-check/result.json';fit=F.read_fit(fitpath);fitcmd=F.load(fit['evidence']['command']['path']);rows=[]
common=set(fitcmd['input_hashes'])|set(fitcmd['provenance_hashes'])|{str(fitpath),str(Path(__file__).resolve()),PYTHON}
def refs(value):
 if isinstance(value,dict):
  if isinstance(value.get('path'),str) and Path(value['path']).is_absolute() and isinstance(value.get('sha256'),str):
   if artifact(value['path'])['sha256']!=value['sha256']:raise ValueError('evidence changed: '+value['path'])
   common.add(value['path'])
  for x in value.values():refs(x)
 elif isinstance(value,list):
  for x in value:refs(x)
refs(fit['evidence'])
for job,seconds,stage in [('r8-003-development',180,'development'),('r8-004-candidate-probe',10,'probe')]:
 folder=R/'prepared-requests'/job;resource=folder/'resource.json';request=folder/'request.json'
 write(resource,dict(format='lorcana-r8-resource-job/1',job_id=job,category='development',max_seconds=seconds,global_cap_seconds=10800))
 pins=set(common)|{str(resource)}
 if stage=='development':
  out=R/'outputs/development-001';argv=[PYTHON,str(R/'jobs/development_eval.py'),'eval','--fit-result',str(fitpath),'--out',str(out)]
  command=None
 else:
  command=folder/'command.json';out=R/'outputs/candidate-probe-001-check'
  native=R/'outputs/candidate-probe-001'
  pc=P.prepare_command(fitpath,command,native,resource,job);pins.update(pc['input_hashes']);pins.add(str(command))
  argv=[PYTHON,str(R/'jobs/frozen_probe.py'),'eval','--command',str(command),'--out',str(out)]
 req=dict(id=job,kind='evaluation',argv=argv,cwd=str(R/'jobs'),timeout_seconds=seconds,source_manifest=str(R5/'inputs/source-manifest.json'),immutable_paths=sorted(pins),deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
 write(request,req);row=dict(job_id=job,stage=stage,request=artifact(request),resource=artifact(resource),out=str(out),argv=argv,outer_pins=len(pins))
 if command:row['command']=artifact(command)
 rows.append(row)
snapshot=B.resource_snapshot();value=dict(format='lorcana-r8-fixed-evaluation-map/1',complete=True,fit_result=artifact(fitpath),identity=fit['identity'],jobs=rows,development_games=384,cases=179,new_control_games=0,critic='originalG8',mulligan='originalG8',sims=64,total_development_declaration_seconds=190,remaining_development_seconds=snapshot['remaining_category_seconds']['development'],remaining_global_seconds=snapshot['remaining_global_seconds'],queued=False,promotion=False)
write(R/'inputs/evaluation-command-map.json',value);print(json.dumps(dict(map=artifact(R/'inputs/evaluation-command-map.json'),jobs=[dict(job_id=x['job_id'],request=x['request'],resource=x['resource']) for x in rows],remaining_global_seconds=value['remaining_global_seconds'],remaining_development_seconds=value['remaining_development_seconds']),indent=2))
