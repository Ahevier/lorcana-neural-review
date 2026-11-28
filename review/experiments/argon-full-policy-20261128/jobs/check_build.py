#!/usr/bin/env python3
"""Test the frozen new pipeline/support code and build only its two binaries."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys

from run_native import RepairJob, atomic, sha, L, R, R1

W = L / 'worktrees/argon-full-policy-20261128'


def source_check():
    manifest = json.loads((R / 'inputs/source-manifest.json').read_text())
    for entry in manifest['files']:
        path = W / entry['file']
        if sha(path) != entry['sha256']:
            raise RuntimeError('frozen source changed: ' + str(path))


def count_tests(folder, label):
    text = (folder / (label + '.log')).read_text(errors='replace')
    result = re.findall(r'Ran (\d+) tests? in ([\d.]+)s', text)
    if not result:
        raise RuntimeError('missing test count: ' + label)
    return {'tests': int(result[-1][0]), 'seconds': float(result[-1][1]), 'passed': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    job = RepairJob(args.out, 1720)
    try:
        job.check()
        source_check()
        rust = L / 'tools/rust-1.83.0/bin'
        os.environ.update(CARGO_HOME=str(L / 'tools/cargo-home'), RUSTC=str(rust / 'rustc'),
                          CARGO_NET_OFFLINE='true', CARGO_TERM_COLOR='never')
        os.chdir(W)
        selection = ['-p', 'lorcana-planner', '--bin', 'chain_full_policy_data',
                     '--bin', 'chain_full_policy_fit', '-j', '2']
        job.run([str(rust / 'cargo'), 'test', *selection, '--', '--nocapture'], 'native-tests')
        text = (args.out / 'native-tests.log').read_text(errors='replace')
        native = re.findall(r'test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored', text)
        if len(native) != 2 or sum(int(x[0]) for x in native) != 23 or any(int(x[1]) for x in native):
            raise RuntimeError('expected all7 producer and16 fitter tests')
        os.chdir(R / 'jobs')
        job.run([sys.executable, '-m', 'unittest', '-q', 'test_select_candidate',
                 'test_prepare_learning_command', 'test_run_native', 'test_teacher_check',
                 'test_lifecycle'], 'support-tests')
        os.chdir(L)
        job.run([sys.executable, '-m', 'unittest', '-q', 'observer.test_full_policy_reader',
                 'observer.test_argon_reader', 'observer.test_argon_examples', 'observer.test_moments',
                 'observer.test_chain_reader', 'observer.test_reader'], 'observer-tests')
        syntax = {}
        for name in ('chain.js', 'transfer.js', 'app.js'):
            path = L / 'observer/static' / name
            script = ('ObjC.import("Foundation");var text=$.NSString.stringWithContentsOfFileEncodingError('
                      + json.dumps(str(path)) + ',$.NSUTF8StringEncoding,null);'
                      'new Function(ObjC.unwrap(text));"parsed";')
            job.run(['/usr/bin/osascript', '-l', 'JavaScript', '-e', script], 'syntax-' + name)
            syntax[name] = 'parsed only; no execution'
        os.chdir(W)
        job.run([str(rust / 'cargo'), 'build', '--release', *selection], 'release-build')
        source_check()
        output = R / 'bin'
        output.mkdir(exist_ok=True)
        binaries = {}
        for name in ('chain_full_policy_data', 'chain_full_policy_fit'):
            destination = output / name
            if destination.exists():
                raise RuntimeError('refuse overwriting frozen executable: ' + str(destination))
            shutil.copy2(W / 'target/release' / name, destination)
            binaries[name] = {'path': str(destination), 'sha256': sha(destination)}
        result = {'complete': True, 'native_tests_passed': 23,
                  'support': count_tests(args.out, 'support-tests'),
                  'observer': count_tests(args.out, 'observer-tests'),
                  'javascript_syntax': syntax, 'binaries': binaries,
                  'source_manifest_sha256': sha(R / 'inputs/source-manifest.json'),
                  'frozen_gameplay_runtime': str(R1 / 'bin/eval_games'),
                  'labels_started': False, 'training_started': False,
                  'deck_mutations': False, 'promotion': False}
        job.check()
        atomic(args.out / 'result.json', result)
    except BaseException as exc:
        atomic(args.out / 'FAILED.json', {'complete': False, 'reason': str(exc), 'promotion': False})
        raise
    finally:
        job.close()


if __name__ == '__main__':
    main()
