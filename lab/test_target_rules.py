"""Mandatory targeting checks the complete legal choice (official 6.7.3)."""
import unittest

import test_resolution
from rules_catalog import compile_effect,selector
from target_rules import compile_target_rule


class TargetRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)
        self.e.cards['hero']['statics']=[compile_target_rule({'type':'static','effect':'Opponents must choose this character for actions and abilities if able.'})]
        self.e.cards['hero'].update(cost=5,willpower=9)

    def action(self,text):
        effect=compile_effect({'type':'action','effect':text})
        self.assertIsNotNone(effect,text)
        self.e.cards['action'].update(cost=0,effects=[effect])
        return effect

    def play(self,s):
        return self.e.step(s,{'kind':'play','index':0,'exerted':False})

    def test_singleton_character_choice_requires_opposing_john_even_over_own_target(self):
        self.action('Deal 1 damage to chosen character.')
        s=self.e.scenario(boards=[['other'],['hero','other']],hands=[['action'],[]])
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'resolve_action','target':2}])
        with self.assertRaises(ValueError):
            self.e.step(s,{'kind':'resolve_action','target':1})
        s=self.e.step(s,{'kind':'resolve_action','target':2})
        self.assertEqual([b.damage for p in s.players for b in p.board],[0,1,0])

    def test_own_john_does_not_require_choosing_him(self):
        s=self.e.scenario(boards=[['hero','other'],['other']])
        self.assertEqual(self.e.targets(s,'character',0,None),[1,2,3])

    def test_limiters_and_ward_are_applied_before_the_requirement(self):
        self.e.cards['other']['classifications']=['Villain']
        s=self.e.scenario(boards=[['other'],['hero',{'card':'other','damage':1}]])
        for target,expected in [('Villain character',[1,3]),('character with cost 2 or less',[1,3]),('damaged character',[3])]:
            with self.subTest(target=target):
                self.assertEqual(self.e.targets(s,selector(target),0,None),expected)
        self.e.cards['hero']['keywords']={'Ward':1}
        self.assertEqual(self.e.targets(s,'character',0,None),[1,3])
        self.assertEqual(self.e.targets(s,'character',0,None,chosen=False),[1,2,3])

    def test_multiple_required_characters_allow_either_single_choice(self):
        self.action('Deal 1 damage to chosen character.')
        s=self.e.scenario(boards=[['other'],['hero','hero','other']],hands=[['action'],[]])
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'resolve_action','target':2},{'kind':'resolve_action','target':3}])

    def test_optional_ability_can_be_declined_even_when_john_is_eligible(self):
        self.action('You may deal 1 damage to chosen character.')
        s=self.e.scenario(boards=[['other'],['hero']],hands=[['action'],[]])
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'resolve_action','target':2},{'kind':'resolve_action','skip':True}])
        s=self.e.step(s,{'kind':'resolve_action','skip':True})
        self.assertEqual(s.players[1].board[0].damage,0)

    def test_union_alternatives_share_one_requirement_check(self):
        self.e.cards['item']['type']='Location'
        s=self.e.scenario(boards=[['other'],['hero','item']])
        union={'type':'Character','side':'any','alternatives':[selector('character'),selector('location')]}
        self.assertEqual(self.e.targets(s,union,0,None),[2])
        self.assertEqual(self.e.targets(s,union,0,None,required=False),[1,2,3])

    def test_up_to_group_keeps_other_cards_but_completion_must_include_john(self):
        self.action("Exert up to 2 chosen characters. They can't ready at the start of their next turn.")
        s=self.e.scenario(boards=[['other'],['hero','other']],hands=[['action'],[]])
        s=self.e.step(self.play(s),{'kind':'resolve_action','target':None})
        self.assertEqual(s.selection['pool'],[1,2,3])
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choose','target':1},{'kind':'vm_choose','target':2}])
        s=self.e.step(s,{'kind':'vm_choose','target':1})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choose','target':2}])
        s=self.e.step(s,{'kind':'vm_choose','target':2})
        self.assertIsNone(s.selection)
        self.assertEqual([b.ready for p in s.players for b in p.board],[False,False,True])

    def test_group_can_finish_after_one_of_multiple_johns_or_add_ordinary_target(self):
        self.action("Exert up to 2 chosen characters. They can't ready at the start of their next turn.")
        s=self.e.scenario(boards=[['other'],['hero','hero','other']],hands=[['action'],[]])
        s=self.e.step(self.play(s),{'kind':'resolve_action','target':None})
        s=self.e.step(s,{'kind':'vm_choose','target':2})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choose_finish'},{'kind':'vm_choose','target':3},{'kind':'vm_choose','target':4}])
        finished=self.e.step(s,{'kind':'vm_choose_finish'})
        self.assertFalse(finished.players[1].board[0].ready)
        self.assertTrue(finished.players[1].board[1].ready)
        extended=self.e.step(s,{'kind':'vm_choose','target':4})
        self.assertFalse(extended.players[1].board[0].ready)
        self.assertFalse(extended.players[1].board[2].ready)

    def test_up_to_group_may_choose_zero_when_all_required_cards_are_ineligible(self):
        self.e.cards['hero']['keywords']={'Ward':1}
        self.action("Exert up to 2 chosen characters. They can't ready at the start of their next turn.")
        s=self.e.scenario(boards=[['other'],['hero','other']],hands=[['action'],[]])
        s=self.e.step(self.play(s),{'kind':'resolve_action','target':None})
        self.assertIn({'kind':'vm_choose_finish'},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'vm_choose_finish'})
        self.assertTrue(all(b.ready for p in s.players for b in p.board))

    def test_zero_or_negative_group_capacity_never_forces_a_target(self):
        for maximum in (0,-1):
            with self.subTest(maximum=maximum):
                s=self.e.scenario(boards=[['other'],['hero']])
                self.e._run_program(s,[{'op':'choose_group','selector':'character','maximum':maximum,'operations':[{'op':'exert'}]},{'op':'lore','amount':1}],0,None,{'success':True,'event':{}})
                self.assertIsNone(s.selection)
                self.assertEqual(s.players[0].lore,1)
                self.assertTrue(all(b.ready for p in s.players for b in p.board))

    def test_nonchosen_all_and_each_effects_bypass_requirement_and_ward(self):
        self.e.cards['hero']['keywords']={'Ward':1}
        self.action('Deal 1 damage to each opposing character.')
        s=self.e.scenario(boards=[['other'],['hero','other']],hands=[['action'],[]])
        s=self.e.step(self.play(s),{'kind':'resolve_action','target':None})
        self.assertEqual([b.damage for p in s.players for b in p.board],[0,1,1])

    def test_move_damage_two_choices_apply_requirement_after_distinctness(self):
        self.action('Move up to 2 damage counters from chosen character to chosen opposing character.')
        s=self.e.scenario(boards=[['other'],[{'card':'hero','damage':2},'other']],hands=[['action'],[]])
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'resolve_action','target':2,'to_target':3,'amount':n} for n in range(3)])
        s=self.e.step(s,{'kind':'resolve_action','target':2,'to_target':3,'amount':2})
        self.assertEqual([b.damage for b in s.players[1].board],[0,2])

    def test_move_damage_cannot_force_origin_john_without_a_distinct_destination(self):
        self.action('Move up to 2 damage counters from chosen character to chosen opposing character.')
        s=self.e.scenario(boards=[[{'card':'other','damage':2}],['hero']],hands=[['action'],[]])
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'resolve_action','target':1,'to_target':2,'amount':n} for n in range(3)])
        s=self.e.step(s,{'kind':'resolve_action','target':1,'to_target':2,'amount':2})
        self.assertEqual([b.damage for p in s.players for b in p.board],[0,2])

    def test_two_johns_can_be_both_distinct_move_damage_choices(self):
        self.action('Move up to 2 damage counters from chosen character to chosen opposing character.')
        s=self.e.scenario(boards=[['other'],[{'card':'hero','damage':2},{'card':'hero','damage':1},'other']],hands=[['action'],[]])
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'resolve_action','target':t,'to_target':d,'amount':n} for t,d,count in [(2,3,3),(3,2,2)] for n in range(count)])

    def test_required_source_departure_releases_a_later_chosen_clause(self):
        self.action('Banish chosen character. Exert chosen character.')
        s=self.e.scenario(boards=[['other'],['hero','other']],hands=[['action'],[]])
        s=self.e.step(self.play(s),{'kind':'resolve_action','target':2})
        self.assertEqual(s.players[1].discard,['hero'])
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_target','target':1},{'kind':'vm_target','target':3}])

    def test_source_and_bound_card_references_are_not_reselected(self):
        s=self.e.scenario(boards=[['other'],['hero']])
        self.assertEqual(self.e.targets(s,selector('this character'),0,1),[1])
        self.e._run_program(s,[{'op':'exert','ref_uid':1}],0,1,{'success':True,'event':self.e.source_snapshot(s,s.players[0].board[0])})
        self.assertFalse(s.players[0].board[0].ready)
        self.assertTrue(s.players[1].board[0].ready)

    def test_zone_up_to_multiple_return_keeps_full_pool_and_requires_john(self):
        self.action("Return up to 2 chosen characters to their player's hand.")
        s=self.e.scenario(boards=[['other'],['hero','other']],hands=[['action'],[]])
        s=self.e.step(self.play(s),{'kind':'resolve_action','target':None})
        self.assertEqual(s.selection['pool'],[1,2,3])
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_zone_permanent','target':1},{'kind':'vm_zone_permanent','target':2}])
        s=self.e.step(s,{'kind':'vm_zone_permanent','target':2})
        self.assertIn({'kind':'vm_zone_finish'},self.e.legal_actions(s))
        self.assertIn({'kind':'vm_zone_permanent','target':3},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'vm_zone_permanent','target':3})
        self.assertEqual(s.players[1].hand,['hero','other'])
        self.assertEqual(len(s.players[0].board),1)

    def test_exact_count_group_can_pick_higher_ordinary_card_then_required_card(self):
        s=self.e.scenario(boards=[['other'],['hero','other']])
        operation={'op':'zone_permanent_choice','target_filter':selector('character'),'count':2,'destination':'hand'}
        self.e._run_program(s,[operation],0,None,{'success':True,'event':{}})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_zone_permanent','target':1},{'kind':'vm_zone_permanent','target':2},{'kind':'vm_zone_permanent','target':3}])
        s=self.e.step(s,{'kind':'vm_zone_permanent','target':3})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_zone_permanent','target':2}])
        s=self.e.step(s,{'kind':'vm_zone_permanent','target':2})
        self.assertEqual(s.players[1].hand,['other','hero'])

    def test_zone_second_constraint_excludes_source_before_requirement(self):
        s=self.e.scenario(boards=[[],[{'card':'hero','damage':1},'other']])
        operation={'op':'zone_move_all_damage','target_filter':selector('character'),'destination':'source'}
        self.e._run_program(s,[operation],0,1,{'success':True,'event':self.e.source_snapshot(s,s.players[1].board[0])})
        # The sole John is the fixed recipient. He cannot also be the origin.
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_zone_permanent','target':2}])

    def test_effect_choosing_player_is_used_instead_of_ability_controller(self):
        self.action('Each opponent chooses and banishes one of their characters.')
        s=self.e.scenario(boards=[[],['hero','other']],hands=[['action'],[]])
        s=self.e.step(self.play(s),{'kind':'resolve_action','target':None})
        self.assertEqual(s.selection['player'],1)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choose','target':1},{'kind':'vm_choose','target':2}])

    def test_covering_required_top_removes_requirement_while_uid_survives(self):
        s=self.e.scenario(boards=[['other'],['hero','other']],decks=[[],['shift']])
        self.assertEqual(self.e.targets(s,'character',0,None),[2])
        b=s.players[1].board[0]
        b.under.append({'card':b.card,'faceup':True})
        b.card=s.players[1].deck.pop()
        b.generation+=1
        self.assertEqual(self.e.targets(s,'character',0,None),[1,2,3])


if __name__=='__main__':
    unittest.main()
