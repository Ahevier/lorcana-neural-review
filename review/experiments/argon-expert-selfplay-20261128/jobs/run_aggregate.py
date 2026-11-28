#!/usr/bin/env python3
"""Validate/stage exactly the completed fixed768-game corpus; no fitting."""
import argparse,json
from pathlib import Path
from resource_budget import BudgetJob
from run_native import R,atomic,sha
import aggregate_expert as A

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False);job=BudgetJob(a.out,300,category='preparation')
    try:
        job.check();driver=json.loads((R/'driver/COMPLETE.json').read_text());assert driver['complete'] and driver['games']==768
        result=A.aggregate(R/'tasks/production/all.jsonl',R/'tasks/production/manifest.json',[R/'data/collection'/('shard-{:03}'.format(i))for i in range(24)],R/'data/expert')
        job.check();atomic(a.out/'result.json',dict(complete=True,aggregate=dict(path=str(R/'data/expert/run.json'),sha256=sha(R/'data/expert/run.json')),summary=dict(path=str(R/'data/expert/summary.json'),sha256=sha(R/'data/expert/summary.json')),training_updates=0,model_execution=False,new_games=0,promotion=False))
    except BaseException as e:
        atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),promotion=False));raise
    finally:job.close()

if __name__=='__main__':main()
