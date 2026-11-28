#!/usr/bin/env python3
"""One fresh universal on-policy-repair gate or independent confirmation.

Evaluation only: no fitting, candidate alteration, pooling, publication or next run.
Root alone enqueues this job after an admissible native fitter export exists.
"""
from __future__ import annotations
import argparse
from collections import Counter
import math
from pathlib import Path
import statistics
import subprocess
import os
import json
import run_route_gate as H
from onpolicy_supervised_job import SupervisedJob

L,R,OLD,AC=H.L,H.R,H.OLD,H.AC
S,BASE=H.S,H.BASE
require,load,sha,rows,atomic=H.require,H.load,H.sha,H.rows,H.atomic
BASE.PROMOTION_Z=statistics.NormalDist().inv_cdf(.95)
PHASES={'gate':(96_660_000_000,'air-chain:onpolicy-gate-001'),
        'confirmation':(96_670_000_000,'air-chain:onpolicy-confirmation-001')}
CHECKPOINTS=(64,128,256,512,1024,2048)


def finite(x):return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)


def validate_teacher_confirmation(score):
    require(score.get('format')=='lorcana-G8-depth-teacher-confirmation/1' and score.get('valid') is True
            and score.get('games')==1152 and score.get('clusters')==288 and score.get('cluster_sizes')==[4]
            and finite(score.get('score')) and score['score']>=.52
            and finite(score.get('lower')) and score['lower']>.5
            and score.get('qualifies_for_collection') is True
            and score.get('previous_diagnostic_games')==384 and score.get('previous_diagnostic_not_pooled') is True,
            'independent 1152-game teacher confirmation did not qualify; the original 384 games are not pooled')


def validate_fit_report(report,allow_no_export=False):
    require(report.get('format')=='lorcana-onpolicy-preserved-actor-fit/1'
            and report.get('complete') is True
            and (report.get('exported') is True or (allow_no_export and report.get('exported') is False))
            and report.get('promotion') is False and report.get('frozen_value_head_unchanged') is True,
            'no complete admissible exported on-policy candidate')
    snapshots=report.get('snapshots',[])
    require(bool(snapshots) and len(snapshots)<=len(CHECKPOINTS),'missing or excessive validation snapshots')
    eligible=[];breached=False;baseline=None;counts=None
    for position,snap in enumerate(snapshots):
        require(not breached and snap.get('step')==CHECKPOINTS[position],
                'snapshots must follow the fixed schedule and stop at first protection breach')
        validation=snap.get('validation',{});anchor=validation.get('protected_anchor',{});correction=validation.get('correction',{})
        require(all(finite(x) for x in (anchor.get('row_max_agreement'),anchor.get('kl_from_frozen_g8'),
                    correction.get('row_max_agreement'),correction.get('g8_raw_baseline_agreement'),correction.get('gain_over_g8_raw'))),
                'missing/nonfinite snapshot validation metrics')
        require(anchor.get('records',0)>0 and correction.get('records',0)>0,'empty development cohort')
        require(0<=anchor['row_max_agreement']<=1 and anchor['kl_from_frozen_g8']>=-1e-10
                and 0<=correction['row_max_agreement']<=1 and 0<=correction['g8_raw_baseline_agreement']<=1,
                'invalid validation metric range')
        require(abs(correction['row_max_agreement']-correction['g8_raw_baseline_agreement']-correction['gain_over_g8_raw'])<1e-10,
                'correction gain is inconsistent with raw G8 agreement')
        if baseline is None:
            baseline=correction['g8_raw_baseline_agreement'];counts=(anchor['records'],correction['records'])
        require(abs(correction['g8_raw_baseline_agreement']-baseline)<1e-12
                and (anchor['records'],correction['records'])==counts,'development cohort changed between snapshots')
        admissible=anchor['row_max_agreement']>=.99-1e-12 and anchor['kl_from_frozen_g8']<=.005+1e-12
        require(snap.get('admissible') is admissible,'snapshot protection flag disagrees with metrics')
        if admissible and correction['gain_over_g8_raw']>0:eligible.append(snap)
        breached=not admissible
    require(report.get('stop_reason')==('first_preservation_breach' if breached else 'maximum_steps'),
            'fit stop reason does not match its fixed snapshot schedule')
    if not breached:require(len(snapshots)==6,'unbreached fit must reach the fixed maximum step')
    if not eligible:
        require(allow_no_export and report.get('exported') is False
                and report.get('selected_snapshot') is None and report.get('checkpoint') is None,
                'no improved admissible validation snapshot')
        return None
    require(report.get('exported') is True,'eligible snapshot was not exported')
    # Highest correction agreement, then earliest step. A later protection
    # breach does not invalidate an earlier protected snapshot.
    best=min(eligible,key=lambda s:(-s['validation']['correction']['row_max_agreement'],s['step']))
    selected=report.get('selected_snapshot')
    require(isinstance(selected,dict) and selected.get('admissible') is True
            and selected.get('step')==best['step'] and selected.get('validation')==best['validation'],
            'export is not the earliest highest-agreement admissible snapshot')
    require(finite(selected.get('gain_over_g8_raw'))
            and abs(selected['gain_over_g8_raw']-best['validation']['correction']['gain_over_g8_raw'])<1e-12,
            'selected-snapshot gain differs')
    require(report.get('checkpoint',{}).get('step')==selected['step'],'checkpoint step differs from selected snapshot')
    return selected


