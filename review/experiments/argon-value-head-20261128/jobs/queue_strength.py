#!/usr/bin/env python3
"""Queue only an explicitly authorized frozen strength phase; never follow on."""
import argparse,json,subprocess,sys
from pathlib import Path
from prepare_learning_command import R,sha,load

def artifact_paths(value,paths):
    if isinstance(value,dict):
        if isinstance(value.get('path'),str) and isinstance(value.get('sha256'),str):
            p=Path(value['path']).resolve();assert sha(p)==value['sha256'];paths.add(p)
        for v in value.values():artifact_paths(v,paths)
    elif isinstance(value,list):
        for v in value:artifact_paths(v,paths)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('stage',choices=['eval','score'])
    p.add_argument('--phase',required=True,choices=['gate','confirmation'])
    a=p.parse_args()
    selection=load(R/'analysis/selected-candidate.json')
    assert selection['status']=='selected' and selection['valid'] and selection['complete']
    model=Path(selection['candidate']['net_file'])
    model_bin=model.with_name(load(model)['bin'])
    fitcmd=load(selection['fit']['command']['path'])
    paths={Path(k) for k in fitcmd['input_hashes']}
    paths.update([model,model_bin])
    for name,h in fitcmd['input_hashes'].items():assert sha(name)==h
    artifact_paths(selection,paths)
    paths.update([Path(__file__).resolve(),R/'analysis/selected-candidate.json',R/'jobs/strength_eval.py',R/'outputs/strength-support-checks-001/result.json',R/'tasks'/a.phase/'all.jsonl',R/'tasks'/a.phase/'manifest.json'])
    if a.phase=='confirmation':
        score=load(R/'analysis/gate-score.json');assert score['passed'] is True and score['candidate']==selection['candidate']
        paths.add(R/'analysis/gate-score.json')
    base=22 if a.phase=='gate' else 35
    jobs=[]
    if a.stage=='eval':
        for i in range(12):
            name='r4-{:03}-{}-{:02}'.format(base+i,a.phase,i)
            out=R/'outputs'/('{}-{:02}'.format(a.phase,i));assert not out.exists()
            argv=[sys.executable,str(R/'jobs/strength_eval.py'),'eval','--phase',a.phase,'--candidate',str(model),'--shard',str(i),'--shards','12','--out',str(out)]
            jobs.append((name,argv,set(paths)))
    else:
        for i in range(12):
            folder=R/'outputs'/('{}-{:02}'.format(a.phase,i))
            meta=load(folder/'result.json');assert meta['complete'] is True and meta['games']==336
            assert meta['candidate']==selection['candidate'] and meta['shard']==i
            paths.update(p for p in folder.rglob('*') if p.is_file())
        name='r4-{:03}-{}-score'.format(base+12,a.phase)
        out=R/'outputs'/(a.phase+'-score-check');assert not out.exists()
        argv=[sys.executable,str(R/'jobs/strength_eval.py'),'score','--phase',a.phase,'--candidate',str(model),'--shards','12','--out',str(out)]
        jobs.append((name,argv,paths))
    for name,argv,pins in jobs:
        bundle=R/'prepared-requests'/name;bundle.mkdir(exist_ok=False)
        request=dict(id=name,kind='evaluation',argv=argv,cwd=str(R/'jobs'),timeout_seconds=1800,immutable_paths=sorted(str(p.resolve()) for p in pins),source_manifest=str(R/'inputs/runtime-source-manifest.json'),deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
        rp=bundle/'request.json';rp.write_text(json.dumps(request,indent=2,sort_keys=True)+'\n')
        subprocess.run([sys.executable,str(R/'jobs/launch.py'),'--request',str(rp)],check=True)

if __name__=='__main__':main()
