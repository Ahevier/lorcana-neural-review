#!/usr/bin/env python3
"""Prepare explicit R7 strength requests only. Never queues, runs or promotes."""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('r7_tested_strength_packets',HERE/'strength_eval.py')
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
    require(O.PHASES=={'gate':(98300000000,'argon-policy-only:gate-001',1008),
                      'confirmation':(98310000000,'argon-policy-only:confirmation-001',1008)},'fixed strength schedule changed')
    selected_path=R/'analysis/selected-candidate.json'
    selected=O.read_selected(selected_path)
    S=O.module('r7_strength_packet_model_identity',C/'jobs/paired_pilot_effect_v2.py')
    candidate=Path(selected['candidate']['net_file']).resolve()
    identity,selection_sha=O.selected_identity(candidate,S);O.runtime();tasks=O.phase_tasks(phase)
    require(len(tasks)==2016,'complete1008-deal strength schedule required')
    if phase=='confirmation':
        O.validate_confirmation(load(R/'analysis/gate-score.json'),identity,S.model_identity(O.G8,O.ENC),O.RUNTIME_SHA)
    pins=Pins();pins.add(selected_path,selection_sha,follow=True)
    F=O.module('r7_strength_packet_core',R/'jobs/frozen_probe.py')
    binding=F.runtime_core_binding(graph_sha256=identity['graph_sha256'])
    for path in binding['input_paths']:pins.add(path,follow=True)
    for path in (PYTHON,Path(__file__),HERE/'strength_eval.py',HERE/'development_eval.py',HERE/'frozen_probe.py',
                 HERE/'select_games_candidate.py',HERE/'fit_expert.py',HERE/'resource_budget.py',R/'PLAN.md',R/'SELECTION.md',R5/'PLAN.md',R5/'SELECTION.md',
                 R5/'inputs/source-manifest.json',R5/'jobs/launch.py',R5/'jobs/fit_validation.py',
                 R5/'jobs/fit_expert.py',R5/'jobs/aggregate_expert.py',R5/'jobs/select_games_candidate.py',
                 R5/'jobs/development_eval.py',R5/'jobs/resource_budget.py',R5/'jobs/lifecycle.py',
                 R5/'jobs/replay_knowledge.py',C/'jobs/onpolicy_supervised_job.py',C/'jobs/paired_pilot_effect_v2.py',
                 R1/'jobs/prepare_fixed_tasks.py',O.BIN,O.AUDIT_BIN,O.ENC,
                 R/'tasks'/phase/'all.jsonl',R/'tasks'/phase/'manifest.json'):
        pins.add(path,follow=True)
    pins.model(candidate);pins.model(O.G8)
    overlap=R/'inputs/qualification-overlap-check.json'
    if overlap.exists():pins.add(overlap,follow=True)
    if phase=='confirmation':pins.add(R/'analysis/gate-score.json',follow=True)
    return selected,candidate,pins


def prepare(phase,stage,out):
    out=Path(out).resolve();require(not out.exists(),'new packet-map output required')
    selected,candidate,pins=fixed_inputs(phase)
    specifications=[]
    if stage=='shards':
        for shard in range(12):
            outer,inner=(125,120) if shard<3 else (117,112)
            specifications.append((f'r7-{phase}-{shard:02}',R/'outputs'/f'{phase}-{shard:02}',outer,inner,
                                   ['eval','--shard',str(shard),'--shards','12']))
    else:
        for shard in range(12):
            folder=R/'outputs'/f'{phase}-{shard:02}';meta=load(folder/'result.json')
            require(meta.get('complete') is True and meta.get('candidate')==selected['candidate']
                and meta.get('selection_sha256')==sha(R/'analysis/selected-candidate.json')
                and meta.get('phase')==phase and meta.get('shard')==shard and meta.get('shards')==12
                and meta.get('games')==336 and meta.get('critic_mode')=='originalG8'
                and meta.get('knowledge_validation',{}).get('complete') is True,
                'all12 complete unchanged336-game audited shards required before score preparation')
            for path in sorted(folder.rglob('*')):
                if path.is_file():pins.add(path,follow=True)
        require(not (R/'analysis'/f'{phase}-score.json').exists(),'independent strength verdict already exists')
        specifications=[(f'r7-{phase}-score',R/'outputs'/f'{phase}-score',30,25,['score','--shards','12'])]
    budget=O.BUDGET.resource_snapshot(root=R,service=C/'service')
    required=1458 if stage=='shards' else 30
    require(budget['remaining_category_seconds'][phase]>=required and budget['remaining_global_seconds']>=required,
            'actual shared budget cannot admit the FULL declared phase remainder')
    # Preflight every destination before writing any request or resource.
    for name,native,outer,inner,args in specifications:
        require(not native.exists(),'strength stage output already exists: '+str(native))
        directory=R/'prepared-requests'/name
        require(not directory.exists(),'resource/request ID already prepared: '+name)
    packets=[]
    for name,native,outer,inner,args in specifications:
        directory=R/'prepared-requests'/name;resource=directory/'resource.json';request_path=directory/'request.json'
        write_new(resource,dict(format='lorcana-r7-resource-job/1',job_id=name,category=phase,max_seconds=outer,
            global_cap_seconds=10800,phase_aggregate_cap_seconds=1500))
        argv=list(map(str,[PYTHON,HERE/'strength_eval.py',*args,'--phase',phase,'--candidate',candidate,
                          '--out',native,'--max-seconds',str(inner)]))
        immutable=sorted([*pins.files,str(resource.resolve())])
        request=dict(id=name,kind='evaluation',argv=argv,cwd=str(HERE),timeout_seconds=outer,
            source_manifest=str(R5/'inputs/source-manifest.json'),immutable_paths=immutable,
            deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
        write_new(request_path,request)
        packets.append(dict(job_id=name,request={'path':str(request_path),'sha256':sha(request_path)},
            resource={'path':str(resource),'sha256':sha(resource)},argv=argv,outer_seconds=outer,wrapper_seconds=inner,
            output=str(native),depends_on_previous_packet=True,queued=False,launched=False))
    result=dict(format='lorcana-r7-strength-packets/1',complete=True,prepared_only=True,phase=phase,stage=stage,
        selected_candidate=selected['candidate'],selected_passes=selected['selected_passes'],
        selection={'path':str(R/'analysis/selected-candidate.json'),'sha256':sha(R/'analysis/selected-candidate.json')},
        phase_games=4032,phase_deals=1008,phase_aggregate_actual_cap_seconds=1500,
        declared_seconds_this_map=sum(p['outer_seconds'] for p in packets),
        full_phase_declared_seconds=1458,actual_phase_remaining=budget['remaining_category_seconds'][phase],
        actual_global_remaining=budget['remaining_global_seconds'],
        note='Full phase declaration3x125+9x117+30=1458seconds. First3 wrappers120, remaining9 initially112, score25. Only a separately reviewed time-only helper may raise later unused caps after actual budget measurement. New R7 BudgetJob dynamically includes all prior R5/R6 costs and failures under the ORIGINAL10800 global cap. No queue or reset.',
        shared_ledger_root=str(R),input_hashes=dict(sorted(pins.files.items())),packets=packets,
        queued=False,launched=False,training=False,deck_mutations=False,deck_search=False,promotion=False,automatic_long_run=False)
    write_new(out,result);return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--phase',choices=('gate','confirmation'),required=True)
    p.add_argument('--stage',choices=('shards','score'),required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();result=prepare(a.phase,a.stage,a.out)
    print(json.dumps({'prepared_only':True,'packets':len(result['packets']),'queued':False,'launched':False}))
if __name__=='__main__':main()
