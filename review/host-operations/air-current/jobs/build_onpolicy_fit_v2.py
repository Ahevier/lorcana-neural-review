#!/usr/bin/env python3
"""Build/test the isolated on-policy fitter only; never collect, train, or play games."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/air-learning-chain-20261127'
W=L/'worktrees/air-learning-chain-20261127'
T=L/'tools/rust-1.83.0'

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    source=W/'crates/planner/src/bin/chain_onpolicy_fit_v2.rs'
    source_sha=sha(source)
    deadline=time.monotonic()+1720
    env=os.environ.copy()
    env.update(CARGO_HOME=str(L/'tools/cargo-home'),RUSTC=str(T/'bin/rustc'),CARGO_NET_OFFLINE='true',CARDNET_RESIDUAL='on',CARGO_TERM_COLOR='never')
    commands=[]
    for verb in ('test','build'):
        cmd=[str(T/'bin/cargo'),verb,'--release','--offline','--locked','-p','lorcana-planner','--bin','chain_onpolicy_fit_v2','-j4']
        commands.append(cmd)
        with (a.out/(verb+'.log')).open('wb') as f:
            subprocess.run(cmd,cwd=W,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=max(1,deadline-time.monotonic()))
        if sha(source)!=source_sha:
            raise RuntimeError('Fitter source changed during checks/build')
    binary=R/'bin/chain_onpolicy_fit-v2'
    if binary.exists():
        raise RuntimeError('Refuse to overwrite an existing frozen fitter')
    shutil.copy2(W/'target/release/chain_onpolicy_fit_v2',binary)
    result={'complete':True,'binary':str(binary),'sha256':sha(binary),'source':str(source),'source_sha256':source_sha,
            'wrapper_sha256':sha(__file__),'cargo_lock_sha256':sha(W/'Cargo.lock'),'commands':commands,
            'collection_started':False,'fit_started':False,'gameplay_started':False,'deck_mutations':False,'promotion':False}
    (a.out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result),flush=True)

if __name__=='__main__':
    main()
