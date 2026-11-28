"""Training-mined interaction hypotheses and downstream matched 2×2 audits.

No card recipes, tournament inputs, evaluator outcomes, or external engines are
used to nominate pairs. A positive factorial effect is conditional on these
particular legal substitutions and frozen pilots; it is not proof of a rules
combo or an equally strong replacement deck. Reports never update a learner.
"""
from collections import Counter,defaultdict
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import random
import time

from experiment_core import BudgetExceeded,_deadlines,acting_seat,public_card_definitions,run_game
from experiment_features import action_signature


PROTOCOL='training-mined-matched-interaction-v1'
CELLS=('11','10','01','00')


def _hash(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),
                                    ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def _positive(value,name):
    if type(value) is not int or value<1:
        raise ValueError(name+' must be a positive integer.')
    return value


def _training_steps(cards,episode):
    rows=[]
    for index,step in enumerate(episode.get('steps',[])):
        view=step.get('view');choice=step.get('action_index')
        if not isinstance(view,dict) or type(choice) is not int or not 0<=choice<len(view.get('legal_actions',[])):
            raise ValueError('A training decision must be observed among its legal choices.')
        if view.get('seat')!=episode.get('seat',view.get('seat')):
            raise ValueError('Interaction mining accepts only the episode player decisions.')
        action=view['legal_actions'][choice]
        signature=action_signature(cards,view,choice)
        primary=signature.get('acting_card') or signature.get('source_card')
        observation=view['observation']
        if not primary and action['kind'] in {'resolve','resolve_action'}:
            queue=observation.get('pending',[]) if action['kind']=='resolve_action' else observation.get('bag',[])
            qindex=0 if action['kind']=='resolve_action' else action.get('index',0)
            if type(qindex) is int and 0<=qindex<len(queue):
                primary=queue[qindex].get('card')
        own_board={b['uid']:b['card'] for b in observation['players'][view['seat']]['board']}
        sources=[action.get('source')]+list(action.get('sources',[]))
        targets=[action.get('target')]+list(action.get('targets',[]))
        rows.append({'index':index,'action':action,'signature':signature,'primary':primary,
                     'own_source_cards':{own_board[uid] for uid in sources if uid in own_board},
                     'own_target_cards':{own_board[uid] for uid in targets if uid in own_board}})
    return rows


def mine_interaction_candidates(cards,training_episodes,max_pairs=8,min_support=2,deck=None):
    """Rank observed reference chains before nearby own-action co-occurrences.

    Support counts distinct completed own winning episodes, not repeated loops
    inside one episode. These are hypotheses; adjacency is not causal proof.
    """
    _positive(max_pairs,'max_pairs');_positive(min_support,'min_support')
    episodes=list(training_episodes);source_hash=_hash(episodes)
    deck_set=set(deck) if deck is not None else None
    pairs={};used=set();winning=0
    for episode in episodes:
        if episode.get('split','training')!='training':
            raise ValueError('Held-out episodes cannot nominate training hypotheses.')
        if episode.get('won') is not True or episode.get('reward',1)!=1:
            continue
        eid=_hash(episode)
        if eid in used:
            continue
        used.add(eid);winning+=1
        own=set(episode.get('deck',[]))
        if own-cards.keys():
            raise ValueError('Training deck contains an unknown card.')
        rows=_training_steps(cards,episode)
        local={}
        def nominate(first,second,kind,indices):
            if first==second or first not in own or second not in own:
                return
            key=tuple(sorted((first,second)))
            if deck_set is not None and not set(key)<=deck_set:
                return
            evidence={'kind':kind,'step_indices':indices,
                      'action_kinds':[rows[i]['action']['kind'] for i in indices]}
            local.setdefault(key,[]).append(evidence)
        for row in rows:
            members=row['own_source_cards']|({row['primary']} if row['primary'] else set())
            for first in sorted(members):
                for second in sorted(members):
                    if first<second:
                        nominate(first,second,'within_observed_own_source_action',[row['index']])
            if row['primary']:
                for target in row['own_target_cards']:
                    nominate(row['primary'],target,'observed_own_target_reference',[row['index']])
        for index,current in enumerate(rows):
            for previous in rows[max(0,index-3):index]:
                first,second=previous['primary'],current['primary']
                if not first or not second:
                    continue
                previous_targets={previous['action'].get('target')}|set(previous['action'].get('targets',[]))
                next_sources={current['action'].get('source')}|set(current['action'].get('sources',[]))
                if (previous_targets&next_sources)-{None}:
                    kind='observed_target_to_next_source_reference'
                elif second in previous['own_target_cards']:
                    kind='observed_target_card_to_later_action'
                else:
                    kind='nearby_own_action_cooccurrence'
                nominate(first,second,kind,[previous['index'],index])
        for key,evidence in local.items():
            item=pairs.setdefault(key,{'cards':list(key),'support':0,'reference_chain_support':0,
                                       'occurrences':0,'evidence':[]})
            item['support']+=1;item['occurrences']+=len(evidence)
            item['reference_chain_support']+=int(any(e['kind']!='nearby_own_action_cooccurrence' for e in evidence))
            item['evidence'].extend({'episode_sha256':eid,**e} for e in evidence[:3])
            item['evidence']=item['evidence'][:12]
    ranked=sorted((item for item in pairs.values() if item['support']>=min_support),
                  key=lambda item:(-item['reference_chain_support'],-item['support'],-item['occurrences'],item['cards']))
    return [{**item,'id':'pair:'+_hash(item['cards'])[:16],
             'source':'own_completed_winning_training_episodes','training_source_sha256':source_hash,
             'completed_winning_episodes':winning,'minimum_support':min_support,
             'interpretation':'Observed references/co-occurrences nominate a hypothesis; they do not establish causality.'}
            for item in ranked[:max_pairs]]


