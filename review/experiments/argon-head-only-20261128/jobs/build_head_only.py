#!/usr/bin/env python3
"""Build only the isolated head-only fitter; tests/build only."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
from run_native import RepairJob, atomic, sha, L, R

W = L / 'worktrees/argon-full-policy-20261128'
MANIFEST = R / 'inputs/source-manifest.json'
FROZEN = {
    L / 'planner/runs/argon-full-policy-20261128/bin/chain_full_policy_data': '2d8e4d16e9776a66ae16337c362e5084b0b81836e385c549a4a66191179e4171',
    L / 'planner/runs/argon-full-policy-20261128/bin/chain_full_policy_fit': '7ff7e4c2ddfe731e951f62125a3deafc53d163d90b8977596c4e71cb9ff1c160',
    L / 'planner/runs/argon-repair-20261128/bin/eval_games': 'b1523f093479911282fd75e4adc851432ea893518875b84bc4bd179b75f074af',
}


def check():
    manifest = json.loads(MANIFEST.read_text())
    for entry in manifest['files']:
        if sha(W / entry['file']) != entry['sha256']:
            raise RuntimeError('diagnostic source changed: ' + entry['file'])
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
        name = 'chain_full_policy_head_fit'
        choice = ['--release', '--offline', '--locked', '-p', 'lorcana-planner', '--bin', name, '-j', '2']
        job.run([str(rust / 'cargo'), 'test', *choice, '--', '--nocapture'], 'head-only-tests')
        log = (args.out / 'head-only-tests.log').read_text(errors='replace')
        counts = re.findall(r'test result: ok\. (\d+) passed; (\d+) failed;', log)
        if counts != [('23', '0')]:
            raise RuntimeError('expected all twenty-three head-only tests')
        job.run([str(rust / 'cargo'), 'build', *choice], 'head-only-release')
        check()
        destination = R / 'bin' / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            raise RuntimeError('refuse overwriting diagnostic binary')
        shutil.copy2(W / 'target/release' / name, destination)
        job.check()
        atomic(args.out / 'result.json', dict(complete=True, tests=23, binary=str(destination),
               binary_sha256=sha(destination), source_manifest=str(MANIFEST),
               source_manifest_sha256=sha(MANIFEST), previous_binaries={str(p): h for p, h in FROZEN.items()},
               training_updates=0, simulations=0, promotion=False))
    except BaseException as exc:
        atomic(args.out / 'FAILED.json', dict(complete=False, reason=str(exc), promotion=False))
        raise
    finally:
        job.close()


if __name__ == '__main__':
    main()
