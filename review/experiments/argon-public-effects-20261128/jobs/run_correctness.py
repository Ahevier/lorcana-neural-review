"""Execute a pinned correctness-only command plan inside the existing Air supervisor.

No model fitting, match campaign, deck mutation/search, or promotion is supported.
The plan and source are pinned at queue claim and rechecked by the supervisor.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import sys
import time

from resource_budget import BudgetJob, R, L, sha

SOURCE=L/'worktrees/argon-public-effects-20261128'
CARGO=L/'tools/rust-1.83.0/bin/cargo'
MANIFEST=R/'tool/Cargo.toml'
TARGET=R/'target'


def atomic(path, value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix(path.suffix+'.tmp')
    temporary.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n');temporary.replace(path)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    plan=json.loads(args.plan.read_text())
    if plan.get('format')!='lorcana-public-effects-correctness-plan/1':raise ValueError('wrong correctness plan')
    for flag in ('deck_mutations','deck_search','training','promotion','automatic_long_run'):
        if plan.get(flag) is not False:raise ValueError(flag+' must be false')
    seconds=plan['max_seconds'];category=plan['category']
    args.out.mkdir(parents=True,exist_ok=False)
    job=BudgetJob(args.out,seconds,category=category)
    result=dict(format='lorcana-public-effects-correctness-result/1',complete=False,
        plan=str(args.plan),plan_sha256=sha(args.plan),job_id=job.job,
        deck_mutations=False,deck_search=False,training=False,promotion=False,
        automatic_long_run=False,started_epoch=time.time(),commands=[])
    try:
        for i,command in enumerate(plan['commands']):
            job.check()
            argv=command['argv'];cwd=Path(command['cwd']).resolve()
            if not argv or not all(isinstance(a,str) for a in argv):raise ValueError('invalid argv')
            # Explicit correctness executables only; no generic shell or trainer hook.
            executable=Path(argv[0])
            if cwd!=SOURCE.resolve():raise ValueError('correctness cwd must be the new isolated checkout')
            if executable==CARGO:
                if len(argv)<2 or argv[1] not in {'check','test','run'}:raise ValueError('unapproved cargo operation')
                if argv[1]=='run':
                    if '--manifest-path' not in argv:raise ValueError('acceptance run requires exact manifest')
                    manifest=Path(argv[argv.index('--manifest-path')+1]).resolve()
                    if manifest!=MANIFEST.resolve():raise ValueError('cargo run is restricted to the acceptance tool')
                    if any(x in argv for x in ('--bin','--example','--package','-p')):raise ValueError('acceptance tool entry may not be overridden')
                elif '--manifest-path' in argv and Path(argv[argv.index('--manifest-path')+1]).resolve()!=SOURCE/'Cargo.toml':
                    raise ValueError('check/test manifest must be the new checkout')
            elif executable!=TARGET/'debug/public-effects-acceptance':
                raise ValueError('unapproved correctness executable path')
            env=command.get('env',{})
            if not set(env)<= {'CARGO_TARGET_DIR','RUSTC','CARGO_BUILD_JOBS','RUST_BACKTRACE','CARGO_HOME'}:raise ValueError('unapproved env key')
            if env.get('CARGO_TARGET_DIR')!=str(TARGET):raise ValueError('must use the new isolated target directory')
            os.environ.update({str(k):str(v) for k,v in env.items()})
            os.chdir(cwd)
            label=f'{i+1:02d}-{command["label"]}'
            job.run(argv,label)
            result['commands'].append(dict(label=label,argv=argv,cwd=str(cwd),complete=True))
            atomic(args.out/'result.json',result)
        result['complete']=True
    except BaseException as exc:
        result['error']=f'{type(exc).__name__}: {exc}'
        raise
    finally:
        result['finished_epoch']=time.time();atomic(args.out/'result.json',result);job.close()


if __name__=='__main__':main()
