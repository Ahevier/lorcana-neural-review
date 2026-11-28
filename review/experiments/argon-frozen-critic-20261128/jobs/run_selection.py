#!/usr/bin/env python3
"""Bounded metadata-only invocation of the fixed R6 follow-up selector."""
import argparse,json,sys
from pathlib import Path
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/argon-frozen-critic-20261128'
R5=L/'planner/runs/argon-expert-selfplay-20261128'
sys.path.insert(1,str(R5/'jobs'))
from run_native import sha,atomic
from resource_budget import BudgetJob

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--command',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    value=json.loads(a.command.read_text());argv=value['argv']
    if value.get('format')!='lorcana-frozen-critic-selection-command/1':raise ValueError('fixed metadata selection required')
    if argv[:2]!=[sys.executable,str(R/'jobs/select_games_candidate.py')]:raise ValueError('only frozen selector may run')
    if any(value.get(k)is not False for k in ['deck_mutations','deck_search','promote','automatic_long_run']):raise ValueError('selection side effect')
    target=R/'analysis/selected-candidate.json'
    if argv.count('--out')!=1 or Path(argv[argv.index('--out')+1])!=target or target.exists():raise ValueError('immutable new selection output required')
    def verify():
        for path,h in value['input_hashes'].items():
            if sha(path)!=h:raise ValueError('selection artifact changed: '+path)
    verify();a.out.mkdir(exist_ok=False);job=BudgetJob(a.out,120,category='preparation',root=R5)
    try:
        job.check();job.run(argv,'selector');verify()
        result=json.loads(target.read_text())
        if not result.get('complete')or not result.get('valid')or result.get('status')not in('selected','no_candidate'):raise ValueError('incomplete fixed selection')
        atomic(a.out/'result.json',dict(format='lorcana-frozen-critic-selection-wrapper/1',complete=True,
            command=dict(path=str(a.command.resolve()),sha256=sha(a.command)),selection=dict(path=str(target),sha256=sha(target)),
            status=result['status'],selected_passes=result['selected_passes'],gameplay_strength_claim=False,
            deck_mutations=False,promotion=False,automatic_long_run=False))
        job.check()
    except BaseException as e:
        atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),promotion=False));raise
    finally:job.close()

if __name__=='__main__':main()