def _deck(engine,deck):
    if not isinstance(deck,(list,tuple)) or any(not isinstance(cid,str) for cid in deck):
        raise ValueError('A deck must be a sequence of public card IDs.')
    result=sorted(engine.canonical_card_id(cid) for cid in deck)
    errors=engine.validate_deck(result)
    if errors:
        raise ValueError('Illegal interaction-audit deck: '+'; '.join(errors))
    return result


def construct_ablation_decks(engine,deck,pair,seed=0,max_attempts=128):
    """Remove every copy of A/B with independently sampled legal controls.

    Controls share exact printed ink types, card type and inkability; among
    available capacity they minimize printed-cost distance. This matching is
    not an assertion that replacement cards have equal strategic strength.
    """
    original=_deck(engine,deck)
    if len(pair)!=2 or len(set(pair))!=2 or not set(pair)<=set(original):
        raise ValueError('An ablation needs two distinct cards present in the generated deck.')
    pair=sorted(engine.canonical_card_id(cid) for cid in pair)
    counts=Counter(original);base=[cid for cid in original if cid not in pair]
    cards=engine.cards;rng=random.Random(seed)
    for _ in range(max_attempts):
        capacity=Counter(base);replacements={};matches=[]
        possible=True
        for cid in rng.sample(pair,len(pair)):
            source=cards[cid];replacement=[]
            for _copy in range(counts[cid]):
                pool=[other for other,card in sorted(cards.items()) if other not in pair and capacity[other]<4
                      and set(card['colors'])==set(source['colors']) and card['type']==source['type']
                      and bool(card.get('inkable',False))==bool(source.get('inkable',False))]
                if not pool:
                    possible=False;break
                distance=min(abs(cards[other]['cost']-source['cost']) for other in pool)
                selected=rng.choice([other for other in pool if abs(cards[other]['cost']-source['cost'])==distance])
                replacement.append(selected);capacity[selected]+=1
                matches.append({'removed':cid,'replacement':selected,'cost_distance':distance})
            replacements[cid]=replacement
            if not possible:break
        if not possible:
            continue
        first,second=pair
        variants={}
        for cell in CELLS:
            variants[cell]=sorted(base+( [first]*counts[first] if cell[0]=='1' else replacements[first])+
                                      ( [second]*counts[second] if cell[1]=='1' else replacements[second]))
        if all(not engine.validate_deck(variant) for variant in variants.values()):
            return {'cards':pair,'removed_counts':{cid:counts[cid] for cid in pair},
                    'replacements':replacements,'matches':matches,'decks':variants,
                    'composition_sha256':{cell:_hash(variant) for cell,variant in variants.items()},
                    'control_scope':'Same printed ink/type/inkability and nearest cost; strategic neutrality is not established.'}
    raise ValueError('No fully legal same-ink matched replacement quartet could be constructed.')


