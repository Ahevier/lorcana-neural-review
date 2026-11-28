#!/usr/bin/env python3
"""Build/test only the separately versioned numerical-audit assembler."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
from run_native import RepairJob, atomic, sha, L, R

W = L / 'worktrees/argon-full-policy-20261128'
MANIFEST = R / 'inputs/source-manifest-assembly-v2b.json'
PRODUCER = '2d8e4d16e9776a66ae16337c362e5084b0b81836e385c549a4a66191179e4171'
FITTER = '7ff7e4c2ddfe731e951f62125a3deafc53d163d90b8977596c4e71cb9ff1c160'


def check():
    manifest = json.loads(MANIFEST.read_text())
    for entry in manifest['files']:
        if sha(W / entry['file']) != entry['sha256']:
            raise RuntimeError('frozen audit source changed: ' + entry['file'])
    if sha(R / 'bin/chain_full_policy_data') != PRODUCER or sha(R / 'bin/chain_full_policy_fit') != FITTER:
        raise RuntimeError('original producer/fitter changed')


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
        name = 'chain_full_policy_assemble_v2'
        choice = ['-p', 'lorcana-planner', '--bin', name, '-j', '2']
        job.run([str(rust / 'cargo'), 'test', *choice, '--', '--nocapture'], 'audit-tests')
        text = (args.out / 'audit-tests.log').read_text(errors='replace')
        tests = re.findall(r'test result: ok\. (\d+) passed; (\d+) failed;', text)
        if len(tests) != 1 or tests[0] != ('11', '0'):
            raise RuntimeError('expected all eleven focused audit tests')
        job.run([str(rust / 'cargo'), 'build', '--release', *choice], 'audit-release')
        check()
        destination = R / 'bin' / name
        if destination.exists():
            raise RuntimeError('refuse overwriting frozen audit binary')
        shutil.copy2(W / 'target/release' / name, destination)
        job.check()
        atomic(args.out / 'result.json', dict(complete=True, tests=11, binary=str(destination),
               binary_sha256=sha(destination), source_manifest=str(MANIFEST),
               source_manifest_sha256=sha(MANIFEST), original_producer_sha256=PRODUCER,
               original_fitter_sha256=FITTER, search_or_training=False, promotion=False))
    except BaseException as exc:
        atomic(args.out / 'FAILED.json', dict(complete=False, reason=str(exc), promotion=False))
        raise
    finally:
        job.close()


if __name__ == '__main__':
    main()
