#!/usr/bin/env python3
"""Queue one explicit repair request; never invent a next phase or promote."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/argon-full-policy-20261128'
R1=L/'planner/runs/argon-repair-20261128'
W=L/'worktrees/argon-full-policy-20261128'
CHAIN=L/'planner/runs/air-learning-chain-20261127'
SERVICE=CHAIN/'service'

def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def regulars(path):
    path=Path(path)
    if path.is_symlink():raise ValueError('symlink immutable input: '+str(path))
    if path.is_file():return [path.resolve()]
    if not path.is_dir():raise ValueError('missing immutable input: '+str(path))
    return sorted(p.resolve() for p in path.rglob('*') if p.is_file() and not p.is_symlink()
                  and not any(s in p.parts for s in ('__pycache__','.git','target')))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--request',type=Path,required=True);a=p.parse_args()
    request=json.loads(a.request.read_text());name=request.get('id','')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}',name):raise ValueError('invalid unique job id')
    if request.get('kind') not in ('read_only','evaluation','short_training'):raise ValueError('unsupported bounded job kind')
    if (R/'STOP').exists() or (R1/'STOP').exists() or (CHAIN/'STOP').exists() or (SERVICE/'STOP').exists():raise RuntimeError('STOP requested')
    for flag in ('deck_mutations','deck_search','promote','automatic_long_run'):
        if request.get(flag) is not False:raise ValueError(flag+' must explicitly be false')
    if any((SERVICE/'queue'/state/(name+'.json')).exists() for state in ('pending','running','done','rejected')):
        raise FileExistsError('job id already used: '+name)
    seconds=request.get('timeout_seconds',1800)
    if type(seconds) is not int or not 1<=seconds<=1800:raise ValueError('invalid hard job timeout')
    argv=request.get('argv')
    if not isinstance(argv,list) or not argv or not all(isinstance(x,str) and x for x in argv):raise ValueError('invalid argv')
    manifest=Path(request.get('source_manifest',str(R/'inputs/source-manifest.json' if (R/'inputs/source-manifest.json').exists() else R/'inputs/runtime-source-manifest.json'))).resolve()
    if manifest.parent!=(R/'inputs').resolve() or manifest.name not in ('source-manifest.json','runtime-source-manifest.json','source-manifest-assembly-v2.json','source-manifest-assembly-v2b.json'):raise ValueError('unapproved source manifest')
    paths={a.request.resolve(),Path(__file__).resolve(),R/'PLAN.md',manifest,CHAIN/'jobs/onpolicy_supervised_job.py'}
    for extra in request.get('immutable_paths',[]):paths.update(regulars(extra))
    for arg in argv:
        path=Path(arg)
        if path.is_absolute() and path.is_file():paths.update(regulars(path))
    # Source-manifest identity is explicitly verified when queuing. Its contents
    # remain individual immutable inputs for the outer supervisor, too.
    source=json.loads(manifest.read_text());source_root=Path(source.get('source_root',W)).resolve()
    for entry in source['files']:
        path=source_root/entry['file']
        if sha(path)!=entry['sha256']:raise ValueError('source changed before queueing: '+str(path))
        paths.add(path)
    job={k:request[k] for k in ('id','kind','argv')}
    job.update(cwd=str(Path(request.get('cwd',R/'jobs')).resolve()),timeout_seconds=seconds,
               deck_mutations=False,deck_search=False,promote=False)
    if request['kind']=='short_training':
        # Only an explicitly scoped request can create its matching permission.
        if request.get('training_authorization')!='Alex: fix verified training and encoding issues on the Air; bounded fit only; no long run or promotion':
            raise ValueError('missing scoped short-fit authorization')
        permission=R/'permissions'/(name+'.json');permission.parent.mkdir(exist_ok=True)
        if permission.exists():raise FileExistsError('permission id already used')
        permission.write_text(json.dumps({'format':'lorcana-bounded-training-permission/1','job_id':name,
                'approved':True,'deck_mutations':False,'automatic_long_run':False,
                'authorization':request['training_authorization'],'accepted_checkpoint_remains':'G8'},indent=2)+'\n')
        job['training_permission']=str(permission);paths.add(permission)
    job['immutable_inputs']={str(path):sha(path) for path in sorted(paths)}
    dest=SERVICE/'queue/pending'/(name+'.json');temp=dest.with_suffix('.tmp')
    temp.write_text(json.dumps(job,indent=2,sort_keys=True)+'\n');temp.replace(dest)
    print(json.dumps({'queued':name,'immutable_files':len(paths),'training':request['kind']=='short_training','promotion':False}),flush=True)

if __name__=='__main__':main()
