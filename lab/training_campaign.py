#!/usr/bin/env python3
"""Eight-hour, zero-paid local training with independent checkpointed workers.

Training reads only public card definitions and each track's own generated games.
Frozen evaluation and ablation results are never returned to a training worker.
"""
import argparse
from collections import Counter
from contextlib import nullcontext,contextmanager
from copy import deepcopy
import gzip
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

from engine import Engine
from rules_catalog import load_catalog
from experiment_core import run_game
from experiment_models import public_cards,RandomPilot,HeuristicPilot,LocalDecisionModel
from experiment_features import random_legal_deck,rng_state,restore_rng
from four_tracks import CLASSES,pilot_factory,best_training_snapshot,snapshot_deck,seed_for,digest

ROOT=Path(__file__).resolve().parent
NUMERICAL=('pps','voyager','neural')


def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix(path.suffix+'.tmp-'+str(os.getpid()))
    temporary.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')
    os.replace(temporary,path)


def append(path,value):
    with Path(path).open('a') as stream:stream.write(json.dumps(value,separators=(',',':'),allow_nan=False)+'\n')


def deadline_runner(deadline):
    """Clamp every downstream match to the user's absolute compute deadline."""
    def bounded(*args,**kwargs):
        remaining=max(0.,deadline-time.time())
        kwargs['max_wall_seconds']=min(kwargs.get('max_wall_seconds',remaining),remaining)
        return run_game(*args,**kwargs)
    return bounded


def source_hashes():
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(ROOT.glob('*.py'))
            if not p.name.startswith('test_')}


def archive_source(folder):
    hashes=source_hashes();target=folder/'executed-source';target.mkdir()
    for name in hashes:(target/name).write_bytes((ROOT/name).read_bytes())
    for name in ['ontology.ttl','requirements-experiments.txt']:(target/name).write_bytes((ROOT/name).read_bytes())
    (target/'data').mkdir();(target/'data/allCards.json').write_bytes((ROOT/'data/allCards.json').read_bytes())
    (target/'output/core').mkdir(parents=True)
    (target/'output/core/executable-graph.jsonld').write_bytes((ROOT/'output/core/executable-graph.jsonld').read_bytes())
    write(folder/'source-manifest.json',{'files_sha256':hashes,
          'card_data_sha256':hashlib.sha256((target/'data/allCards.json').read_bytes()).hexdigest(),
          'catalog_graph_sha256':hashlib.sha256((target/'output/core/executable-graph.jsonld').read_bytes()).hexdigest()})
    return hashes


