#!/usr/bin/env python3
"""Read local training progress without touching learners or live games."""
import argparse
import json
import os
from pathlib import Path
import time

ROOT=Path(__file__).resolve().parent


def read(path,default=None):
    try:return json.loads(path.read_text())
    except FileNotFoundError:return default


def status(folder=None):
    active=read(ROOT/'output/experiments/active-training.json',{})
    if folder is None and not active.get('output'):return {'status':'no_active_campaign'}
    folder=Path(folder or active.get('output',''))
    if not folder.is_dir():return {'status':'no_active_campaign'}
    run=read(folder/'run.json',{});phase=read(folder/'status.json',{})
    pid=phase.get('pid',run.get('pid',active.get('pid')));alive=False
    if pid:
        try:os.kill(pid,0);alive=True
        except ProcessLookupError:pass
        except PermissionError:alive=None
    if phase.get('phase') in {'stopped','failed'}:alive=False
    if 'arms' in phase:
        rows=phase['arms']
        for row in rows.values():
            row['heartbeat_age_seconds']=max(0,time.time()-row.get('updated_at_unix',phase.get('updated_at_unix',time.time())))
            worker_alive=False
            if row.get('pid') and phase.get('phase') not in {'stopped','failed'}:
                try:os.kill(row['pid'],0);worker_alive=True
                except ProcessLookupError:pass
                except PermissionError:worker_alive=None
            row['process_alive']=worker_alive
        deadline=phase.get('deadline_unix',run.get('deadline_unix',active.get('deadline_unix',0)))
        return {'experiment_type':'fixed_deck_curriculum','output':str(folder),
                'phase':phase.get('phase','starting'),'supervisor_alive':alive,'pid':pid,
                'deadline_unix':deadline,'seconds_remaining':max(0,deadline-time.time()),
                'tracks':rows,'training_concurrency':phase.get('training_concurrency'),
                'evaluation':phase.get('evaluation',{}),'curves_json':phase.get('curves_json'),
                'curves_html':phase.get('curves_html'),'automatic_strength_based_selection':False,
                'training_feedback':False,'paid_spend_usd':0,'stop_file':str(folder/'STOP')}
    names=['pps','voyager','neural','switch']
    if (folder/'neural_control').exists():names.insert(3,'neural_control')
    rows={track:read(folder/track/'progress.json',{}) for track in names}
    for track,row in rows.items():
        if not row:continue
        row['heartbeat_age_seconds']=max(0,time.time()-row.get('updated_at_unix',time.time()))
        code=phase.get('worker_exit_codes',{}).get(track)
        worker_alive=False
        if row.get('pid') and code is None:
            try:os.kill(row['pid'],0);worker_alive=True
            except ProcessLookupError:pass
            except PermissionError:worker_alive=None
        if row.get('status') in {'stopped','deadline_reached','error','source_changed'}:worker_alive=False
        row['process_alive']=worker_alive
    stages=[p.parent.name for p in (folder/'evaluations').glob('*/completion.json')] if (folder/'evaluations').exists() else []
    return {'output':str(folder),'phase':phase.get('phase','starting'),'supervisor_alive':alive,
            'pid':pid,'deadline_unix':run.get('deadline_unix',active.get('deadline_unix')),
            'seconds_remaining':max(0,run.get('deadline_unix',active.get('deadline_unix',0))-time.time()),
            'tracks':rows,'paid_spend_usd':0,'evaluation_complete':bool(stages) or (folder/'evaluation-completion.json').exists(),
            'evaluation_stages_completed':stages,
            'final_evaluation_complete':any(s.startswith('final') for s in stages) or (folder/'final-evaluation/evaluation-completion.json').exists(),
            'stop_file':str(folder/'STOP')}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path)
    parser.add_argument('--json',action='store_true');args=parser.parse_args();result=status(args.output)
    if args.json:print(json.dumps(result,indent=2));return
    print(f"Phase: {result.get('phase',result.get('status'))}; supervisor alive: {result.get('supervisor_alive',False)}")
    if 'tracks' not in result:return
    print(f"Remaining: {result['seconds_remaining']/3600:.2f} hours; paid spend: $0")
    for track,row in result['tracks'].items():
        age=time.time()-row.get('updated_at_unix',time.time())
        print(f"{track:8s} completed={row.get('completed',0):6d} updates={row.get('updates',0):6d} "
              f"unresolved={row.get('unresolved',0):4d} errors={row.get('errors',0):3d} "
              f"state={row.get('status','starting')} last_update={age:.0f}s ago")
    print('Results: '+result['output'])
    if result.get('curves_html'):print('Learning curves: '+result['curves_html'])


if __name__=='__main__':main()
