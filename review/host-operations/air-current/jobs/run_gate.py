#!/usr/bin/env python3
"""Evaluation only: one complete fresh paired block, never promotion or training."""
import argparse,importlib.util,json,subprocess,statistics,hashlib,time
from pathlib import Path
L=Path("/Users/alexhevier/Downloads/brain/lorcana-lab");R=L/"planner/runs/air-learning-chain-20261127";OLD=L/"planner/runs/meta-learning-repair-20261127";AC=L/"planner/runs/meta-actor-critic-20261127"
def load_module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument("--phase",choices=["gate","confirmation"],required=True);a=p.parse_args();phase=a.phase
 evidence=R/"outputs"/("correction-"+phase+"-check-001");evidence.mkdir(parents=True,exist_ok=False)
 base=load_module("frozen_meta_gate_scoring",OLD/"code/run.py");runtime=load_module("frozen_runtime_provenance",AC/"run.py");base.PROMOTION_Z=statistics.NormalDist().inv_cdf(.95)
 fit=R/"outputs/correction-fit-001";candidate=fit/"net.json";init=OLD/"assets/g8/net-008.json";encoder=OLD/"assets/encoder.json";tasks=R/phase/"tasks.jsonl";out=R/"outputs"/("correction-"+phase+"-001");binary=AC/"bin/eval_games"
 fitted=json.loads((fit/"result.json").read_text());assert fitted["complete"] and fitted["frozen_value_head_unchanged"] and not fitted["promotion"]
 assert sha(candidate)==fitted["output_sha256"] and sha(candidate.with_suffix(".bin"))==fitted["output_bin_sha256"]
 if phase=="confirmation":assert json.loads((R/"outputs/correction-gate-check-001/score.json").read_text())["qualifies_for_confirmation"]
 task_rows=base.assert_fixed_tasks(OLD,tasks,"promotion_gate");assert len(task_rows)==2016
 cmd=[str(binary),"--tasks",str(tasks),"--out",str(out),"--workers","4","--encoder",str(encoder),"--a","az","--a-net",str(candidate),"--a-encoder",str(encoder),"--a-redeal","known","--a-value-net",str(init),"--a-mulligan","value","--a-mulligan-net",str(init),"--name-a","conservative-correction","--b","az","--b-net",str(init),"--b-encoder",str(encoder),"--b-redeal","known","--b-value-net",str(init),"--b-mulligan","value","--b-mulligan-net",str(init),"--name-b","protected-G8","--az-sims","64","--az-cpuct",".75","--az-fpu",".2","--max-plies","3000","--winning-turn-nodes","1024","--winning-turn-depth","32"]
 (evidence/"command.json").write_text(json.dumps({"argv":cmd,"phase":phase,"candidate_sha256":sha(candidate.with_suffix(".bin")),"deck_mutations":False,"promotion":False,"automatic_long_run":False},indent=2));print(json.dumps({"event":"gate_started","phase":phase,"argv":cmd}),flush=True)
 with (evidence/"native.log").open("wb") as f:v=subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,timeout=1720,check=True)
 # Native runtime provenance is run.json; summary.json contains outcome counts.
 runtime.validate_runtime_provenance(json.loads((out/"run.json").read_text()),init,encoder,actor=candidate)
 result=base.score_eval(out,tasks);qualified=result["valid"] and result["games"]==4032 and result["score"]>=.52 and result["promotion_lower"]>.5
 result.update(format="lorcana-conservative-repair-gate/1",phase=phase,candidate_sha256=sha(candidate.with_suffix(".bin")),qualifies_for_confirmation=qualified,promotion=False,automatic_long_run=False,one_sided_alpha=.05,one_sided_z=base.PROMOTION_Z,paired_deal_cells=4,scoring_source_sha256=sha(OLD/"code/run.py"),runtime_check_source_sha256=sha(AC/"run.py"))
 (out/"EVAL_ONLY").write_text("Fresh promotion gate; never train on these deals or outcomes.\n");(evidence/"score.json").write_text(json.dumps(result,indent=2));print(json.dumps({k:result[k] for k in ["phase","score","lower","upper","promotion_lower","valid","games","qualifies_for_confirmation"]}),flush=True)
if __name__=="__main__":main()
