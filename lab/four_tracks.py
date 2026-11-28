#!/usr/bin/env python3
"""Bounded local pilots for independent deck construction and learned piloting.

Training never opens evaluation/ or consumes evaluator feedback. Reports are
instrumentation pilots, not competitive-training or metagame-recovery claims.
"""
from collections import Counter
from copy import deepcopy
import argparse
import hashlib
import json
from pathlib import Path
import random
import time

from engine import Engine
from rules_catalog import load_catalog
from search import implementation_hashes
from experiment_core import run_game
from experiment_eval import evaluate
from experiment_features import random_legal_deck
from experiment_models import RandomPilot,HeuristicPilot,NeuralPilot,SwitchPilot,LocalDecisionModel
from experiment_programs import PPSPilot,VoyagerPilot

ROOT=Path(__file__).resolve().parent
CLASSES={'pps':PPSPilot,'voyager':VoyagerPilot,'neural':NeuralPilot,'switch':SwitchPilot}


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def seed_for(master,*parts):return int(digest([master,*parts])[:15],16)


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+'\n')


def experiment_hashes():
    return {'engine':implementation_hashes(),'experiment':{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
            for name in ['experiment_core.py','experiment_eval.py','experiment_features.py','experiment_models.py','experiment_programs.py','four_tracks.py']}}


def snapshot_deck(snapshot):return list(snapshot.get('own_deck',snapshot.get('deck',[])))


def pilot_factory(track,snapshot,model=None):
    """Freeze learned state; adapt only the own-deck input and independent RNG."""
    frozen=deepcopy(snapshot)
    def factory(cards,deck,seed):
        data=deepcopy(frozen);deck=sorted(deck)
        data['own_deck']=deck
        if track in {'pps','voyager'}:
            data['deck']=deck;data['population'][data['active']]['deck']=deck
        if track=='switch':pilot=SwitchPilot.from_snapshot(cards,data,decision_model=model)
        elif track=='neural_control':pilot=NeuralPilot.from_snapshot(cards,data)
        elif track=='neural' and data.get('architecture_version')==3:
            from neural_training import NeuralPilotV2
            pilot=NeuralPilotV2.from_snapshot(cards,data)
        else:pilot=CLASSES[track].from_snapshot(cards,data)
        pilot.rng=random.Random(seed)
        if track=='voyager':pilot.pending=None;pilot.last_history_length=None
        return pilot
    return factory


def best_training_snapshot(pilot):
    """Select a measured own-training deck, keeping the latest learned pilot.

    Training ranks are noisy joint-fitness observations, never a deck-strength
    claim. The shared held-out pilot×builder evaluation separates the factors.
    """
    snapshot=pilot.snapshot()
    if snapshot.get('kind') in {'pps','voyager'}:
        quota=snapshot.get('trials_per_candidate',4)
        def fitness(row):
            if row.get('fitness_games',0)>=quota:return row['fitness_wins'],row['fitness_games']
            if row.get('last_fitness_games',0)>=quota:return row['last_fitness_wins'],row['last_fitness_games']
            return None
        measured=[(i,row) for i,row in enumerate(snapshot['population']) if fitness(row)]
        if not measured and snapshot.get('feature_migration'):
            snapshot['selection_measured']=False
            snapshot['selection_basis']='Current migrated program; no new feature-version fitness cohort completed.'
            return snapshot
        if not measured:
            measured=[(i,row) for i,row in enumerate(snapshot['population']) if row['games']]
            fitness=lambda row:(row['wins'],row['games'])
        if measured:
            index,row=max(measured,key=lambda pair:(fitness(pair[1])[0]/fitness(pair[1])[1],fitness(pair[1])[1]))
            snapshot['active']=index;snapshot['policy_id']=row['id']
            snapshot['deck']=row['deck'];snapshot['own_deck']=row['deck']
            snapshot['selection_measured']=True
    elif snapshot['track']=='neural' and snapshot['archive']:
        mature=[row for row in snapshot['archive'] if len(row.get('recent_outcomes',[]))>=snapshot.get('deck_trial_quota',4)]
        snapshot['own_deck']=max(mature or snapshot['archive'],key=NeuralPilot.deck_score)['deck']
    elif snapshot['track']=='switch' and snapshot['archive']:
        scores={}
        for row in snapshot['archive']:
            key=tuple(row['deck']);win,games=scores.get(key,(0,0));scores[key]=(win+row['reward'],games+1)
        snapshot['own_deck']=list(max(scores,key=lambda key:(scores[key][0]/scores[key][1],scores[key][1])))
    snapshot['selection_basis']='own training win outcomes only; latest pilot with selected measured deck'
    return snapshot


