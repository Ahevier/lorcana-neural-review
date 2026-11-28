#!/usr/bin/env python3
"""One bounded fit on the verified three-batch on-policy training aggregate.

Never starts a gate. A valid run can finish with no candidate exported.
All training semantics and snapshots are native; this wrapper pins the inputs.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import run_onpolicy_gate as G
from onpolicy_supervised_job import SupervisedJob

H=G.H;L,R,OLD,AC=G.L,G.R,G.OLD,G.AC
require,load,sha,rows,atomic=G.require,G.load,G.sha,G.rows,G.atomic
SEED=96_450_000_000
SOURCE=R/'outputs/onpolicy-data-001'
FIT=R/'outputs/onpolicy-fit-v2-001'
SPLIT_RULE='validation iff mix64(game / 2) % 5 == 0; both starting-seat games of an original deal stay together'


def contains_value(tree,value):
    """Accept explicit aggregate provenance without imposing a second schema."""
    if tree==value:return True
    if isinstance(tree,dict):return any(contains_value(v,value) for v in tree.values())
    if isinstance(tree,list):return any(contains_value(v,value) for v in tree)
    return False


def validate_counts(run,summary,games,aggregate=False):
    suffix='-aggregate/1' if aggregate else '/1'
    require(run.get('format')=='lorcana-cardnet-onpolicy-teacher-data'+suffix
            and summary.get('format')=='lorcana-cardnet-onpolicy-teacher-summary'+suffix
            and run.get('training_data') is True and run.get('policy_updates')==0
            and run.get('deck_mutations') is False and run.get('deck_search') is False
            and run.get('verify') is True and run.get('games')==games,
            'source is not fixed verified on-policy training data')
    require(summary.get('valid') is True
            and all(summary.get(k)==games for k in ('games','expected_games','completed','verified_games'))
            and all(summary.get(k)==0 for k in ('errors','unfinished','missing_games','verify_failed')),
            'training source incomplete or failed verification')
    require(all(run.get(k)==summary.get(k) for k in ('checkpoint','behavior','teacher')),
            'source run/summary identities differ')


def validate_aggregate(source,init,encoder):
    source=source.resolve();run_path=source/'run.json';summary_path=source/'summary.json'
    require(not any((p/'EVAL_ONLY').exists() for p in [source,*source.parents]),'evaluation source forbidden')
    run,summary=load(run_path),load(summary_path);validate_counts(run,summary,288,aggregate=True)
    task_path=R/'onpolicy-training/tasks.jsonl';task_rows=G.BASE.assert_fixed_tasks(OLD,task_path,'training')
    require(len(task_rows)==288 and run.get('tasks')==str(task_path)
            and run.get('tasks_sha256')==sha(task_path),'aggregate must use the entire pinned 288-game schedule')
    checkpoint=run['checkpoint'];baseline=G.S.model_identity(init,encoder)
    require(checkpoint.get('net')==str(init) and checkpoint.get('header_sha256')==baseline['net_sha256']
            and checkpoint.get('bin_sha256')==baseline['bin_sha256']
            and checkpoint.get('encoder')==str(encoder) and checkpoint.get('encoder_sha256')==sha(encoder),
            'training teacher/student are not frozen G8')
    for name,sims in (('behavior',64),('teacher',1024)):
        role=run.get(name,{})
        require(role.get('sims')==sims,'source behavior/teacher budget differs')
    require(run['behavior'].get('rng_domain')!=run['teacher'].get('rng_domain'),
            'teacher must use an independent RNG domain')
    records=summary.get('record_files',[]);require(bool(records),'aggregate CNR manifest missing')
    record_paths=[]
    for record in records:
        path=Path(record['path']).resolve()
        require(path.is_relative_to(source) and path.suffix=='.cnr' and type(record.get('records')) is int
                and record['records']>=0 and sha(path)==record.get('sha256'),'aggregate CNR identity differs')
        record_paths.append(path)
    require(len(set(record_paths))==len(record_paths)
            and type(summary.get('decisions')) is int and summary['decisions']>=0
            and sum(r['records'] for r in records)==summary['decisions'],
            'aggregate CNR count differs from summary')
    child_dirs=sorted({p.parent for p in record_paths})
    require(len(child_dirs)==3 and source not in child_dirs,'exactly three child collections are required')
    aggregation=run.get('aggregation',{})
    children=aggregation.get('children',[])
    require(aggregation.get('format')=='lorcana-onpolicy-source-aggregation/1' and len(children)==3,
            'explicit three-child aggregation metadata missing')
    child_metadata={Path(c.get('directory','')).resolve():c for c in children}
    require(set(child_metadata)==set(child_dirs),'aggregate child directories differ from CNR sources')
    expected={t['game']:t for t in task_rows};seen=set();paths=[run_path,summary_path,task_path,*record_paths]
    aggregate_rows=[]
    for child in child_dirs:
        crp,csp=child/'run.json',child/'summary.json';cr,cs=load(crp),load(csp);validate_counts(cr,cs,96)
        require(all(cr.get(k)==run.get(k) for k in ('checkpoint','behavior','teacher','cnr_format','max_plies')),
                'a child collection differs from the aggregate roles/record format')
        meta=child_metadata[child]
        require(meta.get('run_sha256')==sha(crp) and meta.get('summary_sha256')==sha(csp)
                and isinstance(cr.get('command'),list) and meta.get('command')==cr['command'],
                'aggregate must explicitly preserve every child command/run/summary hash')
        child_tasks=Path(cr.get('tasks',''))
        require(child_tasks.is_absolute() and cr.get('tasks_sha256')==sha(child_tasks),'child tasks changed')
        ts=rows(child_tasks);require(len(ts)==96,'child game budget differs')
        for task in ts:
            game=task.get('game');require(game in expected and expected[game]==task and game not in seen,
                                        'child tasks overlap, mutate, or escape the original schedule')
            seen.add(game)
        declared={r['path']:r for r in cs.get('record_files',[])}
        combined={r['path']:r for r in records if Path(r['path']).resolve().parent==child}
        require(declared==combined,'aggregate changed a child CNR manifest')
        game_rows=[]
        for shard in sorted(child.glob('games-*.jsonl')):
            paths.append(shard);game_rows+=rows(shard)
        require(len(game_rows)==96,'child student replay rows missing')
        child_ids=set()
        for row in game_rows:
            game=row.get('game');require(game in {t['game'] for t in ts} and game not in child_ids,
                                       'unknown/duplicate child game')
            require(row.get('status') in ('completed','draw') and row.get('verified') is True
                    and row.get('recorded') is True,'unverified/unfinished student trajectory')
            require(row.get('pair')==expected[game]['pair'] and row.get('start')==expected[game]['start']
                    and row.get('decks')==expected[game]['decks'],'student replay differs from task identity')
            child_ids.add(game);aggregate_rows.append(row)
        paths += [crp,csp,child_tasks]
    require(seen==set(expected) and len(aggregate_rows)==288,'aggregate does not cover all 288 source games exactly once')
    return paths


def validate_teacher(score):
    G.validate_teacher_confirmation(score)


def validate_recipe(result):
    require(result.get('complete') is True and result.get('format')=='lorcana-onpolicy-preserved-actor-fit/1'
            and result.get('split_rule')==SPLIT_RULE and result.get('implementation_version')==2,
            'native fit result/split/version differs')
    recipe=result.get('recipe',{})
    expected={'seed':SEED,'threads':2,'steps_maximum':2048,'batch':128,'learning_rate':.0001,
              'checkpoints':[64,128,256,512,1024,2048]}
    require(all(recipe.get(k)==v for k,v in expected.items()),'native fitting recipe differs')
    require(recipe.get('protected_validation_rule')=={'minimum_tie_aware_g8_row_max_agreement':.99,
            'maximum_mean_kl_from_g8':.005,'stop_at_first_breach':True},'native protection rule differs')
    require(recipe.get('sampling')=='uniform over ALL training-state records with replacement; no correction oversampling',
            'native training must sample all states uniformly')
    if result.get('stop_reason')=='empty_training_or_validation_cohort':
        names=('training_correction','training_protected_anchor','validation_correction','validation_protected_anchor')
        counts=result.get('cohort_counts',{})
        require(set(counts)==set(names) and all(type(counts[k]) is int and counts[k]>=0 for k in names),
                'valid-empty result lacks complete cohort counts')
        empty=[k for k in names if counts[k]==0]
        require(bool(empty) and result.get('empty_cohorts')==empty and recipe.get('cohort_counts')==counts,
                'empty-cohort reasons disagree with counts')
        require(result.get('exported') is False and result.get('promotion') is False
                and result.get('training_started') is False and result.get('optimizer_steps')==0
                and result.get('frozen_value_head_unchanged') is True
                and result.get('snapshots')==[] and result.get('selected_snapshot') is None
                and result.get('checkpoint') is None and bool(result.get('no_candidate_reason'))
                and isinstance(result.get('baseline'),dict) and bool(result['baseline'])
                and isinstance(result.get('source'),dict) and bool(result['source']),
                'empty-cohort outcome must retain provenance and export no weights')
        for scope,cohort,key in (('training','correction','training_correction'),
                                ('training','protected_anchor','training_protected_anchor'),
                                ('validation','correction','validation_correction'),
                                ('validation','protected_anchor','validation_protected_anchor')):
            metric=result.get('start',{}).get(scope,{}).get(cohort,{})
            require(metric.get('records')==counts[key],'empty result lost a start cohort count')
            if not counts[key]:require(metric.get('empty') is True,'empty cohort needs explicit metric absence')
        return None
    return G.validate_fit_report(result,allow_no_export=True)


def validate_snapshot_archives(report,fit_dir,init=None):
    """Every reached snapshot must have immutable weights, even if rejected."""
    fit_dir=Path(fit_dir).resolve();paths=[];seen=set()
    for snap in report.get('snapshots',[]):
        weights=snap.get('weights',{})
        require(type(snap.get('step')) is int and weights.get('step')==snap['step'],
                'snapshot weights have the wrong step')
        expected=fit_dir/'snapshots'/f"step-{snap['step']:04}"/'net.json'
        path=Path(weights.get('path','')).resolve()
        require(path==expected and path not in seen,'snapshot path is wrong or duplicated')
        seen.add(path);model_paths=H.model_files(path)
        require(weights.get('header_sha256')==sha(path) and weights.get('bin_sha256')==sha(model_paths[1]),
                'snapshot weights/header differ from their recorded hashes')
        if init is not None:
            require(G.value_head_bytes(path)==G.value_head_bytes(init),'archived snapshot changed frozen value arrays')
        paths+=model_paths
    selected=report.get('selected_snapshot')
    if isinstance(selected,dict):
        archived=next((s for s in report['snapshots'] if s['step']==selected['step']),None)
        require(archived is not None and selected.get('weights')==archived.get('weights'),
                'selected snapshot archive differs from the retained snapshot')
        require(report.get('checkpoint',{}).get('bin_sha256')==selected['weights']['bin_sha256'],
                'selected final weights differ from the archived selected weights')
    return paths


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--max-seconds',type=int,default=1720)
    a=p.parse_args();require(0<a.max_seconds<=1720,'hard job cap is 1720 seconds')
    evidence=R/'outputs/onpolicy-fit-check-v2-001';evidence.mkdir(parents=True,exist_ok=False);job=SupervisedJob(evidence,a.max_seconds)
    try:
        job.check();require(not FIT.exists(),'refuse to resume/overwrite native fitting')
        init=OLD/'assets/g8/net-008.json';encoder=OLD/'assets/encoder.json';binary=R/'bin/chain_onpolicy_fit-v2'
        source_paths=validate_aggregate(SOURCE,init,encoder)
        teacher_path=R/'outputs/teacher-depth-confirmation-check-001/score.json'
        teacher=load(teacher_path);validate_teacher(teacher)
        original_teacher_path=R/'outputs/teacher-depth-check-001/score.json';original_teacher=load(original_teacher_path)
        require(original_teacher.get('format')=='lorcana-G8-depth-teacher-diagnostic/1'
                and original_teacher.get('valid') is True and original_teacher.get('games')==384,
                'original teacher diagnostic evidence missing')
        original_qualified=(G.finite(original_teacher.get('score')) and original_teacher['score']>=.52
                            and G.finite(original_teacher.get('lower')) and original_teacher['lower']>.5)
        require(not original_qualified,'preserved original teacher diagnostic must remain a failed qualification')
        teacher_command_path=teacher_path.with_name('command.json');teacher_command=load(teacher_command_path)
        require(all(sha(Path(p))==h for p,h in teacher_command.get('inputs',{}).items())
                and bool(teacher_command.get('inputs')),'teacher diagnostic inputs changed')
        prepared_path=R/'inputs/onpolicy-task-manifest.json';prepared=load(prepared_path)
        require(prepared.get('source_bank_sha256')==sha(OLD/'data/bank-train.json')
                and prepared.get('source_prepare_sha256')==sha(OLD/'code/prepare.py')
                and any(x.get('sha256')==sha(R/'onpolicy-training/tasks.jsonl')
                        and x.get('sample_seed')=='air-chain:onpolicy-training-001' for x in prepared.get('plans',[])),
                'source task preparation changed')
        paths=[Path(__file__),Path(__file__).with_name('test_run_onpolicy_fit_v2.py'),
               Path(__file__).with_name('onpolicy_supervised_job.py'),Path(__file__).with_name('test_onpolicy_supervised_job.py'),
               Path(G.__file__),Path(H.__file__),
               Path(G.S.__file__),OLD/'code/run.py',OLD/'code/prepare.py',R/'ONPOLICY_REPAIR.md',R/'TEACHER_CONFIRMATION.md',prepared_path,
               OLD/'data/bank-train.json',R/'onpolicy-training/manifest.json',binary,
               R/'jobs/build_onpolicy_fit_v2.py',R/'ONPOLICY_IMPLEMENTATION_V2.md',L/'worktrees/air-learning-chain-20261127/crates/planner/src/bin/chain_onpolicy_fit_v2.rs',
               teacher_path,teacher_command_path,original_teacher_path,R/'jobs/teacher_depth_confirm.py',
               R/'teacher-depth-confirmation/tasks.jsonl',R/'teacher-depth-confirmation/manifest.json',
               encoder,encoder.with_suffix('.bin')]
        paths+=H.model_files(init)+source_paths
        for folder in (R/'outputs/teacher-depth-001',R/'outputs/teacher-depth-confirmation-001'):
            paths += [folder/'run.json',folder/'summary.json',*sorted(folder.glob('eval-*.jsonl'))]
        frozen=H.entries(paths)
        atomic(evidence/'input-manifest.json',{'format':'lorcana-onpolicy-fit-inputs/1','files':frozen,
                'max_seconds':a.max_seconds,'fit_seed':SEED,'teacher_confirmation':teacher,
                'original_teacher_diagnostic':original_teacher,'original_diagnostic_qualified':False,
                'teacher_blocks_pooled':False,
                'no_automatic_gate':True,'publication':False,'deck_mutations':False})
        cmd=[binary,'--init',init,'--source',SOURCE,'--out',FIT,'--threads','2','--seed',str(SEED)]
        job.run(cmd,'onpolicy-fit')
        require(H.entries(paths)==frozen,'frozen inputs changed during native fitting')
        result=load(FIT/'result.json');selected=validate_recipe(result)
        snapshot_paths=validate_snapshot_archives(result,FIT,init)
        exported=result.get('exported') is True
        if exported:
            candidate,selected_again,baseline,policy,_=G.candidate_files(FIT,result,init,encoder)
            require(selected==selected_again,'selected snapshot changed during validation')
        else:
            require(not (FIT/'net.json').exists() and not (FIT/'net.bin').exists(),
                    'native reported no candidate but left exported model files')
            candidate=None;policy=None
        atomic(evidence/'result.json',{'format':'lorcana-onpolicy-fit-job/1','complete':True,'exported':exported,
                'candidate':str(candidate) if candidate else None,'candidate_identity':policy,'selected_snapshot':selected,
                'native_result':str(FIT/'result.json'),'native_result_sha256':sha(FIT/'result.json'),
                'input_manifest_sha256':sha(evidence/'input-manifest.json'),'stop_reason':result['stop_reason'],
                'teacher_confirmation_sha256':sha(teacher_path),'original_teacher_diagnostic_sha256':sha(original_teacher_path),
                'original_diagnostic_qualified':False,'teacher_blocks_pooled':False,
                'snapshot_artifacts':H.entries(snapshot_paths),
                'no_candidate_reason':None if exported else result.get('no_candidate_reason','No improved admissible snapshot under the pinned development protection rule'),
                'promotion':False,'publication':False,'automatic_gate_started':False,'automatic_long_run':False})
        print(json.dumps({'complete':True,'exported':exported,'selected_snapshot':selected,
                          'gate_started':False,'promotion':False}),flush=True)
    except BaseException as exc:
        atomic(evidence/'FAILED.json',{'complete':False,'reason':str(exc),'promotion':False,'automatic_gate_started':False});raise
    finally:job.close()


if __name__=='__main__':main()
