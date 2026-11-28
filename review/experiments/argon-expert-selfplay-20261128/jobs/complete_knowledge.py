#!/usr/bin/env python3
"""Complete focused Python checks using the already-passed audit build/control."""
import argparse,json,os,re,sys
from pathlib import Path
from resource_budget import BudgetJob
from run_native import R,sha,atomic

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False);job=BudgetJob(a.out,300,category='preparation')
    try:
        prior=R/'outputs/knowledge-build-checks-001';build=json.loads((prior/'build-result.json').read_text());control=R/'outputs/knowledge-control-001/result.json';v=json.loads(control.read_text())
        assert build['complete'] and build['tests']==8
        for b in build['binaries']:assert sha(b['path'])==b['sha256']
        assert v['complete'] and v['valid'] and v['games']==336 and all(v[k]==0 for k in ['knowledge_failures','games_with_knowledge_failures','replay_failures','missing','extra','duplicates','errors'])
        job.check();os.chdir(R/'jobs');job.run([sys.executable,'-m','unittest','-q','test_fit_validation','test_select_games_candidate','test_development_eval','test_runtime_composition','test_strength_eval','test_replay_knowledge'],'adapter-tests')
        tests=re.findall(r'Ran (\d+) tests? in ([\d.]+)s',(a.out/'adapter-tests.log').read_text(errors='replace'));assert tests and int(tests[-1][0])==69
        job.check();result=dict(build);result.update(passed=True,native_tests=8,adapter_tests=69,original_native_build=dict(path=str(prior/'build-result.json'),sha256=sha(prior/'build-result.json')),control=dict(path=str(control),sha256=sha(control)),prior_failed_python=dict(path=str(prior/'adapter-tests.log'),sha256=sha(prior/'adapter-tests.log')),original_failed_fixture=dict(path=str(prior/'test_strength_eval.failed.py'),sha256=sha(prior/'test_strength_eval.failed.py')),model_execution=False,new_games=0,training_updates=0,promotion=False);atomic(a.out/'result.json',result)
    except BaseException as e:
        atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),promotion=False));raise
    finally:job.close()

if __name__=='__main__':main()
