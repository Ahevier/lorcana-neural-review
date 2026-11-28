#!/usr/bin/env python3
"""Bounded resource/UI contracts, syntax and trainer identity; no models."""
import argparse,json,os,re,sys
from pathlib import Path
from resource_budget import BudgetJob
from run_native import R,L,atomic,sha

def count(path):
    found=re.findall(r'Ran (\d+) tests? in ([\d.]+)s',path.read_text(errors='replace'))
    if not found:raise RuntimeError('unit-test count absent')
    return int(found[-1][0])

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    job=BudgetJob(a.out,300,category='preparation')
    try:
        job.check();os.chdir(R/'jobs')
        job.run([sys.executable,'-m','unittest','-q','test_resource_budget'],'resource-tests')
        assert count(a.out/'resource-tests.log')==21
        os.chdir(L)
        job.run([sys.executable,'-m','unittest','-q','observer.test_expert_reader','observer.test_full_policy_reader','observer.test_argon_reader'],'observer-tests')
        assert count(a.out/'observer-tests.log')==36
        js='ObjC.import("Foundation");var text=$.NSString.stringWithContentsOfFileEncodingError('+json.dumps(str(L/'observer/static/chain.js'))+',$.NSUTF8StringEncoding,null);new Function(ObjC.unwrap(text));"parsed";'
        job.run(['/usr/bin/osascript','-l','JavaScript','-e',js],'chain-syntax')
        job.run([str(R/'bin/cardnet_train'),'--identity'],'trainer-identity')
        engine=json.loads((a.out/'trainer-identity.log').read_text())
        collector=json.loads((R/'outputs/smoke-001/run.json').read_text())['engine']
        assert engine==collector
        job.check();atomic(a.out/'result.json',dict(complete=True,passed=True,tests=57,resource_tests=21,observer_tests=36,syntax_parsed=True,trainer_identity=engine,trainer_binary=dict(path=str(R/'bin/cardnet_train'),sha256=sha(R/'bin/cardnet_train')),trainer_and_collector_engine_match=True,model_execution=False,new_games=0,training_updates=0,promotion=False))
    except BaseException as e:
        atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),promotion=False));raise
    finally:job.close()

if __name__=='__main__':main()
