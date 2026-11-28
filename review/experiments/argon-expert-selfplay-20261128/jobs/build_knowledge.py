#!/usr/bin/env python3
"""Only eight auditor tests/build,61 wrapper contracts and saved-game replay."""
import argparse,json,os,re,shutil,sys
from pathlib import Path
from resource_budget import BudgetJob
from run_native import R,L,atomic,sha
W=L/'worktrees/argon-full-policy-20261128'
M=R/'inputs/source-manifest-knowledge.json'
BASE=R/'inputs/source-manifest.json'

def check():
    m=json.loads(M.read_text());base=json.loads(BASE.read_text());mapping={v['file']:v['sha256']for v in m['files']}
    assert len(mapping)==779 and len(base['files'])==778
    for e in base['files']:assert mapping[e['file']]==e['sha256']
    for e in m['files']:assert sha(W/e['file'])==e['sha256'],e['file']
    build=json.loads((R/'outputs/build-checks-001/result.json').read_text())
    for e in build['binaries']:assert sha(e['path'])==e['sha256']
    assert sha(L/'planner/runs/argon-repair-20261128/bin/eval_games')=='b1523f093479911282fd75e4adc851432ea893518875b84bc4bd179b75f074af'

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False);job=BudgetJob(a.out,550,category='preparation')
    try:
        job.check();check();rust=L/'tools/rust-1.83.0/bin';os.environ.update(CARGO_HOME=str(L/'tools/cargo-home'),RUSTC=str(rust/'rustc'),CARGO_NET_OFFLINE='true',CARGO_TERM_COLOR='never');os.chdir(W)
        job.run([str(rust/'rustc'),'--version'],'compiler-identity')
        opts=['--release','--offline','--locked','-p','lorcana-planner','-j','4','--bin','chain_eval_knowledge']
        job.run([str(rust/'cargo'),'test',*opts,'--','--test-threads=4','--nocapture'],'auditor-tests')
        counts=re.findall(r'test result: ok\. (\d+) passed; (\d+) failed;',(a.out/'auditor-tests.log').read_text(errors='replace'));assert counts==[('8','0')],counts
        job.run([str(rust/'cargo'),'build',*opts],'auditor-release');check()
        binary=R/'bin/chain_eval_knowledge';assert not binary.exists();shutil.copy2(W/'target/release/chain_eval_knowledge',binary)
        compiler=dict(rustc=str(rust/'rustc'),rustc_sha256=sha(rust/'rustc'),cargo=str(rust/'cargo'),cargo_sha256=sha(rust/'cargo'),version_log=str(a.out/'compiler-identity.log'),version_log_sha256=sha(a.out/'compiler-identity.log'),profile='release (opt-level 3)')
        atomic(a.out/'build-result.json',dict(complete=True,tests=8,binaries=[dict(path=str(binary),sha256=sha(binary))],source_manifest=dict(path=str(M),sha256=sha(M)),compiler=compiler,unchanged_prior_source_files=778,model_execution=False,new_games=0,training_updates=0))
        r4=L/'planner/runs/argon-value-head-20261128';control=R/'outputs/knowledge-control-001'
        job.run([binary,'--tasks',r4/'outputs/gate-00/tasks.jsonl','--eval-dir',r4/'outputs/gate-00/native','--out',control],'saved-game-control')
        audit=json.loads((control/'result.json').read_text());assert audit['complete'] and audit['valid'] and audit['games']==audit['expected_games']==audit['verified_games']==336
        assert all(audit[k]==0 for k in ['knowledge_failures','games_with_knowledge_failures','replay_failures','missing','extra','duplicates','errors'])
        os.chdir(R/'jobs')
        job.run([sys.executable,'-m','unittest','-q','test_fit_validation','test_select_games_candidate','test_development_eval','test_runtime_composition','test_strength_eval','test_replay_knowledge'],'adapter-tests')
        tests=re.findall(r'Ran (\d+) tests? in ([\d.]+)s',(a.out/'adapter-tests.log').read_text(errors='replace'));assert tests and int(tests[-1][0])==61,tests
        job.check();check();atomic(a.out/'result.json',dict(complete=True,passed=True,native_tests=8,adapter_tests=61,binaries=[dict(path=str(binary),sha256=sha(binary))],source_manifest=dict(path=str(M),sha256=sha(M)),compiler=compiler,control=dict(path=str(control/'result.json'),sha256=sha(control/'result.json')),unchanged_prior_source_files=778,model_execution=False,new_games=0,training_updates=0,promotion=False))
    except BaseException as e:
        atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),promotion=False));raise
    finally:job.close()

if __name__=='__main__':main()
