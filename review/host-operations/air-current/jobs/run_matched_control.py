#!/usr/bin/env python3
"""Evaluation-only accepted-G8 control on the rejected candidate's exact deals."""
import importlib.util,json,subprocess,hashlib
from pathlib import Path
L=Path("/Users/alexhevier/Downloads/brain/lorcana-lab");R=L/"planner/runs/air-learning-chain-20261127";OLD=L/"planner/runs/meta-learning-repair-20261127";AC=L/"planner/runs/meta-actor-critic-20261127"
def module(name,p):
 s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
 evidence=R/"outputs/matched-g8-control-check-001";evidence.mkdir(parents=True,exist_ok=False);out=R/"outputs/matched-g8-control-001";tasks=R/"gate/tasks.jsonl";init=OLD/"assets/g8/net-008.json";encoder=OLD/"assets/encoder.json";binary=AC/"bin/eval_games"
 original=json.loads((R/"service/queue/done/008-fresh-G8-gate.json").read_text());assert sha(tasks)==original["immutable_inputs"][str(tasks)]
 base=module("frozen_control_scoring",OLD/"code/run.py");runtime=module("frozen_control_runtime",AC/"run.py");assert len(base.assert_fixed_tasks(OLD,tasks,"promotion_gate"))==2016
 cmd=[str(binary),"--tasks",str(tasks),"--out",str(out),"--workers","4","--encoder",str(encoder),"--a","az","--a-net",str(init),"--a-encoder",str(encoder),"--a-redeal","known","--a-value-net",str(init),"--a-mulligan","value","--a-mulligan-net",str(init),"--name-a","matched-G8-A","--b","az","--b-net",str(init),"--b-encoder",str(encoder),"--b-redeal","known","--b-value-net",str(init),"--b-mulligan","value","--b-mulligan-net",str(init),"--name-b","matched-G8-B","--az-sims","64","--az-cpuct",".75","--az-fpu",".2","--max-plies","3000","--winning-turn-nodes","1024","--winning-turn-depth","32"]
 (evidence/"command.json").write_text(json.dumps({"argv":cmd,"purpose":"ExactdealG8control;nevertraining/promotion","task_sha256":sha(tasks)},indent=2));print(json.dumps({"event":"matched_control_started","argv":cmd}),flush=True)
 with (evidence/"native.log").open("wb")as f:subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,timeout=1720,check=True)
 runtime.validate_runtime_provenance(json.loads((out/"run.json").read_text()),init,encoder,actor=init)
 result=base.score_eval(out,tasks);assert result["valid"] and result["games"]==4032
 result.update(format="lorcana-exact-deal-G8-control/1",promotion=False,diagnostic_only=True,automatic_long_run=False,task_sha256=sha(tasks),actor_sha256=sha(init.with_suffix(".bin")))
 (out/"EVAL_ONLY").write_text("Matchedcontrol;nevertraininginput.\n");(evidence/"score.json").write_text(json.dumps(result,indent=2));print(json.dumps({k:result[k]for k in["score","games","valid"]}),flush=True)
if __name__=="__main__":main()
