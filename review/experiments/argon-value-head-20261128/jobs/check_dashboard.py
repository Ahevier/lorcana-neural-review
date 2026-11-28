#!/usr/bin/env python3
"""Check only the approved observer readers and JavaScript syntax; no models."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
from run_native import RepairJob, atomic, L


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    job = RepairJob(args.out, 300)
    try:
        job.check()
        os.chdir(L)
        job.run([sys.executable, '-m', 'unittest', '-q', 'observer.test_full_policy_reader',
                 'observer.test_argon_reader'], 'reader-tests')
        log = (args.out / 'reader-tests.log').read_text(errors='replace')
        counts = re.findall(r'Ran (\d+) tests? in ([\d.]+)s', log)
        if not counts:
            raise RuntimeError('focused observer test count missing')
        source = ('ObjC.import("Foundation");var text=$.NSString.stringWithContentsOfFileEncodingError('
                  + json.dumps(str(L / 'observer/static/chain.js'))
                  + ',$.NSUTF8StringEncoding,null);new Function(ObjC.unwrap(text));"parsed";')
        job.run(['/usr/bin/osascript', '-l', 'JavaScript', '-e', source], 'chain-syntax')
        job.check()
        atomic(args.out / 'result.json', dict(complete=True, passed=True,
               tests=int(counts[-1][0]), syntax_parsed=True,
               model_or_game_execution=False, training_updates=0, promotion=False))
    except BaseException as exc:
        atomic(args.out / 'FAILED.json', dict(complete=False, reason=str(exc), promotion=False))
        raise
    finally:
        job.close()


if __name__ == '__main__':
    main()
