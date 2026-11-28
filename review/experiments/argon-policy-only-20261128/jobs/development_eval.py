#!/usr/bin/env python3
"""One policy-only actor against cached R6 controls; no new control games."""
from __future__ import annotations
import argparse
import importlib.util
import json
from pathlib import Path

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-policy-only-20261128'
R6=L/'planner/runs/argon-frozen-critic-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128'
def module(name,path):
    s=importlib.util.spec_from_file_location(name,path);v=importlib.util.module_from_spec(s);s.loader.exec_module(v);return v
F=module('r7_policy_fit_admission',R/'jobs/fit_expert.py')
D6=module('r7_existing_frozen_development',R6/'jobs/development_eval.py')
S,V,D5=D6.S,D6.V5,D6.D5
K=module('r7_existing_replay_audit',R5/'jobs/replay_knowledge.py')
require,load,sha,artifact,atomic=F.require,F.load,F.sha,F.artifact,F.atomic
TASKS,MANIFEST=D6.TASKS,D6.MANIFEST
FORMAT='lorcana-policy-only-development-games/1'

def prepare(out):
    out=Path(out);require(not out.exists(),'preparation output exists');D6.fixed_tasks();out.mkdir(parents=True)
    for phase,seed in (('gate',98_300_000_000),('confirmation',98_310_000_000)):
        path=R/'tasks'/phase/'all.jsonl';require(not path.exists(),'fresh qualification tasks already exist')
        D6.P.write_tasks(path,D6.P.read_bank(D5.OLD/'data/bank-train.json'),1008,seed,
                        'argon-policy-only:'+phase+'-001','promotion_gate')
    value={'complete':True,'tasks':artifact(TASKS),'manifest':artifact(MANIFEST),
        'reused_development':True,'new_control_games':0,'training':False,'promotion':False}
    atomic(out/'result.json',value);return value

def native(folder,identity):
    folder=Path(folder).resolve();require(not (folder/'FAILED.json').exists(),'failed policy-only development wrapper')
    native=folder/'native';run=load(native/'run.json');baseline=S.model_identity(D6.G8,D6.ENC)
    require(sha(D6.BIN)==D5.RUNTIME_SHA,'frozen game binary changed')
    S.validate_run(run,D6.TASK_SHA,384,identity,baseline,D6.BIN)
    require(run.get('command')==list(map(str,D6.eval_command(Path(identity['net_file']),native)))
        and run.get('workers')==4,'actual original-G8-critic command differs')
    provenance=load(folder/'games-command.json')
    require(provenance.get('argv')==run['command'] and provenance.get('native_inherits_supervisor_group') is True
        and provenance.get('process_group')==provenance.get('wrapper_pid') and provenance.get('service_id')
        and provenance.get('job_id'),'native game supervision differs')
    cells=S.read_eval(native,D6.fixed_tasks(),run,384)
    runtime={'binary_sha256':D5.RUNTIME_SHA,'engine':run['engine'],'settings':run['settings'],'critic_mode':'originalG8'}
    binding=D6.F.runtime_core_binding(R6/'inputs/core-runtime-binding.json',game_runtime=runtime,graph_sha256=identity['graph_sha256'])
    audit=K.validate_knowledge_audit(folder/'knowledge-audit',TASKS,native,384)
    paths=[TASKS,MANIFEST,D6.BIN,D6.G8,D6.ENC,K.AUDIT_BIN,folder/'games-command.json',native/'run.json',
        native/'summary.json',native/'EVAL_ONLY',*sorted(native.glob('eval-*.jsonl'))]
    paths.extend(Path(x['path']) for x in audit['evidence'])
    return {'cells':cells,'metrics':D5.metrics(cells),'runtime':runtime,
        'knowledge_validation':audit['knowledge_validation'],'sources':D5.evidence(paths),'binding':binding['artifact']}

