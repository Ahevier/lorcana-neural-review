#!/usr/bin/env python3
"""Isolated 15-test collector check and two offline release builds only."""
import argparse,json,os,re,shutil
from pathlib import Path
from run_native import L,R,RepairJob,atomic,sha
W=L/'worktrees/argon-full-policy-20261128'
M=R/'inputs/source-manifest.json'
BASE=L/'planner/runs/argon-value-head-20261128/inputs/runtime-source-manifest.json'
CORE=L/'planner/runs/argon-repair-20261128/inputs/source-manifest.json'
FROZEN={
 L/'planner/runs/argon-repair-20261128/bin/eval_games':'b1523f093479911282fd75e4adc851432ea893518875b84bc4bd179b75f074af',
 L/'planner/runs/meta-learning-repair-20261127/assets/g8/net-008.bin':'c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab',
 L/'planner/runs/argon-value-head-20261128/bin/chain_value_head_fit':'77fad7ff7132163bd0464f9aa5b78c3ca454e0e48c00b2d26aaccf8c19e04b33',
 L/'planner/runs/argon-value-head-20261128/bin/chain_value_head_probe':'3705ec95645efa1834cdc1a97da72aae82265538c2d19cb822c61df59101499c',
 L/'planner/runs/argon-value-head-20261128/outputs/fit-001/snapshots/step-0064/net.bin':'98c7e5c47408f6b20011258d84582566524dbdd2ea7cbb87427fd566723b3437',
}

def check():
    manifest=json.loads(M.read_text());base=json.loads(BASE.read_text());core=json.loads(CORE.read_text())
    current={e['file']:e['sha256']for e in manifest['files']}
    assert len(base['files'])==777 and len(core['files'])==770 and len(current)==778
    for e in base['files']+core['files']:
        assert current[e['file']]==e['sha256'] and sha(W/e['file'])==e['sha256'],e['file']
    for e in manifest['files']:assert sha(W/e['file'])==e['sha256'],e['file']
    for p,h in FROZEN.items():assert sha(p)==h,str(p)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(exist_ok=False,parents=True);job=RepairJob(a.out,1720)
    try:
        job.check();check();rust=L/'tools/rust-1.83.0/bin'
        os.environ.update(CARGO_HOME=str(L/'tools/cargo-home'),RUSTC=str(rust/'rustc'),CARGO_NET_OFFLINE='true',CARGO_TERM_COLOR='never');os.chdir(W)
        job.run([str(rust/'rustc'),'--version'],'compiler-identity')
        opts=['--release','--offline','--locked','-p','lorcana-planner','-j','4']
        job.run([str(rust/'cargo'),'test',*opts,'--bin','chain_expert_selfplay','--','--test-threads=4','--nocapture'],'collector-tests')
        text=(a.out/'collector-tests.log').read_text(errors='replace');counts=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed;',text)
        assert counts==[('15','0')],counts
        job.run([str(rust/'cargo'),'build',*opts,'--bin','chain_expert_selfplay','--bin','cardnet_train'],'collector-release')
        check();(R/'bin').mkdir(exist_ok=True);bins=[]
        for name in ['chain_expert_selfplay','cardnet_train']:
            target=R/'bin'/name;assert not target.exists();shutil.copy2(W/'target/release'/name,target);bins.append(dict(path=str(target),sha256=sha(target)))
        job.check();atomic(a.out/'result.json',dict(complete=True,tests=15,binaries=bins,source_manifest=dict(path=str(M),sha256=sha(M)),compiler=dict(rustc=str(rust/'rustc'),rustc_sha256=sha(rust/'rustc'),cargo=str(rust/'cargo'),cargo_sha256=sha(rust/'cargo'),version_log=str(a.out/'compiler-identity.log'),version_log_sha256=sha(a.out/'compiler-identity.log'),profile='release (opt-level 3)'),unchanged_prior_source_files=777,unchanged_original_core_files=770,previous_binaries={str(p):h for p,h in FROZEN.items()},training_updates=0,production_games=0,promotion=False))
    except BaseException as e:
        atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),promotion=False));raise
    finally:job.close()

if __name__=='__main__':main()
