#!/usr/bin/env python3
"""Focused R4 artifact/interface tests; no native models, fitting or gameplay."""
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
        job.run([sys.executable, '-m', 'unittest', '-v', 'test_fit_validation',
                 'test_select_games_candidate', 'test_prepare_learning_command',
                 'test_core_runtime_binding', 'test_development_eval',
                 'test_runtime_composition', 'test_run_native'], 'interface-tests')
        log = (args.out / 'interface-tests.log').read_text(errors='replace')
        counts = re.findall(r'Ran (\d+) tests? in ([\d.]+)s', log)
        if not counts or int(counts[-1][0]) < 20:
            raise RuntimeError('focused interface test count absent/incomplete')
        atomic(args.out / 'result.json', dict(complete=True, passed=True,
               tests=int(counts[-1][0]), seconds=float(counts[-1][1]),
               model_or_game_execution=False, training_updates=0, promotion=False))
    except BaseException as exc:
        atomic(args.out / 'FAILED.json', dict(complete=False, reason=str(exc), promotion=False))
        raise
    finally:
        job.close()


if __name__ == '__main__':
    main()
