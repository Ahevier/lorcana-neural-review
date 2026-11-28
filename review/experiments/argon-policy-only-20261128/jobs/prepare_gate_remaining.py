#!/usr/bin/env python3
"""Prospectively authorized time-only R7 gate remainder; preparation only.

After all first3 original jobs complete successfully with explicit audits, the
root-approved timing condition permits unused03..11 caps125/120 only if actual
remaining gate AND shared global allowance can cover9x125+30=1155 seconds.
No queueing, games, interim-score selection or old packet changes.
"""
from __future__ import annotations
import argparse
import importlib.util
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('r7_original_strength_packet_pins',HERE/'prepare_strength_packets.py')
P=importlib.util.module_from_spec(spec);spec.loader.exec_module(P)
R,C,O=P.R,P.C,P.O
require,load,sha,write_new=P.require,P.load,P.sha,P.write_new
ORIGINAL_HELPER_SHA='50b4bb5edbcedb6467fe9a7b34e5e9ffcb32a2e9fc3e8d3c6c932d142c24ec2f'


def completed(shard,selected,pins):
    folder=R/'outputs'/f'gate-{shard:02}';meta=load(folder/'result.json')
    require(meta.get('complete') is True and meta.get('candidate')==selected['candidate']
        and meta.get('selection_sha256')==sha(R/'analysis/selected-candidate.json')
        and meta.get('phase')=='gate' and meta.get('shard')==shard and meta.get('shards')==12
        and meta.get('games')==336 and meta.get('critic_mode')=='originalG8'
        and meta.get('runtime_sha256')==O.RUNTIME_SHA,'complete unchanged336-game gate manifest required')
    native=folder/'native';S=O.module('r7_remaining_native_binding',C/'jobs/paired_pilot_effect_v2.py')
    audit=O.validate_native(S,load(native/'run.json'),folder/'tasks.jsonl',336,selected['candidate'],S.model_identity(O.G8,O.ENC),native)
    require(meta.get('knowledge_validation')==audit['knowledge_validation']
        and meta.get('auditor_runtime')==audit['auditor_runtime'],'saved gate knowledge audit changed')
    trace=load(folder/'games-command.json');job_id=trace.get('job_id','')
    allowed={f'r7-gate-{shard:02}'} if shard<3 else {f'r7-gate-{shard:02}',f'r7-gate-{shard:02}-v2'}
    require(job_id in allowed,'completed gate outer job identity differs')
    execution_path=C/'service/jobs'/job_id/'execution.json';execution=load(execution_path)
    require(execution.get('job_id')==job_id and execution.get('outcome')=='complete'
        and execution.get('returncode')==0 and execution.get('finished_epoch') is not None,
        'gate outer supervisor job did not complete successfully')
    require(not (folder/'FAILED.json').exists(),'failed gate wrapper cannot authorize cap changes')
    for path in sorted(folder.rglob('*')):
        if path.is_file():pins.add(path,follow=True)
    pins.add(execution_path,follow=True)
    for item in audit['evidence']:pins.add(item['path'],item['sha256'])
    return {'job_id':job_id,'wall_seconds':execution['finished_epoch']-execution['claimed_epoch']}


def prepare(stage,out):
    require(sha(P.__file__)==ORIGINAL_HELPER_SHA,'original50b4 packet source changed')
    out=Path(out).resolve();require(not out.exists(),'new remaining-gate map required')
    selected,candidate,pins=P.fixed_inputs('gate');pins.add(Path(__file__),follow=True);pins.add(Path(P.__file__),ORIGINAL_HELPER_SHA)
    require(not (R/'analysis/gate-score.json').exists(),'gate is already scored')
    timings=[completed(i,selected,pins) for i in range(3)]
    if stage=='shards':
        specs=[(f'r7-gate-{i:02}-v2',R/'outputs'/f'gate-{i:02}',125,120,['eval','--shard',str(i),'--shards','12']) for i in range(3,12)]
        required=1155
    else:
        timings.extend(completed(i,selected,pins) for i in range(3,12))
        specs=[('r7-gate-score-v2',R/'outputs/gate-score-v2',30,25,['score','--shards','12'])]
        required=30
    budget=O.BUDGET.resource_snapshot(root=R,service=C/'service')
    require(budget['remaining_category_seconds']['gate']>=required and budget['remaining_global_seconds']>=required,
            'prospectively authorized timing condition fails: FULL remaining declaration must fit actual budgets')
    for name,target,outer,inner,args in specs:
        require(not target.exists(),'canonical remaining gate output already exists: '+str(target))
        require(not (R/'prepared-requests'/name).exists(),'new gate remainder request/resource ID required')
    packets=[]
    for name,target,outer,inner,args in specs:
        directory=R/'prepared-requests'/name;resource=directory/'resource.json';request_path=directory/'request.json'
        write_new(resource,dict(format='lorcana-r7-resource-job/1',job_id=name,category='gate',max_seconds=outer,
            global_cap_seconds=10800,phase_aggregate_cap_seconds=1500))
        argv=list(map(str,[P.PYTHON,HERE/'strength_eval.py',*args,'--phase','gate','--candidate',candidate,
                          '--out',target,'--max-seconds',str(inner)]))
        request=dict(id=name,kind='evaluation',argv=argv,cwd=str(HERE),timeout_seconds=outer,
            source_manifest=str(P.R5/'inputs/source-manifest.json'),immutable_paths=sorted([*pins.files,str(resource.resolve())]),
            deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
        write_new(request_path,request)
        packets.append(dict(job_id=name,request={'path':str(request_path),'sha256':sha(request_path)},
            resource={'path':str(resource),'sha256':sha(resource)},argv=argv,outer_seconds=outer,wrapper_seconds=inner,
            output=str(target),queued=False,launched=False))
    result=dict(format='lorcana-r7-gate-remaining-packets/1',complete=True,prepared_only=True,stage=stage,phase='gate',
        candidate=selected['candidate'],selection={'path':str(R/'analysis/selected-candidate.json'),'sha256':sha(R/'analysis/selected-candidate.json')},
        prospective_root_authorization='Only after first3 original successful audited jobs and actual remaining gate/global>=1155; time-only, no interim-score condition',
        timing_condition_satisfied=True,completed_outer_timings=timings,interim_outcomes_select_caps=False,
        future9_shards_declared_seconds=1125,future_score_declared_seconds=30,required_actual_remaining=required,
        actual_gate_remaining=budget['remaining_category_seconds']['gate'],actual_global_remaining=budget['remaining_global_seconds'],
        phase_actual_cap_seconds=1500,global_original_cap_seconds=10800,input_hashes=dict(sorted(pins.files.items())),packets=packets,
        original117_packets_preserved=True,queued=False,launched=False,training=False,deck_mutations=False,deck_search=False,promotion=False,automatic_long_run=False)
    write_new(out,result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--stage',choices=('shards','score'),required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();value=prepare(a.stage,a.out);print(json.dumps({'prepared_only':True,'packets':len(value['packets']),'queued':False,'launched':False}))
if __name__=='__main__':main()
