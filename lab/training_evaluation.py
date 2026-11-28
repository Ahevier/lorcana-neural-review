"""Balanced, frozen initial-versus-trained evaluation on fresh held-out games.

This trusted coordinator reads public cards and supplied self-generated decks
and checkpoints. Reports and the seed ledger are evaluation outputs: neither
belongs in a learner's inputs. A reservation is consumed even if a run fails.
"""
from contextlib import nullcontext
from copy import deepcopy
import fcntl
import json
import math
import os
from pathlib import Path
import random
import time

from experiment_eval import (_budget, _deck, _frozen, _hash, _identifier,
    _improvement, _normal_result, _positive_int, _score, _seed)


PROTOCOL='balanced-frozen-training-evaluation-v1'
SEED_FLOOR=1_000_000_000
_LIMIT_FIELDS={'max_actions','max_turns','max_wall_seconds','max_cpu_seconds',
    'decision_wall_seconds','max_cell_wall_seconds','max_cell_cpu_seconds',
    'max_games','max_model_calls','max_model_seconds'}


def _write_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name(path.name+f'.tmp-{os.getpid()}')
    with temporary.open('w') as stream:
        json.dump(value,stream,sort_keys=True,indent=2,allow_nan=False)
        stream.write('\n');stream.flush();os.fsync(stream.fileno())
    os.replace(temporary,path)


def reserve_seed_blocks(path,blocks,start=None,descriptor=None):
    """Atomically reserve a never-reused half-open generator-seed range.

    All evaluations sharing a training campaign must use this persistent ledger.
    Explicit overlap is rejected; automatic allocation advances past all prior
    reservations, including unfinished or failed evaluations.
    """
    _positive_int(blocks,'seed_blocks')
    if start is not None:_positive_int(start,'seed_start',True)
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    lock_path=path.with_name(path.name+'.lock')
    with lock_path.open('a+') as lock:
        fcntl.flock(lock.fileno(),fcntl.LOCK_EX)
        if path.exists():
            ledger=json.loads(path.read_text())
            if ledger.get('protocol')!=PROTOCOL or not isinstance(ledger.get('reservations'),list):
                raise ValueError('Unknown or malformed held-out seed ledger.')
        else:ledger={'protocol':PROTOCOL,'namespace':'heldout_only','reservations':[]}
        rows=ledger['reservations']
        for row in rows:
            if (not isinstance(row,dict) or type(row.get('start')) is not int
                    or type(row.get('stop_exclusive')) is not int
                    or not 0<=row['start']<row['stop_exclusive']):
                raise ValueError('Malformed held-out seed reservation.')
        if start is None:start=max([SEED_FLOOR]+[r['stop_exclusive'] for r in rows])
        stop=start+blocks
        if any(start<row['stop_exclusive'] and row['start']<stop for row in rows):
            raise ValueError('Held-out generator seed range has already been reserved.')
        record={'start':start,'stop_exclusive':stop,'blocks':blocks,
                'descriptor_sha256':_hash(descriptor or {}),'status':'reserved_forever'}
        record['reservation_id']=_hash([PROTOCOL,record])
        rows.append(record);_write_json(path,ledger)
        return deepcopy(record)


def planned_game_count(candidate_count,deck_bank_size=1,opponent_count=1,seed_blocks=2):
    for name,value in [('candidate_count',candidate_count),('deck_bank_size',deck_bank_size),
                       ('opponent_count',opponent_count),('seed_blocks',seed_blocks)]:
        _positive_int(value,name)
    n=candidate_count
    # Reference bank, two pilot versions on the bank, two builder versions,
    # trained full cross-swap and initial combined diagonals.
    cells=(2*n+1)*deck_bank_size+3*n+n*n
    return cells*opponent_count*seed_blocks*2


def _limits(base,*overrides):
    result=dict(base)
    for patch in overrides:
        if patch is None:continue
        if not isinstance(patch,dict) or set(patch)-_LIMIT_FIELDS:
            raise ValueError('Unknown evaluation cell budget field.')
        result.update(patch)
    for key in ('max_actions','max_turns'):_positive_int(result[key],key)
    for key in ('max_games','max_model_calls'):
        if key in result and result[key] is not None:_positive_int(result[key],key,True)
    for key in ('max_wall_seconds','max_cpu_seconds','max_cell_wall_seconds','max_cell_cpu_seconds','max_model_seconds'):
        value=result.get(key)
        if value is not None and (type(value) not in (int,float) or not math.isfinite(value) or value<=0):
            raise ValueError(f'{key} must be a positive finite number.')
    for key in ('max_wall_seconds','max_cpu_seconds','max_cell_wall_seconds','max_cell_cpu_seconds'):
        if result[key] is None:raise ValueError('Balanced evaluation requires finite per-game and per-cell time caps.')
    value=result.get('decision_wall_seconds')
    if value is not None and (type(value) not in (int,float) or not math.isfinite(value) or value<=0):
        raise ValueError('decision_wall_seconds must be positive or None.')
    return result


