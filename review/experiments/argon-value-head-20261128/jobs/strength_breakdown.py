#!/usr/bin/env python3
"""Describe a completed validated strength block from existing rows only."""
import argparse,importlib.util,json,statistics
from collections import defaultdict
from pathlib import Path
from prepare_learning_command import R,L,sha,load

def stats(values):
    return dict(games=len(values),wins=values.count(1.0),draws=values.count(.5),losses=values.count(0.0),score=statistics.mean(values))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--phase',choices=['gate','confirmation'],required=True);a=p.parse_args()
    source=R/'analysis'/(a.phase+'-score.json');score=load(source)
    assert score['valid'] and score['complete'] and score['games']==4032
    sp=importlib.util.spec_from_file_location('strength_stats_source',L/'planner/runs/air-learning-chain-20261127/jobs/paired_pilot_effect_v2.py')
    S=importlib.util.module_from_spec(sp);sp.loader.exec_module(S)
    ink=defaultdict(list);starts=defaultdict(list);values=[];wall=0
    for i in range(12):
        folder=R/'outputs'/('{}-{:02}'.format(a.phase,i));native=folder/'native'
        tasks={r['game']:r for r in S.jsonl(folder/'tasks.jsonl')}
        cells=S.read_eval(native,tasks,load(native/'run.json'),336)
        for (_,_,seat),(v,row) in cells.items():
            task=tasks[row['task_game']];values.append(v)
            ink[task['deal']['ink_pairs'][seat]].append(v)
            starts['first' if row['starting_player']==seat else 'second'].append(v)
        wall+=load(native/'summary.json').get('wall_seconds',0)
    assert len(values)==4032 and abs(statistics.mean(values)-score['score'])<1e-12
    result=dict(complete=True,no_new_games=True,reporting_only=True,source_score=dict(path=str(source),sha256=sha(source)),overall=stats(values),by_ink_pair={k:stats(v) for k,v in sorted(ink.items())},by_start={k:stats(v) for k,v in starts.items()},native_wall_seconds=wall,games_per_hour=4032*3600/wall if wall else None,scope='fixed twelve supplied ink pairs; descriptive outcomes, not separate improvement/strategy hypothesis tests')
    out=R/'analysis'/(a.phase+'-breakdown.json');assert not out.exists();out.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    print(json.dumps(result,indent=2,sort_keys=True))

if __name__=='__main__':main()
