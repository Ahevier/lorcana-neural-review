#!/usr/bin/env python3
"""Prepare explicit R8 strength requests only. Never queues, runs or promotes."""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('r8_tested_strength_packets',HERE/'strength_eval.py')
O=importlib.util.module_from_spec(spec);spec.loader.exec_module(O)
L,R,R5,R1,C=O.L,O.R,O.R5,O.R1,O.CHAIN
PYTHON=Path('/Users/alexhevier/.local/share/lorcana-python/3.13.3/bin/python3.13')


def require(ok,why):
    if not ok:raise ValueError(why)

def load(path):return json.loads(Path(path).read_text())

def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def write_new(path,value):
    path=Path(path);require(not path.exists(),'refuse existing packet artifact: '+str(path))
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x') as stream:stream.write(json.dumps(value,indent=2,sort_keys=True)+'\n')


class Pins:
    def __init__(self):self.files={};self.expanded=set()
    def add(self,path,digest=None,follow=False):
        path=Path(path)
        require(path.is_absolute() and path.is_file() and not path.is_symlink(),'missing/symbolic immutable input: '+str(path))
        path=path.resolve();require(path.name!='resource-ledger.json','mutable resource ledger must never be an immutable input')
        actual=sha(path);require(digest is None or digest==actual,'selected input changed: '+str(path))
        require(str(path) not in self.files or self.files[str(path)]==actual,'conflicting immutable input identity')
        self.files[str(path)]=actual
        if follow and path.suffix=='.json' and path not in self.expanded:
            self.expanded.add(path);self.walk(load(path))
        return path
    def model(self,path):
        path=self.add(path,follow=True);header=load(path);name=header.get('bin')
        require(isinstance(name,str) and Path(name).name==name,'unsafe selected model sidecar')
        self.add(path.with_name(name),header.get('bin_sha256'))
    def walk(self,value):
        if isinstance(value,dict):
            if isinstance(value.get('path'),str) and Path(value['path']).is_absolute() and isinstance(value.get('sha256'),str):
                self.add(value['path'],value['sha256'],follow=True)
            if isinstance(value.get('net_file'),str):
                self.model(value['net_file'])
                if isinstance(value.get('encoder_file'),str):self.add(value['encoder_file'],value.get('encoder_sha256'))
            for key,child in value.items():
                if key in ('input_hashes','provenance_hashes') and isinstance(child,dict):
                    for path,digest in child.items():self.add(path,digest,follow=True)
                self.walk(child)
        elif isinstance(value,list):
            for child in value:self.walk(child)


def fixed_inputs(phase):
    require(O.PHASES=={'gate':(98340000000,'argon-no-weight-decay:gate-001',1008),
                      'confirmation':(98350000000,'argon-no-weight-decay:confirmation-001',1008)},'fixed strength schedule changed')
    selected_path=R/'analysis/selected-candidate.json'
    selected=O.read_selected(selected_path)
    S=O.module('r8_strength_packet_model_identity',C/'jobs/paired_pilot_effect_v2.py')
    candidate=Path(selected['candidate']['net_file']).resolve()
    identity,selection_sha=O.selected_identity(candidate,S);O.runtime();tasks=O.phase_tasks(phase)
    require(len(tasks)==2016,'complete1008-deal strength schedule required')
    if phase=='confirmation':
        O.validate_confirmation(load(R/'analysis/gate-score.json'),identity,S.model_identity(O.G8,O.ENC),O.RUNTIME_SHA)
    pins=Pins();pins.add(selected_path,selection_sha,follow=True)
    F=O.module('r8_strength_packet_core',R/'jobs/frozen_probe.py')
    binding=F.runtime_core_binding(graph_sha256=identity['graph_sha256'])
    for path in binding['input_paths']:pins.add(path,follow=True)
    for path in (PYTHON,Path(__file__),HERE/'strength_eval.py',HERE/'development_eval.py',HERE/'frozen_probe.py',
                 HERE/'select_games_candidate.py',HERE/'fit_expert.py',HERE/'resource_budget.py',R/'PLAN.md',R/'SELECTION.md',R5/'PLAN.md',R5/'SELECTION.md',
                 R5/'inputs/source-manifest.json',R5/'jobs/launch.py',R5/'jobs/fit_validation.py',
                 R5/'jobs/fit_expert.py',R5/'jobs/aggregate_expert.py',R5/'jobs/select_games_candidate.py',
                 R5/'jobs/development_eval.py',O.R7/'jobs/resource_budget.py',R5/'jobs/resource_budget.py',R5/'jobs/lifecycle.py',
                 R5/'jobs/replay_knowledge.py',C/'jobs/onpolicy_supervised_job.py',C/'jobs/paired_pilot_effect_v2.py',
                 R1/'jobs/prepare_fixed_tasks.py',O.BIN,O.AUDIT_BIN,O.ENC,
                 R/'tasks'/phase/'all.jsonl',R/'tasks'/phase/'manifest.json'):
        pins.add(path,follow=True)
    pins.model(candidate);pins.model(O.G8)
    overlap=R/'inputs/qualification-overlap-check.json'
    if overlap.exists():pins.add(overlap,follow=True)
    if phase=='confirmation':pins.add(R/'analysis/gate-score.json',follow=True)
    return selected,candidate,pins


