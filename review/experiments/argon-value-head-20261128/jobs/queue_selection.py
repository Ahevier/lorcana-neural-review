#!/usr/bin/env python3
"""Queue the single fixed R4 game-first selection only after the full finite set."""
from pathlib import Path
import json,subprocess,sys
from prepare_learning_command import R,sha,load

def write(p,v):p.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')

def main():
    job='r4-021-game-selection'
    fit=R/'outputs/fit-001/result.json'
    parent=R/'outputs/development-parent/result.json'
    args=[sys.executable,str(R/'jobs/prepare_learning_command.py'),'select','--id',job,'--fit-result',str(fit),'--fit-wrapper',str(R/'outputs/fit-001-check'),'--g8-probe',str(R/'outputs/probe-g8-00-check'),'--initial-probe',str(R/'outputs/probe-parent-00-check'),'--initial-games-score',str(parent)]
    for a in load(fit)['admissible_snapshots']:
        tag='step{:04}'.format(a['step'])
        args+=['--snapshot-probe',str(R/'outputs'/('probe-'+tag+'-00-check')),'--snapshot-games-score',str(R/'outputs'/('development-'+tag)/'result.json')]
    # The preparer and selector independently require all six archives and both
    # complete controls; no missing candidate or failed model can be skipped.
    subprocess.run(args,check=True)
    b=R/'prepared-requests'/job;rp=b/'request.json';req=load(rp)
    req['source_manifest']=str(R/'inputs/runtime-source-manifest.json')
    req['immutable_paths']=sorted(set(req['immutable_paths']+[str(Path(__file__).resolve()),str(R/'outputs/interface-checks-002/result.json'),str(R/'outputs/strength-support-checks-001/result.json')]))
    write(rp,req)
    pp=b/'PREPARED.json';prepared=load(pp);prepared.update(request_sha256=sha(rp),source_manifest=req['source_manifest']);write(pp,prepared)
    subprocess.run([sys.executable,str(R/'jobs/launch.py'),'--request',str(rp)],check=True)

if __name__=='__main__':main()
