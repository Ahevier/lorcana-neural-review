#!/usr/bin/env python3
"""Run only the fixed metadata selector inside its declared preparation job."""
from pathlib import Path
import importlib.util,json,sys
R=Path('/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/argon-no-weight-decay-20261128')
s=importlib.util.spec_from_file_location('r8_selection_budget',R/'jobs/resource_budget.py');B=importlib.util.module_from_spec(s);s.loader.exec_module(B)
out=R/'outputs/selection-check-001';out.mkdir(parents=True,exist_ok=False);job=B.BudgetJob(out,50,category='preparation',root=R)
try:
 job.check();argv=[sys.executable,str(R/'jobs/select_games_candidate.py'),'--development',str(R/'outputs/development-001/result.json'),'--cases',str(R.parent/'argon-repair-20261128/inputs/development-cases.jsonl'),'--candidate-probe',str(R/'outputs/candidate-probe-001-check'),'--g8-probe',str(R.parent/'argon-frozen-critic-20261128/outputs/proof-g8-check'),'--out',str(R/'analysis/selected-candidate.json')]
 job.run(argv,'selector');job.check()
 selected=json.loads((R/'analysis/selected-candidate.json').read_text())
 (out/'result.json').write_text(json.dumps(dict(complete=True,status=selected['status'],decision=str(R/'analysis/selected-candidate.json'),new_games=0,training=False,promotion=False),indent=2)+chr(10))
except BaseException as exc:
 (out/'FAILED.json').write_text(json.dumps(dict(complete=False,reason=str(exc)),indent=2)+chr(10));raise
finally:job.close()
