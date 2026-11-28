#!/usr/bin/env python3
"""Validate saved complete shard03 only; never run a model, game or replay."""
import argparse,importlib.util,json,os,sys
from pathlib import Path
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-frozen-critic-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128';C=L/'planner/runs/air-learning-chain-20261127'
sys.path.insert(1,str(R5/'jobs'))
from resource_budget import BudgetJob
from run_native import sha,atomic
def module(n,p):
    s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
G=module('r6_recovery_unchanged_strength',R/'jobs/strength_eval.py');S=module('r6_recovery_unchanged_cells',C/'jobs/paired_pilot_effect_v2.py')
def load(p):return json.loads(Path(p).read_text())
def artifact(p):return dict(path=str(Path(p).resolve()),sha256=sha(p))
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--command',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    c=load(a.command);assert c['format']=='lorcana-r6-gate-metadata-recovery-command/1'
    assert os.environ['AIR_LAB_JOB_ID']==c['job_id']=='r5-r6-gate03-metadata-recovery-001'
    folder=R/'outputs/gate-03';assert not(folder/'result.json').exists();a.out.mkdir(exist_ok=False)
    job=BudgetJob(a.out,19,category='gate',root=R5)
    try:
        job.check()
        for path,h in c['input_hashes'].items():assert sha(path)==h,path
        original=load(c['original_outer_execution']['path']);assert original['job_id']=='r5-r6-gate-03'and original['outcome']=='failed'and original['returncode']!=0 and original.get('finished_epoch')
        assert 'hard job deadline' in load(folder/'FAILED.json')['reason']
        native=folder/'native';summary=load(native/'summary.json');audit=load(folder/'knowledge-audit/result.json')
        assert summary['games']==336 and summary['errors']==summary['unfinished']==0
        assert audit['complete'] and audit['valid'] and audit['finished'] and audit['games']==audit['expected_games']==audit['verified_games']==336
        assert all(audit[k]==0 for k in['knowledge_failures','replay_failures','errors','missing','extra','duplicates'])
        G.runtime();policy,selection_sha=G.selected_identity(Path(c['candidate']),S);base=S.model_identity(G.G8,G.ENC)
        full=G.phase_tasks('gate');tasks=G.rows(folder/'tasks.jsonl')
        assert tasks==[t for t in full if(t['pair']-G.PHASES['gate'][0])%12==3]
        lookup,_=S.validate_tasks(tasks,336,require_twelve=False);run=load(native/'run.json')
        checked=G.validate_native(S,run,folder/'tasks.jsonl',336,policy,base,native)
        cells=S.read_eval(native,lookup,run,336);assert len(cells)==336
        info=dict(format='lorcana-r6-gate-metadata-recovery/1',job_id=c['job_id'],metadata_only=True,new_games=0,original_outer_passed=False,
            original_outer_execution=artifact(c['original_outer_execution']['path']),original_failure=artifact(folder/'FAILED.json'),
            original_native_run=artifact(native/'run.json'),original_native_summary=artifact(native/'summary.json'),original_knowledge_audit=artifact(folder/'knowledge-audit/result.json'))
        result=dict(**info,complete=True,valid=True,command=artifact(a.command),validated_games=336,
            knowledge_validation=checked['knowledge_validation'],canonical_completion_path=str(folder/'result.json'),model_execution=False,training_updates=0,promotion=False)
        job.check();atomic(a.out/'result.json',result)
        meta=dict(complete=True,phase='gate',shard=3,shards=12,games=336,candidate=policy,baseline=base,runtime_sha256=sha(G.BIN),
            critic_mode='originalG8',knowledge_validation=checked['knowledge_validation'],auditor_runtime=checked['auditor_runtime'],
            tasks_sha256=sha(folder/'tasks.jsonl'),selection_sha256=selection_sha,native=str(native),deck_mutations=False,promotion=False,
            metadata_recovery=dict(**info,record=artifact(a.out/'result.json')))
        assert not(folder/'result.json').exists();job.check();atomic(folder/'result.json',meta);job.check()
    except BaseException as exc:atomic(a.out/'FAILED.json',dict(complete=False,reason=str(exc),new_games=0,promotion=False));raise
    finally:job.close()
if __name__=='__main__':main()