def verify_legal_replay(engine,decks,record,seed,starting_player,deadline_unix=None):
    """Recreate the entire legal action path without consulting a pilot."""
    try:
        remaining=None if deadline_unix is None else deadline_unix-time.time()
        if remaining is not None and remaining<=0:
            raise BudgetExceeded('authorized_deadline','replay_not_started')
        # Unlike a game-prefix cap, expiry during replay must interrupt the
        # reconstruction itself, including an expensive new_game/step call.
        with _deadlines(remaining,None,'authorized_deadline','replay'):
            runtime=record.get('runtime',{})
            if runtime.get('catalog_sha256',engine.catalog.get('catalog_sha256'))!=engine.catalog.get('catalog_sha256'):
                raise ValueError('Recorded catalog disagrees with the replay catalog.')
            recorded_actions=record.get('action_trace_sha256')
            if recorded_actions is not None and recorded_actions!=_hash(record.get('action_trace',[])):
                raise ValueError('Recorded action-trace checksum mismatch.')
            state=engine.new_game(decks,seed,starting_player)
            for row in record.get('action_trace',[]):
                choices=engine.legal_actions(state);index=row['index']
                if row['seat']!=acting_seat(state) or type(index) is not int or not 0<=index<len(choices) or choices[index]!=row['action']:
                    raise ValueError('Recorded action or index disagrees with legal replay.')
                state=engine.step(state,row['action'],check_legal=True)
            digest=engine.replay_digest(state)
            if digest!=record.get('replay_sha256'):
                raise ValueError('Deterministic final replay digest mismatch.')
            completed=record['status']=='completed'
            if completed!=(state.winner is not None) or completed and state.winner!=record.get('winner'):
                raise ValueError('Recorded terminal outcome disagrees with replay.')
            return {'verified':True,'legal_actions_checked':len(record.get('action_trace',[])),
                    'replay_sha256':digest,'winner':state.winner,'terminal':state.winner is not None,
                    'lore':[player.lore for player in state.players],'turn':state.turn}
    except BudgetExceeded as exc:
        return {'verified':False,'truncated':True,'stop_reason':'authorized_deadline','stage':exc.stage}
    except Exception as exc:
        return {'verified':False,'error':type(exc).__name__+': '+str(exc)[:500]}


def _percentile(values,fraction):
    index=(len(values)-1)*fraction;low=int(index);high=math.ceil(index)
    return values[low]+(values[high]-values[low])*(index-low)


def _interval(values,seed,resamples):
    if len(values)<2 or resamples<1:
        return None
    rng=random.Random(seed);n=len(values)
    means=sorted(sum(values[rng.randrange(n)] for _ in range(n))/n for _ in range(resamples))
    return [_percentile(means,.025),_percentile(means,.975)]


