#!/usr/bin/env python3
"""Prepare contingent R6 confirmation packets only; never queue or run them.

Root must review the complete qualifying gate and unchanged composition before
any use. The optional remaining stage additionally requires a separate explicit
root authorization based only on first-three timings and actual remaining cap.
"""
from __future__ import annotations
import argparse
import importlib.util
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('r6_confirmation_original_packet_pins',HERE/'prepare_strength_packets.py')
P=importlib.util.module_from_spec(spec);spec.loader.exec_module(P)
R,R5,C,O=P.R,P.R5,P.C,P.O
require,load,sha,write_new=P.require,P.load,P.sha,P.write_new
ORIGINAL_HELPER_SHA='09eeeca149f747a7197b322780cdd8143f834bdc225b6b9c86fe650f86b36473'


def completed(shard,selected,pins):
    folder=R/'outputs'/f'confirmation-{shard:02}';meta=load(folder/'result.json')
    require(meta.get('complete') is True and meta.get('candidate')==selected['candidate']
        and meta.get('selection_sha256')==sha(R/'analysis/selected-candidate.json')
        and meta.get('phase')=='confirmation' and meta.get('shard')==shard and meta.get('shards')==12
        and meta.get('games')==336 and meta.get('critic_mode')=='originalG8'
        and meta.get('runtime_sha256')==O.RUNTIME_SHA
        and meta.get('knowledge_validation',{}).get('complete') is True
        and meta['knowledge_validation'].get('knowledge_failures')==0
        and meta['knowledge_validation'].get('replay_failures')==0,
        'complete unchanged336-game audited confirmation shard required: '+str(shard))
    command=load(folder/'games-command.json');job_id=command.get('job_id','')
    allowed={f'r5-r6-confirmation-{shard:02}',f'r5-r6-confirmation-{shard:02}-v2'}
    require(job_id in allowed,'confirmation outer job identity differs')
    execution_path=C/'service/jobs'/job_id/'execution.json';execution=load(execution_path)
    require(execution.get('job_id')==job_id and execution.get('outcome')=='complete'
        and execution.get('returncode')==0 and execution.get('finished_epoch') is not None,
        'confirmation outer supervisor job is incomplete/failed')
    require(not (folder/'FAILED.json').exists(),'failed confirmation wrapper cannot authorize another stage')
    for path in sorted(folder.rglob('*')):
        if path.is_file():pins.add(path,follow=True)
    pins.add(execution_path,follow=True)
    return {'job_id':job_id,'wall_seconds':execution['finished_epoch']-execution['claimed_epoch']}


