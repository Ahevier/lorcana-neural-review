#!/usr/bin/env python3
"""Choose a finite full-policy archive using fixed development games, before gates.

Imports the frozen artifact/probe validators and the development scorer. This
module never trains, launches games, edits weights, or opens final gate results.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent

def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value

S=module('full_policy_frozen_selection',HERE/'fit_validation.py')
G=module('full_policy_development_validation',HERE/'development_eval.py')
require,load,sha=S.require,S.load,S.sha
R=S.R


def eligibility(candidate,g8_probe,initial_games,cases):
    """Only full-game score selects; proof is a per-case safety condition."""
    drops=[name for name,c in cases.items() if c['kind']=='proof'
           and candidate['probe']['rows'][name]['score']<g8_probe['rows'][name]['score']]
    score=candidate['games']['metrics']['score'];control=initial_games['metrics']['score']
    reasons=[]
    if drops:reasons.append('guarded certified-proof score below original G8')
    if not S.finite(score) or not score>.5:reasons.append('development score does not strictly exceed50%')
    if not S.finite(score) or not S.finite(control) or not score>control:
        reasons.append('development score does not strictly exceed self-critic R3 parent control')
    if candidate['identity']['bin_sha256'] in (g8_probe['identity']['bin_sha256'],initial_games['identity']['bin_sha256']):
        reasons.append('control checkpoint is not an eligible trained candidate')
    return {'eligible':not reasons,'reasons':reasons,'guarded_proof_drop_case_ids':drops,
            'development_score_gain_over_parent':score-control,
            'selection_is_strength_claim':False}


def rank_key(candidate):
    return candidate['games']['metrics']['score'],-candidate['step']


def checked_games(path,expected,tasks,manifest):
    result=G.read_score(Path(path).resolve(),expected,Path(tasks).resolve(),Path(manifest).resolve())
    require(result.get('identity')==expected,'development scorer returned different model identity')
    metrics=result.get('metrics',{})
    require(metrics.get('games')==384 and metrics.get('deal_clusters')==96
            and S.finite(metrics.get('score')) and 0<=metrics['score']<=1,
            'development scorer did not validate all384games/96deals')
    require(isinstance(result.get('runtime'),dict) and result['runtime'], 'development runtime absent')
    require(result['runtime'].get('critic_mode') == 'candidate:self',
            'development games discard learned value head with a non-self critic')
    evidence=result.get('evidence')
    require(isinstance(evidence,list) and evidence,'development scorer lacks artifact evidence')
    for item in evidence:
        require(isinstance(item,dict) and Path(item['path']).is_absolute()
                and sha(item['path'])==item['sha256'],'development evidence changed')
    result['score_report']=S.artifact(path)
    return result


def recheck_artifacts(value):
    if isinstance(value,dict):
        if isinstance(value.get('path'),str) and isinstance(value.get('sha256'),str):
            require(sha(value['path'])==value['sha256'],'validated artifact changed before decision write')
        for child in value.values():recheck_artifacts(child)
    elif isinstance(value,list):
        for child in value:recheck_artifacts(child)


def select(args):
    out=Path(args.out).resolve();require(not out.exists(),'refuse to overwrite a pre-gate selection decision')
    S.assert_gate_unopened(args.run_root)
    case_path=Path(args.cases).resolve()
    require(sha(case_path)==S.FIXED_CASE_SHA and sha(str(case_path)+'.manifest.json')==S.FIXED_MANIFEST_SHA,
            'cases are not the unchanged first-repair development artifact')
    require(S.same_path(args.probe_binary,Path(args.run_root)/'bin/chain_value_head_probe'),'self-critic proof probe path changed')
    cases_list,cases,manifest=S.read_cases(case_path)
    selector=Path(__file__).resolve();protocol=Path(args.protocol).resolve()
    fit=S.read_fit(Path(args.fit_result).resolve(),args.fit_wrapper,case_path,manifest,args.encoder,
                   args.run_root,selector,protocol)
    fit_command=load(fit['evidence']['command']['path'])
    for path in (args.development_tasks,args.development_manifest,G.__file__,S.__file__,Path(args.run_root)/'CORE_BINDING.md'):
        S.pinned(fit_command,path,'development schedule/validation sources were not pinned through fitting')
    initial=fit['initial']
    original_v6_path=manifest['actor_initialization'].get('path') or manifest['actor_initialization']['net']
    original_v6=S.model_identity(original_v6_path,args.encoder)
    g8path=manifest['checkpoint'].get('path') or manifest['checkpoint'].get('net')
    g8identity=S.model_identity(g8path,args.encoder)
    require(g8identity['bin_sha256']==S.G8_BIN_SHA256,'original G8 control changed')
    require(all(manifest['checkpoint'].get(k)==v for k,v in S.probe_model(g8identity).items()),
            'original G8 header/encoder differs from fixed case provenance')
    g8=S.read_probe_group(args.g8_probe,g8identity,cases_list,cases,case_path,manifest,
                         g8identity,original_v6,args.run_root,args.probe_binary)
    init_probe=S.read_probe_group(args.initial_probe,initial,cases_list,cases,case_path,manifest,
                                g8identity,original_v6,args.run_root,args.probe_binary)
    require(g8['common']==init_probe['common'],'control probes used different runtimes or cases')
    init_games=checked_games(args.initial_games_score,initial,args.development_tasks,args.development_manifest)
    binding=S.runtime_core_binding(Path(args.run_root)/'inputs/core-runtime-binding.json',
                                   init_games['runtime'],g8['common'],initial['graph_sha256'],fit_command)
    grouped={}
    for folder in args.snapshot_probe:
        wrapper=S.check_wrapper(folder,'chain_value_head_probe',args.run_root,args.probe_binary)
        identity=load(wrapper['native']/'run.json')['identity']['candidate']
        path=str(Path(identity.get('path','')).resolve())
        require(path in fit['snapshots'] and identity==S.probe_model(fit['snapshots'][path]['identity']),
                'probe is not an admissible archived snapshot')
        grouped.setdefault(path,[]).append(folder)
    require(set(grouped)==set(fit['snapshots']),'every finite archive needs complete fixed probes')
    game_reports={}
    for score_path in args.snapshot_games_score:
        identity=load(score_path).get('identity',{})
        path=str(Path(identity.get('net_file','')).resolve())
        require(path in fit['snapshots'] and path not in game_reports,
                'development games do not name a unique finite archived model')
        expected=fit['snapshots'][path]['identity']
        require(identity==expected,'development score header/model identity differs from archive')
        game_reports[path]=checked_games(score_path,expected,args.development_tasks,args.development_manifest)
        require(game_reports[path]['runtime']==init_games['runtime'],
                'development games used different runtime/task/settings bindings')
    require(set(game_reports)==set(fit['snapshots']),'every finite archive needs all fixed development games')
    candidates=[]
    for path,meta in fit['snapshots'].items():
        probe=S.read_probe_group(grouped[path],meta['identity'],cases_list,cases,case_path,manifest,
                                 g8identity,original_v6,args.run_root,args.probe_binary)
        require(probe['common']==g8['common'],'candidate probe runtime/source/RNG differs')
        c={'step':meta['step'],'identity':meta['identity'],'probe':probe,'games':game_reports[path]}
        c['eligibility']=eligibility(c,g8,init_games,cases);candidates.append(c)
    eligible=[c for c in candidates if c['eligibility']['eligible']]
    chosen=max(eligible,key=rank_key) if eligible else None
    decision={'format':'lorcana-argon-value-head-game-selection/1','complete':True,'valid':True,
              'status':'selected' if chosen else 'no_candidate','candidate':chosen['identity'] if chosen else None,
              'selected_step':chosen['step'] if chosen else None,
              'selected_metrics':chosen['games']['metrics'] if chosen else None,
              'selected_eligibility':chosen['eligibility'] if chosen else None,
              'decision_written_utc':datetime.now(timezone.utc).isoformat(),'decision_before_fresh_gate':True,
              'fresh_gate_started':False,'fresh_gate_passed':False,'gameplay_strength_claim':False,
              'case_file':S.artifact(case_path),'case_manifest':S.artifact(str(case_path)+'.manifest.json'),
              'development_tasks':S.artifact(args.development_tasks),'development_manifest':S.artifact(args.development_manifest),
              'selection_source':S.artifact(selector),'selection_protocol':S.artifact(protocol),
              'probe_validation_source':S.artifact(S.__file__),'game_validation_source':S.artifact(G.__file__),
              'fit':fit['evidence'],'cases':len(cases),'case_counts':dict(Counter(c['kind']for c in cases.values())),
              'controls':{'original_g8':{'identity':g8identity,'probe_metrics':g8['metrics'],'probes':g8['evidence']},
                          'parent_r3_self_critic':{'identity':initial,'probe_metrics':init_probe['metrics'],
                                                     'probes':init_probe['evidence'],'games':init_games}},
              'candidates':[{'step':c['step'],'identity':c['identity'],'metrics':c['games']['metrics'],
                             'eligibility':c['eligibility'],'games':c['games'],
                             'probe_metrics':c['probe']['metrics'],'probes':c['probe']['evidence']}for c in candidates],
              'criteria':{'guarded_proof':'no individual score below original G8',
                          'development_games':'score strictly above .5 AND strictly above R3 self-critic parent on same96deals/384games',
                          'ranking':'greatest development score, then earliest optimizer step',
                          'diagnostic_only':'value MSE/RMSE/MAE, pair score and unguarded proof improvement never select checkpoints',
                          'interpretation':'multiple-candidate development selection; fresh independent gate and confirmation establish strength'},
              'deck_mutations':False,'deck_search':False,'promotion':False,'automatic_long_run':False}
    decision['runtime_contract']={'critic':'candidate:self','mulligan':'originalG8','sims':64}
    decision['parent_lineage']=fit['parent']
    decision['core_runtime_binding']=binding['artifact']
    decision['actual_engine_identities']={'games':init_games['runtime']['engine'],'probes':g8['common']['engine']}
    S.assert_gate_unopened(args.run_root);require(not out.exists(),'selection output appeared while validating')
    recheck_artifacts(decision)
    out.parent.mkdir(parents=True,exist_ok=True);temp=out.with_name(out.name+'.tmp')
    temp.write_text(json.dumps(decision,indent=2,sort_keys=True)+'\n');temp.replace(out);return decision


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('fit-result','fit-wrapper','cases','encoder','probe-binary','initial-games-score'):
        p.add_argument('--'+name,type=Path,required=True)
    for name in ('g8-probe','initial-probe','snapshot-probe','snapshot-games-score'):
        p.add_argument('--'+name,type=Path,action='append',default=[])
    p.add_argument('--development-tasks',type=Path,default=R/'tasks/development/all.jsonl')
    p.add_argument('--development-manifest',type=Path,default=R/'tasks/development/manifest.json')
    p.add_argument('--protocol',type=Path,default=R/'SELECTION.md')
    p.add_argument('--run-root',type=Path,default=R)
    p.add_argument('--out',type=Path,default=R/'analysis/selected-candidate.json')
    a=p.parse_args();result=select(a)
    print(json.dumps({'status':result['status'],'selected_step':result['selected_step'],
                      'candidate':result['candidate'],'gameplay_strength_claim':False}))

if __name__=='__main__':main()
