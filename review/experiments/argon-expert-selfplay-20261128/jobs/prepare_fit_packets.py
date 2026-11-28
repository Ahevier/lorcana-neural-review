#!/usr/bin/env python3
"""Prepare three complete provenance-separated fit packets; never launch."""
import json
from pathlib import Path
from run_native import R,L,sha
from resource_budget import resource_snapshot
import fit_expert as F
import fit_validation as V

def load(p):return json.loads(Path(p).read_text())
def write(p,v):p.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')
def main():
    checked=load(R/'outputs/knowledge-completion-002/result.json');assert checked['passed'] and checked['adapter_tests']==69
    binding=V.runtime_core_binding(R/'inputs/core-runtime-binding.json',graph_sha256=F.A.GRAPH)
    snapshot=resource_snapshot();assert not snapshot['active_jobs']
    base=R/'inputs/resource-baseline-before-fits.json';assert not base.exists();write(base,snapshot)
    r1=L/'planner/runs/argon-repair-20261128';cases=r1/'inputs/development-cases.jsonl'
    extra=set(map(Path,binding['input_paths']))
    names=['fit_validation.py','select_games_candidate.py','development_eval.py','teacher_check.py','run_development_probe.py','replay_knowledge.py','strength_eval.py','resource_budget.py','fit_expert.py','aggregate_expert.py','lifecycle.py','run_native.py','launch.py','prepare_fit_packets.py']
    extra.update(R/'jobs'/n for n in names)
    extra.update([cases,Path(str(cases)+'.manifest.json'),R/'tasks/development/all.jsonl',R/'tasks/development/manifest.json',R/'tasks/development/EVAL_ONLY',R/'PLAN.md',R/'SELECTION.md',R/'DATA_CONTRACT.md',R/'inputs/core-runtime-binding.json',R/'inputs/runtime-binding-validation.json',R/'outputs/knowledge-completion-002/result.json',R/'outputs/aggregate-checks-001/result.json',R/'bin/chain_eval_knowledge',L/'planner/runs/argon-value-head-20261128/bin/chain_value_head_probe',base])
    review=[]
    for index,passes in enumerate((1,4,12)):
        job='r5-{:03}-fit-pass{:02}'.format(50+index,passes);bundle=R/'prepared-requests'/job;bundle.mkdir(exist_ok=False)
        resource=bundle/'resource.json';write(resource,dict(format='lorcana-expert-resource-job/1',job_id=job,category='fit',max_seconds=600,global_cap_seconds=10800))
        command_path=bundle/'command.json';native=R/'outputs'/('fit-pass{:02}'.format(passes));wrapper=R/'outputs'/('fit-pass{:02}-check'.format(passes))
        command=F.prepare(passes,R/'data/expert',command_path,native,R/'bin/cardnet_train',R/'outputs/build-checks-001/result.json',resource)
        training=dict(command['input_hashes']);provenance={}
        for p in sorted(extra):
            p=p.resolve();h=sha(p)
            if str(p)in training:assert training[str(p)]==h
            else:provenance[str(p)]=h
        command['provenance_hashes']=dict(sorted(provenance.items()))
        write(command_path,command)
        F.validate_command(command)
        for path,h in {**training,**provenance}.items():assert sha(path)==h,path
        request=dict(id=job,kind='short_training',argv=['/Users/alexhevier/.local/share/lorcana-python/3.13.3/bin/python3.13',str(R/'jobs/fit_expert.py'),'run','--command',str(command_path),'--out',str(wrapper)],cwd=str(R/'jobs'),timeout_seconds=600,immutable_paths=sorted(set(training)|set(provenance)|{str(command_path),str(resource)}),source_manifest=str(R/'inputs/source-manifest.json'),training_authorization='Alex: fix verified training and encoding issues on the Air; bounded fit only; no long run or promotion',deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
        rp=bundle/'request.json';write(rp,request)
        row=dict(job=job,passes=passes,command=dict(path=str(command_path),sha256=sha(command_path)),request=dict(path=str(rp),sha256=sha(rp)),resource=dict(path=str(resource),sha256=sha(resource)),argv=command['argv'],safe_input_files=len(training),hash_only_provenance_files=len(provenance),total_outer_immutable_paths=len(request['immutable_paths']),expected_train=command['expected_train'],expected_held_out=command['expected_held_out'],expected_steps=command['expected_steps'],expected_training_draws=command['expected_steps']*512,native_output=str(native),wrapper_output=str(wrapper),prepared=True,queued=False,launched=False)
        write(bundle/'FIT_REVIEW.json',row);review.append(row)
    out=R/'inputs/fit-review.json';assert not out.exists();write(out,dict(format='lorcana-expert-prepared-fit-review/1',complete=True,prepared=True,queued=False,launched=False,corpus=F.artifact(R/'data/expert/summary.json'),records=96500,train=90861,held_out=5639,binding=binding['artifact'],separate_provenance_hashes=True,supervisor_must_pin_both_maps=True,no_future_output_hashes=True,resource_baseline=F.artifact(base),fits=review,training_updates=0,deck_mutations=False,promotion=False,automatic_long_run=False))
    print(json.dumps(dict(prepared=True,launched=False,fits=[{k:v for k,v in row.items()if k!='argv'}for row in review]),indent=2,sort_keys=True))

if __name__=='__main__':main()
