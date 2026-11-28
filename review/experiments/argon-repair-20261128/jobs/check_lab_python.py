#!/usr/bin/env python3
"""Run the repository-required Python suite on the Air under its bounded worker."""
import argparse
from pathlib import Path
import os
import re
import sys
from run_native import RepairJob,atomic,L

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False);job=RepairJob(a.out,1720)
    try:
        job.check();os.chdir(L)
        job.run([sys.executable,'-m','unittest','-v'],'lab-python-unittest')
        text=(a.out/'lab-python-unittest.log').read_text(errors='replace')
        counts=re.findall(r'Ran (\d+) tests? in ([\d.]+)s',text)
        atomic(a.out/'result.json',{'complete':True,'tests':int(counts[-1][0]) if counts else None,
                'seconds':float(counts[-1][1]) if counts else None,'command':[sys.executable,'-m','unittest','-v'],
                'cwd':str(L),'deck_mutations':False,'promotion':False})
        job.check()
    except BaseException as exc:
        atomic(a.out/'FAILED.json',{'complete':False,'reason':str(exc),'promotion':False});raise
    finally:job.close()

if __name__=='__main__':main()
