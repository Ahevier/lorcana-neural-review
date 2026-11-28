"""Learning, finite-choice budget and public-feature tests for local pilots."""
from copy import deepcopy
import io
import json
import random
import unittest
from unittest.mock import patch

import numpy as np

from engine import Engine
from rules_catalog import compile_catalog
from experiment_core import make_view
from experiment_features import ACTION_DIM,STATE_DIM,action_features,state_features,random_legal_deck,mutate_deck,legal_deck
from experiment_models import public_cards,NeuralPilot,SwitchPilot,LocalDecisionModel,ModelBudgetExceeded


class FakeDecisionModel:
    def __init__(self):self.prompts=[]
    def choose(self,prompt,count,seed):self.prompts.append(prompt);return count-1


class ExperimentModelChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog=compile_catalog();cls.cards=public_cards(cls.catalog)

    def setUp(self):
        self.e=Engine(self.catalog);self.deck=random_legal_deck(self.cards,random.Random(12))
        self.s=self.e.new_game([self.deck,self.deck],seed=456)
        self.view=make_view(self.e,self.s,0)

    def episode(self,index=0,reward=1):
        return {'seat':0,'deck':self.deck,'won':bool(reward),'reward':reward,
                'steps':[{'view':self.view,'action_index':index}]}

    def test_sampling_and_mutation_remain_legal_without_fixed_card_recipes(self):
        deck=self.deck
        for seed in range(20):
            deck=mutate_deck(self.cards,deck,random.Random(seed))
            self.assertTrue(legal_deck(self.cards,deck));self.assertFalse(self.e.validate_deck(deck))

    def test_features_have_fixed_shape_finite_values_and_do_not_mutate_views(self):
        before=deepcopy(self.view)
        self.assertEqual(state_features(self.cards,self.view).shape,(STATE_DIM,))
        features=action_features(self.cards,self.view)
        self.assertEqual(features.shape,(len(self.view['legal_actions']),ACTION_DIM))
        self.assertTrue(np.isfinite(features).all());self.assertEqual(self.view,before)

    def test_neural_win_update_increases_probability_of_observed_action(self):
        pilot=NeuralPilot(self.cards,self.deck,seed=4)
        index=len(self.view['legal_actions'])-1
        before=pilot._policy(self.view)[2][index]
        for _ in range(10):pilot.update(self.episode(index,1))
        self.assertGreater(pilot._policy(self.view)[2][index],before)
        self.assertEqual(pilot.updates,10);self.assertTrue(pilot.archive)

    def test_unresolved_game_gives_no_neural_learning_or_deck_fitness(self):
        pilot=NeuralPilot(self.cards,self.deck,seed=4);before=pilot.snapshot()
        pilot.update({'reward':None,'deck':self.deck,'steps':[]})
        self.assertEqual(pilot.snapshot(),before)

    def test_neural_json_checkpoint_preserves_next_stochastic_choices(self):
        pilot=NeuralPilot(self.cards,self.deck,seed=5);pilot.update(self.episode())
        copy=NeuralPilot.from_snapshot(self.cards,json.loads(json.dumps(pilot.snapshot())))
        self.assertEqual([pilot.choose(self.view) for _ in range(20)],[copy.choose(self.view) for _ in range(20)])

    def test_in_place_restore_preserves_shared_switch_model_and_neural_state(self):
        model=FakeDecisionModel();pilot=SwitchPilot(self.cards,self.deck,decision_model=model)
        snapshot=pilot.snapshot();pilot.update(self.episode());pilot.restore(snapshot)
        self.assertIs(pilot.model,model);self.assertEqual(pilot.games,0)
        neural=NeuralPilot(self.cards,self.deck);snapshot=neural.snapshot()
        neural.update(self.episode());neural.restore(snapshot)
        self.assertEqual(neural.snapshot(),snapshot)

    def test_neural_checkpoint_rejects_incompatible_arrays(self):
        snapshot=NeuralPilot(self.cards,self.deck).snapshot();snapshot['W']=[]
        with self.assertRaises(ValueError):NeuralPilot.from_snapshot(self.cards,snapshot)

    def test_switch_constructs_legal_deck_and_updates_only_own_outcome_memory(self):
        model=FakeDecisionModel();pilot=SwitchPilot(self.cards,self.deck,seed=9,decision_model=model)
        self.assertTrue(legal_deck(self.cards,pilot.propose_deck()))
        pilot.update(self.episode())
        self.assertEqual(len(pilot.memory),1)
        self.assertEqual(pilot.memory[0]['result'],'win')
        self.assertLess(pilot.choose(self.view),len(self.view['legal_actions']))
        self.assertIn('own_outcome_memory',model.prompts[-1])
        self.assertNotIn('random_seed',model.prompts[-1])

    def test_switch_does_not_silently_replace_missing_model_with_a_strategy(self):
        with self.assertRaises(ModelBudgetExceeded):SwitchPilot(self.cards,self.deck).choose(self.view)

    def test_local_model_rejects_remote_endpoints_and_exhausted_calls(self):
        with self.assertRaises(ValueError):LocalDecisionModel('https://api.example.com')
        model=LocalDecisionModel('http://127.0.0.1:12345',max_calls=0)
        with self.assertRaises(ModelBudgetExceeded):model.choose('test',2)

    def test_local_model_budget_is_shared_by_frozen_clones(self):
        model=LocalDecisionModel('http://127.0.0.1:12345',max_calls=1)
        other=deepcopy(model);self.assertIs(model,other)
        response=io.BytesIO(json.dumps({'content':'1','tokens_evaluated':5,'tokens_predicted':1}).encode())
        with patch('experiment_models.urlopen',return_value=response):self.assertEqual(other.choose('test',2),1)
        with self.assertRaises(ModelBudgetExceeded):model.choose('test',2)
        self.assertEqual(model.usage()['usd'],0)

    def test_local_model_rejects_out_of_range_model_choice(self):
        model=LocalDecisionModel('http://127.0.0.1:12345')
        response=io.BytesIO(b'{"content":"4"}')
        with patch('experiment_models.urlopen',return_value=response):
            with self.assertRaises(ValueError):model.choose('test',2)

    def test_local_request_timeout_is_budget_unresolved_not_a_strategy_error(self):
        model=LocalDecisionModel('http://127.0.0.1:12345')
        with patch('experiment_models.urlopen',side_effect=TimeoutError('timed out')):
            with self.assertRaises(ModelBudgetExceeded):model.choose('test',2)
        self.assertEqual(model.usage()['model_calls'],1)
        self.assertEqual(model.usage()['usd'],0)

    def test_model_cell_quota_cannot_reset_or_starve_another_cell(self):
        model=LocalDecisionModel('http://127.0.0.1:12345',max_calls=8,budget_mode='inference')
        def response():return io.BytesIO(b'{"content":"0"}')
        with patch('experiment_models.urlopen',side_effect=lambda *a,**k:response()):
            with model.budget_scope('cell-a',max_calls=1,max_seconds=20):model.choose('a',2)
            with model.budget_scope('cell-a',max_calls=1,max_seconds=20):
                with self.assertRaises(ModelBudgetExceeded):model.choose('a',2)
            with model.budget_scope('cell-b',max_calls=1,max_seconds=20):model.choose('b',2)
        self.assertEqual(model.calls,2)
        with self.assertRaises(ValueError):
            with model.budget_scope('cell-a',max_calls=2,max_seconds=20):pass

    def test_inference_budget_does_not_charge_idle_time(self):
        model=LocalDecisionModel('http://127.0.0.1:12345',max_seconds=5,budget_mode='inference')
        model.started=-100000
        with patch('experiment_models.urlopen',return_value=io.BytesIO(b'{"content":"0"}')):
            self.assertEqual(model.choose('a',2),0)
        model.inference_seconds=5
        with self.assertRaises(ModelBudgetExceeded):model.choose('a',2)

    def test_switch_bounds_narrative_history_without_mutating_public_state(self):
        model=FakeDecisionModel();pilot=SwitchPilot(self.cards,self.deck,decision_model=model)
        view=deepcopy(self.view);view['observation']['public_events']=[{'old_event':'x'*100}]*1000
        before=deepcopy(view);pilot.choose(view)
        context=json.loads(model.prompts[-1].split('\nOPTIONS:')[0])
        self.assertEqual(len(context['observation']['public_events']),4)
        self.assertEqual(context['observation']['players'],view['observation']['players'])
        self.assertEqual(view,before)

    def test_local_model_absolute_deadline_cannot_be_extended_by_idle_budget(self):
        model=LocalDecisionModel('http://127.0.0.1:12345',budget_mode='inference',deadline=99)
        with patch('experiment_models.time.time',return_value=100):
            with self.assertRaises(ModelBudgetExceeded):model.choose('a',2)
        self.assertEqual(model.calls,0)

    def test_neural_deck_search_requires_repeated_trials_and_retests_incumbents(self):
        pilot=NeuralPilot(self.cards,self.deck,seed=38)
        for n in range(4):
            self.assertEqual(pilot.propose_deck(),self.deck)
            pilot.update({'deck':self.deck,'reward':1,'steps':[]})
        self.assertEqual(pilot.deck_cycles,1)
        self.assertEqual(pilot.propose_deck(),self.deck)
        for n in range(4):pilot.update({'deck':self.deck,'reward':0,'steps':[]})
        self.assertEqual(pilot.archive[0]['games'],8)
        self.assertEqual(pilot.archive[0]['recent_outcomes'],[1]*4+[0]*4)
        self.assertEqual(pilot.deck_cycles,2)

    def test_new_tested_deck_can_replace_a_single_lucky_legacy_founder(self):
        pilot=NeuralPilot(self.cards,self.deck,seed=23)
        founders=[random_legal_deck(self.cards,random.Random(100+i)) for i in range(8)]
        pilot.archive=[{'deck':d,'wins':1,'games':1,'recent_outcomes':[],'last_tested':0} for d in founders]
        for n in range(4):pilot.update({'deck':self.deck,'reward':1,'steps':[]})
        self.assertEqual(len(pilot.archive),8)
        self.assertIn(self.deck,[r['deck'] for r in pilot.archive])
        self.assertLess(len([r for r in pilot.archive if r['deck'] in founders]),8)

    def test_unresolved_episode_does_not_change_an_existing_deck_archive_or_schedule(self):
        pilot=NeuralPilot(self.cards,self.deck,seed=9)
        pilot.update({'deck':self.deck,'reward':1,'steps':[]});before=pilot.snapshot()
        pilot.update({'deck':self.deck,'reward':None,'steps':[]})
        self.assertEqual(pilot.snapshot(),before)

    def test_legacy_neural_migration_preserves_real_outcomes_weights_and_rng(self):
        pilot=NeuralPilot(self.cards,self.deck,seed=15);legacy=pilot.snapshot()
        for k in ['deck_search_version','deck_trial_games','deck_cycles','deck_trial_quota']:legacy.pop(k)
        legacy['archive']=[{'deck':self.deck,'wins':1,'games':1}]
        restored=NeuralPilot.from_snapshot(self.cards,legacy)
        self.assertEqual(restored.archive[0]['games'],1)
        self.assertEqual(restored.archive[0]['recent_outcomes'],[])
        self.assertEqual(restored.rng.getstate(),pilot.rng.getstate())
        self.assertEqual(restored.snapshot()['W'],legacy['W'])

    def test_neural_mid_trial_checkpoint_preserves_next_trials_and_choices(self):
        pilot=NeuralPilot(self.cards,self.deck,seed=13)
        for _ in range(3):pilot.update({'deck':self.deck,'reward':1,'steps':[]})
        restored=NeuralPilot.from_snapshot(self.cards,json.loads(json.dumps(pilot.snapshot())))
        for n in range(12):
            self.assertEqual(pilot.propose_deck(),restored.propose_deck())
            deck=pilot.propose_deck();episode={'deck':deck,'reward':n%2,'steps':[]}
            pilot.update(episode);restored.update(episode)
            self.assertEqual(pilot.snapshot(),restored.snapshot())


if __name__=='__main__':unittest.main()
