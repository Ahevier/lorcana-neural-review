"""Observation-only pilot protocol and the private, replayable game runner.

Pilots receive JSON, never an Engine, State, shuffle seed, or opponent deck.
Checkpoints and complete game records belong to the trusted experiment process;
they contain private replay/training data and must not be passed to a pilot.
This protocol is a data boundary for local experiment code, not an OS sandbox.
"""
from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import random
import signal
import threading
import time
from typing import Protocol


SCHEMA_VERSION=1
_PRIVATE_KEYS={'context','event_context','remaining','random_seed','seed','shuffle_counter',
               'initial_physical','under_instances','source_instance','event_instance','card_instance',
               'limit_key','limit_identity','grant_id','ontology_effect'}
_SELECTION_FIELDS={'kind','player','owner','source','count','amount','maximum','minimum','required',
                   'chosen','selected','visible_cards','indices','targets','filter','offset','ordered',
                   'number','limit','total','damage','move','destination','zone','names','remaining_count'}
_SELECTION_FIELDS.add('zone_owner')
_PUBLIC_ACTION_FIELDS={'kind','source','sources','target','targets','location','exerted','drops','amount',
                       'skip','alternative','move','decline','decline_play','effect','mode','together'}


class Pilot(Protocol):
    def choose(self,view:dict)->int: ...


class CheckpointError(ValueError):
    pass


class BudgetExceeded(RuntimeError):
    def __init__(self,reason,stage=None):
        self.reason=reason;self.stage=stage
        super().__init__(reason)


def _json(value):
    return json.loads(json.dumps(value,ensure_ascii=False,allow_nan=False))


def _digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def _sanitize(value):
    if isinstance(value,dict):
        return {str(k):_sanitize(v) for k,v in value.items()
                if k not in _PRIVATE_KEYS and not str(k).endswith('_instance') and not str(k).endswith('_instances')}
    if isinstance(value,(list,tuple)):
        return [_sanitize(v) for v in value]
    return value


def public_card_definitions(engine):
    """Only public, compiled card information; no game or evaluation inputs."""
    return _json(engine.cards)


def deck_composition(engine,deck):
    """Canonical composition in a deterministic order, unrelated to deck order."""
    return sorted(engine.canonical_card_id(cid) for cid in deck)


def acting_seat(state):
    if state.selection:
        return state.selection['player']
    if state.pending:
        return state.pending[0]['controller']
    if state.bag:
        return state.bag_owner if state.bag_owner is not None else state.active
    return state.active


def _public_decision_context(engine,state,selection):
    """Expose compiled public meanings, never arbitrary private VM payloads.

    An operation/branch is included only if it is a subtree of the resolved
    public source card's compiled rules. Runtime card/instance substitutions
    cannot turn a hidden deck, inkwell or facedown-under face into public text.
    """
    if not selection:return None
    result={}
    for field in ['zone_owner']:
        if type(selection.get(field)) is int and selection[field] in (0,1):result[field]=selection[field]
    source_card=None;public_effects=None
    source=selection.get('source')
    if source is not None:
        _,permanent=engine.find(state,source)
        if permanent is not None:
            source_card=str(permanent.card)
            public_effects=_sanitize(engine.abilities(state,permanent))
    # An action being resolved has already been revealed and played. Do not
    # trust selection.context.source_card or a private announced-card payload.
    if source_card is None and source is None and state.resolving_card:
        candidate=str(state.resolving_card[1])
        if engine.cards.get(candidate,{}).get('type')=='Action':source_card=candidate
    if source_card is None:
        for queued in list(state.pending)+list(state.bag):
            if source is not None and queued.get('source')==source:
                source_card=str(queued['card']);break
    operation=selection.get('operation') or {}
    if operation.get('zone') in {'hand','discard','deck','inkwell','under','play'}:
        result['zone']=operation['zone']
    if source_card not in engine.cards:return result or None
    result['source_card']=source_card
    public={'effects':public_effects if public_effects is not None else _sanitize(engine.cards[source_card].get('effects',[])),
            'statics':_sanitize(engine.cards[source_card].get('statics',[]))}
    result['program']=public['effects']
    nodes=set()
    def visit(value):
        if isinstance(value,(dict,list)):
            nodes.add(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False))
            for child in (value.values() if isinstance(value,dict) else value):visit(child)
    visit(public)
    for field in ['operation','branches']:
        value=selection.get(field)
        if isinstance(value,(dict,list)):
            sanitized=_sanitize(value)
            encoded=json.dumps(sanitized,sort_keys=True,separators=(',',':'),ensure_ascii=False)
            if encoded in nodes:result[field]=sanitized
    return result


