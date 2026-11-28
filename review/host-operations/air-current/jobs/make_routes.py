#!/usr/bin/env python3
"""Freeze one exploratory own-color route map using the predeclared matched-effect rule."""
import argparse,json,hashlib
from pathlib import Path
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
 a=argparse.ArgumentParser();a.add_argument("--analysis",type=Path,required=True);a.add_argument("--baseline",type=Path,required=True);a.add_argument("--candidate",type=Path,required=True);a.add_argument("--out",type=Path,required=True);x=a.parse_args();j=json.loads(x.analysis.read_text());assert j["valid"] and j["expected_games_each"]==4032;assert not x.out.exists()
 excluded={"Amber/Sapphire","Amethyst/Emerald","Ruby/Steel"};groups=j["by_candidate_own_ink_pair"];assert len(groups)==12 and not set(groups)&excluded
 chosen={};evidence={}
 for color,m in sorted(groups.items()):
  cells=[r for r in j["matched_cells"] if r["ink_pair"]==color];changed=sum(r["pilot_effect"]!=0 for r in cells)
  eligible=m["pilot_effect"]>=.02-1e-12 and changed>=16
  if eligible:chosen[color]=str(x.candidate.resolve())
  evidence[color]={"matched_effect":m["pilot_effect"],"nonzero_cells":changed,"cells":len(cells),"ordinary_interval":m["interval95"],"simultaneous_interval":m["familywise_interval95"],"selected":eligible,"interpretation":"Exploratory route choice, not a proven color improvement"}
 value={"format":"lorcana-own-ink-policy-routes/1","default_net":str(x.baseline.resolve()),"routes":chosen,"has_candidate":bool(chosen),"selection_rule":"ALL and ONLY own-pair matched pilot effect >= .02 and >=16 changed cells; no raw-win-rate selection","analysis_file":str(x.analysis.resolve()),"analysis_sha256":sha(x.analysis),"baseline_header_sha256":sha(x.baseline),"baseline_bin_sha256":sha(x.baseline.with_suffix(".bin")),"candidate_header_sha256":sha(x.candidate),"candidate_bin_sha256":sha(x.candidate.with_suffix(".bin")),"selection_evidence":evidence,"three_final_pairs_use_baseline":sorted(excluded),"promotion":False,"deck_mutations":False}
 x.out.parent.mkdir(parents=True,exist_ok=True);x.out.write_text(json.dumps(value,indent=2));print(json.dumps({"has_candidate":bool(chosen),"routes":list(chosen),"out":str(x.out)}))
if __name__=="__main__":main()