def train_track(engine,track,seed,games,folder,model=None):
    from experiment_models import public_cards
    cards=public_cards(engine.catalog);rng=random.Random(seed_for(seed,track,'builder'))
    deck=random_legal_deck(cards,rng)
    kwargs={'decision_model':model} if track=='switch' else {}
    learner=CLASSES[track](cards,deck,seed=seed_for(seed,track,'pilot'),**kwargs)
    initial=learner.snapshot();history=[initial];records=[];start=time.monotonic();cpu=time.process_time()
    for index in range(games):
        wall_left=(180 if track=='switch' else 120)-(time.monotonic()-start)
        cpu_left=120-(time.process_time()-cpu)
        if min(wall_left,cpu_left)<=0:
            records.append({'game':index,'status':'unresolved','stage':'coordinator_training_budget'})
            break
        try:
            own=learner.propose_deck()
        except Exception as exc:
            records.append({'game':index,'status':'unresolved' if getattr(exc,'budget_exhausted',False) else 'error',
                            'stage':'deck_proposal','error_kind':type(exc).__name__,'message':str(exc)})
            break
        if index and track!='switch':
            earlier=rng.choice(history);other_deck=snapshot_deck(earlier)
            opponent=pilot_factory(track,earlier)(cards,other_deck,seed_for(seed,track,'opponent',index))
            opponent_id='own_historical_checkpoint:'+digest(earlier)[:12]
        else:
            other_deck=random_legal_deck(cards,rng)
            opponent=RandomPilot(cards,other_deck,seed_for(seed,track,'uniform_control',index))
            opponent_id='untrained_uniform_control'
        if track=='voyager':learner.pending=None;learner.last_history_length=None
        before=learner.snapshot();hidden_seed=seed_for(seed,track,'training_hidden',index)
        wall_left=(180 if track=='switch' else 120)-(time.monotonic()-start)
        cpu_left=120-(time.process_time()-cpu)
        if min(wall_left,cpu_left)<=0:
            records.append({'game':index,'status':'unresolved','stage':'coordinator_training_budget'})
            break
        result=run_game(engine,[own,other_deck],[learner,opponent],hidden_seed,
                        starting_player=index%2,max_actions=1200,max_turns=100,learn=False,
                        max_wall_seconds=max(.01,wall_left),max_cpu_seconds=max(.01,cpu_left),
                        decision_wall_seconds=30 if track=='switch' else 10)
        episode=result['episodes'][0]
        if result['status']=='completed':learner.update([episode])
        after=learner.snapshot();history.append(after);history=history[-8:]
        records.append({'game':index,'status':result['status'],'won':episode['won'],
                        'winner':result['winner'],'actions':result['actions'],'turns':result['turns'],
                        'opponent':opponent_id,'seed':hidden_seed,'starting_player':index%2,
                        'own_deck_sha256':digest(sorted(own)),'opponent_deck_sha256':digest(sorted(other_deck)),
                        'before_sha256':digest(before),'after_sha256':digest(after),
                        'checkpoint_changed':digest(before)!=digest(after),
                        'outcome_update_recorded':after.get('updates',after.get('games',0))>before.get('updates',before.get('games',0)),
                        'budget':result['budget'],'faults':result['faults'],'error':result['error'],
                        'budget_error':result.get('budget_error')})
        # Trusted replay inputs are separate from the public evaluation report.
        write(folder/track/f'game-{index}-private-replay.json',{
            'visibility':'trusted_runner_private','decks':[own,other_deck],'seed':hidden_seed,
            'starting_player':index%2,'trace':result['trace'],'replay_sha256':result['replay_sha256']})
        write(folder/track/f'checkpoint-{index}.json',after)
        if track=='switch' and result['status']!='completed':break
    final=best_training_snapshot(learner)
    write(folder/track/'checkpoint.json',final)
    report={'track':track,'objective':'completed match win','initial_checkpoint_sha256':digest(initial),
            'initial_deck_sha256':digest(deck),'checkpoint_sha256':digest(final),
            'deck':dict(sorted(Counter(snapshot_deck(final)).items())),
            'games_attempted':len(records),'games_completed':sum(r['status']=='completed' for r in records),
            'games_unresolved':sum(r['status']=='unresolved' for r in records),'games_errors':sum(r['status']=='error' for r in records),
            'wins':sum(r.get('won') is True for r in records),'training_records':records,
            'budget':{'wall_seconds':time.monotonic()-start,'cpu_seconds':time.process_time()-cpu,'usd':0,
                      'max_wall_seconds':180 if track=='switch' else 120,'max_cpu_seconds':120},
            'archive_size':len(final.get('population',final.get('archive',[]))),
            'skills_retained':len(final.get('skills',{})),
            'model_usage':model.usage() if track=='switch' and model else None,
            'competitive_strength_established':False,'cross_track_experience_shared':False,
            'prior':'pretrained prior permitted; no supplied strategy; prior reliance not quantified' if track=='switch' else 'neutral/random initialization; no supplied strategy weights'}
    write(folder/track/'training.json',report)
    return final,report