def public_observation(engine,state,seat):
    raw=engine.observation(state,seat)
    result={key:_sanitize(raw[key]) for key in ('seat','active','turn','bag','pending','public_events') if key in raw}
    selection=raw.get('selection')
    result['selection']=_sanitize({k:v for k,v in selection.items() if k in _SELECTION_FIELDS}) if selection else None
    context=_public_decision_context(engine,state,selection)
    if context:result['decision_context']=context
    if result['selection'] and selection.get('player')!=seat:
        for key in ('indices','chosen','selected'):
            result['selection'].pop(key,None)
    singing=raw.get('singing')
    result['singing']=_sanitize({k:v for k,v in singing.items() if k in {'card','required','selected'}}) if singing else None
    result['players']=[]
    for player,visible in zip(state.players,raw['players']):
        entry={k:_sanitize(v) for k,v in visible.items() if k in {'hand','hand_size','deck_size','public_deck_top',
            'board','discard','ink_size','ready_ink','ink_drops','inked_count','lore'}}
        index=len(result['players'])
        entry['hand']=list(visible.get('hand') or []) if index==seat else None
        for permanent,board_entry in zip(player.board,entry.get('board',[])):
            board_entry['current_stats']={stat:engine.stat(permanent,stat,state) for stat in ('strength','willpower','lore')}
            board_entry['current_keywords']=engine.keywords(state,permanent)
            # Only faceup under-card faces are public, regardless of upstream
            # observation changes or a CardRef object's private attributes.
            board_entry['under']=[{'faceup':bool(row.get('faceup')),
                'card':row.get('card') if row.get('faceup') else None} for row in board_entry.get('under',[])]
        result['players'].append(entry)
    return _json(result)


def make_view(engine,state,seat,legal_actions=None,history=None):
    if seat not in (0,1):
        raise ValueError('Observer seat must be zero or one.')
    # Observing another player's private decision never supplies that player's
    # legal hand/search choices, even through this standalone public helper.
    actions=[] if seat!=acting_seat(state) else engine.legal_actions(state) if legal_actions is None else legal_actions
    return _json({'seat':seat,'observation':public_observation(engine,state,seat),
                  'legal_actions':_sanitize(actions),'history':_sanitize(history or [])})


def random_legal_deck(engine,rng,colors=None):
    from search import random_deck
    if colors is None:
        available=sorted({color for card in engine.cards.values() for color in card['colors']})
        colors=rng.sample(available,min(2,len(available)))
    result=random_deck(engine.cards,colors,rng)
    errors=engine.validate_deck(result)
    if errors:
        raise ValueError('Generated deck is illegal: '+'; '.join(errors))
    return deck_composition(engine,result)


def _tuples(value):
    return tuple(_tuples(v) for v in value) if isinstance(value,list) else value


class RandomPilot:
    def __init__(self,cards=None,own_deck=None,seed=0):
        self.rng=random.Random(seed)

    def choose(self,view):
        return self.rng.randrange(len(view['legal_actions']))

    def snapshot(self):
        return {'schema_version':1,'rng':_json(self.rng.getstate())}

    def restore(self,snapshot):
        if snapshot.get('schema_version')!=1:
            raise CheckpointError('Unsupported random pilot snapshot.')
        self.rng.setstate(_tuples(snapshot['rng']))


class BaselinePilot(RandomPilot):
    def __init__(self,cards,own_deck=None,seed=0):
        super().__init__(cards,own_deck,seed)
        self.cards=_json(cards)

    def choose(self,view):
        from search import choose_action
        action=choose_action(self.cards,view['observation'],view['legal_actions'],self.rng)
        return view['legal_actions'].index(action)


class UsageLedger:
    """Explicit API capability accounting; no paid/API capability by default.

    An API adapter must charge BEFORE sending a request. The runner supplies no
    network client, model, simulation service, or other tool to the pilot.
    """
    def __init__(self,max_api_calls=0,max_api_usd=0):
        if type(max_api_calls) is not int or max_api_calls<0 or not math.isfinite(max_api_usd) or max_api_usd<0:
            raise ValueError('Invalid API budget.')
        self.max_api_calls=max_api_calls;self.max_api_usd=float(max_api_usd)
        self.api_calls=0;self.api_usd=0.;self.denied_requests=0

    def charge(self,api_calls=1,usd=0):
        if type(api_calls) is not int or api_calls<0 or not math.isfinite(usd) or usd<0:
            raise ValueError('Invalid API charge.')
        reason=('max_api_calls' if self.api_calls+api_calls>self.max_api_calls else
                'max_api_usd' if self.api_usd+usd>self.max_api_usd+1e-12 else None)
        if reason:
            self.denied_requests+=1
            raise BudgetExceeded(reason,'choose')
        self.api_calls+=api_calls;self.api_usd+=usd

    def snapshot(self):
        return _json(vars(self))


