"""Small win-only program-search and observed-skill research prototypes.

These are local adaptations, not faithful reproductions of either paper:
PPS searches a bounded JSON scoring DSL instead of geometric agentic sketching;
Voyager retains legal observed action patterns instead of calling an LLM or
executing generated code. Neither starts with card recipes or action rewards.
Both evolve their own legal decks using only resolved match wins/losses.

Primary algorithm descriptions (no external game-engine source consulted):
https://arxiv.org/abs/2609.24025
https://voyager.minedojo.org/
"""
from collections import Counter
from copy import deepcopy
import hashlib
import json
import math
import random

import numpy as np
import experiment_features as feature_codec

from experiment_features import (ACTION_DIM, STATE_DIM, action_features,
    state_features, action_signature, legal_deck, mutate_deck, rng_state,
    restore_rng)


MAX_PROGRAM_NODES=40
MAX_PROGRAM_DEPTH=3
MAX_SKILL_LENGTH=4
FITNESS_TRIALS_PER_CANDIDATE=4
MAX_PROGRAM_TERMS=10


def _feature_spec(version):
    if type(version) is not int or version not in (1,2):
        raise ValueError('Unsupported program feature version.')
    if version==1:
        return STATE_DIM,ACTION_DIM,state_features,action_features
    return (feature_codec.STATE_DIM_V2,feature_codec.ACTION_DIM_V2,
            feature_codec.state_features_v2,feature_codec.action_features_v2)


def neutral_program():
    return {'op':'sum','terms':[]}


def validate_program(program,feature_dim=ACTION_DIM):
    """Validate the complete bounded DSL; there is no Python/text execution."""
    count=0
    def walk(node,depth):
        nonlocal count
        count+=1
        if count>MAX_PROGRAM_NODES or depth>MAX_PROGRAM_DEPTH or not isinstance(node,dict):
            raise ValueError('Scoring program exceeds its structural bounds.')
        kind=node.get('op')
        if kind=='sum':
            if set(node)!={'op','terms'} or not isinstance(node['terms'],list):
                raise ValueError('Malformed sum program.')
            for child in node['terms']:
                walk(child,depth+1)
        elif kind=='linear':
            if set(node)!={'op','feature','weight'}:
                raise ValueError('Malformed linear program.')
            feature(node['feature']);number(node['weight'],8)
        elif kind=='if':
            if set(node)!={'op','condition','then','else'}:
                raise ValueError('Malformed conditional program.')
            condition=node['condition']
            if not isinstance(condition,dict) or set(condition)!={'feature','comparison','threshold'}:
                raise ValueError('Malformed program condition.')
            feature(condition['feature']);number(condition['threshold'],10)
            if condition['comparison'] not in {'>=','<='}:
                raise ValueError('Unknown program comparison.')
            walk(node['then'],depth+1);walk(node['else'],depth+1)
        else:
            raise ValueError('Unknown scoring-program operator.')
    def feature(value):
        if type(value) is not int or not 0<=value<feature_dim:
            raise ValueError('Invalid public-action feature index.')
    def number(value,bound):
        if type(value) not in {float,int} or not math.isfinite(value) or abs(value)>bound:
            raise ValueError('Invalid bounded numeric program literal.')
    walk(program,0)
    return program


def program_scores(program,features,feature_dim=ACTION_DIM):
    validate_program(program,feature_dim)
    values=np.asarray(features,dtype=np.float64)
    if values.ndim!=2 or values.shape[1]!=feature_dim or not np.isfinite(values).all():
        raise ValueError('Invalid public-action feature matrix.')
    def run(node):
        kind=node['op']
        if kind=='sum':
            return sum((run(child) for child in node['terms']),np.zeros(len(values)))
        if kind=='linear':
            return values[:,node['feature']]*node['weight']
        condition=node['condition'];left=values[:,condition['feature']]
        selected=left>=condition['threshold'] if condition['comparison']=='>=' else left<=condition['threshold']
        return np.where(selected,run(node['then']),run(node['else']))
    return run(program)


def _program_mutation(program,rng,feature_dim=ACTION_DIM,state_dim=STATE_DIM,covariates=None,choice_indices=None):
    """Local structural/numeric search over observed public feature ranges.

    Shared-state linear leaves cannot rank actions. They remain valid in old
    programs, while new leaves use observed action-varying dimensions. Shared
    state can still condition a branch. No dimension receives a preferred sign.
    """
    covariates=covariates or {}
    varying=covariates.get('varying',[])
    choice_indices=list(range(state_dim,feature_dim)) if choice_indices is None else list(choice_indices)
    leaves=[i for i in choice_indices if i<len(varying) and varying[i]]
    leaves=leaves or choice_indices
    low=covariates.get('minimum',[]);high=covariates.get('maximum',[])
    conditions=[i for i in range(feature_dim) if i<len(low) and low[i]<high[i]]
    def threshold(feature):
        return rng.uniform(low[feature],high[feature]) if feature<len(low) else rng.uniform(0,1)
    def leaf():
        return {'op':'linear','feature':rng.choice(leaves),'weight':rng.uniform(-2,2)}
    def term():
        if rng.random()<.5:return leaf()
        feature=rng.choice(conditions) if conditions else rng.randrange(feature_dim)
        return {'op':'if','condition':{'feature':feature,'comparison':rng.choice(['>=','<=']),
                'threshold':threshold(feature)},'then':leaf(),'else':leaf()}
    for _ in range(64):
        result=deepcopy(program);terms=result['terms'];draw=rng.random()
        if not terms or draw<.3:
            if len(terms)<MAX_PROGRAM_TERMS:terms.append(term())
            else:terms[rng.randrange(len(terms))]=term()
        elif draw<.4 and len(terms)>1:
            terms.pop(rng.randrange(len(terms)))
        elif draw<.85:
            node=rng.choice(terms)
            if node['op']=='if' and rng.random()<.4:
                condition=node['condition'];feature=condition['feature']
                condition['threshold']=threshold(feature)
            else:
                if node['op']=='if':node=node[rng.choice(['then','else'])]
                node['weight']=max(-8,min(8,node['weight']+rng.gauss(0,.4)))
                if node['feature'] not in choice_indices:node['feature']=rng.choice(leaves)
        else:terms[rng.randrange(len(terms))]=term()
        try:validate_program(result,feature_dim)
        except ValueError:continue
        if result!=program:return result
    raise ValueError('Could not generate a bounded scoring mutation.')


