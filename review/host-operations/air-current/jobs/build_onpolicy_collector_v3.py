#!/usr/bin/env python3
"""Air-only isolated build, schema tests, and zero-game frozen-G8 check."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/air-learning-chain-20261127'
W=L/'worktrees/air-learning-chain-20261127'
O=L/'planner/runs/meta-learning-repair-20261127'

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def main():
    out=R/'outputs/onpolicy-collector-build-003'
    subprocess.run([sys.executable,str(W/'reporting/build_onpolicy_teacher.py'),
                    '--out',str(out),'--jobs','4'],check=True,timeout=1600)
    built=json.loads((out/'build.json').read_text())
    assert built['outcome']=='complete'
    binary=Path(built['binary'])
    assert sha(binary)==built['binary_sha256']
    command=[str(binary),'--net',str(O/'assets/g8/net-008.json'),
             '--encoder',str(O/'assets/encoder.json'),'--check']
    env=os.environ.copy();env['CARDNET_RESIDUAL']='on'
    result=subprocess.run(command,check=True,timeout=90,capture_output=True,text=True,env=env)
    check=json.loads(result.stdout)
    assert check['identity']['bin_sha256']==sha(O/'assets/g8/net-008.bin')
    assert check['behavior']['sims']==64 and check['teacher']['sims']==1024
    assert check['behavior']['guard']==check['teacher']['guard']
    target=R/'bin/az_onpolicy_teacher-v1'
    assert not target.exists()
    shutil.copy2(binary,target)
    (out/'compatibility.json').write_text(json.dumps(check,indent=2))
    report={'complete':True,'binary':str(target),'sha256':sha(target),
            'build_manifest_sha256':sha(out/'build.json'),
            'zero_game_check_command':command,'zero_game_check_sha256':sha(out/'compatibility.json'),
            'games_started':0,'training_started':False,'deck_mutations':False,'promotion':False}
    (out/'result.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report),flush=True)

if __name__=='__main__':main()
