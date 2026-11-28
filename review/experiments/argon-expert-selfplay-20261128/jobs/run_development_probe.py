#!/usr/bin/env python3
"""Pinned frozen SELF-critic proof probe under R5 cumulative development caps."""
import argparse,json
from pathlib import Path
from resource_budget import BudgetJob
from run_native import R,L,sha,atomic
from teacher_check import PROBE_BIN,G8,ENC

def flag(argv,name):
    found=[i for i,v in enumerate(argv)if v==name]
    if len(found)!=1 or found[0]+1>=len(argv):raise ValueError('ambiguous probe flag: '+name)
    return argv[found[0]+1]

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--command',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--max-seconds',type=int,default=45);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    command=json.loads(a.command.read_text());argv=command.get('argv',[]);pins=command.get('input_hashes',{})
    if command.get('format')!='lorcana-argon-native-command/1' or command.get('resource_category')!='development':raise ValueError('wrong explicit probe command')
    for name in ['deck_mutations','deck_search','promote','automatic_long_run']:
        if command.get(name)is not False:raise ValueError('probe side effect: '+name)
    if not argv or Path(argv[0]).resolve()!=PROBE_BIN.resolve() or sha(PROBE_BIN)!='3705ec95645efa1834cdc1a97da72aae82265538c2d19cb822c61df59101499c':raise ValueError('only frozen actual SELF-critic probe is allowed')
    cases=L/'planner/runs/argon-repair-20261128/inputs/development-cases.jsonl';manifest=json.loads(Path(str(cases)+'.manifest.json').read_text())
    for name,expected in [('--cases',str(cases)),('--g8',str(G8)),('--encoder',str(ENC)),('--original-source',manifest['original_source']['directory']),('--shard-index','0'),('--shards','1'),('--max-seconds','30')]:
        if flag(argv,name)!=expected:raise ValueError('fixed probe argument differs: '+name)
    if pins.get(str(PROBE_BIN.resolve()))!=sha(PROBE_BIN):raise ValueError('probe binary missing its own pin')
    for value in argv:
        path=Path(value)
        if path.is_absolute() and path.is_file():
            if pins.get(str(path.resolve()))!=sha(path):raise ValueError('unbound probe file argument')
            if path.suffix=='.json':
                header=json.loads(path.read_text())
                if isinstance(header,dict)and isinstance(header.get('bin'),str):
                    name=header['bin']
                    if Path(name).name!=name or pins.get(str(path.with_name(name).resolve()))!=header.get('bin_sha256'):raise ValueError('unbound or unsafe model sidecar')
    def verify():
        for name,h in pins.items():
            path=Path(name)
            if not path.is_absolute()or path.is_symlink()or sha(path)!=h:raise ValueError('probe input changed: '+name)
    verify();job=BudgetJob(a.out,a.max_seconds,category='development')
    try:
        job.check();job.run(argv,'native');verify();job.check()
        atomic(a.out/'result.json',dict(format='lorcana-argon-native-stage/1',complete=True,command=str(a.command.resolve()),command_sha256=sha(a.command),binary_sha256=sha(PROBE_BIN),stage=command['stage'],deck_mutations=False,deck_search=False,promotion=False,automatic_long_run=False))
    except BaseException as e:
        atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),promotion=False));raise
    finally:job.close()

if __name__=='__main__':main()
