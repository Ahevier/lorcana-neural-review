#!/usr/bin/env python3
"""Run focused R3 strength-wrapper contract tests; no native games."""
import argparse
import os
from pathlib import Path
import re
import sys
from run_native import RepairJob, atomic, R


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    job = RepairJob(args.out, 300)
    try:
        job.check()
        os.chdir(R / 'jobs')
        job.run([sys.executable, '-m', 'unittest', '-q', 'test_strength_eval'], 'strength-tests')
        log = (args.out / 'strength-tests.log').read_text(errors='replace')
        counts = re.findall(r'Ran (\d+) tests? in ([\d.]+)s', log)
        if not counts or int(counts[-1][0]) != 15:
            raise RuntimeError('expected all 15 strength contract tests')
        atomic(args.out / 'result.json', dict(complete=True, tests=15, passed=True,
               model_or_game_execution=False, deck_mutations=False, promotion=False))
    except BaseException as exc:
        atomic(args.out / 'FAILED.json', dict(complete=False, reason=str(exc), promotion=False))
        raise
    finally:
        job.close()


if __name__ == '__main__':
    main()
