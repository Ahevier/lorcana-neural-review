"""Two independent pilot prototypes: local finite-choice model and neural self-play.

Switch supplies a decision boundary, not a learning algorithm. Its feedback is
an outcome memory plus an archive of its own proposed decks. The neural learner
uses terminal win/loss policy gradients and a learned value baseline.
"""
from collections import Counter
from copy import deepcopy
from contextlib import contextmanager
import hashlib
import json
import random
import time
from urllib.parse import urlparse
from urllib.error import URLError
from urllib.request import Request,urlopen

import numpy as np

from experiment_features import (ACTION_DIM,STATE_DIM,action_features,state_features,action_signature,action_signature_v2,
                                random_legal_deck,mutate_deck,legal_deck,rng_state,restore_rng)

PUBLIC_MODEL_CARD_COLUMNS=('id','label','type','cost','strength','willpower','lore','inkable',
    'colors','classifications','keywords','song','move_cost','base_name','names','shift_names','source_text')


def _model_json(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False)


def _model_prompt_size(text):
    # The backend declares a character cap. Also honor it in UTF-8 bytes, so
    # non-ASCII rules glyphs cannot turn a bounded request into a larger one.
    return len(text.encode('utf-8'))


def _lossless_model_payload(value):
    """Dictionary-code repeated JSON facts; no factual summaries or truncation.

    The reserved reference key is absent from the original object, so expansion
    is unambiguous even when public JSON contains reference-like dictionaries.
    Children enter the dictionary before parents, making it acyclic.
    """
    counts=Counter();examples={};keys=set()
    def collect(node):
        if isinstance(node,dict):
            keys.update(node)
            for child in node.values():collect(child)
        elif isinstance(node,list):
            for child in node:collect(child)
        else:
            if not isinstance(node,str):return
        text=_model_json(node)
        if len(text)>=48:counts[text]+=1;examples.setdefault(text,node)
    collect(value)
    marker='$switch_ref'
    while marker in keys:marker+='_' 
    selected=[text for text,count in counts.items() if count>1 and (count-1)*len(text)>count*24+32]
    selected.sort(key=lambda text:(len(text),text))
    indices={};dictionary=[]
    def encode(node,top=False):
        text=_model_json(node) if isinstance(node,(dict,list,str)) else None
        if not top and text in indices:return {marker:indices[text]}
        if isinstance(node,dict):return {key:encode(child) for key,child in node.items()}
        if isinstance(node,list):return [encode(child) for child in node]
        return node
    for text in selected:
        encoded=encode(examples[text],top=True)
        indices[text]=len(dictionary);dictionary.append(encoded)
    result={'encoding':'lossless-json-dictionary-v1','reference_key':marker,
            'decode':'Recursively replace each single-key reference object with that dictionary entry. Context and all candidate facts are complete. Select the local index in value.options.',
            'dictionary':dictionary,'value':encode(value)}
    return _model_json(result)


def _expand_model_payload(payload):
    """Reference decoder used to verify exact factual preservation."""
    if isinstance(payload,str):payload=json.loads(payload)
    if payload.get('encoding')!='lossless-json-dictionary-v1':return payload
    marker=payload['reference_key'];dictionary=payload['dictionary'];expanded={}
    def decode(node):
        if isinstance(node,dict):
            if set(node)=={marker}:
                index=node[marker]
                if index not in expanded:expanded[index]=decode(dictionary[index])
                return deepcopy(expanded[index])
            return {key:decode(child) for key,child in node.items()}
        if isinstance(node,list):return [decode(child) for child in node]
        return node
    return decode(payload['value'])


class ModelBudgetExceeded(RuntimeError):
    budget_exhausted=True
    retryable=False


class ModelRequestTimeout(ModelBudgetExceeded):
    """A single slow request is not exhaustion of the whole campaign."""
    retryable=True


class ModelContextExceeded(ModelBudgetExceeded):
    retryable=True


def public_cards(catalog):
    return {cid:deepcopy({k:v for k,v in c.items() if k not in {'clarifications','printing_aliases','printed_name_aliases'}})
            for cid,c in catalog['definitions'].items()}