class TrackTrainer:
    def __init__(self,engine,track,folder,seed,model=None,warmup_games=128):
        self.engine=engine;self.track=track;self.folder=Path(folder)/track
        self.folder.mkdir(parents=True,exist_ok=True);self.cards=public_cards(engine.catalog)
        self.rng=random.Random(seed_for(seed,track,'independent_training'))
        self.seed=seed;self.model=model;self.warmup_games=warmup_games
        self.history=[];self.winning_episodes=[];self.recent_episodes=[]
        self.counts={'attempted':0,'completed':0,'wins':0,'unresolved':0,'errors':0,'actions':0,'updates':0}
        statepath=self.folder/'training-state.json'
        if statepath.exists():
            state=json.loads(statepath.read_text())
            if state['catalog_sha256']!=engine.catalog['catalog_sha256'] or state['seed']!=seed:
                raise ValueError('Training resume catalog/seed mismatch.')
            self.learner=pilot_factory(track,state['learner'],model)(self.cards,snapshot_deck(state['learner']),0)
            self.learner.restore(state['learner']);self.rng=restore_rng(state['rng'])
            self.history=state['history'];self.counts=state['counts']
            self.winning_episodes=self._read_episodes('winning-episodes.json.gz')
            self.recent_episodes=self._read_episodes('recent-episodes.json.gz')
        else:
            deck=random_legal_deck(self.cards,self.rng)
            kwargs={'decision_model':model} if track=='switch' else {}
            self.learner=CLASSES[track](self.cards,deck,seed=seed_for(seed,track,'initial'),**kwargs)
            self.history=[self.learner.snapshot()]
            write(self.folder/'initial-checkpoint.json',self.history[0])
        self.started=time.monotonic();self.cpu_start=time.process_time();self.last_save=0.

    def _read_episodes(self,name):
        path=self.folder/name
        return json.loads(gzip.decompress(path.read_bytes())) if path.exists() else []

    def _save_episodes(self):
        for name,value in [('winning-episodes.json.gz',self.winning_episodes),('recent-episodes.json.gz',self.recent_episodes)]:
            target=self.folder/name;temporary=target.with_suffix('.tmp')
            temporary.write_bytes(gzip.compress(json.dumps(value,separators=(',',':')).encode()))
            os.replace(temporary,target)

    def progress(self,status='training'):
        return {'track':self.track,'status':status,'pid':os.getpid(),'updated_at_unix':time.time(),
                **self.counts,'wall_seconds_this_process':time.monotonic()-self.started,
                'cpu_seconds_this_process':time.process_time()-self.cpu_start,
                'policy_id':self.learner.policy_id,'skills_retained':len(getattr(self.learner,'skills',{})),
                'paid_spend_usd':0,'model_usage':self.model.usage() if self.model else None}

    def save(self,status='training'):
        snapshot=self.learner.snapshot()
        write(self.folder/'checkpoint.json',snapshot)
        write(self.folder/'training-state.json',{'visibility':'trusted_runner_private',
              'catalog_sha256':self.engine.catalog['catalog_sha256'],'seed':self.seed,
              'learner':snapshot,'history':self.history,'counts':self.counts,'rng':rng_state(self.rng)})
        self._save_episodes();write(self.folder/'progress.json',self.progress(status));self.last_save=time.monotonic()

    def train_one(self,deadline):
        index=self.counts['attempted'];remaining=deadline-time.time()
        if remaining<=0:return False
        self.counts['attempted']+=1
        before=self.learner.snapshot()
        try:deck=self.learner.propose_deck()
        except Exception as exc:
            status='unresolved' if getattr(exc,'budget_exhausted',False) else 'error'
            self.counts['unresolved' if status=='unresolved' else 'errors']+=1
            append(self.folder/'games.jsonl',{'game':index,'status':status,'stage':'proposal','error_kind':type(exc).__name__})
            self.save('budget_exhausted' if status=='unresolved' else 'error')
            return False
        if index==0:
            other_deck=random_legal_deck(self.cards,self.rng)
            opponent=RandomPilot(self.cards,other_deck,seed_for(self.seed,self.track,'uniform',index))
            opponent_id='untrained_uniform_control'
        else:
            previous=self.rng.choice(self.history);other_deck=snapshot_deck(previous)
            opponent=pilot_factory(self.track,previous,self.model)(self.cards,other_deck,seed_for(self.seed,self.track,'opponent',index))
            opponent_id='own_historical:'+digest(previous)[:16]
        if self.track=='voyager':self.learner.pending=None;self.learner.last_history_length=None
        remaining=deadline-time.time()
        if remaining<=0:
            self.counts['unresolved']+=1
            append(self.folder/'games.jsonl',{'game':index,'status':'unresolved','stage':'authorized_deadline'})
            self.save('deadline_reached');return False
        # The terminal deck-out rule must be reachable by passive policies.
        # Limits are compute bounds, never fabricated game losses or rewards.
        starting_role=self.starting_role(index)
        result=run_game(self.engine,[deck,other_deck],[self.learner,opponent],
                        seed_for(self.seed,self.track,'private_training_game',index),starting_player=starting_role,
                        max_actions=3000,max_turns=240,max_wall_seconds=min(600 if self.model else 30,remaining),
                        max_cpu_seconds=30,decision_wall_seconds=30 if self.model else 5)
        episode=result['episodes'][0];status=result['status']
        self.counts[{'completed':'completed','unresolved':'unresolved','error':'errors'}[status]]+=1
        self.counts['actions']+=result['actions'];self.counts['wins']+=int(episode['won'] is True)
        if status=='completed':
            self.learner.update([episode]);self.counts['updates']+=1
            after=self.learner.snapshot();self.history.append(after);self.history=self.history[-8:]
            self.recent_episodes=(self.recent_episodes+[episode])[-8:]
            if episode['won']:self.winning_episodes=(self.winning_episodes+[episode])[-16:]
        after=self.learner.snapshot()
        append(self.folder/'games.jsonl',{'game':index,'status':status,'won':episode['won'],'opponent':opponent_id,
               'actions':result['actions'],'turns':result['turns'],'wall_seconds':result['budget']['wall_seconds'],
               'cpu_seconds':result['budget']['cpu_seconds'],'stop_reason':result['budget']['stop_reason'],
               'faults':result['faults'],'error':result['error'],'before_sha256':digest(before),'after_sha256':digest(after),
               'completed_outcome_update':status=='completed','replay_sha256':result['replay_sha256'],
               'own_deck_sha256':digest(sorted(deck)),'starting_player':starting_role})
        # Preserve a legal action replay without exposing private inputs to peers.
        if index<2 or status=='error':
            write(self.folder/f'game-{index}-private-replay.json',{'visibility':'trusted_runner_private',
                  'decks':[deck,other_deck],'seed':result['seed'],'starting_player':starting_role,
                  'actions':result['action_trace'],'replay_sha256':result['replay_sha256']})
        if self.counts['completed']>=self.warmup_games and not (self.folder/'evaluation-checkpoint.json').exists():
            self.save()
            write(self.folder/'evaluation-checkpoint.json',best_training_snapshot(self.learner))
            write(self.folder/'evaluation-budget.json',self.progress('frozen_for_evaluation'))
            (self.folder/'evaluation-winning-episodes.json.gz').write_bytes(
                (self.folder/'winning-episodes.json.gz').read_bytes())
        if time.monotonic()-self.last_save>30 or index%25==0 or self.model:self.save()
        else:write(self.folder/'progress.json',self.progress())
        if result['faults']['engine_errors'] or self.counts['errors']>=3:
            self.save('error');return False
        return True

    def starting_role(self,index):
        if self.track in {'pps','voyager'}:
            row=self.learner.population[self.learner.active]
            return row.get('fitness_games',index)%2
        if self.track=='neural':return self.learner.deck_trial_games%2
        return index%2


