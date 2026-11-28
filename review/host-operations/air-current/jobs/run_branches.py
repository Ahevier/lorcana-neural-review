#!/usr/bin/env python3
import argparse, concurrent.futures, json, os, subprocess, time
from pathlib import Path
LAB=Path("/Users/alexhevier/Downloads/brain/lorcana-lab")
R=LAB/"planner/runs/air-learning-chain-20261127"
def main():
 p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
 def run(i):
  out=a.out/f"shard-{i}"
  cmd=[str(R/"bin/chain_trace-v1"),"--stage","branches","--casefile",str(R/f"inputs/cases-{i}.jsonl"),"--net",str(LAB/"planner/runs/meta-learning-repair-20261127/assets/g8/net-008.json"),"--encoder",str(LAB/"planner/runs/meta-learning-repair-20261127/assets/encoder.json"),"--out",str(out),"--rollouts","128","--cases","24","--controls","12","--branch-kind","both"]
  print(json.dumps({"event":"shard_started","shard":i,"argv":cmd}),flush=True)
  with (a.out/f"shard-{i}.log").open("wb") as f:
   ret=subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,timeout=1680,check=False).returncode
  print(json.dumps({"event":"shard_finished","shard":i,"returncode":ret}),flush=True)
  return {"shard":i,"returncode":ret,"output":str(out)}
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(run,range(4)))
 v={"format":"lorcana-chain-branches-batch/1","complete":all(x["returncode"]==0 for x in results),"shards":results,"family_max_contrasts":72,"rollouts_each":128,"deck_mutations":False,"promotion":False}
 (a.out/"batch.json").write_text(json.dumps(v,indent=2));return 0 if v["complete"] else 1
if __name__=="__main__": raise SystemExit(main())
