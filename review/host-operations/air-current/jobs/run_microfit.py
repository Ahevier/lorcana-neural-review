#!/usr/bin/env python3
"""Bounded training-only diagnostic, never exports a gameplay checkpoint."""
import argparse, json, os, subprocess, time
from pathlib import Path
L=Path("/Users/alexhevier/Downloads/brain/lorcana-lab");R=L/"planner/runs/air-learning-chain-20261127";W=L/"worktrees/air-learning-chain-20261127";T=L/"tools/rust-1.83.0"
def main():
 p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False);deadline=time.monotonic()+1720
 env=os.environ.copy();env.update(CARGO_HOME=str(L/"tools/cargo-home"),RUSTC=str(T/"bin/rustc"),CARGO_NET_OFFLINE="true",CARDNET_RESIDUAL="on",CARGO_TERM_COLOR="never")
 commands=[]
 def run(argv,label):
  commands.append({"label":label,"argv":list(map(str,argv))});(a.out/"commands.json").write_text(json.dumps(commands,indent=2));print(json.dumps(commands[-1]),flush=True)
  with (a.out/(label+".log")).open("wb") as f: subprocess.run(list(map(str,argv)),cwd=W,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=max(1,deadline-time.monotonic()))
 run([T/"bin/cargo","build","--release","--offline","--locked","-p","lorcana-planner","--bin","chain_microfit","-j2"],"build")
 old=L/"planner/runs/meta-learning-repair-20261127";data=sorted((old/"arms/clean_multi/gen-001/selfplay").glob("obs-*.cnr"));assert len(data)==8
 run([W/"target/release/chain_microfit","--init",old/"assets/g8/net-008.json","--data",*data,"--out",a.out/"fit","--threads","4"],"microfit")
 print(json.dumps({"complete":True,"result":str(a.out/"fit/result.json")}),flush=True)
if __name__=="__main__":main()
