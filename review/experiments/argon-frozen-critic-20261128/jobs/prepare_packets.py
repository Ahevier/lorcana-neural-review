#!/usr/bin/env python3
"""Prepare only the fixed R6 nine-job follow-up; never queue or run players."""
import importlib.util,json
from pathlib import Path
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/argon-frozen-critic-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128'
PY=Path('/Users/alexhevier/.local/share/lorcana-python/3.13.3/bin/python3.13')
def module(name,path):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
D=module('r6_packet_development',R/'jobs/development_eval.py');F=D.F
sha,load=D.sha,D.load
def artifact(p):return dict(path=str(Path(p).resolve()),sha256=sha(p))
def write(p,v):
    p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():raise FileExistsError(str(p))
    p.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')
def add(pins,p):pins[str(Path(p).resolve())]=sha(p)
def refs(pins,v):
    if isinstance(v,dict):
        if isinstance(v.get('path'),str) and isinstance(v.get('sha256'),str):
            add(pins,v['path']);assert pins[str(Path(v['path']).resolve())]==v['sha256']
        for child in v.values():refs(pins,child)
    elif isinstance(v,list):
        for child in v:refs(pins,child)
def main():
    checked=load(R/'outputs/focused-checks-001/result.json');assert checked['complete'] and checked['passed'] and checked['tests']==14
    activation=D.activation();decision=D.r5_result();D.fixed_tasks()
    binding=F.runtime_core_binding();snapshot=D.resource_snapshot(root=R5)
    assert not snapshot['active_jobs'] and snapshot['remaining_category_seconds']['development']>=650 and snapshot['remaining_global_seconds']>=650
    baseline=R/'inputs/resource-before-evaluation.json';write(baseline,snapshot)
    # Narrow declared-manifest comparison, not another trajectory inventory.
    oldpath=R5/'inputs/production-overlap-check.json';old=load(oldpath);ranges=list(old['historical_ranges'])
    for folder in [R5/'tasks/production',R5/'tasks/development',R5/'tasks/gate',R5/'tasks/confirmation']:
        p=folder/'manifest.json';m=load(p);ranges.append(dict(path=str(p),sha256=sha(p),seed_range=m['seed_range']))
    fresh=[]
    for phase in ('gate','confirmation'):
        p=R/'tasks'/phase/'manifest.json';m=load(p);a,b=m['seed_range'];hits=[]
        for oldrange in ranges:
            assert sha(oldrange['path'])==oldrange['sha256']
            x,y=oldrange['seed_range']
            if max(a,x)<=min(b,y):hits.append(oldrange)
        assert not hits
        fresh.append(dict(phase=phase,manifest=artifact(p),tasks=artifact(p.with_name('all.jsonl')),seed_range=[a,b],overlaps=[]))
    overlap=R/'inputs/qualification-overlap-check.json'
    write(overlap,dict(complete=True,scope='66 historical declared ranges in prior R5 report plus4 exact R5 production/evaluation manifests; no trajectory scan',historical_report=artifact(oldpath),ranges_checked=len(ranges),fresh=fresh,reused_development_exception=artifact(D.TASKS),games_run=0))
    common={}
    for p in binding['input_paths']:add(common,p)
    refs(common,decision)
    for p in [PY,Path(__file__),R/'jobs/development_eval.py',R/'jobs/frozen_probe.py',R/'jobs/select_games_candidate.py',R/'PLAN.md',R/'SELECTION.md',R/'FROZEN_PROBE_BINDING.md',R/'inputs/activation.json',R/'inputs/core-runtime-binding.json',R/'outputs/focused-checks-001/result.json',D.TASKS,D.MANIFEST,baseline,overlap,R5/'jobs/launch.py',R5/'jobs/resource_budget.py',R5/'jobs/lifecycle.py']:
        add(common,p)
    models=[dict(tag='parent',passes=None,net=str(D.D5.ORIGINAL_V6),fit=None,identity=D.S.model_identity(D.D5.ORIGINAL_V6,D.ENC))]
    for passes in (1,4,12):
        fit=R5/'outputs'/f'fit-pass{passes:02}-check/result.json';v=D.V5.read_fit(fit,D.ENC)
        models.append(dict(tag=f'pass{passes:02}',passes=passes,net=v['identity']['net_file'],fit=str(fit),identity=v['identity']))
    rows=[]
    for i,m in enumerate(models):
        job=f'r5-r6-{10+i:03}-development-{m["tag"]}';b=R5/'prepared-requests'/job;b.mkdir(exist_ok=False)
        resource=b/'resource.json';write(resource,dict(format='lorcana-expert-resource-job/1',job_id=job,category='development',max_seconds=150))
        pins=dict(common);add(pins,resource);out=R/'outputs'/f'development-{m["tag"]}'
        argv=[str(PY),str(R/'jobs/development_eval.py'),'eval','--out',str(out),'--candidate',m['net']]
        if m['fit']:argv.extend(['--fit-result',m['fit']])
        request=dict(id=job,kind='evaluation',argv=argv,cwd=str(R/'jobs'),timeout_seconds=150,immutable_paths=sorted(pins),source_manifest=str(R5/'inputs/source-manifest.json'),deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
        rp=b/'request.json';write(rp,request)
        rows.append(dict(kind='development',job=job,tag=m['tag'],passes=m['passes'],identity=m['identity'],request=artifact(rp),resource=artifact(resource),wrapper_output=str(out),games=384,max_seconds=150,native_argv=list(map(str,D.eval_command(Path(m['net']),out/'native')))))
    g8=dict(tag='g8',passes=None,net=str(D.G8),fit=None,identity=D.S.model_identity(D.G8,D.ENC))
    for i,m in enumerate([g8,*models]):
        job=f'r5-r6-{20+i:03}-proof-{m["tag"]}';b=R5/'prepared-requests'/job;b.mkdir(exist_ok=False)
        resource=b/'resource.json';write(resource,dict(format='lorcana-expert-resource-job/1',job_id=job,category='development',max_seconds=10))
        cp=b/'command.json';native=R/'outputs'/f'proof-{m["tag"]}';wrapper=R/'outputs'/f'proof-{m["tag"]}-check'
        command=F.prepare_command(Path(m['net']),cp,native,resource,job)
        pins=dict(common)
        for path,h in command['input_hashes'].items():add(pins,path);assert pins[str(Path(path).resolve())]==h
        add(pins,cp);add(pins,resource)
        request=dict(id=job,kind='evaluation',argv=[str(PY),str(R/'jobs/frozen_probe.py'),'eval','--command',str(cp),'--out',str(wrapper)],cwd=str(R/'jobs'),timeout_seconds=10,immutable_paths=sorted(pins),source_manifest=str(R5/'inputs/source-manifest.json'),deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
        rp=b/'request.json';write(rp,request)
        rows.append(dict(kind='proof',job=job,tag=m['tag'],passes=m['passes'],identity=m['identity'],command=artifact(cp),request=artifact(rp),resource=artifact(resource),wrapper_output=str(wrapper),native_output=str(native),cases=179,max_seconds=10,native_argv=command['argv']))
    out=R/'inputs/evaluation-command-map.json'
    write(out,dict(format='lorcana-frozen-critic-evaluation-packet-map/1',complete=True,prepared=True,launched=False,commands=rows,
        total_declared_development_seconds=650,actual_resource_baseline=artifact(baseline),activation=artifact(R/'inputs/activation.json'),binding=artifact(R/'inputs/core-runtime-binding.json'),
        reused_development_tasks=artifact(D.TASKS),manifest=artifact(D.MANIFEST),candidate_critic='originalG8',mulligan='originalG8',game_binary=artifact(D.BIN),probe_binary=artifact(F.PROBE_BINARY),auditor_binary=artifact(D.AUDIT_BIN),
        expected_development_games=1536,expected_proof_models=5,proof_cases_per_model=179,qualification_overlap=artifact(overlap),deck_mutations=False,promotion=False))
    print(json.dumps(dict(prepared=True,launched=False,map=artifact(out),jobs=[x['job']for x in rows],baseline_remaining_development=snapshot['remaining_category_seconds']['development']),indent=2))
if __name__=='__main__':main()
