#!/usr/bin/env python3
"""Air-only bounded wrapper checks; create the collection prerequisite on success."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/air-learning-chain-20261127'
W=L/'worktrees/air-learning-chain-20261127'
J=R/'jobs'

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def main():
    p=argparse.ArgumentParser();p.add_argument('--attempt',default='001');a=p.parse_args()
    assert a.attempt.isdigit() and len(a.attempt)==3
    assert os.environ.get('AIR_LAB_SERVICE_ID') and os.environ.get('AIR_LAB_JOB_ID')
    out=R/'outputs'/('onpolicy-wrapper-checks-attempt-'+a.attempt)
    out.mkdir(parents=True,exist_ok=False)
    marker=R/'outputs/onpolicy-wrapper-checks-001/result.json'
    assert not marker.exists()
    deadline=time.monotonic()+1600
    scripts=['onpolicy_data.py','run_onpolicy_fit.py','test_run_onpolicy_fit.py',
             'run_onpolicy_gate.py','test_run_onpolicy_gate.py','onpolicy_supervised_job.py',
             'test_onpolicy_supervised_job.py','run_route_gate.py','paired_pilot_effect_v2.py']
    files=[J/s for s in scripts]+[Path(__file__),R/'ONPOLICY_REPAIR.md',R/'TEACHER_CONFIRMATION.md',
           W/'crates/planner/src/bin/az_onpolicy_teacher.rs',W/'crates/planner/src/bin/chain_onpolicy_fit.rs']
    builds=[]
    for folder,source in [('onpolicy-collector-build-003','az_onpolicy_teacher.rs'),
                          ('onpolicy-fitter-build-001','chain_onpolicy_fit.rs')]:
        result_path=R/'outputs'/folder/'result.json'
        result=json.loads(result_path.read_text())
        assert result['complete'] is True and result['promotion'] is False
        binary=Path(result['binary']);assert sha(binary)==result['sha256']
        if folder.startswith('onpolicy-collector'):
            manifest=result_path.with_name('build.json');built=json.loads(manifest.read_text())
            assert built['outcome']=='complete' and sha(manifest)==result['build_manifest_sha256']
            source_path=W/'crates/planner/src/bin'/source
            assert built['source'][str(source_path)]==sha(source_path)
        else:
            assert result['source_sha256']==sha(W/'crates/planner/src/bin'/source)
        files += [binary,result_path]
        builds.append({'file':str(result_path),'sha256':sha(result_path),'binary':str(binary),'binary_sha256':sha(binary)})
    frozen={str(f):sha(f) for f in files}
    checks=[]
    try:
        commands=[('wrapper-unit-and-process-tests',[sys.executable,'-m','unittest','-v',
                  'test_run_onpolicy_fit','test_run_onpolicy_gate','test_onpolicy_supervised_job']),
                  ('data-union-and-prerequisite-tests',[sys.executable,str(J/'onpolicy_data.py'),'--self-test'])]
        for name,command in commands:
            with (out/(name+'.log')).open('wb') as f:
                result=subprocess.run(command,cwd=J,stdin=subprocess.DEVNULL,stdout=f,
                                      stderr=subprocess.STDOUT,timeout=max(1,deadline-time.monotonic()))
            checks.append({'name':name,'argv':command,'returncode':result.returncode,'log':str(out/(name+'.log'))})
            assert result.returncode==0, name+' failed'
        assert {str(f):sha(f) for f in files}==frozen
        report={'format':'lorcana-onpolicy-wrapper-checks/1','complete':True,'files':frozen,
                'checks':checks,'producer_builds':builds,'games_started':0,'training_started':False,
                'deck_mutations':False,'promotion':False,'attempt':a.attempt}
        marker.parent.mkdir(parents=True,exist_ok=True)
        temp=marker.with_suffix('.tmp');temp.write_text(json.dumps(report,indent=2));temp.replace(marker)
        print(json.dumps({'complete':True,'checks':len(checks),'marker':str(marker)}),flush=True)
    except BaseException as e:
        (out/'FAILED.json').write_text(json.dumps({'complete':False,'reason':str(e),'checks':checks,
                                                    'files':frozen,'games_started':0},indent=2))
        raise

if __name__=='__main__':main()
