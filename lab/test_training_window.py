"""Durable worker invariants using synthetic cards and completed fake games.

The runner deliberately does no inference: these tests exercise persistence,
outcome accounting, and frozen update batches rather than policy strength.
"""
from copy import deepcopy
import gzip
import hashlib
import json
import os
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

from experiment_features import rng_state,restore_rng
from test_experiment_core import fixture
from training_window import (HistoryReservoir,ObjectStore,WindowTrainer,
    digest,evaluation_due,launch_frozen_evaluation,lineage_snapshots,load_worker_checkpoint,read,write)


class FakePilot:
    fail_updates=0

    def __init__(self,cards,deck,seed=0,**kwargs):
        self.deck=list(deck);self.rng=random.Random(seed)
        self.weight=0;self.games=0;self.deck_trial_games=0;self.deck_cycles=0
        self.generation=0;self.active=0;self.population=[{'fitness_games':0}]
        self.batches=[];self.choices=0

    @property
    def policy_id(self):return f'fake:{self.weight}'

    def propose_deck(self):return list(self.deck)

    def update(self,episodes):
        if type(self).fail_updates:
            type(self).fail_updates-=1
            raise RuntimeError('Injected optimizer interruption')
        assert all(e['reward'] in (0,1) for e in episodes)
        self.batches.append([e['marker'] for e in episodes])
        self.weight+=1;self.games+=len(episodes)
        self.deck_trial_games=(self.deck_trial_games+len(episodes))%4
        self.deck_cycles=self.games//4
        self.population[0]['fitness_games']+=len(episodes)

    def snapshot(self):
        return {'kind':'fake','deck':self.deck,'own_deck':self.deck,
            'weight':self.weight,'games':self.games,'deck_trial_games':self.deck_trial_games,
            'deck_cycles':self.deck_cycles,'generation':self.generation,'active':self.active,
            'population':deepcopy(self.population),'batches':deepcopy(self.batches),
            'choices':self.choices,'rng':rng_state(self.rng),'policy_id':self.policy_id,
            'W':[[self.weight,0.0]]}

    @classmethod
    def from_snapshot(cls,cards,snapshot,**kwargs):
        out=cls(cards,snapshot['deck'])
        for key in ('weight','games','deck_trial_games','deck_cycles','generation','active',
                    'population','batches','choices'):
            setattr(out,key,deepcopy(snapshot[key]))
        out.rng=restore_rng(snapshot['rng'])
        return out


class FakeRunner:
    def __init__(self,statuses=None):self.calls=[];self.statuses=list(statuses or [])

    def __call__(self,engine,decks,pilots,seed,**kwargs):
        marker=len(self.calls);pilot=pilots[0]
        self.calls.append({'weight':pilot.weight,'seed':seed,'kwargs':deepcopy(kwargs),
            'deck':list(decks[0]),'opponent':list(decks[1])})
        pilot.choices+=1;pilot.rng.random()
        status=self.statuses.pop(0) if self.statuses else 'completed'
        if isinstance(status,Exception):raise status
        if status!='completed':return {'status':status,'actions':3,'budget':{'stop_reason':'fake_limit'}}
        return {'status':'completed','actions':7,'episodes':[
            {'seat':0,'deck':list(decks[0]),'won':bool(marker%2),'reward':marker%2,
             'marker':marker,'steps':[]}], 'replay_sha256':f'fake-replay-{marker}'}


class RetryableTimeout(Exception):
    retryable=True
    budget_exhausted=True


class FakeVoyager(FakePilot):
    revalidation_calls=0

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);self.imported_markers=[]

    def revalidate_legacy_skills(self,episodes):
        type(self).revalidation_calls+=1
        self.imported_markers=[e['marker'] for e in episodes]
        return {'restored':1,'candidate_outcomes_recredited':0}

    def snapshot(self):
        return {**super().snapshot(),'imported_markers':self.imported_markers,'feature_version':2}

    @classmethod
    def from_snapshot(cls,cards,snapshot,**kwargs):
        result=super().from_snapshot(cards,snapshot,**kwargs)
        result.imported_markers=list(snapshot.get('imported_markers',[]))
        return result


class TransientVoyager(FakeVoyager):
    transients={'pending':None,'last_history_length':None,'last_turn':None,
        'execution_log':[],'execution_policy_id':None,'applicability_log':[],
        'used_contexts':[],'explore_next':False}

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for key,value in self.transients.items():setattr(self,key,deepcopy(value))
        self.skills={'own-verified-skill':{'wins':3}};self.lifetime_skill_usage={'own-verified-skill':7}

    def snapshot(self):
        return {**super().snapshot(),**{k:deepcopy(getattr(self,k)) for k in self.transients},
            'skills':deepcopy(self.skills),'lifetime_skill_usage':deepcopy(self.lifetime_skill_usage)}

    @classmethod
    def from_snapshot(cls,cards,snapshot,**kwargs):
        result=super().from_snapshot(cards,snapshot,**kwargs)
        for key in [*cls.transients,'skills','lifetime_skill_usage']:
            if key in snapshot:setattr(result,key,deepcopy(snapshot[key]))
        return result


class CurrentNeural(FakePilot):
    def snapshot(self):
        return {**super().snapshot(),'feature_version':2,'architecture_version':3}


