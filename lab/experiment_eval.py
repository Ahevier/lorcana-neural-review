"""Held-out, seed-paired evaluation of independent pilots and deck builders.

Inputs are public card definitions, generated legal decks, frozen checkpoints,
and factories ``(cards, own_deck, pilot_seed) -> pilot``. This module never opens
benchmark/evaluation inputs, trains agents, or returns private game views. Its
output is a report for the experiment coordinator, not feedback to a trainer.
"""
from collections import Counter
from copy import deepcopy
import hashlib
import json
import math
import random
import re


PROTOCOL_VERSION='paired-factorial-evaluation-v1'
_ID=re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,119}$')
_Z95=1.959963984540054


def _hash(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def _seed(master,*parts):
    return int(_hash([PROTOCOL_VERSION,master,*parts])[:16],16)


def _identifier(value,kind):
    if not isinstance(value,str) or not _ID.fullmatch(value):
        raise ValueError(f'{kind} must be a short public identifier.')
    return value


def _positive_int(value,name,zero=False):
    if type(value) is not int or value<(0 if zero else 1):
        raise ValueError(f'{name} must be a {"nonnegative" if zero else "positive"} integer.')
    return value


def _deck(engine,value):
    if isinstance(value,dict):
        if any(type(n) is not int or n<0 for n in value.values()):
            raise ValueError('Deck counts must be nonnegative integers.')
        value=[cid for cid,n in value.items() for _ in range(n)]
    if not isinstance(value,(list,tuple)) or any(not isinstance(cid,str) for cid in value):
        raise ValueError('A deck must contain public card IDs.')
    result=sorted(engine.canonical_card_id(cid) for cid in value)
    if engine.validate_deck(result):
        raise ValueError('An evaluation deck is unsupported or illegal.')
    return result


def _budget(value):
    """Only numeric resource totals are reportable; arbitrary blobs stay out."""
    if value is None:
        return {}
    if not isinstance(value,dict):
        raise ValueError('Candidate budget must be a dictionary of resource totals.')
    result={}
    for key,number in value.items():
        if (isinstance(key,str) and _ID.fullmatch(key) and type(number) in (int,float)
                and math.isfinite(number) and number>=0):
            result[key]=number
    return result


def _frozen(factory,cards,deck,seed):
    # The factory receives public definitions and its own deck only. It never
    # receives an Engine, a hidden game seed, a rival deck, or a match outcome.
    original=factory(deepcopy(cards),list(deck),seed)
    pilot=deepcopy(original)
    if pilot is original or not callable(getattr(pilot,'choose',None)):
        raise TypeError('A pilot factory must produce a clonable choose(view) pilot.')
    return pilot


def _checkpoint(candidate,cards,seed):
    for name in ('checkpoint','snapshot'):
        if name in candidate:
            return _hash(candidate[name]),'provided_'+name
    pilot=_frozen(candidate['pilot_factory'],cards,candidate['deck'],seed)
    snapshot=getattr(pilot,'snapshot',None)
    if not callable(snapshot):
        raise ValueError('A candidate needs a checkpoint or a JSON snapshot() method.')
    return _hash(snapshot()),'factory_snapshot_on_builder_deck'


def planned_game_count(candidate_count,deck_bank_size,opponent_count,blocks):
    """Full factorial, builder control, pilot bank and its reference control."""
    for name,value in [('candidate_count',candidate_count),('deck_bank_size',deck_bank_size),
                       ('opponent_count',opponent_count),('blocks',blocks)]:
        _positive_int(value,name)
    n=candidate_count
    return 2*blocks*opponent_count*(n*n+n+deck_bank_size*(n+1))


def wilson_interval(wins,games):
    """Descriptive game-level 95% interval; paired games are not independent."""
    if not games:
        return None
    rate=wins/games;z2=_Z95*_Z95;denominator=1+z2/games
    center=(rate+z2/(2*games))/denominator
    radius=_Z95*math.sqrt(rate*(1-rate)/games+z2/(4*games*games))/denominator
    return [max(0.0,center-radius),min(1.0,center+radius)]


def _percentile(values,fraction):
    position=(len(values)-1)*fraction;low=int(position);high=math.ceil(position)
    return values[low]+(values[high]-values[low])*(position-low)


def _block_interval(values,seed,resamples):
    if len(values)<2 or not resamples:
        return None
    rng=random.Random(seed);n=len(values)
    samples=sorted(sum(values[rng.randrange(n)] for _ in range(n))/n for _ in range(resamples))
    return [_percentile(samples,0.025),_percentile(samples,0.975)]


def _block_rates(records):
    buckets={}
    for row in records:
        buckets.setdefault(row['block'],[]).append(int(row['win']))
    return {key:sum(rows)/len(rows) for key,rows in sorted(buckets.items())}


def _score(records,seed,resamples,profiles=True):
    counts=Counter(row['status'] for row in records)
    attempted=len(records);completed=counts['completed'];wins=sum(row['win'] for row in records)
    losses=sum(row['loss'] for row in records);draws=completed-wins-losses
    rates=_block_rates(records)
    score={
        'games_attempted':attempted,'games_completed':completed,
        'games_unresolved':counts['unresolved'],'games_errors':counts['error'],
        'wins':wins,'losses':losses,'draws':draws,
        'conservative_win_rate':wins/attempted if attempted else None,
        'resolved_win_rate':wins/completed if completed else None,
        'completion_rate':completed/attempted if attempted else None,
        'by_starting_role':{},
        'uncertainty':{
            'method':'paired_seed_block_bootstrap','confidence':0.95,
            'unit':'seed block containing both starting roles and all scheduled matchups',
            'scope':'conservative wins per attempted game; errors and unresolved games are nonwins',
            'blocks':len(rates),'resamples':resamples,
            'interval':_block_interval(list(rates.values()),seed,resamples),
            'limitation':'No block interval with fewer than two independent seed blocks.',
            'descriptive_game_wilson_interval':wilson_interval(wins,attempted),
            'wilson_scope':'Game-level descriptive bound; does not account for within-block dependence.',
        },
        'actions':sum(row['actions'] for row in records),
        'turns':sum(row['turns'] for row in records),
        'error_kinds':dict(sorted(Counter(row['error_kind'] for row in records if row['status']=='error').items())),
    }
    for role in ('first','second'):
        rows=[r for r in records if r['starting_role']==role]
        score['by_starting_role'][role]={'attempted':len(rows),'completed':sum(r['status']=='completed' for r in rows),
                                       'wins':sum(r['win'] for r in rows)}
    if profiles:
        score['matchup_profiles']={name:_score([r for r in records if r['opponent']==name],
                                              _seed(seed,'profile',name),resamples,False)
                                   for name in sorted({r['opponent'] for r in records})}
    return score


def _improvement(records,control,seed,resamples,budget,pairing='identical hidden game seeds within each matched matchup and starting role'):
    actual=_block_rates(records);baseline=_block_rates(control)
    if actual.keys()!=baseline.keys():
        raise ValueError('Paired comparison needs the same seed blocks.')
    deltas=[actual[key]-baseline[key] for key in actual]
    delta=sum(deltas)/len(deltas) if deltas else None
    return {'conservative_rate_delta':delta,
            'paired_seed_block_interval':_block_interval(deltas,seed,resamples),
            'confidence':0.95,'blocks':len(deltas),
            'pairing':pairing,
            'scope':'Paired difference of conservative win rates; all attempted games included.',
            'per_budget_unit':{key:delta/value if delta is not None and value>0 else None
                               for key,value in budget.items()}}


def _normal_result(raw,candidate_seat):
    if not isinstance(raw,dict) or raw.get('status') not in {'completed','unresolved','error'}:
        return {'status':'error','win':False,'loss':False,'error_kind':'invalid_runner_result','actions':0,'turns':0}
    status=raw['status'];winner=raw.get('winner')
    if status=='completed' and winner is not None and (type(winner) is not int or winner not in (0,1)):
        status='error'
    # Deliberately whitelist fields. Episodes, observations, raw error strings,
    # actions, traces, hidden hands, checkpoint contents, and replay blobs never
    # cross the report boundary.
    return {'status':status,'win':status=='completed' and winner==candidate_seat,
            'loss':status=='completed' and winner is not None and winner!=candidate_seat,
            'error_kind':'runner_reported_error' if status=='error' else None,
            'actions':raw.get('actions',0) if type(raw.get('actions',0)) is int and raw.get('actions',0)>=0 else 0,
            'turns':raw.get('turns',0) if type(raw.get('turns',0)) is int and raw.get('turns',0)>=0 else 0}


def evaluate(engine,candidates,reference_pilot_factory,*,seed=1_000_000,blocks=2,
             deck_bank=None,deck_bank_size=2,opponents=None,max_actions=1200,max_turns=100,
             max_games=None,max_wall_seconds=120.,max_cpu_seconds=120.,runner=None,bootstrap_samples=1000):
    """Evaluate a complete pilot × builder matrix with paired held-out seeds.

    Each candidate is ``{track, deck, pilot_factory, checkpoint?, budget?, prior?}``.
    ``deck`` is a sequence of card IDs or a count mapping. Checkpoints are hashed,
    never exposed. Optional historical opponents use ``{id, deck, pilot_factory}``;
    omitting their factory selects the reference pilot. The coordinator restores
    checkpoint-only inputs in its factory and keeps this report out of training.

    A block swaps the candidate between seats 0 and 1 while seat 0 starts. Thus
    both physical seats and starting roles are balanced. Hidden game seeds are
    common across pilots/builders; pilot RNG seeds are separate and never equal
    to their game's hidden seed. Reuse ``seed`` only for an exact replay; reserve
    a new generator seed range for a later checkpoint evaluation.

    Wall and CPU caps are explicit per-game bounds, defaulting to 120 seconds.
    Passing ``None`` disables that cap. Stateful service handles used by pilots
    must preserve their shared accounting when deep-copied; cloning a pilot must
    not reset a global model/API budget.
    """
    _positive_int(seed,'seed',True);_positive_int(blocks,'blocks')
    _positive_int(max_actions,'max_actions');_positive_int(max_turns,'max_turns')
    _positive_int(bootstrap_samples,'bootstrap_samples',True)
    if not callable(reference_pilot_factory):
        raise ValueError('A shared reference pilot factory is required.')
    if not isinstance(candidates,(list,tuple)) or not candidates:
        raise ValueError('At least one candidate is required.')
    cards=json.loads(json.dumps(engine.cards,allow_nan=False))
    entries=[]
    for value in candidates:
        if not isinstance(value,dict) or not callable(value.get('pilot_factory')):
            raise ValueError('Each candidate needs a pilot_factory.')
        row={'track':_identifier(value.get('track'),'Track'),'deck':_deck(engine,value.get('deck')),
             'pilot_factory':value['pilot_factory'],'budget':_budget(value.get('budget')),'_descriptor':value}
        row['deck_sha256']=_hash(row['deck'])
        prior=value.get('prior','unspecified')
        row['prior']=prior if isinstance(prior,(str,bool)) and len(str(prior))<=120 else 'unspecified'
        entries.append(row)
    if len({e['track'] for e in entries})!=len(entries):
        raise ValueError('Track identifiers must be unique.')
    entries.sort(key=lambda e:e['track'])
    if deck_bank is None:
        _positive_int(deck_bank_size,'deck_bank_size')
        from experiment_core import random_legal_deck
        deck_bank=[random_legal_deck(engine,random.Random(_seed(seed,'heldout_deck_bank',index)))
                   for index in range(deck_bank_size)]
        bank_origin='public-card uniform legal sampler; generated only for evaluation'
    else:
        bank_origin='caller-provided self-generated held-out legal deck bank'
    if not isinstance(deck_bank,(list,tuple)) or not deck_bank:
        raise ValueError('The common deck bank must be nonempty.')
    bank=[_deck(engine,d) for d in deck_bank]
    if opponents is None:
        opponents=[{'id':f'random_bank:{index}','deck':deck,'pilot_factory':reference_pilot_factory}
                   for index,deck in enumerate(bank)]
    if not isinstance(opponents,(list,tuple)) or not opponents:
        raise ValueError('At least one shared opponent is required.')
    rivals=[]
    for value in opponents:
        if not isinstance(value,dict):
            raise ValueError('An opponent must be a public descriptor.')
        factory=value.get('pilot_factory',reference_pilot_factory)
        if not callable(factory):
            raise ValueError('An opponent pilot_factory must be callable.')
        row={'id':_identifier(value.get('id',value.get('track')),'Opponent'),
             'deck':_deck(engine,value.get('deck')),'pilot_factory':factory,'_descriptor':value}
        row['deck_sha256']=_hash(row['deck'])
        rivals.append(row)
    if len({r['id'] for r in rivals})!=len(rivals):
        raise ValueError('Opponent identifiers must be unique.')
    rivals.sort(key=lambda r:r['id'])
    planned=planned_game_count(len(entries),len(bank),len(rivals),blocks)
    if max_games is not None and planned>_positive_int(max_games,'max_games'):
        raise ValueError(f'Evaluation plans {planned} games, exceeding max_games={max_games}.')
    for name,value in [('max_wall_seconds',max_wall_seconds),('max_cpu_seconds',max_cpu_seconds)]:
        if value is not None and (type(value) not in (int,float) or not math.isfinite(value) or value<=0):
            raise ValueError(f'{name} must be a positive finite number.')
    # Reject a budget/configuration error before constructing any pilots.
    for entry in entries:
        entry['checkpoint_sha256'],entry['checkpoint_hash_source']=_checkpoint(
            {**entry['_descriptor'],**entry},cards,_seed(seed,'fingerprint',entry['track']))
    for rival in rivals:
        rival['checkpoint_sha256'],rival['checkpoint_hash_source']=_checkpoint(
            {**rival['_descriptor'],**rival},cards,_seed(seed,'opponent_fingerprint',rival['id']))
    if runner is None:
        from experiment_core import run_game
        runner=run_game
    all_records=[]

    def play(factory,deck,family,bank_index=None):
        records=[]
        for block in range(blocks):
            generator_seed=seed+block
            for opponent in rivals:
                hidden_seed=_seed(generator_seed,'hidden_game',family,bank_index,opponent['id'])
                for candidate_seat in (0,1):
                    own_seed=_seed(generator_seed,'pilot_rng',family,bank_index,'candidate',candidate_seat,_hash(deck),opponent['id'])
                    other_seed=_seed(generator_seed,'pilot_rng',family,bank_index,'opponent',candidate_seat,opponent['id'])
                    own_seed=own_seed if own_seed!=hidden_seed else own_seed^1
                    other_seed=other_seed if other_seed!=hidden_seed else other_seed^1
                    try:
                        own=_frozen(factory,cards,deck,own_seed)
                        other=_frozen(opponent['pilot_factory'],cards,opponent['deck'],other_seed)
                        decks=[None,None];pilots=[None,None]
                        decks[candidate_seat]=list(deck);decks[1-candidate_seat]=list(opponent['deck'])
                        pilots[candidate_seat]=own;pilots[1-candidate_seat]=other
                        bounds={'max_actions':max_actions,'max_turns':max_turns,'learn':False,
                                'max_wall_seconds':max_wall_seconds,'max_cpu_seconds':max_cpu_seconds}
                        raw=runner(engine,decks,pilots,hidden_seed,starting_player=0,**bounds)
                        result=_normal_result(raw,candidate_seat)
                    except Exception as exc:
                        result={'status':'error','win':False,'loss':False,'actions':0,'turns':0,
                                'error_kind':'exception:'+type(exc).__name__}
                    row={**result,'block':generator_seed,'opponent':opponent['id'],
                         'starting_role':'first' if candidate_seat==0 else 'second'}
                    records.append(row);all_records.append(row)
        return records

    reference_bank=[]
    for index,deck in enumerate(bank):
        reference_bank.extend(play(reference_pilot_factory,deck,'bank',index))
    pilot_records={}
    for entry in entries:
        records=[]
        for index,deck in enumerate(bank):
            records.extend(play(entry['pilot_factory'],deck,'bank',index))
        pilot_records[entry['track']]=records
    builder_records={entry['track']:play(reference_pilot_factory,entry['deck'],'builder') for entry in entries}
    matrix_records={pilot['track']:{builder['track']:play(pilot['pilot_factory'],builder['deck'],'builder')
                                    for builder in entries} for pilot in entries}

    def summarize(records,*label):
        return _score(records,_seed(seed,'bootstrap',*label),bootstrap_samples)

    pilot_scores={};builder_scores={};combined_scores={};cross_swap={}
    for entry in entries:
        name=entry['track'];budget=entry['budget']
        pilot_scores[name]=summarize(pilot_records[name],'pilot',name)
        pilot_scores[name]['improvement_vs_reference_pilot']=_improvement(
            pilot_records[name],reference_bank,_seed(seed,'pilot_delta',name),bootstrap_samples,budget)
        builder_scores[name]=summarize(builder_records[name],'builder',name)
        builder_scores[name]['improvement_vs_random_deck_bank']=_improvement(
            builder_records[name],reference_bank,_seed(seed,'builder_delta',name),bootstrap_samples,budget,
            'generator seed blocks and opponent pool paired; builder and random-bank families use different hidden game seeds')
        combined_scores[name]=summarize(matrix_records[name][name],'combined',name)
        combined_scores[name]['pilot_improvement_on_own_builder_deck']=_improvement(
            matrix_records[name][name],builder_records[name],_seed(seed,'combined_delta',name),bootstrap_samples,budget)
        cross_swap[name]={builder['track']:summarize(matrix_records[name][builder['track']],
                                                   'cross_swap',name,builder['track']) for builder in entries}
    metadata={
        'protocol':PROTOCOL_VERSION,'catalog_sha256':engine.catalog.get('catalog_sha256'),
        'seed_protocol':{'namespace':'heldout_evaluation','generator_seed_range':{'start':seed,'stop_exclusive':seed+blocks},
                         'reserved_for_training':False,'reuse_policy':'Replay only; allocate a fresh range for later checkpoint evaluations.',
                         'hidden_game_seed_derivation':'SHA-256(protocol, generator seed, hidden_game, metric family, bank index, opponent ID)',
                         'comparison_pairing':'Pilot/control and same-deck comparisons share hidden game seeds. Builder/random-bank comparisons share generator blocks and opponents, with different family seeds.',
                         'pilot_seed_derivation':'Separate pilot_rng domain; hidden game seed never passed to a factory.',
                         'paired_starting_seats':[0,1],'starting_player':0},
        'deck_bank':{'origin':bank_origin,'size':len(bank),'deck_sha256':[_hash(d) for d in bank]},
        'candidates':[{k:e[k] for k in ('track','deck_sha256','checkpoint_sha256','checkpoint_hash_source','budget','prior')} for e in entries],
        'opponents':[{k:o[k] for k in ('id','deck_sha256','checkpoint_sha256','checkpoint_hash_source')} for o in rivals],
        'freeze_protocol':'Fresh deep clones per game; no outcome/update callbacks; runner learn=False.',
        'feedback_policy':'Held-out report only; do not supply results, outcomes, seed range, or matchup profiles to training.',
        'builder_metric_bias':'All builders use one reference pilot; results may favor decks that pilot handles well.',
        'independent_discovery':{'supplied_strategy_inputs_allowed':False,'pretrained_priors_allowed':True,'prior_free_claim':False,
                                 'meta_or_evaluation_files_read':False},
        'evaluation_budget':{'games_planned':planned,'games_attempted':len(all_records),'max_actions_per_game':max_actions,
                             'max_turns_per_game':max_turns,'max_possible_actions':planned*max_actions,
                             'max_wall_seconds_per_game':max_wall_seconds,'max_cpu_seconds_per_game':max_cpu_seconds,
                             'evaluator_external_api_calls':0,'evaluator_spend':0,
                             'pilot_inference_usage':'Not measured here; coordinator must account for any pilot inference costs.'},
        'combined_reuses_cross_swap_diagonal':True,
    }
    if len(all_records)!=planned:
        raise AssertionError('Evaluation schedule did not execute its declared game budget.')
    return {'metadata':metadata,'totals':summarize(all_records,'all_games'),
            'reference_pilot_on_random_bank':summarize(reference_bank,'reference_bank'),
            'pilot_metric':pilot_scores,'builder_metric':builder_scores,
            'combined_metric':combined_scores,'cross_swap':cross_swap}


evaluate_candidates=evaluate
