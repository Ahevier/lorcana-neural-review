#!/usr/bin/env python3
"""Select among the three fixed expert fits using complete development gameplay.

No fitting, inference, games, gates or deployment. CE/MSE and unguarded/pair
diagnostics are reported; only guarded safety and full-game scores select.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime,timezone
import importlib.util
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value
S=module('expert_selection_validation',HERE/'fit_validation.py')
G=module('expert_development_validation',HERE/'development_eval.py')
require,load,sha=S.require,S.load,S.sha
R=S.R

def eligibility(candidate,g8_probe,parent_games,cases):
    drops=[name for name,c in cases.items() if c['kind']=='proof'
           and candidate['probe']['rows'][name]['score']<g8_probe['rows'][name]['score']]
    score=candidate['games']['metrics']['score'];parent=parent_games['metrics']['score'];reasons=[]
    if drops:reasons.append('guarded certified-set membership below original G8 in an individual case')
    if not S.finite(score) or not score>.5:reasons.append('development score does not strictly exceed50%')
    if not S.finite(score) or not S.finite(parent) or not score>parent:
        reasons.append('development score does not strictly exceed original V6 parent')
    if candidate['identity']['bin_sha256'] in (g8_probe['identity']['bin_sha256'],parent_games['identity']['bin_sha256']):
        reasons.append('control checkpoint is not a trained candidate')
    return {'eligible':not reasons,'reasons':reasons,'guarded_proof_drop_case_ids':drops,
            'development_score_gain_over_parent':score-parent,'selection_is_strength_claim':False}

def rank_key(candidate):return candidate['games']['metrics']['score'],-candidate['passes']

def checked_games(path,expected,tasks,manifest):
    result=G.read_score(Path(path).resolve(),expected,Path(tasks).resolve(),Path(manifest).resolve())
    require(result.get('identity')==expected,'development model identity differs')
    m=result.get('metrics',{});require(m.get('games')==384 and m.get('deal_clusters')==96
        and S.finite(m.get('score')) and 0<=m['score']<=1,'all384games/96deals required')
    require(isinstance(result.get('runtime'),dict) and result['runtime'].get('critic_mode')=='candidate:self',
            'development must use actual candidate actor AND candidate critic')
    knowledge=result.get('knowledge_validation',{})
    require(knowledge.get('complete') is True and knowledge.get('knowledge_failures')==0
        and knowledge.get('replay_failures')==0 and isinstance(knowledge.get('audits'),list)
        and knowledge['audits'],'explicit complete zero-failure replay-knowledge audit required')
    evidence=result.get('evidence');require(isinstance(evidence,list) and evidence,'development evidence absent')
    S.recheck_artifacts(evidence);S.recheck_artifacts(knowledge['audits'])
    result['score_report']=S.artifact(path);return result

def select(args):
    require(S.same_path(args.run_root,R),'wrong expert run root')
    out=Path(args.out).resolve();require(not out.exists(),'refuse existing pre-gate selection')
    S.assert_gate_unopened(R);case_path=Path(args.cases).resolve()
    require(sha(case_path)==S.FIXED_CASE_SHA and sha(str(case_path)+'.manifest.json')==S.FIXED_MANIFEST_SHA,
            'fixed development case artifact changed')
    require(S.same_path(args.probe_binary,S.PROBE_BINARY) and sha(args.probe_binary)==S.PROBE_BINARY_SHA256,
            'different self-critic proof probe')
    cases_list,cases,manifest=S.read_cases(case_path)
    require(len(cases)==179 and Counter(c['kind'] for c in cases.values())=={'proof':96,'verified_teacher':83},
            'full179 fixed development cases required')
    initial=S.original_identity(args.encoder)
    original_path=manifest['actor_initialization'].get('path') or manifest['actor_initialization']['net']
    require(S.model_identity(original_path,args.encoder)==initial,'case canonical initialization differs from original V6')
    g8path=manifest['checkpoint'].get('path') or manifest['checkpoint'].get('net')
    g8identity=S.model_identity(g8path,args.encoder)
    require(g8identity['bin_sha256']==S.G8_BIN_SHA256
        and all(manifest['checkpoint'].get(k)==v for k,v in S.probe_model(g8identity).items()),'original G8 control changed')
    selector=Path(__file__).resolve();protocol=Path(args.protocol).resolve()
    require(S.same_path(protocol,R/'SELECTION.md'),'selection protocol path changed')
    selection_inputs=[selector,Path(S.__file__),Path(G.__file__),case_path,Path(str(case_path)+'.manifest.json'),
        Path(args.development_tasks),Path(args.development_manifest),protocol,R/'PLAN.md',R/'inputs/core-runtime-binding.json']
    fits=[S.read_fit(p,args.encoder,selection_inputs) for p in args.fit_result]
    require(len(fits)==3 and sorted(f['passes'] for f in fits)==[1,4,12],'all three prescribed finite fits required')
    require(len({f['identity']['net_file'] for f in fits})==3
        and all(f['initial']==initial for f in fits)
        and len({f['evidence']['corpus_summary']['sha256'] for f in fits})==1,
        'fits do not share original initialization and complete unchanged corpus')
    g8=S.read_probe_group(args.g8_probe,g8identity,cases_list,cases,case_path,manifest,
                         g8identity,initial,R,args.probe_binary)
    parent_probe=S.read_probe_group(args.initial_probe,initial,cases_list,cases,case_path,manifest,
                                   g8identity,initial,R,args.probe_binary)
    require(g8['common']==parent_probe['common'],'control probe runtime/cases differ')
    parent_games=checked_games(args.initial_games_score,initial,args.development_tasks,args.development_manifest)
    binding=S.runtime_core_binding(R/'inputs/core-runtime-binding.json',parent_games['runtime'],g8['common'],initial['graph_sha256'])
    for fit in fits:
        command=load(fit['evidence']['command']['path'])
        S.runtime_core_binding(R/'inputs/core-runtime-binding.json',parent_games['runtime'],g8['common'],initial['graph_sha256'],command)
    by_path={f['identity']['net_file']:f for f in fits};grouped={}
    for folder in args.snapshot_probe:
        wrapper=S.check_wrapper(folder,'chain_value_head_probe',R,args.probe_binary)
        identity=load(wrapper['native']/'run.json')['identity']['candidate'];path=str(Path(identity.get('path','')).resolve())
        require(path in by_path and identity==S.probe_model(by_path[path]['identity']),'probe not a prescribed candidate')
        grouped.setdefault(path,[]).append(folder)
    require(set(grouped)==set(by_path),'every finite fit needs full fixed probes')
    games={}
    for score_path in args.snapshot_games_score:
        identity=load(score_path).get('identity',{});path=str(Path(identity.get('net_file','')).resolve())
        require(path in by_path and path not in games and identity==by_path[path]['identity'],
                'development report is not a unique prescribed candidate')
        games[path]=checked_games(score_path,identity,args.development_tasks,args.development_manifest)
        require(games[path]['runtime']==parent_games['runtime'],'development runtime/settings/task identity differs')
    require(set(games)==set(by_path),'every finite fit needs complete fixed games')
    candidates=[]
    for path,fit in sorted(by_path.items(),key=lambda item:item[1]['passes']):
        probe=S.read_probe_group(grouped[path],fit['identity'],cases_list,cases,case_path,manifest,
                                g8identity,initial,R,args.probe_binary)
        require(probe['common']==g8['common'],'candidate proof runtime/cases/RNG differs')
        c={'passes':fit['passes'],'identity':fit['identity'],'fit':fit['evidence'],'probe':probe,'games':games[path]}
        c['eligibility']=eligibility(c,g8,parent_games,cases);candidates.append(c)
    eligible=[c for c in candidates if c['eligibility']['eligible']];chosen=max(eligible,key=rank_key) if eligible else None
    decision={'format':S.FORMAT,'complete':True,'valid':True,'status':'selected' if chosen else 'no_candidate',
        'candidate':chosen['identity'] if chosen else None,'selected_passes':chosen['passes'] if chosen else None,
        'selected_metrics':chosen['games']['metrics'] if chosen else None,
        'selected_eligibility':chosen['eligibility'] if chosen else None,
        'decision_written_utc':datetime.now(timezone.utc).isoformat(),'decision_before_fresh_gate':True,
        'fresh_gate_started':False,'fresh_gate_passed':False,'gameplay_strength_claim':False,
        'case_file':S.artifact(case_path),'case_manifest':S.artifact(str(case_path)+'.manifest.json'),
        'development_tasks':S.artifact(args.development_tasks),'development_manifest':S.artifact(args.development_manifest),
        'selection_source':S.artifact(selector),'selection_protocol':S.artifact(protocol),
        'probe_validation_source':S.artifact(S.__file__),'game_validation_source':S.artifact(G.__file__),
        'frozen_probe_validation_source':S.artifact(S.S.__file__),'core_runtime_binding':binding['artifact'],
        'runtime_contract':{'critic':'candidate:self','mulligan':'originalG8','sims':64},
        'actual_engine_identities':{'games':parent_games['runtime']['engine'],'probes':g8['common']['engine']},
        'cases':179,'case_counts':{'proof':96,'verified_teacher':83},
        'controls':{'original_g8':{'identity':g8identity,'probe_metrics':g8['metrics'],'probes':g8['evidence']},
                    'original_v6_parent':{'identity':initial,'probe_metrics':parent_probe['metrics'],
                        'probes':parent_probe['evidence'],'games':parent_games}},
        'candidates':[{'passes':c['passes'],'identity':c['identity'],'fit':c['fit'],'metrics':c['games']['metrics'],
            'eligibility':c['eligibility'],'games':c['games'],'probe_metrics':c['probe']['metrics'],
            'probes':c['probe']['evidence']} for c in candidates],
        'criteria':{'guarded_proof':'no individual certified-set-membership drop versus original G8',
            'development_games':'score strictly above .5 AND strictly above original V6 parent on same384games',
            'ranking':'greatest development score, then smallest pass count',
            'diagnostic_only':'CE/MSE, raw policy, unguarded proof and nonproof pair scores never select',
            'interpretation':'development selection only; separate independent gate and confirmation required'},
        'deck_mutations':False,'deck_search':False,'promotion':False,'automatic_long_run':False}
    S.assert_gate_unopened(R);require(not out.exists(),'selection output appeared during validation')
    S.recheck_artifacts(decision);out.parent.mkdir(parents=True,exist_ok=True)
    temporary=out.with_name(out.name+'.tmp');temporary.write_text(json.dumps(decision,indent=2,sort_keys=True)+'\n');temporary.replace(out)
    return decision

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('cases','encoder','initial-games-score'):p.add_argument('--'+name,type=Path,required=True)
    for name in ('fit-result','g8-probe','initial-probe','snapshot-probe','snapshot-games-score'):
        p.add_argument('--'+name,type=Path,action='append',default=[])
    p.add_argument('--probe-binary',type=Path,default=S.PROBE_BINARY)
    p.add_argument('--development-tasks',type=Path,default=R/'tasks/development/all.jsonl')
    p.add_argument('--development-manifest',type=Path,default=R/'tasks/development/manifest.json')
    p.add_argument('--protocol',type=Path,default=R/'SELECTION.md');p.add_argument('--run-root',type=Path,default=R)
    p.add_argument('--out',type=Path,default=R/'analysis/selected-candidate.json')
    a=p.parse_args();v=select(a);print(json.dumps({'status':v['status'],'selected_passes':v['selected_passes'],
        'candidate':v['candidate'],'gameplay_strength_claim':False}))
if __name__=='__main__':main()
