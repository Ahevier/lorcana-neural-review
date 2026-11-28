#!/usr/bin/env python3
"""Select an unchanged R5 actor under the declared frozen-G8 composition."""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime,timezone
import importlib.util
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path);v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v);return v
D=module('frozen_critic_development',HERE/'development_eval.py')
F,V5=D.F,D.V5
OLD=module('unchanged_expert_selection_rules',D.R5/'jobs/select_games_candidate.py')
require,load,sha,artifact=V5.require,V5.load,V5.sha,V5.artifact
R=D.R
eligibility,rank_key=OLD.eligibility,OLD.rank_key
FORMAT='lorcana-argon-frozen-critic-game-selection/1'

def checked_games(path,identity):
    value=D.read_score(path,identity,D.TASKS,D.MANIFEST)
    require(value['runtime']['critic_mode']=='originalG8','not actual frozen-G8 gameplay')
    value['score_report']=artifact(path);return value

def select(a):
    out=Path(a.out).resolve();require(not out.exists(),'refuse existing frozen-critic selection')
    V5.assert_gate_unopened(R);D.activation();prior=D.r5_result()
    case_path=Path(a.cases).resolve()
    require(sha(case_path)==F.FIXED_CASE_SHA and sha(str(case_path)+'.manifest.json')==F.FIXED_MANIFEST_SHA,
            'fixed179 development cases changed')
    cases_list,cases,manifest=F.read_cases(case_path)
    require(len(cases)==179 and Counter(c['kind'] for c in cases.values())=={'proof':96,'verified_teacher':83},
            'full unchanged179-case probe suite required')
    initial=V5.original_identity(a.encoder)
    g8=V5.model_identity(D.G8,a.encoder);require(g8['bin_sha256']==V5.G8_BIN_SHA256,'accepted G8 changed')
    fits=[V5.read_fit(c['fit']['result']['path'],a.encoder) for c in prior['candidates']]
    require(sorted(f['passes'] for f in fits)==[1,4,12] and all(f['initial']==initial for f in fits),
            'all unchanged finite independent R5 fits required')
    by_path={f['identity']['net_file']:f for f in fits};require(len(by_path)==3,'overlapping R5 fit identities')
    g8_probe=F.read_probe_group(a.g8_probe,g8,cases_list,cases,case_path,manifest,g8,initial,R,F.PROBE_BINARY)
    parent_probe=F.read_probe_group(a.initial_probe,initial,cases_list,cases,case_path,manifest,g8,initial,R,F.PROBE_BINARY)
    require(g8_probe['common']==parent_probe['common'],'control frozen-critic probe settings differ')
    parent_games=checked_games(a.initial_games_score,initial)
    binding=F.runtime_core_binding(R/'inputs/core-runtime-binding.json',parent_games['runtime'],g8_probe['common'],initial['graph_sha256'])
    groups={}
    for folder in a.snapshot_probe:
        wrapper=F.S.check_wrapper(folder,'chain_repair_probe',R,F.PROBE_BINARY)
        model=load(wrapper['native']/'run.json')['identity']['candidate'];path=str(Path(model.get('path','')).resolve())
        require(path in by_path and model==F.probe_model(by_path[path]['identity']),'probe is not an unchanged R5 fit')
        groups.setdefault(path,[]).append(folder)
    require(set(groups)==set(by_path),'every R5 fit needs full frozen-critic probes')
    games={}
    for score in a.snapshot_games_score:
        identity=load(score).get('identity',{});path=str(Path(identity.get('net_file','')).resolve())
        require(path in by_path and path not in games and identity==by_path[path]['identity'],
                'duplicate or nonprescribed development actor')
        games[path]=checked_games(score,identity)
        require(games[path]['runtime']==parent_games['runtime'],'frozen-critic gameplay runtime differs by actor')
    require(set(games)==set(by_path),'all three complete384-game candidate reports required')
    candidates=[]
    for path,fit in sorted(by_path.items(),key=lambda x:x[1]['passes']):
        probe=F.read_probe_group(groups[path],fit['identity'],cases_list,cases,case_path,manifest,g8,initial,R,F.PROBE_BINARY)
        require(probe['common']==g8_probe['common'],'candidate frozen-critic probe composition/source differs')
        c={'passes':fit['passes'],'identity':fit['identity'],'fit':fit['evidence'],'probe':probe,'games':games[path]}
        c['eligibility']=eligibility(c,g8_probe,parent_games,cases);candidates.append(c)
    eligible=[c for c in candidates if c['eligibility']['eligible']];chosen=max(eligible,key=rank_key) if eligible else None
    decision={'format':FORMAT,'complete':True,'valid':True,'status':'selected' if chosen else 'no_candidate',
        'candidate':chosen['identity'] if chosen else None,'selected_passes':chosen['passes'] if chosen else None,
        'selected_metrics':chosen['games']['metrics'] if chosen else None,
        'selected_eligibility':chosen['eligibility'] if chosen else None,
        'decision_written_utc':datetime.now(timezone.utc).isoformat(),'decision_before_fresh_gate':True,
        'fresh_gate_started':False,'fresh_gate_passed':False,'gameplay_strength_claim':False,
        'runtime_contract':{'critic':'originalG8','mulligan':'originalG8','sims':64},
        'r5_no_candidate_decision':artifact(D.R5_DECISION),'activation':artifact(R/'inputs/activation.json'),
        'core_runtime_binding':binding['artifact'],'case_file':artifact(case_path),
        'case_manifest':artifact(str(case_path)+'.manifest.json'),
        'development_tasks':artifact(D.TASKS),'development_manifest':artifact(D.MANIFEST),
        'reused_development':True,'unseen_development':False,'paired_critic_effect_selects':False,
        'selection_source':artifact(Path(__file__)),'selection_protocol':artifact(R/'SELECTION.md'),
        'development_source':artifact(Path(D.__file__)),'probe_source':artifact(Path(F.__file__)),
        'unchanged_selection_rules':artifact(Path(OLD.__file__)),
        'actual_engine_identities':{'games':parent_games['runtime']['engine'],'probes':g8_probe['common']['engine']},
        'cases':179,'case_counts':{'proof':96,'verified_teacher':83},
        'controls':{'original_g8':{'identity':g8,'probe_metrics':g8_probe['metrics'],'probes':g8_probe['evidence']},
            'original_v6_parent':{'identity':initial,'probe_metrics':parent_probe['metrics'],
                'probes':parent_probe['evidence'],'games':parent_games}},
        'candidates':[{'passes':c['passes'],'identity':c['identity'],'fit':c['fit'],'metrics':c['games']['metrics'],
            'games':c['games'],'eligibility':c['eligibility'],'probe_metrics':c['probe']['metrics'],
            'probes':c['probe']['evidence']} for c in candidates],
        'criteria':{'eligibility':'score>.5 AND>original V6 frozen-critic parent; no per-case guarded proof drop versus G8',
            'ranking':'greatest development score then smallest original R5 pass count',
            'diagnostic_only':'CE/MSE, unguarded/pair results and paired critic effect do not select',
            'qualification':'separate fresh4032-game gate and confirmation each require52% and one-sided95%lower>.5'},
        'training':False,'deck_mutations':False,'deck_search':False,'promotion':False,'automatic_long_run':False}
    V5.assert_gate_unopened(R);V5.recheck_artifacts(decision);require(not out.exists(),'selection appeared during verification')
    D.atomic(out,decision);return decision

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('cases','encoder','initial-games-score'):p.add_argument('--'+name,type=Path,required=True)
    for name in ('g8-probe','initial-probe','snapshot-probe','snapshot-games-score'):
        p.add_argument('--'+name,type=Path,action='append',default=[])
    p.add_argument('--out',type=Path,default=R/'analysis/selected-candidate.json')
    a=p.parse_args();v=select(a);print(json.dumps({'status':v['status'],'selected_passes':v['selected_passes'],
        'candidate':v['candidate'],'training':False,'promotion':False}))
if __name__=='__main__':main()
