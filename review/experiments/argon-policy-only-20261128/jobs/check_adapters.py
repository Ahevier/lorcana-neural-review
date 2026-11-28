#!/usr/bin/env python3
"""Focused R7 adapter metadata tests; no model execution or games."""
from pathlib import Path
import importlib.util,json,re,sys
R=Path('/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/argon-policy-only-20261128')
s=importlib.util.spec_from_file_location('r7_adapter_check_budget',R/'jobs/resource_budget.py');B=importlib.util.module_from_spec(s);s.loader.exec_module(B)
out=R/'outputs/adapter-checks-001';out.mkdir(parents=True,exist_ok=False);job=B.BudgetJob(out,50,category='preparation',root=R)
try:
 job.check()
 job.run([sys.executable,'-m','unittest','-v','test_development_eval.py','test_adapters.py'],'adapter-tests')
 job.check()
 log=(out/'adapter-tests.log').read_text();count=re.search(r'Ran (\d+) tests?',log)
 if not count:raise RuntimeError('missing observed unittest count')
 (out/'result.json').write_text(json.dumps(dict(complete=True,passed=True,tests=int(count.group(1)),model_execution=False,new_games=0),indent=2)+chr(10))
except BaseException as exc:
 (out/'FAILED.json').write_text(json.dumps(dict(complete=False,reason=str(exc)),indent=2)+chr(10));raise
finally:job.close()