class RandomPilot:
    """Untrained control. It carries no hand-authored Lorcana strategy."""
    def __init__(self,cards,own_deck,seed=0):
        self.cards=cards;self.own_deck=sorted(own_deck);self.rng=random.Random(seed)

    def choose(self,view):return self.rng.randrange(len(view['legal_actions']))
    @property
    def policy_id(self):return self.snapshot()['policy_id']
    def propose_deck(self):return list(self.own_deck)
    def update(self,episodes,reward=None):return None
    def snapshot(self):return {'track':'random','own_deck':self.own_deck,'rng':rng_state(self.rng),'policy_id':'untrained_random'}
    def restore(self,snapshot):
        kwargs={'decision_model':self.model} if hasattr(self,'model') else {}
        restored=type(self).from_snapshot(self.cards,snapshot,**kwargs)
        self.__dict__.update(restored.__dict__)
    @classmethod
    def from_snapshot(cls,cards,snapshot):
        p=cls(cards,snapshot['own_deck']);p.rng=restore_rng(snapshot['rng']);return p


class HeuristicPilot(RandomPilot):
    """Evaluation-only legacy reference, with its strategy bias labeled."""
    def choose(self,view):
        from search import choose_action
        action=choose_action(self.cards,view['observation'],view['legal_actions'],self.rng)
        return view['legal_actions'].index(action)

    def snapshot(self):return {**super().snapshot(),'track':'legacy_reference','policy_id':'legacy_heuristic_reference'}


