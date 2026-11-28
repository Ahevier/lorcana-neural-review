"""Public-observation residual actor/critic with clipped on-policy updates.

PPO and Adam are implemented from their published equations, not a game engine.
Only completed terminal wins/losses enter returns. Entropy is an exploration
regularizer, not a game reward or an action/card preference.
"""
from copy import deepcopy
import hashlib
import math
import random
import numpy as np

from experiment_models import NeuralPilot
from experiment_features import (ACTION_DIM,STATE_DIM,rng_state,restore_rng,
    ACTION_DIM_V2,STATE_DIM_V2,action_features_v2,state_features_v2)

PPO_KEYS=('clip','entropy_coefficient','value_coefficient','gae_lambda','target_kl','epochs','minibatch_size')


def clipped_coefficient(ratio,advantage,clip=.2):
    """Derivative coefficient of min(r*A, clip(r)*A) w.r.t. log probability."""
    if (advantage>=0 and ratio>1+clip) or (advantage<0 and ratio<1-clip):return 0.
    return ratio*advantage


class NeuralPilotV2(NeuralPilot):
    def __init__(self,cards,own_deck,seed=0,width=64,learning_rate=.0005):
        if type(width) is not int or not 4<=width<=128 or not 0<learning_rate<=.1:
            raise ValueError('Invalid residual actor size or step size.')
        super().__init__(cards,own_deck,seed=seed)
        r=np.random.default_rng(seed+9271)
        self.params={
            'A':r.normal(0,.06,(ACTION_DIM_V2,width)),'ba':np.zeros(width),
            'C':r.normal(0,.06,(STATE_DIM_V2,width)),'bc':np.zeros(width),
            'u':np.zeros(width),'direct':np.zeros(ACTION_DIM_V2),
            'V':r.normal(0,.06,(STATE_DIM_V2,width)),'bv':np.zeros(width),
            'uv':np.zeros(width),'value_bias':np.zeros(1)}
        self.m={k:np.zeros_like(v) for k,v in self.params.items()}
        self.second={k:np.zeros_like(v) for k,v in self.params.items()}
        self.parameter_steps={k:0 for k in self.params}
        self.adam_step=0;self.optimizer_rate=learning_rate;self.ppo_updates=0
        self.clip=.2;self.entropy_coefficient=.02;self.value_coefficient=.5
        self.gae_lambda=.95;self.target_kl=.03;self.epochs=4;self.minibatch_size=64
        self.last_update={};self.initial_games=0

    @property
    def policy_id(self):return 'neural-v2:'+str(self.ppo_updates)+':'+str(self.games)

    def _prior(self,x,counts):
        hidden=np.tanh(x[:,:ACTION_DIM]@self.W+self.b);raw=hidden@self.u
        result=np.empty(len(raw));offset=0
        for count in counts:
            local=raw[offset:offset+count];local=local-local.mean()
            result[offset:offset+count]=local
            offset+=count
        return result

    def _forward(self,x,s,counts):
        p=self.params;owner=np.repeat(np.arange(len(s)),counts)
        a=np.tanh(x@p['A']+p['ba']);c=np.tanh(s@p['C']+p['bc'])
        h=np.tanh(a*(1+c[owner])+c[owner])
        z=self._prior(x,counts)+h@p['u']+x@p['direct']
        probability=np.empty(len(z));offset=0
        for count in counts:
            local=z[offset:offset+count];local=np.exp(local-local.max());local/=local.sum()
            probability[offset:offset+count]=local;offset+=count
        vh=np.tanh(s@p['V']+p['bv'])
        old=s[:,:STATE_DIM]@self.v+self.vb
        value_logit=old+vh@p['uv']+p['value_bias'][0]
        value=1/(1+np.exp(-np.clip(value_logit,-30,30)))
        return probability,value,(owner,a,c,h,vh)

    def _policy(self,view):
        x=action_features_v2(self.cards,view);s=state_features_v2(self.cards,view)[None,:]
        probability,_,cache=self._forward(x,s,[len(x)])
        return x,cache[3],probability

    def choose(self,view):
        probability=self._policy(view)[2]
        return self.rng.choices(range(len(probability)),weights=probability,k=1)[0]

    def _pack(self,rows):
        counts=[len(row['x']) for row in rows]
        return np.concatenate([row['x'] for row in rows]),np.stack([row['s'] for row in rows]),counts

    def _objective(self,rows,gradients=True):
        x,s,counts=self._pack(rows);probability,value,cache=self._forward(x,s,counts)
        owner,a,c,h,vh=cache;dz=np.zeros(len(x));objective=0.;entropy=0.;kl=0.;clipped=0
        offset=0;n=len(rows);policy_n=sum(count>1 for count in counts)
        for row,count in zip(rows,counts):
            if count==1:
                offset+=count;continue
            probs=probability[offset:offset+count];logs=np.log(np.maximum(probs,1e-30))
            index=row['index'];log_ratio=float(logs[index]-row['old_logp'])
            ratio=math.exp(float(np.clip(log_ratio,-20,20)));adv=row['advantage']
            objective+=min(ratio*adv,np.clip(ratio,1-self.clip,1+self.clip)*adv)/policy_n
            coefficient=clipped_coefficient(ratio,adv,self.clip)/policy_n
            local=-probs*coefficient;local[index]+=coefficient
            h_entropy=-float(probs@logs);entropy+=h_entropy/policy_n
            dz[offset:offset+count]=local-self.entropy_coefficient/policy_n*probs*(logs+h_entropy)
            kl+=(ratio-1-log_ratio)/policy_n;clipped+=int(abs(ratio-1)>self.clip)
            offset+=count
        targets=np.asarray([row['return'] for row in rows])
        value_loss=-float(np.mean(targets*np.log(value+1e-30)+(1-targets)*np.log(1-value+1e-30)))
        total=objective+self.entropy_coefficient*entropy-self.value_coefficient*value_loss
        metrics={'objective':total,'entropy':entropy,'approx_kl':kl,'clip_fraction':clipped/max(1,policy_n),
                 'value_loss':value_loss,'policy_transitions':policy_n}
        if not gradients:return total,metrics
        p=self.params;g={k:np.zeros_like(v) for k,v in p.items()}
        g['u']=h.T@dz;g['direct']=x.T@dz
        dh=dz[:,None]*p['u'][None,:]*(1-h*h)
        da=dh*(1+c[owner])*(1-a*a)
        g['A']=x.T@da;g['ba']=da.sum(axis=0)
        dc=np.zeros_like(c);np.add.at(dc,owner,dh*(1+a));dc*=1-c*c
        g['C']=s.T@dc;g['bc']=dc.sum(axis=0)
        dv=self.value_coefficient*(targets-value)/n
        g['uv']=vh.T@dv;g['value_bias'][0]=dv.sum()
        dvalue=dv[:,None]*p['uv'][None,:]*(1-vh*vh)
        g['V']=s.T@dvalue;g['bv']=dvalue.sum(axis=0)
        return g,metrics

    def _adam(self,gradients,actor_active=True):
        norm=math.sqrt(sum(float(np.sum(v*v)) for v in gradients.values()))
        factor=min(1.,1./max(norm,1e-12));self.adam_step+=1
        for key,raw in gradients.items():
            if not actor_active and key in {'A','ba','C','bc','u','direct'}:continue
            self.parameter_steps[key]+=1;t=self.parameter_steps[key]
            g=raw*factor;self.m[key]=.9*self.m[key]+.1*g
            self.second[key]=.999*self.second[key]+.001*g*g
            mh=self.m[key]/(1-.9**t);vh=self.second[key]/(1-.999**t)
            self.params[key]+=self.optimizer_rate*mh/(np.sqrt(vh)+1e-8)
        return norm

    def _rows(self,episodes):
        rows=[]
        for episode in episodes:
            reward=episode.get('reward')
            if reward is None:continue
            if type(reward) not in {int,float} or reward not in {0,1} or episode.get('won',bool(reward))!=bool(reward):
                raise ValueError('Only completed terminal win/loss episodes may train.')
            local=[];last_length=-1
            for step in episode.get('steps',[]):
                view=step['view'];index=step['action_index'];length=len(view.get('history',[]))
                if view['seat']!=episode['seat'] or length<=last_length or type(index) is not int or not 0<=index<len(view['legal_actions']):
                    raise ValueError('Training action must be its chronological actor pre-state legal choice.')
                last_length=length;x=action_features_v2(self.cards,view);s=state_features_v2(self.cards,view)
                prob,value,_=self._forward(x,s[None,:],[len(x)])
                local.append({'x':x,'s':s,'index':index,'old_logp':float(np.log(max(prob[index],1e-30))),
                              'value':float(value[0]),'return':float(reward)})
            decisions=[i for i,row in enumerate(local) if len(row['x'])>1]
            for row in local:row['advantage']=0.
            advantage=0.
            for position in range(len(decisions)-1,-1,-1):
                i=decisions[position]
                next_value=local[decisions[position+1]]['value'] if position+1<len(decisions) else 0.
                terminal=float(reward) if position+1==len(decisions) else 0.
                delta=terminal+next_value-local[i]['value']
                advantage=delta+self.gae_lambda*advantage;local[i]['advantage']=advantage
            rows.extend(local)
        if rows:
            decisions=[row for row in rows if len(row['x'])>1]
            advantages=np.asarray([row['advantage'] for row in decisions]);std=float(advantages.std()) if decisions else 0.
            if std>1e-8:
                for row,number in zip(decisions,(advantages-advantages.mean())/std):row['advantage']=float(number)
        return rows

    def update(self,episodes,reward=None):
        episodes=[episodes] if isinstance(episodes,dict) else list(episodes)
        prepared=[episode for episode in episodes if episode.get('reward') is not None]
        if not prepared:return {'completed_episodes':0,'transitions':0,'optimizer_steps':0}
        rows=self._rows(prepared)  # Validate the complete batch before any mutation.
        history=[]
        if rows:
            for epoch in range(self.epochs):
                order=list(range(len(rows)));self.rng.shuffle(order)
                for start in range(0,len(order),self.minibatch_size):
                    batch=[rows[i] for i in order[start:start+self.minibatch_size]]
                    gradients,metrics=self._objective(batch);metrics['gradient_norm']=self._adam(gradients,metrics['policy_transitions']>0)
                    history.append(metrics)
                _,metric=self._objective(rows,False)
                if metric['approx_kl']>self.target_kl:break
            self.ppo_updates+=1;self.updates+=1
        for episode in prepared:
            self.games+=1;deck=sorted(episode.get('deck',self.own_deck));result=int(episode['reward'])
            row=next((r for r in self.archive if r['deck']==deck),None)
            if row is None:
                row={'deck':deck,'wins':0,'games':0,'recent_outcomes':[],'last_tested':0};self.archive.append(row)
            row['games']+=1;row['wins']+=result;row['last_tested']=self.games
            row['recent_outcomes']=(row.get('recent_outcomes',[])+[result])[-8:]
            if deck==sorted(self.own_deck):
                self.deck_trial_games+=1
                if self.deck_trial_games>=self.deck_trial_quota:self._next_deck_trial()
        self.last_update={'completed_episodes':len(prepared),'transitions':len(rows),'optimizer_steps':len(history),
            **({key:float(np.mean([m[key] for m in history])) for key in history[0]} if history else {})}
        return deepcopy(self.last_update)

    def snapshot(self):
        result=super().snapshot()
        result.update(architecture_version=3,feature_version=2,residual_width=len(self.params['u']),
            residual_params={k:v.tolist() for k,v in self.params.items()},
            adam_m={k:v.tolist() for k,v in self.m.items()},adam_v={k:v.tolist() for k,v in self.second.items()},
            adam_parameter_steps=dict(self.parameter_steps),prior_mode='exact_legacy_logits',
            adam_step=self.adam_step,optimizer_rate=self.optimizer_rate,ppo_updates=self.ppo_updates,
            initial_games=self.initial_games,last_update=deepcopy(self.last_update),
            ppo_config={k:getattr(self,k) for k in PPO_KEYS},policy_id=self.policy_id)
        return result

    @classmethod
    def from_snapshot(cls,cards,snapshot):
        width=snapshot.get('residual_width',64);rate=snapshot.get('optimizer_rate',.0005)
        p=cls(cards,snapshot['own_deck'],width=width,learning_rate=rate)
        legacy=NeuralPilot.from_snapshot(cards,snapshot)
        for key in ['W','b','u','v','vb','games','updates','archive','deck_trial_games','deck_cycles','deck_trial_quota','rng']:
            setattr(p,key,deepcopy(getattr(legacy,key)))
        p.initial_games=snapshot.get('initial_games',p.games)
        if snapshot.get('architecture_version')!=3:
            for row in p.archive:
                row['prior_recent_outcomes']=list(row.get('recent_outcomes',[]))
                row['recent_outcomes']=[]
            p.deck_trial_games=0;p.deck_cycles=0
        if snapshot.get('architecture_version')==3:
            for attr,key in [('params','residual_params'),('m','adam_m'),('second','adam_v')]:
                values=snapshot[key]
                if set(values)!=set(p.params):raise ValueError('Invalid residual parameter keys.')
                restored={k:np.asarray(v,dtype=np.float64) for k,v in values.items()}
                if any(v.shape!=p.params[k].shape or not np.isfinite(v).all() for k,v in restored.items()):
                    raise ValueError('Invalid residual parameter arrays.')
                setattr(p,attr,restored)
            if any((v<0).any() for v in p.second.values()):raise ValueError('Invalid Adam second moment.')
            for key in ['adam_step','ppo_updates','last_update']:setattr(p,key,deepcopy(snapshot[key]))
            p.parameter_steps=deepcopy(snapshot.get('adam_parameter_steps',{k:p.adam_step for k in p.params}))
            for key,value in snapshot['ppo_config'].items():
                if key not in PPO_KEYS:raise ValueError('Unknown optimizer option.')
                setattr(p,key,value)
            if (set(snapshot['ppo_config'])!=set(PPO_KEYS) or not 0<p.clip<1 or not 0<=p.entropy_coefficient<=.5
                    or not 0<=p.value_coefficient<=2 or not 0<=p.gae_lambda<=1 or not 0<p.target_kl<=1
                    or type(p.epochs) is not int or not 1<=p.epochs<=16 or type(p.minibatch_size) is not int
                    or not 1<=p.minibatch_size<=1024 or type(p.adam_step) is not int or p.adam_step<0
                    or type(p.ppo_updates) is not int or p.ppo_updates<0):
                raise ValueError('Invalid clipped-update schedule.')
            if set(p.parameter_steps)!=set(p.params) or any(type(v) is not int or not 0<=v<=p.adam_step for v in p.parameter_steps.values()):
                raise ValueError('Invalid Adam parameter schedule.')
        return p

    def restore(self,snapshot):self.__dict__.update(type(self).from_snapshot(self.cards,snapshot).__dict__)
