"""Gradient, terminal-credit, migration and on-policy checkpoint regressions."""
from copy import deepcopy
import json
import random
import unittest
import numpy as np

from engine import Engine
from rules_catalog import compile_catalog
from experiment_core import make_view
from experiment_features import random_legal_deck,action_features_v2,state_features_v2
from experiment_models import public_cards,NeuralPilot
from neural_training import NeuralPilotV2,clipped_coefficient


class ResidualLearningChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog=compile_catalog();cls.cards=public_cards(cls.catalog);cls.engine=Engine(cls.catalog)
        cls.deck=random_legal_deck(cls.cards,random.Random(991))
        state=cls.engine.new_game([cls.deck,cls.deck],seed=732)
        cls.view=make_view(cls.engine,state,0)

    def pilot(self):return NeuralPilotV2(self.cards,self.deck,seed=31,width=8)

    def row(self,p,index=0,adv=1.,reward=1.):
        x=action_features_v2(self.cards,self.view);s=state_features_v2(self.cards,self.view)
        q=p._policy(self.view)[2]
        return {'x':x,'s':s,'index':index,'old_logp':float(np.log(q[index])),
                'advantage':adv,'return':reward}

    def episode(self,index=0,reward=1):
        return {'seat':0,'deck':self.deck,'won':bool(reward),'reward':reward,
                'steps':[{'view':deepcopy(self.view),'action_index':index}]}

    def test_all_actor_and_critic_gradients_match_finite_differences(self):
        p=self.pilot();r=np.random.default_rng(52)
        p.params['u'][:]=r.normal(0,.1,len(p.params['u']));p.params['uv'][:]=r.normal(0,.1,len(p.params['uv']))
        rows=[self.row(p,0,1.,1.),self.row(p,1,-.6,0.)]
        gradients,_=p._objective(rows)
        for key,array in p.params.items():
            index=np.unravel_index(int(np.argmax(np.abs(gradients[key]))),array.shape)
            old=float(array[index]);eps=1e-5
            array[index]=old+eps;plus=p._objective(rows,False)[0]
            array[index]=old-eps;minus=p._objective(rows,False)[0];array[index]=old
            self.assertAlmostEqual(float(gradients[key][index]),(plus-minus)/(2*eps),places=5,msg=key)

    def test_clipped_ratio_blocks_only_the_overoptimistic_direction(self):
        self.assertEqual(clipped_coefficient(1.4,1.),0.)
        self.assertEqual(clipped_coefficient(.6,-1.),0.)
        self.assertAlmostEqual(clipped_coefficient(.6,1.),.6)
        self.assertAlmostEqual(clipped_coefficient(1.4,-1.),-1.4)
        p=self.pilot();p.entropy_coefficient=0;p.value_coefficient=0
        row=self.row(p);row['old_logp']-=np.log(1.4)
        gradients,_=p._objective([row])
        self.assertTrue(all(np.max(np.abs(g))<1e-10 for g in gradients.values()))

    def test_terminal_win_learning_increases_selected_probability_and_value(self):
        p=self.pilot();index=len(self.view['legal_actions'])-1
        before=p._policy(self.view)[2][index]
        s=state_features_v2(self.cards,self.view);x=action_features_v2(self.cards,self.view)
        value_before=p._forward(x,s[None,:],[len(x)])[1][0]
        for _ in range(10):p.update([self.episode(index)]*4)
        self.assertGreater(p._policy(self.view)[2][index],before)
        self.assertGreater(p._forward(x,s[None,:],[len(x)])[1][0],value_before)
        self.assertEqual(p.games,40);self.assertGreater(p.adam_step,0)

    def test_unresolved_episode_changes_no_weights_counts_or_deck_fitness(self):
        p=self.pilot();before=p.snapshot();episode=self.episode();episode.update(reward=None,won=None)
        p.update([episode]);self.assertEqual(p.snapshot(),before)

    def test_whole_batch_is_validated_before_any_learning(self):
        p=self.pilot();before=p.snapshot();bad=self.episode();bad['steps'][0]['action_index']=99999
        with self.assertRaises(ValueError):p.update([self.episode(),bad])
        self.assertEqual(p.snapshot(),before)
        with self.assertRaises(ValueError):p.update([self.episode(reward=.4)])

    def test_migration_preserves_real_evidence_rng_and_legacy_preferences(self):
        legacy=NeuralPilot(self.cards,self.deck,seed=82);legacy.update(self.episode())
        snapshot=legacy.snapshot();p=NeuralPilotV2.from_snapshot(self.cards,snapshot)
        self.assertEqual(p.rng.getstate(),legacy.rng.getstate())
        for new,old in zip(p.archive,legacy.archive):
            for key in ['deck','wins','games']:self.assertEqual(new[key],old[key])
            self.assertEqual(new['recent_outcomes'],[])
            self.assertEqual(new['prior_recent_outcomes'],old['recent_outcomes'])
        self.assertEqual(p.games,legacy.games);np.testing.assert_array_equal(p.W,legacy.W)
        self.assertEqual(int(np.argmax(p._policy(self.view)[2])),int(np.argmax(legacy._policy(self.view)[2])))
        np.testing.assert_allclose(p._policy(self.view)[2],legacy._policy(self.view)[2],rtol=1e-12,atol=1e-12)
        self.assertGreater(float(np.min(p._policy(self.view)[2])),0)

    def test_json_resume_preserves_adam_updates_rng_and_next_policy_choices(self):
        p=self.pilot();p.update([self.episode(),self.episode(1,0)])
        restored=NeuralPilotV2.from_snapshot(self.cards,json.loads(json.dumps(p.snapshot())))
        self.assertEqual([p.choose(self.view) for _ in range(10)],[restored.choose(self.view) for _ in range(10)])
        p.update([self.episode()]);restored.update([self.episode()])
        self.assertEqual(p.snapshot(),restored.snapshot())

    def test_checkpoint_rejects_nonfinite_or_incompatible_optimizer_state(self):
        p=self.pilot();snapshot=p.snapshot();snapshot['adam_v']['u'][0]=-1
        with self.assertRaises(ValueError):NeuralPilotV2.from_snapshot(self.cards,snapshot)

    def test_forced_resolution_steps_do_not_move_actor_by_stale_momentum(self):
        p=self.pilot();p.update([self.episode()])
        before={k:v.copy() for k,v in p.params.items() if k in {'A','ba','C','bc','u','direct'}}
        episode=self.episode();episode['steps'][0]['view']['legal_actions']=episode['steps'][0]['view']['legal_actions'][:1]
        p.update([episode])
        for key,value in before.items():np.testing.assert_array_equal(p.params[key],value)
        self.assertEqual(p.last_update['policy_transitions'],0)
        snapshot=p.snapshot();snapshot['residual_params']['A']=[]
        with self.assertRaises(ValueError):NeuralPilotV2.from_snapshot(self.cards,snapshot)
        snapshot=p.snapshot();snapshot['ppo_config']['epochs']=0
        with self.assertRaises(ValueError):NeuralPilotV2.from_snapshot(self.cards,snapshot)


if __name__=='__main__':unittest.main()
