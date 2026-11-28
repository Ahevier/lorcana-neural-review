#!/usr/bin/env python3
"""Thin bounded frozen-G8-critic control on R5's exact development deals."""
from __future__ import annotations
import argparse
from collections import defaultdict
import importlib.util
import json
import math
from pathlib import Path
import statistics
import sys

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/argon-frozen-critic-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128'
sys.path.insert(0,str(R5/'jobs'))
from resource_budget import BudgetJob,resource_snapshot
from replay_knowledge import validate_knowledge_audit
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v);return v
D5=module('r6_unchanged_expert_development',R5/'jobs/development_eval.py')
V5=D5.V
F=module('frozen_critic_probe_contract',R/'jobs/frozen_probe.py')
S,P=D5.S,D5.P
require,load,sha,atomic=S.require,S.load,S.digest,D5.atomic
BIN,G8,ENC,AUDIT_BIN=D5.BIN,D5.G8,D5.ENC,D5.AUDIT_BIN
TASKS,MANIFEST=D5.TASKS,D5.MANIFEST
TASK_SHA='af2acc6ffbbcc09baa746f9552e61c43aacd90790b2d33b433424fe8dc55b305'
MANIFEST_SHA='383ffa1f5329967ebf764da81787d740da2020c06a1d9c7399ae0187a440342e'
FORMAT='lorcana-frozen-critic-development-games/1'
R5_DECISION=R5/'analysis/selected-candidate.json'

def r5_result():
    v=load(R5_DECISION)
    require(v.get('format')==V5.FORMAT and v.get('complete') is True and v.get('valid') is True
            and v.get('status')=='no_candidate' and len(v.get('candidates',[]))==3
            and sorted(c['passes'] for c in v['candidates'])==[1,4,12],
            'R6 requires the completed fixed R5 no-candidate result')
    V5.recheck_artifacts(v);return v

def fixed_tasks(path=TASKS,manifest_path=MANIFEST):
    require(Path(path).resolve()==TASKS.resolve() and Path(manifest_path).resolve()==MANIFEST.resolve()
            and sha(path)==TASK_SHA and sha(manifest_path)==MANIFEST_SHA,'exact reused R5 schedule changed')
    return D5.fixed_tasks(path,manifest_path)

def activation():
    p=R/'inputs/activation.json';v=load(p)
    require(v.get('format')=='lorcana-frozen-critic-activation/1' and v.get('complete') is True
        and v.get('development_allowance_seconds')==650 and v.get('new_budget') is False
        and v.get('r5_decision')==V5.artifact(R5_DECISION)
        and v.get('tasks')==V5.artifact(TASKS) and v.get('manifest')==V5.artifact(MANIFEST),
        'reviewed exact frozen-critic activation evidence absent/changed')
    V5.recheck_artifacts(v);return v

def prepare(out):
    out=Path(out).resolve();require(not out.exists(),'preparation output exists')
    require(not (R/'inputs/activation.json').exists(),'refuse to replace activation evidence')
    r5_result();fixed_tasks();snapshot=resource_snapshot(root=R5)
    require(snapshot['remaining_category_seconds']['development']>=650
            and snapshot['remaining_global_seconds']>=650,'less than650seconds remains in ORIGINAL development/global budget')
    out.mkdir(parents=True)
    for phase,seed in (('gate',98_280_000_000),('confirmation',98_290_000_000)):
        path=R/'tasks'/phase/'all.jsonl'
        require(not path.exists() and not path.with_name('manifest.json').exists(),'prospective qualification tasks already exist')
        P.write_tasks(path,P.read_bank(D5.OLD/'data/bank-train.json'),1008,seed,
                      'argon-frozen-critic:'+phase+'-001','promotion_gate')
    value={'format':'lorcana-frozen-critic-activation/1','complete':True,'root_review_required':True,
        'r5_decision':V5.artifact(R5_DECISION),'tasks':V5.artifact(TASKS),'manifest':V5.artifact(MANIFEST),
        'development_allowance_seconds':650,'per_model_games_and_audit_seconds':150,'per_probe_seconds':10,
        'resource_snapshot':snapshot,'new_budget':False,'reused_development':True,'new_development_deals':False,
        'plan':V5.artifact(R/'PLAN.md'),'selection':V5.artifact(R/'SELECTION.md'),
        'preparer':V5.artifact(Path(__file__)),'training':False,'deck_mutations':False,'promotion':False}
    atomic(R/'tasks/development/reference.json',{'tasks':value['tasks'],'manifest':value['manifest'],
        'reused_from':'R5','unseen':False,'same_initial_deals_and_side_pilot_seeds':True})
    atomic(R/'inputs/activation.json',value);atomic(out/'result.json',value);return value

