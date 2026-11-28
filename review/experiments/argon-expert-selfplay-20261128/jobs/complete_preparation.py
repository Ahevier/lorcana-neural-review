#!/usr/bin/env python3
"""Only the corrected JS parse and model-free generic-trainer identity."""
import argparse,json,sys
from pathlib import Path
from resource_budget import BudgetJob
from run_native import R,L,atomic,sha

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False);job=BudgetJob(a.out,150,category='preparation')
    try:
        js='ObjC.import("Foundation");var text=$.NSString.stringWithContentsOfFileEncodingError('+json.dumps(str(L/'observer/static/chain.js'))+',$.NSUTF8StringEncoding,null);new Function(ObjC.unwrap(text));"parsed";'
        job.run(['/usr/bin/osascript','-l','JavaScript','-e',js],'chain-syntax')
        job.run([str(R/'bin/cardnet_train'),'--identity'],'trainer-identity')
        engine=json.loads((a.out/'trainer-identity.log').read_text());collector=json.loads((R/'outputs/smoke-001/run.json').read_text())['engine'];assert engine==collector
        prior=R/'outputs/preparation-checks-001'
        evidence=[dict(path=str(p),sha256=sha(p)) for p in [prior/'resource-tests.log',prior/'observer-tests.log',prior/'chain.failed.js',prior/'chain-syntax.log']]
        job.check();atomic(a.out/'result.json',dict(complete=True,passed=True,resource_tests_previously_passed=21,observer_tests_previously_passed=36,prior_evidence=evidence,syntax_parsed=True,javascript_sha256=sha(L/'observer/static/chain.js'),trainer_identity=engine,trainer_binary=dict(path=str(R/'bin/cardnet_train'),sha256=sha(R/'bin/cardnet_train')),trainer_and_collector_engine_match=True,model_execution=False,new_games=0,training_updates=0,promotion=False))
    except BaseException as e:
        atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),promotion=False));raise
    finally:job.close()

if __name__=='__main__':main()
