#!/usr/bin/env python3
"""Run one explicit, pinned native repair stage in the Air supervisor's group."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/argon-full-policy-20261128'
R1=L/'planner/runs/argon-repair-20261128'
CHAIN=L/'planner/runs/air-learning-chain-20261127'
sys.path.insert(0,str(CHAIN/'jobs'))
from lifecycle import LifecycleJob

def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def atomic(p,value):
    p=Path(p);tmp=p.with_name(p.name+'.tmp')
    tmp.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n');tmp.replace(p)

class RepairJob(LifecycleJob):
    def check(self):
        super().check()
        if (R/'STOP').exists() or (R1/'STOP').exists():raise RuntimeError('repair STOP requested')

def validate_command(command):
    if command.get('format')!='lorcana-argon-native-command/1':raise ValueError('wrong explicit-command format')
    for flag in ('deck_mutations','deck_search','promote','automatic_long_run'):
        if command.get(flag) is not False:raise ValueError(flag+' must explicitly be false')
    argv=command.get('argv')
    if not isinstance(argv,list) or not argv or not all(isinstance(v,str) and v for v in argv):raise ValueError('invalid native argv')
    binary=Path(argv[0]).resolve()
    if binary != (R/'bin/chain_full_policy_diagnostic').resolve():
        raise ValueError('command is not the isolated read-only diagnostic binary')
    pinned=command.get('input_hashes')
    if not isinstance(pinned,dict) or not pinned:raise ValueError('explicit native inputs must be pinned')
    if str(binary) not in pinned:raise ValueError('native binary is not explicitly pinned')
    # File arguments and model sidecars are transitive executable inputs, not
    # merely descriptive paths in a command record.
    for value in argv:
        path=Path(value)
        if path.is_absolute() and path.is_file():
            if str(path.resolve()) not in pinned:raise ValueError('file argument is not pinned: '+value)
            if path.suffix=='.json':
                header=json.loads(path.read_text())
                if isinstance(header,dict) and isinstance(header.get('bin'),str):
                    name=header['bin']
                    if Path(name).name!=name:raise ValueError('model sidecar is not a local filename')
                    sidecar=path.with_name(name).resolve()
                    if str(sidecar) not in pinned:raise ValueError('model sidecar is not pinned: '+str(sidecar))
                    if header.get('bin_sha256') is not None and header['bin_sha256']!=pinned[str(sidecar)]:
                        raise ValueError('model header and pinned sidecar hashes differ')
    return argv,binary,pinned

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--command',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--max-seconds',type=int,default=1720)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    command=json.loads(a.command.read_text());argv,binary,pinned=validate_command(command)
    def verify():
        for name,digest in pinned.items():
            path=Path(name)
            if not path.is_absolute() or path.is_symlink() or sha(path)!=digest:raise ValueError('native input changed: '+name)
    verify();job=RepairJob(a.out,a.max_seconds)
    try:
        job.check();job.run(argv,'native');verify()
        # Reporting syntax is checked separately from the diagnostic evidence.
        reporting = {'parsed': False}
        syntax = ('ObjC.import("Foundation");var text=$.NSString.stringWithContentsOfFileEncodingError('
                  + json.dumps(str(L/'observer/static/chain.js'))
                  + ',$.NSUTF8StringEncoding,null);new Function(ObjC.unwrap(text));"parsed";')
        try:
            job.run(['/usr/bin/osascript','-l','JavaScript','-e',syntax],'reporting-chain-syntax')
            reporting['parsed'] = True
        except RuntimeError as exc:
            job.check();reporting['reason'] = str(exc)
            atomic(a.out/'REPORTING_FAILED.json',reporting)
        atomic(a.out/'result.json',{'format':'lorcana-argon-native-stage/1','complete':True,
               'command':str(a.command.resolve()),'command_sha256':sha(a.command),
               'binary_sha256':sha(binary),'stage':command.get('stage'),'reporting_syntax':reporting,
               'deck_mutations':False,'deck_search':False,'promotion':False,'automatic_long_run':False})
    except BaseException as exc:
        atomic(a.out/'FAILED.json',{'complete':False,'reason':str(exc),'promotion':False});raise
    finally:job.close()

if __name__=='__main__':main()
