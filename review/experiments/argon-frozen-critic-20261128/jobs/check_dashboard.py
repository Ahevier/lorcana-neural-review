#!/usr/bin/env python3
"""Approved26 reader tests and JS syntax only; no models or services."""
import argparse,json,os,re,sys
from pathlib import Path
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-frozen-critic-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128'
sys.path.insert(1,str(R5/'jobs'))
from resource_budget import BudgetJob
from run_native import atomic
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False);job=BudgetJob(a.out,30,category='preparation',root=R5)
    try:
        job.check();os.chdir(L)
        job.run([sys.executable,'-m','unittest','-q','observer.test_expert_reader','observer.test_frozen_critic_reader','observer.test_argon_reader'],'reader-tests')
        found=re.findall(r'Ran (\d+) tests? in ([\d.]+)s',(a.out/'reader-tests.log').read_text(errors='replace'))
        if not found or int(found[-1][0])!=26:raise ValueError('expected26 focused reader tests')
        js='ObjC.import("Foundation");var s=$.NSString.stringWithContentsOfFileEncodingError('+json.dumps(str(L/'observer/static/chain.js'))+',$.NSUTF8StringEncoding,null);new Function(ObjC.unwrap(s));"parsed";'
        job.run(['/usr/bin/osascript','-l','JavaScript','-e',js],'chain-syntax')
        job.check();atomic(a.out/'result.json',dict(complete=True,passed=True,tests=26,js_parsed=True,model_execution=False,new_games=0,training_updates=0,services_restarted=False,promotion=False))
    except BaseException as e:atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),promotion=False));raise
    finally:job.close()
if __name__=='__main__':main()