def completed(phase,shard,selected,pins):
    folder=R/'outputs'/f'{phase}-{shard:02}';meta=load(folder/'result.json')
    require(meta.get('complete') is True and meta.get('candidate')==selected['candidate']
        and meta.get('selection_sha256')==sha(R/'analysis/selected-candidate.json')
        and meta.get('phase')==phase and meta.get('shard')==shard and meta.get('shards')==12
        and meta.get('games')==336 and meta.get('critic_mode')=='originalG8'
        and meta.get('runtime_sha256')==O.RUNTIME_SHA,'complete unchanged336-game audited shard required')
    native=folder/'native';S=O.module('r8_packet_native_validation',C/'jobs/paired_pilot_effect_v2.py')
    audit=O.validate_native(S,load(native/'run.json'),folder/'tasks.jsonl',336,selected['candidate'],S.model_identity(O.G8,O.ENC),native)
    require(meta.get('knowledge_validation')==audit['knowledge_validation'] and meta.get('auditor_runtime')==audit['auditor_runtime'],
        'completed shard knowledge evidence changed')
    trace=load(folder/'games-command.json');job_id=trace.get('job_id','')
    require(job_id==f'r8-{phase}-{shard:02}','completed outer job identity differs')
    execution_path=C/'service/jobs'/job_id/'execution.json';execution=load(execution_path)
    require(execution.get('job_id')==job_id and execution.get('outcome')=='complete'
        and execution.get('returncode')==0 and execution.get('finished_epoch') is not None
        and not (folder/'FAILED.json').exists(),'completed outer shard failed or is unfinished')
    for path in sorted(folder.rglob('*')):
        if path.is_file():pins.add(path,follow=True)
    pins.add(execution_path,follow=True)
    for item in audit['evidence']:pins.add(item['path'],item['sha256'])
    return {'job_id':job_id,'wall_seconds':execution['finished_epoch']-execution['claimed_epoch']}


def prepare(phase,stage,out):
    out=Path(out).resolve();require(not out.exists(),'new R8 packet map required')
    selected,candidate,pins=fixed_inputs(phase)
    require(not (R/'analysis'/f'{phase}-score.json').exists(),'phase already scored')
    timings=[]
    if stage=='initial':
        indices=range(3);required=1500
    elif stage=='remaining':
        timings=[completed(phase,i,selected,pins) for i in range(3)]
        indices=range(3,12);required=1155
    else:
        timings=[completed(phase,i,selected,pins) for i in range(12)]
        indices=();required=30
    budget=O.BUDGET.resource_snapshot(root=R,service=C/'service')
    require(budget['remaining_category_seconds'][phase]>=required and budget['remaining_global_seconds']>=required,
            'time-only admission fails: full requested remainder must fit actual phase and ORIGINAL shared global caps')
    specs=[(f'r8-{phase}-{i:02}',R/'outputs'/f'{phase}-{i:02}',125,120,['eval','--shard',str(i),'--shards','12']) for i in indices]
    if stage=='score':specs=[(f'r8-{phase}-score',R/'outputs'/f'{phase}-score',30,25,['score','--shards','12'])]
    for name,target,outer,inner,args in specs:
        require(not target.exists(),'stage output already exists')
        require(not (R/'prepared-requests'/name).exists(),'request/resource ID already exists')
    packets=[]
    for name,target,outer,inner,args in specs:
        directory=R/'prepared-requests'/name;resource=directory/'resource.json';request_path=directory/'request.json'
        write_new(resource,dict(format='lorcana-r8-resource-job/1',job_id=name,category=phase,max_seconds=outer,
            global_cap_seconds=10800,phase_aggregate_cap_seconds=1500))
        argv=list(map(str,[PYTHON,HERE/'strength_eval.py',*args,'--phase',phase,'--candidate',candidate,
                          '--out',target,'--max-seconds',str(inner)]))
        request=dict(id=name,kind='evaluation',argv=argv,cwd=str(HERE),timeout_seconds=outer,
            source_manifest=str(R5/'inputs/source-manifest.json'),immutable_paths=sorted([*pins.files,str(resource.resolve())]),
            deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
        write_new(request_path,request)
        packets.append(dict(job_id=name,request={'path':str(request_path),'sha256':sha(request_path)},
            resource={'path':str(resource),'sha256':sha(resource)},argv=argv,outer_seconds=outer,wrapper_seconds=inner,
            output=str(target),queued=False,launched=False))
    result=dict(format='lorcana-r8-strength-packets/1',complete=True,prepared_only=True,phase=phase,stage=stage,
        candidate=selected['candidate'],selection={'path':str(R/'analysis/selected-candidate.json'),'sha256':sha(R/'analysis/selected-candidate.json')},
        stage_declared_seconds=sum(x['outer_seconds'] for x in packets),required_actual_allowance=required,
        completed_outer_timings=timings,actual_phase_remaining=budget['remaining_category_seconds'][phase],
        actual_global_remaining=budget['remaining_global_seconds'],phase_actual_cap_seconds=1500,global_original_cap_seconds=10800,
        all12_nominal_job_maxima_plus_score=1530,first3_nominal_maximum=375,remaining9_plus_score_requirement=1155,
        admission='Initial3 only; remaining9 only after all3 complete/audited/outerrc0 AND actual remaining>=1155; time-only, never interim-score based. If timing condition fails stop incomplete, never relax1500 actual cap.',
        input_hashes=dict(sorted(pins.files.items())),packets=packets,queued=False,launched=False,
        training=False,deck_mutations=False,deck_search=False,promotion=False,automatic_long_run=False)
    write_new(out,result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--phase',choices=('gate','confirmation'),required=True)
    p.add_argument('--stage',choices=('initial','remaining','score'),required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();value=prepare(a.phase,a.stage,a.out)
    print(json.dumps({'prepared_only':True,'packets':len(value['packets']),'queued':False,'launched':False}))
if __name__=='__main__':main()