class NeuralPilot(RandomPilot):
    def __init__(self,cards,own_deck,seed=0,width=16,learning_rate=.03):
        if type(width) is not int or not 1<=width<=128 or not 0<learning_rate<=1:
            raise ValueError('Invalid local neural pilot size or learning rate.')
        super().__init__(cards,own_deck,seed)
        r=np.random.default_rng(seed)
        self.W=r.normal(0,.04,(ACTION_DIM,width));self.b=np.zeros(width)
        self.u=r.normal(0,.04,width);self.v=np.zeros(STATE_DIM);self.vb=0.
        self.learning_rate=learning_rate;self.updates=0;self.games=0;self.archive=[]
        self.deck_trial_games=0;self.deck_cycles=0;self.deck_trial_quota=4

    @staticmethod
    def deck_score(row):
        outcomes=row.get('recent_outcomes',[])
        return (1+sum(outcomes))/(2+len(outcomes))

    def _next_deck_trial(self):
        # A challenger gets repeated terminal trials before admission. Fair
        # ties and scheduled unchanged-deck retests prevent lucky founders
        # from remaining immortal parents after a single winning sample.
        self.rng.shuffle(self.archive)
        self.archive=sorted(self.archive,key=self.deck_score,reverse=True)[:8]
        self.deck_cycles+=1;self.deck_trial_games=0
        if self.deck_cycles%2:
            row=min(self.archive,key=lambda r:(len(r.get('recent_outcomes',[])),r.get('last_tested',0)))
            self.own_deck=list(row['deck'])
        else:
            parent=max(self.archive,key=lambda r:self.rng.betavariate(1+sum(r.get('recent_outcomes',[])),
                           1+len(r.get('recent_outcomes',[]))-sum(r.get('recent_outcomes',[]))))
            self.own_deck=mutate_deck(self.cards,parent['deck'],self.rng)

    def _policy(self,view):
        x=action_features(self.cards,view);h=np.tanh(x@self.W+self.b)
        z=h@self.u;z-=z.max();p=np.exp(z);p/=p.sum()
        return x,h,p

    def choose(self,view):
        _,_,p=self._policy(view)
        return self.rng.choices(range(len(p)),weights=p,k=1)[0]

    def update(self,episodes,reward=None):
        if isinstance(episodes,dict):episodes=[episodes]
        for episode in episodes:
            result=episode.get('reward',reward)
            if result is None:continue
            result=float(result)
            if result not in {0.,1.}:raise ValueError('Neural pilot learns only completed win/loss outcomes.')
            steps=episode.get('steps',[])
            gradients=[np.zeros_like(self.W),np.zeros_like(self.b),np.zeros_like(self.u),np.zeros_like(self.v),0.]
            for step in steps:
                x,h,p=self._policy(step['view']);index=step['action_index']
                features=state_features(self.cards,step['view'])
                value=1/(1+np.exp(-np.clip(features@self.v+self.vb,-30,30)))
                d=-p;d[index]+=1;d*=result-value
                gradients[2]+=h.T@d
                hidden=d[:,None]*self.u[None,:]*(1-h*h)
                gradients[0]+=x.T@hidden;gradients[1]+=hidden.sum(axis=0)
                delta=(result-value)*value*(1-value)
                gradients[3]+=delta*features;gradients[4]+=delta
            scale=self.learning_rate/max(1,len(steps))
            self.W+=scale*np.clip(gradients[0],-20,20);self.b+=scale*np.clip(gradients[1],-20,20)
            self.u+=scale*np.clip(gradients[2],-20,20);self.v+=scale*np.clip(gradients[3],-20,20)
            self.vb+=scale*float(gradients[4]);self.updates+=bool(steps);self.games+=1
            deck=sorted(episode.get('deck',self.own_deck))
            row=next((r for r in self.archive if r['deck']==deck),None)
            if row is None:
                row={'deck':deck,'wins':0,'games':0,'recent_outcomes':[],'last_tested':0};self.archive.append(row)
            row['games']+=1;row['wins']+=int(result)
            row['recent_outcomes']=(row.get('recent_outcomes',[])+[int(result)])[-8:]
            row['last_tested']=self.games
            if deck==sorted(self.own_deck):
                self.deck_trial_games+=1
                if self.deck_trial_games>=self.deck_trial_quota:self._next_deck_trial()

    def snapshot(self):
        return {'track':'neural','own_deck':self.own_deck,'rng':rng_state(self.rng),
                'W':self.W.tolist(),'b':self.b.tolist(),'u':self.u.tolist(),'v':self.v.tolist(),'vb':self.vb,
                'learning_rate':self.learning_rate,'updates':self.updates,'games':self.games,'archive':deepcopy(self.archive),
                'deck_search_version':2,'deck_trial_games':self.deck_trial_games,'deck_cycles':self.deck_cycles,
                'deck_trial_quota':self.deck_trial_quota,
                'policy_id':'neural:'+hashlib.sha256(self.W.tobytes()+self.u.tobytes()).hexdigest()[:16]}

    @classmethod
    def from_snapshot(cls,cards,snapshot):
        p=cls(cards,snapshot['own_deck'],width=len(snapshot['b']),learning_rate=snapshot['learning_rate'])
        for key in ['W','b','u','v']:setattr(p,key,np.asarray(snapshot[key],dtype=np.float64))
        expected={'W':(ACTION_DIM,len(p.b)),'b':(len(p.b),),'u':(len(p.b),),'v':(STATE_DIM,)}
        if any(getattr(p,key).shape!=shape or not np.isfinite(getattr(p,key)).all() for key,shape in expected.items()):
            raise ValueError('Invalid neural checkpoint arrays.')
        for key in ['vb','updates','games','archive']:setattr(p,key,deepcopy(snapshot[key]))
        for row in p.archive:
            row.setdefault('recent_outcomes',[]);row.setdefault('last_tested',0)
            if (len(row['recent_outcomes'])>8 or any(type(x) is not int or x not in {0,1} for x in row['recent_outcomes'])):
                raise ValueError('Invalid deck trial outcomes.')
        p.deck_trial_games=snapshot.get('deck_trial_games',0);p.deck_cycles=snapshot.get('deck_cycles',0)
        p.deck_trial_quota=snapshot.get('deck_trial_quota',4)
        if (type(p.deck_trial_quota) is not int or p.deck_trial_quota<2 or type(p.deck_trial_games) is not int
                or not 0<=p.deck_trial_games<p.deck_trial_quota or type(p.deck_cycles) is not int or p.deck_cycles<0):
            raise ValueError('Invalid deck retest schedule.')
        p.rng=restore_rng(snapshot['rng']);return p


