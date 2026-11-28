#!/usr/bin/env python3
"""Validate fixed expert-corpus generic fits and immutable pre-gate selections.

Artifact bookkeeping only. Reuses the frozen fixed-case/self-critic probe
validators and the actual generic-fit wrapper; never fits or runs a model.
"""
from __future__ import annotations
import importlib.util
from pathlib import Path
import re

HERE=Path(__file__).resolve().parent
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/argon-expert-selfplay-20261128'
R4=L/'planner/runs/argon-value-head-20261128'
SERVICE=L/'planner/runs/air-learning-chain-20261127/service'

def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value

S=module('expert_frozen_probe_validation',R4/'jobs/fit_validation.py')
F=module('expert_generic_fit_validation',HERE/'fit_expert.py')
require,load,sha,artifact,finite=S.require,S.load,S.sha,S.artifact,S.finite
model_identity,probe_model,same_path=S.model_identity,S.probe_model,S.same_path
check_wrapper,read_cases,read_probe_group=S.check_wrapper,S.read_cases,S.read_probe_group
FIXED_CASE_SHA,FIXED_MANIFEST_SHA=S.FIXED_CASE_SHA,S.FIXED_MANIFEST_SHA
G8_BIN_SHA256,ORIGINAL_V6_BIN_SHA256=S.G8_BIN_SHA256,S.ORIGINAL_V6_BIN_SHA256
PROBE_BINARY=R4/'bin/chain_value_head_probe'
PROBE_BINARY_SHA256='3705ec95645efa1834cdc1a97da72aae82265538c2d19cb822c61df59101499c'
FORMAT='lorcana-argon-expert-game-selection/1'
PASSES=(1,4,12)

def provenance_artifacts(command):
    """Hash-only bookkeeping may include EVAL_ONLY; never pass it as data."""
    learning=command.get('input_hashes');provenance=command.get('provenance_hashes',{})
    require(isinstance(learning,dict) and isinstance(provenance,dict),'invalid fit pin maps')
    by_path={};out=[]
    for mapping in (learning,provenance):
        for name,digest in mapping.items():
            p=Path(name)
            require(p.is_absolute() and isinstance(digest,str) and len(digest)==64,
                    'invalid fit provenance identity')
            canonical=str(p.resolve())
            require(canonical not in by_path or by_path[canonical]==digest,
                    'contradictory learning/provenance hash pins')
            by_path[canonical]=digest
    for name,digest in provenance.items():
        p=Path(name)
        require(str(p.resolve())==name and p.is_file() and not p.is_symlink() and sha(p)==digest,
                'fit provenance artifact changed or missing: '+str(p))
        out.append({'path':str(p.resolve()),'sha256':digest})
    return out

def pinned(command,path,why):
    p=Path(path).resolve();name=str(p);found=[]
    for mapping in (command.get('input_hashes',{}),command.get('provenance_hashes',{})):
        require(isinstance(mapping,dict),'invalid fit pin map')
        if name in mapping:found.append(mapping[name])
    require(found and len(set(found))==1 and p.is_file() and not p.is_symlink()
            and found[0]==sha(p),why)

def supervisor_execution(command,command_path):
    """Only the completed outer job admits an inner generic-fit result."""
    job_id=command.get('resource',{}).get('job_id')
    require(isinstance(job_id,str) and re.fullmatch(r'r5-[A-Za-z0-9][A-Za-z0-9_.-]{0,91}',job_id),
            'invalid fit supervisor job identity')
    path=SERVICE/'jobs'/job_id/'execution.json'
    require(path.is_file() and not path.is_symlink(),'completed fit supervisor execution absent')
    value=load(path)
    require(value.get('format')=='lorcana-air-bounded-supervisor/1' and value.get('job_id')==job_id
            and value.get('outcome')=='complete' and value.get('returncode')==0
            and finite(value.get('claimed_epoch')) and finite(value.get('finished_epoch'))
            and value['finished_epoch']>=value['claimed_epoch'],
            'outer fit supervisor did not complete successfully')
    pins=value.get('immutable_inputs');require(isinstance(pins,dict),'outer fit supervisor immutable pins absent')
    for mapping in (command['input_hashes'],command.get('provenance_hashes',{})):
        for name,digest in mapping.items():
            require(pins.get(name)==digest,'fit input/provenance was not pinned by actual supervisor: '+name)
    require(pins.get(str(Path(command_path).resolve()))==sha(command_path),
            'actual supervisor did not pin this exact generic-fit command')
    request=R/'prepared-requests'/job_id/'request.json'
    require(request.is_file() and not request.is_symlink() and pins.get(str(request.resolve()))==sha(request),
            'actual supervisor did not pin its original fit request')
    return {'execution':artifact(path),'request':artifact(request)}

