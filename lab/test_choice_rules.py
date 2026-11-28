"""Sequential payments keep each decision with the player named by the text."""
import json
import unittest

import test_resolution
from choice_rules import compile_choice
from rules_catalog import compile_effect


class ChoiceRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def action(self,text):
        result=compile_effect({'type':'action','effect':text})
        self.assertIsNotNone(result,text)
        self.e.cards['action'].update(cost=0,effects=[result])
        return result

    def play(self,s):
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        return self.e.step(s,{'kind':'resolve_action','target':None})

    def program(self,s,text,owner=0,source=None,continuation=None):
        effect=compile_effect({'type':'action','effect':text})
        self.assertIsNotNone(effect,text)
        context={'success':True,'event':self.e.source_snapshot(s,self.e.find(s,source)[1]) if source else {}}
        self.e._run_program(s,effect['operations']+list(continuation or []),owner,source,context)
        return s

    def test_siphon_opposing_quest_player_pays_inside_trigger_resolution(self):
        self.e.cards['item']['effects']=[compile_effect({'type':'triggered','effect':'Whenever an opposing character quests, you gain 1 lore unless their player pays 1 ⬡.'})]
        s=self.e.scenario(boards=[['item'],['hero']],ink=(0,1))
        s.active=1
        s=self.e.step(s,{'kind':'quest','source':2})
        self.assertEqual(s.players[1].lore,1)
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual((s.selection['owner'],s.selection['player']),(0,1))
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choice_pay','pay':False},{'kind':'vm_choice_pay','pay':True}])
        with self.assertRaises((AssertionError,ValueError)):
            self.e.step(s,{'kind':'end'})
        s=self.e.step(s,{'kind':'vm_choice_pay','pay':True})
        self.assertEqual((s.players[0].lore,s.players[1].ready_ink),(0,0))
        self.assertIsNone(s.selection)

    def test_unless_payment_may_decline_and_cannot_spend_other_players_ink(self):
        self.e.cards['item']['effects']=[compile_effect({'type':'triggered','effect':'Whenever an opposing character quests, you gain 1 lore unless their player pays 1 ⬡.'})]
        s=self.e.scenario(boards=[['item'],['hero']],ink=(5,0))
        s.active=1
        s=self.e.step(s,{'kind':'quest','source':2})
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choice_pay','pay':False}])
        s=self.e.step(s,{'kind':'vm_choice_pay','pay':False})
        self.assertEqual((s.players[0].lore,s.players[0].ready_ink),(1,5))

    def test_chosen_payer_controls_payment_and_benefit_but_not_continuation(self):
        s=self.e.scenario(decks=[[],['hero','item']],ink=(0,1))
        s=self.program(s,'Chosen player may pay 1 ⬡ to draw a card.',continuation=[{'op':'lore','amount':2}])
        self.assertEqual(s.selection['player'],0)
        s=self.e.step(s,{'kind':'vm_choice_player','player':1})
        self.assertEqual(s.selection['player'],1)
        s=self.e.step(s,{'kind':'vm_choice_pay','pay':True})
        self.assertIsNone(s.selection)
        self.assertEqual(s.players[1].hand,['hero'])
        self.assertEqual((s.players[0].lore,s.players[1].lore),(2,0))
        self.assertEqual(s.players[1].ready_ink,0)

    def test_ink_drop_payment_is_owned_by_payer_and_queues_removal_trigger(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you remove 1 or more ink drops, gain 1 lore.'})]
        self.assertIsNotNone(self.e.cards['hero']['effects'][0])
        s=self.e.scenario(boards=[[],['hero']])
        s.players[1].ink_drops=1
        s=self.program(s,'Each opponent may pay 1 ⬡ to gain 2 lore.',continuation=[{'op':'lore','amount':3}])
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choice_pay','pay':False},{'kind':'vm_choice_pay','pay':True,'drops':1}])
        s=self.e.step(s,{'kind':'vm_choice_pay','pay':True,'drops':1})
        self.assertEqual((s.players[0].lore,s.players[1].lore,s.players[1].ink_drops),(3,2,0))
        self.assertEqual(len(s.bag),1)
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual(s.players[1].lore,3)

    def test_payer_draw_then_discard_uses_payers_new_hand(self):
        s=self.e.scenario(decks=[[],['hero','item']],ink=(0,1))
        s=self.program(s,'Each opponent may pay 1 ⬡ to draw 2 cards, then choose and discard a card.',continuation=[{'op':'lore','amount':1}])
        s=self.e.step(s,{'kind':'vm_choice_pay','pay':True})
        self.assertEqual((s.selection['kind'],s.selection['player']),('discard',1))
        self.assertEqual(s.players[1].hand,['hero','item'])
        self.assertEqual(s.players[0].lore,0)
        s=self.e.step(s,{'kind':'discard_choice','indices':[1]})
        self.assertEqual(s.players[1].hand,['hero'])
        self.assertEqual(s.players[1].discard,['item'])
        self.assertEqual(s.players[0].lore,1)

    def test_hades_refusal_draws_for_ability_owner(self):
        self.action("Choose an opposing character. If you do, draw 2 cards unless that character's player puts that card on the bottom of their deck.")
        s=self.e.scenario(hands=[['action'],[]],boards=[[],['hero']],decks=[['item','song'],[]])
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choice_target','target':1}])
        s=self.e.step(s,{'kind':'vm_choice_target','target':1})
        self.assertEqual((s.selection['owner'],s.selection['player']),(0,1))
        s=self.e.step(s,{'kind':'vm_choice_bottom','accept':False})
        self.assertEqual(s.players[0].hand,['item','song'])
        self.assertEqual(s.players[1].board[0].card,'hero')
        self.assertEqual(s.players[0].discard,['action'])

    def test_hades_bottom_moves_whole_stack_with_opponent_order_and_no_draw(self):
        self.action("Choose an opposing character. If you do, draw 2 cards unless that character's player puts that card on the bottom of their deck.")
        s=self.e.scenario(hands=[['action'],[]],boards=[[],[{'card':'shift','under':[{'card':'hero','faceup':True}]}]],decks=[['item','song'],['other']])
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_choice_target','target':1})
        s=self.e.step(s,{'kind':'vm_choice_bottom','accept':True})
        self.assertEqual(s.selection['player'],1)
        self.assertFalse(s.players[1].board)
        self.assertEqual(len(s.limbo),2)
        s=self.e.step(s,{'kind':'vm_order','index':1})
        s=self.e.step(s,{'kind':'vm_order','index':0})
        self.assertEqual(s.players[1].deck,['other','hero','shift'])
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.players[0].discard,['action'])

    def test_hades_ward_prevents_the_choice_and_therefore_the_draw(self):
        self.e.cards['hero']['keywords']={'Ward':1}
        self.action("Choose an opposing character. If you do, draw 2 cards unless that character's player puts that card on the bottom of their deck.")
        s=self.e.scenario(hands=[['action'],[]],boards=[[],['hero']],decks=[['item','song'],[]])
        s=self.play(s)
        self.assertIsNone(s.selection)
        self.assertEqual(s.players[0].drawn,0)

    def test_megara_discard_or_banish_requires_one_available_branch(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'When you play this character, choose and discard a card or banish this character.'})]
        s=self.e.scenario(hands=[['hero','item'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choice_discard','index':0},{'kind':'vm_choice_banish'}])
        discarded=self.e.step(s,{'kind':'vm_choice_discard','index':0})
        self.assertEqual(discarded.players[0].discard,['item'])
        self.assertEqual(discarded.players[0].board[0].card,'hero')
        banished=self.e.step(s,{'kind':'vm_choice_banish'})
        self.assertEqual(banished.players[0].hand,['item'])
        self.assertEqual(banished.players[0].discard,['hero'])
        self.assertFalse(banished.players[0].board)

    def test_empty_hand_forces_banish_and_missing_source_cannot_banish_replacement(self):
        s=self.e.scenario(boards=[['hero'],[]],decks=[['shift'],[]])
        s=self.program(s,'Choose and discard a card or banish him.',source=1)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choice_banish'}])
        original=s.players[0].board[0].card
        s.players[0].board[0].under=[{'card':original,'faceup':True}]
        s.players[0].board[0].card=s.players[0].deck.pop()
        s.players[0].hand.append(s.players[0].board[0].under.pop()['card'])
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choice_discard','index':0}])
        s=self.e.step(s,{'kind':'vm_choice_discard','index':0})
        self.assertEqual(s.players[0].board[0].card,'shift')
        self.assertEqual(s.players[0].discard,['hero'])

    def test_opponent_chooses_discard_or_refusal_and_hidden_cards_stay_private(self):
        self.action("Each opponent may choose and discard a card. For each opponent who doesn't, get 1 ink drop.")
        s=self.e.scenario(hands=[['action'],['hero','item']])
        s=self.play(s)
        self.assertEqual((s.selection['owner'],s.selection['player']),(0,1))
        observation=self.e.observation(s,0)
        self.assertIsNone(observation['players'][1]['hand'])
        self.assertEqual(observation['players'][1]['hand_size'],2)
        self.assertNotIn('indices',observation['selection'])
        self.assertNotIn('hero',json.dumps(observation['selection']))
        discarded=self.e.step(s,{'kind':'vm_choice_discard','index':1})
        self.assertEqual(discarded.players[1].discard,['item'])
        self.assertEqual(discarded.players[0].ink_drops,0)
        refused=self.e.step(s,{'kind':'vm_choice_refuse'})
        self.assertEqual(refused.players[1].hand,['hero','item'])
        self.assertEqual(refused.players[0].ink_drops,1)

    def test_empty_opponent_hand_only_refuses_and_incomplete_payment_gives_no_reward(self):
        s=self.e.scenario()
        s=self.program(s,"Each opponent may choose and discard a card. For each opponent who doesn't, get 1 ink drop.")
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choice_refuse'}])
        s=self.e.step(s,{'kind':'vm_choice_refuse'})
        self.assertEqual(s.players[0].ink_drops,1)
        s=self.program(s,'Each opponent may pay 2 ⬡ to draw a card.')
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choice_pay','pay':False}])
        s=self.e.step(s,{'kind':'vm_choice_pay','pay':False})
        self.assertEqual(s.players[1].drawn,0)

    def test_each_player_chooses_own_inkwell_cards_active_player_first(self):
        s=self.e.scenario(decks=[['item','hero'],['song']],ink=(1,1))
        for player in s.players:
            player.discard.extend(player.deck);player.deck=[]
        s.active=1
        s=self.program(s,'Each player may put up to 5 cards from their discard into their inkwell facedown and exerted.',owner=0,continuation=[{'op':'lore','amount':2}])
        self.assertEqual(s.selection['player'],1)
        s=self.e.step(s,{'kind':'vm_zone_pick','index':0})
        self.assertEqual(s.selection['player'],0)
        s=self.e.step(s,{'kind':'vm_zone_finish'})
        self.assertEqual(s.players[1].inkwell[-1],'song')
        self.assertEqual(s.players[0].discard,['item','hero'])
        self.assertEqual([p.ready_ink for p in s.players],[1,1])
        self.assertEqual([p.lore for p in s.players],[2,0])
        self.assertTrue(any(r['event']=='discard_left' and r['player']==1 for r in s.history))

    def test_rc_tax_blocks_quest_and_challenge_until_payable(self):
        self.e.cards['hero']['statics']=[compile_choice({'type':'static','effect':"This character can't quest or challenge unless you pay 1 ⬡. (You pay this cost each time.)"})]
        self.e.cards['hero']['keywords']={'Reckless':1}
        s=self.e.scenario(boards=[['hero'],[{'card':'other','ready':False}]])
        actions=self.e.legal_actions(s)
        self.assertFalse(any(a['kind'] in {'quest','challenge'} for a in actions))
        self.assertIn({'kind':'end'},actions)
        with self.assertRaises((AssertionError,ValueError)):
            self.e.step(s,{'kind':'challenge','source':1,'target':2})
        s.players[0].ink_drops=1
        self.assertIn({'kind':'challenge','source':1,'target':2,'drops':1},self.e.legal_actions(s))
        self.assertNotIn({'kind':'end'},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2,'drops':1})
        self.assertEqual(s.players[0].ink_drops,0)
        self.assertEqual(s.players[1].board[0].damage,2)

    def test_rc_quest_payment_precedes_lore_calculation(self):
        tax=compile_choice({'type':'static','effect':"This character can't quest or challenge unless you pay 1 ⬡."})
        bonus=compile_effect({'type':'static','effect':'While you have an ink drop, this character gets +2 ◊.'})
        self.assertIsNotNone(bonus)
        self.e.cards['hero']['statics']=[tax,bonus]
        s=self.e.scenario(boards=[['hero'],[]])
        s.players[0].ink_drops=1
        self.assertEqual(self.e.stat(s.players[0].board[0],'lore',s),3)
        self.assertEqual([a for a in self.e.legal_actions(s) if a['kind']=='quest'],[{'kind':'quest','source':1,'drops':1}])
        s=self.e.step(s,{'kind':'quest','source':1,'drops':1})
        self.assertEqual((s.players[0].lore,s.players[0].ink_drops),(1,0))

    def test_linked_discard_only_advances_after_payment_and_uses_existing_damage_program(self):
        effect=compile_choice({'type':'action','effect':'Choose and discard a song card. If you do, draw 2 cards.'})
        self.assertIsNotNone(effect)
        self.assertEqual(effect['operations'][0]['op'],'discard_payment')
        s=self.e.scenario(hands=[['song'],[]],decks=[['hero','item'],[]])
        self.e._run_program(s,effect['operations'],0,None,{'success':True,'event':{}})
        self.assertEqual(s.players[0].drawn,0)
        s=self.e.step(s,{'kind':'vm_discard_payment','index':0})
        self.assertEqual(s.players[0].discard,['song'])
        self.assertEqual(s.players[0].hand,['hero','item'])
        s=self.e.scenario(hands=[['hero'],[]],decks=[['hero','item'],[]])
        self.e._run_program(s,effect['operations'],0,None,{'success':True,'event':{}})
        self.assertIsNone(s.selection)
        self.assertEqual(s.players[0].drawn,0)

    def test_triggered_lowercase_each_player_draw_uses_native_active_first_program(self):
        effect=compile_effect({'type':'triggered','effect':'When you play this character, each player draws a card.'})
        self.assertIsNotNone(effect)
        self.assertEqual(effect['operations'],[{'op':'draw_both','amount':1}])
        self.e.cards['hero']['effects']=[effect]
        self.e.cards['hero']['cost']=0
        s=self.e.scenario(hands=[['hero'],[]],decks=[['item'],['song']])
        s.active=1
        self.e.enter_played(s,0,s.players[0].hand.pop())
        self.e._check(s)
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual([p.hand for p in s.players],[['item'],['song']])
        self.assertEqual([r['player'] for r in s.history if r['event']=='draw'],[1,0])

    def test_queen_may_decline_or_draw_and_then_give_opponent_lore(self):
        self.action('You may draw a card. If you do, each opponent gains 2 lore.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertIn({'kind':'resolve_action','skip':True},self.e.legal_actions(s))
        declined=self.e.step(s,{'kind':'resolve_action','skip':True})
        self.assertEqual([p.lore for p in declined.players],[0,0])
        self.assertEqual(declined.players[0].drawn,0)
        accepted=self.e.step(s,{'kind':'resolve_action','target':None})
        self.assertEqual([p.lore for p in accepted.players],[0,2])
        self.assertEqual(accepted.players[0].hand,['hero'])

    def test_queen_incomplete_draw_does_not_unlock_lore_and_defers_deckout(self):
        self.action('You may draw a card. If you do, each opponent gains 2 lore.')
        s=self.e.scenario(hands=[['action'],[]])
        s=self.play(s)
        self.assertTrue(s.players[0].failed_draw)
        self.assertEqual([p.lore for p in s.players],[0,0])
        self.assertIsNone(s.winner)

    def test_laugh_canister_opponent_may_ramp_and_keeps_control_of_choice(self):
        self.action('Put the top card of your deck into your inkwell facedown and exerted. Chosen opponent may put the top card of their deck into their inkwell facedown and exerted.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero'],['song']],ink=(1,1))
        s=self.play(s)
        self.assertEqual(s.players[0].inkwell[-1],'hero')
        self.assertEqual((s.selection['owner'],s.selection['player']),(0,1))
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choice_optional','accept':False},{'kind':'vm_choice_optional','accept':True}])
        declined=self.e.step(s,{'kind':'vm_choice_optional','accept':False})
        self.assertEqual(declined.players[1].deck,['song'])
        self.assertEqual(len(declined.players[1].inkwell),1)
        accepted=self.e.step(s,{'kind':'vm_choice_optional','accept':True})
        self.assertEqual(accepted.players[1].inkwell[-1],'song')
        self.assertEqual([p.ready_ink for p in accepted.players],[1,1])
        self.assertEqual([p.drawn for p in accepted.players],[0,0])
        self.assertEqual(accepted.players[0].discard,['action'])

    def test_opponent_accepting_empty_ramp_never_creates_a_card(self):
        s=self.e.scenario()
        s=self.program(s,'Chosen opponent may put the top card of their deck into their inkwell facedown and exerted.',continuation=[{'op':'lore','amount':1}])
        s=self.e.step(s,{'kind':'vm_choice_optional','accept':True})
        self.assertEqual([len(p.inkwell) for p in s.players],[0,0])
        self.assertEqual([p.lore for p in s.players],[1,0])
        self.assertFalse(s.players[1].failed_draw)

    def test_hercules_recover_sees_the_whole_discarded_hand(self):
        self.action('You may discard your hand. If you do, return a card from your discard to your hand.')
        s=self.e.scenario(hands=[['action','hero','song'],[]])
        s=self.play(s)
        self.assertEqual(s.players[0].discard,['hero','song'])
        self.assertEqual(s.players[0].hand,[])
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_recover','index':0},{'kind':'vm_recover','index':1}])
        s=self.e.step(s,{'kind':'vm_recover','index':1})
        self.assertEqual(s.players[0].hand,['song'])
        self.assertEqual(s.players[0].discard,['hero','action'])
        self.assertEqual(len([r for r in s.history if r['event']=='discarded']),2)

    def test_hercules_may_accept_empty_hand_but_decline_never_recovers(self):
        self.action('You may discard your hand. If you do, return a card from your discard to your hand.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero'],[]])
        s.players[0].discard.append(s.players[0].deck.pop())
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        declined=self.e.step(s,{'kind':'resolve_action','skip':True})
        self.assertEqual(declined.players[0].hand,[])
        self.assertEqual(declined.players[0].discard,['hero','action'])
        accepted=self.e.step(s,{'kind':'resolve_action','target':None})
        self.assertEqual(self.e.legal_actions(accepted),[{'kind':'vm_recover','index':0}])
        accepted=self.e.step(accepted,{'kind':'vm_recover','index':0})
        self.assertEqual(accepted.players[0].hand,['hero'])
        self.assertEqual(accepted.players[0].discard,['action'])

    def test_launchpad_unless_named_character_is_checked_after_drawing(self):
        self.e.cards['hero'].update(base_name='Darkwing Duck',names=['Darkwing Duck'])
        self.action('Draw a card. Choose and discard a card unless you have a character named Darkwing Duck in play.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['song'],[]])
        s=self.play(s)
        self.assertEqual((s.selection['kind'],s.selection['player']),('discard',0))
        self.assertEqual(s.players[0].hand,['song'])
        s=self.e.step(s,{'kind':'discard_choice','indices':[0]})
        self.assertEqual(s.players[0].discard,['song','action'])
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],decks=[['song'],[]])
        s=self.play(s)
        self.assertIsNone(s.selection)
        self.assertEqual(s.players[0].hand,['song'])


if __name__=='__main__':
    unittest.main()