def _outcome(episode,fallback=None):
    reward=episode.get('reward',fallback)
    won=episode.get('won')
    if 'reward' not in episode and fallback is None and type(won) is bool:
        reward=int(won)
    if reward is None:
        return None
    if type(reward) not in {int,float,bool} or reward not in (0,1):
        raise ValueError('Only resolved match-win rewards 0 or 1 are accepted.')
    if type(won) is bool and int(won)!=reward:
        raise ValueError('Match reward contradicts the recorded winner.')
    if 'won' in episode and won is None:
        raise ValueError('Unresolved episodes cannot carry a win reward.')
    return int(reward)


def _validated_steps(cards,episode,state_encoder=state_features,state_dim=STATE_DIM,signature_encoder=action_signature):
    """Verify observed legality, not unobserved counterfactual transitions."""
    result=[];previous_length=None
    for step in episode.get('steps',[]):
        view=step.get('view');index=step.get('action_index')
        if not isinstance(view,dict) or type(index) is not int:
            raise ValueError('A training step needs its public view and chosen index.')
        if view.get('seat')!=episode.get('seat',view.get('seat')):
            raise ValueError('An episode must contain its own player decisions.')
        if not 0<=index<len(view.get('legal_actions',[])):
            raise ValueError('A training action was not among its observed legal actions.')
        length=len(view.get('history',[]))
        if previous_length is not None and length<=previous_length:
            raise ValueError('Training decisions must be in chronological pre-state order.')
        previous_length=length
        state=state_encoder(cards,view)
        if state.shape!=(state_dim,) or not np.isfinite(state).all():
            raise ValueError('Invalid public training-state features.')
        signature=signature_encoder(cards,view,index)
        result.append((view,index,signature))
    return result


