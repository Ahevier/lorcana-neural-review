#!/usr/bin/env python3
"""Focused metadata checks and concrete R8 fit packaging; never trains or queues it."""
from pathlib import Path
import importlib.util,json,sys,re,hashlib
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-no-weight-decay-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128';R6=L/'planner/runs/argon-frozen-critic-20261128';R7=L/'planner/runs/argon-policy-only-20261128';R1=L/'planner/runs/argon-repair-20261128'
PYTHON='/Users/alexhevier/.local/share/lorcana-python/3.13.3/bin/python3.13'
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def sha(p):return hashlib.file_digest(Path(p).open('rb'),'sha256').hexdigest()
def write(p,v):
 p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():raise FileExistsError(p)
 p.write_text(json.dumps(v,indent=2,sort_keys=True)+chr(10))
B=module('r8_focused_budget',R/'jobs/resource_budget.py');F=module('r8_focused_fit',R/'jobs/fit_expert.py');D=module('r8_focused_development',R/'jobs/development_eval.py')
out=R/'outputs/focused-checks-001';out.mkdir(parents=True,exist_ok=False);job=B.BudgetJob(out,110,category='preparation',root=R)
try:
 job.check();job.run([sys.executable,'-m','unittest','-v','test_resource_budget.py','test_fit_expert.py','test_development_eval.py','test_adapters.py'],'focused-tests');job.check()
 log=(out/'focused-tests.log').read_text();match=re.search(r'Ran (\d+) tests?',log)
 if not match:raise RuntimeError('missing observed unittest count')
 folder=R/'prepared-requests/r8-002-wd0-fit';resource=folder/'resource.json';command=folder/'command.json';request=folder/'request.json'
 write(resource,dict(format='lorcana-r8-resource-job/1',job_id='r8-002-wd0-fit',category='fit',max_seconds=300,global_cap_seconds=10800))
 value=F.prepare(command,resource,R/'outputs/fit-001');reference=F.load(F.REFERENCE)
 provenance={**reference['input_hashes'],**reference.get('provenance_hashes',{})}
 binding=D.D6.F.runtime_core_binding(R6/'inputs/core-runtime-binding.json')
 paths=list(map(Path,binding['input_paths']))+[R/'PLAN.md',R/'SELECTION.md',R1/'inputs/development-cases.jsonl',R1/'inputs/development-cases.jsonl.manifest.json',D.TASKS,D.MANIFEST,out/'focused-tests.log',Path(__file__)]
 paths.extend(R/'jobs'/name for name in ['fit_expert.py','resource_budget.py','development_eval.py','select_games_candidate.py','frozen_probe.py','strength_eval.py','prepare_strength_packets.py','test_resource_budget.py','test_fit_expert.py','test_development_eval.py','test_adapters.py'])
 paths.extend([R/'inputs/qualification-overlap-check.json',R/'inputs/air-task-byte-check.json'])
 for phase in ['gate','confirmation']:paths.extend([R/'tasks'/phase/'all.jsonl',R/'tasks'/phase/'manifest.json'])
 for tag in ['parent','pass12','r7']:
  control=D.cached(tag);paths.append(Path(control['score_report']['path']));paths.extend(Path(x['path']) for x in control['sources'])
 for p in paths:provenance[str(p.resolve())]=sha(p)
 for p,digest in provenance.items():
  if sha(p)!=digest:raise RuntimeError('changed reference/provenance: '+p)
 value['provenance_hashes']={p:h for p,h in provenance.items() if p not in value['input_hashes']};command.write_text(json.dumps(value,indent=2,sort_keys=True)+chr(10));F.validate_command(value)
 differences=[dict(index=i,flag=reference['argv'][i-1],before=a,after=b) for i,(a,b) in enumerate(zip(reference['argv'],value['argv'])) if a!=b]
 if len(reference['argv'])!=len(value['argv']) or {x['flag'] for x in differences}!={'--wd','--out','--stats'}:raise RuntimeError('more than the exact R7 wd/output delta')
 immutable=sorted(set(value['input_hashes'])|set(value['provenance_hashes'])|{str(command),str(resource),PYTHON})
 req=dict(id='r8-002-wd0-fit',kind='short_training',argv=[PYTHON,str(R/'jobs/fit_expert.py'),'run','--command',str(command),'--out',str(R/'outputs/fit-001-check')],cwd=str(R/'jobs'),timeout_seconds=300,source_manifest=str(R5/'inputs/source-manifest.json'),immutable_paths=immutable,training_authorization='Alex: fix verified training and encoding issues on the Air; bounded fit only; no long run or promotion',deck_mutations=False,deck_search=False,promote=False,automatic_long_run=False)
 write(request,req);budget=B.resource_snapshot()
 review=dict(format='lorcana-r8-fit-input-review/1',complete=True,tests=int(match.group(1)),job_id='r8-002-wd0-fit',command=dict(path=str(command),sha256=sha(command)),request=dict(path=str(request),sha256=sha(request)),resource=dict(path=str(resource),sha256=sha(resource)),native_argv=value['argv'],differences_from_completed_r7=differences,reference_command=value['reference_command'],input_hashes_count=len(value['input_hashes']),provenance_hashes_count=len(value['provenance_hashes']),outer_pins_union_count=len(immutable),init=value['initialization'],corpus=value['corpus_summary'],training_records=value['training_records'],train=value['train'],held_out=value['held_out'],steps=value['steps'],sole_learning_change=value['sole_learning_change'],remaining_shared_global_seconds=budget['remaining_global_seconds'],unused_value_sentinel_required=True,queued=False,training_started=False,promotion=False)
 write(R/'inputs/fit-input-review.json',review);job.check();write(out/'result.json',dict(complete=True,passed=True,tests=int(match.group(1)),fit_packet_prepared=True,review=dict(path=str(R/'inputs/fit-input-review.json'),sha256=sha(R/'inputs/fit-input-review.json')),new_games=0,model_execution=False));print(json.dumps(review,indent=2),flush=True)
except BaseException as exc:
 write(out/'FAILED.json',dict(complete=False,reason=str(exc)));raise
finally:job.close()
