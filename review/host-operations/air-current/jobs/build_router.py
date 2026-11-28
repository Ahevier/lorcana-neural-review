#!/usr/bin/env python3
import argparse,os,subprocess,json,time,shutil,hashlib
from pathlib import Path
L=Path("/Users/alexhevier/Downloads/brain/lorcana-lab");R=L/"planner/runs/air-learning-chain-20261127";W=L/"worktrees/air-learning-chain-20261127";T=L/"tools/rust-1.83.0"
def main():
 p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False);deadline=time.monotonic()+1720
 env=os.environ.copy();env.update(CARGO_HOME=str(L/"tools/cargo-home"),RUSTC=str(T/"bin/rustc"),CARGO_NET_OFFLINE="true",CARDNET_RESIDUAL="on",CARGO_TERM_COLOR="never")
 for verb in ["test","build"]:
  cmd=[str(T/"bin/cargo"),verb,"--release","--offline","--locked","-p","lorcana-planner","--bin","eval_games_inkroute","-j4"]
  with (a.out/(verb+".log")).open("wb")as f:subprocess.run(cmd,cwd=W,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=max(1,deadline-time.monotonic()))
 source=W/"target/release/eval_games_inkroute";target=R/"bin/eval_games_inkroute-v1";assert not target.exists();shutil.copy2(source,target)
 (a.out/"result.json").write_text(json.dumps({"complete":True,"binary":str(target),"sha256":hashlib.sha256(target.read_bytes()).hexdigest(),"deck_mutations":False,"policy_routes_selected":False},indent=2));print("Router tests/build complete; no routes selected or games started",flush=True)
if __name__=="__main__":main()
