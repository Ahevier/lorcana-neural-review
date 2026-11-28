#!/usr/bin/env python3
"""Prepare only the fixed R5 finite-model development/proof map; never launch."""
import json
from pathlib import Path
from run_native import R,L,sha
import fit_validation as V
import development_eval as D
from teacher_check import G8,ENC,ORIGINAL_V6,PROBE_BIN,AUDIT_BIN,BIN

PY=Path('/Users/alexhevier/.local/share/lorcana-python/3.13.3/bin/python3.13')

def load(p):return json.loads(Path(p).read_text())
def write(p,v):
    p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():raise FileExistsError(str(p))
    p.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')
def artifact(p):return dict(path=str(Path(p).resolve()),sha256=sha(p))
def add(pins,p):
    p=Path(p).resolve();h=sha(p)
    if str(p) in pins and pins[str(p)]!=h:raise ValueError('conflicting pin')
    pins[str(p)]=h
def model(pins,p):
    add(pins,p);h=load(p);add(pins,Path(p).with_name(h['bin']))
def add_evidence(pins,value):
    if isinstance(value,dict):
        if isinstance(value.get('path'),str) and isinstance(value.get('sha256'),str):
            add(pins,value['path'])
            assert pins[str(Path(value['path']).resolve())]==value['sha256']
        for child in value.values():add_evidence(pins,child)
    elif isinstance(value,list):
        for child in value:add_evidence(pins,child)

