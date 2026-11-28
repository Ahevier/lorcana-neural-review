#!/usr/bin/env python3
"""Fourteen R6 artifact tests and metadata preparation; no model execution."""
import argparse,json,os,re,sys
from pathlib import Path
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/argon-frozen-critic-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128'
sys.path.insert(1,str(R5/'jobs'))
from resource_budget import BudgetJob
from run_native import sha,atomic

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False);job=BudgetJob(a.out,180,category='preparation',root=R5)
    try:
        job.check();os.chdir(R/'jobs')
        job.run([sys.executable,'-m','unittest','-v','test_development_eval','test_frozen_probe'],'focused-tests')
        found=re.findall(r'Ran (\d+) tests? in ([\d.]+)s',(a.out/'focused-tests.log').read_text(errors='replace'))
        if not found or int(found[-1][0])!=14:raise ValueError('expected exactly14 focused artifact tests')
        job.run([sys.executable,str(R/'jobs/frozen_probe.py'),'prepare-binding'],'binding-metadata')
        job.run([sys.executable,str(R/'jobs/development_eval.py'),'prepare','--out',str(R/'outputs/activation-001')],'activation-metadata')
        binding=R/'inputs/core-runtime-binding.json';activation=R/'inputs/activation.json'
        job.check();atomic(a.out/'result.json',dict(format='lorcana-frozen-critic-focused-checks/1',complete=True,passed=True,
            tests=14,binding=dict(path=str(binding),sha256=sha(binding)),activation=dict(path=str(activation),sha256=sha(activation)),
            model_execution=False,new_games=0,training_updates=0,deck_mutations=False,promotion=False))
    except BaseException as e:
        atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),promotion=False));raise
    finally:job.close()
if __name__=='__main__':main()
