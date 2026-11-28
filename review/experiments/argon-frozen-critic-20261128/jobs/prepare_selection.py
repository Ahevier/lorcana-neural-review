#!/usr/bin/env python3
"""Prepare only the fixed R6 selector from nine complete actual artifacts."""
import importlib.util,json
from pathlib import Path
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-frozen-critic-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128'
PY=Path('/Users/alexhevier/.local/share/lorcana-python/3.13.3/bin/python3.13')
s=importlib.util.spec_from_file_location('r6_selection_packet_dev',R/'jobs/development_eval.py');D=importlib.util.module_from_spec(s);s.loader.exec_module(D)
F,V=D.F,D.V5;sha,load=D.sha,D.load
def artifact(p):return dict(path=str(Path(p).resolve()),sha256=sha(p))
def write(p,v):
    p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():raise FileExistsError(str(p))
    p.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')
def add(pins,p):pins[str(Path(p).resolve())]=sha(p)
def refs(pins,v):
    if isinstance(v,dict):
        if isinstance(v.get('path'),str)and isinstance(v.get('sha256'),str):
            add(pins,v['path']);assert pins[str(Path(v['path']).resolve())]==v['sha256']
        for child in v.values():refs(pins,child)
    elif isinstance(v,list):
        for child in v:refs(pins,child)
def main():
    mp=R/'inputs/evaluation-command-map.json';assert sha(mp)=='3d2903d802c83a61624ece403e4397e4a3611a571d1ae218d619048c0fe75f7a'
    m=load(mp);assert len(m['commands'])==9
    binding=F.runtime_core_binding();pins={}
    for p in binding['input_paths']:add(pins,p)
    refs(pins,D.r5_result());case_info=F.read_cases(F.CASE_PATH)
    g8=F.model_identity(D.G8,D.ENC);initial=F.model_identity(D.D5.ORIGINAL_V6,D.ENC)
    by={(x['kind'],x['tag']):x for x in m['commands']}
    argv=[str(PY),str(R/'jobs/select_games_candidate.py'),'--cases',str(F.CASE_PATH),'--encoder',str(D.ENC),
        '--initial-games-score',str(Path(by['development','parent']['wrapper_output'])/'result.json'),
        '--g8-probe',by['proof','g8']['wrapper_output'],'--initial-probe',by['proof','parent']['wrapper_output'],
        '--out',str(R/'analysis/selected-candidate.json')]
    for passes in(1,4,12):
        tag=f'pass{passes:02}';argv.extend(['--snapshot-probe',by['proof',tag]['wrapper_output'],
            '--snapshot-games-score',str(Path(by['development',tag]['wrapper_output'])/'result.json')])
    service=L/'planner/runs/air-learning-chain-20261127/service'
    for item in m['commands']:
        out=Path(item['wrapper_output']);ex=service/'jobs'/item['job']/'execution.json';e=load(ex)
        assert e.get('outcome')=='complete' and e.get('returncode')==0 and e.get('finished_epoch')
        for p in [ex,item['request']['path'],item['resource']['path']]:add(pins,p)
        if item['kind']=='development':refs(pins,D.read_score(out/'result.json',item['identity'],D.TASKS,D.MANIFEST)['evidence'])
        else:
            checked=F.read_probe_group([out],item['identity'],case_info[0],case_info[1],F.CASE_PATH,case_info[2],g8,initial,R,F.PROBE_BINARY)
            refs(pins,checked['evidence']);command=load(item['command']['path'])
            for p,h in command['input_hashes'].items():add(pins,p);assert pins[str(Path(p).resolve())]==h
    for p in [PY,Path(__file__),R/'jobs/run_selection.py',R/'jobs/select_games_candidate.py',R/'jobs/development_eval.py',R/'jobs/frozen_probe.py',R/'PLAN.md',R/'SELECTION.md',R/'FROZEN_PROBE_BINDING.md',R/'inputs/activation.json',R/'inputs/core-runtime-binding.json',mp,R5/'jobs/resource_budget.py',R5/'jobs/lifecycle.py',R5/'jobs/launch.py',D.TASKS,D.MANIFEST,F.CASE_PATH,Path(str(F.CASE_PATH)+'.manifest.json'),D.ENC]:add(pins,p)
    job='r5-r6-090-fixed-selection';b=R5/'prepared-requests'/job;b.mkdir(exist_ok=False)
    resource=b/'resource.json';write(resource,dict(format='lorcana-expert-resource-job/1',job_id=job,category='preparation',max_seconds=120));add(pins,resource)
    cp=b/'command.json';write(cp,dict(format='lorcana-frozen-critic-selection-command/1',argv=argv,input_hashes=pins,deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False))
    request=dict(id=job,kind='read_only',argv=[str(PY),str(R/'jobs/run_selection.py'),'--command',str(cp),'--out',str(R/'outputs/selection-checks-001')],cwd=str(R/'jobs'),timeout_seconds=120,immutable_paths=sorted(set(pins)|{str(cp)}),source_manifest=str(R5/'inputs/source-manifest.json'),deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
    rp=b/'request.json';write(rp,request);review=dict(prepared=True,launched=False,request=artifact(rp),command=artifact(cp),resource=artifact(resource),immutable_files=len(pins),all_development_games=1536,all_proof_models=5,proof_cases_per_model=179)
    write(R/'inputs/selection-packet-review.json',review);print(json.dumps(review,indent=2))
if __name__=='__main__':main()
