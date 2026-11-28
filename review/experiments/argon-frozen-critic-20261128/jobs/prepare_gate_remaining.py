#!/usr/bin/env python3
"""Prepare only R6 gate04..11 replacement packets, or its eventual score packet.

No queueing, games, inference or old artifact changes. The original117-second
packets and failed shard03 evidence remain intact. Resource accounting is R5's
existing cumulative ledger, including the separate20-second metadata recovery.
"""
from __future__ import annotations
import argparse
import importlib.util
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('r6_original_strength_packet_pins',HERE/'prepare_strength_packets.py')
P=importlib.util.module_from_spec(spec);spec.loader.exec_module(P)
R,R5,C,O=P.R,P.R5,P.C,P.O
require,load,sha,write_new=P.require,P.load,P.sha,P.write_new
ORIGINAL_HELPER_SHA='09eeeca149f747a7197b322780cdd8143f834bdc225b6b9c86fe650f86b36473'
RECOVERY_JOB='r5-r6-gate03-metadata-recovery-001'


def check_manifest(shard,selected,pins):
    folder=R/'outputs'/f'gate-{shard:02}';meta=load(folder/'result.json')
    require(meta.get('complete') is True and meta.get('candidate')==selected['candidate']
        and meta.get('selection_sha256')==sha(R/'analysis/selected-candidate.json')
        and meta.get('phase')=='gate' and meta.get('shard')==shard and meta.get('shards')==12
        and meta.get('games')==336 and meta.get('critic_mode')=='originalG8'
        and meta.get('runtime_sha256')==O.RUNTIME_SHA
        and meta.get('knowledge_validation',{}).get('complete') is True
        and meta['knowledge_validation'].get('knowledge_failures')==0
        and meta['knowledge_validation'].get('replay_failures')==0,
        'canonical complete unchanged336-game audited gate manifest required: '+str(shard))
    for path in sorted(folder.rglob('*')):
        if path.is_file():pins.add(path,follow=True)
    return meta


def check_recovery(meta,pins):
    recovery=meta.get('metadata_recovery',{})
    require(recovery.get('format')=='lorcana-r6-gate-metadata-recovery/1'
        and recovery.get('job_id')==RECOVERY_JOB and recovery.get('metadata_only') is True
        and recovery.get('new_games')==0 and recovery.get('original_outer_passed') is False,
        'canonical03 requires the explicit zero-game metadata-only recovery annotation')
    for key in ('original_outer_execution','original_failure','original_native_run','original_native_summary','original_knowledge_audit','record'):
        item=recovery.get(key,{});require(item.get('path') and item.get('sha256'),'recovery source reference missing: '+key)
        pins.add(item['path'],item['sha256'],follow=True)
    record=load(recovery['record']['path'])
    require(Path(recovery['record']['path']).resolve()==(R/'outputs/gate-03-metadata-recovery-001/result.json').resolve()
        and record.get('complete') is True and record.get('metadata_only') is True
        and record.get('new_games')==0 and record.get('original_outer_passed') is False,
        'metadata recovery record is incomplete or changed its zero-game scope')
    execution_path=C/'service/jobs'/RECOVERY_JOB/'execution.json';execution=load(execution_path)
    require(execution.get('job_id')==RECOVERY_JOB and execution.get('outcome')=='complete'
        and execution.get('returncode')==0 and execution.get('finished_epoch') is not None,
        'metadata recovery outer supervisor job did not complete successfully')
    pins.add(execution_path,follow=True)
    require((R/'outputs/gate-03/FAILED.json').is_file()
        and Path(recovery['original_failure']['path']).resolve()==(R/'outputs/gate-03/FAILED.json').resolve(),
        'original failed shard03 evidence must remain preserved')
    return recovery


