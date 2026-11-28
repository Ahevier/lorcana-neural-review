#!/usr/bin/env python3
"""Run the small request-helper and dashboard checks inside the Air worker."""
import argparse
import os
from pathlib import Path
import re
import shutil
import sys

from run_native import RepairJob, atomic, L, R


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    job = RepairJob(args.out, 1720)
    result = {'complete': False, 'deck_mutations': False, 'promotion': False}
    try:
        job.check()
        os.chdir(R / 'jobs')
        job.run([sys.executable, '-m', 'unittest', '-v', 'test_prepare_learning_command'], 'helper')
        os.chdir(L)
        job.run([sys.executable, '-m', 'unittest', '-q', 'observer.test_argon_reader',
                 'observer.test_chain_reader', 'observer.test_reader'], 'dashboard')
        for label in ('helper', 'dashboard'):
            text = (args.out / (label + '.log')).read_text(errors='replace')
            matches = re.findall(r'Ran (\d+) tests? in ([\d.]+)s', text)
            if not matches:
                raise RuntimeError('missing test count: ' + label)
            result[label] = {'tests': int(matches[-1][0]), 'seconds': float(matches[-1][1]),
                             'passed': True}
        node = shutil.which('node')
        if node:
            for name in ('chain.js', 'app.js'):
                job.run([node, '--check', str(L / 'observer/static' / name)], 'node-' + name)
            result['javascript_syntax'] = 'passed'
        else:
            result['javascript_syntax'] = 'node unavailable'
        job.check()
        result['complete'] = True
        atomic(args.out / 'result.json', result)
    except BaseException as exc:
        atomic(args.out / 'FAILED.json', {'complete': False, 'reason': str(exc), 'promotion': False})
        raise
    finally:
        job.close()


if __name__ == '__main__':
    main()
