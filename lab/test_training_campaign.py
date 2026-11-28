"""No-feedback checkpointing and actual terminal-outcome training checks."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import time
import unittest
import gzip
from unittest.mock import patch,MagicMock

from engine import Engine
from rules_catalog import load_catalog
from experiment_core import make_view
from training_campaign import TrackTrainer,source_hashes,deadline_runner,supervise,CLASSES,ROOT,write
from experiment_models import public_cards
from experiment_features import random_legal_deck
import random


class CampaignChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.engine=Engine(load_catalog(ROOT/'output/core/executable-graph.jsonld'))

    def result(self,trainer,status='completed'):
        s=self.engine.new_game([trainer.learner.own_deck]*2,151)
        view=make_view(self.engine,s,0)
        episode={'seat':0,'deck':trainer.learner.own_deck,'reward':1 if status=='completed' else None,
                 'won':True if status=='completed' else None,'steps':[{'view':view,'action_index':0}]}
        return {'status':status,'episodes':[episode,{}],'actions':1,'turns':1,'seed':151,
                'action_trace':[],'replay_sha256':'test','faults':{'engine_errors':0},'error':None,
                'budget':{'wall_seconds':.1,'cpu_seconds':.1,'stop_reason':None}}

    def test_unresolved_training_has_no_learner_update_or_fitness(self):
        with tempfile.TemporaryDirectory() as folder:
            trainer=TrackTrainer(self.engine,'neural',folder,17,warmup_games=1)
            before=deepcopy(trainer.learner.snapshot())
            with patch('training_campaign.run_game',return_value=self.result(trainer,'unresolved')):
                trainer.train_one(time.time()+10)
            self.assertEqual(trainer.learner.snapshot(),before)
            self.assertEqual(trainer.counts['updates'],0)
            self.assertFalse((Path(folder)/'neural/evaluation-checkpoint.json').exists())

    def test_completed_game_updates_and_frozen_checkpoint_never_tracks_later_weights(self):
        with tempfile.TemporaryDirectory() as folder:
            trainer=TrackTrainer(self.engine,'neural',folder,17,warmup_games=1)
            with patch('training_campaign.run_game',side_effect=lambda *a,**k:self.result(trainer)):
                trainer.train_one(time.time()+10)
                frozen=(Path(folder)/'neural/evaluation-checkpoint.json').read_bytes()
                trainer.train_one(time.time()+10)
            self.assertEqual(trainer.counts['updates'],2)
            self.assertEqual((Path(folder)/'neural/evaluation-checkpoint.json').read_bytes(),frozen)
            self.assertTrue((Path(folder)/'neural/evaluation-winning-episodes.json.gz').exists())

    def test_resume_preserves_rng_weights_history_and_outcome_counters(self):
        with tempfile.TemporaryDirectory() as folder:
            trainer=TrackTrainer(self.engine,'neural',folder,17,warmup_games=5)
            with patch('training_campaign.run_game',return_value=self.result(trainer)):
                trainer.train_one(time.time()+10)
            trainer.save();snapshot=trainer.learner.snapshot();state=trainer.rng.getstate()
            restored=TrackTrainer(self.engine,'neural',folder,17,warmup_games=5)
            self.assertEqual(restored.learner.snapshot(),snapshot)
            self.assertEqual(restored.rng.getstate(),state)
            self.assertEqual(restored.counts,trainer.counts)
            self.assertEqual(restored.history,trainer.history)

    def test_training_sources_do_not_open_evaluation_artifacts(self):
        import inspect
        source=inspect.getsource(TrackTrainer)
        self.assertNotIn('training-evaluation.json',source)
        self.assertNotIn('interaction-audit.json',source)
        self.assertIn('training_campaign.py',source_hashes())

    def test_evaluation_and_ablation_match_cannot_exceed_authorized_deadline(self):
        with patch('training_campaign.time.time',return_value=100):
            with patch('training_campaign.run_game',return_value={}) as run:
                deadline_runner(102)(None,[],[],1,max_wall_seconds=120)
                self.assertEqual(run.call_args.kwargs['max_wall_seconds'],2)
                deadline_runner(99)(None,[],[],1,max_wall_seconds=120)
                self.assertEqual(run.call_args.kwargs['max_wall_seconds'],0)

    def test_versioned_resume_preserves_evidence_and_waits_for_new_trials(self):
        with tempfile.TemporaryDirectory() as temporary:
            previous=Path(temporary)/'previous';previous.mkdir();deadline=time.time()+3600
            write(previous/'run.json',{'seed':17,'deadline_unix':deadline})
            write(previous/'status.json',{'children_stopped':True})
            write(previous/'source-manifest.json',{'files_sha256':{}})
            cards=public_cards(self.engine.catalog);deck=random_legal_deck(cards,random.Random(14))
            snapshots={}
            for track,kind in CLASSES.items():
                target=previous/track;target.mkdir();learner=kind(cards,deck,seed=4);snapshot=learner.snapshot()
                snapshots[track]=snapshot
                counts={'attempted':7,'completed':7,'wins':3,'unresolved':0,'errors':0,'actions':100,'updates':7}
                write(target/'training-state.json',{'catalog_sha256':self.engine.catalog['catalog_sha256'],
                      'seed':17,'learner':snapshot,'history':[snapshot],'counts':counts,
                      'rng':json.loads(json.dumps(random.Random(3).getstate()))})
                for name in ['winning-episodes.json.gz','recent-episodes.json.gz']:
                    (target/name).write_bytes(gzip.compress(b'[{"preserved":true}]'))
            output=Path(temporary)/'continued'
            child=MagicMock();child.pid=999;child.wait.return_value=0
            with patch('training_campaign.subprocess.Popen',return_value=child):
                with patch('training_campaign._start_model',side_effect=RuntimeError('test boundary')):
                    with self.assertRaisesRegex(RuntimeError,'test boundary'):
                        supervise(output,17,deadline,Path('/unused/local-model'),128,previous)
            run=json.loads((output/'run.json').read_text())
            self.assertEqual(run['deadline_unix'],deadline)
            self.assertEqual(run['warmup_completed_targets'],{'pps':135,'voyager':135,'neural':135,'switch':9})
            for track in CLASSES:
                state=json.loads((output/track/'training-state.json').read_text())
                self.assertEqual(state['counts']['completed'],7)
                self.assertEqual(json.loads(gzip.decompress((output/track/'recent-episodes.json.gz').read_bytes())),[{'preserved':True}])
                self.assertEqual(state['learner'].get('rng',state['learner'].get('rng_state')),
                                 snapshots[track].get('rng',snapshots[track].get('rng_state')))

    def test_candidate_trial_start_roles_retry_same_role_after_unresolved(self):
        with tempfile.TemporaryDirectory() as folder:
            trainer=TrackTrainer(self.engine,'neural',folder,17,warmup_games=20)
            starts=[]
            def execute(*args,**kwargs):
                starts.append(kwargs['starting_player'])
                return self.result(trainer,'unresolved' if len(starts)==2 else 'completed')
            with patch('training_campaign.run_game',side_effect=execute):
                for _ in range(5):trainer.train_one(time.time()+10)
            self.assertEqual(starts,[0,1,1,0,1])


if __name__=='__main__':unittest.main()
