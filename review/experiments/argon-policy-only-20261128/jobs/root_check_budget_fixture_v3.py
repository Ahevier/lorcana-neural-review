"""Air-only corrected fixture check; no models or games."""
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path('/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/argon-policy-only-20261128')
spec = importlib.util.spec_from_file_location('r7_root_budget_check', ROOT / 'jobs/resource_budget.py')
budget = importlib.util.module_from_spec(spec)
spec.loader.exec_module(budget)
out = ROOT / 'outputs/root-budget-verify-003'
out.mkdir(parents=True, exist_ok=False)
job = budget.BudgetJob(out, 55, category='preparation', root=ROOT)
try:
    job.check()
    job.run([sys.executable, '-m', 'unittest', 'discover', '-s', str(ROOT / 'jobs'),
             '-p', 'test_resource_budget.py', '-v'], 'budget-tests')
    job.check()
    result = {'complete': True, 'passed': True, 'model_execution': False, 'new_games': 0,
              'tests': 'See original budget-tests.log',
              'budget_source_sha256': budget.sha(ROOT / 'jobs/resource_budget.py'),
              'test_source_sha256': budget.sha(ROOT / 'jobs/test_resource_budget.py')}
    (out / 'result.json').write_text(json.dumps(result, indent=2) + chr(10))
finally:
    job.close()
