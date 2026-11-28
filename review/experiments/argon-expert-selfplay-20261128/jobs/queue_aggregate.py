#!/usr/bin/env python3
"""Queue only the authorized exact corpus aggregation after all24 originals."""
from pathlib import Path
import json,subprocess,sys
from run_native import R,L,sha
from resource_budget import resource_snapshot

def load(p):return json.loads(Path(p).read_text())
def main():
    complete=load(R/'driver/COMPLETE.json');assert complete['complete'] and complete['games']==768 and len(complete['shards'])==24
    snapshot=resource_snapshot();assert not snapshot['active_jobs']
    for row in snapshot['jobs']:
        if '-collection-'in row['job_id']:assert row['outcome']=='complete'
    pins=[R/'PLAN.md',R/'SELECTION.md',R/'DATA_CONTRACT.md',R/'inputs/source-manifest.json',R/'inputs/production-command-map.json',R/'driver/COMPLETE.json',R/'tasks/production/all.jsonl',R/'tasks/production/manifest.json',R/'outputs/helper-checks-001/result.json',L/'planner/runs/argon-repair-20261128/jobs/collect_learning_examples.py']
    pins +=[R/'jobs'/n for n in ['run_aggregate.py','aggregate_expert.py','resource_budget.py','run_native.py','lifecycle.py','launch.py','queue_aggregate.py']]
    for i in range(24):
        native=R/'data/collection'/('shard-{:03}'.format(i));run=load(native/'run.json');summary=load(native/'summary.json')
        assert run['complete'] and summary['complete'] and summary['valid'] and summary['games']==32
        pins.extend([native/'run.json',native/'summary.json'])
        for f in run['record_files']+run['game_files']:assert sha(f['path'])==f['sha256'];pins.append(Path(f['path']))
    job='r5-040-aggregate';bundle=R/'prepared-requests'/job;bundle.mkdir(exist_ok=False)
    resource=bundle/'resource.json';resource.write_text(json.dumps(dict(format='lorcana-expert-resource-job/1',job_id=job,category='preparation',max_seconds=360),indent=2)+'\n');pins.append(resource)
    request=dict(id=job,kind='read_only',argv=[sys.executable,str(R/'jobs/run_aggregate.py'),'--out',str(R/'outputs/aggregate-checks-001')],cwd=str(R/'jobs'),timeout_seconds=360,immutable_paths=sorted(set(map(str,pins))),source_manifest=str(R/'inputs/source-manifest.json'),deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
    p=bundle/'request.json';p.write_text(json.dumps(request,indent=2,sort_keys=True)+'\n');subprocess.run([sys.executable,str(R/'jobs/launch.py'),'--request',str(p)],check=True)

if __name__=='__main__':main()
