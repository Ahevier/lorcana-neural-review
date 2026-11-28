#!/usr/bin/env python3
"""The frozen native-command checks with in-process cumulative R5 budgets."""
import argparse,json
from pathlib import Path
from resource_budget import BudgetJob
from run_native import R,sha,atomic,validate_command

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--command',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--max-seconds',type=int,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    command=json.loads(a.command.read_text());argv,binary,pins=validate_command(command)
    if command.get('resource_category')!='collection':raise ValueError('this entrypoint permits only declared expert collection')
    def verify():
        for name,h in pins.items():
            path=Path(name)
            if not path.is_absolute() or path.is_symlink() or sha(path)!=h:raise ValueError('native input changed: '+name)
    verify();job=BudgetJob(a.out,a.max_seconds,category='collection')
    try:
        job.check();job.run(argv,'native');verify();job.check()
        atomic(a.out/'result.json',dict(format='lorcana-argon-native-stage/1',complete=True,command=str(a.command.resolve()),command_sha256=sha(a.command),binary_sha256=sha(binary),stage=command['stage'],resource_category='collection',deck_mutations=False,deck_search=False,promotion=False,automatic_long_run=False))
    except BaseException as e:
        atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),promotion=False));raise
    finally:job.close()

if __name__=='__main__':main()