@contextmanager
def _deadlines(wall,cpu,wall_reason,stage):
    timers=[]
    if (wall is not None or cpu is not None) and threading.current_thread() is not threading.main_thread():
        raise RuntimeError('Bounded game execution requires the main thread; use a separate process for parallel games.')
    try:
        for timer,signum,seconds,reason in ((signal.ITIMER_REAL,signal.SIGALRM,wall,wall_reason),
                                          (signal.ITIMER_PROF,signal.SIGPROF,cpu,'max_cpu_seconds')):
            if seconds is None:
                continue
            if seconds<=0:
                raise BudgetExceeded(reason,stage)
            previous=signal.getitimer(timer)
            if previous!=(0.,0.):
                raise RuntimeError('Runner deadline cannot replace an active process timer.')
            handler=signal.getsignal(signum)
            def expired(_signal,_frame,why=reason):
                raise BudgetExceeded(why,stage)
            signal.signal(signum,expired)
            timers.append((timer,signum,handler))
            signal.setitimer(timer,max(seconds,1e-6))
        yield
    finally:
        for timer,signum,handler in reversed(timers):
            signal.setitimer(timer,0)
            signal.signal(signum,handler)


def _runtime(engine):
    from search import implementation_hashes
    hashes=implementation_hashes()
    hashes[Path(__file__).name]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    # Resuming the same engine with changed feature extraction or policy
    # execution would not be an exact experimental continuation.
    for name in ('experiment_features.py','experiment_models.py','experiment_programs.py','neural_training.py'):
        path=Path(__file__).with_name(name)
        if path.exists():hashes[name]=hashlib.sha256(path.read_bytes()).hexdigest()
    return {'catalog_sha256':engine.catalog.get('catalog_sha256'),
            'catalog_content_sha256':_digest(engine.catalog),'implementation_sha256':hashes,
            'python':platform.python_implementation()+' '+platform.python_version()}