def eval_command(candidate,native):
    # Reuse the exact tested argv, replacing ONLY candidate critic and display
    # label. Pilot seeds depend on task.seed/logical side, never display name.
    argv=list(D5.eval_command(candidate,native));at=argv.index('--a-value-net');argv[at+1]=G8
    argv[argv.index('--name-a')+1]='frozen-critic-development-candidate'
    return argv

def paired_effect(frozen,self_cells):
    require(set(frozen)==set(self_cells) and len(frozen)==384,'paired composition comparison lacks identical384cells')
    by_deal=defaultdict(list)
    for key,(value,_) in frozen.items():by_deal[key[0]].append(value-self_cells[key][0])
    require(len(by_deal)==96 and all(len(v)==4 for v in by_deal.values()),'paired comparison lacks all96four-cell deals')
    means=[statistics.mean(v) for v in by_deal.values()];mean=statistics.mean(means);se=statistics.stdev(means)/math.sqrt(96)
    return {'games':384,'deal_clusters':96,'score_difference_frozen_minus_self':mean,'standard_error':se,
            'lower95':mean-1.959963984540054*se,'upper95':mean+1.959963984540054*se,
            'reporting_only':True,'reused_development':True,
            'randomness':'same starting deals and initial per-side seeds; later RNG consumption may diverge'}

def cached_self(identity,passes):
    decision=r5_result()
    item=decision['controls']['original_v6_parent'] if passes is None else next(c for c in decision['candidates'] if c['passes']==passes)
    require(item['identity']==identity,'cached SELF result is a different actor')
    path=Path(item['games']['score_report']['path']);checked=D5.read_score(path,identity,TASKS,MANIFEST)
    native=Path(load(path)['native']);run=load(native/'run.json')
    cells=S.read_eval(native,fixed_tasks(),run,384)
    return cells,checked,path

def evidence(folder,identity,fit_path):
    folder=Path(folder).resolve();require(not (folder/'FAILED.json').exists(),'failed frozen-critic wrapper')
    require(sha(BIN)==D5.RUNTIME_SHA,'frozen native game binary changed');activation()
    admitted,passes,tag=V5.admitted_candidate(identity['net_file'],fit_path,ENC)
    require(admitted==identity,'unadmitted or changed R5 actor')
    native=folder/'native';run=load(native/'run.json');baseline=S.model_identity(G8,ENC)
    S.validate_run(run,TASK_SHA,384,identity,baseline,BIN)
    require(run.get('command')==list(map(str,eval_command(Path(identity['net_file']),native)))
        and run.get('workers')==4 and run.get('engine')==load(D5.R1/'outputs/gate-00/native/run.json')['engine'],
        'actual frozen-critic command/runtime differs')
    command=load(folder/'games-command.json')
    require(command.get('argv')==run['command'] and command.get('native_inherits_supervisor_group') is True
        and command.get('process_group')==command.get('wrapper_pid') and command.get('service_id') and command.get('job_id'),
        'game command was not in the original supervisor group')
    cells=S.read_eval(native,fixed_tasks(),run,384)
    runtime={'binary_sha256':D5.RUNTIME_SHA,'engine':run['engine'],'settings':run['settings'],'critic_mode':'originalG8'}
    binding=F.runtime_core_binding(R/'inputs/core-runtime-binding.json',game_runtime=runtime,graph_sha256=identity['graph_sha256'])
    audit=validate_knowledge_audit(folder/'knowledge-audit',TASKS,native,384)
    self_cells,self_score,self_path=cached_self(identity,passes);paired=paired_effect(cells,self_cells)
    paths=[TASKS,MANIFEST,BIN,G8,ENC,AUDIT_BIN,Path(identity['net_file']),Path(identity['net_file']).with_name(load(identity['net_file'])['bin']),
        R5_DECISION,R/'inputs/activation.json',R/'PLAN.md',R/'SELECTION.md',Path(__file__),R/'jobs/frozen_probe.py',
        folder/'games-command.json',native/'run.json',native/'summary.json',native/'EVAL_ONLY',*sorted(native.glob('eval-*.jsonl'))]
    paths.extend(map(Path,binding['input_paths']));paths.extend(Path(x['path']) for x in audit['evidence'])
    paths.extend(Path(x['path']) for x in self_score['evidence'])
    if fit_path is not None:paths.append(Path(fit_path))
    sources=D5.evidence(paths)
    return dict(identity=identity,passes=passes,tag=tag,metrics=D5.metrics(cells),runtime=runtime,
        knowledge_validation=audit['knowledge_validation'],paired_self_critic=paired,
        cached_self_score=V5.artifact(self_path),source_files=sources)