def recheck_artifacts(value):
    if isinstance(value,dict):
        if isinstance(value.get('path'),str) and isinstance(value.get('sha256'),str):
            p=Path(value['path'])
            require(p.is_absolute() and p.is_file() and not p.is_symlink()
                    and sha(p)==value['sha256'],'validated artifact changed: '+str(p))
        for child in value.values():recheck_artifacts(child)
    elif isinstance(value,list):
        for child in value:recheck_artifacts(child)

def original_identity(encoder):
    identity=model_identity(F.INIT,encoder)
    require(identity['bin_sha256']==F.A.V6 and identity['net_sha256']==F.A.V6_HEADER
            and identity['encoder_sha256']==F.A.ENC and identity['graph_sha256']==F.A.GRAPH,
            'original migrated V6 parent identity changed')
    return identity

def runtime_core_binding(path,game_runtime=None,probe_common=None,graph_sha256=None,command=None):
    """Check the reviewed R4 runtime proof plus byte-exact R5 build extension."""
    path=Path(path).resolve();require(same_path(path,R/'inputs/core-runtime-binding.json'),'unexpected expert core binding path')
    data=load(path);inputs={path}
    require(data.get('format')=='lorcana-expert-core-runtime-binding/1'
            and data.get('complete') is True and data.get('valid') is True,'incomplete expert core binding')
    def ref(item):
        p=Path(item['path'])
        require(p.is_absolute() and p.is_file() and not p.is_symlink() and sha(p)==item['sha256'],
                'expert core binding artifact changed: '+str(p))
        inputs.add(p.resolve());return p.resolve()
    base_ref=data['base_binding'];require(same_path(base_ref['path'],R4/'inputs/core-runtime-binding.json')
        and base_ref['sha256']=='f0a514a44831e91bddd65b447f5d11b9adbc0e7a8b46e571825f5dbaa9d383f1',
        'expert binding does not extend the exact reviewed R4 core proof')
    base=S.runtime_core_binding(ref(base_ref),game_runtime,probe_common,graph_sha256)
    inputs.update(Path(p) for p in base['input_paths']);old=base['value']
    manifest_ref=data['source_manifest'];manifest=load(ref(manifest_ref));source_root=Path(manifest['source_root']).resolve()
    require(same_path(manifest_ref['path'],R/'inputs/source-manifest.json'),'wrong expert source manifest')
    mapping={}
    for item in manifest.get('files',[]):
        name=item.get('file');require(isinstance(name,str) and name and not Path(name).is_absolute()
            and '..' not in Path(name).parts and name not in mapping,'invalid expert source mapping')
        mapping[name]=item['sha256']
    old_manifest=load(ref(old['game_source_manifest']));old_mapping={x['file']:x['sha256'] for x in old_manifest['files']}
    require(len(old_mapping)==770 and all(mapping.get(k)==v for k,v in old_mapping.items()),
            'expert build changed or omitted a frozen core source file')
    for name,digest in old_mapping.items():ref({'path':str(source_root/name),'sha256':digest})
    prior=load(ref(old['probe_source_manifest']));prior_mapping={x['file']:x['sha256'] for x in prior['files']}
    require(all(mapping.get(k)==v for k,v in prior_mapping.items()),'expert build changed prior reviewed source')
    for name,digest in prior_mapping.items():ref({'path':str(source_root/name),'sha256':digest})
    collector_source='crates/planner/src/bin/chain_expert_selfplay.rs'
    require(collector_source in mapping,'expert collector source absent')
    ref({'path':str(source_root/collector_source),'sha256':mapping[collector_source]})
    build=load(ref(data['build_result']))
    require(build.get('complete') is True and build.get('training_updates')==0
        and build.get('source_manifest')==manifest_ref and build.get('unchanged_original_core_files')==770,
        'expert executable build/source identity differs')
    compiler=build.get('compiler',{})
    require(compiler.get('profile')==old['probe_runtime']['engine']['profile'],'expert compiler profile differs')
    for key in ('cargo','rustc'):ref({'path':compiler[key],'sha256':compiler[key+'_sha256']})
    version_log=ref({'path':compiler['version_log'],'sha256':compiler['version_log_sha256']})
    require(version_log.read_text().strip()==old['probe_runtime']['engine']['rustc'],
            'expert actual compiler version differs from reviewed self-critic runtime')
    binaries={x['path']:x['sha256'] for x in build.get('binaries',[])}
    collector=data['collector'];trainer=data['trainer']
    require(collector.get('engine')==trainer.get('engine')==old['probe_runtime']['engine'],
            'expert collector/trainer actual compiler/runtime differs')
    for component,name in ((collector,'chain_expert_selfplay'),(trainer,'cardnet_train')):
        executable=component['executable'];binary=ref(executable)
        require(same_path(binary,R/'bin'/name) and binaries.get(str(binary))==executable['sha256'],
                'expert executable path/hash differs from build')
    evidence=collector['evidence'];run=load(ref(evidence['run']));summary=load(ref(evidence['summary']));wrapper=load(ref(evidence['wrapper']))
    require(run.get('format')=='lorcana-expert-selfplay-data/1' and run.get('complete') is True
        and run.get('engine')==collector['engine'] and run.get('native_binary')==collector['executable']
        and run.get('source_core_manifest')==manifest_ref and summary.get('complete') is True
        and summary.get('valid') is True and summary.get('games')==summary.get('completed')==summary.get('verified_games')==1
        and all(summary.get(k)==0 for k in ('errors','unfinished','missing_games','verify_failed','knowledge_failures'))
        and wrapper.get('complete') is True and wrapper.get('binary_sha256')==collector['executable']['sha256'],
        'expert collector smoke does not prove the declared runtime')
    F.A.validate_policy(run['policy'])
    for item in run['record_files']+run['game_files']:ref(item)
    smoke_command=load(ref({'path':wrapper['command'],'sha256':wrapper['command_sha256']}))
    require(same_path(smoke_command['argv'][0],collector['executable']['path']),
            'expert smoke wrapper executed a different collector')
    for name,digest in smoke_command.get('input_hashes',{}).items():ref({'path':name,'sha256':digest})
    evidence=trainer['evidence'];identity=load(ref(evidence['identity_result']));raw_identity=load(ref(evidence['identity_log']))
    require(identity.get('complete') is True and identity.get('passed') is True
        and identity.get('model_execution') is False and identity.get('training_updates')==0
        and identity.get('trainer_identity')==raw_identity==trainer['engine']
        and identity.get('trainer_binary')==trainer['executable'],'generic trainer actual identity differs')
    helpers=load(ref(data['helper_checks']))
    require(helpers.get('complete') is True and helpers.get('passed') is True and helpers.get('tests')==14
        and helpers.get('actual_smoke_records_validated')==194 and helpers.get('model_execution') is False,
        'expert data/generic-helper interface was not validated')
    for item in helpers.get('source_files',[]):ref(item)
    auditor=data.get('auditor');require(isinstance(auditor,dict),'explicit saved-game knowledge auditor binding absent')
    audit_binary=ref(auditor['executable']);require(same_path(audit_binary,R/'bin/chain_eval_knowledge')
        and auditor.get('engine')==old['probe_runtime']['engine'],'knowledge auditor actual runtime differs')
    audit_manifest_ref=auditor['source_manifest'];audit_manifest=load(ref(audit_manifest_ref))
    audit_mapping={x['file']:x['sha256'] for x in audit_manifest.get('files',[])}
    audit_relative='crates/planner/src/bin/chain_eval_knowledge.rs'
    require(len(audit_mapping)==len(audit_manifest.get('files',[])) and set(audit_mapping)==set(mapping)|{audit_relative}
        and all(audit_mapping[k]==v for k,v in mapping.items()),'knowledge auditor changed prior source or omitted coverage')
    audit_root=Path(audit_manifest['source_root']).resolve()
    for name,digest in audit_mapping.items():ref({'path':str(audit_root/name),'sha256':digest})
    audit_build=load(ref(auditor['build_result']))
    audit_compiler=audit_build.get('compiler',{})
    require(audit_build.get('complete') is True and audit_build.get('source_manifest')==audit_manifest_ref
        and all(audit_compiler.get(k)==compiler[k] for k in ('rustc','rustc_sha256','cargo','cargo_sha256','profile'))
        and any(x==auditor['executable'] for x in audit_build.get('binaries',[])),
        'knowledge auditor executable/source/compiler build proof differs')
    audit_version=ref({'path':audit_compiler['version_log'],'sha256':audit_compiler['version_log_sha256']})
    require(audit_version.read_text().strip()==auditor['engine']['rustc'],'knowledge auditor compiler version differs')
    control=load(ref(auditor['control']))
    require(control.get('format')=='lorcana-eval-knowledge-audit/1'
        and all(control.get(k) is True for k in ('complete','valid','finished'))
        and control.get('games')==control.get('verified_games')==control.get('expected_games')==336
        and all(control.get(k)==0 for k in ('knowledge_failures','games_with_knowledge_failures',
            'replay_failures','missing','extra','duplicates','errors'))
        and control.get('auditor_binary')==auditor['executable'] and control.get('auditor_engine')==auditor['engine']
        and control.get('evaluated_engine')==old['game_runtime']['engine'],
        'saved R4 integration does not validate the bound knowledge auditor')
    for item in control.get('source_files',[]):ref(item)
    encoder=ref(data['encoder'])
    require(data['encoder']==old['encoder'] and data.get('graph_sha256')==F.A.GRAPH
            and (graph_sha256 is None or graph_sha256==F.A.GRAPH),'expert encoder/graph differs')
    if command is not None:
        provenance_artifacts(command)
        for p in inputs:pinned(command,p,'expert core binding/source inputs were not pinned before fit')
    return {'artifact':artifact(path),'value':data,'input_paths':sorted(map(str,inputs)),
            'base_binding':base['artifact']}

