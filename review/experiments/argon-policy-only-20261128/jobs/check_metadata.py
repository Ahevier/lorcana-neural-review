#!/usr/bin/env python3
"""Eighteen approved R7 resource/fit artifact tests; no model execution."""
import argparse,importlib.util,os,re,sys,json
from pathlib import Path
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-policy-only-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128'
s=importlib.util.spec_from_file_location('r7_check_budget',R/'jobs/resource_budget.py');B=importlib.util.module_from_spec(s);s.loader.exec_module(B)
def atomic(p,v):
    t=p.with_name(p.name+'.tmp');t.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n');t.replace(p)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    job=B.BudgetJob(a.out,60,category='preparation',root=R)
    try:
        job.check();os.chdir(R/'jobs');job.run([sys.executable,'-m','unittest','-v','test_resource_budget','test_fit_expert'],'metadata-tests')
        found=re.findall(r'Ran (\d+) tests? in ([\d.]+)s',(a.out/'metadata-tests.log').read_text(errors='replace'))
        if not found or int(found[-1][0])!=18:raise ValueError('expected18 focused resource/fit contract checks')
        job.check();atomic(a.out/'result.json',dict(complete=True,passed=True,tests=18,resource_tests=14,fit_contract_tests=4,model_execution=False,new_games=0,training_updates=0,promotion=False))
    except BaseException as e:atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),promotion=False));raise
    finally:job.close()
if __name__=='__main__':main()