class GameRunner:
    def __init__(self,engine,decks,pilots,seed,starting_player=0,max_actions=1200,max_turns=100,
                 learn=False,max_wall_seconds=120.,max_cpu_seconds=120.,decision_wall_seconds=10.,usage=None,
                 max_api_calls=0,max_api_usd=0,_prior_wall_seconds=0.,_prior_cpu_seconds=0.):
        if len(decks)!=2 or len(pilots)!=2 or starting_player not in (0,1):
            raise ValueError('Need two decks, two pilots, and starting seat zero or one.')
        if type(max_actions) is not int or max_actions<0 or type(max_turns) is not int or max_turns<1:
            raise ValueError('Invalid action or turn budget.')
        for value in (max_wall_seconds,max_cpu_seconds,decision_wall_seconds):
            if value is not None and (not math.isfinite(value) or value<0):
                raise ValueError('Invalid time budget.')
        if any(not math.isfinite(value) or value<0 for value in (_prior_wall_seconds,_prior_cpu_seconds)):
            raise ValueError('Invalid restored time accounting.')
        self._engine=engine;self._pilots=pilots;self._seed=seed;self._starting_player=starting_player
        self._decks=[list(deck) for deck in decks];self._learn=bool(learn)
        self._limits={'max_actions':max_actions,'max_turns':max_turns,'max_wall_seconds':max_wall_seconds,
                      'max_cpu_seconds':max_cpu_seconds,'decision_wall_seconds':decision_wall_seconds}
        self._usage=usage if usage is not None else UsageLedger(max_api_calls,max_api_usd)
        self._clock=time.perf_counter();self._cpu_clock=time.process_time()
        self._prior_wall=_prior_wall_seconds;self._prior_cpu=_prior_cpu_seconds
        self._history=[[],[]];self._steps=[[],[]];self._actions=[];self._decisions=[0,0]
        self._faults={'pilot_errors':0,'invalid_indices':0,'timeouts':0,'engine_errors':0}
        self._error=None;self._budget_error=None;self._stop=None;self._state=None;self._runtime=_runtime(engine)
        self._policy_ids=[getattr(pilot,'policy_id',None) for pilot in pilots]
        try:
            self._state=self._bounded('setup',lambda:engine.new_game(self._decks,seed,starting_player))
        except BudgetExceeded as exc:
            self._stop=exc.reason
        except Exception as exc:
            self._fail('setup_error',exc)

    def _elapsed(self):
        return self._prior_wall+time.perf_counter()-self._clock,self._prior_cpu+time.process_time()-self._cpu_clock

    def _bounded(self,stage,call):
        wall,cpu=self._elapsed()
        remaining_wall=None if self._limits['max_wall_seconds'] is None else self._limits['max_wall_seconds']-wall
        remaining_cpu=None if self._limits['max_cpu_seconds'] is None else self._limits['max_cpu_seconds']-cpu
        reason='max_wall_seconds'
        if stage=='choose' and self._limits['decision_wall_seconds'] is not None:
            if remaining_wall is None or self._limits['decision_wall_seconds']<remaining_wall:
                remaining_wall=self._limits['decision_wall_seconds'];reason='decision_wall_seconds'
        with _deadlines(remaining_wall,remaining_cpu,reason,stage):
            return call()

    def _fail(self,code,exc,seat=None):
        self._error={'code':code,'type':type(exc).__name__,'message':str(exc)[:1000],'seat':seat}
        if code.startswith('pilot_'):self._faults['pilot_errors']+=1
        elif code=='invalid_index':self._faults['invalid_indices']+=1
        else:self._faults['engine_errors']+=1

    def _budget_reason(self):
        if len(self._actions)>=self._limits['max_actions']:return 'max_actions'
        if self._state.turn>self._limits['max_turns']:return 'max_turns'
        wall,cpu=self._elapsed()
        if self._limits['max_wall_seconds'] is not None and wall>=self._limits['max_wall_seconds']:return 'max_wall_seconds'
        if self._limits['max_cpu_seconds'] is not None and cpu>=self._limits['max_cpu_seconds']:return 'max_cpu_seconds'
        return None

    def advance(self):
        if self._error or self._stop or self._state is None or self._state.winner is not None:
            return False
        self._stop=self._budget_reason()
        if self._stop:return False
        seat=acting_seat(self._state);stage='observation'
        try:
            actions=self._bounded(stage,lambda:self._engine.legal_actions(self._state))
            if not actions:
                raise RuntimeError('Nonterminal state has no legal actions.')
            view=self._bounded(stage,lambda:make_view(self._engine,self._state,seat,actions,self._history[seat]))
            self._decisions[seat]+=1;stage='choose'
            index=self._bounded(stage,lambda:self._pilots[seat].choose(_json(view)))
            if type(index) is not int or not 0<=index<len(actions):
                self._fail('invalid_index',ValueError('Pilot must return an integer legal-action index.'),seat)
                return False
            action=actions[index];stage='transition'
            state=self._bounded(stage,lambda:self._engine.step(self._state,action,check_legal=True))
            public_events=_sanitize(state.public_events[len(self._state.public_events):])
            self._steps[seat].append({'view':view,'action_index':index})
            self._actions.append({'seat':seat,'index':index,'action':_json(action),'view_sha256':_digest(view)})
            for observer in (0,1):
                visible=_sanitize(action) if observer==seat else {k:_sanitize(v) for k,v in action.items() if k in _PUBLIC_ACTION_FIELDS}
                self._history[observer].append(_json({'seat':seat,'action':visible,'public_events':public_events}))
            self._state=state
            return True
        except BudgetExceeded as exc:
            self._faults['timeouts']+=int(exc.reason.endswith('seconds'))
            if exc.reason=='decision_wall_seconds':
                self._fail('pilot_error',exc,seat)
            else:self._stop=exc.reason
        except Exception as exc:
            if stage=='choose' and getattr(exc,'budget_exhausted',False):
                self._stop='model_budget'
                self._budget_error={'type':type(exc).__name__,'message':str(exc)[:1000],'seat':seat}
            else:self._fail('pilot_error' if stage=='choose' else 'engine_error',exc,seat)
        return False

    def run(self,max_new_actions=None):
        if max_new_actions is not None and (type(max_new_actions) is not int or max_new_actions<0):
            raise ValueError('Invalid checkpoint interval.')
        count=0
        while max_new_actions is None or count<max_new_actions:
            if not self.advance():break
            count+=1
        return self.result()

    def result(self):
        wall,cpu=self._elapsed();completed=self._state is not None and self._state.winner is not None and not self._error
        status='error' if self._error else 'completed' if completed else 'unresolved'
        winner=self._state.winner if completed else None
        episodes=[]
        for seat in (0,1):
            episode={'seat':seat,'deck':deck_composition(self._engine,self._decks[seat]),
                     'won':winner==seat if completed else None,'reward':int(winner==seat) if completed else None,
                     'steps':self._steps[seat]}
            policy_id=self._policy_ids[seat]
            if isinstance(policy_id,(str,int,float)) and not isinstance(policy_id,bool):episode['policy_id']=policy_id
            episodes.append(episode)
        trace=self._state.trace if self._state is not None else []
        return _json({'schema_version':SCHEMA_VERSION,'visibility':'trusted_runner_private','status':status,
            'winner':winner,'seed':self._seed,'starting_player':self._starting_player,'learn':self._learn,
            'actions':len(self._actions),'turns':self._state.turn if self._state is not None else 0,
            'decisions':self._decisions,'episodes':episodes,'trace':trace,'action_trace':self._actions,
            'replay_sha256':self._engine.replay_digest(self._state) if self._state is not None else _digest([]),
            'action_trace_sha256':_digest(self._actions),'runtime':self._runtime,'faults':self._faults,'error':self._error,
            'budget_error':self._budget_error,
            'budget':{'limits':self._limits,'wall_seconds':wall,'cpu_seconds':cpu,**self._usage.snapshot(),
                      'stop_reason':self._stop or ('checkpoint_boundary' if status=='unresolved' else None)}})

    def checkpoint(self):
        if self._state is None:
            raise CheckpointError('Cannot checkpoint a game that failed setup.')
        snapshots=[]
        for seat,pilot in enumerate(self._pilots):
            snapshot=getattr(pilot,'snapshot',None)
            if not callable(snapshot):
                raise CheckpointError('Exact pilot resume requires snapshot() and restore(snapshot).')
            try:
                snapshots.append(_json(self._bounded('snapshot',lambda:snapshot())))
            except Exception as exc:
                self._fail('pilot_snapshot_error',exc,seat)
                raise CheckpointError('Pilot snapshot failed or was not JSON.') from exc
        wall,cpu=self._elapsed()
        body=_json({'schema_version':SCHEMA_VERSION,'visibility':'trusted_runner_private','runtime':self._runtime,
            'decks':self._decks,'seed':self._seed,'starting_player':self._starting_player,'learn':self._learn,
            'limits':self._limits,'usage':self._usage.snapshot(),'wall_seconds':wall,'cpu_seconds':cpu,
            'action_trace':self._actions,'engine_replay_sha256':self._engine.replay_digest(self._state),
            'decisions':self._decisions,'faults':self._faults,'error':self._error,'stop_reason':self._stop,
            'budget_error':self._budget_error,'policy_ids':self._policy_ids,'pilot_snapshots':snapshots,
            'pilot_types':[type(p).__module__+':'+type(p).__qualname__ for p in self._pilots]})
        return {**body,'checkpoint_sha256':_digest(body)}


