"""Chosen groups and unchosen mixed batches calculate before placement."""
import unittest

import test_resolution
from rules_catalog import compile_effect
from target_rules import compile_target_rule


class DamageGroupChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def action(self,text):
        result=compile_effect({'type':'action','effect':text})
        self.assertIsNotNone(result,text)
        self.e.cards['action'].update(cost=0,effects=[result])

    def play(self,s):
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        return self.e.step(s,{'kind':'resolve_action','target':None})

    def test_mob_song_selects_every_target_before_damage_and_keeps_john_requirement(self):
        self.action('Deal 3 damage to up to 3 chosen characters and/or locations.')
        self.e.cards['item'].update(type='Location',move_cost=0)
        self.e.cards['shift']['statics']=[compile_target_rule({'type':'static','effect':'Opponents must choose this character for actions and abilities if able.'})]
        s=self.e.scenario(boards=[['other'],['shift','item']],hands=[['action'],[]])
        s=self.play(s)
        self.assertNotIn({'kind':'vm_damage_finish'},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'vm_damage_choose','target':1})
        self.assertTrue(all(b.damage==0 for p in s.players for b in p.board))
        self.assertFalse(any(r['event']=='damage' for r in s.history))
        s=self.e.step(s,{'kind':'vm_damage_choose','target':2})
        self.assertTrue(all(b.damage==0 for p in s.players for b in p.board))
        s=self.e.step(s,{'kind':'vm_damage_choose','target':3})
        self.assertEqual([b.damage for p in s.players for b in p.board],[3,3,3])
        self.assertEqual(s.players[0].discard,['action'])

    def test_group_ward_and_up_to_zero_finish(self):
        self.action('Deal 1 damage to up to 2 chosen characters.')
        self.e.cards['hero']['keywords']={'Ward':1}
        s=self.e.scenario(boards=[['other'],['hero']],hands=[['action'],[]])
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_damage_finish'},{'kind':'vm_damage_choose','target':1}])
        s=self.e.step(s,{'kind':'vm_damage_finish'})
        self.assertEqual([b.damage for p in s.players for b in p.board],[0,0])

    def test_all_group_resist_values_are_calculated_before_any_damage(self):
        self.action('Deal 2 damage to up to 2 chosen characters.')
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'While this character has no damage, your characters gain Resist +1.'})]
        self.assertIsNotNone(self.e.cards['hero']['statics'][0])
        s=self.e.scenario(boards=[[],['hero','other']],hands=[['action'],[]])
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_damage_choose','target':1})
        s=self.e.step(s,{'kind':'vm_damage_choose','target':2})
        self.assertEqual([b.damage for b in s.players[1].board],[1,1])

    def test_pepa_unchosen_own_others_damage_excludes_source(self):
        effect=compile_effect({'type':'triggered','effect':'When you play this character, deal 1 damage to each of your other characters.'})
        self.assertIsNotNone(effect)
        self.e.cards['hero'].update(cost=0,effects=[effect])
        s=self.e.scenario(boards=[['other'],[]],hands=[['hero'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual([b.damage for b in s.players[0].board],[1,0])

    def test_windstorm_mixed_types_and_evasive_second_batch_ignore_ward(self):
        self.action('Deal 1 damage to each opposing character and location. Then, deal 2 damage to each opposing character with Evasive and each opposing location with Evasive.')
        self.e.cards['item'].update(type='Location',move_cost=0,keywords={'Evasive':1,'Ward':1})
        self.e.cards['hero']['keywords']={'Evasive':1,'Ward':1}
        s=self.e.scenario(boards=[['other'],['hero','other','item']],hands=[['action'],[]])
        s=self.play(s)
        self.assertEqual([b.damage for b in s.players[1].board],[3,1,3])
        self.assertEqual(s.players[0].board[0].damage,0)

    def test_wreck_it_ralph_banish_threshold_uses_modified_last_known_source(self):
        effect=compile_effect({'type':'triggered','effect':"When this character is banished, banish all characters with ¤ equal to or less than the ¤ he had in play."})
        self.assertIsNotNone(effect)
        self.e.cards['hero']['effects']=[effect]
        self.e.cards['shift']['strength']=6
        s=self.e.scenario(boards=[['hero','other'],['shift','other']])
        s.players[0].board[0].modifiers['strength']=3
        self.e._remove(s,0,s.players[0].board[0],'discard')
        self.e._check(s)
        self.assertEqual(s.bag[0]['effect']['event_context']['source_strength'],5)
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual(s.players[0].discard,['hero','other'])
        self.assertEqual(s.players[1].discard,['other'])
        self.assertEqual(s.players[1].board[0].card,'shift')

    def test_dinky_damage_is_dealt_by_the_player_who_chooses(self):
        effect=compile_effect({'type':'triggered','effect':'When you play this character, each opponent chooses one of their characters and deals 1 damage to them.'})
        self.e.cards['hero'].update(cost=0,effects=[effect])
        s=self.e.scenario(boards=[[],['other']],hands=[['hero'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual(s.selection['player'],1)
        s=self.e.step(s,{'kind':'vm_choose','target':1})
        self.assertEqual(s.players[1].board[0].damage,1)
        record=next(r for r in s.history if r['event']=='damage')
        self.assertEqual(record['by_owner'],1)

    def test_combat_other_referent_is_explicitly_bound_to_original_victim(self):
        for body in ['deal the same amount of damage to up to 2 other chosen characters.',
                     "deal damage equal to this character's ¤ to another chosen character."]:
            effect=compile_effect({'type':'triggered','effect':'During your turn, whenever this character deals damage to another character in a challenge, '+body})
            self.assertIsNotNone(effect)
            self.assertTrue(effect['operations'][0]['exclude_event_subject'])
            self.assertTrue(effect['operations'][0]['target_filter']['other'])

    def test_conditional_damage_retains_target_and_original_action_payment_fact(self):
        self.action('Deal 2 damage to chosen character. If you removed an ink drop to play this action, deal 5 damage instead.')
        self.e.cards['other']['willpower']=8
        s=self.e.scenario(boards=[[],['other']],hands=[['action'],[]])
        self.e.cards['action']['cost']=1
        s.players[0].ink_drops=1
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False,'drops':1})
        s=self.e.step(s,{'kind':'resolve_action','target':None})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_target','target':1}])
        s=self.e.step(s,{'kind':'vm_target','target':1})
        self.assertEqual(s.players[1].board[0].damage,5)

    def test_self_damage_if_do_draw_still_deals_damage_when_resist_reduces_to_zero(self):
        effect=compile_effect({'type':'triggered','effect':'Whenever you play a song, you may deal 1 damage to this character. If you do, draw a card.'})
        self.e.cards['hero']['effects']=[effect]
        self.e.cards['song']['cost']=0
        s=self.e.scenario(boards=[['hero'],[]],hands=[['song'],[]],decks=[['item'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual((s.players[0].board[0].damage,s.players[0].drawn),(1,1))
        self.e.cards['hero']['keywords']={'Resist':1}
        s=self.e.scenario(boards=[['hero'],[]],hands=[['song'],[]],decks=[['item'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual((s.players[0].board[0].damage,s.players[0].drawn),(0,1))
        # 1.9.5: still dealt; the amount dealt is the total after Resist (1.9.4.3, 8.8.1).
        self.assertTrue(any(r['event']=='damage_dealt' and r['amount']==0 and r['taken_amount']==0 for r in s.history))

    def test_self_damage_replaced_with_no_damage_does_not_complete_if_do(self):
        effect=compile_effect({'type':'triggered','effect':'Whenever you play a song, you may deal 1 damage to this character. If you do, draw a card.'})
        self.e.cards['hero']['effects']=[effect]
        self.e.cards['song']['cost']=0
        s=self.e.scenario(boards=[['hero'],[]],hands=[['song'],[]],decks=[['item'],[]])
        self.e.start_damage(s,{'op':'damage_barrier','ref':'event_subject'},[],0,None,{'event':{'event_uid':1}})
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual((s.players[0].board[0].damage,s.players[0].drawn),(0,0))
        self.assertFalse(any(r['event']=='damage_dealt' for r in s.history))

    def test_total_strength_group_cannot_spend_budget_that_prevents_required_john(self):
        self.action('You may banish any number of chosen opposing characters with total ¤ 10 or less.')
        self.e.cards['hero'].update(strength=6,statics=[compile_target_rule({'type':'static','effect':'Opponents must choose this character for actions and abilities if able.'})])
        self.e.cards['other']['strength']=5
        self.e.cards['shift']['strength']=4
        s=self.e.scenario(boards=[[],['other','hero','shift']],hands=[['action'],[]])
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_damage_choose','target':2}])
        s=self.e.step(s,{'kind':'vm_damage_choose','target':2})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_damage_finish'},{'kind':'vm_damage_choose','target':3}])
        self.assertEqual(s.players[1].discard,[])
        s=self.e.step(s,{'kind':'vm_damage_choose','target':3})
        self.assertEqual(s.players[1].discard,[])
        s=self.e.step(s,{'kind':'vm_damage_finish'})
        self.assertEqual(s.players[1].discard,['hero','shift'])
        self.assertEqual(s.players[1].board[0].card,'other')

    def test_total_strength_limit_uses_modified_stats_and_zero_cost_cards(self):
        self.action('Banish any number of chosen opposing characters with total ¤ 2 or less.')
        self.e.cards['hero']['strength']=5
        s=self.e.scenario(boards=[[],['hero','other','shift']],hands=[['action'],[]])
        s.players[1].board[0].modifiers['strength']=-5
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_damage_choose','target':1})
        s=self.e.step(s,{'kind':'vm_damage_choose','target':3})
        s=self.e.step(s,{'kind':'vm_damage_finish'})
        self.assertEqual(s.players[1].discard,['hero','shift'])
        self.assertEqual(s.players[1].board[0].card,'other')


if __name__=='__main__':
    unittest.main()