class LocalDecisionModel:
    """A loopback-only llama.cpp finite-choice client with a prepaid local cap."""
    def __init__(self,url,max_calls=128,max_seconds=180,max_prompt_chars=48000,budget_mode='wall',deadline=None,
                 request_timeout=90):
        parsed=urlparse(url)
        if parsed.scheme!='http' or parsed.hostname not in {'127.0.0.1','localhost','::1'}:
            raise ValueError('This pilot authorizes only a local decision model, with no paid API.')
        if budget_mode not in {'wall','inference'} or max_calls<0 or max_seconds<=0:
            raise ValueError('Invalid local model budget.')
        self.url=url.rstrip('/');self.max_calls=max_calls;self.max_seconds=max_seconds
        self.budget_mode=budget_mode;self.quotas={};self._active_quota=None
        self.deadline=deadline
        if not 0<request_timeout<=300:raise ValueError('Invalid local request timeout.')
        self.request_timeout=request_timeout
        self.max_prompt_chars=max_prompt_chars;self.started=None
        self.calls=0;self.prompt_tokens=0;self.completion_tokens=0;self.inference_seconds=0.

    def __deepcopy__(self,memo):
        # Frozen policies share the prepaid service budget, not learned memory.
        # Copying counters would multiply the authorized inference allowance.
        memo[id(self)]=self
        return self

    @contextmanager
    def budget_scope(self,name,max_calls=512,max_seconds=480):
        """Persistent cell quota; idle time in other cells consumes no quota."""
        quota=self.quotas.setdefault(name,{'calls':0,'seconds':0.,'max_calls':max_calls,'max_seconds':max_seconds})
        if (quota['max_calls'],quota['max_seconds'])!=(max_calls,max_seconds):
            raise ValueError('Cannot replenish or change an existing model cell quota.')
        previous=self._active_quota;self._active_quota=quota
        try:yield self
        finally:self._active_quota=previous

    def choose(self,prompt,count,seed=0):
        if count<1:raise ValueError('A decision requires finite nonempty choices.')
        if count==1:return 0
        if self.started is None:self.started=time.monotonic()
        charged=self.inference_seconds if self.budget_mode=='inference' else time.monotonic()-self.started
        remaining=self.max_seconds-charged
        if self.deadline is not None:remaining=min(remaining,self.deadline-time.time())
        if self.calls>=self.max_calls or remaining<=0:raise ModelBudgetExceeded('Local model call/time budget exhausted.')
        quota=self._active_quota
        if quota is not None:
            remaining=min(remaining,quota['max_seconds']-quota['seconds'])
            if quota['calls']>=quota['max_calls'] or remaining<=0:
                raise ModelBudgetExceeded('Local model evaluation cell allowance exhausted.')
        if len(prompt)>self.max_prompt_chars:raise ModelContextExceeded('Decision prompt exceeds the declared context budget.')
        grammar='root ::= '+' | '.join(json.dumps(str(i)) for i in range(count))
        system='Select one numbered option to maximize the probability of winning. Use the supplied rules, card text and observations. Hidden information is unknown. Return only the option number.'
        formatted=f'<|im_start|>system\n{system}<|im_end|>\n<|im_start|>user\n{prompt}\n/no_think<|im_end|>\n<|im_start|>assistant\n'
        body={'prompt':formatted,'grammar':grammar,'n_predict':8,'temperature':.25,'seed':seed,
              'cache_prompt':True,'stop':['\n']}
        self.calls+=1;start=time.monotonic()
        if quota is not None:quota['calls']+=1
        request=Request(self.url+'/completion',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
        try:
            with urlopen(request,timeout=max(.01,min(self.request_timeout,remaining))) as response:data=json.load(response)
        except TimeoutError as exc:
            raise ModelRequestTimeout('Local model request timed out; aggregate allowance may remain.') from exc
        except URLError as exc:
            if isinstance(exc.reason,TimeoutError):
                raise ModelRequestTimeout('Local model request timed out; aggregate allowance may remain.') from exc
            raise
        finally:
            duration=time.monotonic()-start;self.inference_seconds+=duration
            if quota is not None:quota['seconds']+=duration
        self.prompt_tokens+=data.get('tokens_evaluated',0);self.completion_tokens+=data.get('tokens_predicted',0)
        answer=data['content'].strip()
        if not answer.isdigit() or not 0<=int(answer)<count:raise ValueError('Decision model returned an invalid finite choice.')
        return int(answer)

    def usage(self):
        return {'model_calls':self.calls,'prompt_tokens':self.prompt_tokens,'completion_tokens':self.completion_tokens,
                'inference_seconds':self.inference_seconds,'wall_seconds':0 if self.started is None else time.monotonic()-self.started,
                'usd':0.,'local':True,'max_calls':self.max_calls,'max_seconds':self.max_seconds,
                'time_budget_basis':self.budget_mode,'absolute_deadline_unix':self.deadline,
                'cell_quotas':deepcopy(self.quotas),'request_timeout_seconds':self.request_timeout}


class SwitchPilot(RandomPilot):
    """A Switch-style harness; an injected decision model chooses finite options.

    Updates are episodic memory and outcome-ranked deck archives, not model
    weight training. No strategy recipes, preferred cards, or curves are supplied.
    """
    def __init__(self,cards,own_deck,seed=0,decision_model=None):
        super().__init__(cards,own_deck,seed)
        self.model=decision_model;self.memory=[];self.archive=[];self.games=0
        self.known_card_order=[];self.last_history_length=None

    def _decision(self,prompt,options):
        if not options:raise ValueError('A model decision needs at least one candidate.')
        if len(options)==1:return 0
        if self.model is None:raise ModelBudgetExceeded('Switch requires an explicitly configured decision model.')
        limit=getattr(self.model,'max_prompt_chars',48000)
        if type(limit) is not int or limit<1:raise ValueError('Invalid model prompt budget.')
        try:context=json.loads(prompt)
        except json.JSONDecodeError:context={'task':prompt}
        cache={}
        def render(group):
            key=tuple(index for index,_ in group)
            if key in cache:return cache[key]
            choices=[option for _,option in group]
            text=prompt+'\nOPTIONS:\n'+_model_json(choices)
            if _model_prompt_size(text)>limit:
                packed=_lossless_model_payload({'context':context,'options':choices})
                if _model_prompt_size(packed)<_model_prompt_size(text):text=packed
            cache[key]=text
            return text
        # Every original candidate appears in a finite comparison, with no
        # strategy shortlist. Only model-selected winners advance; exact
        # original indices survive every randomized bracket round.
        candidates=list(enumerate(options))
        while len(candidates)>1:
            self.rng.shuffle(candidates);groups=[];group=[]
            for candidate in candidates:
                proposed=group+[candidate]
                if group and (len(proposed)>24 or _model_prompt_size(render(proposed))>limit):
                    groups.append(group);group=[candidate]
                else:group=proposed
            if group:groups.append(group)
            if all(len(group)==1 for group in groups):
                raise ModelContextExceeded('Complete public context and a candidate comparison cannot fit the declared prompt budget after lossless encoding.')
            winners=[]
            for group in groups:
                if len(group)==1:
                    winners.append(group[0]);continue
                text=render(group)
                if _model_prompt_size(text)>limit:raise ModelContextExceeded('A complete finite-choice request exceeds the declared prompt budget.')
                index=self.model.choose(text,len(group),self.rng.randrange(2**31))
                if type(index) is not int or not 0<=index<len(group):
                    raise ValueError('Decision model returned an invalid local candidate index.')
                winners.append(group[index])
            candidates=winners
        return candidates[0][0]

    def choose(self,view):
        if len(view['legal_actions'])==1:return 0
        obs=deepcopy(view['observation'])
        decision_context=obs.pop('decision_context',view.get('decision_context'))
        length=len(view.get('history',[]))
        if length==0 or (self.last_history_length is not None and length<self.last_history_length):self.known_card_order=[]
        self.last_history_length=length
        # Public event history grows throughout the game. The current resolved
        # state remains complete; only the optional recent narrative is bounded.
        obs['public_events']=obs.get('public_events',[])[-4:]
        needed=set()
        def collect(value):
            if isinstance(value,str) and value in self.cards:needed.add(value)
            elif isinstance(value,dict):
                for child in value.values():collect(child)
            elif isinstance(value,list):
                for child in value:collect(child)
        # Include every exposed card, including public discard, faceup under,
        # and actor-visible look/reveal selections. No unseen IDs are guessed.
        # Discard piles remain visible by ID. Supply text for every card in the
        # hand/board/resolution and every offered action's referenced card. This
        # avoids repeatedly resending inert discard text on unrelated decisions.
        for player in obs['players']:
            collect({key:value for key,value in player.items() if key!='discard'})
        for key in ['selection','pending','bag','singing']:collect(obs.get(key))
        signatures=[action_signature_v2(self.cards,view,index) for index in range(len(view['legal_actions']))]
        collect(signatures)
        collect(decision_context)
        self.known_card_order.extend(cid for cid in sorted(needed) if cid not in self.known_card_order)
        keys=list(PUBLIC_MODEL_CARD_COLUMNS)
        def definition(cid):return [self.cards[cid].get(key) for key in keys]
        definitions=[definition(cid) for cid in self.known_card_order]
        # Append-only factual prefixes allow the local backend to reuse KV
        # work. If it grows, remove inactive cached facts, never current facts.
        if len(json.dumps(definitions,ensure_ascii=False))>24000:
            self.known_card_order=[cid for cid in self.known_card_order if cid in needed]
            definitions=[definition(cid) for cid in self.known_card_order]
        for player in obs['players']:
            for permanent in player['board']:
                if permanent.get('effects')==self.cards[permanent['card']].get('effects'):
                    permanent.pop('effects',None)
        context={'card_columns':keys,'card_definitions':definitions,
                 'goal':'win','rules':{'win_lore':20,'empty_deck_loss':'at end of its own turn',
                    'choices':'Every offered action is legal. Turn and resolution ordering are enforced by the engine.'},
                 'seat':view['seat'],'observation':obs,'decision_context':decision_context,
                 'own_outcome_memory':self.memory[-3:],'visible_history':view['history'][-2:]}
        options=[{**action,'acting_card':signature.get('acting_card')} for action,signature in zip(view['legal_actions'],signatures)]
        for option,signature in zip(options,signatures):
            if option['kind'].startswith('vm_') or option['kind'].endswith('choice') or option['kind'].startswith('resolve'):
                option['public_choice_meaning']=signature
        return self._decision(json.dumps(context,ensure_ascii=False,separators=(',',':')),options)

    def propose_deck(self):
        candidates=[list(self.own_deck),mutate_deck(self.cards,self.own_deck,self.rng)]
        current=Counter(self.own_deck)
        options=[]
        for deck in candidates:
            counts=Counter(deck)
            options.append({'add':dict(counts-current),'remove':dict(current-counts),
                            'added_card_definitions':[[self.cards[cid].get(k) for k in PUBLIC_MODEL_CARD_COLUMNS] for cid in counts-current]})
        columns=list(PUBLIC_MODEL_CARD_COLUMNS)
        context={'task':'Construct your next legal deck by selecting a candidate; proposals use the legal card pool without strategy guidance.',
                 'deck_columns':columns+['copies'],
                 'current_deck':[[c[k] for k in columns]+[current[cid]] for cid,c in self.cards.items() if cid in current],
                 'own_outcome_memory':self.memory[-6:]}
        index=self._decision(json.dumps(context,ensure_ascii=False,separators=(',',':')),options)
        self.own_deck=sorted(candidates[index]);return list(self.own_deck)

    def update(self,episodes,reward=None):
        if isinstance(episodes,dict):episodes=[episodes]
        for episode in episodes:
            result=episode.get('reward',reward)
            if result is None:continue
            deck=sorted(episode.get('deck',self.own_deck))
            self.memory.append({'result':'win' if result==1 else 'loss','deck':dict(Counter(deck)),
                                'observed_action_kinds':dict(Counter(s['view']['legal_actions'][s['action_index']]['kind'] for s in episode.get('steps',[])))})
            self.memory=self.memory[-24:];self.games+=1
            self.archive.append({'deck':deck,'reward':result,'game':self.games});self.archive=self.archive[-24:]

    def snapshot(self):
        return {'track':'switch','own_deck':self.own_deck,'rng':rng_state(self.rng),'memory':deepcopy(self.memory),
                'archive':deepcopy(self.archive),'games':self.games,'policy_id':'switch-memory:'+str(self.games),
                'known_card_order':list(self.known_card_order),'last_history_length':self.last_history_length,
                'decision_protocol':'randomized-bounded-finite-choice-tournament-v1',
                'learning':'episodic outcome memory; no weight updates','model_usage':self.model.usage() if self.model and hasattr(self.model,'usage') else None}

    @classmethod
    def from_snapshot(cls,cards,snapshot,decision_model=None):
        p=cls(cards,snapshot['own_deck'],decision_model=decision_model);p.rng=restore_rng(snapshot['rng'])
        for key in ['memory','archive','games']:setattr(p,key,deepcopy(snapshot[key]))
        p.known_card_order=list(snapshot.get('known_card_order',[]));p.last_history_length=snapshot.get('last_history_length')
        if any(cid not in cards for cid in p.known_card_order):raise ValueError('Unknown public card in model cache.')
        return p