def prepare(stage,out,remaining_authorized=False):
    require(sha(P.__file__)==ORIGINAL_HELPER_SHA,'original09EE packet helper changed')
    out=Path(out).resolve();require(not out.exists(),'new confirmation packet map required')
    # Includes the exact original strength validate_confirmation call: unchanged
    # qualifying full gate, model, runtime, evidence and fresh98.29 tasks.
    selected,candidate,pins=P.fixed_inputs('confirmation')
    pins.add(Path(__file__),follow=True);pins.add(Path(P.__file__),ORIGINAL_HELPER_SHA)
    require(not (R/'analysis/confirmation-score.json').exists(),'confirmation already scored')
    timings=[]
    if stage=='initial':
        specs=[]
        for i in range(12):
            outer,inner=(125,120) if i<3 else (117,112)
            specs.append((f'r5-r6-confirmation-{i:02}',R/'outputs'/f'confirmation-{i:02}',outer,inner,
                          ['eval','--shard',str(i),'--shards','12']))
        required=1458 # first3x125 + remaining9x117 + score30
    elif stage=='remaining':
        require(remaining_authorized,'optional remaining stage needs explicit time-only root authorization before use')
        timings=[completed(i,selected,pins) for i in range(3)]
        specs=[(f'r5-r6-confirmation-{i:02}-v2',R/'outputs'/f'confirmation-{i:02}',125,120,
                ['eval','--shard',str(i),'--shards','12']) for i in range(3,12)]
        required=1155 # actual remaining must fit ALL9x125 plus score30
    else:
        timings=[completed(i,selected,pins) for i in range(12)]
        specs=[('r5-r6-confirmation-score',R/'outputs/confirmation-score',30,25,['score','--shards','12'])]
        required=30
    budget=O.BUDGET.resource_snapshot(root=R5,service=C/'service')
    require(budget['remaining_category_seconds']['confirmation']>=required
        and budget['remaining_global_seconds']>=required,
        'actual shared confirmation/global cap cannot admit the FULL declared remaining block')
    for name,target,outer,inner,args in specs:
        require(not target.exists(),'canonical confirmation stage output already exists: '+str(target))
        require(not (R5/'prepared-requests'/name).exists(),'new confirmation request/resource ID required: '+name)
    packets=[]
    for name,target,outer,inner,args in specs:
        directory=R5/'prepared-requests'/name;resource=directory/'resource.json';request_path=directory/'request.json'
        write_new(resource,dict(format='lorcana-expert-resource-job/1',job_id=name,category='confirmation',max_seconds=outer,
            global_cap_seconds=10800,phase_aggregate_cap_seconds=1500))
        argv=list(map(str,[P.PYTHON,HERE/'strength_eval.py',*args,'--phase','confirmation','--candidate',candidate,
                          '--out',target,'--max-seconds',str(inner)]))
        request=dict(id=name,kind='evaluation',argv=argv,cwd=str(HERE),timeout_seconds=outer,
            source_manifest=str(R5/'inputs/source-manifest.json'),immutable_paths=sorted([*pins.files,str(resource.resolve())]),
            deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
        write_new(request_path,request)
        packets.append(dict(job_id=name,request={'path':str(request_path),'sha256':sha(request_path)},
            resource={'path':str(resource),'sha256':sha(resource)},argv=argv,outer_seconds=outer,wrapper_seconds=inner,
            output=str(target),queued=False,launched=False))
    result=dict(format='lorcana-r6-confirmation-packets/1',complete=True,prepared_only=True,stage=stage,phase='confirmation',
        candidate=selected['candidate'],selection={'path':str(R/'analysis/selected-candidate.json'),'sha256':sha(R/'analysis/selected-candidate.json')},
        qualifying_gate={'path':str(R/'analysis/gate-score.json'),'sha256':sha(R/'analysis/gate-score.json')},
        initial_full_phase_maximum_seconds=1458,optional_remaining_maximum_seconds=1155,
        required_actual_remaining_seconds=required,actual_confirmation_remaining=budget['remaining_category_seconds']['confirmation'],
        actual_global_remaining=budget['remaining_global_seconds'],phase_actual_cap_seconds=1500,
        completed_outer_timings=timings,remaining_root_authorization_asserted=remaining_authorized if stage=='remaining' else False,
        packet_change_uses_interim_outcomes=False,input_hashes=dict(sorted(pins.files.items())),packets=packets,
        note='Initial3x125+9x117+score30=1458. Optional remaining stage only after first3 successful audited outer jobs, separate time-only root authorization, and actual remaining>=9x125+30=1155; old117 packets remain untouched. No ledger reset, outcome-based adjustment, model/task/runtime change or automatic queue.',
        queued=False,launched=False,training=False,deck_mutations=False,deck_search=False,promotion=False,automatic_long_run=False)
    write_new(out,result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--stage',choices=('initial','remaining','score'),required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--remaining-authorized',action='store_true',help='Operator asserts separately recorded root authorization based only on timing; this flag is not itself approval.')
    a=p.parse_args();value=prepare(a.stage,a.out,a.remaining_authorized)
    print(json.dumps({'prepared_only':True,'packets':len(value['packets']),'queued':False,'launched':False}))
if __name__=='__main__':main()
