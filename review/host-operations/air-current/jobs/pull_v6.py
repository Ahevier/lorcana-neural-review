#!/usr/bin/env python3
"""Lightweight read-only Air status mirror; never starts or changes Air jobs."""
import json, subprocess, time, os, argparse
from pathlib import Path
R=Path("/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127")
KEY="/Users/alexhevier/.ssh/lorcana_air_ed25519"
REMOTE=r'''from pathlib import Path
import json,time,subprocess
r=Path("/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127")
s=json.loads((r/"service/status.json").read_text())
def alive(pid):
 return bool(pid) and subprocess.run(["/bin/kill","-0",str(pid)],capture_output=True).returncode==0
power=subprocess.run(["/usr/bin/pmset","-g","batt"],capture_output=True,text=True,timeout=5).stdout
obs={"observed_epoch":time.time(),"supervisor_alive":alive(s.get("pid")),"owned_child_alive":alive(s.get("child_pid")),"ac_power":"'AC Power'" in power}
outputs={"status.json":s,"remote-observation.json":obs}
for source,target in [("analysis/chain-summary.json","analysis/chain-summary.json"),("analysis/REPORT.md","REPORT.md")]:
 p=r/source
 if p.exists(): outputs[target]=p.read_text() if p.suffix==".md" else json.loads(p.read_text())
progress={"observed_epoch":time.time(),"stage":s.get("stage"),"job_id":s.get("job_id")}
p=r/"outputs/trace-001/summary.json"
if p.exists():
 j=json.loads(p.read_text());progress["historical_records_audited"]=j["audit"]["records"];progress["candidate_positions"]=j["searched_candidates"];progress["selected_cases"]=j["selected_cases"]
root=r/"outputs/branches-001"
if root.exists():
 probes=list(root.glob("shard-*/probe.jsonl"))+list((r/"outputs").glob("resume-*/g*/probe.jsonl"))
 pairs=list(root.glob("shard-*/pairs.jsonl"))+list((r/"outputs").glob("resume-*/g*/pairs.jsonl"))
 done=set(); results=set()
 for p in probes:
  for line in p.read_text().splitlines():
   try: v=json.loads(line);done.add((v["game"],v["ply"],v["comparison"]))
   except (ValueError,KeyError): pass
 for p in pairs:
  for line in p.read_text().splitlines():
   try: v=json.loads(line);results.add((v["game"],v["ply"],v["comparison"],v["rollout"]))
   except (ValueError,KeyError): pass
 progress["completed_contrasts"]=len(done);progress["planned_contrasts"]=40
 progress["continuation_pairs"]=len(results);progress["planned_continuation_pairs"]=5120
 progress["progress_note"]="Unique fixed-budget paired results; validated reused outcomes are counted once."
active=(s.get("job_id") or "").lower()
if active and ("gate" in active or "confirmation" in active):
 phase="confirmation" if "confirmation" in active else "gate"
 folder=r/"outputs"/("correction-"+phase+"-001")
 progress["games_completed"]=sum(sum(1 for _ in f.open()) for f in folder.glob("eval-*.jsonl"))
 progress["games_planned"]=4032;progress["unit"]="fresh games against G8"
 for k in ["continuation_pairs","planned_continuation_pairs","completed_contrasts","planned_contrasts"]:progress.pop(k,None)
 progress["message"]="The diagnosis finished all 40 paired comparisons. This independent game block decides whether the repair is stronger; no partial win-rate verdict."
if active=="010-exact-deal-g8-control":
 folder=r/"outputs/matched-g8-control-001"
 progress["games_completed"]=sum(sum(1 for _ in f.open()) for f in folder.glob("eval-*.jsonl"))
 progress["games_planned"]=4032;progress["unit"]="matched G8 control games"
 for k in ["continuation_pairs","planned_continuation_pairs","completed_contrasts","planned_contrasts"]:progress.pop(k,None)
 progress["message"]="The repair failed its global gate. This exact-deal G8 control separates deck strength from pilot learning before any color routing is selected."
if active=="012-g8-depth-teacher-probe":
 folder=r/"outputs/teacher-depth-001"
 progress["games_completed"]=sum(sum(1 for _ in f.open()) for f in folder.glob("eval-*.jsonl"))
 progress["games_planned"]=384;progress["unit"]="teacher-strength diagnostic games"
 for k in ["continuation_pairs","planned_continuation_pairs","completed_contrasts","planned_contrasts"]:progress.pop(k,None)
 progress["message"]="Frozen G8 searches 1,024 versus 64 simulations on unchanged provided decks. This checks the proposed teacher; it is not a trained-student result."
if active=="016-g8-teacher-independent-confirmation":
 folder=r/"outputs/teacher-depth-confirmation-001"
 progress["games_completed"]=sum(sum(1 for _ in f.open()) for f in folder.glob("eval-*.jsonl"))
 progress["games_planned"]=1152;progress["unit"]="independent teacher confirmation games"
 for k in ["continuation_pairs","planned_continuation_pairs","completed_contrasts","planned_contrasts"]:progress.pop(k,None)
 progress["message"]="A separate fixed block checks the same frozen 1,024-search teacher against G8 at 64. The earlier 384-game result was inconclusive and is never pooled into this result. No student has been trained from it."
if "onpolicy" in active and "build" in active:
 for k in ["games_completed","games_planned","continuation_pairs","planned_continuation_pairs","completed_contrasts","planned_contrasts"]:progress.pop(k,None)
 progress["message"]="Building and testing isolated repair tools on the Air. This job collects no training games, updates no network and changes no decks."
if "onpolicy-data-batch-" in active:
 batch=int(active.rsplit("-",1)[1]);folder=r/"outputs/onpolicy-data-001"/("batch-%03d"%batch)
 progress["games_completed"]=sum(sum(1 for _ in f.open()) for f in folder.glob("games-*.jsonl"))
 progress["games_planned"]=96;progress["unit"]="student games with separate teacher labels"
 for k in ["continuation_pairs","planned_continuation_pairs","completed_contrasts","planned_contrasts"]:progress.pop(k,None)
 progress["message"]="Frozen G8 at 64 makes every real move. A separate 1,024-search G8 labels the same positions. This collects data; it does not update weights or evolve decks."
if "onpolicy" in active and ("wrapper-checks" in active or "data-aggregate" in active or active.endswith("-onpolicy-fit")):
 for k in ["games_completed","games_planned","continuation_pairs","planned_continuation_pairs","completed_contrasts","planned_contrasts"]:progress.pop(k,None)
 progress["message"]="Validating and fitting the bounded on-policy repair. Development retention checks can reject every update; only later fresh games can establish stronger play."
if "onpolicy" in active and ("gate" in active or "confirmation" in active):
 phase="confirmation" if "confirmation" in active else "gate";folder=r/"outputs"/("onpolicy-"+phase+"-001")
 progress["games_completed"]=sum(sum(1 for _ in f.open()) for f in folder.glob("eval-*.jsonl"))
 progress["games_planned"]=4032;progress["unit"]="fresh on-policy repair games against G8"
 for k in ["continuation_pairs","planned_continuation_pairs","completed_contrasts","planned_contrasts"]:progress.pop(k,None)
 progress["message"]="A fixed exported repair faces unchanged G8 on fresh paired deals. Gate and confirmation are scored separately. Published G8 remains protected."
outputs["progress.json"]=progress
print(json.dumps(outputs))
'''
def once():
 p=subprocess.run(["/usr/bin/ssh","-i",KEY,"-o","BatchMode=yes","-o","ConnectTimeout=8","alexhevier@100.84.53.71","/Users/alexhevier/.local/share/lorcana-python/3.13.3/bin/python3.13","-"],input=REMOTE,capture_output=True,text=True,timeout=30)
 if p.returncode: raise RuntimeError(p.stderr[-1000:])
 v=json.loads(p.stdout)
 for name,value in v.items():
  target=R/name;target.parent.mkdir(parents=True,exist_ok=True);tmp=target.with_suffix(target.suffix+".tmp")
  tmp.write_text(value if isinstance(value,str) else json.dumps(value,indent=2));os.replace(tmp,target)
 return v.get("progress.json")
def main():
 p=argparse.ArgumentParser();p.add_argument("--once",action="store_true");a=p.parse_args()
 while True:
  try: print(json.dumps({"event":"mirrored","progress":once()}),flush=True)
  except Exception as e: print(json.dumps({"event":"mirror_error","error":str(e),"epoch":time.time()}),flush=True)
  if a.once:return
  time.sleep(30)
if __name__=="__main__":main()