def worker(track,folder,seed,deadline,warmup_games=128):
    folder=Path(folder);engine=Engine(load_catalog(ROOT/'output/core/executable-graph.jsonld'))
    trainer=TrackTrainer(engine,track,folder,seed,warmup_games=warmup_games)
    expected=json.loads((folder/'source-manifest.json').read_text())['files_sha256']
    try:
        while time.time()<deadline and not (folder/'STOP').exists():
            if trainer.counts['attempted']%100==0 and source_hashes()!=expected:
                trainer.save('source_changed');return
            if not trainer.train_one(deadline):break
        trainer.save('stopped' if (folder/'STOP').exists() else 'deadline_reached' if time.time()>=deadline else 'error')
    except BaseException:
        trainer.save('interrupted');raise


def _start_model(folder,model_path):
    with socket.socket() as reservation:
        reservation.bind(('127.0.0.1',0));port=reservation.getsockname()[1]
    log=(folder/'local-model.log').open('a')
    command=['/opt/homebrew/bin/llama-server','--model',str(model_path),'--host','127.0.0.1','--port',str(port),
             '--ctx-size','16384','--n-gpu-layers','99','--threads','4','--parallel','1','--no-webui']
    process=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
    url=f'http://127.0.0.1:{port}'
    for _ in range(120):
        if process.poll() is not None:raise RuntimeError('Local model startup failed; see local-model.log.')
        try:
            with urlopen(url+'/health',timeout=1) as response:
                if response.status==200:return process,log,url
        except Exception:time.sleep(.5)
    process.terminate();raise RuntimeError('Local model health check timed out.')


