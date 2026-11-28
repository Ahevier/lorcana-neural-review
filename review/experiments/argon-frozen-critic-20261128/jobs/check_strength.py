#!/usr/bin/env python3
"""Six approved R6 strength-boundary metadata tests; no gameplay."""
import argparse,os,re,sys
from pathlib import Path
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-frozen-critic-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128'
sys.path.insert(1,str(R5/'jobs'))
from resource_budget import BudgetJob
from run_native import atomic
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False);job=BudgetJob(a.out,90,category='preparation',root=R5)
    try:
        job.check();os.chdir(R/'jobs');job.run([sys.executable,'-m','unittest','-v','test_strength_eval'],'strength-tests')
        found=re.findall(r'Ran (\d+) tests? in ([\d.]+)s',(a.out/'strength-tests.log').read_text(errors='replace'))
        if not found or int(found[-1][0])!=6:raise ValueError('expected exactly6 boundary tests')
        job.check();atomic(a.out/'result.json',dict(complete=True,passed=True,tests=6,model_execution=False,new_games=0,training_updates=0,promotion=False))
    except BaseException as e:atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),promotion=False));raise
    finally:job.close()
if __name__=='__main__':main()