class ChangedNeural(CurrentNeural):
    @classmethod
    def from_snapshot(cls,cards,snapshot,**kwargs):
        result=super().from_snapshot(cards,snapshot,**kwargs);result.weight+=1
        return result


class TrainingWindowChecks(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name);self.engine,self.decks=fixture()
        self.now=100.;self.deadline=1000.;self.runner=FakeRunner()
        self.policy_classes={t:FakePilot for t in ('neural','neural_control','pps','voyager','switch')}
        FakePilot.fail_updates=0

    def trainer(self,track='neural',runner=None,**kwargs):
        return WindowTrainer(self.engine,track,self.folder,seed=123,deadline=self.deadline,
            policy_classes=self.policy_classes,runner=runner or self.runner,
            clock=lambda:self.now,**kwargs)

    def append_result(self,trainer,marker=91,status='completed'):
        game=trainer.counts['attempted']
        trainer._journal({'kind':'started','game':game})
        post=trainer.learner.snapshot();post['choices']+=1
        episode={'seat':0,'deck':trainer.learner.propose_deck(),'won':True,'reward':1,
            'marker':marker,'steps':[]}
        return trainer._journal({'kind':'result','game':game,'status':status,
            'episode_ref':trainer.store.put(episode) if status=='completed' else None,
            'post_choice_ref':trainer.store.pack_snapshot(post),'trainer_rng':rng_state(trainer.rng),
            'actions':9,'cohorts':deepcopy(trainer.cohorts)})

    def test_neural_four_completed_games_share_frozen_weights_then_one_batch(self):
        trainer=self.trainer()
        for i in range(3):
            self.assertTrue(trainer.train_one())
            self.assertEqual(trainer.learner.weight,0)
            self.assertEqual(trainer.counts['completed'],i+1)
            self.assertEqual(trainer.counts['updates'],0)
        self.assertEqual(len(trainer.pending),3)
        self.assertTrue(trainer.train_one())
        self.assertEqual([c['weight'] for c in self.runner.calls],[0,0,0,0])
        self.assertEqual(trainer.learner.batches,[[0,1,2,3]])
        self.assertEqual(trainer.pending,[])
        self.assertEqual(trainer.counts['updates'],4)
        self.assertEqual(trainer.counts['optimizer_batches'],1)
        self.assertEqual(trainer.learner.choices,4)
        self.assertEqual([c['kwargs']['starting_player'] for c in self.runner.calls],[0,1,0,1])
        self.assertTrue(all(c['kwargs']['learn'] is False for c in self.runner.calls))

    def test_three_pending_games_survive_fresh_trainer_and_finish_same_batch(self):
        trainer=self.trainer()
        for _ in range(3):trainer.train_one()
        trainer.save();refs=list(trainer.pending);before=trainer.learner.snapshot()
        restored=self.trainer()
        self.assertEqual(restored.pending,refs)
        self.assertEqual(restored.learner.snapshot(),before)
        self.assertEqual(restored.starting_role(),1)
        restored.train_one()
        self.assertEqual(restored.learner.batches,[[0,1,2,3]])
        self.assertEqual(restored.counts['completed'],4)
        self.assertEqual(restored.counts['attempted'],4)
        self.assertEqual(restored.counts['wins'],2)

    def test_cross_window_current_neural_preserves_pending_batch_and_frozen_cohort(self):
        policies={**self.policy_classes,'neural':CurrentNeural}
        previous=self.folder/'previous';following=self.folder/'following';old_runner=FakeRunner()
        old=WindowTrainer(self.engine,'neural',previous,77,self.deadline,
            policy_classes=policies,runner=old_runner,clock=lambda:self.now)
        for _ in range(3):old.train_one()
        old.save();old_counts=deepcopy(old.counts);old_cohorts=deepcopy(old.cohorts)
        old_state_bytes=old.state_path.read_bytes();old_journal_bytes=old.journal_path.read_bytes()
        old_rng=rng_state(old.rng);old_weights=old.learner.weight
        expected_seed=old_cohorts['neural:0'][3]['seed']
        new_runner=FakeRunner();new_runner.calls=[{},{},{}]
        new=WindowTrainer(self.engine,'neural',following,99,self.deadline+1000,
            resume_from=previous,policy_classes=policies,runner=new_runner,clock=lambda:self.now)
        self.assertEqual(new.counts,old_counts)
        self.assertEqual(new.learner.weight,old_weights)
        self.assertEqual(new.learner.games,0)
        self.assertEqual([new.store.read(ref)['marker'] for ref in new.pending],[0,1,2])
        self.assertEqual(new.cohorts,old_cohorts)
        self.assertEqual(rng_state(new.rng),old_rng)
        self.assertEqual(old.state_path.read_bytes(),old_state_bytes)
        self.assertEqual(old.journal_path.read_bytes(),old_journal_bytes)
        for rows in new.cohorts.values():
            for row in rows:
                if 'reference' in row:new.store.unpack_snapshot(row['reference'])
        new.save()
        restored=WindowTrainer(self.engine,'neural',following,99,self.deadline+1000,
            policy_classes=policies,runner=new_runner,clock=lambda:self.now)
        self.assertEqual(restored.cohorts,old_cohorts)
        self.assertEqual(len(restored.pending),3)
        self.assertEqual(restored.learner.batches,[])
        self.assertTrue(restored.train_one())
        self.assertEqual(new_runner.calls[-1]['seed'],expected_seed)
        self.assertEqual(new_runner.calls[-1]['kwargs']['starting_player'],1)
        self.assertEqual(new_runner.calls[-1]['weight'],old_weights)
        self.assertEqual(restored.learner.batches,[[0,1,2,3]])
        self.assertEqual(restored.pending,[])
        self.assertEqual(restored.counts['completed'],4)
        self.assertEqual(restored.counts['updates'],4)
        self.assertEqual(restored.counts['optimizer_batches'],1)

    def test_cross_window_import_accounts_saved_orphan_once_before_pending_resume(self):
        policies={**self.policy_classes,'neural':CurrentNeural}
        previous=self.folder/'previous';following=self.folder/'following'
        old=WindowTrainer(self.engine,'neural',previous,77,self.deadline,
            policy_classes=policies,runner=self.runner,clock=lambda:self.now)
        for _ in range(3):old.train_one()
        old._journal({'kind':'started','game':3});old.inflight=3;old.counts['attempted']+=1;old.save()
        old_state_bytes=old.state_path.read_bytes();old_journal_bytes=old.journal_path.read_bytes()
        new=WindowTrainer(self.engine,'neural',following,99,self.deadline+1000,
            resume_from=previous,policy_classes=policies,runner=self.runner,clock=lambda:self.now)
        self.assertEqual(new.counts['attempted'],4)
        self.assertEqual(new.counts['completed'],3)
        self.assertEqual(new.counts['unresolved'],1)
        self.assertEqual(new.counts['updates'],0)
        self.assertEqual(new.old_counts,new.counts)
        self.assertEqual([new.store.read(ref)['marker'] for ref in new.pending],[0,1,2])
        self.assertIsNone(new.inflight)
        self.assertEqual(old.state_path.read_bytes(),old_state_bytes)
        self.assertEqual(old.journal_path.read_bytes(),old_journal_bytes)
        restored=WindowTrainer(self.engine,'neural',following,99,self.deadline+1000,
            policy_classes=policies,runner=self.runner,clock=lambda:self.now)
        self.assertEqual(restored.counts,new.counts)

    def test_cross_window_recovers_terminal_journal_tail_and_batch_once_readonly(self):
        policies={**self.policy_classes,'neural':CurrentNeural}
        previous=self.folder/'previous';following=self.folder/'following'
        old=WindowTrainer(self.engine,'neural',previous,77,self.deadline,
            policy_classes=policies,runner=self.runner,clock=lambda:self.now)
        for _ in range(3):old.train_one()
        old.save();self.append_result(old,marker=3)
        old_state_bytes=old.state_path.read_bytes();old_journal_bytes=old.journal_path.read_bytes()
        new=WindowTrainer(self.engine,'neural',following,99,self.deadline+1000,
            resume_from=previous,policy_classes=policies,runner=self.runner,clock=lambda:self.now)
        self.assertEqual(new.counts['completed'],4)
        self.assertEqual(new.counts['attempted'],4)
        self.assertEqual(new.counts['updates'],4)
        self.assertEqual(new.counts['optimizer_batches'],1)
        self.assertEqual(new.learner.batches,[[0,1,2,3]])
        self.assertEqual(new.pending,[])
        self.assertEqual(new.old_counts,new.counts)
        self.assertEqual(old.state_path.read_bytes(),old_state_bytes)
        self.assertEqual(old.journal_path.read_bytes(),old_journal_bytes)
        restored=WindowTrainer(self.engine,'neural',following,99,self.deadline+1000,
            policy_classes=policies,runner=self.runner,clock=lambda:self.now)
        self.assertEqual(restored.counts,new.counts)
        self.assertEqual(restored.learner.batches,[[0,1,2,3]])

    def test_cross_window_rejects_pending_batch_if_restored_policy_weights_change(self):
        policies={**self.policy_classes,'neural':CurrentNeural}
        previous=self.folder/'previous';following=self.folder/'following'
        old=WindowTrainer(self.engine,'neural',previous,77,self.deadline,
            policy_classes=policies,runner=self.runner,clock=lambda:self.now)
        old.train_one();old.save()
        state_bytes=old.state_path.read_bytes();journal_bytes=old.journal_path.read_bytes()
        with self.assertRaisesRegex(ValueError,'Pending PPO batch.*incompatible'):
            WindowTrainer(self.engine,'neural',following,99,self.deadline+1000,
                resume_from=previous,policy_classes={**policies,'neural':ChangedNeural},
                runner=self.runner,clock=lambda:self.now)
        self.assertEqual(old.state_path.read_bytes(),state_bytes)
        self.assertEqual(old.journal_path.read_bytes(),journal_bytes)
        self.assertEqual(len(read(old.state_path)['pending_episode_refs']),1)

    def test_cross_window_control_continues_own_model_counts_and_both_rngs(self):
        previous=self.folder/'previous';following=self.folder/'following'
        main=WindowTrainer(self.engine,'neural',previous,77,self.deadline,
            policy_classes=self.policy_classes,runner=self.runner,clock=lambda:self.now)
        control=WindowTrainer(self.engine,'neural_control',previous,77,self.deadline,
            policy_classes=self.policy_classes,runner=self.runner,clock=lambda:self.now)
        main.learner.weight=99;main.learner.games=90
        main.counts.update(completed=90,attempted=90,updates=90);main.save()
        control.learner.weight=7;control.learner.games=12
        control.learner.deck_trial_games=2;control.learner.deck_cycles=3
        control.counts.update(completed=12,attempted=12,updates=12,wins=5)
        control.rng.random();control.learner.rng.random();control._cohort();control.save()
        counts=deepcopy(control.counts);trainer_rng=rng_state(control.rng)
        pilot_rng=rng_state(control.learner.rng);cohorts=deepcopy(control.cohorts)
        new=WindowTrainer(self.engine,'neural_control',following,99,self.deadline+1000,
            resume_from=previous,policy_classes=self.policy_classes,runner=self.runner,clock=lambda:self.now)
        self.assertEqual(new.learner.weight,7)
        self.assertEqual(new.learner.games,12)
        self.assertEqual(new.counts,counts)
        self.assertEqual(rng_state(new.rng),trainer_rng)
        self.assertEqual(rng_state(new.learner.rng),pilot_rng)
        self.assertEqual(new.cohorts,cohorts)
        self.assertEqual(new.migration_evidence['source_track'],'neural_control')
        restored=WindowTrainer(self.engine,'neural_control',following,99,self.deadline+1000,
            policy_classes=self.policy_classes,runner=self.runner,clock=lambda:self.now)
        self.assertEqual(restored.learner.weight,7)
        self.assertEqual(restored.counts,counts)
        self.assertEqual(rng_state(restored.rng),trainer_rng)
        self.assertEqual(rng_state(restored.learner.rng),pilot_rng)

    def test_legacy_neural_control_updates_each_completed_game(self):
        trainer=self.trainer('neural_control')
        for _ in range(3):trainer.train_one()
        self.assertEqual([c['weight'] for c in self.runner.calls],[0,1,2])
        self.assertEqual(trainer.learner.batches,[[0],[1],[2]])
        self.assertEqual(trainer.pending,[])
        self.assertEqual(trainer.counts['updates'],3)
        self.assertEqual(trainer.counts['optimizer_batches'],0)

    def test_unresolved_and_error_games_never_enter_completed_update_batch(self):
        runner=FakeRunner(['completed','unresolved','error','completed','completed','completed'])
        trainer=self.trainer(runner=runner)
        for _ in range(6):trainer.train_one()
        self.assertEqual(trainer.learner.batches,[[0,3,4,5]])
        self.assertEqual(trainer.counts['completed'],4)
        self.assertEqual(trainer.counts['unresolved'],1)
        self.assertEqual(trainer.counts['errors'],1)
        self.assertEqual(trainer.counts['attempted'],6)

    def test_completed_unsaved_journal_tail_recovers_exactly_once(self):
        trainer=self.trainer();saved_offset=trainer.journal_offset
        self.append_result(trainer)
        restored=self.trainer()
        self.assertGreater(restored.journal_offset,saved_offset)
        self.assertEqual(restored.counts['completed'],1)
        self.assertEqual(restored.counts['attempted'],1)
        self.assertEqual(restored.counts['wins'],1)
        self.assertEqual(restored.counts['actions'],9)
        self.assertEqual(restored.learner.choices,1)
        self.assertEqual(len(restored.pending),1)
        restored.recover();again=self.trainer()
        self.assertEqual(again.counts,restored.counts)
        self.assertEqual(again.pending,restored.pending)
        self.assertEqual(again.journal_seq,2)

    def test_orphan_started_game_is_one_unresolved_outcome_after_restart(self):
        trainer=self.trainer();trainer._journal({'kind':'started','game':0})
        restored=self.trainer()
        self.assertEqual(restored.counts['attempted'],1)
        self.assertEqual(restored.counts['unresolved'],1)
        self.assertEqual(restored.counts['completed'],0)
        self.assertEqual(restored.pending,[])
        self.assertIsNone(restored.inflight)
        self.assertEqual(restored.journal_seq,2)
        self.assertEqual(self.trainer().counts,restored.counts)

    def test_partial_last_journal_write_is_preserved_then_truncated(self):
        trainer=self.trainer();self.append_result(trainer)
        good_size=trainer.journal_path.stat().st_size
        with trainer.journal_path.open('ab') as stream:stream.write(b'{"kind":"star')
        restored=self.trainer()
        self.assertEqual(restored.counts['completed'],1)
        self.assertEqual(restored.journal_path.stat().st_size,good_size)
        fragments=list(restored.folder.glob('orphaned-journal-tail-*.bin'))
        self.assertEqual(len(fragments),1)
        self.assertEqual(fragments[0].read_bytes(),b'{"kind":"star')

    def test_corrupt_complete_journal_record_is_not_silently_ignored(self):
        trainer=self.trainer()
        with trainer.journal_path.open('ab') as stream:stream.write(b'{"broken":\n')
        with self.assertRaises(json.JSONDecodeError):self.trainer()

    def test_update_interruption_keeps_durable_result_for_single_recovery(self):
        trainer=self.trainer()
        for _ in range(3):trainer.train_one()
        FakePilot.fail_updates=1
        with self.assertRaisesRegex(RuntimeError,'optimizer interruption'):trainer.train_one()
        self.assertEqual(trainer.counts['completed'],3)
        self.assertEqual(trainer.learner.weight,0)
        restored=self.trainer()
        self.assertEqual(restored.counts['completed'],4)
        self.assertEqual(restored.counts['attempted'],4)
        self.assertEqual(restored.counts['optimizer_batches'],1)
        self.assertEqual(restored.learner.batches,[[0,1,2,3]])
        self.assertEqual(self.trainer().learner.batches,[[0,1,2,3]])

    def test_deadline_prevents_start_and_caps_remaining_runner_wall_time(self):
        trainer=self.trainer();self.now=self.deadline
        self.assertFalse(trainer.train_one())
        self.assertEqual(trainer.counts['attempted'],0)
        self.assertEqual(self.runner.calls,[])
        self.now=self.deadline-.25
        self.assertTrue(trainer.train_one())
        self.assertEqual(self.runner.calls[0]['kwargs']['max_wall_seconds'],.25)
        self.assertLessEqual(self.runner.calls[0]['kwargs']['max_wall_seconds'],self.deadline-self.now)

    def test_retryable_model_timeout_is_unresolved_and_backs_off_without_spin_games(self):
        runner=FakeRunner([RetryableTimeout('temporary timeout')]);trainer=self.trainer('switch',runner)
        self.assertTrue(trainer.train_one())
        self.assertEqual(trainer.counts['unresolved'],1)
        self.assertEqual(trainer.counts['errors'],0)
        self.assertEqual(trainer.learner.batches,[])
        self.assertGreater(trainer.retry_not_before,self.now)
        self.assertTrue(trainer.train_one())
        self.assertEqual(len(runner.calls),1)
        restored=self.trainer('switch',runner)
        self.assertEqual(restored.retry_not_before,trainer.retry_not_before)
        self.assertEqual(restored.counts['attempted'],1)
        self.now=restored.retry_not_before;restored.train_one()
        self.assertEqual(restored.counts['completed'],1)
        self.assertEqual(restored.retry_streak,0)

    def test_switch_training_bounds_allow_request_timeout_and_clamp_to_deadline(self):
        self.deadline=10000.;trainer=self.trainer('switch')
        trainer.train_one()
        bounds=self.runner.calls[0]['kwargs']
        self.assertEqual(bounds['decision_wall_seconds'],95)
        self.assertEqual(bounds['max_wall_seconds'],1200)
        self.assertEqual(bounds['max_cpu_seconds'],60)
        self.now=self.deadline-.125;trainer.train_one()
        bounds=self.runner.calls[1]['kwargs']
        self.assertEqual(bounds['max_wall_seconds'],.125)
        self.assertEqual(bounds['decision_wall_seconds'],95)
        self.now=self.deadline
        self.assertFalse(trainer.train_one())
        self.assertEqual(len(self.runner.calls),2)

    def test_resume_rejects_catalog_deadline_or_seed_mismatch(self):
        trainer=self.trainer()
        self.deadline+=1
        with self.assertRaisesRegex(ValueError,'mismatch'):self.trainer()
        self.deadline-=1
        self.engine.catalog['catalog_sha256']='other-catalog'
        with self.assertRaisesRegex(ValueError,'mismatch'):self.trainer()
        self.assertEqual(read(trainer.state_path)['catalog_sha256'],'experiment-fixture')

    def test_real_program_workers_migrate_legacy_features_preserving_programs_and_lifetime_counts(self):
        from experiment_programs import PPSPilot,VoyagerPilot
        for track,cls in [('pps',PPSPilot),('voyager',VoyagerPilot)]:
            with self.subTest(track=track):
                old=self.folder/('earlier-'+track);source=old/track
                pilot=cls(self.engine.cards,self.decks[0],seed=19,population_size=2,feature_version=1)
                for row in pilot.population:
                    row.update(games=7,wins=3,fitness_games=2,fitness_wins=1,
                        last_fitness_games=4,last_fitness_wins=2)
                    row['program']={'op':'sum','terms':[{'op':'linear','feature':43,'weight':.5}]}
                pilot.updates=14;snapshot=pilot.snapshot()
                counts={'attempted':14,'completed':14,'wins':6,'unresolved':0,'errors':0,
                    'actions':50,'updates':14,'optimizer_batches':0}
                write(source/'training-state.json',{'learner':snapshot,'history':[],
                    'counts':counts,'rng':rng_state(random.Random(9))})
                write(source/'initial-checkpoint.json',snapshot)
                policies={**self.policy_classes,track:cls}
                trainer=WindowTrainer(self.engine,track,self.folder,seed=123,deadline=self.deadline,
                    resume_from=old,policy_classes=policies,runner=self.runner,clock=lambda:self.now)
                migrated=trainer.learner.snapshot()
                self.assertEqual(migrated['feature_version'],2)
                self.assertTrue(migrated['feature_migration']['programs_preserved'])
                self.assertTrue(migrated['feature_migration']['cohort_fitness_reset'])
                self.assertEqual([r['program'] for r in migrated['population']],
                    [r['program'] for r in snapshot['population']])
                self.assertEqual([(r['games'],r['wins']) for r in migrated['population']],[(7,3),(7,3)])
                self.assertTrue(all(r['fitness_games']==0 and r['last_fitness_games']==0
                    for r in migrated['population']))
                self.assertEqual(trainer.counts,counts)
                self.assertEqual(trainer.learner.updates,14)
                self.assertEqual(trainer.store.unpack_snapshot(trainer.baseline_old_ref)['feature_version'],1)
                self.assertEqual(trainer.store.unpack_snapshot(trainer.baseline_migrated_ref)['feature_version'],2)
                self.assertEqual(self.runner.calls,[])

    def test_voyager_imports_bounded_own_traces_before_migration_baseline_without_double_credit(self):
        old=self.folder/'earlier-voyager';source=old/'voyager'
        pilot=FakeVoyager(self.engine.cards,self.decks[0]);pilot.games=40
        counts={'attempted':40,'completed':40,'wins':20,'unresolved':0,'errors':0,
            'actions':80,'updates':40,'optimizer_batches':0}
        write(source/'training-state.json',{'learner':pilot.snapshot(),'history':[],
            'counts':counts,'rng':rng_state(random.Random(9))})
        winning=[{'seat':0,'deck':self.decks[0],'reward':1,'won':True,'marker':f'w{i}','steps':[]} for i in range(20)]
        recent=[{'seat':0,'deck':self.decks[0],'reward':0,'won':False,'marker':f'r{i}','steps':[]} for i in range(12)]
        write(source/'winning-episodes.json.gz',winning,True)
        write(source/'recent-episodes.json.gz',recent,True)
        write(old/'evaluations'/'report.json',{'private_marker':'FORBIDDEN_EVALUATION'})
        write(old/'evaluations'/'winning-episodes.json.gz',[{'marker':'FORBIDDEN_EVALUATION'}],True)
        policies={**self.policy_classes,'voyager':FakeVoyager};FakeVoyager.revalidation_calls=0
        def own_read(path):
            self.assertNotIn('evaluations',Path(path).parts)
            return read(path)
        with patch('training_window.read',side_effect=own_read):
            trainer=WindowTrainer(self.engine,'voyager',self.folder,123,self.deadline,
                resume_from=old,policy_classes=policies,runner=self.runner,clock=lambda:self.now)
        self.assertEqual(FakeVoyager.revalidation_calls,1)
        self.assertEqual(set(trainer.learner.imported_markers),{f'w{i}' for i in range(4,20)})
        self.assertEqual(len(trainer.winning),16);self.assertEqual(len(trainer.recent),8)
        self.assertEqual([trainer.store.read(ref)['marker'] for ref in trainer.winning],
            [f'w{i}' for i in range(4,20)])
        self.assertEqual([trainer.store.read(ref)['marker'] for ref in trainer.recent],
            [f'r{i}' for i in range(4,12)])
        baseline=trainer.store.unpack_snapshot(trainer.baseline_migrated_ref)
        self.assertEqual(baseline['imported_markers'],trainer.learner.imported_markers)
        self.assertEqual(trainer.counts,counts)
        self.assertEqual(trainer.learner.games,40)
        self.assertEqual(trainer.learner.batches,[])
        restored=WindowTrainer(self.engine,'voyager',self.folder,123,self.deadline,
            policy_classes=policies,runner=self.runner,clock=lambda:self.now)
        self.assertEqual(FakeVoyager.revalidation_calls,1)
        self.assertEqual(restored.counts,counts)
        self.assertEqual(restored.learner.imported_markers,trainer.learner.imported_markers)
        self.assertEqual(self.runner.calls,[])

    def test_unresolved_voyager_game_cannot_carry_transients_into_seat_one_next_game(self):
        calls=[];rng_before=[]
        def runner(engine,decks,pilots,seed,**kwargs):
            self.assertEqual(kwargs['starting_player'],1)
            for pilot in pilots:
                self.assertIsInstance(pilot,TransientVoyager)
                for key,value in pilot.transients.items():self.assertEqual(getattr(pilot,key),value)
                self.assertEqual(pilot.skills,{'own-verified-skill':{'wins':3}})
                self.assertEqual(pilot.lifetime_skill_usage,{'own-verified-skill':7})
            self.assertEqual(rng_state(pilots[0].rng),rng_before[0])
            # Seat one may first act after an opponent action; history length
            # zero must not be required to clear an interrupted prior game.
            first_view={'seat':1,'history':[{'seat':0,'action':{'kind':'end'},'public_events':[]}]}
            self.assertEqual(len(first_view['history']),1)
            calls.append(first_view)
            if len(calls)==1:
                for pilot in pilots:
                    pilot.pending={'id':'stale'};pilot.last_history_length=99;pilot.last_turn=98
                    pilot.execution_log=[{'stale':True}];pilot.execution_policy_id='old-policy'
                    pilot.applicability_log=['stale'];pilot.used_contexts=['stale'];pilot.explore_next=True
                return {'status':'unresolved','actions':2}
            return {'status':'completed','actions':4,'episodes':[
                {'seat':0,'deck':list(decks[0]),'reward':1,'won':True,'marker':2,'steps':[]}]}
        policies={**self.policy_classes,'voyager':TransientVoyager}
        trainer=WindowTrainer(self.engine,'voyager',self.folder,123,self.deadline,
            policy_classes=policies,runner=runner,clock=lambda:self.now)
        trainer.learner.population[0]['fitness_games']=1
        rng_before.append(rng_state(trainer.learner.rng))
        self.assertTrue(trainer.train_one())
        self.assertEqual(trainer.counts['unresolved'],1)
        self.assertEqual(trainer.learner.execution_log,[{'stale':True}])
        # Force the next frozen opponent to carry the same interrupted-game
        # payload, so both learner and restored-opponent reset paths are tested.
        dirty=trainer.store.pack_snapshot(trainer.learner.snapshot())
        trainer.cohorts['voyager:0'][1]['reference']=dirty
        self.assertTrue(trainer.train_one())
        self.assertEqual(len(calls),2)
        self.assertEqual(trainer.counts['completed'],1)
        self.assertEqual(trainer.counts['updates'],1)
        self.assertEqual(trainer.learner.batches,[[2]])
        self.assertEqual(trainer.learner.lifetime_skill_usage,{'own-verified-skill':7})


