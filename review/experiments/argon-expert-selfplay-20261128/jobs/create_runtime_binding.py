#!/usr/bin/env python3
"""Bind actual immutable game/probe/collector/trainer/auditor runtimes."""
import json
from pathlib import Path
from run_native import R,L,sha
import fit_validation as V

def load(p):return json.loads(Path(p).read_text())
def art(p):return dict(path=str(p),sha256=sha(p))
def main():
    r4=L/'planner/runs/argon-value-head-20261128';base_path=r4/'inputs/core-runtime-binding.json';base=load(base_path)
    smoke=R/'outputs/smoke-001';collector=load(smoke/'run.json');identity_path=R/'outputs/preparation-completion-001/result.json';identity=load(identity_path)
    build_path=R/'outputs/knowledge-completion-002/result.json';build=load(build_path);control_path=R/'outputs/knowledge-control-001/result.json';control=load(control_path)
    assert build['complete'] and build['passed'] and build['native_tests']==8 and build['adapter_tests']==69
    value=dict(format='lorcana-expert-core-runtime-binding/1',complete=True,valid=True,base_binding=art(base_path),source_manifest=art(R/'inputs/source-manifest.json'),build_result=art(R/'outputs/build-checks-001/result.json'),collector=dict(executable=collector['native_binary'],engine=collector['engine'],evidence=dict(run=art(smoke/'run.json'),summary=art(smoke/'summary.json'),wrapper=art(R/'outputs/smoke-001-check/result.json'))),trainer=dict(executable=identity['trainer_binary'],engine=identity['trainer_identity'],evidence=dict(identity_result=art(identity_path),identity_log=art(R/'outputs/preparation-completion-001/trainer-identity.log'))),helper_checks=art(R/'outputs/helper-checks-001/result.json'),auditor=dict(executable=control['auditor_binary'],engine=control['auditor_engine'],source_manifest=art(R/'inputs/source-manifest-knowledge.json'),build_result=art(build_path),control=art(control_path)),encoder=base['encoder'],graph_sha256='385e8f58db8b4a317bf5d9e68ae26c5863a6a45b40412c1cfcd8625fc21a7a81',actual_engine_identities=dict(games=base['game_runtime']['engine'],probes=base['probe_runtime']['engine'],collector=collector['engine'],trainer=identity['trainer_identity'],auditor=control['auditor_engine']),model_or_metadata_identities_rewritten=False)
    path=R/'inputs/core-runtime-binding.json';assert not path.exists();path.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n')
    try:checked=V.runtime_core_binding(path,graph_sha256=value['graph_sha256'])
    except BaseException:
        path.rename(R/'inputs/core-runtime-binding.failed-001.json');raise
    report=dict(complete=True,valid=True,artifact=checked['artifact'],transitive_inputs=len(checked['input_paths']),source_files=[art(Path(p))for p in checked['input_paths']],all_actual_engine_identities_preserved=True,no_model_execution=True)
    out=R/'inputs/runtime-binding-validation.json';assert not out.exists();out.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n');print(json.dumps({k:v for k,v in report.items()if k!='source_files'},indent=2))

if __name__=='__main__':main()
