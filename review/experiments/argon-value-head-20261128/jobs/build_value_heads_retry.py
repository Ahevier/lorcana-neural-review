#!/usr/bin/env python3
"""Focused tests/build of the new value fitter and SELF-critic probe only."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
from run_native import RepairJob, atomic, sha, L, R

W = L / 'worktrees/argon-full-policy-20261128'
MANIFEST = R / 'inputs/runtime-source-manifest.json'
FROZEN = {
    L / 'planner/runs/argon-full-policy-20261128/bin/chain_full_policy_data': '2d8e4d16e9776a66ae16337c362e5084b0b81836e385c549a4a66191179e4171',
    L / 'planner/runs/argon-full-policy-20261128/bin/chain_full_policy_fit': '7ff7e4c2ddfe731e951f62125a3deafc53d163d90b8977596c4e71cb9ff1c160',
    L / 'planner/runs/argon-head-only-20261128/bin/chain_full_policy_head_fit': 'df27f95f907308136f83316f5c0716caa3096dd46aab3647aa2903e2f2e58318',
    L / 'planner/runs/argon-repair-20261128/bin/eval_games': 'b1523f093479911282fd75e4adc851432ea893518875b84bc4bd179b75f074af',
    L / 'planner/runs/argon-repair-20261128/bin/chain_repair_probe': 'edefa35500f58fd30f0bc3d57163024c8ab554a777725162fe980facaeb32764',
}


def check():
    for entry in json.loads(MANIFEST.read_text())['files']:
        if sha(W / entry['file']) != entry['sha256']:
            raise RuntimeError('frozen source changed: ' + entry['file'])
    for path, expected in FROZEN.items():
        if sha(path) != expected:
            raise RuntimeError('previous frozen executable changed: ' + str(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    job = RepairJob(args.out, 1720)
    try:
        job.check()
        check()
        rust = L / 'tools/rust-1.83.0/bin'
        os.environ.update(CARGO_HOME=str(L / 'tools/cargo-home'), RUSTC=str(rust / 'rustc'),
                          CARGO_NET_OFFLINE='true', CARGO_TERM_COLOR='never')
        os.chdir(W)
        names = ['chain_value_head_fit', 'chain_value_head_probe']
        choice = ['--release', '--offline', '--locked', '-p', 'lorcana-planner', '-j', '2']
        for name in names:
            choice += ['--bin', name]
        job.run([str(rust / 'cargo'), 'test', *choice, '--', '--test-threads=2', '--nocapture'], 'native-tests')
        log = (args.out / 'native-tests.log').read_text(errors='replace')
        counts = re.findall(r'test result: ok\. (\d+) passed; (\d+) failed;', log)
        if sorted(counts) != sorted([('14', '0'), ('10', '0')]):
            raise RuntimeError('expected all fourteen fitter and ten probe tests')
        job.run([str(rust / 'cargo'), 'build', *choice], 'native-release')
        check()
        binaries = []
        (R / 'bin').mkdir(exist_ok=True)
        for name in names:
            destination = R / 'bin' / name
            if destination.exists():
                raise RuntimeError('refuse overwriting new binary: ' + name)
            shutil.copy2(W / 'target/release' / name, destination)
            binaries.append(dict(path=str(destination), sha256=sha(destination)))
        job.check()
        atomic(args.out / 'result.json', dict(complete=True, tests=24, binaries=binaries,
               source_manifest=str(MANIFEST), source_manifest_sha256=sha(MANIFEST),
               previous_binaries={str(p): h for p, h in FROZEN.items()},
               training_updates=0, production_games=0, promotion=False))
    except BaseException as exc:
        atomic(args.out / 'FAILED.json', dict(complete=False, reason=str(exc), promotion=False))
        raise
    finally:
        job.close()


if __name__ == '__main__':
    main()