def _candidate(engine,value):
    if not isinstance(value,dict):raise ValueError('A candidate must be a dictionary.')
    row={'track':_identifier(value.get('track'),'Track'),'budget':_budget(value.get('budget'))}
    for field in ('pilot_factory','initial_factory'):
        if not callable(value.get(field)):raise ValueError(f'Each candidate needs {field}.')
        row[field]=value[field]
    for field in ('deck','initial_deck'):row[field]=_deck(engine,value.get(field))
    for field in ('checkpoint','initial_checkpoint'):
        if field not in value:raise ValueError(f'Each candidate needs {field}.')
        row[field+'_sha256']=_hash(value[field])
    row['deck_sha256']=_hash(row['deck']);row['initial_deck_sha256']=_hash(row['initial_deck'])
    prior=value.get('prior','unspecified')
    row['prior']=prior if isinstance(prior,(str,bool)) and len(str(prior))<=120 else 'unspecified'
    return row


def _summary(records,seed,resamples,profiles=True):
    result=_score(records,seed,resamples,False)
    skipped=sum(not r['started'] for r in records)
    result['games_scheduled']=len(records);result['games_started']=len(records)-skipped
    result['games_attempted']=result['games_started']
    result['games_budget_skipped']=skipped
    result['games_unresolved_started']=sum(r['started'] and r['status']=='unresolved' for r in records)
    for role,counts in result['by_starting_role'].items():
        rows=[r for r in records if r['starting_role']==role]
        counts['scheduled']=len(rows);counts['attempted']=sum(r['started'] for r in rows)
        counts['budget_skipped']=sum(not r['started'] for r in rows)
    result['conservative_denominator']='all scheduled slots, including cell-budget-skipped slots'
    result['uncertainty']['scope']='conservative wins per scheduled slot; errors, unresolved and skipped slots are nonwins'
    result['stop_reasons']={reason:sum(r.get('stop_reason')==reason for r in records)
                            for reason in sorted({r['stop_reason'] for r in records if r.get('stop_reason')})}
    # Profiles retain the same explicit started-versus-scheduled distinction.
    result['matchup_profiles']={op:_summary([r for r in records if r['opponent']==op],
        _seed(seed,'profile',op),resamples,False) for op in sorted({r['opponent'] for r in records})} if profiles else {}
    return result