def main():
    cases=L/'planner/runs/argon-repair-20261128/inputs/development-cases.jsonl'
    case_manifest=Path(str(cases)+'.manifest.json');cm=load(case_manifest)
    binding=V.runtime_core_binding(R/'inputs/core-runtime-binding.json',graph_sha256=V.F.A.GRAPH)
    common={}
    for p in binding['input_paths']:add(common,p)
    for p in [PY,cases,case_manifest,R/'PLAN.md',R/'SELECTION.md',R/'DATA_CONTRACT.md',
              R/'inputs/core-runtime-binding.json',D.TASKS,D.MANIFEST,D.TASKS.with_name('EVAL_ONLY'),
              BIN,PROBE_BIN,AUDIT_BIN,ENC,Path(__file__)]:add(common,p)
    for name in ['fit_validation.py','select_games_candidate.py','development_eval.py','teacher_check.py',
                 'run_development_probe.py','resource_budget.py','replay_knowledge.py','fit_expert.py',
                 'aggregate_expert.py','lifecycle.py','launch.py','run_native.py']:
        add(common,R/'jobs'/name)
    for p in (G8,ORIGINAL_V6):model(common,p)
    D.fixed_tasks()
    fits=[]
    for passes in (1,4,12):
        result=R/'outputs'/f'fit-pass{passes:02}-check/result.json'
        fit=V.read_fit(result,ENC)
        assert fit['passes']==passes
        fits.append(dict(tag=f'pass{passes:02}',passes=passes,net=fit['identity']['net_file'],
                         identity=fit['identity'],result=str(result),evidence=fit['evidence']))
    models=[dict(tag='parent',passes=None,net=str(ORIGINAL_V6),identity=D.S.model_identity(ORIGINAL_V6,ENC),result=None,evidence=[]),*fits]
    rows=[]
    # All four identical 384-game comparisons are mandatory, independent of scores.
    for index,m in enumerate(models):
        job=f'r5-{60+index:03}-development-{m["tag"]}'
        b=R/'prepared-requests'/job;b.mkdir(exist_ok=False)
        resource=b/'resource.json';write(resource,dict(format='lorcana-expert-resource-job/1',job_id=job,category='development',max_seconds=240))
        pins=dict(common);add(pins,resource);model(pins,Path(m['net']))
        add_evidence(pins,m['evidence'])
        out=R/'outputs'/f'development-{m["tag"]}'
        argv=[str(PY),str(R/'jobs/development_eval.py'),'eval','--out',str(out),'--candidate',m['net'],'--max-seconds','240']
        if m['result']:argv.extend(['--fit-result',m['result']])
        request=dict(id=job,kind='evaluation',argv=argv,cwd=str(R/'jobs'),timeout_seconds=240,
                     immutable_paths=sorted(pins),source_manifest=str(R/'inputs/source-manifest.json'),
                     deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
        rp=b/'request.json';write(rp,request)
        rows.append(dict(kind='development',tag=m['tag'],passes=m['passes'],job=job,request=artifact(rp),resource=artifact(resource),
                         wrapper_output=str(out),native_argv=list(map(str,D.eval_command(Path(m['net']),out/'native'))),
                         knowledge_argv=list(map(str,[AUDIT_BIN,'--tasks',D.TASKS,'--eval-dir',out/'native','--out',out/'knowledge-audit'])),
                         identity=m['identity'],games=384,max_seconds=240))
    # Fresh controls preserve this campaign's exact resource/outer provenance.
    proof_models=[dict(tag='g8',passes=None,net=str(G8),identity=D.S.model_identity(G8,ENC),result=None,evidence=[]),*models]
    for index,m in enumerate(proof_models):
        job=f'r5-{70+index:03}-proof-{m["tag"]}'
        b=R/'prepared-requests'/job;b.mkdir(exist_ok=False)
        resource=b/'resource.json';write(resource,dict(format='lorcana-expert-resource-job/1',job_id=job,category='development',max_seconds=45))
        pins=dict(common);add(pins,resource);model(pins,Path(m['net']))
        add_evidence(pins,m['evidence'])
        native=R/'outputs'/f'proof-{m["tag"]}'
        wrapper=R/'outputs'/f'proof-{m["tag"]}-check'
        argv=list(map(str,[PROBE_BIN,'--cases',cases,'--original-source',cm['original_source']['directory'],
                         '--net',m['net'],'--g8',G8,'--encoder',ENC,'--out',native,'--max-seconds','30','--shard-index','0','--shards','1']))
        cp=b/'command.json';command=dict(format='lorcana-argon-native-command/1',stage='probe',argv=argv,
            input_hashes=pins,resource_category='development',max_seconds=45,
            deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
        write(cp,command)
        request=dict(id=job,kind='evaluation',argv=[str(PY),str(R/'jobs/run_development_probe.py'),'--command',str(cp),'--out',str(wrapper),'--max-seconds','45'],
                     cwd=str(R/'jobs'),timeout_seconds=45,immutable_paths=sorted(set(pins)|{str(cp)}),
                     source_manifest=str(R/'inputs/source-manifest.json'),deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
        rp=b/'request.json';write(rp,request)
        rows.append(dict(kind='proof',tag=m['tag'],passes=m['passes'],job=job,command=artifact(cp),request=artifact(rp),resource=artifact(resource),
                         wrapper_output=str(wrapper),native_output=str(native),native_argv=argv,identity=m['identity'],cases=179,max_seconds=45))
    result=dict(format='lorcana-expert-evaluation-packet-map/1',complete=True,prepared=True,launched=False,
        mandatory_development_models=4,development_games=1536,mandatory_proof_models=5,proof_cases_per_model=179,
        candidate_critic='candidate:self',mulligan='originalG8',game_binary=artifact(BIN),probe_binary=artifact(PROBE_BIN),
        auditor_binary=artifact(AUDIT_BIN),binding=artifact(R/'inputs/core-runtime-binding.json'),
        tasks=artifact(D.TASKS),tasks_manifest=artifact(D.MANIFEST),cases=artifact(cases),cases_manifest=artifact(case_manifest),
        fits=[{k:v for k,v in m.items()if k!='evidence'}for m in fits],commands=rows,deck_mutations=False,promotion=False,automatic_long_run=False)
    out=R/'inputs/evaluation-command-map.json';write(out,result)
    print(json.dumps(dict(prepared=True,launched=False,map=artifact(out),jobs=[x['job']for x in rows]),indent=2))

if __name__=='__main__':main()
