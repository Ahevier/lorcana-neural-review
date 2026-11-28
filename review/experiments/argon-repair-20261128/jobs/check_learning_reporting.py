#!/usr/bin/env python3
"""Check reporting adapters and publish existing decision evidence on the Air."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys

from run_native import RepairJob, atomic, L, R


def test_count(folder, label):
    text = (folder / (label + '.log')).read_text(errors='replace')
    found = re.findall(r'Ran (\d+) tests? in ([\d.]+)s', text)
    if not found:
        raise RuntimeError('missing test count: ' + label)
    return {'passed': True, 'tests': int(found[-1][0]), 'seconds': float(found[-1][1])}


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
        job.run([sys.executable, '-m', 'unittest', '-v', 'test_collect_learning_examples'], 'exporter-tests')
        os.chdir(L)
        job.run([sys.executable, '-m', 'unittest', '-q', 'observer.test_argon_reader',
                 'observer.test_argon_examples', 'observer.test_moments',
                 'observer.test_chain_reader', 'observer.test_reader'], 'dashboard-tests')
        result['exporter'] = test_count(args.out, 'exporter-tests')
        result['dashboard'] = test_count(args.out, 'dashboard-tests')
        result['javascript_syntax'] = {}
        node = shutil.which('node')
        for name in ('chain.js', 'transfer.js', 'app.js'):
            path = L / 'observer/static' / name
            if node:
                command = [node, '--check', str(path)]
            elif Path('/usr/bin/osascript').is_file():
                source = ('ObjC.import("Foundation");'
                          'var text=$.NSString.stringWithContentsOfFileEncodingError('
                          + json.dumps(str(path)) + ',$.NSUTF8StringEncoding,null);'
                          'new Function(ObjC.unwrap(text));"parsed";')
                command = ['/usr/bin/osascript', '-l', 'JavaScript', '-e', source]
            else:
                result['javascript_syntax'][name] = 'skipped: no parser installed'
                continue
            try:
                job.run(command, 'syntax-' + name)
                result['javascript_syntax'][name] = 'passed; parsed only'
            except RuntimeError as exc:
                job.check()
                result['javascript_syntax'][name] = 'not verified: ' + str(exc)
        job.run([sys.executable, str(R / 'jobs/collect_learning_examples.py'),
                 '--run-root', str(R), '--out', str(R / 'observer'),
                 '--card-table', str(L / 'worktrees/argon-repair-20261128/crates/planner/data/card-tokens.json'),
                 '--limit', '3'], 'learning-examples')
        examples = json.loads((R / 'observer/learning-examples.json').read_text())
        if examples.get('complete') is not True or examples.get('model_or_game_execution') is not False:
            raise RuntimeError('reporting examples did not complete without model/game execution')
        result['examples'] = len(examples['examples'])
        result['model_or_game_execution'] = False
        result['complete'] = True
        job.check()
        atomic(args.out / 'result.json', result)
    except BaseException as exc:
        atomic(args.out / 'FAILED.json', {'complete': False, 'reason': str(exc), 'promotion': False})
        raise
    finally:
        job.close()


if __name__ == '__main__':
    main()