def value_head_bytes(header_path):
    header=load(header_path);paths=H.model_files(header_path);blob=paths[1].read_bytes();parts=[]
    for name in ('wv','bv'):
        off,count=header.get('arrays',{}).get(name,[None,None])
        require(type(off) is int and type(count) is int and off>=0 and count>0
                and (off+count)*4<=len(blob),'invalid frozen value-array bounds')
        parts.append(blob[off*4:(off+count)*4])
    return parts


def candidate_files(fit_dir,report,init,encoder):
    selected=validate_fit_report(report);candidate=fit_dir/'net.json'
    baseline=S.model_identity(init,encoder);policy=S.model_identity(candidate,encoder)
    expected_baseline={'path':str(init.resolve()),'header_sha256':baseline['net_sha256'],
                       'bin_sha256':baseline['bin_sha256'],'encoder':str(encoder.resolve()),'encoder_sha256':sha(encoder)}
    require(all(report.get('baseline',{}).get(k)==v for k,v in expected_baseline.items()),'fitter baseline is not pinned G8')
    checkpoint=report['checkpoint']
    require(checkpoint.get('path')==str(candidate.resolve()) and checkpoint.get('header_sha256')==sha(candidate)
            and checkpoint.get('bin_sha256')==policy['bin_sha256'],'exported checkpoint identity differs from native result')
    require(policy['config']==baseline['config'] and policy['graph_sha256']==baseline['graph_sha256'],
            'candidate architecture/card graph changed')
    require(value_head_bytes(candidate)==value_head_bytes(init),'actual exported wv/bv bytes differ from G8')
    source=report.get('source',{});directory=Path(source.get('directory','')).resolve()
    require(source.get('directory')==str(directory),'source directory must be absolute')
    require(not any((p/'EVAL_ONLY').exists() for p in [directory,*directory.parents]),'evaluation-only fit source forbidden')
    source_run=directory/'run.json';source_summary=directory/'summary.json'
    require(sha(source_run)==source.get('run_sha256') and sha(source_summary)==source.get('summary_sha256'),
            'on-policy training source provenance changed')
    run=load(source_run);task_path=Path(run.get('tasks',''))
    require(task_path.is_absolute() and sha(task_path)==source.get('tasks_sha256')
            and run.get('tasks_sha256')==sha(task_path),'source training task identity differs')
    require(run.get('training_data') is True and not run.get('deck_mutations') and run.get('verify') is True,
            'source is not verified fixed-deck training data')
    # Do not invent a new data selection. Freeze exactly the native fitter's
    # source list and verify every declared file hash before any game begins.
    records=source.get('record_files',[]);require(bool(records),'fitter source record manifest missing')
    paths=[source_run,source_summary,task_path]
    for entry in records:
        path=Path(entry['path']).resolve()
        require(path.is_relative_to(directory) and path.suffix=='.cnr'
                and type(entry.get('records')) is int and entry['records']>=0
                and sha(path)==entry.get('sha256'),'fitter source CNR changed')
        paths.append(path)
    require(len({str(p) for p in paths})==len(paths),'duplicate fitter source input')
    return candidate,selected,baseline,policy,paths


