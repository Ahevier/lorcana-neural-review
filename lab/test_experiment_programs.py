"""Neutral starts, win-only evolution, legal observed skills, and exact resumes."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import numpy as np

from experiment_features import ACTION_DIM,legal_deck
from experiment_programs import (PPSPilot,VoyagerPilot,neutral_program,
    program_scores,validate_program,_program_mutation,_skill_id)


def public_cards():
    return {f'c{index}':{'id':f'c{index}','base_name':f'c{index}','names':[f'c{index}'],
            'type':'Character','colors':['Ruby'],'cost':2,'strength':2,'willpower':3,
            'lore':1,'inkable':True,'keywords':{},'classifications':[],
            'effects':[],'statics':[]} for index in range(20)}


def public_view(history_length=0,uid=101):
    def player():
        return {'lore':0,'ready_ink':2,'ink_size':2,'ink_drops':0,'hand':['c1'],
                'hand_size':1,'deck_size':50,'discard':[],'board':[]}
    first,second=player(),player();second['hand']=None
    first['board']=[{'uid':uid,'card':'c0','ready':True,'dry':True,'damage':0,
                     'under':[],'modifiers':{},'location':None}]
    return {'seat':0,'observation':{'seat':0,'active':0,'turn':1,'players':[first,second],
            'pending':[],'bag':[],'selection':None,'singing':None},
            'legal_actions':[{'kind':'quest','source':uid},{'kind':'end'}],
            'history':[{'public_action':i} for i in range(history_length)]}


class PrototypeProgramChecks(unittest.TestCase):
    def setUp(self):
        self.cards=public_cards()
        self.deck=[f'c{index}' for index in range(15) for _ in range(4)]

    def episode(self,pilot,won=True,steps=None,candidate=None):
        candidate=pilot.population[pilot.active] if candidate is None else candidate
        return {'seat':0,'deck':list(candidate['deck']),'policy_id':candidate['id'],
                'won':won,'reward':None if won is None else int(won),'steps':steps or []}

    def winning_steps(self):
        first=public_view()
        second=public_view(1)
        second['observation']['players'][0]['board'][0]['ready']=False
        second['observation']['players'][0]['lore']=1
        second['legal_actions']=[{'kind':'ink','index':0},{'kind':'end'}]
        return [{'view':first,'action_index':0},{'view':second,'action_index':1}]

    def test_dsl_has_explicit_linear_and_conditional_semantics(self):
        features=np.zeros((3,ACTION_DIM));features[:,0]=[-1,0,2]
        program={'op':'sum','terms':[{'op':'linear','feature':0,'weight':2},
                 {'op':'if','condition':{'feature':0,'comparison':'>=','threshold':0},
                  'then':{'op':'linear','feature':0,'weight':3},'else':neutral_program()}]}
        np.testing.assert_allclose(program_scores(program,features),[-2,0,10])

    def test_dsl_rejects_arbitrary_code_unknown_fields_and_unbounded_literals(self):
        bad=[{'op':'exec','code':'raise RuntimeError()'},
             {'op':'linear','feature':ACTION_DIM,'weight':1},
             {'op':'linear','feature':False,'weight':1},
             {'op':'linear','feature':0,'weight':float('nan')},
             {'op':'linear','feature':0,'weight':9},
             {'op':'sum','terms':[],'source':'arbitrary text'},
             {'op':'sum','terms':[{'op':'linear','feature':0,'weight':1}]*41}]
        for program in bad:
            with self.subTest(program=program),self.assertRaises(ValueError):
                validate_program(program)
        nested={'op':'sum','terms':[]}
        for _ in range(5):nested={'op':'sum','terms':[nested]}
        with self.assertRaises(ValueError):validate_program(nested)

    def test_program_rejects_nonfinite_or_wrong_feature_shapes(self):
        for features in [np.zeros((2,3)),np.ones(ACTION_DIM),np.full((1,ACTION_DIM),np.inf)]:
            with self.assertRaises(ValueError):program_scores(neutral_program(),features)

    def test_both_pilots_start_neutral_and_offer_legal_full_decks(self):
        for cls in (PPSPilot,VoyagerPilot):
            with self.subTest(pilot=cls.__name__):
                pilot=cls(self.cards,self.deck,seed=8)
                self.assertTrue(all(c['program']==neutral_program() for c in pilot.population))
                self.assertTrue(all(legal_deck(self.cards,c['deck']) for c in pilot.population))
                self.assertTrue(all(len(c['deck'])==60 for c in pilot.population))
                self.assertEqual(pilot.propose_deck(),sorted(self.deck))
                self.assertEqual({pilot.choose(public_view()) for _ in range(80)},{0,1})
                self.assertFalse(hasattr(pilot,'engine'))
                if isinstance(pilot,VoyagerPilot):self.assertEqual(pilot.skills,{})

    def test_constructor_rejects_illegal_or_nonminimal_prototype_decks(self):
        for cls in (PPSPilot,VoyagerPilot):
            for deck in [self.deck[:-1],self.deck+['c19'],['c0']*60]:
                with self.subTest(pilot=cls.__name__,size=len(deck)),self.assertRaises(ValueError):
                    cls(self.cards,deck)

    def test_pps_program_controls_only_current_legal_action_indices(self):
        pilot=PPSPilot(self.cards,self.deck,seed=2)
        pilot.population[0]['program']={'op':'sum','terms':[{'op':'linear','feature':0,'weight':1}]}
        features=np.zeros((2,ACTION_DIM));features[1,0]=1
        with patch.object(pilot,'_action_features',return_value=features):
            self.assertEqual(pilot.choose(public_view()),1)
        self.assertEqual(public_view()['legal_actions'][1],{'kind':'end'})

    def test_pps_joint_population_evolves_programs_and_decks_from_wins(self):
        pilot=PPSPilot(self.cards,self.deck,seed=22)
        original=deepcopy(pilot.population)
        episodes=[self.episode(pilot,won=index==2,candidate=candidate)
                  for _ in range(4) for index,candidate in enumerate(original)]
        pilot.update(episodes)
        self.assertEqual(pilot.generation,1)
        self.assertEqual(pilot.population[0]['id'],original[2]['id'])
        self.assertEqual(pilot.population[0]['wins'],4)
        self.assertEqual(pilot.population[0]['last_fitness_wins'],4)
        self.assertNotEqual(pilot.population[1]['program'],neutral_program())
        self.assertEqual(pilot.population[2]['program'],neutral_program())
        self.assertNotEqual(pilot.population[3]['program'],neutral_program())
        self.assertIn(pilot.population[1]['deck'],[c['deck'] for c in original])
        self.assertTrue(all(legal_deck(self.cards,c['deck']) for c in pilot.population))
        self.assertTrue(any(c['deck']!=original[2]['deck'] for c in pilot.population[1:]))
        self.assertEqual(pilot.propose_deck(),pilot.population[0]['deck'])

    def test_resolved_outcomes_advance_candidates_unresolved_do_not_train(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=7)
            before=pilot.snapshot()
            pilot.update([self.episode(pilot,won=None,steps=self.winning_steps())])
            self.assertEqual(pilot.snapshot(),before)
            pilot.update([self.episode(pilot,won=False)])
            self.assertEqual(pilot.active,0)
            self.assertEqual(pilot.population[0]['games'],1)
            self.assertEqual(pilot.population[0]['wins'],0)

    def test_surrogate_rewards_and_wrong_candidate_attribution_are_rejected(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=3)
            invalid=[{**self.episode(pilot),'reward':2},
                     {**self.episode(pilot),'reward':0},
                     {**self.episode(pilot),'policy_id':'unknown'},
                     {**self.episode(pilot),'deck':pilot.population[1]['deck']},
                     {**self.episode(pilot,won=None),'reward':1}]
            for episode in invalid:
                before=pilot.snapshot()
                with self.assertRaises(ValueError):pilot.update([episode])
                self.assertEqual(pilot.snapshot(),before)

    def test_training_batch_verifies_legality_before_mutating_learning_state(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=3)
            bad=self.winning_steps();bad[1]['action_index']=20
            before=pilot.snapshot()
            with self.assertRaises(ValueError):pilot.update([self.episode(pilot),self.episode(pilot,steps=bad)])
            self.assertEqual(pilot.snapshot(),before)

    def test_pilots_serialize_and_resume_rng_population_and_choices_exactly(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=4)
            pilot.update([self.episode(pilot,steps=self.winning_steps())])
            saved=json.loads(json.dumps(pilot.snapshot()))
            restored=cls.from_snapshot(self.cards,saved)
            self.assertEqual(restored.snapshot(),saved)
            for _ in range(20):self.assertEqual(pilot.choose(public_view()),restored.choose(public_view()))
            self.assertEqual(pilot.propose_deck(),restored.propose_deck())

    def test_checkpoint_restore_never_samples_unused_decks_or_mutates_rng(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=41)
            saved=pilot.snapshot()
            with patch('experiment_programs.mutate_deck',side_effect=AssertionError('unused population mutation')):
                restored=cls.from_snapshot(self.cards,saved)
            self.assertEqual(restored.snapshot(),saved)

    def test_checkpoint_restore_validates_selected_deck_even_without_constructor(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=41);saved=pilot.snapshot()
            saved['deck']=['missing']*60
            with self.assertRaisesRegex(ValueError,'active candidate'):cls.from_snapshot(self.cards,saved)

    def test_voyager_never_adds_skills_from_lost_or_unresolved_games(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        pilot.update([self.episode(pilot,won=False,steps=self.winning_steps())])
        self.assertFalse(pilot.skills)
        pilot.update([self.episode(pilot,won=None,steps=self.winning_steps())])
        self.assertFalse(pilot.skills)

    def test_voyager_retains_only_actual_2_to_4_action_windows(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        actions=[{'kind':'quest','source':101},{'kind':'play','index':0,'exerted':False},
                 {'kind':'resolve','index':0},{'kind':'end'}]
        steps=[]
        for i,action in enumerate(actions):
            view=public_view(i);view['legal_actions']=[action]
            steps.append({'view':view,'action_index':0})
        pilot.update([self.episode(pilot,steps=steps)])
        self.assertTrue(pilot.skills)
        self.assertEqual({len(skill['steps']) for skill in pilot.skills.values()},{2,3,4})
        self.assertTrue(all(skill['games']==1 and skill['wins']==1 for skill in pilot.skills.values()))
        self.assertTrue(all(set(skill['cards'])<=set(self.deck) for skill in pilot.skills.values()))
        self.assertTrue(all('observed legal' in skill['verification'] for skill in pilot.skills.values()))

    def test_voyager_retrieves_and_continues_using_stable_card_identity(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps()
        pilot.update([self.episode(pilot,steps=steps)])
        first=public_view(uid=999)
        self.assertEqual(pilot.choose(first),0)
        second=deepcopy(steps[1]['view'])
        second['observation']['players'][0]['board'][0]['uid']=999
        self.assertEqual(pilot.choose(second),1)
        self.assertIsNone(pilot.pending)

    def test_voyager_rebinds_card_choices_after_hand_indices_change(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=12)
        first=public_view();first['observation']['players'][0].update(hand=['c1','c2'],hand_size=2)
        first['legal_actions']=[{'kind':'play','index':0,'exerted':False},{'kind':'play','index':1,'exerted':False}]
        second=public_view(1)
        second['legal_actions']=[{'kind':'end'}]
        pilot.update([self.episode(pilot,steps=[{'view':first,'action_index':0},{'view':second,'action_index':0}])])
        reversed_hand=deepcopy(first);reversed_hand['observation']['players'][0]['hand'].reverse()
        with patch.object(pilot.rng,'random',return_value=0.):
            self.assertEqual(pilot.choose(reversed_hand),1)
        self.assertEqual(reversed_hand['legal_actions'][1]['index'],1)

    def test_voyager_abandons_missing_continuation_and_never_invents_actions(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        pilot.update([self.episode(pilot,steps=self.winning_steps())])
        pilot.choose(public_view())
        unexpected=public_view(1);unexpected['legal_actions']=[{'kind':'ink','index':0}]
        self.assertEqual(pilot.choose(unexpected),0)
        self.assertIsNone(pilot.pending)

    def test_voyager_checkpoint_preserves_mid_skill_continuation(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
        with patch.object(pilot.rng,'random',return_value=0.):pilot.choose(steps[0]['view'])
        self.assertIsNotNone(pilot.pending)
        restored=VoyagerPilot.from_snapshot(self.cards,json.loads(json.dumps(pilot.snapshot())))
        self.assertEqual(pilot.choose(steps[1]['view']),restored.choose(steps[1]['view']))
        self.assertEqual(pilot.snapshot(),restored.snapshot())

    def test_voyager_win_loss_evidence_changes_skill_confidence_without_adding_losses(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
        ids=set(pilot.skills)
        pilot.update([self.episode(pilot,won=False,steps=steps)])
        self.assertEqual(set(pilot.skills),ids)
        self.assertTrue(all(skill['wins']==1 and skill['games']==2 for skill in pilot.skills.values()))

    def test_voyager_deck_proposals_support_only_own_discovered_skill_cards(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
        self.assertEqual(next(iter(pilot.skills.values()))['cards'],['c0'])
        other=[cid for cid in self.deck if cid!='c0']+['c15']*4
        with patch('experiment_programs.mutate_deck',return_value=list(other)):
            candidate=pilot._mutate_candidate_deck(other)
        self.assertEqual(candidate.count('c0'),0)
        skill=next(iter(pilot.skills.values()))
        skill.update(execution_games=4,execution_wins=3,execution_completed_games=4)
        with patch('experiment_programs.mutate_deck',return_value=list(other)):
            candidate=pilot._mutate_candidate_deck(other)
        self.assertEqual(candidate.count('c0'),1)
        self.assertTrue(legal_deck(self.cards,candidate))

    def test_checkpoint_marks_both_as_prototypes_and_rejects_unsafe_programs(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=2)
            saved=pilot.snapshot()
            self.assertTrue(saved['prototype']);self.assertFalse(saved['faithful_paper_replication'])
            self.assertEqual(saved['track'],saved['kind'])
            self.assertEqual(saved['own_deck'],saved['deck'])
            self.assertEqual(saved['objective'],'resolved_match_win_only')
            saved['population'][0]['program']={'op':'exec','code':'arbitrary text'}
            with self.assertRaises(ValueError):pilot.restore(saved)

    def test_voyager_does_not_turn_separate_turns_or_intervening_rival_actions_into_macros(self):
        for gap,next_turn in ((2,1),(1,3)):
            pilot=VoyagerPilot(self.cards,self.deck,seed=9)
            steps=self.winning_steps()
            steps[1]['view']['history']=[{}]*gap
            steps[1]['view']['observation']['turn']=next_turn
            pilot.update([self.episode(pilot,steps=steps)])
            self.assertFalse(pilot.skills)
            self.assertEqual(pilot.population[0]['games'],1)
            self.assertEqual(pilot.population[0]['wins'],1)

    def test_voyager_abandons_a_matching_continuation_after_a_turn_or_actor_gap(self):
        for gap,next_turn in ((3,1),(1,3)):
            pilot=VoyagerPilot(self.cards,self.deck,seed=9)
            steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
            with patch.object(pilot.rng,'random',return_value=0.):
                self.assertEqual(pilot.choose(steps[0]['view']),0)
            next_view=deepcopy(steps[1]['view'])
            next_view['history']=[{}]*gap;next_view['observation']['turn']=next_turn
            next_view['legal_actions']=[{'kind':'end'},{'kind':'ink','index':0}]
            with patch.object(pilot,'_fallback',return_value=1):
                self.assertEqual(pilot.choose(next_view),1)
            self.assertIsNone(pilot.pending)

    def test_voyager_continuation_checks_the_recorded_resolution_frame(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
        with patch.object(pilot.rng,'random',return_value=0.):pilot.choose(steps[0]['view'])
        next_view=deepcopy(steps[1]['view'])
        next_view['observation']['selection']={'kind':'different_public_decision'}
        next_view['legal_actions']=[{'kind':'end'},{'kind':'ink','index':0}]
        with patch.object(pilot,'_fallback',return_value=1):
            self.assertEqual(pilot.choose(next_view),1)
        self.assertIsNone(pilot.pending)

    def test_voyager_explores_between_macros_and_does_not_reenter_unchanged_context(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
        with patch.object(pilot.rng,'random',return_value=0.):pilot.choose(steps[0]['view'])
        self.assertEqual(pilot.choose(steps[1]['view']),1)
        first=public_view(2)
        with patch.object(pilot,'_fallback',return_value=1):
            self.assertEqual(pilot.choose(first),1)
            first['history'].append({})
            with patch.object(pilot.rng,'random',return_value=0.):
                self.assertEqual(pilot.choose(first),1)
        self.assertIsNone(pilot.pending)

    def test_voyager_uniform_exploration_remains_available_with_a_matching_skill(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
        with patch.object(pilot.rng,'random',return_value=1.),patch.object(pilot,'_fallback',return_value=1):
            self.assertEqual(pilot.choose(steps[0]['view']),1)
        self.assertIsNone(pilot.pending)

    def test_chronology_and_public_state_validation_precede_any_outcome_update(self):
        for cls in (PPSPilot,VoyagerPilot):
            for fault in ('history','features'):
                pilot=cls(self.cards,self.deck,seed=9)
                steps=self.winning_steps()
                if fault=='history':steps[1]['view']['history']=[]
                else:steps[1]['view']['observation']['players'][0]['lore']=float('nan')
                before=pilot.snapshot()
                with self.assertRaises(ValueError):pilot.update([self.episode(pilot,steps=steps)])
                self.assertEqual(pilot.snapshot(),before)

    def test_voyager_legacy_skills_need_own_training_revalidation_without_double_credit(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
        old=pilot.snapshot();old.pop('skill_schema_version')
        for skill in old['skills'].values():
            for key in ('frames','step_states','chronology_version'):skill.pop(key)
        restored=VoyagerPilot.from_snapshot(self.cards,old)
        self.assertFalse(restored.skills)
        self.assertEqual(len(restored.legacy_skill_archive),1)
        population=deepcopy(restored.population);rng=restored.snapshot()['rng_state']
        summary=restored.revalidate_legacy_skills([self.episode(pilot,steps=steps)])
        self.assertEqual(summary,{'restored':1,'still_quarantined':0,'candidate_outcomes_recredited':0})
        self.assertEqual(restored.population,population)
        self.assertEqual(restored.snapshot()['rng_state'],rng)
        self.assertEqual(restored.revalidate_legacy_skills([self.episode(pilot,steps=steps)])['restored'],0)

    def test_voyager_skill_execution_ablation_keeps_the_same_deck_and_evidence(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
        saved=pilot.snapshot()
        disabled=VoyagerPilot.from_snapshot(self.cards,saved,skills_enabled=False)
        self.assertEqual(disabled.skills,pilot.skills)
        self.assertEqual(disabled.propose_deck(),pilot.propose_deck())
        with patch.object(disabled,'_fallback',return_value=1):
            self.assertEqual(disabled.choose(steps[0]['view']),1)
        self.assertIsNone(disabled.pending)

    def test_real_completed_games_credit_only_the_executed_candidate_and_pre_state_choice(self):
        from engine import Engine
        from experiment_core import RandomPilot,run_game
        cards=deepcopy(self.cards)
        for card in cards.values():card.update(label=card['id'],song=False,move_cost=0)
        engine=Engine({'definitions':cards,'catalog_sha256':'program-training-fixture'})
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(cards,self.deck,seed=23)
            candidate=pilot.policy_id
            result=run_game(engine,[pilot.propose_deck(),self.deck],[pilot,RandomPilot(seed=31)],13,
                            max_actions=3000,max_turns=240)
            self.assertEqual(result['status'],'completed')
            episode=result['episodes'][0]
            actual=[row for row in result['action_trace'] if row['seat']==0]
            self.assertEqual(len(episode['steps']),len(actual))
            for step,row in zip(episode['steps'],actual):
                self.assertEqual(step['view']['legal_actions'][step['action_index']],row['action'])
            self.assertEqual(episode['policy_id'],candidate)
            summary=pilot.update([episode])
            measured=next(c for c in pilot.population if c['id']==candidate)
            self.assertEqual(measured['games'],1)
            self.assertEqual(measured['wins'],int(episode['won']))
            self.assertEqual(summary['resolved_episodes'],1)

    def test_four_terminal_trials_retest_an_early_winner_and_admit_a_stronger_program(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=9)
            original=deepcopy(pilot.population)
            challenger={'op':'sum','terms':[{'op':'linear','feature':0,'weight':1.5}]}
            pilot.population[1]['program']=deepcopy(challenger)
            outcomes={original[0]['id']:[True,False,False,False],original[1]['id']:[True]*4,
                      original[2]['id']:[False]*4,original[3]['id']:[True,True,False,False]}
            seen={candidate['id']:0 for candidate in original}
            pilot.update([self.episode(pilot,won=True)])
            seen[original[0]['id']]+=1
            self.assertEqual(pilot.population[0]['fitness_games'],1)
            self.assertEqual(pilot.population[0]['fitness_wins'],1)
            self.assertEqual(pilot.generation,0)
            for _ in range(15):
                candidate=pilot.population[pilot.active];cid=candidate['id']
                outcome=outcomes[cid][seen[cid]];seen[cid]+=1
                pilot.update([self.episode(pilot,won=outcome)])
            self.assertEqual(set(seen.values()),{4})
            self.assertEqual(pilot.generation,1)
            elite=pilot.population[0]
            self.assertEqual(elite['id'],original[1]['id'])
            self.assertEqual(elite['program'],challenger)
            self.assertEqual((elite['games'],elite['wins']),(4,4))
            self.assertEqual((elite['last_fitness_games'],elite['last_fitness_wins']),(4,4))
            self.assertEqual((elite['fitness_games'],elite['fitness_wins']),(0,0))
            self.assertEqual(pilot.active,0)
            pilot.update([self.episode(pilot,won=False)])
            self.assertEqual((pilot.population[0]['games'],pilot.population[0]['wins']),(5,4))
            self.assertEqual((pilot.population[0]['fitness_games'],pilot.population[0]['fitness_wins']),(1,0))

    def test_equal_measured_fitness_does_not_force_the_oldest_incumbent(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=9)
            original=deepcopy(pilot.population)
            episodes=[self.episode(pilot,won=True,candidate=candidate) for _ in range(4) for candidate in original]
            with patch.object(pilot.rng,'shuffle',side_effect=lambda rows:rows.reverse()):
                pilot.update(episodes)
            self.assertEqual(pilot.population[0]['id'],original[-1]['id'])

    def test_fitness_selection_waits_for_all_candidates_and_unresolved_adds_no_trials(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=9)
            pilot.update([self.episode(pilot,won=True)])
            before=pilot.snapshot()
            with self.assertRaisesRegex(ValueError,'trial cohort'):pilot._evolve()
            self.assertEqual(pilot.snapshot(),before)
            pilot.update([self.episode(pilot,won=None)])
            self.assertEqual(pilot.snapshot(),before)
            too_many=[self.episode(pilot,won=True) for _ in range(5)]
            with self.assertRaisesRegex(ValueError,'quota'):pilot.update(too_many)
            self.assertEqual(pilot.snapshot(),before)

    def test_legacy_fitness_migration_preserves_lifetime_counts_and_rng_without_fabricated_trials(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=9)
            pilot.update([self.episode(pilot,won=True)])
            saved=pilot.snapshot();saved.pop('fitness_schema_version');saved.pop('trials_per_candidate')
            for candidate in saved['population']:
                for key in ('fitness_games','fitness_wins','last_fitness_games','last_fitness_wins'):candidate.pop(key)
            restored=cls.from_snapshot(self.cards,saved)
            self.assertEqual(restored.snapshot()['rng_state'],saved['rng_state'])
            self.assertEqual(restored.active,saved['active'])
            self.assertEqual([(c['games'],c['wins']) for c in restored.population],
                             [(c['games'],c['wins']) for c in saved['population']])
            self.assertTrue(all(c['fitness_games']==c['last_fitness_games']==0 for c in restored.population))

    def test_repeated_fitness_schedule_and_rng_resume_exactly_mid_generation(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=19)
            for i in range(7):pilot.update([self.episode(pilot,won=i%3==0)])
            restored=cls.from_snapshot(self.cards,json.loads(json.dumps(pilot.snapshot())))
            for i in range(20):
                self.assertEqual(pilot.policy_id,restored.policy_id)
                pilot.update([self.episode(pilot,won=i%3==1)])
                restored.update([self.episode(restored,won=i%3==1)])
                self.assertEqual(pilot.snapshot(),restored.snapshot())

    def test_even_trial_blocks_do_not_lock_candidates_to_a_single_starting_role(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=19)
            roles={candidate['id']:[] for candidate in pilot.population}
            for game in range(16):
                roles[pilot.policy_id].append(game%2)
                pilot.update([self.episode(pilot,won=bool(game%3))])
            for observed in roles.values():
                self.assertEqual(sorted(observed),[0,0,1,1])

    def test_new_mutations_use_varying_scoring_leaves_and_observed_threshold_ranges(self):
        import random
        varying=[False]*ACTION_DIM;varying[47]=True
        covariates={'minimum':[.2]*ACTION_DIM,'maximum':[.8]*ACTION_DIM,'varying':varying}
        conditional=0
        for seed in range(100):
            program=_program_mutation(neutral_program(),random.Random(seed),covariates=covariates)
            for node in program['terms']:
                if node['op']=='if':
                    conditional+=1
                    self.assertGreaterEqual(node['condition']['threshold'],.2)
                    self.assertLessEqual(node['condition']['threshold'],.8)
                    leaves=[node['then'],node['else']]
                else:leaves=[node]
                self.assertTrue(all(leaf['feature']==47 for leaf in leaves))
        self.assertGreater(conditional,0)

    def test_local_program_search_can_refine_weights_and_grow_beyond_six_terms(self):
        import random
        rng=random.Random(53)
        program={'op':'sum','terms':[{'op':'linear','feature':47,'weight':1.25}]}
        refined=False;largest=1
        for _ in range(400):
            child=_program_mutation(program,rng)
            validate_program(child)
            if len(program['terms'])==len(child['terms'])==1 and child['terms'][0].get('feature')==47:
                refined|=child['terms'][0]['weight']!=program['terms'][0]['weight']
            largest=max(largest,len(child['terms']));program=child
        self.assertTrue(refined)
        self.assertGreater(largest,6)

    def test_evolution_preserves_pilot_only_and_deck_only_proposals(self):
        pilot=PPSPilot(self.cards,self.deck,seed=9)
        parent=deepcopy(pilot.population[0]);new_deck=self.deck[:-4]+['c19']*4
        program={'op':'sum','terms':[{'op':'linear','feature':47,'weight':1.5}]}
        for candidate in pilot.population:candidate.update(fitness_games=4,fitness_wins=2,games=4,wins=2)
        with patch.object(pilot.rng,'choice',return_value=parent),\
                patch.object(pilot,'_mutate_candidate_deck',return_value=sorted(new_deck)),\
                patch.object(pilot,'_child_program',return_value=program):pilot._evolve()
        policy,deck,joint=pilot.population[1:]
        self.assertEqual((policy['deck'],policy['program']),(parent['deck'],program))
        self.assertEqual((deck['deck'],deck['program']),(sorted(new_deck),parent['program']))
        self.assertEqual((joint['deck'],joint['program']),(sorted(new_deck),program))

    def test_voyager_uses_a_learned_fallback_even_when_skills_are_disabled(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9,skills_enabled=False)
        pilot.population[0]['program']={'op':'sum','terms':[{'op':'linear','feature':47,'weight':1}]}
        features=np.zeros((2,ACTION_DIM));features[1,47]=1
        with patch.object(pilot,'_action_features',return_value=features):
            self.assertEqual(pilot.choose(public_view()),1)
        parent=pilot.population[0]
        self.assertNotEqual(pilot._child_program(parent),parent['program'])

    def test_uniform_action_floor_can_select_a_lower_scored_legal_action(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=9)
            pilot.population[0]['program']={'op':'sum','terms':[{'op':'linear','feature':47,'weight':1}]}
            features=np.zeros((2,ACTION_DIM));features[0,47]=1
            with patch.object(pilot,'_action_features',return_value=features),\
                    patch.object(pilot.rng,'random',return_value=.01),\
                    patch.object(pilot.rng,'randrange',return_value=1):
                self.assertEqual(pilot.choose(public_view()),1)
            saved=pilot.snapshot();self.assertEqual(saved['action_exploration'],.05)
            restored=cls.from_snapshot(self.cards,saved)
            self.assertEqual(restored.snapshot(),saved)
            for _ in range(50):self.assertEqual(pilot.choose(public_view()),restored.choose(public_view()))

    def test_skill_discovery_and_cooccurrence_do_not_invent_execution_credit(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
        skill=next(iter(pilot.skills.values()))
        self.assertEqual((skill['execution_games'],skill['execution_wins']),(0,0))
        pilot.update([self.episode(pilot,steps=steps)])
        self.assertEqual((skill['games'],skill['wins']),(2,2))
        self.assertEqual((skill['execution_games'],skill['execution_wins']),(0,0))
        self.assertEqual(pilot._confidence(skill),.5)

    def test_actual_skill_execution_is_bound_to_episode_actions_and_terminal_outcome(self):
        for won in (False,True):
            pilot=VoyagerPilot(self.cards,self.deck,seed=9)
            steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
            with patch.object(pilot.rng,'random',return_value=0.):
                self.assertEqual(pilot.choose(steps[0]['view']),0)
            self.assertEqual(pilot.choose(steps[1]['view']),1)
            self.assertEqual(len(pilot.execution_log),2)
            pilot.update([self.episode(pilot,won=won,steps=steps)])
            skill=next(iter(pilot.skills.values()))
            self.assertEqual((skill['execution_games'],skill['execution_wins'],skill['execution_completed_games']),
                             (1,int(won),1))
            self.assertEqual(pilot.execution_log,[])

    def test_false_execution_provenance_is_rejected_before_outcome_or_rng_changes(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
        with patch.object(pilot.rng,'random',return_value=0.):pilot.choose(steps[0]['view'])
        bad=deepcopy(steps);bad[0]['action_index']=1
        before=pilot.snapshot()
        with self.assertRaisesRegex(ValueError,'pre-state action'):
            pilot.update([self.episode(pilot,steps=bad)])
        self.assertEqual(pilot.snapshot(),before)

    def test_skill_execution_counts_and_usage_resume_without_relabeling_old_presence(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
        saved=pilot.snapshot();saved['skill_schema_version']=2
        saved.pop('execution_log');saved.pop('execution_policy_id');saved.pop('skill_usage')
        for skill in saved['skills'].values():
            for key in ('execution_games','execution_wins','execution_completed_games'):skill.pop(key)
        restored=VoyagerPilot.from_snapshot(self.cards,saved)
        self.assertTrue(all(sk['execution_games']==0 for sk in restored.skills.values()))
        with patch.object(restored.rng,'random',return_value=0.):restored.choose(steps[0]['view'])
        copy=VoyagerPilot.from_snapshot(self.cards,json.loads(json.dumps(restored.snapshot())))
        self.assertEqual(copy.snapshot(),restored.snapshot())
        self.assertEqual(copy.choose(steps[1]['view']),restored.choose(steps[1]['view']))
        self.assertEqual(copy.snapshot(),restored.snapshot())

    def test_completed_wins_and_losses_both_supply_covariates_but_unresolved_does_not(self):
        pilot=PPSPilot(self.cards,self.deck,seed=9)
        pilot.update([self.episode(pilot,won=None,steps=self.winning_steps())])
        self.assertEqual(pilot.covariates,{})
        pilot.update([self.episode(pilot,won=False,steps=self.winning_steps())])
        self.assertEqual(len(pilot.covariates['varying']),ACTION_DIM)
        self.assertFalse(any(pilot.covariates['varying'][:40]))
        self.assertTrue(any(pilot.covariates['varying'][40:]))

    def test_v2_opt_in_programs_use_explicit_noncontiguous_choice_dimensions(self):
        from experiment_features import ACTION_DIM_V2,ACTION_CHOICE_INDICES_V2,ACTION_SHARED_INDICES_V2
        import random
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=21,feature_version=2)
            self.assertEqual(pilot.action_dim,512)
            self.assertEqual(pilot.state_dim,128)
            self.assertIn(pilot.choose(public_view()),(0,1))
            pilot.update([self.episode(pilot,steps=self.winning_steps())])
            self.assertFalse(any(pilot.covariates['varying'][i] for i in ACTION_SHARED_INDICES_V2))
            for seed in range(20):
                program=_program_mutation(neutral_program(),random.Random(seed),ACTION_DIM_V2,128,
                                            pilot.covariates,ACTION_CHOICE_INDICES_V2)
                for node in program['terms']:
                    leaves=[node] if node['op']=='linear' else [node['then'],node['else']]
                    self.assertTrue(all(leaf['feature'] in ACTION_CHOICE_INDICES_V2 for leaf in leaves))
            saved=json.loads(json.dumps(pilot.snapshot()))
            restored=cls.from_snapshot(self.cards,saved)
            self.assertEqual(restored.snapshot(),saved)
            for _ in range(10):self.assertEqual(pilot.choose(public_view()),restored.choose(public_view()))

    def test_explicit_feature_migration_warmstarts_compatible_programs_and_resets_cohort_fitness(self):
        for cls in (PPSPilot,VoyagerPilot):
            pilot=cls(self.cards,self.deck,seed=21)
            pilot.population[0]['program']={'op':'sum','terms':[{'op':'linear','feature':47,'weight':1.5},
                {'op':'if','condition':{'feature':0,'comparison':'>=','threshold':.2},
                    'then':{'op':'linear','feature':72,'weight':-1.25},
                    'else':{'op':'linear','feature':74,'weight':.75}}]}
            pilot.update([self.episode(pilot,steps=self.winning_steps())])
            saved=pilot.snapshot();restored=cls.from_snapshot(self.cards,saved,feature_version=2)
            self.assertEqual(restored.rng.getstate(),pilot.rng.getstate())
            self.assertEqual(restored.propose_deck(),pilot.propose_deck())
            self.assertEqual([(c['games'],c['wins']) for c in restored.population],[(c['games'],c['wins']) for c in pilot.population])
            self.assertEqual([c['program'] for c in restored.population],[c['program'] for c in pilot.population])
            np.testing.assert_array_equal(pilot._scores(public_view()),restored._scores(public_view()))
            self.assertTrue(all(c['fitness_games']==c['last_fitness_games']==0 for c in restored.population))
            self.assertEqual(restored.snapshot()['feature_migration']['from'],1)
            self.assertTrue(restored.snapshot()['feature_migration']['programs_preserved'])
            if cls is VoyagerPilot:
                self.assertEqual(restored.skills,{})
                self.assertEqual(set(restored.legacy_skill_archive),set(pilot.skills))
                # Revalidation uses the new public vectors and credits no new
                # population outcomes; old vectors are never silently padded.
                old_counts=deepcopy(restored.population)
                restored.revalidate_legacy_skills([self.episode(pilot,steps=self.winning_steps())])
                self.assertEqual(restored.population,old_counts)
                self.assertTrue(all(len(sk['state'])==128 for sk in restored.skills.values()))

    def test_repeated_failed_starts_learn_applicability_without_changing_win_objective(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        proof=self.winning_steps();pilot.update([self.episode(pilot,steps=proof)])
        sid=next(iter(pilot.skills));skill=pilot.skills[sid]
        first=public_view();first['observation']['players'][0]['lore']=4
        second=public_view(1);second['observation']['players'][0]['lore']=5
        second['legal_actions']=[{'kind':'ink','index':0}]
        steps=[{'view':first,'action_index':0},{'view':second,'action_index':0}]
        current=pilot._state_features(self.cards,first)
        for attempt in range(2):
            with patch.object(pilot.rng,'random',return_value=0.):
                self.assertEqual(pilot.choose(first),0)
            self.assertIsNotNone(pilot.pending)
            pilot.choose(second)
            candidate=pilot.population[pilot.active];before_games=candidate['games'];before_wins=candidate['wins']
            # Even a winning interrupted attempt is applicability failure; no
            # fake game loss or intermediate penalty is invented.
            pilot.update([self.episode(pilot,won=True,steps=steps)])
            self.assertEqual((candidate['games'],candidate['wins']),(before_games+1,before_wins+1))
            self.assertEqual(pilot._applicable_start(skill,current),attempt==0)
        self.assertTrue(pilot._applicable_start(skill,np.asarray(skill['state'])))
        self.assertEqual(skill['execution_wins'],2)
        self.assertEqual(len(skill['failed_start_states']),2)
        skill['completed_start_states'].append(current.tolist())
        self.assertTrue(pilot._applicable_start(skill,current))

    def test_completed_invocation_adds_public_start_context_and_resumes_exactly(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
        with patch.object(pilot.rng,'random',return_value=0.):pilot.choose(steps[0]['view'])
        pilot.choose(steps[1]['view'])
        self.assertEqual(len(pilot.applicability_log),1)
        self.assertTrue(pilot.applicability_log[0]['success'])
        saved=pilot.snapshot();restored=VoyagerPilot.from_snapshot(self.cards,saved)
        self.assertEqual(restored.snapshot(),saved)
        pilot.update([self.episode(pilot,won=False,steps=steps)])
        skill=next(iter(pilot.skills.values()))
        self.assertEqual(len(skill['completed_start_states']),1)
        # Mechanical completion remains a supported context even when that
        # complete game's only objective outcome was a loss.
        self.assertEqual(skill['execution_wins'],0)

    def test_applicability_success_cannot_claim_unexecuted_continuation(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
        with patch.object(pilot.rng,'random',return_value=0.):pilot.choose(steps[0]['view'])
        pilot.applicability_log.append({'skill_id':next(iter(pilot.skills)),'success':True,
                                       'start_history_length':0,'end_history_length':1})
        before=pilot.snapshot()
        with self.assertRaisesRegex(ValueError,'complete executed macro'):
            pilot.update([self.episode(pilot,steps=steps)])
        self.assertEqual(pilot.snapshot(),before)

    def test_legacy_midmacro_can_continue_but_cannot_invent_new_execution_start(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9)
        steps=self.winning_steps();pilot.update([self.episode(pilot,steps=steps)])
        with patch.object(pilot.rng,'random',return_value=0.):pilot.choose(steps[0]['view'])
        saved=pilot.snapshot();saved['skill_schema_version']=2
        saved.pop('execution_log');saved.pop('execution_policy_id');saved.pop('applicability_log')
        saved['pending'].pop('start_history_length')
        restored=VoyagerPilot.from_snapshot(self.cards,saved)
        self.assertEqual(restored.choose(steps[1]['view']),1)
        self.assertEqual(restored.execution_log,[])
        restored.update([self.episode(restored,steps=steps)])
        self.assertTrue(all(skill['execution_games']==0 for skill in restored.skills.values()))

    def test_v2_macro_signature_distinguishes_visible_card_choices_and_rebinds_positions(self):
        pilot=VoyagerPilot(self.cards,self.deck,seed=9,feature_version=2)
        view=public_view();view['observation']['selection']={'kind':'recover','visible_cards':['c1','c2']}
        view['legal_actions']=[{'kind':'vm_recover','index':0},{'kind':'vm_recover','index':1}]
        first=pilot._action_signature(self.cards,view,0);second=pilot._action_signature(self.cards,view,1)
        self.assertNotEqual(first,second)
        view['observation']['selection']['visible_cards'].reverse()
        self.assertEqual(first,pilot._action_signature(self.cards,view,1))


if __name__=='__main__':
    unittest.main()
