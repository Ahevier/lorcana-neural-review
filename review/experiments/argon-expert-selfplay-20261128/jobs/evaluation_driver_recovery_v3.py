#!/usr/bin/env python3
"""Finite metadata sequencer for only the nine root-approved R5 evaluations."""
import json,os,subprocess,sys,time
from pathlib import Path
from run_native import R,L,sha
from resource_budget import resource_snapshot
import development_eval as D
import fit_validation as V
from teacher_check import G8,ENC,ORIGINAL_V6,PROBE_BIN

C=L/'planner/runs/air-learning-chain-20261127'
MAP_SHA='1456d0eb4387bf0d77fea394f0c84b2545dd44144ca02b40003a7bec47eafb1c'
def load(p):return json.loads(Path(p).read_text())
def atomic(p,v):
    p.parent.mkdir(parents=True,exist_ok=True);t=p.with_name(p.name+'.tmp')
    t.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n');t.replace(p)
def alive(pid):
    if not pid:return False
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False
def validate(item,cases):
    out=Path(item['wrapper_output'])
    if (out/'FAILED.json').exists():raise RuntimeError('preserved evaluation failure: '+item['job'])
    ex=C/'service/jobs'/item['job']/'execution.json'
    if not ex.exists():return None
    e=load(ex)
    if not e.get('finished_epoch'):return None
    if e.get('outcome')!='complete' or e.get('returncode')!=0:raise RuntimeError('outer evaluation failed: '+item['job'])
    assert e['immutable_inputs'][item['request']['path']]==item['request']['sha256']
    if item['kind']=='development':
        result=D.read_score(out/'result.json',item['identity'],D.TASKS,D.MANIFEST)
        return dict(job=item['job'],kind=item['kind'],tag=item['tag'],complete=True,games=384,
                    result=dict(path=str(out/'result.json'),sha256=sha(out/'result.json')))
    cl,cd,cm=cases
    result=V.read_probe_group([out],item['identity'],cl,cd,D.R1/'inputs/development-cases.jsonl',cm,
        D.S.model_identity(G8,ENC),D.S.model_identity(ORIGINAL_V6,ENC),R,PROBE_BIN)
    return dict(job=item['job'],kind=item['kind'],tag=item['tag'],complete=True,cases=179,
                result=dict(path=str(out/'result.json'),sha256=sha(out/'result.json')))
def main():
    output=R/'evaluation-driver-recovery-v3';output.mkdir(exist_ok=False)
    atomic(output/'START.json',dict(pid=os.getpid(),started_epoch=time.time(),map_sha256=MAP_SHA,
        scope='metadata only; nine approved frozen requests; no selection, fit or gate'))
    deadline=time.monotonic()+1800;done=[]
    mp=R/'inputs/evaluation-recovery-map.json';assert sha(mp)==MAP_SHA
    m=load(mp);assert len(m['commands'])==9
    cases=V.read_cases(D.R1/'inputs/development-cases.jsonl')
    try:
        while True:
            if (R/'STOP').exists():raise RuntimeError('R5 STOP requested')
            if time.monotonic()>deadline:raise RuntimeError('finite evaluation sequencer deadline')
            assert sha(mp)==MAP_SHA
            if len(done)<9:
                item=m['commands'][len(done)];valid=validate(item,cases)
                if valid is not None:
                    done.append(valid);atomic(output/'completed.json',dict(complete=len(done)==9,models=done))
                    print('validated '+item['job'],flush=True)
                    continue
            service=load(C/'service/status.json')
            try:
                snapshot=resource_snapshot()
            except ValueError as exc:
                prefix='resource declaration was not pinned at supervisor claim: '
                if not str(exc).startswith(prefix):raise
                raced=str(exc)[len(prefix):]
                e=load(C/'service/jobs'/raced/'execution.json')
                # The supervisor first publishes claim metadata, then hashes its
                # immutable inputs before starting the wrapper. Wait only for
                # that unfinished <=5sec interval. BudgetJob itself is unchanged.
                if not e.get('immutable_inputs') and not e.get('finished_epoch') and not e.get('started_epoch') and 0<=time.time()-e.get('claimed_epoch',0)<=5:
                    time.sleep(.2);continue
                raise
            complete=len(done)==9
            current=None if complete else m['commands'][len(done)]
            s=load(R/'status.json');s.update(observed_epoch=time.time(),stage='development-complete-awaiting-selection'if complete else'fixed-development-games'if current['kind']=='development'else'fixed-development-probes',
                active_job=service.get('job_id'),supervisor_alive=alive(service.get('pid')),owned_child_alive=alive(service.get('child_pid')),
                development_models_completed=sum(x['kind']=='development'for x in done),development_models_planned=4,
                development_games_completed=sum(x.get('games',0)for x in done),development_games_planned=1536,
                development_probes_completed=sum(x['kind']=='proof'for x in done),development_probes_planned=5,
                new_gameplay_games=sum(x.get('games',0)for x in done),resource_seconds=snapshot['total_seconds'],
                development_resource_seconds=snapshot['category_seconds']['development'],accepted_checkpoint='G8',deck_mutations=False,
                deck_search=False,promotion=False,automatic_long_run=False)
            atomic(R/'status.json',s)
            if complete:
                atomic(output/'COMPLETE.json',dict(complete=True,development_games=1536,proof_models=5,proof_cases_per_model=179,results=done,resource=snapshot));return
            job=current['job'];states=[x for x in ['pending','running','done','rejected']if(C/'service/queue'/x/(job+'.json')).exists()]
            if 'rejected'in states or'done'in states:raise RuntimeError('incomplete/rejected fixed evaluation: '+job)
            if not states and not service.get('job_id'):
                for field in ('command','request','resource'):
                    if field in current:assert sha(current[field]['path'])==current[field]['sha256']
                subprocess.run([sys.executable,str(R/'jobs/launch.py'),'--request',current['request']['path']],check=True)
                print('queued '+job,flush=True)
            time.sleep(2)
    except BaseException as e:
        atomic(output/'FAILED.json',dict(complete=False,reason=str(e),failed_epoch=time.time(),automatic_retry=False));raise

if __name__=='__main__':main()
