#!/usr/bin/env python3
"""Durable independent local training and separately scheduled frozen evaluations.

Only public card definitions and each worker's own generated experience are
training inputs. Evaluator reports never enter this module's worker state.
"""
import argparse
from contextlib import nullcontext
from copy import copy,deepcopy
import gzip
import hashlib
import json
import os
from pathlib import Path
import random
import signal
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent
TRACKS=('neural','neural_control','pps','voyager','switch')
HEAVY_KEYS={'W','b','u','v','residual_params','adam_m','adam_v'}


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def seed_for(*parts):return int(digest(parts)[:15],16)


def write(path,value,compressed=False):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    raw=json.dumps(value,separators=(',',':'),allow_nan=False).encode()
    if compressed:raw=gzip.compress(raw)
    temporary=path.with_name(path.name+f'.tmp-{os.getpid()}')
    with temporary.open('wb') as stream:
        stream.write(raw);stream.flush();os.fsync(stream.fileno())
    os.replace(temporary,path)


def read(path):
    path=Path(path);raw=path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix=='.gz' else raw)


class ObjectStore:
    """Private content-addressed JSON; unchanged model arrays are written once."""
    def __init__(self,folder):
        self.folder=Path(folder);self.folder.mkdir(parents=True,exist_ok=True);self._verified={}
    def put(self,value):
        ref=digest(value);path=self.folder/(ref+'.json.gz')
        if path.exists():
            stat=path.stat();signature=(stat.st_mtime_ns,stat.st_size)
            if self._verified.get(ref)==signature:return ref
            try:self.read(ref);return ref
            except (ValueError,OSError,EOFError):
                quarantine=self.folder/'quarantine';quarantine.mkdir(exist_ok=True)
                os.replace(path,quarantine/(ref+f'-{time.time_ns()}.bad'))
        raw=gzip.compress(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode())
        temporary=self.folder/('.'+ref+f'.tmp-{os.getpid()}-{time.time_ns()}')
        fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        try:
            with os.fdopen(fd,'wb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
            os.replace(temporary,path)
        finally:temporary.unlink(missing_ok=True)
        stat=path.stat();self._verified[ref]=(stat.st_mtime_ns,stat.st_size)
        return ref
    def read(self,ref):
        if not isinstance(ref,str) or len(ref)!=64 or any(c not in '0123456789abcdef' for c in ref):
            raise ValueError('Invalid private object reference.')
        path=self.folder/(ref+'.json.gz');value=read(path)
        if digest(value)!=ref:raise ValueError('Private object checksum mismatch.')
        stat=path.stat();self._verified[ref]=(stat.st_mtime_ns,stat.st_size)
        return value
    def pack_snapshot(self,snapshot):
        heavy={k:v for k,v in snapshot.items() if k in HEAVY_KEYS}
        light={k:v for k,v in snapshot.items() if k not in HEAVY_KEYS}
        return self.put({'format':'split-pilot-v1','light':light,'heavy_ref':self.put(heavy)})
    def unpack_snapshot(self,ref):
        value=self.read(ref)
        if value.get('format')!='split-pilot-v1':raise ValueError('Unknown snapshot format.')
        return {**value['light'],**self.read(value['heavy_ref'])}
    def collect(self,refs):
        keep=set(refs)
        for ref in list(keep):
            value=self.read(ref)
            if isinstance(value,dict) and value.get('format')=='split-pilot-v1':keep.add(value['heavy_ref'])
        for path in self.folder.glob('*.json.gz'):
            if path.name[:-8] not in keep:path.unlink()


class HistoryReservoir:
    """Bounded temporal coverage, retaining oldest and newest own snapshots."""
    def __init__(self,capacity=32,entries=None):
        if type(capacity) is not int or capacity<2:raise ValueError('History capacity must be at least two.')
        self.capacity=capacity;self.entries=deepcopy(entries or [])
    def add(self,reference,completed,policy_id=None):
        before={r['reference'] for r in self.entries}
        if reference not in before:self.entries.append({'reference':reference,'completed':completed,'policy_id':policy_id})
        self.entries.sort(key=lambda r:r['completed'])
        if len(self.entries)>self.capacity:
            rows=self.entries;chosen=[0];low=rows[0]['completed'];high=rows[-1]['completed']
            for slot in range(1,self.capacity-1):
                target=low+(high-low)*slot/(self.capacity-1)
                eligible=range(chosen[-1]+1,len(rows)-(self.capacity-slot)+1)
                chosen.append(min(eligible,key=lambda i:(abs(rows[i]['completed']-target),i)))
            chosen.append(len(rows)-1);self.entries=[rows[i] for i in chosen]
        return before-{r['reference'] for r in self.entries}


def classes():
    from four_tracks import CLASSES
    from neural_training import NeuralPilotV2
    from experiment_models import NeuralPilot
    return {**CLASSES,'neural':NeuralPilotV2,'neural_control':NeuralPilot}


def restore_pilot(track,cards,snapshot,model=None,policy_classes=None):
    cls=(policy_classes or classes())[track]
    options={'decision_model':model} if track=='switch' else {}
    if track in {'pps','voyager'}:options['feature_version']=2
    return cls.from_snapshot(cards,snapshot,**options)


def reset_game_transients(pilot,track):
    """Clear an unfinished game's macro evidence without changing its skills."""
    if track!='voyager':return
    for key,value in {'pending':None,'last_history_length':None,'last_turn':None,
        'execution_log':[],'execution_policy_id':None,'applicability_log':[],
        'used_contexts':[],'explore_next':False}.items():
        if hasattr(pilot,key):setattr(pilot,key,deepcopy(value))


def initial_snapshot(folder,track):
    """Find the earliest available own initial anchor through resume lineage."""
    folder=Path(folder);seen=set();result=None
    for _ in range(16):
        if folder in seen:break
        seen.add(folder)
        path=folder/track/'initial-checkpoint.json'
        if path.exists():result=read(path)
        run=folder/'run.json'
        previous=read(run).get('resume_from') if run.exists() else None
        if not previous:break
        folder=Path(previous)
    return result


def lineage_snapshots(folder,track,limit=8):
    """Chronological own-policy anchors, selected without any evaluator data."""
    if type(limit) is not int or limit<2:raise ValueError('At least two lineage anchors are required.')
    folder=Path(folder);seen=set();chain=[]
    for _ in range(16):
        if folder in seen:break
        seen.add(folder);chain.append(folder)
        path=folder/'run.json';previous=read(path).get('resume_from') if path.exists() else None
        if not previous:break
        folder=Path(previous)
    rows=[];hashes=set()
    for origin in reversed(chain):
        for filename in ('initial-checkpoint.json','checkpoint.json'):
            path=origin/track/filename
            if not path.exists():continue
            snapshot=read(path);identifier=digest(snapshot)
            if identifier in hashes:continue
            hashes.add(identifier)
            rows.append({'snapshot':snapshot,'completed':snapshot.get('games',snapshot.get('updates',0)),
                'source_path':str(path),'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    rows.sort(key=lambda row:row['completed'])
    if len(rows)>limit:
        rows=[rows[round(i*(len(rows)-1)/(limit-1))] for i in range(limit)]
    return rows


class WindowTrainer:
    def __init__(self,engine,track,folder,seed,deadline,resume_from=None,model=None,
                 policy_classes=None,runner=None,clock=None,history_size=32):
        from experiment_features import restore_rng,rng_state,random_legal_deck
        from experiment_models import public_cards
        from experiment_core import run_game
        self.engine=engine;self.track=track;self.folder=Path(folder)/track
        self.folder.mkdir(parents=True,exist_ok=True);self.store=ObjectStore(self.folder/'objects')
        self.seed=seed;self.deadline=deadline;self.model=model;self.policy_classes=policy_classes
        self.runner=runner or run_game;self.clock=clock or time.time;self.cards=public_cards(engine.catalog)
        self.rng=random.Random(seed_for(seed,track,'trainer'));self.history=HistoryReservoir(history_size)
        self.pending=[];self.winning=[];self.recent=[];self.cohorts={};self.inflight=None;self.journal_seq=0
        self.lineage_anchors=[]
        self.migration_evidence=None
        self.journal_offset=0;self._unapplied_record=None
        self.retry_not_before=0.;self.retry_streak=0;self.last_failure=None
        self.counts={'attempted':0,'completed':0,'wins':0,'unresolved':0,'errors':0,'actions':0,'updates':0,'optimizer_batches':0}
        self.started=time.monotonic();self.cpu_started=time.process_time();self.last_save=0.;self.saved_completed=0
        self.state_path=self.folder/'state.json.gz';self.journal_path=self.folder/'journal.jsonl'
        if self.state_path.exists():
            state=read(self.state_path)
            if state['seed']!=seed or state['deadline']!=deadline or state['catalog_sha256']!=engine.catalog['catalog_sha256']:
                raise ValueError('Worker resume seed/deadline/catalog mismatch.')
            self.counts=state['counts'];self.rng=restore_rng(state['trainer_rng'])
            self.learner=restore_pilot(track,self.cards,self.store.unpack_snapshot(state['learner_ref']),model,policy_classes)
            if state.get('abi'):
                restored=self.learner.snapshot();abi=state['abi']
                if (abi['pilot_type']!=type(self.learner).__module__+':'+type(self.learner).__qualname__ or
                    abi['feature_version']!=restored.get('feature_version',1) or
                    abi['architecture_version']!=restored.get('architecture_version',1)):
                    raise ValueError('Worker resume policy ABI changed; migrate into a new window.')
            self.pending=state['pending_episode_refs'];self.winning=state['winning_episode_refs'];self.recent=state['recent_episode_refs']
            self.history=HistoryReservoir(history_size,state['history']);self.cohorts=state.get('cohorts',{})
            self.baseline_old_ref=state['baseline_old_ref'];self.baseline_migrated_ref=state['baseline_migrated_ref']
            self.anchor_ref=state['anchor_ref'];self.journal_seq=state['journal_seq'];self.inflight=state.get('inflight')
            self.lineage_anchors=state.get('lineage_anchors',[])
            self.migration_evidence=state.get('migration_evidence')
            self.journal_offset=state.get('journal_offset',0);self.old_counts=state['old_counts']
            self.retry_not_before=state.get('retry_not_before',0.);self.retry_streak=state.get('retry_streak',0)
            self.last_failure=state.get('last_failure')
            self.recover()
        else:
            old=None
            if resume_from:
                source_track=track
                own_source=Path(resume_from)/track
                if track=='neural_control' and not any((own_source/name).exists() for name in ('training-state.json','state.json.gz')):
                    source_track='neural'
                previous=Path(resume_from)/source_track
                if (previous/'training-state.json').exists():old=read(previous/'training-state.json')
                elif (previous/'state.json.gz').exists():
                    old_state=read(previous/'state.json.gz');old_store=ObjectStore(previous/'objects')
                    old=self._recover_prior_window(previous,old_state,old_store)
            if old:
                raw=old['learner'];self.counts.update(old['counts']);self.old_counts=deepcopy(self.counts)
                if old.get('rng'):self.rng=restore_rng(old['rng'])
                self.learner=restore_pilot(track,self.cards,raw,model,policy_classes)
                self.baseline_old_ref=self.store.pack_snapshot(raw)
                self.pending=[self.store.put(e) for e in old.get('_pending_episodes',[])]
                self.cohorts=deepcopy(old.get('_cohorts',{}))
                imported={}
                for label,filename,bound in [('winning','winning-episodes.json.gz',16),('recent','recent-episodes.json.gz',8)]:
                    path=previous/filename
                    if '_'+label+'_episodes' in old:episodes=old['_'+label+'_episodes']
                    elif path.exists():episodes=read(path)
                    else:episodes=[]
                    if not isinstance(episodes,list):raise ValueError('Own episode archive must be a list.')
                    valid=[]
                    for episode in episodes:
                        if not isinstance(episode,dict) or episode.get('reward') not in (0,1):continue
                        if episode.get('won',True) is None:continue
                        if label=='winning' and episode['reward']!=1:continue
                        valid.append(episode)
                    imported[label]=valid[-bound:]
                self.winning=[self.store.put(e) for e in imported['winning']]
                self.recent=[self.store.put(e) for e in imported['recent']]
                evidence={'source_track':source_track,'winning_episodes':len(self.winning),
                          'recent_episodes':len(self.recent),'candidate_outcomes_recredited':0,
                          **old.get('_recovery',{}),'pending_completed_imported':len(self.pending)}
                revalidate=getattr(self.learner,'revalidate_legacy_skills',None)
                if track=='voyager' and callable(revalidate):
                    evidence['skill_revalidation']=revalidate(imported['winning'])
                self.migration_evidence=evidence
                for snapshot in old.get('history',[]):
                    restored=restore_pilot(track,self.cards,snapshot,model,policy_classes).snapshot()
                    age=restored.get('games',restored.get('updates',0))
                    self.history.add(self.store.pack_snapshot(restored),age,restored.get('policy_id'))
                anchor=initial_snapshot(resume_from,source_track) or raw
                self.anchor_ref=self.store.pack_snapshot(restore_pilot(track,self.cards,anchor,model,policy_classes).snapshot())
                for row in lineage_snapshots(resume_from,source_track):
                    snapshot=restore_pilot(track,self.cards,row['snapshot'],model,policy_classes).snapshot()
                    reference=self.store.pack_snapshot(snapshot)
                    entry={k:v for k,v in row.items() if k!='snapshot'}
                    entry['reference']=reference;self.lineage_anchors.append(entry)
                    self.history.add(reference,row['completed'],snapshot.get('policy_id'))
            else:
                self.learner=(policy_classes or classes())[track](self.cards,random_legal_deck(self.cards,self.rng),
                    seed=seed_for(seed,track,'initial'),**({'decision_model':model} if track=='switch' else
                                                       {'feature_version':2} if track in {'pps','voyager'} else {}))
                self.old_counts=deepcopy(self.counts);self.baseline_old_ref=self.store.pack_snapshot(self.learner.snapshot())
                self.anchor_ref=self.baseline_old_ref
            migrated=self.learner.snapshot();self.baseline_migrated_ref=self.store.pack_snapshot(migrated)
            write(self.folder/'initial-checkpoint.json',migrated)
            if track=='neural_control' and (old is None or source_track!='neural_control'):
                self.learner.rng=random.Random(seed_for(seed,track,'independent_control_rng'))
                self.rng=random.Random(seed_for(seed,track,'independent_control_trainer_rng'))
            self.history.add(self.baseline_migrated_ref,self.counts['completed'],migrated.get('policy_id'))
            write(self.folder/'baseline-descriptors.json',{'old_terminal_ref':self.baseline_old_ref,
                'migration_ref':self.baseline_migrated_ref,'old_counts':self.old_counts,
                'lineage_anchors':self.lineage_anchors,
                'migration_evidence':self.migration_evidence,
                'training_inputs':'Own earlier checkpoints/outcomes only; no evaluation outcomes.'})
            self.save('initialized')

    def _recover_prior_window(self,previous,state,old_store):
        """Recover committed own journal data in memory; never write old run.

        Completed PPO rollouts remain with the exact frozen policy, optimizer
        and cohort that produced them. An interrupted game has no win credit.
        """
        from experiment_features import restore_rng,rng_state
        raw=old_store.unpack_snapshot(state['learner_ref'])
        restored=restore_pilot(self.track,self.cards,raw,self.model,self.policy_classes)
        migrated=restored.snapshot()
        if state.get('pending_episode_refs'):
            keys=HEAVY_KEYS|{'feature_version','architecture_version','ppo_config','optimizer_rate',
                            'adam_step','ppo_updates','learning_rate'}
            if (self.track!='neural' or raw.get('feature_version')!=2 or raw.get('architecture_version')!=3 or
                migrated.get('feature_version')!=2 or migrated.get('architecture_version')!=3 or
                digest({k:raw[k] for k in keys if k in raw})!=digest({k:migrated[k] for k in keys if k in migrated})):
                raise ValueError('Pending PPO batch is incompatible with the continuation policy ABI.')
        references={}
        def transfer(ref):
            if ref not in references:
                value=old_store.read(ref)
                references[ref]=(self.store.pack_snapshot(old_store.unpack_snapshot(ref))
                    if isinstance(value,dict) and value.get('format')=='split-pilot-v1' else self.store.put(value))
            return references[ref]
        def cohorts(rows):
            result=deepcopy(rows)
            for specs in result.values():
                for spec in specs:
                    if 'reference' in spec:spec['reference']=transfer(spec['reference'])
            return result
        shadow=copy(self);shadow.learner=restored;shadow.counts=deepcopy(state['counts'])
        shadow.rng=restore_rng(state['trainer_rng']);shadow.pending=[transfer(r) for r in state['pending_episode_refs']]
        shadow.winning=[transfer(r) for r in state['winning_episode_refs']]
        shadow.recent=[transfer(r) for r in state['recent_episode_refs']]
        history=deepcopy(state['history'])
        for entry in history:entry['reference']=transfer(entry['reference'])
        shadow.history=HistoryReservoir(self.history.capacity,history);shadow.cohorts=cohorts(state.get('cohorts',{}))
        shadow.inflight=state.get('inflight');last=state['journal_seq'];recovered=0
        path=Path(previous)/'journal.jsonl';truncated=0
        if path.exists():
            with path.open('rb') as stream:
                stream.seek(state.get('journal_offset',0));lines=stream.read().splitlines(keepends=True)
            for index,line in enumerate(lines):
                try:record=json.loads(line)
                except json.JSONDecodeError:
                    if index==len(lines)-1 and not line.endswith(b'\n'):truncated=len(line);break
                    raise
                if record['seq']<=last:continue
                if record['seq']!=last+1:raise ValueError('Prior window journal is noncontiguous.')
                last=record['seq']
                if record['kind']=='started':
                    if shadow.inflight is not None:raise ValueError('Prior window has nested active games.')
                    shadow.inflight=record['game'];shadow.counts['attempted']+=1
                elif record['kind']=='result':
                    record=deepcopy(record);record['post_choice_ref']=transfer(record['post_choice_ref'])
                    if record.get('episode_ref'):record['episode_ref']=transfer(record['episode_ref'])
                    record['cohorts']=cohorts(record.get('cohorts',shadow.cohorts))
                    shadow._apply_result(record);recovered+=1
                elif record['kind']=='orphaned':shadow.counts['unresolved']+=1;shadow.inflight=None
                else:raise ValueError('Unknown prior window journal record.')
        orphan=shadow.inflight
        if orphan is not None:shadow.counts['unresolved']+=1;shadow.inflight=None
        return {'learner':shadow.learner.snapshot(),'counts':shadow.counts,'rng':rng_state(shadow.rng),
            'history':[self.store.unpack_snapshot(r['reference']) for r in shadow.history.entries],
            '_pending_episodes':[self.store.read(r) for r in shadow.pending],
            '_winning_episodes':[self.store.read(r) for r in shadow.winning],
            '_recent_episodes':[self.store.read(r) for r in shadow.recent],
            '_cohorts':shadow.cohorts,'_recovery':{'recovered_journal_results':recovered,
                'orphaned_game':orphan,'truncated_prior_tail_bytes':truncated,
                'prior_state_sha256':hashlib.sha256((Path(previous)/'state.json.gz').read_bytes()).hexdigest(),
                'prior_archive_unchanged':True}}

    def _journal(self,record):
        self.journal_seq+=1;record={**record,'seq':self.journal_seq}
        with self.journal_path.open('ab') as stream:
            before=stream.tell();stream.write((json.dumps(record,separators=(',',':'),allow_nan=False)+'\n').encode())
            stream.flush();os.fsync(stream.fileno());self.journal_offset=stream.tell()
        return {**record,'_offset_before':before}

    def _restore(self,ref):return restore_pilot(self.track,self.cards,self.store.unpack_snapshot(ref),self.model,self.policy_classes)

    def _apply_result(self,record):
        from experiment_features import restore_rng
        if self.inflight!=record['game']:raise ValueError('Journal result has no matching started game.')
        learner=self._restore(record['post_choice_ref']);counts=deepcopy(self.counts)
        pending=list(self.pending);winning=list(self.winning);recent=list(self.recent)
        status=record['status'];counts[{'completed':'completed','unresolved':'unresolved','error':'errors'}[status]]+=1
        counts['actions']+=record.get('actions',0)
        if status=='completed':
            ref=record['episode_ref'];episode=self.store.read(ref);counts['wins']+=int(episode['reward']==1)
            recent=(recent+[ref])[-8:]
            if episode['reward']==1:winning=(winning+[ref])[-16:]
            if self.track=='neural':
                pending.append(ref)
                if len(pending)==4:
                    learner.update([self.store.read(r) for r in pending]);pending=[]
                    counts['updates']+=4;counts['optimizer_batches']+=1
            else:learner.update([episode]);counts['updates']+=1
        self.learner=learner;self.counts=counts;self.pending=pending;self.winning=winning;self.recent=recent
        self.rng=restore_rng(record['trainer_rng'])
        self.cohorts=deepcopy(record.get('cohorts',self.cohorts))
        if status=='completed' and counts['completed']%8==0:
            snapshot=learner.snapshot()
            self.history.add(self.store.pack_snapshot(snapshot),counts['completed'],snapshot.get('policy_id'))
        self.inflight=None

    def recover(self):
        if self.journal_path.exists():
            with self.journal_path.open('rb') as stream:
                stream.seek(self.journal_offset);tail=stream.read()
            lines=tail.splitlines(keepends=True);last=self.journal_seq;valid_offset=self.journal_offset
            for index,line in enumerate(lines):
                try:record=json.loads(line)
                except json.JSONDecodeError:
                    if index==len(lines)-1 and not line.endswith(b'\n'):
                        (self.folder/f'orphaned-journal-tail-{time.time_ns()}.bin').write_bytes(line)
                        with self.journal_path.open('r+b') as stream:stream.truncate(valid_offset)
                        break
                    raise
                valid_offset+=len(line);self.journal_offset=valid_offset
                if record['seq']<=last:continue
                if record['seq']!=self.journal_seq+1:raise ValueError('Noncontiguous private journal.')
                self.journal_seq=record['seq']
                if record['kind']=='started':
                    if self.inflight is not None:raise ValueError('Nested incomplete journal game.')
                    self.inflight=record['game'];self.counts['attempted']+=1
                elif record['kind']=='result':self._apply_result(record)
                elif record['kind']=='orphaned':
                    self.counts['unresolved']+=1;self.inflight=None
                else:raise ValueError('Unknown journal record.')
        if self.inflight is not None:
            self._journal({'kind':'orphaned','game':self.inflight,'reason':'Interrupted game has no terminal outcome.'})
            self.counts['unresolved']+=1;self.inflight=None
        self.save('recovered')

    def starting_role(self):
        if self.track in {'pps','voyager'}:return self.learner.population[self.learner.active].get('fitness_games',0)%2
        if self.track in {'neural','neural_control'}:return (self.learner.deck_trial_games+len(self.pending))%2
        return self.counts['completed']%2

    def _cohort(self):
        from experiment_features import random_legal_deck
        if self.track in {'pps','voyager'}:
            group=self.learner.generation;trial=self.learner.population[self.learner.active].get('fitness_games',0)
        elif self.track in {'neural','neural_control'}:group=self.learner.deck_cycles//4;trial=(self.learner.deck_trial_games+len(self.pending))%4
        else:group=self.counts['completed']//4;trial=self.counts['completed']%4
        key=f'{self.track}:{group}'
        if key not in self.cohorts:
            current=self.store.pack_snapshot(self.learner.snapshot());rows=[]
            for i in range(4):
                rng=random.Random(seed_for(self.seed,self.track,'own_cohort',group,i));kind=(i+group)%3
                if kind==0:spec={'kind':'uniform','deck':random_legal_deck(self.cards,rng)}
                elif kind==1:spec={'kind':'current','reference':current}
                else:
                    pool=list(dict.fromkeys([self.anchor_ref]+[r['reference'] for r in self.lineage_anchors]+
                                            [r['reference'] for r in self.history.entries]))
                    spec={'kind':'own_history','reference':rng.choice(pool)}
                rows.append({**spec,'seed':seed_for(self.seed,self.track,'cohort_game',group,i),
                             'pilot_seed':seed_for(self.seed,self.track,'cohort_opponent',group,i)})
            self.cohorts={key:rows}
        return deepcopy(self.cohorts[key][trial])

    def train_one(self):
        from experiment_features import rng_state
        from experiment_models import RandomPilot
        if self.clock()>=self.deadline:return False
        if self.clock()<self.retry_not_before:return True
        game=self.counts['attempted'];self._journal({'kind':'started','game':game})
        self.inflight=game;self.counts['attempted']+=1
        result_committed=False
        try:
            reset_game_transients(self.learner,self.track)
            deck=self.learner.propose_deck();spec=self._cohort()
            if spec['kind']=='uniform':
                other_deck=spec['deck'];opponent=RandomPilot(self.cards,other_deck,spec['pilot_seed'])
            else:
                opponent=self._restore(spec['reference']);snapshot=opponent.snapshot()
                other_deck=list(snapshot.get('own_deck',snapshot.get('deck')));opponent.rng=random.Random(spec['pilot_seed'])
            reset_game_transients(opponent,self.track)
            remaining=max(0.,self.deadline-self.clock())
            if remaining<=0:result={'status':'unresolved','actions':0,'budget':{'stop_reason':'authorized_deadline'}}
            else:
                result=self.runner(self.engine,[deck,other_deck],[self.learner,opponent],spec['seed'],
                    starting_player=self.starting_role(),learn=False,max_actions=3000,max_turns=240,
                    max_wall_seconds=min(1200 if self.track=='switch' else 30,remaining),
                    max_cpu_seconds=60 if self.track=='switch' else 30,
                    decision_wall_seconds=95 if self.track=='switch' else 5)
            status=result['status'];episode_ref=None
            if status=='completed':episode_ref=self.store.put(result['episodes'][0])
            post=self.store.pack_snapshot(self.learner.snapshot())
            record=self._journal({'kind':'result','game':game,'status':status,'episode_ref':episode_ref,
                'post_choice_ref':post,'trainer_rng':rng_state(self.rng),'actions':result.get('actions',0),
                'cohorts':self.cohorts,
                'opponent_kind':spec['kind'],'hidden_seed':spec['seed'],'starting_player':self.starting_role(),
                'stop_reason':result.get('budget',{}).get('stop_reason'),'faults':result.get('faults'),
                'error':result.get('error'),'budget_error':result.get('budget_error'),'replay_sha256':result.get('replay_sha256')})
            result_committed=True
            self._apply_result(record)
            self.retry_streak=0;self.retry_not_before=0.
        except Exception as exc:
            if result_committed:
                # Keep the valid observation in the journal, but don't persist
                # an un-applied result as if it had already updated the learner.
                self.journal_seq=record['seq']-1
                self.journal_offset=record['_offset_before'];self._unapplied_record=record
                self.save('faulted_unapplied_result')
                raise
            if self.inflight is not None:
                record=self._journal({'kind':'result','game':game,
                    'status':'unresolved' if getattr(exc,'budget_exhausted',False) else 'error','episode_ref':None,
                    'post_choice_ref':self.store.pack_snapshot(self.learner.snapshot()),'trainer_rng':rng_state(self.rng),
                    'cohorts':self.cohorts,'actions':0,'stage':'proposal_or_update','error_kind':type(exc).__name__,
                    'error_message':str(exc)[:4000],'retryable':bool(getattr(exc,'retryable',False))})
                self._apply_result(record)
            retryable=bool(getattr(exc,'retryable',False));self.retry_streak+=1
            self.last_failure={'type':type(exc).__name__,'message':str(exc)[:4000],'retryable':retryable,'at_unix':self.clock()}
            self.retry_not_before=self.clock()+min(40,2**min(self.retry_streak,5)) if retryable else 0.
            self.save('retry_wait' if retryable else 'budget_blocked' if getattr(exc,'budget_exhausted',False) else 'faulted')
            return retryable and self.clock()<self.deadline
        if self.counts['completed']-self.saved_completed>=8 or time.monotonic()-self.last_save>=30 or self.track=='switch':self.save()
        else:write(self.folder/'progress.json',self.snapshot_metadata())
        return self.counts['errors']-self.old_counts.get('errors',0)<3

    def snapshot_metadata(self,status='training'):
        return {'track':self.track,'status':status,'pid':os.getpid(),'updated_at_unix':self.clock(),
            **self.counts,'phase_completed':self.counts['completed']-self.old_counts.get('completed',0),
            'pending_completed_episodes':len(self.pending),'history_size':len(self.history.entries),
            'lineage_anchor_count':len(self.lineage_anchors),
            'wall_seconds_this_process':time.monotonic()-self.started,'cpu_seconds_this_process':time.process_time()-self.cpu_started,
            'policy_id':getattr(self.learner,'policy_id',None),'paid_spend_usd':0,
            'retry_not_before':self.retry_not_before,'last_failure':self.last_failure,
            'model_usage':self.model.usage() if self.model else None}

    def save(self,status='training'):
        from experiment_features import rng_state
        from experiment_core import SCHEMA_VERSION
        snapshot=self.learner.snapshot();ref=self.store.pack_snapshot(snapshot)
        state={'schema_version':1,'catalog_sha256':self.engine.catalog['catalog_sha256'],'seed':self.seed,
            'abi':{'pilot_type':type(self.learner).__module__+':'+type(self.learner).__qualname__,
                   'feature_version':snapshot.get('feature_version',1),
                   'architecture_version':snapshot.get('architecture_version',1),
                   'observation_schema_version':SCHEMA_VERSION,'decision_context_version':1},
            'deadline':self.deadline,'learner_ref':ref,'trainer_rng':rng_state(self.rng),'counts':self.counts,
            'old_counts':self.old_counts,'pending_episode_refs':self.pending,'winning_episode_refs':self.winning,
            'recent_episode_refs':self.recent,'history':self.history.entries,'cohorts':self.cohorts,
            'journal_seq':self.journal_seq,'inflight':self.inflight,'baseline_old_ref':self.baseline_old_ref,
            'journal_offset':self.journal_offset,
            'baseline_migrated_ref':self.baseline_migrated_ref,'anchor_ref':self.anchor_ref,
            'lineage_anchors':self.lineage_anchors,
            'migration_evidence':self.migration_evidence,
            'retry_not_before':self.retry_not_before,'retry_streak':self.retry_streak,'last_failure':self.last_failure}
        write(self.state_path,state,True);write(self.folder/'progress.json',self.snapshot_metadata(status))
        self.last_save=time.monotonic();self.saved_completed=self.counts['completed']
        refs={ref,self.baseline_old_ref,self.baseline_migrated_ref,self.anchor_ref,*self.pending,*self.winning,*self.recent}
        refs.update(r['reference'] for r in self.history.entries)
        refs.update(r['reference'] for r in self.lineage_anchors)
        refs.update(row['reference'] for rows in self.cohorts.values() for row in rows if 'reference' in row)
        if self._unapplied_record:
            entry=self._unapplied_record
            refs.update(entry[k] for k in ('post_choice_ref','episode_ref') if entry.get(k))
            refs.update(row['reference'] for rows in entry.get('cohorts',{}).values() for row in rows if 'reference' in row)
        self.store.collect(refs)


def load_worker_checkpoint(folder):
    folder=Path(folder);store=ObjectStore(folder/'objects')
    for _ in range(4):
        state=read(folder/'state.json.gz')
        try:return store.unpack_snapshot(state['learner_ref']),state
        except FileNotFoundError:
            fresh=read(folder/'state.json.gz')
            if fresh['learner_ref']==state['learner_ref']:raise
    raise RuntimeError('Worker checkpoint kept changing during freeze; retry snapshot request.')


def evaluation_due(now,started,deadline,completed_stages):
    if now>=deadline:return None
    if 'final' not in completed_stages and now>=deadline-90*60:return 'final'
    if 'periodic' not in completed_stages and now>=started+2*3600:return 'periodic'
    return None


def source_hashes():
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(ROOT.glob('*.py')) if not p.name.startswith('test_')}


def worker(args):
    from engine import Engine
    from rules_catalog import load_catalog
    from experiment_models import LocalDecisionModel
    folder=Path(args.output);expected=read(folder/'source-manifest.json')['files_sha256']
    if source_hashes()!=expected:raise RuntimeError('Worker refuses changed source before restoring or updating state.')
    engine=Engine(load_catalog(ROOT/'output/core/executable-graph.jsonld'))
    model=LocalDecisionModel(args.model_url,max_calls=100000,max_seconds=max(1,args.deadline-time.time()),
        budget_mode='inference',deadline=args.deadline) if args.worker=='switch' and args.model_url else None
    if args.worker=='switch' and model is None:
        write(folder/'switch/progress.json',{'track':'switch','status':'disabled_no_local_model','paid_spend_usd':0});return
    trainer=WindowTrainer(engine,args.worker,folder,args.seed,args.deadline,args.resume_from,model)
    def stop(signum,frame):raise KeyboardInterrupt
    for sig in (signal.SIGTERM,signal.SIGHUP):signal.signal(sig,stop)
    reason='stopped'
    try:
        while time.time()<args.deadline and not (folder/'STOP').exists():
            if source_hashes()!=expected:trainer.save('source_changed');return
            if args.worker=='switch' and (folder/'PAUSE_SWITCH').exists():
                trainer.save('paused_for_evaluation')
                while (folder/'PAUSE_SWITCH').exists() and not (folder/'STOP').exists() and time.time()<args.deadline:time.sleep(.5)
                continue
            if time.time()<trainer.retry_not_before:
                time.sleep(min(.5,max(0,trainer.retry_not_before-time.time())));continue
            if not trainer.train_one():
                reason='budget_blocked' if trainer.last_failure else 'training_fault';break
    except KeyboardInterrupt:reason='interrupted'
    finally:
        trainer.save('deadline_reached' if time.time()>=args.deadline else reason)
        # Compatibility/lineage export happens once at clean exit, rather than
        # rewriting full model and optimizer arrays after every training game.
        write(trainer.folder/'checkpoint.json',trainer.learner.snapshot())


def freeze_evaluation(folder,stage):
    from four_tracks import best_training_snapshot
    from engine import Engine
    from rules_catalog import load_catalog
    from experiment_models import public_cards
    destination=Path(folder)/'evaluations'/stage;destination.mkdir(parents=True,exist_ok=False)
    engine=Engine(load_catalog(ROOT/'output/core/executable-graph.jsonld'));cards=public_cards(engine.catalog)
    descriptors=[]
    for track in TRACKS:
        own=Path(folder)/track
        if not (own/'state.json.gz').exists():continue
        snapshot,state=load_worker_checkpoint(own);store=ObjectStore(own/'objects')
        baseline=store.unpack_snapshot(state['baseline_migrated_ref'])
        selected=best_training_snapshot(restore_pilot(track,cards,snapshot))
        target=destination/track;write(target/'checkpoint.json',selected);write(target/'baseline.json',baseline)
        descriptors.append({'track':track,'checkpoint_sha256':digest(selected),'baseline_sha256':digest(baseline),
            'old_terminal_sha256':digest(store.unpack_snapshot(state['baseline_old_ref'])),
            'completed_training_games':state['counts']['completed'],'pending_episodes':len(state['pending_episode_refs'])})
    write(destination/'freeze.json',{'stage':stage,'created_at_unix':time.time(),'candidates':descriptors,
        'baseline':'New-window feature2 migration checkpoint; old terminal recorded separately; no evaluator feedback.'})
    return destination


def evaluate_stage(args):
    from contextlib import contextmanager
    from engine import Engine
    from rules_catalog import load_catalog
    from experiment_models import HeuristicPilot,LocalDecisionModel
    from experiment_core import random_legal_deck
    from four_tracks import pilot_factory,snapshot_deck
    from training_evaluation import evaluate_training
    folder=Path(args.output);engine=Engine(load_catalog(ROOT/'output/core/executable-graph.jsonld'))
    model=LocalDecisionModel(args.model_url,max_calls=100000,max_seconds=max(1,args.deadline-time.time()),
        budget_mode='inference',deadline=args.deadline) if args.model_url else None
    candidates=[]
    def game_factory(track,snapshot):
        factory=pilot_factory(track,snapshot,model)
        def create(c,d,s):
            pilot=factory(c,d,s);reset_game_transients(pilot,track);return pilot
        return create
    for entry in read(folder/'freeze.json')['candidates']:
        track=entry['track'];snapshot=read(folder/track/'checkpoint.json');initial=read(folder/track/'baseline.json')
        candidates.append({'track':track,'checkpoint':snapshot,'initial_checkpoint':initial,
            'deck':snapshot_deck(snapshot),'initial_deck':snapshot_deck(initial),
            'pilot_factory':game_factory(track,snapshot),'initial_factory':game_factory(track,initial)})
    reference=lambda c,d,s:HeuristicPilot(c,d,s)
    ledger=ROOT/'output/experiments/seed-ledger.json'
    def bounded(*a,**kw):
        from experiment_core import run_game
        kw['max_wall_seconds']=min(kw.get('max_wall_seconds',5),max(0.,args.deadline-time.time()))
        return run_game(*a,**kw)
    @contextmanager
    def scope(cid,track,limits):
        with model.budget_scope(folder.name+':'+cid,512,360) if track=='switch' and model else nullcontext():yield
    numeric=[c for c in candidates if c['track']!='switch']
    bank=[random_legal_deck(engine,random.Random(seed_for(args.seed,folder.name,'bank',i))) for i in range(2)]
    initial_factories={c['track']:c['initial_factory'] for c in numeric};names=sorted(initial_factories)
    def historical(c,d,s):return initial_factories[names[s%len(names)]](c,d,s)
    opponents=[{'id':'reference','deck':bank[0],'pilot_factory':reference},
               {'id':'own_phase_baseline_mixture','deck':bank[1],'pilot_factory':historical}]
    evaluate_training(engine,numeric,reference,seed_ledger_path=ledger,output_path=folder/'numerical.json',
        seed_blocks=8,deck_bank=bank,opponents=opponents,max_actions=3000,max_turns=240,
        max_wall_seconds=5,max_cpu_seconds=5,max_cell_wall_seconds=600,max_cell_cpu_seconds=600,runner=bounded)
    main_candidates=[c for c in candidates if c['track']!='neural_control']
    if any(c['track']=='switch' for c in main_candidates):
        evaluate_training(engine,main_candidates,reference,seed_ledger_path=ledger,output_path=folder/'full-matrix.json',
            seed_blocks=2,deck_bank=[bank[0]],opponents=[opponents[0]],max_actions=3000,max_turns=240,
            max_wall_seconds=5,max_cpu_seconds=5,max_cell_wall_seconds=30,
            track_budgets={'switch':{'max_wall_seconds':90,'max_cpu_seconds':30,'max_cell_wall_seconds':360,
                                     'max_cell_cpu_seconds':120,'decision_wall_seconds':90}},cell_context=scope,runner=bounded)
    write(folder/'completion.json',{'status':'finished','at_unix':time.time(),'training_feedback':False,
        'paid_spend_usd':0,'model_usage':model.usage() if model else None})


def launch_frozen_evaluation(folder,name,seed,deadline,model_url=None,environment=None):
    """Prepare an evaluator; a failed launch releases the model pause only.

    No training-process handles are accepted, so this failure path cannot stop
    healthy workers. The supervisor records the error and schedules a retry.
    """
    folder=Path(folder);log=None
    try:
        destination=freeze_evaluation(folder,name)
        log=(destination/'evaluator.log').open('a')
        command=[sys.executable,str(Path(__file__).resolve()),'--evaluate','--output',str(destination),
                 '--seed',str(seed),'--deadline',str(deadline)]
        if model_url:command+=['--model-url',model_url]
        process=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT,env=environment)
        return destination,process,log
    except Exception:
        (folder/'PAUSE_SWITCH').unlink(missing_ok=True)
        if log is not None:log.close()
        raise


def supervise(args):
    from training_campaign import archive_source,_start_model
    folder=Path(args.output);folder.mkdir(parents=True,exist_ok=True)
    if args.deadline<=time.time() or args.deadline>time.time()+8*3600+5:raise ValueError('Window must be within the authorized next eight hours.')
    if (folder/'run.json').exists():
        prior=read(folder/'run.json')
        if prior['deadline_unix']!=args.deadline or prior['seed']!=args.seed:raise ValueError('Window resume changes its deadline or seed.')
        if source_hashes()!=read(folder/'source-manifest.json')['files_sha256']:raise ValueError('Resume requires the archived training source version.')
    else:
        archive_source(folder)
        write(folder/'run.json',{'seed':args.seed,'started_at_unix':time.time(),'deadline_unix':args.deadline,
            'resume_from':str(args.resume_from) if args.resume_from else None,'paid_spend_usd':0,
            'tracks_independent':True,'evaluation_feedback_to_training':False,'history_capacity':32,
            'opponent_mixture':'Fixed cohort uniform/current/own-history only; never reference or cross-track training.'})
    (folder/'STOP').unlink(missing_ok=True);(folder/'PAUSE_SWITCH').unlink(missing_ok=True)
    children=[];logs=[];model=None;model_log=None;awake=None;eval_process=None;active_stage=None;eval_destination=None
    started=read(folder/'run.json')['started_at_unix'];schedule=read(folder/'schedule.json') if (folder/'schedule.json').exists() else {}
    completed=set(schedule.get('completed',[]));attempts=schedule.get('attempts',{});retry_after=0.
    if schedule.get('active_folder') and (Path(schedule['active_folder'])/'completion.json').exists():
        completed.add(schedule['active_stage'])
    restarts=read(folder/'restarts.json') if (folder/'restarts.json').exists() else {}
    old_handlers={}
    def stop(sig,frame):(folder/'STOP').touch();raise_stop()
    def raise_stop():raise KeyboardInterrupt
    for sig in (signal.SIGTERM,signal.SIGHUP):old_handlers[sig]=signal.signal(sig,stop)
    try:
        if Path('/usr/bin/caffeinate').exists():awake=subprocess.Popen(['/usr/bin/caffeinate','-i','-w',str(os.getpid())])
        model_url=None
        if args.model_path:model,model_log,model_url=_start_model(folder,args.model_path)
        env={**os.environ,'OPENBLAS_NUM_THREADS':'1','VECLIB_MAXIMUM_THREADS':'1','OMP_NUM_THREADS':'1'}
        for track in TRACKS:
            if track=='switch' and not model_url:continue
            log=(folder/(track+'-worker.log')).open('a');logs.append(log)
            command=[sys.executable,str(Path(__file__).resolve()),'--worker',track,'--output',str(folder),
                '--seed',str(args.seed),'--deadline',str(args.deadline)]
            if args.resume_from:command+=['--resume-from',str(args.resume_from)]
            if model_url:command+=['--model-url',model_url]
            children.append((track,subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT,env=env)))
        while time.time()<args.deadline and not (folder/'STOP').exists():
            if source_hashes()!=read(folder/'source-manifest.json')['files_sha256']:raise RuntimeError('Source changed during training.')
            if eval_process is not None and eval_process.poll() is not None:
                if eval_process.returncode==0 and (eval_destination/'completion.json').exists():completed.add(active_stage)
                else:retry_after=time.time()+120
                (folder/'PAUSE_SWITCH').unlink(missing_ok=True);eval_process=None
                write(folder/'schedule.json',{'completed':sorted(completed),'attempts':attempts,'evaluation_feedback':False})
            for index,(track,p) in enumerate(children):
                if p.poll() is None or time.time()>=args.deadline or restarts.get(track,0)>=3:continue
                progress=folder/track/'progress.json';status=read(progress).get('status') if progress.exists() else None
                if status in {'budget_blocked','training_fault','faulted','source_changed'}:continue
                log=(folder/(track+'-worker.log')).open('a');logs.append(log)
                command=[sys.executable,str(Path(__file__).resolve()),'--worker',track,'--output',str(folder),
                    '--seed',str(args.seed),'--deadline',str(args.deadline)]
                if args.resume_from:command+=['--resume-from',str(args.resume_from)]
                if model_url:command+=['--model-url',model_url]
                children[index]=(track,subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT,env=env))
                restarts[track]=restarts.get(track,0)+1;write(folder/'restarts.json',restarts)
            stage=evaluation_due(time.time(),started,args.deadline,completed)
            if stage and eval_process is None and time.time()>=retry_after:
                try:
                    (folder/'PAUSE_SWITCH').touch();pause_start=time.time()
                    while time.time()<min(args.deadline,pause_start+1210):
                        switch=folder/'switch/progress.json'
                        switch_child=next((p for t,p in children if t=='switch'),None)
                        if not switch_child or switch_child.poll() is not None or (switch.exists() and read(switch).get('status')=='paused_for_evaluation'):break
                        if (folder/'STOP').exists():raise KeyboardInterrupt
                        time.sleep(.5)
                    if time.time()>=args.deadline:break
                    attempts[stage]=attempts.get(stage,0)+1
                    name=stage if attempts[stage]==1 else stage+f'-retry-{attempts[stage]}'
                    destination,eval_process,log=launch_frozen_evaluation(folder,name,args.seed,args.deadline,model_url,env)
                    logs.append(log)
                    active_stage=stage;eval_destination=destination
                    write(folder/'schedule.json',{'completed':sorted(completed),'active_stage':stage,'active_folder':str(destination),
                        'attempts':attempts,'evaluation_feedback':False})
                except Exception as exc:
                    (folder/'PAUSE_SWITCH').unlink(missing_ok=True);eval_process=None;retry_after=time.time()+120
                    write(folder/'evaluation-launch-error.json',{'stage':stage,'at_unix':time.time(),
                        'error_kind':type(exc).__name__,'message':str(exc)[:4000],'retry_after_unix':retry_after,
                        'training_workers_continue':True,'evaluation_feedback':False})
                    write(folder/'schedule.json',{'completed':sorted(completed),'attempts':attempts,'evaluation_feedback':False})
            write(folder/'status.json',{'phase':'frozen_evaluation' if eval_process else 'training','pid':os.getpid(),
                'worker_pids':{t:p.pid for t,p in children},'worker_exit_codes':{t:p.poll() for t,p in children},
                'model_pid':model.pid if model else None,'deadline_unix':args.deadline,'paid_spend_usd':0})
            time.sleep(2)
    except KeyboardInterrupt:pass
    finally:
        (folder/'STOP').touch();(folder/'PAUSE_SWITCH').unlink(missing_ok=True)
        for _,p in children:
            if p.poll() is None:p.terminate()
        if eval_process is not None and eval_process.poll() is None:eval_process.terminate()
        for _,p in children:
            try:p.wait(timeout=40)
            except subprocess.TimeoutExpired:p.kill();p.wait()
        if eval_process is not None:
            try:eval_process.wait(timeout=10)
            except subprocess.TimeoutExpired:eval_process.kill();eval_process.wait()
        if model is not None:
            model.terminate()
            try:model.wait(timeout=10)
            except subprocess.TimeoutExpired:model.kill();model.wait()
        if model_log:model_log.close()
        for log in logs:log.close()
        if awake is not None:awake.terminate();awake.wait(timeout=5)
        write(folder/'status.json',{'phase':'stopped','pid':os.getpid(),'children_stopped':True,
            'stopped_at_unix':time.time(),'deadline_unix':args.deadline,'paid_spend_usd':0})
        for sig,handler in old_handlers.items():signal.signal(sig,handler)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--deadline',type=float,required=True)
    parser.add_argument('--seed',type=int,default=2026111512);parser.add_argument('--resume-from',type=Path)
    parser.add_argument('--model-path',type=Path);parser.add_argument('--model-url');parser.add_argument('--worker',choices=TRACKS)
    parser.add_argument('--evaluate',action='store_true');args=parser.parse_args()
    if args.worker:worker(args)
    elif args.evaluate:evaluate_stage(args)
    else:supervise(args)


if __name__=='__main__':main()