def supervise(folder,seed,deadline,model_path,warmup_games=128,resume_from=None):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=False);archive_source(folder)
    targets={t:warmup_games for t in NUMERICAL};targets['switch']=2
    if resume_from:
        previous=Path(resume_from);previous_run=json.loads((previous/'run.json').read_text())
        if deadline!=previous_run['deadline_unix'] or seed!=previous_run['seed']:
            raise ValueError('Continuation must retain the original seed and authorized deadline.')
        if not json.loads((previous/'status.json').read_text()).get('children_stopped'):
            raise ValueError('Previous campaign must be cleanly stopped before migration.')
        for track in [*NUMERICAL,'switch']:
            target=folder/track;target.mkdir()
            state=json.loads((previous/track/'training-state.json').read_text())
            cards=public_cards(load_catalog(ROOT/'output/core/executable-graph.jsonld'))
            kwargs={'decision_model':None} if track=='switch' else {}
            migrated=CLASSES[track].from_snapshot(cards,state['learner'],**kwargs).snapshot()
            state['learner']=migrated
            targets[track]=state['counts']['completed']+(warmup_games if track!='switch' else 2)
            write(target/'training-state.json',state);write(target/'initial-checkpoint.json',migrated)
            for name in ['winning-episodes.json.gz','recent-episodes.json.gz']:
                if (previous/track/name).exists():shutil.copyfile(previous/track/name,target/name)
        write(folder/'resume-provenance.json',{'previous_run':str(previous),'previous_source_manifest':json.loads((previous/'source-manifest.json').read_text()),
              'reason':'Training-side stale-incumbent selection correction; own lifetime outcomes, weights, skills and RNG preserved.',
              'heldout_outcomes_used_for_fitness_or_policy':False,'warmup_completed_targets':targets,
              'baseline':'Migrated own-training checkpoint at start of this continuation; not random initialization.',
              'interrupted_switch_game':'Unfinished prior game supplies no outcome update.'})
    write(folder/'run.json',{'run':'independent_eight_hour_local_training','seed':seed,'started_at_unix':time.time(),
          'deadline_unix':deadline,'pid':os.getpid(),'paid_spend_limit_usd':0,'paid_spend_usd':0,
          'catalog_sha256':load_catalog(ROOT/'output/core/executable-graph.jsonld')['catalog_sha256'],
          'max_duration_seconds':8*3600,'tracks_independent':True,'evaluation_feedback_to_training':False,
          'phone_server_restarted':False,'stop_file':str(folder/'STOP'),'resume_from':str(resume_from) if resume_from else None,
          'warmup_completed_targets':targets})
    workers=[];model_process=None;model_log=None;awake=None
    previous_handlers={}
    def stop_requested(signum,frame):
        (folder/'STOP').touch()
        raise SystemExit(128+signum)
    for sig in [signal.SIGTERM,signal.SIGHUP]:
        previous_handlers[sig]=signal.signal(sig,stop_requested)
    try:
        # Let the display sleep while keeping authorized training alive.
        if Path('/usr/bin/caffeinate').exists():
            awake=subprocess.Popen(['/usr/bin/caffeinate','-i','-w',str(os.getpid())],
                                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for track in NUMERICAL:
            log=(folder/(track+'-worker.log')).open('a')
            environment={**os.environ,'OPENBLAS_NUM_THREADS':'1','VECLIB_MAXIMUM_THREADS':'1','OMP_NUM_THREADS':'1'}
            p=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--worker',track,'--output',str(folder),
                  '--seed',str(seed),'--deadline',str(deadline),'--warmup-games',str(targets[track])],
                  stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,env=environment)
            workers.append((track,p,log))
        model_process,model_log,url=_start_model(folder,model_path)
        identity={'path':str(model_path),'weight_sha256':hashlib.sha256(Path(model_path).read_bytes()).hexdigest(),
                  'backend':'local llama.cpp','context_tokens':16384,'paid_spend_usd':0}
        write(folder/'model-identity.json',identity)
        engine=Engine(load_catalog(ROOT/'output/core/executable-graph.jsonld'))
        # One aggregate local allowance spans training and evaluation, with
        # persistent subquotas for individual evaluation cells.
        model=LocalDecisionModel(url,max_calls=50000,max_seconds=max(1,deadline-time.time()),
                                 budget_mode='inference',deadline=deadline)
        switch=TrackTrainer(engine,'switch',folder,seed,model,warmup_games=targets['switch'])
        write(folder/'status.json',{'phase':'warmup_training','pid':os.getpid(),'worker_pids':{t:p.pid for t,p,l in workers},
                                  'model_pid':model_process.pid,'deadline_unix':deadline})
        for _ in range(2):
            if not switch.train_one(deadline):break
        while not all((folder/t/'evaluation-checkpoint.json').exists() for t in NUMERICAL):
            if (folder/'STOP').exists() or time.time()>=deadline:return
            failed=[t for t,p,l in workers if p.poll() is not None]
            if failed:raise RuntimeError('Training worker stopped before warmup: '+','.join(failed))
            time.sleep(2)
        # Still evaluate a frozen incomplete Switch learner honestly if its
        # numerical/call budget ended before two completed training outcomes.
        if not (folder/'switch/evaluation-checkpoint.json').exists():
            write(folder/'switch/evaluation-checkpoint.json',best_training_snapshot(switch.learner))
            write(folder/'switch/evaluation-budget.json',switch.progress('incomplete_warmup'))
        run_evaluations(engine,folder,seed,model,deadline)
        write(folder/'status.json',{'phase':'sustained_training','pid':os.getpid(),
              'worker_pids':{t:p.pid for t,p,l in workers},'model_pid':model_process.pid,'deadline_unix':deadline,
              'evaluation_report':str(folder/'training-evaluation.json'),'interaction_report':str(folder/'interaction-audit/report.json')})
        final_evaluated=False
        while time.time()<deadline and not (folder/'STOP').exists():
            if source_hashes()!=json.loads((folder/'source-manifest.json').read_text())['files_sha256']:
                raise RuntimeError('Training sources changed during the run.')
            # Reserve the final hour for an independently seeded checkpoint
            # comparison while numerical training continues in other processes.
            if not final_evaluated and time.time()>=deadline-3600:
                destination=folder/'final-evaluation';destination.mkdir()
                switch.save()
                for track in [*NUMERICAL,'switch']:
                    target=destination/track;target.mkdir()
                    checkpoint=json.loads((folder/track/'checkpoint.json').read_text())
                    candidate=pilot_factory(track,checkpoint,model)(public_cards(engine.catalog),snapshot_deck(checkpoint),0)
                    write(target/'evaluation-checkpoint.json',best_training_snapshot(candidate))
                    progress=json.loads((folder/track/'progress.json').read_text())
                    write(target/'evaluation-budget.json',progress)
                    shutil.copyfile(folder/track/'initial-checkpoint.json',target/'initial-checkpoint.json')
                    shutil.copyfile(folder/track/'winning-episodes.json.gz',target/'evaluation-winning-episodes.json.gz')
                write(folder/'status.json',{'phase':'final_frozen_evaluation','pid':os.getpid(),'deadline_unix':deadline})
                run_evaluations(engine,destination,seed_for(seed,'final_checkpoint_evaluation'),model,deadline)
                final_evaluated=True
                write(folder/'status.json',{'phase':'sustained_training','pid':os.getpid(),'deadline_unix':deadline,
                      'worker_pids':{t:p.pid for t,p,l in workers},'model_pid':model_process.pid,
                      'final_evaluation_path':str(destination/'training-evaluation.json')})
            if not switch.train_one(deadline):
                switch.save('model_budget_or_error');break
        # Numerical workers retain their remaining authorized compute even if
        # the model's allowance ends. They cannot read this model's episodes.
        while time.time()<deadline and not (folder/'STOP').exists() and any(p.poll() is None for t,p,l in workers):
            time.sleep(10)
    finally:
        (folder/'STOP').touch()
        for track,p,log in workers:
            try:p.wait(timeout=40)
            except subprocess.TimeoutExpired:p.terminate();p.wait(timeout=5)
            log.close()
        if model_process is not None:
            model_process.terminate()
            try:model_process.wait(timeout=10)
            except subprocess.TimeoutExpired:model_process.kill();model_process.wait()
        if model_log:model_log.close()
        if awake is not None:
            awake.terminate();awake.wait(timeout=5)
        write(folder/'status.json',{'phase':'stopped','pid':os.getpid(),'stopped_at_unix':time.time(),
              'deadline_unix':deadline,'paid_spend_usd':0,'children_stopped':True})
        for sig,handler in previous_handlers.items():signal.signal(sig,handler)