def run_game(engine,decks,pilots,seed,starting_player=0,max_actions=1200,max_turns=100,learn=False,**kwargs):
    return GameRunner(engine,decks,pilots,seed,starting_player,max_actions,max_turns,learn,**kwargs).run()


def _verify_checkpoint(checkpoint):
    checkpoint=_json(checkpoint)
    if not isinstance(checkpoint,dict):
        raise CheckpointError('Checkpoint must be a JSON object.')
    if checkpoint.get('schema_version')!=SCHEMA_VERSION or checkpoint.get('visibility')!='trusted_runner_private':
        raise CheckpointError('Unknown checkpoint schema or visibility.')
    claimed=checkpoint.pop('checkpoint_sha256',None)
    if not claimed or claimed!=_digest(checkpoint):
        raise CheckpointError('Checkpoint checksum mismatch.')
    for key in ('decks','pilot_snapshots','pilot_types','decisions','policy_ids'):
        if not isinstance(checkpoint.get(key),list) or len(checkpoint[key])!=2:
            raise CheckpointError('Checkpoint needs exactly two '+key+' entries.')
    if any(type(count) is not int or count<0 for count in checkpoint['decisions']):
        raise CheckpointError('Invalid checkpoint decision accounting.')
    for key in ('wall_seconds','cpu_seconds'):
        value=checkpoint.get(key)
        if type(value) not in (int,float) or not math.isfinite(value) or value<0:
            raise CheckpointError('Invalid checkpoint time accounting.')
    return checkpoint