def read_score(path,expected_model,fixed_task_path=TASKS,manifest_path=MANIFEST):
    fixed_tasks(fixed_task_path,manifest_path);path=Path(path).resolve();v=load(path)
    require(v.get('format')==FORMAT and v.get('complete') is True and v.get('valid') is True
        and v.get('identity')==expected_model and all(v.get(k)==0 for k in ('errors','unfinished','missing','replay_failures')),
        'complete zero-error frozen-critic report required')
    fit=v.get('fit_result');fit_path=Path(fit['path']) if fit is not None else None
    if fit is not None:V5.recheck_artifacts(fit)
    actual=evidence(path.parent,expected_model,fit_path)
    require(all(v.get(k)==actual[k] for k in ('passes','metrics','runtime','knowledge_validation','paired_self_critic','cached_self_score','source_files')),
        'frozen-critic report differs from complete native/audit/paired evidence')
    return {**actual,'evidence':[V5.artifact(path),*actual['source_files']]}

def evaluate(out,candidate,fit_path):
    out=Path(out).resolve();require(not out.exists(),'refuse existing frozen-critic result');activation()
    identity,passes,tag=V5.admitted_candidate(candidate,fit_path,ENC);out.mkdir(parents=True)
    job=BudgetJob(out,150,category='development',root=R5)
    try:
        job.check();job.run(eval_command(Path(identity['net_file']),out/'native'),'games')
        job.run([AUDIT_BIN,'--tasks',TASKS,'--eval-dir',out/'native','--out',out/'knowledge-audit'],'knowledge')
        actual=evidence(out,identity,fit_path)
        result={'format':FORMAT,'complete':True,'valid':True,**actual,
            'fit_result':V5.artifact(fit_path) if fit_path is not None else None,
            'errors':0,'unfinished':0,'missing':0,'replay_failures':0,
            'training':False,'deck_mutations':False,'promotion':False,'strength_claim':False}
        atomic(out/'result.json',result);job.check();return result
    except BaseException as exc:atomic(out/'FAILED.json',{'complete':False,'reason':str(exc),'promotion':False});raise
    finally:job.close()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('stage',choices=('prepare','eval'))
    p.add_argument('--out',type=Path,required=True);p.add_argument('--candidate',type=Path);p.add_argument('--fit-result',type=Path)
    a=p.parse_args()
    if a.stage=='prepare':v=prepare(a.out)
    else:require(a.candidate is not None,'candidate required');v=evaluate(a.out,a.candidate,a.fit_result)
    print(json.dumps({'complete':v['complete'],'training':False,'promotion':False}))
if __name__=='__main__':main()
