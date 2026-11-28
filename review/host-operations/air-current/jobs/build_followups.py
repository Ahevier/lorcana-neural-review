#!/usr/bin/env python3
import argparse,os,subprocess,time,json,hashlib,shutil
from pathlib import Path
L=Path("/Users/alexhevier/Downloads/brain/lorcana-lab");R=L/"planner/runs/air-learning-chain-20261127";W=L/"worktrees/air-learning-chain-20261127";T=L/"tools/rust-1.83.0"
def main():
 p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False);deadline=time.monotonic()+1720
 env=os.environ.copy();env.update(CARGO_HOME=str(L/"tools/cargo-home"),RUSTC=str(T/"bin/rustc"),CARGO_NET_OFFLINE="true",CARDNET_RESIDUAL="on",CARGO_TERM_COLOR="never")
 commands=[]
 def run(argv,label):
  row={"argv":list(map(str,argv)),"label":label};commands.append(row);print(json.dumps(row),flush=True)
  with (a.out/(label+".log")).open("wb") as f:subprocess.run(row["argv"],cwd=W,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=max(1,deadline-time.monotonic()))
  (a.out/"commands.json").write_text(json.dumps(commands,indent=2))
 names=["chain_gradient_audit","chain_correction_fit","chain_trace_resume"]
 common=["--release","--offline","--locked","-p","lorcana-planner","-j4"]
 targets=[x for n in names for x in ["--bin",n]]
 run([T/"bin/cargo","test",*common,*targets],"test")
 run([T/"bin/cargo","build",*common,*targets],"build")
 binaries={}
 for name in names:
  source=W/"target/release"/name;target=R/"bin"/(name+"-v1");assert not target.exists();shutil.copy2(source,target);binaries[name]={"path":str(target),"sha256":hashlib.sha256(target.read_bytes()).hexdigest()}
 (a.out/"binaries.json").write_text(json.dumps(binaries,indent=2))
 old=L/"planner/runs/meta-learning-repair-20261127";data=sorted((old/"arms/clean_multi/gen-001/selfplay").glob("obs-*.cnr"));assert len(data)==8
 run([binaries["chain_gradient_audit"]["path"],"--init",old/"assets/g8/net-008.json","--plan",R/"outputs/microfit-001/fit/PLAN.json","--data",*data,"--out",a.out/"gradient","--threads","1"],"gradient")
 print(json.dumps({"complete":True,"binaries":binaries}),flush=True)
if __name__=="__main__":main()
