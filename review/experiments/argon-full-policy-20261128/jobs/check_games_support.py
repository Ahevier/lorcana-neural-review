#!/usr/bin/env python3
"""Focused development-selector/reporting checks; no inference or gameplay."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
from run_native import RepairJob, atomic, L, R


def count(folder, label):
    text = (folder / (label + '.log')).read_text(errors='replace')
    matches = re.findall(r'Ran (\d+) tests? in ([\d.]+)s', text)
    if not matches:
        raise RuntimeError('test count missing: ' + label)
    return dict(passed=True, tests=int(matches[-1][0]), seconds=float(matches[-1][1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    job = RepairJob(args.out, 1720)
    try:
        job.check()
        os.chdir(R / 'jobs')
        job.run([sys.executable, '-m', 'unittest', '-q', 'test_select_games_candidate',
                 'test_prepare_games_command', 'test_development_eval'], 'game-selector-tests')
        critical = count(args.out, 'game-selector-tests')
        atomic(args.out / 'critical-result.json', dict(complete=True, training_critical_passed=True,
               games_selection=critical, model_or_game_execution=False))
        reporting = {'complete': False}
        try:
            job.run([sys.executable, '-m', 'unittest', '-q', 'test_collect_learning_examples'], 'exporter-tests')
            os.chdir(L)
            job.run([sys.executable, '-m', 'unittest', '-q', 'observer.test_full_policy_reader',
                     'observer.test_full_policy_examples', 'observer.test_argon_reader',
                     'observer.test_argon_examples', 'observer.test_moments',
                     'observer.test_chain_reader', 'observer.test_reader'], 'observer-tests')
            for name in ('chain.js', 'transfer.js', 'app.js'):
                source = ('ObjC.import("Foundation");var text=$.NSString.stringWithContentsOfFileEncodingError('
                          + json.dumps(str(L / 'observer/static' / name))
                          + ',$.NSUTF8StringEncoding,null);new Function(ObjC.unwrap(text));"parsed";')
                job.run(['/usr/bin/osascript', '-l', 'JavaScript', '-e', source], 'syntax-' + name)
            reporting = dict(complete=True, observer=count(args.out, 'observer-tests'),
                             exporter=count(args.out, 'exporter-tests'),
                             javascript_syntax='all three parsed only')
        except RuntimeError as exc:
            job.check()
            reporting['reason'] = str(exc)
            atomic(args.out / 'REPORTING_FAILED.json', reporting)
        job.check()
        atomic(args.out / 'result.json', dict(complete=True,
               training_critical_passed=True, games_selection=critical, reporting=reporting,
               model_or_game_execution=False, deck_mutations=False, promotion=False))
    except BaseException as exc:
        atomic(args.out / 'FAILED.json', dict(complete=False, reason=str(exc), promotion=False))
        raise
    finally:
        job.close()


if __name__ == '__main__':
    main()
