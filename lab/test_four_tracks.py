"""Freeze/rebind checks for builder versus pilot experimental comparisons."""
from copy import deepcopy
import random
import unittest

from rules_catalog import compile_catalog
from experiment_models import public_cards,NeuralPilot,LocalDecisionModel,SwitchPilot
from experiment_programs import PPSPilot,VoyagerPilot
from experiment_features import random_legal_deck
from four_tracks import pilot_factory,best_training_snapshot,run_pilot


class FourTrackChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards=public_cards(compile_catalog())
        cls.a=random_legal_deck(cls.cards,random.Random(1));cls.b=random_legal_deck(cls.cards,random.Random(2))

    def test_cross_swap_rebinds_builder_deck_without_mutating_learned_checkpoint(self):
        for track,kind in [('pps',PPSPilot),('voyager',VoyagerPilot),('neural',NeuralPilot),('switch',SwitchPilot)]:
            with self.subTest(track=track):
                original=kind(self.cards,self.a,seed=3).snapshot();before=deepcopy(original)
                pilot=pilot_factory(track,original)(self.cards,self.b,8)
                snapshot=pilot.snapshot()
                self.assertEqual(snapshot['own_deck'],self.b)
                self.assertEqual(original,before)
                if 'population' in snapshot:self.assertEqual(snapshot['population'][snapshot['active']]['deck'],self.b)

    def test_best_training_selection_does_not_choose_untested_offspring(self):
        pilot=PPSPilot(self.cards,self.a,seed=3)
        pilot.population[0].update(wins=1,games=2)
        pilot.population[1].update(wins=2,games=2)
        pilot.active=2
        snapshot=best_training_snapshot(pilot)
        self.assertEqual(snapshot['active'],1)
        self.assertEqual(pilot.active,2)

    def test_cross_swap_preserves_one_shared_local_model_allowance(self):
        model=LocalDecisionModel('http://127.0.0.1:12345',max_calls=2)
        snapshot=SwitchPilot(self.cards,self.a,decision_model=model).snapshot()
        factory=pilot_factory('switch',snapshot,model)
        self.assertIs(deepcopy(factory(self.cards,self.b,3)).model,model)

    def test_freeze_uses_four_trial_evidence_instead_of_lucky_one_win(self):
        pilot=PPSPilot(self.cards,self.a,seed=3)
        pilot.population[0].update(games=8,wins=4,last_fitness_games=4,last_fitness_wins=2)
        pilot.population[1].update(games=1,wins=1,fitness_games=1,fitness_wins=1)
        self.assertEqual(best_training_snapshot(pilot)['active'],0)
        neural=NeuralPilot(self.cards,self.a,seed=3)
        neural.archive=[{'deck':self.a,'games':8,'wins':4,'recent_outcomes':[1,0,1,0]},
                        {'deck':self.b,'games':1,'wins':1,'recent_outcomes':[1]}]
        self.assertEqual(best_training_snapshot(neural)['own_deck'],self.a)

    def test_pilot_rejects_large_campaign_before_starting_games_or_models(self):
        with self.assertRaises(ValueError):run_pilot('/tmp/unused-four-track-test',games_per_track=9)
        with self.assertRaises(ValueError):run_pilot('/tmp/unused-four-track-test',model_max_calls=129)
        with self.assertRaises(ValueError):run_pilot('/tmp/unused-four-track-test',eval_max_seconds=121)


if __name__=='__main__':unittest.main()
