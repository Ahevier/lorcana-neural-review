#!/usr/bin/env python3
"""Portable entry points for reviewing the bundled Rust network and pipeline.

Nothing trains on import. Collection, fitting and evaluation are separate explicit
commands. No command promotes a model or changes a supplied deck.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
G8=ROOT/'checkpoints/g8/net-008.json'
ENCODER=ROOT/'checkpoints/g8/encoder.json'


def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def absolute(p):
    p=Path(p)
    return p.resolve() if p.is_absolute() else (ROOT/p).resolve()


def verify():
    for path in (G8,ENCODER):
        h=json.loads(path.read_text());sidecar=h['bin']
        name=sidecar if isinstance(sidecar,str) else sidecar['file']
        expected=h['bin_sha256'] if isinstance(sidecar,str) else sidecar['sha256']
        if Path(name).name!=name:raise ValueError('unsafe sidecar name')
        if sha(path.with_name(name))!=expected:raise ValueError('checkpoint sidecar hash differs: '+str(path))
    if sha(G8.with_suffix('.bin'))!='c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab':
        raise ValueError('G8 weights are not the accepted checkpoint')
    manifest=ROOT/'review/package-manifest.json'
    if manifest.exists():
        for entry in json.loads(manifest.read_text())['files']:
            p=ROOT/entry['path']
            if not p.is_file() or sha(p)!=entry['sha256']:raise ValueError('snapshot file changed: '+entry['path'])
    print(json.dumps({'accepted_g8_bin_sha256':sha(G8.with_suffix('.bin')),
                      'encoder_bin_sha256':sha(ENCODER.with_suffix('.bin')),
                      'manifest_checked':manifest.exists()}),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bin-dir',default='target/planner')
    sub=p.add_subparsers(dest='stage',required=True)
    sub.add_parser('verify');sub.add_parser('check')
    c=sub.add_parser('collect');c.add_argument('--out',required=True);c.add_argument('--workers',type=int,default=4)
    f=sub.add_parser('fit');f.add_argument('--source',required=True);f.add_argument('--out',required=True);f.add_argument('--threads',type=int,default=2)
    t=sub.add_parser('make-tasks');t.add_argument('--phase',choices=['train','gate','confirmation'],required=True);t.add_argument('--out',required=True)
    e=sub.add_parser('evaluate');e.add_argument('--candidate',required=True);e.add_argument('--tasks',required=True);e.add_argument('--out',required=True);e.add_argument('--workers',type=int,default=4)
    a=p.parse_args();verify()
    if a.stage=='verify':return
    if a.stage=='make-tasks':
        spec=importlib.util.spec_from_file_location('provided_fixed_tasks',ROOT/'training/prepare_fixed_tasks.py')
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        config={'train':(144,96_640_000_000,'air-chain:onpolicy-training-001','training'),
                'gate':(1008,96_660_000_000,'air-chain:onpolicy-gate-001','promotion_gate'),
                'confirmation':(1008,96_670_000_000,'air-chain:onpolicy-confirmation-001','promotion_gate')}
        count,seed,key,role=config[a.phase]
        print(json.dumps(m.write_tasks(absolute(a.out),m.read_bank(ROOT/'training/bank-train.json'),count,seed,key,role)),flush=True)
        return
    binaries=absolute(a.bin_dir)
    if a.stage=='check':
        cmd=[str(binaries/'eval_games'),'--check','--encoder',str(ENCODER)]
        for side in ('a','b'):
            cmd+=['--'+side,'az','--'+side+'-net',str(G8),'--'+side+'-encoder',str(ENCODER),
                  '--'+side+'-redeal','known','--'+side+'-value-net',str(G8),
                  '--'+side+'-mulligan','value','--'+side+'-mulligan-net',str(G8)]
    elif a.stage=='collect':
        if not 1<=a.workers<=64:raise ValueError('workers must be1..64')
        cmd=[str(binaries/'az_onpolicy_teacher'),'--tasks',str(ROOT/'training/tasks.jsonl'),
             '--net',str(G8),'--encoder',str(ENCODER),'--out',str(absolute(a.out)),
             '--workers',str(a.workers),'--max-plies','3000']
    elif a.stage=='fit':
        if not 1<=a.threads<=64:raise ValueError('threads must be1..64')
        cmd=[str(binaries/'chain_onpolicy_fit'),'--init',str(G8),'--source',str(absolute(a.source)),
             '--out',str(absolute(a.out)),'--threads',str(a.threads),'--seed','96450000000']
    else:
        cmd=[str(binaries/'eval_games'),'--tasks',str(absolute(a.tasks)),'--out',str(absolute(a.out)),
             '--workers',str(a.workers),'--encoder',str(ENCODER),'--a','az',
             '--a-net',str(absolute(a.candidate)),'--a-encoder',str(ENCODER),'--a-redeal','known',
             '--a-value-net',str(G8),'--a-mulligan','value','--a-mulligan-net',str(G8),
             '--b','az','--b-net',str(G8),'--b-encoder',str(ENCODER),'--b-redeal','known',
             '--b-value-net',str(G8),'--b-mulligan','value','--b-mulligan-net',str(G8),
             '--az-sims','64','--az-cpuct','.75','--az-fpu','.2','--max-plies','3000',
             '--winning-turn-nodes','1024','--winning-turn-depth','32']
    env=os.environ.copy();env['CARDNET_RESIDUAL']='on'
    print(json.dumps({'command':cmd,'automatic_promotion':False}),flush=True)
    subprocess.run(cmd,cwd=ROOT,env=env,check=True)


if __name__=='__main__':main()
