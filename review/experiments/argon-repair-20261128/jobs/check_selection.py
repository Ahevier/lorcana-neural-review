#!/usr/bin/env python3
"""Run artifact-only candidate-selection contract tests on the Air."""
import argparse
from pathlib import Path
import unittest
from run_native import RepairJob,atomic

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False);job=RepairJob(a.out,1720)
    try:
        job.check();suite=unittest.defaultTestLoader.loadTestsFromNames(['test_select_candidate'])
        result=unittest.TextTestRunner(verbosity=2).run(suite)
        atomic(a.out/'result.json',{'complete':result.wasSuccessful(),'tests':result.testsRun,
                'failures':len(result.failures),'errors':len(result.errors),'deck_mutations':False,'promotion':False})
        if not result.wasSuccessful():raise RuntimeError('selection contract tests failed')
        job.check()
    except BaseException as exc:
        atomic(a.out/'FAILED.json',{'complete':False,'reason':str(exc),'promotion':False});raise
    finally:job.close()

if __name__=='__main__':main()