def run_evaluations(engine,folder,seed,model,deadline):
    """Downstream only: this function never receives a live learner."""
    from training_evaluation import evaluate_training,reserve_seed_blocks
    from interaction_audit import mine_interaction_candidates,run_interaction_audit
    cards=public_cards(engine.catalog);candidates=[]
    for track in [*NUMERICAL,'switch']:
        path=folder/track;frozen=json.loads((path/'evaluation-checkpoint.json').read_text())
        initial=json.loads((path/'initial-checkpoint.json').read_text());budget=json.loads((path/'evaluation-budget.json').read_text())
        candidates.append({'track':track,'checkpoint':frozen,'initial_checkpoint':initial,
             'deck':snapshot_deck(frozen),'initial_deck':snapshot_deck(initial),
             'pilot_factory':pilot_factory(track,frozen,model),'initial_factory':pilot_factory(track,initial,model),
             'budget':{'wall_seconds':budget['wall_seconds_this_process'],'cpu_seconds':budget['cpu_seconds_this_process']}})
    write(folder/'status.json',{'phase':'balanced_evaluation','pid':os.getpid(),'deadline_unix':deadline})
    reference=lambda c,d,s:HeuristicPilot(c,d,s)
    # A neutral independent deck and evaluation-only reference opponent are
    # supplied to the evaluator, never to a learner or its deck proposal.
    namespace=folder.parent.name+':'+folder.name
    bank=[random_legal_deck(cards,random.Random(seed_for(seed,namespace,'heldout_common_deck')))]
    ledger=ROOT/'output/experiments/seed-ledger.json'
    @contextmanager
    def cell_context(cell,track,limits):
        started=time.monotonic()
        try:
            with model.budget_scope(folder.name+':evaluation:'+cell,512,480) if track=='switch' else nullcontext():yield
        finally:
            append(folder/'evaluation-progress.jsonl',{'cell':cell,'track':track,
                   'finished_at_unix':time.time(),'wall_seconds':time.monotonic()-started,
                   'model_calls':model.calls})
    report=evaluate_training(engine,candidates,reference,seed_ledger_path=ledger,
          output_path=folder/'training-evaluation.json',seed_blocks=2,
          deck_bank=bank,opponents=[{'id':'legacy_reference','deck':bank[0],'pilot_factory':reference}],
          max_actions=3000,max_turns=240,max_wall_seconds=5,max_cpu_seconds=5,max_cell_wall_seconds=30,
          track_budgets={'switch':{'max_wall_seconds':120,'max_cpu_seconds':30,
                         'max_cell_wall_seconds':480,'max_cell_cpu_seconds':120,'decision_wall_seconds':30}},
          cell_context=cell_context,
          runner=deadline_runner(deadline),
          bootstrap_samples=1000)
    write(folder/'model-usage-after-evaluation.json',model.usage())
    write(folder/'status.json',{'phase':'interaction_ablation','pid':os.getpid(),'deadline_unix':deadline})
    selected=next(c for c in candidates if c['track']=='voyager')
    episodes=json.loads(gzip.decompress((folder/'voyager/evaluation-winning-episodes.json.gz').read_bytes()))
    pairs=mine_interaction_candidates(cards,episodes,max_pairs=2,min_support=2,deck=selected['deck'])
    if not pairs:
        # Choose a different own-training deck solely from training evidence,
        # never from an evaluation score or suspected tournament recipe.
        pairs=mine_interaction_candidates(cards,episodes,max_pairs=1,min_support=2)
        if pairs:
            pair=set(pairs[0]['cards'])
            selected={**selected,'deck':next(e['deck'] for e in episodes if pair<=set(e['deck']))}
    reservation=reserve_seed_blocks(ledger,8,descriptor={'purpose':'interaction_ablation','run':namespace})
    blocks=list(range(reservation['start'],reservation['stop_exclusive']))
    # Calibrate the interaction probe against an own historical pilot; the
    # reference-opponent probe from the previous phase is retained separately.
    # Opponent selection uses an immutable own-training checkpoint, not wins
    # or losses from any held-out ablation cell.
    historical=json.loads((folder/'voyager/initial-checkpoint.json').read_text())
    historical_deck=snapshot_deck(historical)
    write(folder/'interaction-audit-context.json',{'opponent_origin':'own historical Voyager phase-baseline checkpoint',
          'opponent_checkpoint_sha256':digest(historical),'opponent_deck_sha256':digest(historical_deck),
          'condition':'Exploratory sensitivity probe against own history; separate from the retained reference-opponent probe.',
          'training_feedback':False,'namespace':namespace})
    audit=run_interaction_audit(engine,selected['deck'],selected['pilot_factory'],historical_deck,
          pilot_factory('voyager',historical),
          blocks,output=folder/'interaction-audit',training_episodes=episodes,candidates=pairs,
          replacements_per_pair=2,max_actions=3000,max_turns=240,runner=deadline_runner(deadline),
          runner_limits={'max_wall_seconds':5,'max_cpu_seconds':5,'decision_wall_seconds':5},deadline_unix=deadline)
    write(folder/'evaluation-completion.json',{'phase':'evaluation_and_interventions_executed','finished_at_unix':time.time(),
          'evaluation_path':str(folder/'training-evaluation.json'),'interaction_path':str(folder/'interaction-audit/report.json'),
          'paid_spend_usd':0,'meta_discovery_claim':False,'results_used_for_training':False})


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--worker',choices=NUMERICAL)
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--seed',type=int,default=2026111502)
    parser.add_argument('--deadline',type=float,required=True);parser.add_argument('--warmup-games',type=int,default=128)
    parser.add_argument('--model-path',type=Path)
    parser.add_argument('--resume-from',type=Path)
    args=parser.parse_args()
    if args.deadline>time.time()+8*3600+5:raise ValueError('The authorized local window is at most eight hours.')
    if args.worker:worker(args.worker,args.output,args.seed,args.deadline,args.warmup_games)
    else:
        if not args.model_path or not args.model_path.is_file():parser.error('An existing cached local model is required.')
        supervise(args.output,args.seed,args.deadline,args.model_path,args.warmup_games,args.resume_from)


if __name__=='__main__':main()
