#!/usr/bin/env python3
import argparse,json,subprocess,time,concurrent.futures
from pathlib import Path
def main():
 p=argparse.ArgumentParser();p.add_argument("--spec",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args();spec=json.loads(a.spec.read_text());a.out.mkdir(parents=True,exist_ok=False);deadline=time.monotonic()+1720
 def run(x):
  cmd=x["argv"];log=a.out/(x["id"]+".log");print(json.dumps({"event":"case_started","id":x["id"],"argv":cmd}),flush=True)
  with log.open("wb") as f:
   v=subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,timeout=max(1,deadline-time.monotonic()),check=False)
  print(json.dumps({"event":"case_finished","id":x["id"],"returncode":v.returncode}),flush=True);return {"id":x["id"],"returncode":v.returncode,"out":x["out"]}
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:rs=list(pool.map(run,spec["requests"]))
 j={"format":"lorcana-chain-resume-batch/1","complete":all(x["returncode"]==0 for x in rs),"results":rs,"fixed_family":72,"rollouts_each":128,"selection":"Every unfinished contrast; never selected by outcome"};(a.out/"batch.json").write_text(json.dumps(j,indent=2));return 0 if j["complete"] else 1
if __name__=="__main__":raise SystemExit(main())