def run_pilot(output,seed=20261115,games_per_track=8,local_url=None,model_max_calls=128,model_max_seconds=180,
              eval_blocks=2,eval_max_seconds=120,model_identity=None):
    if not 1<=games_per_track<=8 or not 1<=eval_blocks<=2:
        raise ValueError('This pilot command is capped at eight games per numerical track and two evaluation seed blocks.')
    if not 0<=model_max_calls<=128 or not 0<model_max_seconds<=180:
        raise ValueError('The local model pilot allows at most128calls/180seconds and zero paid spend.')
    if not 0<eval_max_seconds<=120:raise ValueError('Pilot evaluation is capped at120seconds wall/CPU.')
    engine=Engine(load_catalog(ROOT/'output/core/executable-graph.jsonld'));before=experiment_hashes()
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    snapshots={};reports={}
    # Numerical tracks never receive the decision model's experience or priors.
    for track in ['pps','voyager','neural']:
        snapshots[track],reports[track]=train_track(engine,track,seed,games_per_track,output)
        print(json.dumps({'finished_track':track,'completed':reports[track]['games_completed'],
                          'errors':reports[track]['games_errors']}),flush=True)
    model=LocalDecisionModel(local_url,model_max_calls,model_max_seconds) if local_url else None
    snapshots['switch'],reports['switch']=train_track(engine,'switch',seed,1,output,model)
    candidates=[]
    for track,snapshot in snapshots.items():
        candidates.append({'track':track,'deck':snapshot_deck(snapshot),'checkpoint':snapshot,
                           'pilot_factory':pilot_factory(track,snapshot,model),
                           'budget':reports[track]['budget'],'prior':reports[track]['prior']})
    # Evaluation is downstream of frozen checkpoints. No result below is ever
    # sent to update(), a deck proposal, selection, or training memory.
    evaluation_start=time.monotonic();evaluation_cpu=time.process_time();skipped=0
    def bounded_runner(*args,**kwargs):
        nonlocal skipped
        if time.monotonic()-evaluation_start>eval_max_seconds or time.process_time()-evaluation_cpu>eval_max_seconds:
            skipped+=1
            return {'status':'unresolved','winner':None,'actions':0,'turns':0,
                    'budget':{'stop_reason':'coordinator_evaluation_budget','wall_seconds':0,'cpu_seconds':0}}
        kwargs['max_wall_seconds']=min(kwargs.get('max_wall_seconds',10),eval_max_seconds-(time.monotonic()-evaluation_start))
        kwargs['max_cpu_seconds']=min(kwargs.get('max_cpu_seconds',10),eval_max_seconds-(time.process_time()-evaluation_cpu))
        if min(kwargs['max_wall_seconds'],kwargs['max_cpu_seconds'])<=0:
            skipped+=1
            return {'status':'unresolved','winner':None,'actions':0,'turns':0,
                    'budget':{'stop_reason':'coordinator_evaluation_budget','wall_seconds':0,'cpu_seconds':0}}
        return run_game(*args,**kwargs)
    from experiment_models import public_cards
    cards=public_cards(engine.catalog)
    bank=[random_legal_deck(cards,random.Random(seed_for(seed,'heldout_deck_bank')))]
    historical=json.loads((output/'neural/checkpoint-0.json').read_text()) if (output/'neural/checkpoint-0.json').exists() else snapshots['neural']
    opponents=[{'id':'legacy_heuristic_reference','deck':bank[0],
                'pilot_factory':lambda c,d,s:HeuristicPilot(c,d,s)},
               {'id':'historical_neural_checkpoint','deck':snapshot_deck(historical),
                'checkpoint':historical,'pilot_factory':pilot_factory('neural',historical)}]
    evaluation=evaluate(engine,candidates,lambda cards,deck,s:HeuristicPilot(cards,deck,s),
        seed=seed_for(seed,'heldout_evaluation'),blocks=eval_blocks,deck_bank=bank,opponents=opponents,
        max_actions=1200,max_turns=100,max_games=200,bootstrap_samples=200,
        max_wall_seconds=10,max_cpu_seconds=10,runner=bounded_runner)
    evaluation['coordinator_budget']={'max_wall_seconds':eval_max_seconds,'max_cpu_seconds':eval_max_seconds,
                                     'budget_skipped_slots':skipped,'local_model_usage':model.usage() if model else None}
    write(output/'evaluation.json',evaluation)
    assert before==experiment_hashes(),'Code changed during the experiment; rerun from a stable snapshot.'
    report={'experiment':'four_independent_local_pilots_v1','date':'2026-11-15',
            'claim':'Independent discovery without supplied strategy guidance; not absence of pretrained prior knowledge.',
            'catalog_sha256':engine.catalog['catalog_sha256'],'source_hashes':before,
            'training_seed':seed,'evaluation_seed':seed_for(seed,'heldout_evaluation'),
            'input_sources':['executable-graph.jsonld','self-generated training games'],
            'forbidden_inputs_used':[],'paid_spend_usd':0,'cross_track_sharing':False,
            'tracks':reports,'evaluation_path':str(output/'evaluation.json'),
            'decision_model':{'identity':model_identity or 'not_recorded','backend':'local llama.cpp /completion',
                'temperature':.25,'generation_token_limit':8,'max_prompt_chars':28000,
                'prompt':'supplied facts + ChatML /no_think + exact finite-choice grammar',
                'reproducibility':'Engine actions are replayable. Identical GPU/model resampling is not guaranteed.'},
            'meta_discovery_claim':False,'competitive_strength_established':False,
            'limitations':['Small instrumentation pilot, not a powered strategy comparison.',
                           'Switch inference is capped and incomplete games remain explicit.',
                           'PPS and Voyager are local adaptations, not faithful paper replicas.',
                           'All pilots currently keep the initial seven cards; learned mulligans are not yet exposed.',
                           'The shared legacy reference pilot has acknowledged heuristic bias.']}
    write(output/'pilot.json',report)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'output/experiments/local-pilot-20261115')
    parser.add_argument('--seed',type=int,default=20261115)
    parser.add_argument('--games-per-track',type=int,default=8)
    parser.add_argument('--local-url')
    parser.add_argument('--model-max-calls',type=int,default=128)
    parser.add_argument('--model-max-seconds',type=float,default=180)
    parser.add_argument('--eval-blocks',type=int,default=2)
    parser.add_argument('--model-identity')
    args=parser.parse_args()
    result=run_pilot(**vars(args))
    print(json.dumps({'report':str(args.output/'pilot.json'),'paid_spend_usd':result['paid_spend_usd'],
                      'tracks':{k:{f:v[f] for f in ['games_completed','games_unresolved','games_errors','skills_retained']}
                                for k,v in result['tracks'].items()}},indent=2))


if __name__=='__main__':main()
