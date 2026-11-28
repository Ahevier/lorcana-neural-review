#!/usr/bin/env python3
"""Finite exact-map gate sequencing; no fitting, interim scoring or promotion."""
import importlib.util,json,os,subprocess,sys,time
from pathlib import Path
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-frozen-critic-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128';C=L/'planner/runs/air-learning-chain-20261127'
def module(name,path):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
G=module('r6_gate_runtime',R/'jobs/strength_eval.py');S=module('r6_gate_cells',C/'jobs/paired_pilot_effect_v2.py')
sys.path.insert(1,str(R5/'jobs'))
from resource_budget import resource_snapshot
sha,load,atomic=G.sha,G.load,G.atomic
MAP_SHA='041ebd7014636d4445733d8e353ccd9f2365c38e4a43038026ef4eebc9ca7117'
PHASE='gate'
def alive(pid):
    if not pid:return False
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False
def validate(packet,index,policy,base,full):
    folder=Path(packet['output']);ep=C/'service/jobs'/packet['job_id']/'execution.json'
    if(folder/'FAILED.json').exists() and not packet.get('metadata_recovery'):raise RuntimeError('native strength failure: '+packet['job_id'])
    if packet.get('metadata_recovery'):
        assert index==3 and packet['original_failed_job_id']=='r5-r6-gate-03'
        info=load(folder/'result.json')['metadata_recovery'];record=load(info['record']['path'])
        assert info['job_id']==packet['job_id'] and info['metadata_only'] is True and info['new_games']==0 and info['original_outer_passed'] is False
        assert sha(info['record']['path'])==info['record']['sha256'] and record['complete'] and record['valid'] and record['model_execution'] is False
        assert sha(folder/'FAILED.json')==info['original_failure']['sha256']
    if not ep.exists():return None
    e=load(ep)
    if not e.get('finished_epoch'):return None
    if e.get('outcome')!='complete'or e.get('returncode')!=0:raise RuntimeError('outer strength failure: '+packet['job_id'])
    assert e['immutable_inputs'][packet['request']['path']]==packet['request']['sha256']
    m=load(folder/'result.json');assert m['complete'] and m['games']==336 and m['phase']==PHASE and m['shard']==index and m['shards']==12 and m['candidate']==policy and m['baseline']==base and m['critic_mode']=='originalG8' and m['selection_sha256']==sha(R/'analysis/selected-candidate.json')
    tasks=G.rows(folder/'tasks.jsonl');expected=[t for t in full if(t['pair']-G.PHASES[PHASE][0])%12==index];assert tasks==expected
    lookup,_=S.validate_tasks(tasks,336,require_twelve=False);native=folder/'native';run=load(native/'run.json')
    audited=G.validate_native(S,run,folder/'tasks.jsonl',336,policy,base,native);assert m['knowledge_validation']==audited['knowledge_validation']
    cells=S.read_eval(native,lookup,run,336);assert len(cells)==336
    return dict(shard=index,completed_games=336,planned_games=336,complete=True,validated=True,result=dict(path=str(folder/'result.json'),sha256=sha(folder/'result.json')))
def partial(packet,index):
    keys=set();folder=Path(packet['output'])/'native'
    for p in folder.glob('eval-*.jsonl'):
        with p.open()as f:
            for line in f:
                try:v=json.loads(line)
                except json.JSONDecodeError:continue
                if v.get('status')in('completed','draw'):keys.add((v.get('task_game'),v.get('a_seat')))
    return dict(shard=index,completed_games=min(336,len(keys)),planned_games=336,complete=False,validated=False)
def snapshot():
    try:return resource_snapshot(root=R5)
    except ValueError as exc:
        prefix='resource declaration was not pinned at supervisor claim: '
        if not str(exc).startswith(prefix):raise
        e=load(C/'service/jobs'/str(exc)[len(prefix):]/'execution.json')
        if not e.get('immutable_inputs')and not e.get('started_epoch')and not e.get('finished_epoch')and 0<=time.time()-e.get('claimed_epoch',0)<=5:return None
        raise