def read_fit(result_path,encoder,selection_inputs=None):
    """Read ONE complete fixed generic fit; returns identity,passes,evidence."""
    result_path=Path(result_path).resolve();result=load(result_path)
    require(result.get('format')=='lorcana-expert-generic-fit/1' and result.get('complete') is True
            and result.get('passes') in (1,4,12) and result.get('generic_trainer_unchanged') is True
            and result.get('policy_ce') is True and result.get('finite_weights') is True
            and all(result.get(k) is False for k in ('deck_mutations','deck_search','promotion','automatic_long_run')),
            'incomplete or nonprescribed generic fit')
    require(not (result_path.parent/'FAILED.json').exists(),'generic fit wrapper has preserved failure')
    command_ref=result.get('command');require(isinstance(command_ref,dict),'fit command provenance absent')
    recheck_artifacts(command_ref);command=load(command_ref['path'])
    argv,source=F.validate_command(command)
    provenance=provenance_artifacts(command)
    execution=supervisor_execution(command,command_ref['path'])
    require(command['passes']==result['passes'] and Path(command['native_out']).resolve().is_relative_to(R.resolve())
            and not (Path(command['native_out'])/'FAILED.json').exists(),'fit recipe/output provenance differs')
    actual=F.verify_result(command,source)
    require(all(result.get(k)==v for k,v in actual.items())
            and result.get('corpus_summary')==command['corpus_summary']
            and result.get('value_target')=='actual expert game outcome z; q_weight0',
            'generic fit completion differs from actual scope/finite outputs')
    require(all(result.get(k) is True for k in ('complete','finite_weights','generic_trainer_unchanged')),
            'finite full-model fit required')
    identity=model_identity(Path(command['native_out'])/'net.json',encoder)
    initial=original_identity(encoder)
    require(identity['graph_sha256']==initial['graph_sha256'] and identity['config']==initial['config']
            and identity['encoder_sha256']==initial['encoder_sha256'],
            'generic fit does not retain original V6 architecture/encoder')
    if selection_inputs is not None:
        for path in selection_inputs:pinned(command,path,'selection input was not pinned in reviewed fit command')
    evidence={'result':artifact(result_path),'command':command_ref,
              'stats':actual['stats'],'header':actual['header'],'weights':actual['weights'],
              'corpus_summary':command['corpus_summary'],
              'immutable_inputs':[{'path':p,'sha256':h} for p,h in command['input_hashes'].items()],
              'provenance_inputs':provenance,'supervisor_execution':execution['execution'],
              'supervisor_request':execution['request']}
    recheck_artifacts(evidence)
    return {'passes':result['passes'],'identity':identity,'initial':initial,'evidence':evidence}

