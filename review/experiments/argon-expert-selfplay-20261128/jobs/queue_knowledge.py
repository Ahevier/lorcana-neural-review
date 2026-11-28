#!/usr/bin/env python3
"""Queue only the approved post-corpus audit build/contracts/saved-game check."""
from pathlib import Path
import json,subprocess,sys
from run_native import R,L,sha
from resource_budget import resource_snapshot

def load(p):return json.loads(Path(p).read_text())
def main():
    assert load(R/'driver/COMPLETE.json')['games']==768
    assert load(R/'outputs/aggregate-checks-001/result.json')['complete']
    assert not resource_snapshot()['active_jobs']
    m=R/'inputs/source-manifest-knowledge.json';manifest=load(m);assert len(manifest['files'])==779
    audit=Path(manifest['source_root'])/'crates/planner/src/bin/chain_eval_knowledge.rs'
    assert sha(audit)=='6d4b9f9b8a109eb9e746a91103e2048e3fb82a2f4af61d758a0bdf5bd346bc37'
    job='r5-041-knowledge-build-checks';bundle=R/'prepared-requests'/job;bundle.mkdir(exist_ok=False)
    resource=bundle/'resource.json';resource.write_text(json.dumps(dict(format='lorcana-expert-resource-job/1',job_id=job,category='preparation',max_seconds=600),indent=2)+'\n')
    names=['build_knowledge.py','teacher_check.py','development_eval.py','fit_validation.py','select_games_candidate.py','strength_eval.py','replay_knowledge.py','test_fit_validation.py','test_select_games_candidate.py','test_development_eval.py','test_runtime_composition.py','test_strength_eval.py','test_replay_knowledge.py','fit_expert.py','aggregate_expert.py','resource_budget.py','run_native.py','lifecycle.py','launch.py','queue_knowledge.py']
    pins=[resource,m,audit,R/'outputs/build-checks-001/result.json',R/'outputs/helper-checks-001/result.json',R/'outputs/aggregate-checks-001/result.json',R/'inputs/source-manifest.json',R/'bin/chain_expert_selfplay',R/'bin/cardnet_train',L/'tools/rust-1.83.0/bin/cargo',L/'tools/rust-1.83.0/bin/rustc',L/'planner/runs/argon-value-head-20261128/jobs/fit_validation.py',L/'planner/runs/argon-repair-20261128/jobs/collect_learning_examples.py']+[R/'jobs'/n for n in names]
    r4=L/'planner/runs/argon-value-head-20261128/outputs/gate-00';pins.append(r4/'tasks.jsonl');pins.extend(p for p in (r4/'native').iterdir()if p.is_file())
    request=dict(id=job,kind='read_only',argv=[sys.executable,str(R/'jobs/build_knowledge.py'),'--out',str(R/'outputs/knowledge-build-checks-001')],cwd=str(R/'jobs'),timeout_seconds=600,immutable_paths=sorted(set(map(str,pins))),source_manifest=str(R/'inputs/source-manifest.json'),deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
    p=bundle/'request.json';p.write_text(json.dumps(request,indent=2,sort_keys=True)+'\n');subprocess.run([sys.executable,str(R/'jobs/launch.py'),'--request',str(p)],check=True)

if __name__=='__main__':main()
