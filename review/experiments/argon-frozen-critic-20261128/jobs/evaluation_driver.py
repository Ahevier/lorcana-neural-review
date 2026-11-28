#!/usr/bin/env python3
"""Metadata-only sequencing of the nine exact root-approved R6 requests."""
import importlib.util,json,os,subprocess,sys,time
from pathlib import Path
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-frozen-critic-20261128'
R5=L/'planner/runs/argon-expert-selfplay-20261128';C=L/'planner/runs/air-learning-chain-20261127'
s=importlib.util.spec_from_file_location('r6_driver_dev',R/'jobs/development_eval.py');D=importlib.util.module_from_spec(s);s.loader.exec_module(D)
F=D.F;sha,load,atomic=D.sha,D.load,D.atomic
MAP_SHA='3d2903d802c83a61624ece403e4397e4a3611a571d1ae218d619048c0fe75f7a'
def alive(pid):
    if not pid:return False
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False
def check(item,cases):
    out=Path(item['wrapper_output']);ep=C/'service/jobs'/item['job']/'execution.json'
    if(out/'FAILED.json').exists():raise RuntimeError('preserved evaluation failure: '+item['job'])
    if not ep.exists():return None
    e=load(ep)
    if not e.get('finished_epoch'):return None
    if e.get('outcome')!='complete'or e.get('returncode')!=0:raise RuntimeError('outer evaluation failure: '+item['job'])
    assert e['immutable_inputs'][item['request']['path']]==item['request']['sha256']
    if item['kind']=='development':
        v=D.read_score(out/'result.json',item['identity'],D.TASKS,D.MANIFEST)
        return dict(job=item['job'],kind='development',tag=item['tag'],complete=True,games=384,result=F.artifact(out/'result.json'))
    v=F.read_probe_group([out],item['identity'],cases[0],cases[1],F.CASE_PATH,cases[2],F.model_identity(D.G8,D.ENC),F.model_identity(D.D5.ORIGINAL_V6,D.ENC),R,F.PROBE_BINARY)
    return dict(job=item['job'],kind='proof',tag=item['tag'],complete=True,cases=179,result=F.artifact(out/'result.json'))
def snapshot():
    try:return D.resource_snapshot(root=R5)
    except ValueError as exc:
        prefix='resource declaration was not pinned at supervisor claim: '
        if not str(exc).startswith(prefix):raise
        e=load(C/'service/jobs'/str(exc)[len(prefix):]/'execution.json')
        if not e.get('immutable_inputs')and not e.get('started_epoch')and not e.get('finished_epoch')and 0<=time.time()-e.get('claimed_epoch',0)<=5:return None
        raise
def main():
    out=R/'evaluation-driver';out.mkdir(exist_ok=False);atomic(out/'START.json',dict(pid=os.getpid(),started_epoch=time.time(),map_sha256=MAP_SHA,scope='nine frozen evaluation requests only; no fitting/selection/gates'))
    mp=R/'inputs/evaluation-command-map.json';assert sha(mp)==MAP_SHA;m=load(mp);assert len(m['commands'])==9
    cases=F.read_cases(F.CASE_PATH);done=[];deadline=time.monotonic()+1200
    try:
        while True:
            if(R/'STOP').exists()or(R5/'STOP').exists():raise RuntimeError('STOP requested')
            if time.monotonic()>deadline:raise RuntimeError('finite metadata-controller deadline')
            assert sha(mp)==MAP_SHA
            if len(done)<9:
                item=m['commands'][len(done)];v=check(item,cases)
                if v is not None:done.append(v);atomic(out/'completed.json',dict(complete=len(done)==9,results=done));print('validated '+item['job'],flush=True);continue
            service=load(C/'service/status.json');budget=snapshot()
            if budget is None:time.sleep(.2);continue
            complete=len(done)==9;current=None if complete else m['commands'][len(done)]
            status=dict(format='lorcana-frozen-critic-status/1',observed_epoch=time.time(),stage='development-complete-awaiting-selection'if complete else'frozen-G8-critic-development'if current['kind']=='development'else'frozen-G8-critic-probes',active_job=service.get('job_id'),supervisor_alive=alive(service.get('pid')),owned_child_alive=alive(service.get('child_pid')),development_models_completed=sum(x['kind']=='development'for x in done),development_models_planned=4,development_games_completed=sum(x.get('games',0)for x in done),development_games_planned=1536,development_probes_completed=sum(x['kind']=='proof'for x in done),development_probes_planned=5,resource_seconds=budget['total_seconds'],development_resource_seconds=budget['category_seconds']['development'],remaining_development_seconds=budget['remaining_category_seconds']['development'],critic='originalG8',openers='originalG8',training_updates=0,weights_updated=0,accepted_checkpoint='G8',deck_mutations=False,deck_search=False,promotion=False,automatic_long_run=False)
            atomic(R/'status.json',status)
            if complete:atomic(out/'COMPLETE.json',dict(complete=True,development_games=1536,proof_models=5,proof_cases_per_model=179,results=done,resource=budget));return
            job=current['job'];states=[x for x in ['pending','running','done','rejected']if(C/'service/queue'/x/(job+'.json')).exists()]
            if'rejected'in states:raise RuntimeError('rejected fixed request: '+job)
            # A queue transition may precede final execution.json publication.
            # Never retry it; wait for the authoritative outer record above.
            if'done'in states:time.sleep(.2);continue
            if not states and not service.get('job_id'):
                for field in ['command','request','resource']:
                    if field in current:assert sha(current[field]['path'])==current[field]['sha256']
                subprocess.run([sys.executable,str(R5/'jobs/launch.py'),'--request',current['request']['path']],check=True);print('queued '+job,flush=True)
            time.sleep(2)
    except BaseException as e:atomic(out/'FAILED.json',dict(complete=False,reason=str(e),failed_epoch=time.time(),automatic_retry=False));raise
if __name__=='__main__':main()