def evaluate_training(engine,candidates,reference_pilot_factory,*,seed_ledger_path,
        output_path=None,seed_blocks=2,seed_start=None,deck_bank=None,deck_bank_size=1,
        opponents=None,max_actions=1200,max_turns=100,max_wall_seconds=5.,max_cpu_seconds=5.,
        max_cell_wall_seconds=30.,max_cell_cpu_seconds=30.,track_budgets=None,cell_budgets=None,
        cell_context=None,max_games=None,bootstrap_samples=1000,runner=None):
    """Evaluate frozen initial/trained pilots and builders without feedback.

    Candidates require ``track, checkpoint, initial_checkpoint, pilot_factory,
    initial_factory, deck, initial_deck``; factories take public cards, their own
    assigned deck and an independent pilot RNG seed. Optional ``budget`` records
    training resources for improvement-per-budget reporting.

    ``track_budgets`` applies to cells using that candidate's pilot, never to a
    reference pilot evaluating its deck. ``cell_budgets`` overrides exact cell
    IDs. Each cell has its own active wall/CPU allowance; waiting while other
    cells execute does not consume it. ``cell_context(cell_id, track, limits)``
    may return a context manager that activates a cached model quota for that
    cell. It receives no hidden seed, observation, result or opponent deck.

    Output is an evaluator-only aggregate JSON report. The ledger permanently
    reserves fresh seeds before any games and must never be supplied to training.
    """
    _positive_int(seed_blocks,'seed_blocks');_positive_int(deck_bank_size,'deck_bank_size')
    _positive_int(bootstrap_samples,'bootstrap_samples',True)
    if not callable(reference_pilot_factory):raise ValueError('A shared reference factory is required.')
    if cell_context is not None and not callable(cell_context):raise ValueError('cell_context must be callable.')
    if output_path is not None and Path(output_path).resolve()==Path(seed_ledger_path).resolve():
        raise ValueError('The report must not overwrite its held-out seed ledger.')
    if not isinstance(candidates,(list,tuple)) or not candidates:raise ValueError('Candidates must be nonempty.')
    entries=sorted((_candidate(engine,c) for c in candidates),key=lambda e:e['track'])
    if len({e['track'] for e in entries})!=len(entries):raise ValueError('Track identifiers must be unique.')
    track_budgets=track_budgets or {};cell_budgets=cell_budgets or {}
    if not isinstance(track_budgets,dict) or set(track_budgets)-{e['track'] for e in entries}:
        raise ValueError('Unknown track budget.')
    if not isinstance(cell_budgets,dict):raise ValueError('Cell budgets must be a dictionary.')
    cards=json.loads(json.dumps(engine.cards,allow_nan=False))
    explicit_bank=None
    if deck_bank is not None:
        if not isinstance(deck_bank,(list,tuple)) or not deck_bank:raise ValueError('Deck bank must be nonempty.')
        explicit_bank=[_deck(engine,d) for d in deck_bank];deck_bank_size=len(explicit_bank)
    rivals=[]
    if opponents is not None:
        if not isinstance(opponents,(list,tuple)) or not opponents:raise ValueError('Opponents must be nonempty.')
        for value in opponents:
            if not isinstance(value,dict):raise ValueError('An opponent must be a public descriptor.')
            factory=value.get('pilot_factory',reference_pilot_factory)
            if not callable(factory):raise ValueError('Opponent factory must be callable.')
            rivals.append({'id':_identifier(value.get('id',value.get('track')),'Opponent'),
                'deck':_deck(engine,value.get('deck')),'pilot_factory':factory})
        if len({r['id'] for r in rivals})!=len(rivals):raise ValueError('Opponent identifiers must be unique.')
        rivals.sort(key=lambda r:r['id'])
    count=planned_game_count(len(entries),deck_bank_size,len(rivals) or deck_bank_size,seed_blocks)
    if max_games is not None and count>_positive_int(max_games,'max_games'):
        raise ValueError(f'Evaluation plans {count} slots, exceeding max_games={max_games}.')
    base=_limits({'max_actions':max_actions,'max_turns':max_turns,'max_wall_seconds':max_wall_seconds,
        'max_cpu_seconds':max_cpu_seconds,'decision_wall_seconds':None,
        'max_cell_wall_seconds':max_cell_wall_seconds,'max_cell_cpu_seconds':max_cell_cpu_seconds,'max_games':None})
    # Build descriptors before reservation so invalid budgets consume no seeds.
    cells=[]
    def add(cid,factory,track,deck_key=None,entry=None,bank_index=None,phase=None):
        cells.append({'id':cid,'factory':factory,'track':track,'entry':entry,'deck_key':deck_key,
            'bank_index':bank_index,'phase':phase,'family':'bank' if bank_index is not None else 'builder',
            'limits':_limits(base,track_budgets.get(track),cell_budgets.get(cid)),
            'wall_seconds':0.,'cpu_seconds':0.,'started':0,'records':[]})
    for index in range(deck_bank_size):
        add(f'reference:bank{index}',reference_pilot_factory,None,bank_index=index)
        for entry in entries:
            for phase,key in [('initial','initial_factory'),('trained','pilot_factory')]:
                add(f'pilot:{phase}:{entry["track"]}:bank{index}',entry[key],entry['track'],
                    bank_index=index,entry=entry,phase=phase)
    for entry in entries:
        name=entry['track']
        for phase,key in [('initial','initial_deck'),('trained','deck')]:
            add(f'builder:{phase}:{name}',reference_pilot_factory,None,key,entry,phase=phase)
        add(f'combined:initial:{name}',entry['initial_factory'],name,'initial_deck',entry,phase='initial')
    for pilot in entries:
        for builder in entries:
            add(f'cross:{pilot["track"]}:{builder["track"]}',pilot['pilot_factory'],pilot['track'],
                'deck',builder,phase='trained')
    known={cell['id'] for cell in cells}
    if set(cell_budgets)-known:raise ValueError('Unknown cell budget identifier.')
    descriptor={'protocol':PROTOCOL,'candidate_hashes':[{k:e[k] for k in
        ('track','checkpoint_sha256','initial_checkpoint_sha256','deck_sha256','initial_deck_sha256')} for e in entries],
        'bank_size':deck_bank_size,'games_scheduled':count}
    reservation=reserve_seed_blocks(seed_ledger_path,seed_blocks,seed_start,descriptor)
    master=reservation['start']
    if explicit_bank is None:
        from experiment_core import random_legal_deck
        bank=[_deck(engine,random_legal_deck(engine,random.Random(_seed(master,PROTOCOL,'bank',i))))
              for i in range(deck_bank_size)]
    else:bank=explicit_bank
    if not rivals:
        rivals=[{'id':f'random_bank:{i}','deck':d,'pilot_factory':reference_pilot_factory} for i,d in enumerate(bank)]
    if runner is None:
        from experiment_core import run_game
        runner=run_game
    all_records=[]
    stop_names={'max_actions','max_turns','max_wall_seconds','max_cpu_seconds','decision_wall_seconds',
                'model_budget','max_api_calls','max_api_usd'}
    # Round-robin cells within every matched block/opponent/seat slot. Rotate
    # the first cell between rounds so no track is always first in service.
    round_index=0
    for block in range(seed_blocks):
        generator_seed=master+block
        for rival in rivals:
            for seat in (0,1):
                offset=round_index%len(cells);round_index+=1
                for cell in cells[offset:]+cells[:offset]:
                    limits=cell['limits'];wall_left=limits['max_cell_wall_seconds']-cell['wall_seconds']
                    cpu_left=limits['max_cell_cpu_seconds']-cell['cpu_seconds']
                    exhausted=('cell_wall_budget' if wall_left<=0 else 'cell_cpu_budget' if cpu_left<=0 else
                        'cell_game_budget' if limits['max_games'] is not None and cell['started']>=limits['max_games'] else None)
                    if exhausted:
                        result={'status':'unresolved','win':False,'loss':False,'error_kind':None,'actions':0,'turns':0}
                        started=False;stop=exhausted
                    else:
                        deck=bank[cell['bank_index']] if cell['bank_index'] is not None else cell['entry'][cell['deck_key']]
                        hidden=_seed(generator_seed,PROTOCOL,'hidden',cell['family'],cell['bank_index'],rival['id'])
                        own_seed=_seed(generator_seed,PROTOCOL,'pilot_rng',cell['family'],cell['bank_index'],rival['id'],seat,_hash(deck))
                        other_seed=_seed(generator_seed,PROTOCOL,'opponent_rng',cell['family'],cell['bank_index'],rival['id'],seat)
                        if own_seed==hidden:own_seed^=1
                        if other_seed==hidden:other_seed^=1
                        wall_start=time.perf_counter();cpu_start=time.process_time();cell['started']+=1
                        started=True;stop=None
                        try:
                            scope=cell_context(cell['id'],cell['track'],deepcopy(limits)) if cell_context else nullcontext()
                            with scope:
                                own=_frozen(cell['factory'],cards,deck,own_seed)
                                other=_frozen(rival['pilot_factory'],cards,rival['deck'],other_seed)
                                decks=[None,None];pilots=[None,None]
                                decks[seat]=list(deck);decks[1-seat]=list(rival['deck'])
                                pilots[seat]=own;pilots[1-seat]=other
                                bounds={k:limits[k] for k in ('max_actions','max_turns','decision_wall_seconds')}
                                bounds['max_wall_seconds']=max(1e-6,min(limits['max_wall_seconds'],wall_left-(time.perf_counter()-wall_start)))
                                bounds['max_cpu_seconds']=max(1e-6,min(limits['max_cpu_seconds'],cpu_left-(time.process_time()-cpu_start)))
                                raw=runner(engine,decks,pilots,hidden,starting_player=0,learn=False,**bounds)
                                result=_normal_result(raw,seat)
                                if result['status']=='unresolved':
                                    reason=raw.get('budget',{}).get('stop_reason')
                                    stop=reason if isinstance(reason,str) and reason in stop_names else 'runner_unresolved'
                        except Exception as exc:
                            budget_failure=bool(getattr(exc,'budget_exhausted',False))
                            result={'status':'unresolved' if budget_failure else 'error','win':False,'loss':False,
                                'error_kind':None if budget_failure else 'exception:'+type(exc).__name__,'actions':0,'turns':0}
                            stop='model_budget' if budget_failure else None
                        cell['wall_seconds']+=time.perf_counter()-wall_start
                        cell['cpu_seconds']+=time.process_time()-cpu_start
                    row={**result,'started':started,'block':generator_seed,'opponent':rival['id'],
                         'starting_role':'first' if seat==0 else 'second','stop_reason':stop}
                    cell['records'].append(row);all_records.append(row)
    by_id={c['id']:c for c in cells}
    def records(*ids):return [r for cid in ids for r in by_id[cid]['records']]
    def score(rows,*label):return _summary(rows,_seed(master,PROTOCOL,'bootstrap',*label),bootstrap_samples)
    def delta(rows,baseline,budget):
        result=_improvement(rows,baseline,_seed(master,PROTOCOL,'delta'),bootstrap_samples,budget)
        result['scope']='Paired difference of conservative wins per scheduled slot; no skipped slot is removed.'
        return result
    pilot_scores={};builder_scores={};combined={};cross={}
    reference_rows=records(*(f'reference:bank{i}' for i in range(deck_bank_size)))
    for entry in entries:
        name=entry['track'];pilot_scores[name]={};builder_scores[name]={}
        for phase in ('initial','trained'):
            rows=records(*(f'pilot:{phase}:{name}:bank{i}' for i in range(deck_bank_size)))
            pilot_scores[name][phase]=score(rows,'pilot',phase,name)
            builder_scores[name][phase]=score(records(f'builder:{phase}:{name}'),'builder',phase,name)
        pilot_scores[name]['trained_minus_initial']=delta(
            records(*(f'pilot:trained:{name}:bank{i}' for i in range(deck_bank_size))),
            records(*(f'pilot:initial:{name}:bank{i}' for i in range(deck_bank_size))),entry['budget'])
        builder_scores[name]['trained_minus_initial']=delta(records(f'builder:trained:{name}'),records(f'builder:initial:{name}'),entry['budget'])
        initial=records(f'combined:initial:{name}');trained=records(f'cross:{name}:{name}')
        combined[name]={'initial':score(initial,'combined','initial',name),'trained':score(trained,'combined','trained',name),
                        'trained_minus_initial':delta(trained,initial,entry['budget'])}
        cross[name]={builder['track']:score(records(f'cross:{name}:{builder["track"]}'),'cross',name,builder['track']) for builder in entries}
    cell_report={c['id']:{**score(c['records'],'cell',c['id']),'pilot_track':c['track'],'phase':c['phase'],
        'limits':c['limits'],'active_wall_seconds':c['wall_seconds'],'active_cpu_seconds':c['cpu_seconds']} for c in cells}
    if len(all_records)!=count:raise AssertionError('Balanced evaluation schedule count mismatch.')
    report={'metadata':{'protocol':PROTOCOL,'catalog_sha256':engine.catalog.get('catalog_sha256'),
        'seed_reservation':reservation,'seed_ledger_path':str(Path(seed_ledger_path)),
        'reserved_for_training':False,
        'seed_policy':'Fresh evaluation-only reservation; consumed even after failure. Never supply ledger or results to learners.',
        'feedback_policy':'Aggregate report is evaluator-only; no result, matchup, held-out deck or seed is an input to a learner.',
        'hidden_seed_pairing':'Same family, bank index, opponent, seed block and starting seat across initial/trained pilots and builders.',
        'schedule':'Rotating round-robin cells; independent active per-cell wall/CPU allowances; no shared wall deadline.',
        'freeze_policy':'Fresh deep-cloned pilots per game; learn=False; no outcome callbacks or trainer return path.',
        'builder_metric_bias':'All builder scores use one shared reference pilot; its policy can favor particular decks.',
        'independent_discovery':{'supplied_strategy_inputs_allowed':False,'pretrained_priors_allowed':True,'prior_free_claim':False,
                                 'meta_or_tournament_evaluation_files_read':False},
        'candidates':[{k:e[k] for k in ('track','checkpoint_sha256','initial_checkpoint_sha256','deck_sha256','initial_deck_sha256','budget','prior')} for e in entries],
        'deck_bank':{'size':len(bank),'origin':'caller-provided self-generated legal decks' if explicit_bank is not None else 'public-card random legal sampler',
                     'deck_sha256':[_hash(d) for d in bank]},
        'opponents':[{'id':r['id'],'deck_sha256':_hash(r['deck'])} for r in rivals],
        'evaluation_budget':{'games_scheduled':count,'cells':len(cells),'cell_allowances_independent':True,
            'model_quota_enforced_by':'optional trusted cell_context service; runner wall/CPU caps always enforced',
            'evaluator_paid_spend':0,'evaluator_api_calls':0},
        'combined_trained_reuses_cross_swap_diagonal':True},
        'totals':score(all_records,'totals'),'reference_pilot_on_random_bank':score(reference_rows,'reference'),
        'pilot_metric':pilot_scores,'builder_metric':builder_scores,'combined_metric':combined,'cross_swap':cross,'cells':cell_report}
    if output_path is not None:_write_json(output_path,report)
    return report


evaluate=evaluate_training
