#!/usr/bin/env python3
"""Prepare the one fixed selector only after all nine complete validations."""
import json
from pathlib import Path
from run_native import R,L,sha
import fit_validation as V
import development_eval as D
from teacher_check import G8,ENC,ORIGINAL_V6,PROBE_BIN

PY=Path('/Users/alexhevier/.local/share/lorcana-python/3.13.3/bin/python3.13')
def load(p):return json.loads(Path(p).read_text())
def artifact(p):return dict(path=str(Path(p).resolve()),sha256=sha(p))
def write(p,v):
    p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():raise FileExistsError(str(p))
    p.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')
def add(pins,p):pins[str(Path(p).resolve())]=sha(p)
def evidence(pins,v):
    if isinstance(v,dict):
        if isinstance(v.get('path'),str)and isinstance(v.get('sha256'),str):
            add(pins,v['path']);assert pins[str(Path(v['path']).resolve())]==v['sha256']
        for child in v.values():evidence(pins,child)
    elif isinstance(v,list):
        for child in v:evidence(pins,child)
def main():
    path=R/'inputs/evaluation-recovery-map.json';assert sha(path)=='1456d0eb4387bf0d77fea394f0c84b2545dd44144ca02b40003a7bec47eafb1c'
    m=load(path);binding=V.runtime_core_binding(R/'inputs/core-runtime-binding.json',graph_sha256=V.F.A.GRAPH)
    assert len(m['commands'])==9 and sum(x['kind']=='development'for x in m['commands'])==4 and sum(x['kind']=='proof'for x in m['commands'])==5
    pins={};[add(pins,p)for p in binding['input_paths']]
    cases=D.R1/'inputs/development-cases.jsonl';case_info=V.read_cases(cases)
    g8=D.S.model_identity(G8,ENC);initial=D.S.model_identity(ORIGINAL_V6,ENC)
    by={(i['kind'],i['tag']):i for i in m['commands']}
    args=[str(PY),str(R/'jobs/select_games_candidate.py'),'--cases',str(cases),'--encoder',str(ENC),
          '--initial-games-score',str(Path(by['development','parent']['wrapper_output'])/'result.json'),
          '--g8-probe',by['proof','g8']['wrapper_output'],'--initial-probe',by['proof','parent']['wrapper_output'],
          '--probe-binary',str(PROBE_BIN),'--development-tasks',str(D.TASKS),'--development-manifest',str(D.MANIFEST),
          '--protocol',str(R/'SELECTION.md'),'--run-root',str(R),'--out',str(R/'analysis/selected-candidate.json')]
    for passes in (1,4,12):
        tag=f'pass{passes:02}';fit=R/'outputs'/f'fit-{tag}-check/result.json'
        checked=V.read_fit(fit,ENC);evidence(pins,checked['evidence'])
        args.extend(['--fit-result',str(fit),'--snapshot-probe',by['proof',tag]['wrapper_output'],
                     '--snapshot-games-score',str(Path(by['development',tag]['wrapper_output'])/'result.json')])
    service=L/'planner/runs/air-learning-chain-20261127/service'
    for item in m['commands']:
        out=Path(item['wrapper_output'])
        ex=service/'jobs'/item['job']/'execution.json';value=load(ex)
        assert value['outcome']=='complete'and value['returncode']==0and value.get('finished_epoch')
        add(pins,ex);add(pins,item['request']['path']);add(pins,item['resource']['path'])
        if item['kind']=='development':
            checked=D.read_score(out/'result.json',item['identity'],D.TASKS,D.MANIFEST)
            evidence(pins,checked['evidence'])
        else:
            checked=V.read_probe_group([out],item['identity'],case_info[0],case_info[1],cases,case_info[2],g8,initial,R,PROBE_BIN)
            evidence(pins,checked['evidence'])
            command=load(item['command']['path'])
            for p,h in command['input_hashes'].items():add(pins,p);assert pins[str(Path(p).resolve())]==h
    validation=R/'analysis/evaluation-validation.json'
    write(validation,dict(format='lorcana-expert-complete-evaluation-validation/1',complete=True,valid=True,
        development_models=4,development_games=1536,proof_models=5,proof_cases_per_model=179,
        errors=0,replay_failures=0,knowledge_failures=0,all_outer_complete_rc0=True,
        evidence_authority='independently checked original outer/native/wrapper artifacts; controller diagnostics are not native outcomes',
        recovery_map=artifact(path),source=artifact(Path(__file__).resolve())))
    add(pins,validation)
    for p in [PY,Path(__file__),R/'jobs/run_selection.py',R/'jobs/select_games_candidate.py',R/'jobs/fit_validation.py',R/'jobs/development_eval.py',R/'jobs/teacher_check.py',R/'jobs/resource_budget.py',R/'jobs/replay_knowledge.py',R/'jobs/launch.py',R/'jobs/lifecycle.py',R/'SELECTION.md',R/'PLAN.md',cases,Path(str(cases)+'.manifest.json'),ENC,D.TASKS,D.MANIFEST,path,R/'inputs/evaluation-recovery-addendum.json']:
        add(pins,p)
    job='r5-090-fixed-selection';b=R/'prepared-requests'/job;b.mkdir(exist_ok=False)
    resource=b/'resource.json';write(resource,dict(format='lorcana-expert-resource-job/1',job_id=job,category='preparation',max_seconds=120));add(pins,resource)
    cp=b/'command.json';write(cp,dict(format='lorcana-expert-selection-command/1',argv=args,input_hashes=pins,deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False))
    request=dict(id=job,kind='read_only',argv=[str(PY),str(R/'jobs/run_selection.py'),'--command',str(cp),'--out',str(R/'outputs/selection-checks-001')],cwd=str(R/'jobs'),timeout_seconds=120,immutable_paths=sorted(set(pins)|{str(cp)}),source_manifest=str(R/'inputs/source-manifest.json'),deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
    rp=b/'request.json';write(rp,request)
    print(json.dumps(dict(prepared=True,request=artifact(rp),command=artifact(cp),resource=artifact(resource),immutable_files=len(pins),launched=False),indent=2))
if __name__=='__main__':main()