class _DeckPopulation:
    """Joint candidates, ranked exclusively by their own completed match wins."""
    kind=None

    def __init__(self,cards,own_deck,seed=0,population_size=4,feature_version=1,action_exploration=.05):
        if not legal_deck(cards,own_deck) or len(own_deck)!=60:
            raise ValueError('A local prototype requires its own legal 60-card deck.')
        if type(population_size) is not int or not 2<=population_size<=32:
            raise ValueError('Population size must be between 2 and 32.')
        self.cards=deepcopy(cards)
        self._set_feature_version(feature_version)
        self.covariates={}
        self.feature_migration=None
        if type(action_exploration) not in (float,int) or not math.isfinite(action_exploration) or not 0<=action_exploration<=1:
            raise ValueError('Invalid uniform action-exploration probability.')
        self.action_exploration=float(action_exploration)
        self.rng=random.Random(seed)
        self.seed=seed
        self.population_size=population_size
        self.generation=0
        self.next_id=0
        self.active=0
        self.updates=0
        self.trials_per_candidate=FITNESS_TRIALS_PER_CANDIDATE
        self.population=[]
        for index in range(population_size):
            deck=list(own_deck) if index==0 else mutate_deck(self.cards,list(own_deck),self.rng)
            self.population.append(self._candidate(deck,neutral_program()))

    def _set_feature_version(self,version):
        self.state_dim,self.action_dim,self._state_features,self._action_features=_feature_spec(version)
        self.feature_version=version
        self._action_signature=(action_signature if version==1 else feature_codec.action_signature_v2)
        self.action_choices=(list(range(STATE_DIM,ACTION_DIM)) if version==1
                             else list(feature_codec.ACTION_CHOICE_INDICES_V2))

    def _scores(self,view):
        return program_scores(self.population[self.active]['program'],self._action_features(self.cards,view),self.action_dim)

    def _fallback(self,view):
        scores=self._scores(view)
        best=np.flatnonzero(np.isclose(scores,np.max(scores),rtol=0,atol=1e-12)).tolist()
        # Neutral/tied policies already sample every action. Otherwise retain
        # uniform support for every offered legal action, without a game rule
        # preference or an intermediate reward.
        if len(best)<len(scores) and self.rng.random()<self.action_exploration:
            return self.rng.randrange(len(scores))
        return self.rng.choice(best)

    def _candidate(self,deck,program):
        cid=f'{self.kind}:{self.next_id}'
        self.next_id+=1
        return {'id':cid,'deck':sorted(deck),'program':deepcopy(program),'games':0,'wins':0,
                'fitness_games':0,'fitness_wins':0,'last_fitness_games':0,'last_fitness_wins':0}

    @property
    def policy_id(self):
        return self.population[self.active]['id']

    def propose_deck(self):
        return list(self.population[self.active]['deck'])

    def _mutate_candidate_deck(self,deck):
        return mutate_deck(self.cards,deck,self.rng)

    def _child_program(self,parent):
        return _program_mutation(parent['program'],self.rng,self.action_dim,self.state_dim,
                                 self.covariates,self.action_choices)

    def _evolve(self):
        if any(c['fitness_games']<self.trials_per_candidate for c in self.population):
            raise ValueError('Fitness selection requires a completed trial cohort for every candidate.')
        # Randomize exact ties using the checkpointed RNG. Insertion order and
        # lifetime age supply no preference for a one-win founder.
        ranked=list(self.population);self.rng.shuffle(ranked)
        ranked.sort(key=lambda c:c['fitness_wins']/c['fitness_games'],reverse=True)
        elite=deepcopy(ranked[0])
        elite['last_fitness_games']=elite['fitness_games']
        elite['last_fitness_wins']=elite['fitness_wins']
        elite['fitness_games']=0;elite['fitness_wins']=0
        parents=ranked[:max(1,self.population_size//2)]
        self.population=[elite]
        while len(self.population)<self.population_size:
            parent=self.rng.choice(parents)
            # Separate pilot-only and deck-only proposals make improvements on
            # either axis survivable; every third proposal explores both.
            mode=(self.generation+len(self.population)-1)%3
            deck=list(parent['deck']) if mode==0 else self._mutate_candidate_deck(parent['deck'])
            program=deepcopy(parent['program']) if mode==1 else self._child_program(parent)
            self.population.append(self._candidate(deck,program))
        self.generation+=1
        self.active=0

    def _episode_candidate(self,episode):
        policy_id=episode.get('policy_id',self.policy_id)
        candidate=next((c for c in self.population if c['id']==policy_id),None)
        if candidate is None:
            raise ValueError('Episode refers to an unknown population candidate.')
        if sorted(episode.get('deck',candidate['deck']))!=candidate['deck']:
            raise ValueError('Episode deck does not match its pilot candidate.')
        return candidate

    def update(self,episodes,reward=None):
        episodes=[episodes] if isinstance(episodes,dict) else list(episodes)
        # Validate the whole batch before mutating the learned population.
        prepared=[]
        for episode in episodes:
            outcome=_outcome(episode,reward)
            if outcome is not None:
                steps=_validated_steps(self.cards,episode,self._state_features,self.state_dim,self._action_signature)
                prepared.append((episode,outcome,self._episode_candidate(episode),steps,
                                 self._validate_episode_metadata(episode,steps)))
        scheduled=Counter(candidate['id'] for _,_,candidate,_,_ in prepared)
        if any(c['fitness_games']+scheduled[c['id']]>self.trials_per_candidate for c in self.population):
            raise ValueError('Training batch exceeds a candidate\'s remaining generation trial quota.')
        for episode,outcome,candidate,steps,metadata in prepared:
            candidate['games']+=1;candidate['wins']+=outcome
            candidate['fitness_games']+=1;candidate['fitness_wins']+=outcome
            self._learn_episode(episode,outcome,steps,metadata)
        if prepared:
            self.updates+=1
            eligible=[i for i,c in enumerate(self.population) if c['fitness_games']<self.trials_per_candidate]
            if eligible:
                # Complete one even-sized trial block before moving on. With
                # the trainer's alternating starts this gives each candidate
                # both roles; a population-sized round robin would parity-lock
                # even-sized populations to one starting role per candidate.
                self.active=eligible[0]
            else:
                self._evolve()
        return {'resolved_episodes':len(prepared),'generation':self.generation,
                'policy_id':self.policy_id,'objective':'resolved_match_win_only'}

    def _validate_episode_metadata(self,episode,steps):
        return None

    def _learn_episode(self,episode,outcome,steps,metadata=None):
        # Feature ranges are covariates, not rewards. A bounded deterministic
        # sample from wins and losses supplies mutation scales without naming
        # actions/cards or preferring a direction of game progress.
        if not steps:return
        sampled=steps[::max(1,len(steps)//16)][:16]
        matrices=[self._action_features(self.cards,view) for view,_,_ in sampled]
        low=np.min(np.concatenate(matrices),axis=0);high=np.max(np.concatenate(matrices),axis=0)
        varying=np.any([np.ptp(matrix,axis=0)>1e-12 for matrix in matrices],axis=0)
        if self.covariates:
            low=np.minimum(low,self.covariates['minimum']);high=np.maximum(high,self.covariates['maximum'])
            varying=np.logical_or(varying,self.covariates['varying'])
        self.covariates={'minimum':low.tolist(),'maximum':high.tolist(),'varying':varying.tolist()}

    def _snapshot_extra(self):
        return {}

    def snapshot(self):
        return {'schema_version':1,'kind':self.kind,'track':self.kind,'prototype':True,
                'program_search_version':2,'feature_version':self.feature_version,
                'state_dim':self.state_dim,'action_dim':self.action_dim,'covariates':deepcopy(self.covariates),
                'feature_migration':deepcopy(self.feature_migration),
                'action_exploration':self.action_exploration,
                'action_exploration_basis':'Uniform legal-action support; no action preference or extra reward.',
                'fitness_schema_version':2,'trials_per_candidate':self.trials_per_candidate,
                'fitness_objective':'recent equal-quota completed match wins; incumbent retested every generation',
                'faithful_paper_replication':False,'objective':'resolved_match_win_only',
                'policy_id':self.policy_id,'deck':self.propose_deck(),'own_deck':self.propose_deck(),'seed':self.seed,
                'population_size':self.population_size,'population':deepcopy(self.population),
                'active':self.active,'next_id':self.next_id,'generation':self.generation,
                'updates':self.updates,'rng_state':rng_state(self.rng),**self._snapshot_extra()}

    def restore(self,snapshot):
        if snapshot.get('kind')!=self.kind or snapshot.get('schema_version')!=1:
            raise ValueError('Incompatible prototype checkpoint.')
        feature_version=snapshot.get('feature_version',1)
        state_dim,action_dim,_,_=_feature_spec(feature_version)
        if snapshot.get('state_dim',state_dim)!=state_dim or snapshot.get('action_dim',action_dim)!=action_dim:
            raise ValueError('Checkpoint feature dimensions disagree with its version.')
        covariates=deepcopy(snapshot.get('covariates',{}))
        action_exploration=snapshot.get('action_exploration',.05)
        if (type(action_exploration) not in (float,int) or not math.isfinite(action_exploration)
                or not 0<=action_exploration<=1):
            raise ValueError('Invalid checkpoint action-exploration probability.')
        if covariates:
            if set(covariates)!={'minimum','maximum','varying'} or any(len(v)!=action_dim for v in covariates.values()):
                raise ValueError('Invalid checkpoint mutation covariates.')
            if (not np.isfinite(covariates['minimum']).all() or not np.isfinite(covariates['maximum']).all()
                    or any(type(v) is not bool for v in covariates['varying'])
                    or np.any(np.asarray(covariates['minimum'])>np.asarray(covariates['maximum']))):
                raise ValueError('Invalid checkpoint mutation ranges.')
        population=deepcopy(snapshot['population'])
        fitness_version=snapshot.get('fitness_schema_version',1)
        if fitness_version not in (1,2) or snapshot.get('trials_per_candidate',FITNESS_TRIALS_PER_CANDIDATE)!=FITNESS_TRIALS_PER_CANDIDATE:
            raise ValueError('Unsupported checkpoint fitness schedule.')
        if not 2<=len(population)<=32 or len(population)!=snapshot['population_size']:
            raise ValueError('Malformed checkpoint population.')
        ids=set()
        for candidate in population:
            if candidate['id'] in ids or not legal_deck(self.cards,candidate['deck']) or len(candidate['deck'])!=60:
                raise ValueError('Invalid checkpoint candidate.')
            ids.add(candidate['id']);validate_program(candidate['program'],action_dim)
            if type(candidate['games']) is not int or type(candidate['wins']) is not int or not 0<=candidate['wins']<=candidate['games']:
                raise ValueError('Invalid checkpoint match counts.')
            if fitness_version==1:
                # Old one-off observations remain lifetime evidence, without
                # fabricating membership in the new repeated-trial cohort.
                candidate.update(fitness_games=0,fitness_wins=0,last_fitness_games=0,last_fitness_wins=0)
            for prefix in ('fitness','last_fitness'):
                games=candidate.get(prefix+'_games');wins=candidate.get(prefix+'_wins')
                if (type(games) is not int or type(wins) is not int or not 0<=wins<=games<=FITNESS_TRIALS_PER_CANDIDATE
                        or games>candidate['games'] or wins>candidate['wins']):
                    raise ValueError('Invalid checkpoint repeated-fitness evidence.')
        if type(snapshot['active']) is not int or not 0<=snapshot['active']<len(population):
            raise ValueError('Invalid active candidate.')
        active=population[snapshot['active']]
        if (snapshot.get('policy_id',active['id'])!=active['id']
                or sorted(snapshot.get('deck',active['deck']))!=active['deck']
                or sorted(snapshot.get('own_deck',active['deck']))!=active['deck']):
            raise ValueError('Checkpoint proposal does not match its active candidate.')
        generator=restore_rng(snapshot['rng_state'])
        self._set_feature_version(feature_version)
        self._restore_extra(snapshot)
        self.population=population;self.population_size=len(population)
        self.active=snapshot['active'];self.next_id=snapshot['next_id']
        self.generation=snapshot['generation'];self.updates=snapshot['updates']
        self.seed=snapshot['seed'];self.rng=generator
        self.covariates=covariates
        self.feature_migration=deepcopy(snapshot.get('feature_migration'))
        self.action_exploration=float(action_exploration)
        self.trials_per_candidate=FITNESS_TRIALS_PER_CANDIDATE

    def _restore_extra(self,snapshot):
        pass

    def _restore_shell(self,cards):
        # Restore validates the supplied decks/programs and RNG below. Creating
        # and then discarding a fresh mutated population is unnecessary work
        # and can dominate an opponent factory outside game compute budgets.
        self.cards=deepcopy(cards)
        self.covariates={};self.feature_migration=None

    @classmethod
    def from_snapshot(cls,cards,snapshot,feature_version=None):
        pilot=cls.__new__(cls)
        pilot._restore_shell(cards)
        pilot.restore(snapshot)
        if feature_version is not None and feature_version!=pilot.feature_version:
            pilot.migrate_features(feature_version)
        return pilot

    def migrate_features(self,version):
        old=self.feature_version
        if version==old:return
        # V2 promises an exact legacy action prefix. Every V1 scoring node is
        # therefore a valid warm start, with identical pre-update rankings.
        preserve_programs=old==1 and version==2
        self._set_feature_version(version)
        self.covariates={}
        for candidate in self.population:
            if not preserve_programs:candidate['program']=neutral_program()
            for key in ('fitness_games','fitness_wins','last_fitness_games','last_fitness_wins'):candidate[key]=0
        self.feature_migration={'from':old,'to':version,'lifetime_outcomes_preserved':True,
                                'programs_preserved':preserve_programs,'cohort_fitness_reset':True}


class PPSPilot(_DeckPopulation):
    """Bounded JSON-program mutations co-evolved with complete legal decks."""
    kind='pps'

    def choose(self,view):
        actions=view['legal_actions']
        if not actions:
            raise ValueError('No legal action was supplied.')
        return self._fallback(view)

    def _snapshot_extra(self):
        return {'algorithm_source':'https://arxiv.org/abs/2609.24025',
                'adaptation':'Bounded JSON scoring DSL and evolutionary mutation; no agentic sketching or LLM.'}


def _signature_key(signature):
    return json.dumps(signature,sort_keys=True,separators=(',',':'),ensure_ascii=False)


def _skill_id(signatures):
    payload=json.dumps(signatures,sort_keys=True,separators=(',',':'),ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()[:24]


def _cards_in(value,cards):
    if isinstance(value,str):
        return {value} if value in cards else set()
    if isinstance(value,dict):
        return set().union(*(_cards_in(v,cards) for v in value.values())) if value else set()
    if isinstance(value,list):
        return set().union(*(_cards_in(v,cards) for v in value)) if value else set()
    return set()


def _decision_frame(view):
    observation=view['observation']
    return {'own_turn':observation['active']==view['seat'],
            'selection':(observation.get('selection') or {}).get('kind'),
            'pending':bool(observation.get('pending')),'bag':bool(observation.get('bag')),
            'singing':bool(observation.get('singing'))}


def _consecutive_decisions(first,second):
    # Learner episodes omit the rival's decisions. Adjacent list entries are
    # therefore not automatically a contiguous, reusable action sequence.
    return (first['observation']['turn']==second['observation']['turn']
            and first['observation']['active']==second['observation']['active']
            and len(second.get('history',[]))==len(first.get('history',[]))+1)


def _retrieval_context(view):
    observation={k:v for k,v in view['observation'].items() if k!='public_events'}
    return hashlib.sha256(json.dumps(observation,sort_keys=True,separators=(',',':'),
                                    ensure_ascii=False,allow_nan=False).encode()).hexdigest()


class VoyagerPilot(_DeckPopulation):
    """Retrieve and compose legal observed patterns from own winning episodes.

    A retained skill is not a proved combo: its actions were legal when
    observed in a winning match. Preconditions are public-feature proximity
    and an available first action, and every continuation is checked against
    the current legal-action list. No hidden simulator or code execution.
    """
    kind='voyager'

    def __init__(self,cards,own_deck,seed=0,population_size=4,skills_enabled=True,feature_version=1,action_exploration=.05):
        self._initialize_skill_state(skills_enabled)
        super().__init__(cards,own_deck,seed,population_size,feature_version,action_exploration)

    def _initialize_skill_state(self,skills_enabled=True):
        if type(skills_enabled) is not bool:
            raise ValueError('skills_enabled must be a boolean.')
        self.skills={}
        self.pending=None
        self.last_history_length=None
        self.last_turn=None
        self.explore_next=False
        self.used_contexts=[]
        self.skills_enabled=skills_enabled
        self.legacy_skill_archive={}
        self.execution_log=[]
        self.execution_policy_id=None
        self.applicability_log=[]
        self.skill_usage={'decisions':0,'eligible':0,'starts':0,'continuations':0,'completed':0,'aborted':0}
        self.max_skills=128
        self.max_new_per_episode=64
        self.retrieval_radius=.5
        self.exploration_floor=.25

    def _restore_shell(self,cards):
        super()._restore_shell(cards)
        self._initialize_skill_state()

    def _record_execution(self,view,index,sid,position):
        if position and (not self.execution_log or self.execution_log[-1]['skill_id']!=sid
                         or self.execution_log[-1]['position']!=position-1
                         or self.execution_log[-1]['history_length']+1!=len(view.get('history',[]))):
            # A pre-v3 mid-macro checkpoint can resume its legal choice, but
            # cannot invent an observed start for new execution credit.
            return index
        self.execution_policy_id=self.policy_id
        self.execution_log.append({'skill_id':sid,'position':position,
            'history_length':len(view.get('history',[])),
            'action':deepcopy(view['legal_actions'][index])})
        return index

    def _record_applicability(self,view,success):
        if self.pending and 'start_history_length' in self.pending:
            self.applicability_log.append({'skill_id':self.pending['id'],'success':success,
                'start_history_length':self.pending['start_history_length'],
                'end_history_length':len(view.get('history',[]))})

    def _applicable_start(self,skill,current):
        failures=skill.get('failed_start_states',[])
        # A single interrupted attempt can be stochastic. Require repeated
        # observed failures, and never exclude an equidistant supported start.
        if len(failures)<2:return True
        positives=[skill['state']]+skill.get('completed_start_states',[])
        distance=lambda row:float(np.mean((current-np.asarray(row))**2))
        return min(map(distance,failures))+1e-12>=min(map(distance,positives))

    def _confidence(self,skill):
        # Presence in a winning trajectory is discovery evidence, not evidence
        # that retrieval helped. Only actual executions supply this estimate.
        return (skill.get('execution_wins',0)+1)/(skill.get('execution_games',0)+2)

    def choose(self,view):
        count=len(view['legal_actions'])
        if not count:
            raise ValueError('No legal action was supplied.')
        length=len(view.get('history',[]));turn=view['observation']['turn']
        new_game=(length==0 and self.last_history_length!=0) or (self.last_history_length is not None and length<self.last_history_length)
        if new_game:
            self.pending=None;self.used_contexts=[];self.explore_next=False
            self.execution_log=[];self.execution_policy_id=None
            self.applicability_log=[]
        elif self.last_turn is not None and turn!=self.last_turn:
            self.explore_next=bool(self.pending) or self.explore_next
            self._record_applicability(view,False)
            self.pending=None;self.used_contexts=[]
        self.last_history_length=length
        self.last_turn=turn
        self.skill_usage['decisions']+=1
        if not self.skills_enabled:
            self.pending=None
            return self._fallback(view)
        signatures=[self._action_signature(self.cards,view,index) for index in range(count)]
        keys=[_signature_key(signature) for signature in signatures]
        current=self._state_features(self.cards,view)
        if self.pending:
            skill=self.skills.get(self.pending['id']);position=self.pending['position']
            wanted=_signature_key(skill['steps'][position]) if skill else None
            matches=[i for i,key in enumerate(keys) if key==wanted]
            consecutive=(length==self.pending.get('history_length',-2)+1 and turn==self.pending.get('turn'))
            if matches and consecutive and self._precondition(skill,position,view,current):
                self.skill_usage['continuations']+=1
                self.pending['position']+=1
                self.pending['history_length']=length
                if self.pending['position']>=len(skill['steps']):
                    self.skill_usage['completed']+=1
                    self._record_applicability(view,True)
                    self.pending=None
                    self.explore_next=True
                return self._record_execution(view,self.rng.choice(matches),skill['id'],position)
            self.skill_usage['aborted']+=1
            self._record_applicability(view,False)
            self.pending=None
            self.explore_next=True
        # Every finished or interrupted macro hands control back to uniform
        # exploration. This bounds repeated program commitment without naming
        # preferred game actions or awarding intermediate progress rewards.
        if self.explore_next:
            self.explore_next=False
            return self._fallback(view)
        context=_retrieval_context(view)
        available=[]
        for skill in self.skills.values():
            matches=[i for i,key in enumerate(keys) if key==_signature_key(skill['steps'][0])]
            if not matches or skill['id']+':'+context in self.used_contexts:
                continue
            distance=float(np.sqrt(np.mean((current-np.asarray(skill['state']))**2)))
            if (distance<=self.retrieval_radius and self._precondition(skill,0,view,current)
                    and self._applicable_start(skill,current)):
                confidence=self._confidence(skill)
                available.append((confidence,-distance,skill,matches))
        if available:
            self.skill_usage['eligible']+=1
            best=max((confidence,distance) for confidence,distance,_,_ in available)
            options=[(skill,matches) for confidence,distance,skill,matches in available
                     if (confidence,distance)==best]
            if self.rng.random()<min(1-self.exploration_floor,best[0]):
                skill,matches=self.rng.choice(options)
                self.used_contexts.append(skill['id']+':'+context)
                self.used_contexts=self.used_contexts[-self.max_skills:]
                self.pending={'id':skill['id'],'position':1,'history_length':length,'turn':turn,
                              'start_history_length':length}
                self.skill_usage['starts']+=1
                return self._record_execution(view,self.rng.choice(matches),skill['id'],0)
        return self._fallback(view)

    def _precondition(self,skill,position,view,current):
        return (skill.get('chronology_version')==2 and skill['frames'][position]==_decision_frame(view)
                and float(np.sqrt(np.mean((current-np.asarray(skill['step_states'][position]))**2)))<=self.retrieval_radius)

    def _windows(self,steps,shuffle=True):
        windows=[(start,length) for length in range(2,MAX_SKILL_LENGTH+1)
                 for start in range(len(steps)-length+1)
                 if all(_consecutive_decisions(steps[i][0],steps[i+1][0]) for i in range(start,start+length-1))]
        if shuffle:self.rng.shuffle(windows)
        observed={}
        for start,length in windows:
            sequence=[signature for _,_,signature in steps[start:start+length]]
            observed.setdefault(_skill_id(sequence),(sequence,start))
        return observed

    def _new_skill(self,sid,sequence,start,steps,own,games=1,wins=1):
        views=[view for view,_,_ in steps[start:start+len(sequence)]]
        states=[self._state_features(self.cards,view).tolist() for view in views]
        return {'id':sid,'steps':deepcopy(sequence),'state':states[0],'step_states':states,
            'frames':[_decision_frame(view) for view in views],'chronology_version':2,
            'cards':sorted(_cards_in(sequence,self.cards)&set(own)),'games':games,'wins':wins,
            'execution_games':0,'execution_wins':0,'execution_completed_games':0,
            'failed_start_states':[],'completed_start_states':[],
            'verification':'observed legal consecutive same-turn actions in an own winning episode; not counterfactual proof'}

    def _validate_episode_metadata(self,episode,steps):
        if not self.execution_log:
            if self.applicability_log:raise ValueError('Applicability evidence lacks an executed start.')
            return {'execution':[],'applicability':[]}
        if episode.get('policy_id',self.policy_id)!=self.execution_policy_id:
            raise ValueError('Skill execution provenance belongs to another candidate.')
        observed={len(view.get('history',[])):(view,index) for view,index,_ in steps}
        previous=-1;running=None
        for row in self.execution_log:
            length=row.get('history_length');sid=row.get('skill_id');position=row.get('position')
            if (type(length) is not int or length<=previous or length not in observed or sid not in self.skills
                    or type(position) is not int or not 0<=position<len(self.skills[sid]['steps'])):
                raise ValueError('Invalid skill execution provenance.')
            view,index=observed[length]
            if (row.get('action')!=view['legal_actions'][index]
                    or self._action_signature(self.cards,view,index)!=self.skills[sid]['steps'][position]):
                raise ValueError('Skill execution does not match the recorded pre-state action.')
            if position:
                if running!=(sid,position-1,length-1):
                    raise ValueError('Skill execution lacks its consecutive recorded start.')
            running=(sid,position,length)
            previous=length
        applicability=[]
        for row in self.applicability_log:
            sid=row.get('skill_id');start=row.get('start_history_length');end=row.get('end_history_length')
            started=[r for r in self.execution_log if r['skill_id']==sid and r['position']==0 and r['history_length']==start]
            if (type(row.get('success')) is not bool or not started or type(end) is not int
                    or start>=end or end not in observed):
                raise ValueError('Invalid skill applicability provenance.')
            if row['success']:
                positions=[r['position'] for r in self.execution_log if r['skill_id']==sid and start<=r['history_length']<=end]
                if positions!=list(range(len(self.skills[sid]['steps']))):
                    raise ValueError('Completed applicability evidence lacks a complete executed macro.')
            start_view=observed[start][0]
            applicability.append({'skill_id':sid,'success':row['success'],
                                  'state':self._state_features(self.cards,start_view).tolist()})
        return {'execution':deepcopy(self.execution_log),'applicability':applicability}

    def _learn_episode(self,episode,outcome,steps,metadata=None):
        super()._learn_episode(episode,outcome,steps)
        execution=(metadata or {}).get('execution',[])
        executed={row['skill_id'] for row in execution}
        completed={row['skill_id'] for row in execution
                   if row['position']==len(self.skills[row['skill_id']]['steps'])-1}
        for sid in executed:
            skill=self.skills[sid]
            skill['execution_games']=skill.get('execution_games',0)+1
            skill['execution_wins']=skill.get('execution_wins',0)+outcome
            skill['execution_completed_games']=skill.get('execution_completed_games',0)+int(sid in completed)
        for row in (metadata or {}).get('applicability',[]):
            key='completed_start_states' if row['success'] else 'failed_start_states'
            skill=self.skills[row['skill_id']]
            skill[key]=(skill.get(key,[])+[row['state']])[-4:]
        self.execution_log=[];self.execution_policy_id=None
        self.applicability_log=[]
        self.pending=None;self.last_history_length=None;self.last_turn=None
        self.explore_next=False;self.used_contexts=[]
        # A bounded uniform sample of actual windows avoids a preference for
        # opening moves, long survival, hand size, or any named action pattern.
        observed=self._windows(steps)
        for sid,skill in self.skills.items():
            if sid in observed:
                skill['games']+=1;skill['wins']+=outcome
        if outcome!=1:
            self._prune_skills()
            return
        own=set(episode.get('deck',self.propose_deck()))
        added=0
        for sid,(sequence,start) in observed.items():
            if sid in self.skills:
                continue
            self.skills[sid]=self._new_skill(sid,sequence,start,steps,own)
            self.legacy_skill_archive.pop(sid,None)
            added+=1
            if added>=self.max_new_per_episode:
                break
        self._prune_skills()

    def _prune_skills(self):
        if len(self.skills)>self.max_skills:
            tested=[skill for skill in self.skills.values() if skill.get('execution_games',0)]
            untried=[skill for skill in self.skills.values() if not skill.get('execution_games',0)]
            self.rng.shuffle(tested)
            tested.sort(key=self._confidence,reverse=True)
            # Reserve a bounded discovery pool rather than immortalizing old
            # one-observation winners by a stable lexical tie-break.
            keep=tested[:self.max_skills*3//4];tested_kept=len(keep)
            slots=self.max_skills-len(keep)
            keep+=self.rng.sample(untried,min(slots,len(untried)))
            if len(keep)<self.max_skills:keep+=tested[tested_kept:tested_kept+self.max_skills-len(keep)]
            self.skills={skill['id']:skill for skill in keep}

    def revalidate_legacy_skills(self,episodes):
        """Recheck own completed training replays without crediting wins twice.

        Legacy checkpoints did not retain macro chronology/preconditions. Only
        an archived sequence with verified consecutive winning evidence is
        restored to execution; candidate outcome counts and RNG stay unchanged.
        """
        evidence={}
        for episode in episodes:
            outcome=_outcome(episode)
            if outcome is None:continue
            steps=_validated_steps(self.cards,episode,self._state_features,self.state_dim,self._action_signature)
            for sid,(sequence,start) in self._windows(steps,shuffle=False).items():
                if sid not in self.legacy_skill_archive:continue
                row=evidence.setdefault(sid,{'games':0,'wins':0,'proof':None})
                row['games']+=1;row['wins']+=outcome
                if outcome and row['proof'] is None:row['proof']=(sequence,start,steps,episode['deck'])
        restored=0
        for sid,row in evidence.items():
            if row['proof'] is None:continue
            sequence,start,steps,own=row['proof']
            self.skills[sid]=self._new_skill(sid,sequence,start,steps,own,row['games'],row['wins'])
            self.legacy_skill_archive.pop(sid);restored+=1
        self._prune_skills()
        if self.pending and self.pending['id'] not in self.skills:self.pending=None
        return {'restored':restored,'still_quarantined':len(self.legacy_skill_archive),
                'candidate_outcomes_recredited':0}

    def _mutate_candidate_deck(self,deck):
        result=super()._mutate_candidate_deck(deck)
        if not self.skills:
            return result
        # Required card identities are discovered only from the learner's own
        # retained winning patterns, never supplied as a preferred-card list.
        ranked=[skill for skill in self.skills.values() if skill['cards']]
        if not ranked:
            return result
        ranked=[skill for skill in ranked if skill.get('execution_games',0)>=4]
        if not ranked:return result
        weights=[self._confidence(skill) for skill in ranked]
        skill=self.rng.choices(ranked,weights=weights,k=1)[0]
        needed=Counter(skill['cards'])
        for cid in self.rng.sample(list(needed),len(needed)):
            if result.count(cid)>=4:
                continue
            for index in self.rng.sample(range(len(result)),len(result)):
                proposed=result[:index]+[cid]+result[index+1:]
                if legal_deck(self.cards,proposed):
                    result=proposed
                    break
        return sorted(result)

    def _snapshot_extra(self):
        return {'algorithm_source':'https://voyager.minedojo.org/',
                'adaptation':'Observed legal 2–4 action skills over evolved scoring fallback; executed terminal outcomes guide retrieval.',
                'skill_schema_version':3,'skills_enabled':self.skills_enabled,'exploration_floor':self.exploration_floor,
                'execution_log':deepcopy(self.execution_log),'execution_policy_id':self.execution_policy_id,
                'applicability_log':deepcopy(self.applicability_log),
                'skill_usage':deepcopy(self.skill_usage),
                'skills':deepcopy(self.skills),'pending':deepcopy(self.pending),
                'legacy_skill_archive':deepcopy(self.legacy_skill_archive),'explore_next':self.explore_next,
                'used_contexts':list(self.used_contexts),'last_turn':self.last_turn,
                'last_history_length':self.last_history_length,'max_skills':self.max_skills,
                'max_new_per_episode':self.max_new_per_episode,'retrieval_radius':self.retrieval_radius}

    def _restore_extra(self,snapshot):
        skills=deepcopy(snapshot['skills'])
        if len(skills)>128:
            raise ValueError('Checkpoint skill library exceeds its bound.')
        for sid,skill in skills.items():
            if sid!=skill['id'] or sid!=_skill_id(skill['steps']) or not 2<=len(skill['steps'])<=MAX_SKILL_LENGTH:
                raise ValueError('Invalid checkpoint skill sequence.')
            state=np.asarray(skill['state'],dtype=np.float64)
            if state.shape!=(self.state_dim,) or not np.isfinite(state).all():
                raise ValueError('Invalid checkpoint skill precondition.')
            if not set(skill['cards'])<=self.cards.keys() or not 1<=skill['wins']<=skill['games']:
                raise ValueError('Invalid checkpoint winning-skill evidence.')
            for key in ('execution_games','execution_wins','execution_completed_games'):skill.setdefault(key,0)
            for key in ('failed_start_states','completed_start_states'):
                skill.setdefault(key,[])
                if len(skill[key])>4:raise ValueError('Checkpoint applicability memory exceeds its bound.')
                for values in skill[key]:
                    if np.shape(values)!=(self.state_dim,) or not np.isfinite(values).all():
                        raise ValueError('Invalid checkpoint applicability state.')
            if (any(type(skill[key]) is not int for key in ('execution_games','execution_wins','execution_completed_games'))
                    or not 0<=skill['execution_wins']<=skill['execution_games']
                    or not 0<=skill['execution_completed_games']<=skill['execution_games']):
                raise ValueError('Invalid checkpoint skill execution counts.')
        legacy=deepcopy(snapshot.get('legacy_skill_archive',{}))
        if snapshot.get('skill_schema_version',1)<2:
            legacy.update(skills);skills={}
        for skill in skills.values():
            if skill.get('chronology_version')!=2 or len(skill.get('frames',[]))!=len(skill['steps']) or len(skill.get('step_states',[]))!=len(skill['steps']):
                raise ValueError('Checkpoint skill lacks validated step preconditions.')
            for state in skill['step_states']:
                values=np.asarray(state,dtype=np.float64)
                if values.shape!=(self.state_dim,) or not np.isfinite(values).all():
                    raise ValueError('Invalid checkpoint continuation precondition.')
            for frame in skill['frames']:
                if (not isinstance(frame,dict) or set(frame)!={'own_turn','selection','pending','bag','singing'}
                        or any(type(frame[key]) is not bool for key in ('own_turn','pending','bag','singing'))
                        or frame['selection'] is not None and not isinstance(frame['selection'],str)):
                    raise ValueError('Invalid checkpoint decision frame.')
        if len(legacy)>128:
            raise ValueError('Checkpoint legacy skill archive exceeds its bound.')
        pending=deepcopy(snapshot.get('pending'))
        if snapshot.get('skill_schema_version',1)<2:pending=None
        if pending and (pending['id'] not in skills or not 1<=pending['position']<len(skills[pending['id']]['steps'])):
            raise ValueError('Invalid checkpoint skill continuation.')
        if pending and (type(pending.get('history_length')) is not int or pending['history_length']<0
                        or type(pending.get('turn')) is not int or pending['turn']<1):
            raise ValueError('Invalid checkpoint continuation chronology.')
        if snapshot['max_skills']!=128 or snapshot['max_new_per_episode']!=64 or snapshot['retrieval_radius']!=.5:
            raise ValueError('Unsupported checkpoint skill-search bounds.')
        enabled=snapshot.get('skills_enabled',True)
        if type(enabled) is not bool or snapshot.get('exploration_floor',.25)!=.25:
            raise ValueError('Invalid checkpoint skill-execution configuration.')
        used=list(snapshot.get('used_contexts',[]))
        if len(used)>self.max_skills or any(not isinstance(key,str) for key in used):
            raise ValueError('Invalid checkpoint retrieval history.')
        self.skills=skills;self.pending=pending
        self.skills_enabled=enabled;self.legacy_skill_archive=legacy
        self.explore_next=bool(snapshot.get('explore_next',False));self.used_contexts=used
        self.last_turn=snapshot.get('last_turn')
        self.last_history_length=snapshot.get('last_history_length')
        execution_log=deepcopy(snapshot.get('execution_log',[]))
        if not isinstance(execution_log,list) or len(execution_log)>3000:
            raise ValueError('Invalid checkpoint execution log.')
        self.execution_log=execution_log;self.execution_policy_id=snapshot.get('execution_policy_id')
        self.applicability_log=deepcopy(snapshot.get('applicability_log',[]))
        if not isinstance(self.applicability_log,list) or len(self.applicability_log)>3000:
            raise ValueError('Invalid checkpoint applicability log.')
        usage=deepcopy(snapshot.get('skill_usage',dict.fromkeys(self.skill_usage,0)))
        if set(usage)!=set(self.skill_usage) or any(type(v) is not int or v<0 for v in usage.values()):
            raise ValueError('Invalid checkpoint skill usage counters.')
        self.skill_usage=usage

    def migrate_features(self,version):
        if version==self.feature_version:return
        # These vectors encode a specific schema. Preserve discovered patterns
        # as nonexecuting history; never reinterpret their numerical positions.
        legacy={**self.legacy_skill_archive,**deepcopy(self.skills)}
        super().migrate_features(version)
        self.legacy_skill_archive=dict(list(legacy.items())[-self.max_skills:]);self.skills={}
        self.pending=None;self.execution_log=[];self.execution_policy_id=None
        self.applicability_log=[]
        self.last_history_length=None;self.last_turn=None;self.used_contexts=[];self.explore_next=False

    @classmethod
    def from_snapshot(cls,cards,snapshot,skills_enabled=None,feature_version=None):
        pilot=super().from_snapshot(cards,snapshot,feature_version=feature_version)
        if skills_enabled is not None:
            if type(skills_enabled) is not bool:raise ValueError('skills_enabled must be a boolean.')
            pilot.skills_enabled=skills_enabled
            if not skills_enabled:pilot.pending=None
        return pilot