def queue(p):
    for k in('request','resource'):assert sha(p[k]['path'])==p[k]['sha256']
    subprocess.run([sys.executable,str(R5/'jobs/launch.py'),'--request',p['request']['path']],check=True)
def main():
    out=R/'gate-driver-recovery';out.mkdir(exist_ok=False);atomic(out/'START.json',dict(pid=os.getpid(),started_epoch=time.time(),map_sha256=MAP_SHA,scope='one exact4032-game gate and final metadata score; no confirmation/learning/promotion'))
    mp=R/'inputs/gate-resume-controller-map.json';assert sha(mp)==MAP_SHA;m=load(mp);assert len(m['packets'])==12
    policy,selection_sha=G.selected_identity(Path(m['selected_candidate']['net_file']),S);base=S.model_identity(G.G8,G.ENC);full=G.phase_tasks(PHASE)
    done=[];deadline=time.monotonic()+1800;score_packet=None
    try:
        while True:
            if(R/'STOP').exists()or(R5/'STOP').exists():raise RuntimeError('STOP requested')
            if time.monotonic()>deadline:raise RuntimeError('finite gate-controller deadline')
            assert sha(mp)==MAP_SHA and sha(R/'analysis/selected-candidate.json')==selection_sha
            if len(done)<12:
                checked=validate(m['packets'][len(done)],len(done),policy,base,full)
                if checked is not None:done.append(checked);atomic(out/'validated-shards.json',dict(shards=done));print('validated shard '+str(len(done)),flush=True);continue
            ss=load(C/'service/status.json');budget=snapshot()
            if budget is None:time.sleep(.2);continue
            rows=list(done)
            if len(done)<12:rows.append(partial(m['packets'][len(done)],len(done)))
            status=load(R/'status.json');status.update(current_failure=None,metadata_recovered_shards=[3],observed_epoch=time.time(),stage='fresh-gate-scoring'if len(done)==12 else'fresh-gate',active_job=ss.get('job_id'),supervisor_alive=alive(ss.get('pid')),owned_child_alive=alive(ss.get('child_pid')),gate_shards=rows,gate_games_completed=sum(x['completed_games']for x in rows),gate_games_planned=4032,new_gameplay_games=1536+sum(x['completed_games']for x in rows),resource_seconds=budget['total_seconds'],gate_resource_seconds=budget['category_seconds']['gate'],remaining_gate_seconds=budget['remaining_category_seconds']['gate'],accepted_checkpoint='G8',strength_qualified=False,deck_mutations=False,promotion=False)
            atomic(R/'status.json',status)
            if len(done)==12:
                if score_packet is None:
                    score_map=R/'inputs/gate-score-command-map-v2.json'
                    subprocess.run([sys.executable,str(R/'jobs/prepare_gate_remaining.py'),'--stage','score','--out',str(score_map)],check=True)
                    score_packet=load(score_map)['packets'][0];queue(score_packet);print('queued final score',flush=True)
                ep=C/'service/jobs'/score_packet['job_id']/'execution.json'
                if ep.exists():
                    e=load(ep)
                    if e.get('finished_epoch'):
                        if e.get('outcome')!='complete'or e.get('returncode')!=0:raise RuntimeError('final strength score failed')
                        p=R/'analysis'/f'{PHASE}-score.json';v=load(p)
                        assert v['complete'] and v['valid'] and v['games']==4032 and v['deal_clusters']==1008 and v['candidate']==policy and v['critic_mode']=='originalG8'
                        atomic(out/'COMPLETE.json',dict(complete=True,score=dict(path=str(p),sha256=sha(p)),confirmation_launched=False,promotion=False));return
            else:
                p=m['packets'][len(done)];states=[x for x in['pending','running','done','rejected']if(C/'service/queue'/x/(p['job_id']+'.json')).exists()]
                if'rejected'in states:raise RuntimeError('gate request rejected')
                if'done'in states:time.sleep(.2);continue
                if not states and not ss.get('job_id'):queue(p);print('queued '+p['job_id'],flush=True)
            time.sleep(2)
    except BaseException as e:atomic(out/'FAILED.json',dict(complete=False,reason=str(e),failed_epoch=time.time(),automatic_retry=False));raise
if __name__=='__main__':main()