def gate_passes(score):
    return (score.get('valid') is True and score.get('games')==4032 and score.get('clusters')==1008
            and score.get('cluster_sizes')==[4] and finite(score.get('score')) and score['score']>=.52
            and finite(score.get('promotion_lower')) and score['promotion_lower']>.5)


def command(binary,tasks,out,candidate,init,encoder):
    return [binary,'--tasks',tasks,'--out',out,'--workers','4','--encoder',encoder,
            '--a','az','--a-net',candidate,'--a-encoder',encoder,'--a-redeal','known',
            '--a-value-net',init,'--a-mulligan','value','--a-mulligan-net',init,'--name-a','onpolicy-preserved-actor',
            '--b','az','--b-net',init,'--b-encoder',encoder,'--b-redeal','known','--b-value-net',init,
            '--b-mulligan','value','--b-mulligan-net',init,'--name-b','protected-G8',
            '--az-sims','64','--az-cpuct','.75','--az-fpu','.2','--max-plies','3000',
            '--winning-turn-nodes','1024','--winning-turn-depth','32']


def validate_tasks(task_path,manifest_path,phase):
    seed,sample=PHASES[phase];manifest=load(manifest_path)
    require(manifest.get('role')=='promotion_gate' and manifest.get('sha256')==sha(task_path)
            and manifest.get('sample_seed')==sample and manifest.get('seed_range')==[seed,seed+1007]
            and manifest.get('evaluation_games')==4032 and manifest.get('deck_mutations') is False,
            'fresh task block differs from pinned on-policy plan')
    task_rows=BASE.assert_fixed_tasks(OLD,task_path,'promotion_gate');by_game,_=S.validate_tasks(task_rows)
    require(len(task_rows)==2016 and {t['pair'] for t in task_rows}==set(range(seed,seed+1008)),'wrong fresh paired seed block')
    colors=Counter(pair for t in task_rows for pair in t['deal']['ink_pairs'])
    require(len(colors)==12 and set(colors.values())=={336},'all twelve fixed source pairs need equal allocation')
    return by_game


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--phase',choices=PHASES,required=True)
    p.add_argument('--fit-dir',type=Path,default=R/'outputs/onpolicy-fit-001')
    p.add_argument('--max-seconds',type=int,default=1720);a=p.parse_args()
    require(0<a.max_seconds<=1720,'hard job duration cap is 1720 seconds')
    evidence=R/'outputs'/('onpolicy-'+a.phase+'-check-001');evidence.mkdir(parents=True,exist_ok=False)
    job=SupervisedJob(evidence,a.max_seconds)
    try:
        job.check();fit_dir=a.fit_dir.resolve();report_path=fit_dir/'result.json';report=load(report_path)
        teacher_path=R/'outputs/teacher-depth-confirmation-check-001/score.json'
        validate_teacher_confirmation(load(teacher_path))
        init=OLD/'assets/g8/net-008.json';encoder=OLD/'assets/encoder.json';binary=AC/'bin/eval_games'
        candidate,selected,baseline,policy,source_paths=candidate_files(fit_dir,report,init,encoder)
        task_dir=R/('onpolicy-'+a.phase);tasks=task_dir/'tasks.jsonl';task_manifest=task_dir/'manifest.json'
        by_game=validate_tasks(tasks,task_manifest,a.phase)
        all_task_manifest=R/'inputs/onpolicy-task-manifest.json';prepared=load(all_task_manifest)
        require(prepared.get('source_bank_sha256')==sha(OLD/'data/bank-train.json')
                and prepared.get('source_prepare_sha256')==sha(OLD/'code/prepare.py')
                and any(x.get('sha256')==sha(tasks) and x.get('sample_seed')==PHASES[a.phase][1] for x in prepared.get('plans',[])),
                'task preparation provenance changed')
        paths=[Path(__file__),Path(__file__).with_name('test_run_onpolicy_gate.py'),
               Path(__file__).with_name('onpolicy_supervised_job.py'),Path(__file__).with_name('test_onpolicy_supervised_job.py'),
               Path(H.__file__),Path(S.__file__),
               OLD/'code/run.py',OLD/'code/prepare.py',AC/'run.py',R/'ONPOLICY_REPAIR.md',R/'TEACHER_CONFIRMATION.md',
               teacher_path,R/'outputs/teacher-depth-check-001/score.json',
               tasks,task_manifest,all_task_manifest,OLD/'data/bank-train.json',encoder,encoder.with_suffix('.bin'),binary,report_path]
        paths+=H.model_files(candidate)+H.model_files(init)+source_paths
        # Snapshots and result remain immutable from the first fresh gate on.
        paths+=sorted(p for p in fit_dir.rglob('*') if p.is_file() and p.suffix in ('.json','.jsonl','.bin'))
        if a.phase=='confirmation':
            prior_path=R/'outputs/onpolicy-gate-check-001/score.json';prior=load(prior_path)
            require(prior.get('qualifies_for_confirmation') is True,'fresh gate failed: confirmation forbidden')
            require(prior.get('candidate')==policy and prior.get('baseline')==baseline
                    and prior.get('selected_snapshot')==selected and prior.get('fit_result_sha256')==sha(report_path)
                    and prior.get('runtime_binary_sha256')==sha(binary),'candidate/fitter/runtime changed after gate')
            paths += [prior_path,R/'outputs/onpolicy-gate-check-001/input-manifest.json']
        frozen=H.entries(paths)
        atomic(evidence/'input-manifest.json',{'format':'lorcana-onpolicy-fresh-gate-inputs/1','files':frozen,
                'phase':a.phase,'selected_snapshot':selected,'max_seconds':a.max_seconds,'deck_mutations':False,
                'promotion':False,'publication':False,'automatic_long_run':False})
        out=R/'outputs'/('onpolicy-'+a.phase+'-001')
        job.run(command(binary,tasks,out,candidate,init,encoder),'onpolicy-'+a.phase)
        require(H.entries(paths)==frozen,'fitter/model/protocol/source inputs changed during fresh games')
        run=load(out/'run.json');runtime=H.module('onpolicy_frozen_runtime_provenance',AC/'run.py')
        runtime.validate_runtime_provenance(run,init,encoder,actor=candidate)
        S.validate_run(run,sha(tasks),4032,policy,baseline,binary)
        require('a_policy_routes' not in run,'universal actor gate must not route policies')
        cells=S.read_eval(out,by_game,run,4032)
        score=BASE.cluster_stats([{'pair':k[0],'score':v[0]} for k,v in cells.items()])
        score.update(valid=len(cells)==4032 and score['clusters']==1008 and score['cluster_sizes']==[4])
        passed=gate_passes(score)
        score.update(format='lorcana-onpolicy-preserved-actor-gate/1',phase=a.phase,qualifies_for_confirmation=passed,
                candidate=policy,baseline=baseline,selected_snapshot=selected,fit_result_sha256=sha(report_path),
                runtime_binary_sha256=sha(binary),task_sha256=sha(tasks),input_manifest_sha256=sha(evidence/'input-manifest.json'),
                scoring_source_sha256=sha(OLD/'code/run.py'),runtime_check_source_sha256=sha(AC/'run.py'),
                one_sided_alpha=.05,one_sided_z=BASE.PROMOTION_Z,paired_deal_cells=4,
                promotion=False,publication=False,automatic_long_run=False,deck_mutations=False,
                interpretation='One independent fresh block. No cross-block pooling, post-gate fit, automatic model replacement, or withheld-pair transfer claim.')
        (out/'EVAL_ONLY').write_text('Reserved fresh on-policy repair evaluation; never training input.\n')
        atomic(evidence/'score.json',score)
        print(json.dumps({k:score[k] for k in ('phase','score','promotion_lower','games','valid','qualifies_for_confirmation')}),flush=True)
    except BaseException as exc:
        atomic(evidence/'FAILED.json',{'complete':False,'reason':str(exc),'promotion':False,'publication':False});raise
    finally:job.close()


if __name__=='__main__':main()
