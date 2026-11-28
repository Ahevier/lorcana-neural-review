#!/usr/bin/env python3
"""One approved model-free source replay and two perspective-safe frames."""
import argparse,importlib.util,json,os,sys
from pathlib import Path
L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab');R=L/'planner/runs/argon-frozen-critic-20261128';R5=L/'planner/runs/argon-expert-selfplay-20261128';W=L/'worktrees/argon-full-policy-20261128'
sys.path.insert(1,str(R5/'jobs'))
from resource_budget import BudgetJob
from run_native import sha,atomic
def load(p):return json.loads(Path(p).read_text())
def artifact(p):return dict(path=str(Path(p).resolve()),sha256=sha(p))
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    job=BudgetJob(a.out,180,category='preparation',root=R5)
    try:
        job.check();spec=importlib.util.spec_from_file_location('proof_reporting_bound_core',R/'jobs/frozen_probe.py');F=importlib.util.module_from_spec(spec);spec.loader.exec_module(F)
        binding=F.runtime_core_binding();base=load(binding['value']['base_binding']['path'])
        source=R5/'reporting/replay_tool/src/main.rs';assert sha(source)=='a364009138dd8965f0bb3ff866f2ea68a012378758807e84001c025f8561c6dc'
        exporter=R/'reporting/proof_replay_export.py';bundle=R/'reporting/proof-replay-001';assert not bundle.exists()
        job.run([sys.executable,str(exporter),'select','--out',str(bundle)],'select-original-source')
        cargo=L/'tools/rust-1.83.0/bin/cargo';rustc=cargo.with_name('rustc');target=R/'reporting/replay-tool-target';binary=target/'release/concept-replay-report';assert not binary.exists()
        os.environ['PATH']=str(cargo.parent)+os.pathsep+os.environ.get('PATH','');os.environ['RUSTC']=str(rustc);os.environ['CARGO_TARGET_DIR']=str(target);os.environ['CARGO_NET_OFFLINE']='true'
        os.chdir(W)
        job.run([str(cargo),'build','--release','--offline','--locked','-j','1','--manifest-path',str(R5/'reporting/replay_tool/Cargo.toml')],'build-model-free-helper')
        F.runtime_core_binding();assert binary.is_file()
        traces=bundle/'raw-traces.jsonl';argv=list(map(str,[binary,'--tasks',bundle/'tasks.jsonl','--records',bundle/'records.jsonl','--out',traces]));assert len(argv)==7
        job.run(argv,'original-source-replay')
        rows=[json.loads(s)for s in traces.read_text().splitlines()if s.strip()];assert len(rows)==1 and rows[0]['replay_verified'] and rows[0]['comparisons']==[]
        assert rows[0]['engine']==base['collector']['engine'],'actual reporting-helper engine differs from the byte-bound W2 compiler/profile identity'
        approval=bundle/'helper-approval.json';atomic(approval,dict(format='lorcana-proof-replay-approval/1',run=R.name,approved=True,
            approved_scope='Root explicitly approved exact a3640091 source, one offline compiler job and model-free fixed-case replay; publication awaits root review',
            helper=artifact(binary),helper_source=artifact(source),core_runtime_binding=binding['artifact'],replay_engine=rows[0]['engine'],model_arguments=[],search_arguments=[],live_publication_authorized=False))
        job.run([sys.executable,str(exporter),'extract','--bundle',str(bundle),'--traces',str(traces),'--approval',str(approval)],'extract-safe-frames')
        example=bundle/'prepared-example.json';v=load(example);assert v['case_id']=='arp28-193280000060-126'and len(v['frames'])==2 and v['live_publication']is False
        job.check();atomic(a.out/'result.json',dict(complete=True,model_execution=False,new_games=0,training_updates=0,search=False,
            helper=artifact(binary),helper_source=artifact(source),cargo_manifest=artifact(R5/'reporting/replay_tool/Cargo.toml'),cargo_lock=artifact(R5/'reporting/replay_tool/Cargo.lock'),
            core_runtime_binding=binding['artifact'],core_coverage=770,engine=rows[0]['engine'],replay_command=argv,approval=artifact(approval),prepared_example=artifact(example),case_id=v['case_id'],chosen_quest_card=v['chosen_quest_card'],frames=2,live_publication=False,promotion=False))
    except BaseException as e:atomic(a.out/'FAILED.json',dict(complete=False,reason=str(e),model_execution=False,new_games=0,promotion=False));raise
    finally:job.close()
if __name__=='__main__':main()
