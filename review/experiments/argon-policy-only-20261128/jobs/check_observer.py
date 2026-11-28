#!/usr/bin/env python3
"""Read-only observer regressions and parse-only JS, without model execution."""
from pathlib import Path
import importlib.util,json,sys,os,re
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-policy-only-20261128'
s=importlib.util.spec_from_file_location('r7_observer_budget',R/'jobs/resource_budget.py');B=importlib.util.module_from_spec(s);s.loader.exec_module(B)
os.chdir(L);out=R/'outputs/observer-checks-001';out.mkdir(parents=True,exist_ok=False);job=B.BudgetJob(out,25,category='preparation',root=R)
try:
 job.check();job.run([sys.executable,'-m','unittest','-q','observer.test_policy_only_reader','observer.test_frozen_critic_reader','observer.test_argon_reader'],'readers')
 job.run([sys.executable,'-m','unittest','discover','-s',str(R.parent/'argon-frozen-critic-20261128/reporting/observer_draft'),'-p','test_frozen_critic_examples.py','-v'],'proof-draft')
 source="ObjC.import('Foundation'); var p="+json.dumps(str(L/'observer/static/chain.js'))+"; var s=$.NSString.stringWithContentsOfFileEncodingError(p,$.NSUTF8StringEncoding,null).js; new Function(s); 'parsed';"
 job.run(['/usr/bin/osascript','-l','JavaScript','-e',source],'js-parse');job.check()
 counts={}
 for label in ['readers','proof-draft']:
  m=re.search(r'Ran (\d+) tests?',(out/(label+'.log')).read_text())
  if not m:raise RuntimeError('missing actual test count: '+label)
  counts[label]=int(m.group(1))
 (out/'result.json').write_text(json.dumps(dict(complete=True,passed=True,tests=counts,js_parse=True,new_games=0,model_execution=False),indent=2)+chr(10))
except BaseException as exc:
 (out/'FAILED.json').write_text(json.dumps(dict(complete=False,reason=str(exc)),indent=2)+chr(10));raise
finally:job.close()