def prepare(stage,out):
    require(sha(P.__file__)==ORIGINAL_HELPER_SHA,'original09EE packet helper changed')
    out=Path(out).resolve();require(not out.exists(),'new remaining-gate map required')
    selected,candidate,pins=P.fixed_inputs('gate');pins.add(Path(__file__),follow=True);pins.add(Path(P.__file__),ORIGINAL_HELPER_SHA)
    require(not (R/'analysis/gate-score.json').exists(),'independent gate already scored')
    prior={shard:check_manifest(shard,selected,pins) for shard in range(4)}
    recovery=check_recovery(prior[3],pins)
    if stage=='shards':
        specs=[(f'r5-r6-gate-{i:02}-v2',R/'outputs'/f'gate-{i:02}',125,120,['eval','--shard',str(i),'--shards','12']) for i in range(4,12)]
        remaining_declaration=1030 # future8x125 plus the later30-second score
    else:
        for shard in range(4,12):check_manifest(shard,selected,pins)
        specs=[('r5-r6-gate-score-v2',R/'outputs/gate-score-v2',30,25,['score','--shards','12'])]
        remaining_declaration=30
    budget=O.BUDGET.resource_snapshot(root=R5,service=C/'service')
    require(budget['remaining_category_seconds']['gate']>=remaining_declaration
        and budget['remaining_global_seconds']>=remaining_declaration,
        'remaining actual shared gate/global allowance cannot admit the full declared remaining block')
    for name,target,outer,inner,args in specs:
        require(not target.exists(),'canonical remaining-stage output already exists: '+str(target))
        require(not (R5/'prepared-requests'/name).exists(),'replacement request/resource ID already exists: '+name)
    packets=[]
    for name,target,outer,inner,args in specs:
        directory=R5/'prepared-requests'/name;resource=directory/'resource.json';request_path=directory/'request.json'
        write_new(resource,dict(format='lorcana-expert-resource-job/1',job_id=name,category='gate',max_seconds=outer,
            global_cap_seconds=10800,phase_aggregate_cap_seconds=1500))
        argv=list(map(str,[P.PYTHON,HERE/'strength_eval.py',*args,'--phase','gate','--candidate',candidate,
                          '--out',target,'--max-seconds',str(inner)]))
        request=dict(id=name,kind='evaluation',argv=argv,cwd=str(HERE),timeout_seconds=outer,
            source_manifest=str(R5/'inputs/source-manifest.json'),immutable_paths=sorted([*pins.files,str(resource.resolve())]),
            deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
        write_new(request_path,request)
        packets.append(dict(job_id=name,request={'path':str(request_path),'sha256':sha(request_path)},
            resource={'path':str(resource),'sha256':sha(resource)},argv=argv,outer_seconds=outer,wrapper_seconds=inner,
            output=str(target),queued=False,launched=False))
    result=dict(format='lorcana-r6-gate-remaining-packets/1',complete=True,prepared_only=True,stage=stage,phase='gate',
        candidate=selected['candidate'],selection={'path':str(R/'analysis/selected-candidate.json'),'sha256':sha(R/'analysis/selected-candidate.json')},
        metadata_recovery=recovery,metadata_recovery_declared_seconds_preaccounted=20,
        future_shards_declared_seconds=1000,future_score_declared_seconds=30,
        approved_transition_maximum_seconds=1050,remaining_actual_before_preparation=budget['remaining_category_seconds']['gate'],
        remaining_global_before_preparation=budget['remaining_global_seconds'],phase_actual_cap_seconds=1500,
        input_hashes=dict(sorted(pins.files.items())),packets=packets,
        note='Original117-second packets and all failed evidence preserved. Recovery20+remaining8x125+score30=1050 declaration; same1500 actual gate category/global ledger, no reset or model/runtime/task changes.',
        queued=False,launched=False,training=False,deck_mutations=False,deck_search=False,promotion=False,automatic_long_run=False)
    write_new(out,result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--stage',choices=('shards','score'),required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();value=prepare(a.stage,a.out);print(json.dumps({'prepared_only':True,'packets':len(value['packets']),'queued':False,'launched':False}))
if __name__=='__main__':main()