class TrainingStorageChecks(unittest.TestCase):
    def test_failed_evaluation_freeze_releases_switch_pause_and_starts_no_child(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);pause=folder/'PAUSE_SWITCH';pause.touch()
            with patch('training_window.freeze_evaluation',side_effect=OSError('snapshot disk failure')):
                with patch('training_window.subprocess.Popen') as popen:
                    with self.assertRaisesRegex(OSError,'snapshot disk failure'):
                        launch_frozen_evaluation(folder,'periodic',123,10000.)
            self.assertFalse(pause.exists());popen.assert_not_called()

    def test_failed_evaluator_spawn_closes_log_and_releases_switch_pause(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);pause=folder/'PAUSE_SWITCH';pause.touch()
            destination=folder/'frozen-periodic';destination.mkdir();logs=[]
            def failed_spawn(command,**kwargs):
                logs.append(kwargs['stdout'])
                self.assertFalse(kwargs['stdout'].closed)
                raise OSError('subprocess launch failure')
            with patch('training_window.freeze_evaluation',return_value=destination):
                with patch('training_window.subprocess.Popen',side_effect=failed_spawn):
                    with self.assertRaisesRegex(OSError,'subprocess launch failure'):
                        launch_frozen_evaluation(folder,'periodic',123,10000.)
            self.assertFalse(pause.exists())
            self.assertEqual(len(logs),1);self.assertTrue(logs[0].closed)

    def test_interrupted_object_write_never_exposes_partial_final_object(self):
        with tempfile.TemporaryDirectory() as folder:
            store=ObjectStore(folder);value={'W':[[1.,2.,3.]],'games':4}
            final=Path(folder)/(digest(value)+'.json.gz')
            with patch('training_window.os.fsync',side_effect=OSError('interrupted flush')):
                with self.assertRaisesRegex(OSError,'interrupted flush'):store.put(value)
            self.assertFalse(final.exists())
            self.assertEqual(list(Path(folder).iterdir()),[])
            replace=os.replace;observed=[]
            def checked_replace(source,destination):
                self.assertFalse(final.exists())
                self.assertEqual(json.loads(gzip.decompress(Path(source).read_bytes())),value)
                observed.append((source,destination))
                return replace(source,destination)
            with patch('training_window.os.replace',side_effect=checked_replace):ref=store.put(value)
            self.assertEqual(len(observed),1)
            self.assertEqual(store.read(ref),value)
            self.assertEqual({p.name for p in Path(folder).iterdir()},{final.name})

    def test_reusing_corrupt_object_quarantines_then_repairs_same_reference(self):
        with tempfile.TemporaryDirectory() as folder:
            store=ObjectStore(folder);value={'games':17,'W':[[1,2]]}
            ref=store.put(value);path=Path(folder)/(ref+'.json.gz')
            path.write_bytes(b'interrupted gzip payload')
            self.assertEqual(store.put(value),ref)
            self.assertEqual(store.read(ref),value)
            quarantined=list((Path(folder)/'quarantine').glob('*.bad'))
            self.assertEqual(len(quarantined),1)
            self.assertEqual(quarantined[0].read_bytes(),b'interrupted gzip payload')

    def test_checkpoint_freeze_retries_new_state_after_old_object_collected(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);store=ObjectStore(folder/'objects')
            snapshot={'games':9,'W':[[3]]};ref=store.pack_snapshot(snapshot)
            state_path=folder/'state.json.gz'
            old={'learner_ref':'0'*64,'completed':8};fresh={'learner_ref':ref,'completed':9}
            calls=[]
            def racing_read(path):
                if Path(path)==state_path:
                    calls.append(path)
                    return old if len(calls)==1 else fresh
                return read(path)
            with patch('training_window.read',side_effect=racing_read):
                frozen,state=load_worker_checkpoint(folder)
            self.assertEqual(frozen,snapshot);self.assertEqual(state,fresh)
            self.assertEqual(len(calls),3)

    def test_checkpoint_missing_object_with_unchanged_state_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);write(folder/'state.json.gz',{'learner_ref':'0'*64},True)
            with self.assertRaises(FileNotFoundError):load_worker_checkpoint(folder)

    def test_lineage_uses_only_own_checkpoints_and_is_chronological_deterministic_bounded(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);runs=[]
            for i in range(5):
                origin=folder/f'r{i+1}';runs.append(origin)
                write(origin/'run.json',{'resume_from':str(runs[i-1]) if i else None})
                write(origin/'voyager'/'initial-checkpoint.json',{'games':i*100,'marker':f'r{i+1}-initial'})
                write(origin/'voyager'/'checkpoint.json',{'games':i*100+90,'marker':f'r{i+1}-terminal'})
                (origin/'voyager'/'evaluation-checkpoint.json').write_text('{not training data')
                (origin/'voyager'/'report.json').write_text('{not training data')
                write(origin/'pps'/'checkpoint.json',{'games':999999,'marker':'different track'})
            accessed=[]
            def guarded_read(path):
                path=Path(path);accessed.append(path)
                self.assertNotIn(path.name,{'evaluation-checkpoint.json','report.json'})
                self.assertFalse(path.parent.name=='pps')
                return read(path)
            with patch('training_window.read',side_effect=guarded_read):
                first_three=lineage_snapshots(runs[2],'voyager')
                bounded=lineage_snapshots(runs[4],'voyager')
                repeated=lineage_snapshots(runs[4],'voyager')
            self.assertEqual([r['snapshot']['marker'] for r in first_three],
                [f'r{i}-{kind}' for i in (1,2,3) for kind in ('initial','terminal')])
            self.assertEqual(len(bounded),8)
            self.assertEqual(bounded,repeated)
            ages=[row['completed'] for row in bounded]
            self.assertEqual(ages,sorted(ages));self.assertEqual(ages[0],0);self.assertEqual(ages[-1],490)
            for row in bounded:
                path=Path(row['source_path'])
                self.assertEqual(row['source_sha256'],hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertTrue(accessed)
            with self.assertRaises(ValueError):lineage_snapshots(runs[4],'voyager',limit=1)

    def test_content_addressed_heavy_weights_are_shared_and_checked(self):
        with tempfile.TemporaryDirectory() as folder:
            store=ObjectStore(folder);first={'W':[[1.,2.]],'adam_m':{'w':[0.,0.]},'games':1}
            a=store.pack_snapshot(first);b=store.pack_snapshot({**first,'games':2})
            self.assertNotEqual(a,b)
            self.assertEqual(store.read(a)['heavy_ref'],store.read(b)['heavy_ref'])
            self.assertEqual(len(list(Path(folder).glob('*.json.gz'))),3)
            self.assertEqual(store.unpack_snapshot(a),first)
            self.assertEqual(store.pack_snapshot(first),a)
            store.collect({b})
            self.assertEqual(len(list(Path(folder).glob('*.json.gz'))),2)
            self.assertEqual(store.unpack_snapshot(b)['games'],2)
            path=Path(folder)/(b+'.json.gz');path.write_bytes(gzip.compress(b'{}'))
            with self.assertRaisesRegex(ValueError,'checksum'):store.read(b)
            with self.assertRaisesRegex(ValueError,'reference'):store.read('../private')

    def test_history_retains_oldest_latest_and_temporal_spread_beyond_sixteen(self):
        history=HistoryReservoir(32)
        for completed in range(1025):
            history.add(f'snapshot-{completed}',completed,f'policy-{completed}')
        ages=[row['completed'] for row in history.entries]
        self.assertEqual(len(ages),32)
        self.assertEqual(ages[0],0);self.assertEqual(ages[-1],1024)
        self.assertEqual(ages,sorted(set(ages)))
        self.assertTrue(any(200<=age<=350 for age in ages))
        self.assertTrue(any(450<=age<=600 for age in ages))
        self.assertTrue(any(700<=age<=850 for age in ages))
        restored=HistoryReservoir(32,history.entries)
        self.assertEqual(restored.entries,history.entries)
        restored.entries[0]['completed']=-1
        self.assertEqual(history.entries[0]['completed'],0)

    def test_history_deduplicates_reference_and_reports_eviction(self):
        history=HistoryReservoir(3)
        for i in (0,5,10):history.add(str(i),i)
        self.assertEqual(history.add('10',10),set())
        self.assertEqual(len(history.entries),3)
        before={row['reference'] for row in history.entries}
        evicted=history.add('20',20)
        after={row['reference'] for row in history.entries}
        self.assertEqual(evicted,before-after)
        self.assertEqual({history.entries[0]['completed'],history.entries[-1]['completed']},{0,20})
        with self.assertRaises(ValueError):HistoryReservoir(1)

    def test_evaluation_schedule_is_wall_clock_based_and_does_not_wait_for_switch(self):
        started=100.;deadline=started+8*3600
        self.assertIsNone(evaluation_due(started+7199,started,deadline,[]))
        self.assertEqual(evaluation_due(started+7200,started,deadline,[]),'periodic')
        self.assertIsNone(evaluation_due(started+7201,started,deadline,['periodic']))
        self.assertEqual(evaluation_due(deadline-5400,started,deadline,[]),'final')
        self.assertEqual(evaluation_due(deadline-5400,started,deadline,['periodic']),'final')
        self.assertIsNone(evaluation_due(deadline,started,deadline,[]))
        self.assertIsNone(evaluation_due(deadline-1,started,deadline,['periodic','final']))


if __name__=='__main__':unittest.main()