def admitted_candidate(net,fit_result_or_summary_path=None,encoder=None):
    """Return(identity,passes_or_None,tag) for gameplay wrapper admission."""
    encoder=encoder or L/'planner/runs/meta-learning-repair-20261127/assets/encoder.json'
    if same_path(net,F.INIT):
        require(fit_result_or_summary_path is None,'parent control must not masquerade as a fit')
        return original_identity(encoder),None,'parent'
    require(fit_result_or_summary_path is not None,'candidate needs its complete generic-fit result')
    fit=read_fit(fit_result_or_summary_path,encoder)
    require(same_path(net,fit['identity']['net_file']),'candidate path differs from actual generic-fit output')
    return fit['identity'],fit['passes'],f"pass{fit['passes']:02}"

def assert_gate_unopened(run_root=R):
    S.assert_gate_unopened(run_root)
    for phase in ('gate','confirmation'):
        base=Path(run_root)/'data'/phase
        require(not base.exists() or not any(base.rglob('run.json')),'fresh gate native results already exist')

def read_selection(path,encoder,run_root=R):
    """Return the checked decision JSON for independent strength wrappers."""
    require(same_path(run_root,R),'wrong expert run root')
    value=load(path)
    require(value.get('format')==FORMAT and value.get('complete') is True and value.get('valid') is True
            and value.get('status')=='selected' and value.get('selected_passes') in (1,4,12)
            and value.get('decision_before_fresh_gate') is True and value.get('gameplay_strength_claim') is False
            and value.get('runtime_contract')=={'critic':'candidate:self','mulligan':'originalG8','sims':64}
            and all(value.get(k) is False for k in ('deck_mutations','deck_search','promotion','automatic_long_run')),
            'no valid frozen expert-corpus candidate selection')
    recheck_artifacts(value)
    candidate=value.get('candidate');require(isinstance(candidate,dict),'selected identity absent')
    require(candidate==model_identity(candidate['net_file'],encoder),'selected model/encoder bytes changed')
    candidates=value.get('candidates',[])
    require(len(candidates)==3 and sorted(c.get('passes') for c in candidates)==[1,4,12],
            'selection omitted a prescribed finite fit')
    matches=[c for c in candidates if c.get('passes')==value['selected_passes']]
    require(len(matches)==1 and matches[0].get('identity')==candidate
            and matches[0].get('eligibility',{}).get('eligible') is True,'selected fit differs from eligible finite candidate')
    parent=value.get('controls',{}).get('original_v6_parent',{});parent_score=parent.get('games',{}).get('metrics',{}).get('score')
    require(finite(parent_score),'original V6 development score absent')
    control_hashes={ORIGINAL_V6_BIN_SHA256,G8_BIN_SHA256}
    for item in candidates:
        metrics=item.get('metrics',{});eligibility=item.get('eligibility',{})
        require(finite(metrics.get('score')) and metrics.get('games')==384 and metrics.get('deal_clusters')==96,
                'selected report lacks complete finite development evidence')
        expected=(metrics['score']>.5 and metrics['score']>parent_score
                  and not eligibility.get('guarded_proof_drop_case_ids')
                  and item.get('identity',{}).get('bin_sha256') not in control_hashes)
        require(eligibility.get('eligible') is expected,'selected report eligibility conflicts with fixed criteria')
    eligible=[c for c in candidates if c['eligibility']['eligible']]
    best=max(eligible,key=lambda c:(c['metrics']['score'],-c['passes']))
    require(best['passes']==value['selected_passes'] and value.get('selected_metrics')==best['metrics'],
            'selected model is not the fixed gameplay-score/pass-count winner')
    fit=read_fit(matches[0]['fit']['result']['path'],encoder)
    require(fit['identity']==candidate and fit['passes']==value['selected_passes'],
            'selected generic fit provenance changed')
    require(parent.get('identity')==original_identity(encoder),
            'selection parent is not original migrated V6')
    return value