def summarize_interaction(records,seed=0,bootstrap_samples=2000,min_independent_seeds=8):
    """Factorial delta with seed-cluster uncertainty, never weakened-deck wins."""
    _positive(bootstrap_samples,'bootstrap_samples');_positive(min_independent_seeds,'min_independent_seeds')
    quartets=defaultdict(dict)
    for row in records:
        key=(row['replacement_set'],row['seed'],row['starting_player'])
        if row['cell'] in quartets[key]:
            raise ValueError('Duplicate factorial cell would inflate evidence.')
        quartets[key][row['cell']]=row
    deltas=[];exploratory=[];excluded=[]
    for key,cells in sorted(quartets.items()):
        valid=set(cells)==set(CELLS) and all(row['replay']['verified'] for row in cells.values())
        if valid and all('lore' in row['replay'] for row in cells.values()):
            lore={cell:row['replay']['lore'][0]-row['replay']['lore'][1] for cell,row in cells.items()}
            exploratory.append(lore['11']-lore['10']-lore['01']+lore['00'])
        if not valid or any(row['status']!='completed' for row in cells.values()):
            excluded.append({'replacement_set':key[0],'seed':key[1],'starting_player':key[2],
                             'reason':'Incomplete, unresolved, errored or unverified matched quartet.'})
            continue
        wins={cell:int(row['winner']==0) for cell,row in cells.items()}
        deltas.append({'replacement_set':key[0],'seed':key[1],'starting_player':key[2],
                       'delta':wins['11']-wins['10']-wins['01']+wins['00'],
                       'A_effect_with_B':wins['11']-wins['01'],
                       'B_effect_with_A':wins['11']-wins['10'],'wins':wins})
    clusters=defaultdict(list)
    for row in deltas:clusters[row['seed']].append(row['delta'])
    means=[sum(values)/len(values) for _,values in sorted(clusters.items())]
    estimate=sum(means)/len(means) if means else None
    interval=_interval(means,seed,bootstrap_samples)
    sets=sorted({row['replacement_set'] for row in records})
    distinct_controls={row.get('control_set_sha256','explicit-set:'+str(row['replacement_set'])) for row in records}
    roles=defaultdict(set)
    for row in records:roles[row['seed']].add(row['starting_player'])
    by_set={str(replica):sum(row['delta'] for row in deltas if row['replacement_set']==replica)/
            sum(row['replacement_set']==replica for row in deltas)
            for replica in sets if any(row['replacement_set']==replica for row in deltas)}
    marginal_a=sum(row['A_effect_with_B'] for row in deltas)/len(deltas) if deltas else None
    marginal_b=sum(row['B_effect_with_A'] for row in deltas)/len(deltas) if deltas else None
    reasons=[]
    if len(clusters)<min_independent_seeds:reasons.append('Too few independent hidden-seed clusters.')
    if len(distinct_controls)<2:reasons.append('Fewer than two distinct replacement compositions.')
    if excluded:reasons.append('Some matched quartets are incomplete; complete-case estimates may be selected.')
    if any(value!={0,1} for value in roles.values()):reasons.append('Starting-player roles are not counterbalanced for every seed.')
    status='inconclusive'
    if not reasons and interval is not None:
        if interval[0]>0 and marginal_a>0 and marginal_b>0 and all(value>0 for value in by_set.values()):
            status='positive_interaction_evidence_under_substitutions'
        elif interval[1]<0:
            status='negative_interaction_evidence_under_substitutions'
        elif interval[0]<=0<=interval[1]:
            reasons.append('The paired interval includes zero.')
        else:
            reasons.append('Positive interaction is not supported consistently by both main effects and controls.')
    return {'status':status,'primary_metric':'completed_match_win_for_seat0',
            'formula':'Y11 - Y10 - Y01 + Y00','interaction_delta':estimate,
            'A_effect_with_B':marginal_a,'B_effect_with_A':marginal_b,
            'matched_quartets':len(quartets),'complete_quartets':len(deltas),'excluded_quartets':excluded,
            'independent_seed_clusters':len(clusters),'replacement_set_deltas':by_set,
            'distinct_replacement_compositions':len(distinct_controls),
            'uncertainty':{'method':'bootstrap of hidden-seed cluster means; roles and replacement sets stay together',
                'confidence':.95,'interval':interval,'resamples':bootstrap_samples,
                'minimum_independent_seeds':min_independent_seeds,
                'scope':'Complete legal-replay quartets only; no win imputation for unresolved games.'},
            'exploratory_lore_difference_interaction':sum(exploratory)/len(exploratory) if exploratory else None,
            'lore_scope':'Descriptive endpoint only, including capped games; never treated as evidence of winning synergy.',
            'inconclusive_reasons':reasons,'matched_outcomes':deltas,
            'interpretation':'A factorial effect is scale-, opponent-, pilot- and substitution-specific. Ordinary deck weakening, adjacency, or higher original win rate alone is not a demonstrated interaction or rules combo.'}


def _blocks(seed_blocks):
    result=[]
    for value in seed_blocks:
        if type(value) is int:
            result.extend({'seed':value,'starting_player':start} for start in (0,1))
        elif isinstance(value,dict) and type(value.get('seed')) is int and type(value.get('starting_player')) is int and value['starting_player'] in (0,1):
            result.append({'seed':value['seed'],'starting_player':value['starting_player']})
        else:
            raise ValueError('Seed blocks must be integers or explicit seed/starting-player records.')
    keys=[(row['seed'],row['starting_player']) for row in result]
    if not result or len(keys)!=len(set(keys)):
        raise ValueError('Nonempty, nonduplicated reserved seed blocks are required.')
    return result


def _sources(engine):
    from search import implementation_hashes
    folder=Path(__file__).resolve().parent
    names=['interaction_audit.py','experiment_core.py','experiment_features.py','experiment_programs.py','experiment_models.py']
    return {'catalog_sha256':engine.catalog.get('catalog_sha256'),
            'catalog_content_sha256':_hash(engine.catalog),
            'implementation_sha256':{**implementation_hashes(),
                **{name:hashlib.sha256((folder/name).read_bytes()).hexdigest() for name in names if (folder/name).exists()}}}


