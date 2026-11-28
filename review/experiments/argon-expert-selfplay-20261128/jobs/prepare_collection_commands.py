#!/usr/bin/env python3
"""Prepare all 24 immutable collection commands; never queue or launch."""
import hashlib,json,time
from pathlib import Path
from resource_budget import resource_snapshot
from run_native import R,L,sha

def load(p):return json.loads(Path(p).read_text())
def write(p,v):p.parent.mkdir(parents=True,exist_ok=True);assert not p.exists();p.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')
def main():
    assert load(R/'outputs/preparation-completion-001/result.json')['passed']
    assert load(R/'inputs/production-overlap-check.json')['complete']
    tasks=R/'tasks/production/all.jsonl';manifest=tasks.with_name('manifest.json');m=load(manifest);rows=[json.loads(s)for s in tasks.read_text().splitlines()if s.strip()];assert len(rows)==768 and m['sha256']==sha(tasks)
    snapshot=resource_snapshot();assert not snapshot['active_jobs'];baseline=R/'inputs/resource-baseline-before-collection.json';write(baseline,snapshot)
    old=L/'planner/runs/meta-learning-repair-20261127';r1=L/'planner/runs/argon-repair-20261128';g8=old/'assets/g8/net-008.json';ref=r1/'assets/v6-init/net.json';encoder=old/'assets/encoder.json';binary=R/'bin/chain_expert_selfplay'
    assert sha(binary)=='dbcb7051529ff6c4050ec7eda126ffb99037a849cbf8a4bb5878c0d537ac33eb'
    common={}
    def add(p):p=Path(p).resolve();common[str(p)]=sha(p)
    for p in [binary,R/'bin/cardnet_train',R/'outputs/build-checks-001/result.json',R/'outputs/preparation-completion-001/result.json',R/'outputs/preparation-checks-001/resource-tests.log',R/'DATA_CONTRACT.md',R/'PLAN.md',R/'SELECTION.md',R/'inputs/source-manifest.json',R/'inputs/production-overlap-check.json',baseline,tasks,manifest,old/'data/bank-train.json',encoder,r1/'bin/eval_games',R/'jobs/run_budgeted_native.py',R/'jobs/run_native.py',R/'jobs/lifecycle.py',R/'jobs/resource_budget.py',R/'jobs/launch.py',R/'jobs/prepare_production.py',R/'jobs/check_production_schedule.py',Path(__file__).resolve(),L/'planner/runs/air-learning-chain-20261127/jobs/onpolicy_supervised_job.py']:
        add(p)
    for p in [g8,ref]:add(p);add(p.with_name(load(p)['bin']))
    source=load(R/'inputs/source-manifest.json')
    for e in source['files']:
        p=Path(source['source_root'])/e['file'];assert sha(p)==e['sha256'];add(p)
    commands=[]
    for i in range(24):
        job='r5-{:03}-collection-{:03}'.format(10+i,i);bundle=R/'prepared-requests'/job;bundle.mkdir(exist_ok=False)
        resource=bundle/'resource.json';write(resource,dict(format='lorcana-expert-resource-job/1',job_id=job,category='collection',max_seconds=150,native_max_seconds=120,global_cap_seconds=10800,collection_cap_seconds=3600))
        pins=dict(common);pins[str(resource)]=sha(resource)
        native=R/'data/collection'/('shard-{:03}'.format(i));wrapper=R/'outputs'/('collection-{:03}-check'.format(i));assert not native.exists()and not wrapper.exists()
        argv=[str(binary),'--teacher',str(g8),'--reference-v6',str(ref),'--encoder',str(encoder),'--tasks',str(tasks),'--bank',str(old/'data/bank-train.json'),'--core-manifest',str(R/'inputs/source-manifest.json'),'--out',str(native),'--workers','4','--shard-index',str(i),'--shards','24','--max-plies','3000','--budget-seconds','120']
        command=dict(format='lorcana-argon-native-command/1',stage=job,resource_category='collection',argv=argv,input_hashes=dict(sorted(pins.items())),deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
        cp=bundle/'command.json';write(cp,command)
        request=dict(id=job,kind='evaluation',argv=['/Users/alexhevier/.local/share/lorcana-python/3.13.3/bin/python3.13',str(R/'jobs/run_budgeted_native.py'),'--command',str(cp),'--out',str(wrapper),'--max-seconds','145'],cwd=str(R/'jobs'),timeout_seconds=150,immutable_paths=sorted(pins)+[str(cp)],source_manifest=str(R/'inputs/source-manifest.json'),deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
        rp=bundle/'request.json';write(rp,request)
        ordinals=list(range(i,768,24));assert len(ordinals)==32
        item=dict(job=job,shard=i,shards=24,games=32,task_ordinals=ordinals,game_ids=[rows[k]['game']for k in ordinals],command=dict(path=str(cp),sha256=sha(cp)),request=dict(path=str(rp),sha256=sha(rp)),resource=dict(path=str(resource),sha256=sha(resource)),native_output=str(native),wrapper_output=str(wrapper),input_files=len(pins),queued=False)
        write(bundle/'PREPARED.json',item);commands.append(item)
    ids=[g for c in commands for g in c['game_ids']];assert len(ids)==len(set(ids))==768
    report=dict(format='lorcana-expert-selfplay-production-command-map/1',prepared=True,queued=False,launched=False,source_tasks=dict(path=str(tasks),sha256=sha(tasks)),source_manifest=dict(path=str(manifest),sha256=sha(manifest)),source_core_manifest=dict(path=str(R/'inputs/source-manifest.json'),sha256=sha(R/'inputs/source-manifest.json')),resource_baseline=dict(path=str(baseline),sha256=sha(baseline)),baseline_seconds=snapshot['total_seconds'],global_cap_seconds=10800,collection_cap_seconds=3600,native_seconds_per_shard=120,outer_seconds_per_shard=150,workers=4,shards=24,expected_games=768,exact_once_task_ids=True,operational_batches=[list(range(8)),list(range(8,24))],commands=commands,all768_required_before_fit=True,training_updates=0,deck_mutations=False,deck_search=False,promotion=False,automatic_long_run=False)
    write(R/'inputs/production-command-map.json',report)
    print(json.dumps({k:v for k,v in report.items()if k!='commands'},indent=2,sort_keys=True))

if __name__=='__main__':main()
