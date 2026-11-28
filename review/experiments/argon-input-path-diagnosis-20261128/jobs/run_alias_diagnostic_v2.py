#!/usr/bin/env python3
"""One bounded model-free observation alias fixture; never trains or searches."""
from pathlib import Path
import importlib.util,json,os,shutil,time,tomllib
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-input-path-diagnosis-20261128';R8=L/'planner/runs/argon-no-weight-decay-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128';W=L/'worktrees/argon-full-policy-20261128'
spec=importlib.util.spec_from_file_location('input_alias_existing_budget',R8/'jobs/resource_budget.py');B=importlib.util.module_from_spec(spec);spec.loader.exec_module(B)
def load(p):return json.loads(Path(p).read_text())
def artifact(p):return dict(path=str(p),sha256=B.sha(p))
def atomic(p,v):p.write_text(json.dumps(v,indent=2,sort_keys=True)+chr(10))
def verify():
 packet=load(R/'inputs/diagnostic-inputs-v2.json')
 for path,digest in packet['input_hashes'].items():
  if B.sha(path)!=digest:raise RuntimeError('diagnostic input changed: '+path)
 return packet
out=R/'outputs/input-alias-002';out.mkdir(parents=True,exist_ok=False);job=B.BudgetJob(out,35,category='reporting',root=R8)
try:
 job.check();packet=verify();workspace=R/'build-workspace-002';workspace.mkdir(parents=True,exist_ok=False)
 shutil.copytree(R/'tool-v2/src',workspace/'src',copy_function=shutil.copy2)
 for name in ['Cargo.toml','Cargo.lock']:shutil.copy2(R/'tool'/name,workspace/name)
 target=R/'target-002';(target/'release/build').mkdir(parents=True,exist_ok=False)
 cache=Path(packet['cache_root'])
 for package in sorted((cache/'release/build').iterdir()):
  if package.is_dir() and package.name!='concept-replay-report':shutil.copytree(package,target/'release/build'/package.name,copy_function=shutil.copy2)
 info=cache/'.rustc_info.json'
 if info.exists():shutil.copy2(info,target/info.name)
 cargo=L/'tools/rust-1.83.0/bin/cargo';rustc=cargo.with_name('rustc');os.environ['PATH']=str(cargo.parent)+os.pathsep+os.environ.get('PATH','');os.environ['RUSTC']=str(rustc);os.environ['CARGO_TARGET_DIR']=str(target);os.environ['CARGO_NET_OFFLINE']='true';os.chdir(W)
 job.run([rustc,'--version'],'compiler-identity')
 lockargv=[cargo,'generate-lockfile','--offline','--manifest-path',workspace/'Cargo.toml'];job.run(lockargv,'new-package-lock')
 before=tomllib.loads((R/'tool-v2/Cargo.lock').read_text());after=tomllib.loads((workspace/'Cargo.lock').read_text());expected=json.loads(json.dumps(before));renamed=0
 for package in expected['package']:
  if package['name']=='concept-replay-report':package['name']='cardnet-input-path-diagnosis';renamed+=1
 if renamed!=1 or after!=expected:raise RuntimeError('new lock changed more than the isolated local package name')
 lockreceipt=dict(complete=True,source_lock=artifact(R/'tool-v2/Cargo.lock'),actual_lock=artifact(workspace/'Cargo.lock'),only_change=dict(package_name=['concept-replay-report','cardnet-input-path-diagnosis']),all_versions_sources_checksums_dependencies_unchanged=True)
 atomic(out/'lock-only-package-change.json',lockreceipt);job.check()
 buildargv=[cargo,'build','--release','--offline','--locked','-j','1','--manifest-path',workspace/'Cargo.toml']
 original_deadline,original_epoch=job.deadline,job.deadline_epoch;job.deadline=min(original_deadline,time.monotonic()+20);job.deadline_epoch=min(original_epoch,time.time()+20)
 try:job.run(buildargv,'build-model-free-alias-tool')
 finally:job.deadline,job.deadline_epoch=original_deadline,original_epoch
 binary=target/'release/cardnet-input-path-diagnosis';assert binary.is_file()
 native_out=out/'reproduction.json';argv=[binary,'--encoder',Path(packet['encoder']['path']),'--out',native_out];job.run(argv,'model-free-alias-reproduction')
 result=load(native_out);checks=result.get('checks',{})
 if result.get('complete') is not True or result.get('valid') is not True or not all(checks.get(k) is True for k in ['full_obs_equal','identical_legal_rows','all_v6_move_obs_equal','challenge_rewards_differ','expected_lore_20_vs_19','no_checkpoint_loaded']) or checks.get('neural_inference') is not False:raise RuntimeError('fixture did not prove the fixed full-input alias/reward result')
 verify();job.check()
 compiled_env=[]
 for p in sorted((target/'release/build/lorcana-planner').glob('*/run/stdout')):
  compiled_env.append(dict(artifact=artifact(p),text=p.read_text()))
 atomic(out/'result.json',dict(format='lorcana-model-free-alias-supervised-result/1',complete=True,valid=True,source_inputs=artifact(R/'inputs/diagnostic-inputs-v2.json'),core_manifest=packet['core_manifest'],core_files_verified=packet['core_files_verified'],tool_source=artifact(R/'tool-v2/src/main.rs'),tool_manifest=artifact(R/'tool-v2/Cargo.toml'),compiled_source=artifact(workspace/'src/main.rs'),compiler=dict(binary=artifact(rustc),version_log=artifact(out/'compiler-identity.log')),cargo=artifact(cargo),compiled_planner_build_metadata=compiled_env,lock_receipt=artifact(out/'lock-only-package-change.json'),binary=artifact(binary),reproduction=artifact(native_out),checks=checks,build_argv=list(map(str,buildargv)),run_argv=list(map(str,argv)),neural_model_files=[],training_updates=0,searches=0,new_matches=0,deck_mutations=False,promotion=False));print(json.dumps(dict(complete=True,checks=checks,reproduction=str(native_out))),flush=True)
except BaseException as exc:
 atomic(out/'FAILED.json',dict(complete=False,reason=str(exc),training_updates=0,searches=0,new_matches=0));raise
finally:job.close()
