#!/usr/bin/env python3
"""One generic-wd0 candidate; unchanged gameplay and guarded-proof criteria."""
import argparse
import importlib.util
from pathlib import Path
import json

HERE=Path(__file__).resolve().parent
def module(name,path):
    s=importlib.util.spec_from_file_location(name,path);v=importlib.util.module_from_spec(s);s.loader.exec_module(v);return v
D=module('r8_policy_only_development',HERE/'development_eval.py')
F,V,R=D.F,D.V,D.R
P=module('r8_policy_only_probe',R/'jobs/frozen_probe.py')
require,load,artifact=F.require,F.load,F.artifact
FORMAT='lorcana-argon-no-weight-decay-game-selection/1'

def eligibility(score,parent,drops):
    return {'eligible':score>.5 and score>parent and not drops,
        'development_score_gain_over_parent':score-parent,'guarded_proof_drop_case_ids':drops,
        'pass12_control_is_diagnostic_only':True,'r7_control_is_diagnostic_only':True,
        'selection_is_strength_claim':False}

def select(out,development,candidate_probes,g8_probes,cases_path):
    out=Path(out).resolve();require(not out.exists(),'selection already exists');V.assert_gate_unopened(R)
    games=D.read_score(development);identity=games['identity'];initial=V.original_identity(D.D6.ENC)
    cases_list,cases,manifest=P.read_cases(cases_path)
    require(len(cases)==179 and F.sha(cases_path)==P.FIXED_CASE_SHA
        and F.sha(str(cases_path)+'.manifest.json')==P.FIXED_MANIFEST_SHA,'fixed179cases changed')
    g8=V.model_identity(D.D6.G8,D.D6.ENC)
    baseline=P.read_probe_group(g8_probes,g8,cases_list,cases,cases_path,manifest,g8,initial,R,P.PROBE_BINARY)
    probe=P.read_probe_group(candidate_probes,identity,cases_list,cases,cases_path,manifest,g8,initial,R,P.PROBE_BINARY)
    require(probe['common']==baseline['common'],'probe controls use different frozen composition')
    drops=[name for name,c in cases.items() if c['kind']=='proof' and probe['rows'][name]['score']<baseline['rows'][name]['score']]
    rule=eligibility(games['metrics']['score'],games['controls']['parent']['metrics']['score'],drops)
    decision={'format':FORMAT,'complete':True,'valid':True,'status':'selected' if rule['eligible'] else 'no_candidate',
        'candidate':identity if rule['eligible'] else None,'selected_passes':12 if rule['eligible'] else None,
        'selected_metrics':games['metrics'] if rule['eligible'] else None,'eligibility':rule,
        'runtime_contract':{'critic':'originalG8','mulligan':'originalG8','sims':64},
        'decision_before_fresh_gate':True,'gameplay_strength_claim':False,'fresh_gate_started':False,
        'fit':games['fit'],'games':games,'probes':probe['evidence'],'g8_probes':baseline['evidence'],
        'probe_metrics':probe['metrics'],'case_file':artifact(cases_path),'case_manifest':artifact(str(cases_path)+'.manifest.json'),
        'selection_source':artifact(Path(__file__)),'selection_protocol':artifact(R/'SELECTION.md'),
        'actual_engine_identities':{'games':games['runtime']['engine'],'probes':probe['common']['engine']},
        'core_runtime_binding':games['core_runtime_binding'],'reused_development':True,
        'training':False,'deck_mutations':False,'deck_search':False,'promotion':False,'automatic_long_run':False}
    V.assert_gate_unopened(R);V.recheck_artifacts(decision);F.atomic(out,decision);return decision

def read_selection(path,encoder=F.ENC):
    v=load(path);require(v.get('format')==FORMAT and v.get('complete') is True and v.get('valid') is True
        and v.get('status')=='selected' and v.get('selected_passes')==12
        and v.get('decision_before_fresh_gate') is True and v.get('gameplay_strength_claim') is False
        and v.get('runtime_contract')=={'critic':'originalG8','mulligan':'originalG8','sims':64},'valid selected policy-only actor required')
    V.recheck_artifacts(v);fit=F.read_fit(v['fit']['result']['path'],encoder)
    require(v.get('candidate')==fit['identity'] and v['eligibility']['eligible'] is True,'selected actor differs from finite actual fit')
    actual=eligibility(v['games']['metrics']['score'],v['games']['controls']['parent']['metrics']['score'],v['eligibility']['guarded_proof_drop_case_ids'])
    require(v['eligibility']==actual and v['selected_metrics']==v['games']['metrics'],'selected eligibility differs from fixed criterion')
    return v

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--development',type=Path,required=True)
    p.add_argument('--cases',type=Path,required=True);p.add_argument('--candidate-probe',type=Path,action='append',required=True)
    p.add_argument('--g8-probe',type=Path,action='append',required=True);p.add_argument('--out',type=Path,default=R/'analysis/selected-candidate.json')
    a=p.parse_args();v=select(a.out,a.development,a.candidate_probe,a.g8_probe,a.cases)
    print(json.dumps({'status':v['status'],'candidate':v['candidate'],'promotion':False}))
if __name__=='__main__':main()