def restore_checkpoint(engine,checkpoint,pilots,restore_pilots=True):
    body=_verify_checkpoint(checkpoint)
    if body['runtime']!=_runtime(engine):
        raise CheckpointError('Catalog or runtime differs from the checkpoint.')
    if len(pilots)!=2 or [type(p).__module__+':'+type(p).__qualname__ for p in pilots]!=body['pilot_types']:
        raise CheckpointError('Pilot types differ from the checkpoint.')
    usage=UsageLedger(body['usage']['max_api_calls'],body['usage']['max_api_usd'])
    for key in ('api_calls','api_usd','denied_requests'):
        value=body['usage'][key]
        if type(value) not in (int,float) or not math.isfinite(value) or value<0:
            raise CheckpointError('Invalid checkpoint API accounting.')
        if key!='api_usd' and type(value) is not int:
            raise CheckpointError('Invalid checkpoint API accounting.')
        setattr(usage,key,value)
    if usage.api_calls>usage.max_api_calls or usage.api_usd>usage.max_api_usd+1e-12:
        raise CheckpointError('Checkpoint exceeds its API budget.')
    runner=GameRunner(engine,body['decks'],pilots,body['seed'],body['starting_player'],learn=body['learn'],
                      usage=usage,_prior_wall_seconds=body['wall_seconds'],_prior_cpu_seconds=body['cpu_seconds'],**body['limits'])
    if runner._error or runner._state is None:
        raise CheckpointError('Replay setup failed.')
    if len(body['action_trace'])>body['limits']['max_actions']:
        raise CheckpointError('Checkpoint exceeds its action budget.')
    for expected in body['action_trace']:
        seat=acting_seat(runner._state)
        actions=runner._bounded('replay',lambda:runner._engine.legal_actions(runner._state))
        index=expected['index']
        if type(index) is not int or not 0<=index<len(actions) or seat!=expected['seat'] or _json(actions[index])!=expected['action']:
            raise CheckpointError('Checkpoint action does not match the exact legal replay.')
        view=make_view(engine,runner._state,seat,actions,runner._history[seat])
        if _digest(view)!=expected['view_sha256']:
            raise CheckpointError('Checkpoint public view does not match the replay.')
        before=runner._state
        runner._state=runner._bounded('replay',lambda:engine.step(before,actions[index],check_legal=True))
        events=_sanitize(runner._state.public_events[len(before.public_events):])
        runner._steps[seat].append({'view':view,'action_index':index})
        runner._actions.append(expected)
        for observer in (0,1):
            action=actions[index]
            visible=_sanitize(action) if observer==seat else {k:_sanitize(v) for k,v in action.items() if k in _PUBLIC_ACTION_FIELDS}
            runner._history[observer].append(_json({'seat':seat,'action':visible,'public_events':events}))
    if engine.replay_digest(runner._state)!=body['engine_replay_sha256']:
        raise CheckpointError('Checkpoint final replay digest differs.')
    if restore_pilots:
        for pilot,snapshot in zip(pilots,body['pilot_snapshots']):
            restore=getattr(pilot,'restore',None)
            if not callable(restore):raise CheckpointError('Pilot does not support exact snapshot restoration.')
            try:
                runner._bounded('restore',lambda:restore(_json(snapshot)))
            except Exception as exc:
                raise CheckpointError('Pilot snapshot restoration failed.') from exc
    runner._decisions=body['decisions'];runner._faults=body['faults'];runner._error=body['error'];runner._stop=body['stop_reason']
    runner._budget_error=body.get('budget_error');runner._policy_ids=body.get('policy_ids',[None,None])
    return runner


def save_checkpoint(path,checkpoint):
    _verify_checkpoint(checkpoint)
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name(path.name+'.tmp-'+str(os.getpid()))
    descriptor=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(descriptor,'w') as stream:
            json.dump(checkpoint,stream,sort_keys=True,ensure_ascii=False,allow_nan=False)
            stream.write('\n');stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path)
    finally:
        if temporary.exists():temporary.unlink()


def load_checkpoint(path):
    path=Path(path)
    if path.stat().st_size>64*1024*1024:
        raise CheckpointError('Checkpoint exceeds the JSON size limit.')
    def invalid_constant(value):raise CheckpointError('Nonfinite JSON value: '+value)
    checkpoint=json.loads(path.read_text(),parse_constant=invalid_constant)
    _verify_checkpoint(checkpoint)
    return checkpoint