def cached(tag):
    require(tag in ('parent','pass12'),'only the two predeclared cached controls allowed')
    path=R6/'outputs'/('development-'+tag)/'result.json';report=load(path)
    expected=V.original_identity(D6.ENC) if tag=='parent' else S.model_identity(R5/'outputs/fit-pass12/net.json',D6.ENC)
    if tag=='pass12':
        require(expected['net_sha256']=='855121320b6fa5edc5a42668937d4eac53eac5aab89cab18d47472f737408631'
            and expected['bin_sha256']=='8258ff30969b5377a7dadd3da50107f8cd03cda719f3c69837a41023f7a2c652',
            'cached value_weight1/pass12 checkpoint changed')
    require(report.get('format')=='lorcana-frozen-critic-development-games/1'
        and report.get('complete') is True and report.get('valid') is True and report.get('identity')==expected,
        'cached R6 control identity/completeness differs')
    actual=native(path.parent,expected)
    require(report.get('metrics')==actual['metrics'] and report.get('runtime')==actual['runtime']
        and report.get('knowledge_validation')==actual['knowledge_validation'],'cached R6 control differs from actual games/audit')
    return {'identity':expected,'score_report':artifact(path),**actual}

def result_for(folder,fit_result):
    fit=F.read_fit(fit_result,D6.ENC);actual=native(folder,fit['identity'])
    controls={tag:cached(tag) for tag in ('parent','pass12')}
    require(all(c['runtime']==actual['runtime'] for c in controls.values()),'control/candidate runtime differs')
    paired={tag:D6.paired_effect(actual['cells'],control['cells']) for tag,control in controls.items()}
    paths=[R/'PLAN.md',R/'SELECTION.md',Path(__file__),Path(F.__file__),Path(fit_result)]
    sources=D5.with_evidence(actual['sources'],paths)
    for control in controls.values():sources=D5.with_evidence(sources,[control['score_report']['path'],*[x['path'] for x in control['sources']]])
    return {'identity':fit['identity'],'fit':fit['evidence'],'metrics':actual['metrics'],'runtime':actual['runtime'],
        'knowledge_validation':actual['knowledge_validation'],'core_runtime_binding':actual['binding'],
        'controls':{tag:{'identity':c['identity'],'metrics':c['metrics'],'score_report':c['score_report']} for tag,c in controls.items()},
        'paired_differences':paired,'source_files':sources}

def read_score(path,expected_model=None,*_):
    path=Path(path).resolve();v=load(path)
    require(v.get('format')==FORMAT and v.get('complete') is True and v.get('valid') is True
        and all(v.get(k)==0 for k in ('errors','unfinished','missing','replay_failures')),'complete zero-error development required')
    V.recheck_artifacts(v['fit_result']);actual=result_for(path.parent,v['fit_result']['path'])
    require(expected_model is None or actual['identity']==expected_model,'unexpected policy-only model')
    require(all(v.get(k)==x for k,x in actual.items()),'development differs from native games/explicit audit/cached controls')
    return {**actual,'evidence':[artifact(path),*actual['source_files']]}

def evaluate(out,fit_result):
    out=Path(out).resolve();require(not out.exists(),'development output exists')
    fit=F.read_fit(fit_result,D6.ENC);out.mkdir(parents=True)
    Budget=module('r7_explicit_development_budget',R/'jobs/resource_budget.py').BudgetJob
    job=Budget(out,180,category='development',root=R)
    try:
        job.check();job.run(D6.eval_command(Path(fit['identity']['net_file']),out/'native'),'games')
        job.run([K.AUDIT_BIN,'--tasks',TASKS,'--eval-dir',out/'native','--out',out/'knowledge-audit'],'knowledge')
        actual=result_for(out,fit_result)
        result={'format':FORMAT,'complete':True,'valid':True,**actual,'fit_result':artifact(fit_result),
            'errors':0,'unfinished':0,'missing':0,'replay_failures':0,'training':False,'promotion':False}
        atomic(out/'result.json',result);job.check();return result
    except BaseException as exc:atomic(out/'FAILED.json',{'complete':False,'reason':str(exc)});raise
    finally:job.close()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('stage',choices=('prepare','eval'))
    p.add_argument('--out',type=Path,required=True);p.add_argument('--fit-result',type=Path);a=p.parse_args()
    if a.stage=='prepare':v=prepare(a.out)
    else:require(a.fit_result is not None,'fit result required');v=evaluate(a.out,a.fit_result)
    print(json.dumps({'complete':v['complete'],'training':False,'promotion':False}))
if __name__=='__main__':main()