def run_interaction_audit(engine,deck,pilot_factory,opponent_deck,opponent_factory,
                          seed_blocks,output=None,training_episodes=None,candidates=None,
                          replacements_per_pair=2,max_pairs=2,min_support=2,analysis_seed=0,
                          policy_seed=0,max_actions=1200,max_turns=100,
                          bootstrap_samples=2000,min_independent_seeds=8,runner=run_game,
                          runner_limits=None,deadline_unix=None):
    """Downstream only: reserve fresh seed blocks before calling this function.

    Factories receive public cards, their own exact composition and a pilot RNG
    seed independent of the hidden shuffle seed. No update/end callbacks occur.
    ``output`` is a directory containing report.json and compact legal replays.
    """
    _positive(replacements_per_pair,'replacements_per_pair');_positive(max_pairs,'max_pairs')
    if deadline_unix is not None and (type(deadline_unix) not in {float,int} or not math.isfinite(deadline_unix)):
        raise ValueError('The audit deadline must be a finite Unix timestamp.')
    def expired():return deadline_unix is not None and time.time()>=deadline_unix
    blocks=_blocks(seed_blocks);original=_deck(engine,deck);opponent=_deck(engine,opponent_deck)
    cards=public_card_definitions(engine);limits=dict(runner_limits or {})
    if set(limits)-{'max_wall_seconds','max_cpu_seconds','decision_wall_seconds'}:
        raise ValueError('Unsupported interaction-audit runner limit.')
    mined=None
    if training_episodes is not None:
        mined=mine_interaction_candidates(cards,training_episodes,max_pairs=max_pairs,min_support=min_support,deck=original)
    selected=deepcopy(candidates) if candidates is not None else mined
    if selected is None:
        raise ValueError('Supply own training episodes or their mined candidate records.')
    for candidate in selected:
        if (candidate.get('source')!='own_completed_winning_training_episodes' or not candidate.get('training_source_sha256')
                or candidate.get('support',0)<1 or len(candidate.get('cards',[]))!=2):
            raise ValueError('Candidates need provenance from automatic own-win training mining.')
        if mined is not None and candidate['cards'] not in [row['cards'] for row in mined]:
            raise ValueError('Candidate was not nominated by the supplied training evidence.')
    selected=selected[:max_pairs]
    destination=Path(output) if output is not None else None
    if destination:(destination/'replays').mkdir(parents=True,exist_ok=True)
    report={'protocol':PROTOCOL,'visibility':'heldout_downstream_only','feedback_to_learner':False,
            'nomination_source':'own completed winning training episodes only','sources':_sources(engine),
            'original_deck':original,'opponent_deck':opponent,'reserved_seed_blocks':blocks,
            'config':{'replacements_per_pair':replacements_per_pair,'max_pairs':max_pairs,
                'analysis_seed':analysis_seed,'policy_seed':policy_seed,'max_actions':max_actions,
                'max_turns':max_turns,'runner_limits':limits,'bootstrap_samples':bootstrap_samples,
                'min_independent_seeds':min_independent_seeds,'deadline_unix':deadline_unix},'pairs':[]}
    deadline_reached=False
    for pair_index,candidate in enumerate(selected):
        planned=[{'pair_index':pair_index,'replacement_set':replica,'block_index':block_index,
                  **block,'cell':cell} for replica in range(replacements_per_pair)
                 for block_index,block in enumerate(blocks) for cell in CELLS]
        pair_report={'candidate':candidate,'replacement_sets':[],'records':[],'unavailable_controls':[],
                     'planned_slots':planned}
        for replica in range(replacements_per_pair):
            if expired():deadline_reached=True;break
            replacement_seed=int(_hash([PROTOCOL,analysis_seed,pair_index,replica])[:16],16)
            try:
                controls=construct_ablation_decks(engine,original,candidate['cards'],replacement_seed)
            except ValueError as exc:
                pair_report['unavailable_controls'].append({'replacement_set':replica,'reason':str(exc)})
                continue
            pair_report['replacement_sets'].append({'replacement_set':replica,**controls})
            control_hash=_hash({cell:controls['composition_sha256'][cell] for cell in ('10','01','00')})
            for block_index,block in enumerate(blocks):
                if expired():deadline_reached=True;break
                # Index-based policy randomness is unrelated to hidden shuffle
                # seed values; all cells reset exactly the same pilot RNGs.
                pseed=policy_seed+pair_index*100000+replica*1000+block_index*2
                for cell in CELLS:
                    if expired():deadline_reached=True;break
                    decks=[controls['decks'][cell],opponent]
                    pilots=[deepcopy(pilot_factory(deepcopy(cards),list(decks[0]),pseed)),
                            deepcopy(opponent_factory(deepcopy(cards),list(opponent),pseed+1))]
                    for pilot in pilots:
                        if not callable(getattr(pilot,'choose',None)):
                            raise TypeError('A frozen pilot factory must produce a choose(view) pilot.')
                    if expired():deadline_reached=True;break
                    game_limits=dict(limits)
                    if deadline_unix is not None:
                        remaining=max(0.,deadline_unix-time.time())
                        cap=game_limits.get('max_wall_seconds')
                        game_limits['max_wall_seconds']=remaining if cap is None else min(cap,remaining)
                    result=runner(engine,decks,pilots,seed=block['seed'],starting_player=block['starting_player'],
                                  max_actions=max_actions,max_turns=max_turns,learn=False,**game_limits)
                    proof=verify_legal_replay(engine,decks,result,block['seed'],block['starting_player'],deadline_unix)
                    if proof.get('stop_reason')=='authorized_deadline':deadline_reached=True
                    artifact={'protocol':PROTOCOL,'decks':decks,'seed':block['seed'],'starting_player':block['starting_player'],
                              'action_trace':result.get('action_trace',[]),'replay_sha256':result.get('replay_sha256'),
                              'runtime':result.get('runtime',{}),'status':result['status'],'winner':result.get('winner'),
                              'legal_replay':proof}
                    row={'replacement_set':replica,**block,'cell':cell,'deck_sha256':controls['composition_sha256'][cell],
                         'control_set_sha256':control_hash,
                         'status':result['status'],'winner':result.get('winner'),'actions':result.get('actions',0),
                         'turns':result.get('turns',0),'replay':proof,'replay_artifact_sha256':_hash(artifact),
                         'action_trace_sha256':_hash(result.get('action_trace',[])),
                         'recorded_action_trace_sha256':result.get('action_trace_sha256'),
                         'faults':result.get('faults',{}),'error':result.get('error'),
                         'stop_reason':result.get('budget',{}).get('stop_reason')}
                    if destination:
                        name=f'pair-{pair_index}-replacement-{replica}-block-{block_index}-{cell}.json'
                        path=destination/'replays'/name
                        path.write_text(json.dumps(artifact,sort_keys=True,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
                        row['replay_artifact_path']=str(path)
                        row['replay_artifact_file_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
                    else:
                        row['replay_artifact']=artifact
                    pair_report['records'].append(row)
        attempted={(row['replacement_set'],row['seed'],row['starting_player'],row['cell']) for row in pair_report['records']}
        pair_report['missing_planned_slots']=[{**slot,'reason':'authorized_deadline' if deadline_reached else 'unavailable_legal_controls'}
            for slot in planned if (slot['replacement_set'],slot['seed'],slot['starting_player'],slot['cell']) not in attempted]
        pair_report['summary']=summarize_interaction(pair_report['records'],analysis_seed+pair_index,
                                                     bootstrap_samples,min_independent_seeds)
        if pair_report['unavailable_controls']:
            pair_report['summary']['status']='inconclusive'
            pair_report['summary']['inconclusive_reasons'].append('Some planned legal replacement sets were unavailable.')
        if pair_report['missing_planned_slots'] or any(row['replay'].get('truncated') for row in pair_report['records']):
            pair_report['summary']['status']='inconclusive'
            pair_report['summary']['inconclusive_reasons'].append('The predeclared audit was truncated or has unstarted planned game slots.')
        report['pairs'].append(pair_report)
    records=[row for pair in report['pairs'] for row in pair['records']]
    missing=[slot for pair in report['pairs'] for slot in pair['missing_planned_slots']]
    report['truncated']=deadline_reached
    report['stop_reason']='authorized_deadline' if deadline_reached else None
    report['missing_planned_slots']=missing
    report['totals']={'pairs_nominated':len(selected),'games_planned':sum(len(pair['planned_slots']) for pair in report['pairs']),
        'games_attempted':len(records),'games_not_started':len(missing),
        'games_completed':sum(row['status']=='completed' for row in records),
        'games_unresolved':sum(row['status']=='unresolved' for row in records),
        'games_errors':sum(row['status']=='error' for row in records),
        'legal_replays_verified':sum(row['replay']['verified'] for row in records)}
    report['claim_limit']='Automatic hypotheses plus substitution-specific factorial tests; no meta-deck discovery, causal rules-combo proof, or learner feedback.'
    report['multiple_comparisons']='Intervals are exploratory and unadjusted across nominated pairs; independent preregistered confirmation is needed.'
    report['report_content_sha256']=_hash(report)
    if destination:
        path=destination/'report.json';temporary=destination/'report.json.tmp'
        temporary.write_text(json.dumps(report,sort_keys=True,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
        temporary.replace(path)
    return report
