#!/usr/bin/env python3
"""Prepare the single approved identical parent retry and log-name-only map."""
import json
from pathlib import Path
from run_native import R,sha

def load(p):return json.loads(Path(p).read_text())
def artifact(p):return dict(path=str(p),sha256=sha(p))
def write(p,v):
    p.parent.mkdir(parents=True,exist_ok=True)
    if p.exists():raise FileExistsError(str(p))
    p.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')
def main():
    oldpath=R/'inputs/evaluation-command-map.json'
    assert sha(oldpath)=='696eed2c80c6e5d92068a73f8f8a96735b8a97c5f1ba3339db055f4e5b264110'
    old=load(oldpath);adapter=R/'jobs/development_runner_v2.py';failure=R/'outputs/development-parent/FAILED.json'
    assert 'knowledge-command.json' in load(failure)['reason']
    witness=[failure,R/'outputs/development-parent/games-command.json',R/'outputs/development-parent/knowledge-audit-command.json',
             R/'outputs/development-parent/native/run.json',R/'outputs/development-parent/native/summary.json',
             R/'outputs/development-parent/knowledge-audit/result.json']
    addendum=R/'inputs/evaluation-recovery-addendum.json'
    write(addendum,dict(format='lorcana-expert-output-label-recovery/1',adapter=artifact(adapter),
        original_map=artifact(oldpath),preserved_failed_artifacts=[artifact(p)for p in witness],
        change='Only replay-auditor log label knowledge-audit becomes knowledge for exact AUDIT_BIN',
        parent_retry='same tasks/models/settings; new output directory; original failed run never counted',
        selection_criteria_changed=False,model_or_corpus_changed=False,original_sources_unchanged=True,
        failed_and_retry_wall_counted=True,development_cap_seconds=1200))
    rows=[]
    for i,item in enumerate(old['commands']):
        item=dict(item)
        if item['kind']=='development':
            previous=load(item['request']['path']);job=f'r5-{80+i:03}-development-{item["tag"]}-label-v2'
            bundle=R/'prepared-requests'/job;bundle.mkdir(exist_ok=False)
            resource=bundle/'resource.json';rv=load(item['resource']['path']);rv['job_id']=job;write(resource,rv)
            argv=list(previous['argv']);argv[1]=str(adapter)
            out=Path(item['wrapper_output'])
            if item['tag']=='parent':
                out=R/'outputs/development-parent-retry-001';argv[argv.index('--out')+1]=str(out)
                item['native_argv']=list(item['native_argv']);item['native_argv'][item['native_argv'].index('--out')+1]=str(out/'native')
                item['knowledge_argv']=[str(R/'bin/chain_eval_knowledge'),'--tasks',str(R/'tasks/development/all.jsonl'),'--eval-dir',str(out/'native'),'--out',str(out/'knowledge-audit')]
            assert not out.exists()
            pins=set(previous['immutable_paths'])|{str(adapter),str(addendum),str(Path(__file__).resolve()),str(resource)}|set(map(str,witness))
            request=dict(previous,id=job,argv=argv,immutable_paths=sorted(pins))
            rp=bundle/'request.json';write(rp,request)
            item.update(job=job,request=artifact(rp),resource=artifact(resource),wrapper_output=str(out),
                        original_request=artifact(Path(old['commands'][i]['request']['path'])))
        rows.append(item)
    result=dict(old,commands=rows,recovery_addendum=artifact(addendum),original_map=artifact(oldpath),launched=False)
    output=R/'inputs/evaluation-recovery-map.json';write(output,result)
    print(json.dumps(dict(map=artifact(output),first=rows[0],launched=False),indent=2))
if __name__=='__main__':main()
