#!/usr/bin/env python3
"""Air-only bounded verification of the explicit repair wrappers."""
import argparse
import json
from pathlib import Path
import unittest
from run_native import RepairJob,atomic

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False);job=RepairJob(a.out,1720)
    try:
        job.check()
        suite=unittest.defaultTestLoader.loadTestsFromNames(['test_operate','test_run_native'])
        result=unittest.TextTestRunner(verbosity=2).run(suite)
        value={'complete':result.wasSuccessful(),'tests':result.testsRun,'failures':len(result.failures),
               'errors':len(result.errors),'deck_mutations':False,'promotion':False}
        atomic(a.out/'result.json',value)
        if not result.wasSuccessful():raise RuntimeError('repair wrapper checks failed')
        job.check()
    finally:job.close()

if __name__=='__main__':main()
