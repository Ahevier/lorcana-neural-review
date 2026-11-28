"""Official 6.7/7.1 reveal, choice ordering, private-information fixtures."""
import unittest

import test_resolution
from engine import Engine
from reveal_rules import compile_reveal
from rules_catalog import compile_effect


class RevealRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def card(self,text):
        compiled=compile_reveal({'type':'action','effect':text})
        self.assertIsNotNone(compiled,text)
        self.e.cards['action']['effects']=[compiled]

    def play(self,s):
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_7_1_reveal_does_not_move_card_and_every_player_sees_it(self):
        self.card("Reveal the top card of your deck. If it's a character card, you may put it into your hand. Otherwise, put it on the bottom of your deck.")
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item'],[]],ink=(2,0))
        s=self.play(s)
        self.assertEqual(s.players[0].deck,['hero','item'])
        self.assertEqual(s.players[0].hand,[])
        self.assertEqual(self.e.observation(s,1)['selection']['visible_cards'],['hero'])
        s=self.e.step(s,{'kind':'vm_reveal_take','index':0})
        self.assertEqual(s.players[0].hand,['hero'])
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.players[0].deck,['item'])

    def test_6_7_false_card_condition_uses_otherwise_branch(self):
        self.card("Reveal the top card of your deck. If it's a Hunny card, put it into your hand. Otherwise, put it on the bottom of your deck.")
        s=self.e.scenario(hands=[['action'],[]],decks=[['item','hero'],[]],ink=(2,0))
        s=self.play(s)
        self.assertEqual(s.players[0].deck,['hero','item'])
        self.assertEqual(s.players[0].hand,[])
        self.assertEqual(s.public_events[-1]['card'],'item')

    def test_6_1_optional_reveal_can_be_declined_before_identity_is_seen(self):
        self.card("You may reveal the top card of your deck. If it's a character card, you may put it into your hand. Otherwise, put it on the bottom of your deck.")
        s=self.e.scenario(hands=[['action'],[]],decks=[['item','hero'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        # The "may" is the reveal's own, not the whole effect's (6.1.4: "the choice applies only to that specific
        # effect; the others resolve as normal"; 6.2.5; unit declined_reveal): the action resolves, then its player
        # chooses, before the card is seen.
        s=self.e.step(s,{'kind':'resolve_action','target':None})
        s=self.e.step(s,{'kind':'vm_optional','accept':False})
        self.assertFalse(s.public_events)
        # Nothing was revealed, but "If it's a character card ... Otherwise, put it on the bottom of your deck." still
        # checks the top card: the item goes to the bottom (it used to stay on top).
        self.assertEqual(s.players[0].deck,['hero','item'])

    def test_7_1_private_look_reveals_only_card_selected_for_free_play(self):
        self.card('Look at the top 3 cards of your deck. You may reveal a song card with cost 2 or less and play it for free. Put the rest on the bottom of your deck in any order.')
        self.e.cards['song']['effects']=[{'trigger':'action','operations':[{'op':'lore','amount':1}],'optional':False,'cost':{},'alternative':None}]
        s=self.e.scenario(hands=[['action'],[]],decks=[['item','song','hero','other'],[]],ink=(2,0))
        s=self.play(s)
        self.assertEqual(self.e.observation(s,0)['selection']['visible_cards'],['item','song','hero'])
        self.assertIsNone(self.e.observation(s,1)['selection']['visible_cards'])
        self.assertFalse(s.public_events)
        s=self.e.step(s,{'kind':'vm_reveal_play','index':1,'exerted':False})
        self.assertEqual(s.public_events[-1]['card'],'song')
        self.assertEqual(s.players[0].lore,0)
        s=self.e.step(s,{'kind':'vm_reveal_order','index':1})
        s=self.e.step(s,{'kind':'vm_reveal_order','index':0})
        self.assertEqual(s.players[0].deck,['other','hero','item'])
        self.assertEqual(s.players[0].lore,0)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='resolve_action'))
        self.assertEqual(s.players[0].lore,1)
        self.assertEqual(s.players[0].discard,['action','song'])

    def test_6_7_reveal_all_matching_cards_is_not_optional_or_draw(self):
        self.card('Reveal the top 3 cards of your deck. Put revealed character cards into your hand. Put the rest on the bottom of your deck in any order.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item','other','song'],[]],ink=(2,0))
        s=self.play(s)
        self.assertEqual(s.players[0].hand,['hero','other'])
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual([e['card'] for e in s.public_events],['hero','item','other'])
        s=self.e.step(s,{'kind':'vm_reveal_order','index':0})
        self.assertEqual(s.players[0].deck,['song','item'])

    def test_6_7_dynamic_under_count_and_short_deck_do_as_much_as_possible(self):
        self.card('Reveal a number of cards from the top of your deck equal to the number of cards under him. Put all revealed character cards into your hand. Put the rest on the bottom of your deck in any order.')
        ability=self.e.cards['action']['effects'][0]
        ability['trigger']='quests'
        self.e.cards['hero']['effects']=[ability]
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'under':[{'card':'item','faceup':False}]*3}],[]],decks=[['other','song'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='resolve'))
        self.assertEqual(s.players[0].hand,['other'])
        self.assertEqual(len(s.public_events),2)
        s=self.e.step(s,{'kind':'vm_reveal_order','index':0})
        self.e.assert_invariants(s)

    def test_6_7_6_reveal_both_before_optional_hand_choices_and_ties_take_both(self):
        self.card("Each player reveals the top card of their deck. Put the card with the highest cost revealed this way, or each card tied for highest cost, into its player's hand. Put the rest on the bottom of their players' decks.")
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero'],['item']],ink=(2,0))
        s=self.play(s)
        self.assertEqual(s.players[0].hand,['hero'])
        self.assertEqual(s.players[1].hand,['item'])
        self.assertEqual(len(s.public_events),2)
        self.assertEqual([p.drawn for p in s.players],[0,0])

    def test_7_1_chosen_player_look_is_private_to_ability_controller(self):
        self.card("Look at the top card of chosen player's deck. Put it on either the top or the bottom of their deck.")
        s=self.e.scenario(hands=[['action'],[]],decks=[[],['hero','item']],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_reveal_player','player':1})
        self.assertEqual(self.e.observation(s,0)['selection']['visible_cards'],['hero'])
        self.assertIsNone(self.e.observation(s,1)['selection']['visible_cards'])
        s=self.e.step(s,{'kind':'vm_reveal_place','destination':'bottom'})
        self.assertEqual(s.players[1].deck,['item','hero'])

    def test_6_7_look_one_then_put_other_into_exerted_inkwell(self):
        self.card('Look at the top 2 cards of your deck. Put one into your hand and the other into your inkwell facedown and exerted.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_reveal_take','index':1})
        s=self.e.step(s,{'kind':'vm_reveal_order','index':0})
        self.assertEqual(s.players[0].hand,['item'])
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(s.players[0].inkwell[-1],'hero')
        self.assertEqual(s.players[0].drawn,0)
        self.assertFalse(s.public_events)

    def test_unknown_tail_and_unknown_filter_rejected(self):
        for text in ["Reveal the top card of your deck. If it's a Dragon or a god, put it into your hand. Otherwise, put it on the bottom of your deck.",
                     "Reveal the top card of your deck. If it's a character card, put it into your hand. Otherwise, put it on the bottom of your deck. Win the game."]:
            self.assertIsNone(compile_reveal({'type':'action','effect':text}))

    def test_7_1_private_hand_look_does_not_reveal_to_other_player(self):
        self.card("Look at chosen opponent's hand.")
        s=self.e.scenario(hands=[['action'],['hero','item']],ink=(2,0))
        s=self.play(s)
        self.assertEqual(self.e.observation(s,0)['selection']['visible_cards'],['hero','item'])
        self.assertIsNone(self.e.observation(s,1)['selection']['visible_cards'])
        self.assertFalse(s.public_events)
        s=self.e.step(s,{'kind':'vm_reveal_done'})
        self.assertEqual(s.players[1].hand,['hero','item'])

    def test_7_1_revealed_hand_filter_and_discard_control_are_explicit(self):
        self.card('Chosen opponent reveals their hand and discards a song card of your choice.')
        s=self.e.scenario(hands=[['action'],['hero','song','item']],ink=(2,0))
        s=self.play(s)
        self.assertEqual(s.selection['player'],0)
        self.assertEqual(self.e.observation(s,1)['selection']['visible_cards'],['hero','song','item'])
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_reveal_hand_discard','index':1}])
        s=self.e.step(s,{'kind':'vm_reveal_hand_discard','index':1})
        self.assertEqual(s.players[1].hand,['hero','item'])
        self.assertEqual(s.players[1].discard,['song'])
        self.assertTrue(any(r['event']=='discarded' and r['player']==1 for r in s.history))

    def test_6_7_opponent_controls_their_choice_after_revealing_hand(self):
        self.card('Chosen opponent reveals their hand and discards a non-character card of their choice.')
        s=self.e.scenario(hands=[['action'],['hero','song','item']],ink=(2,0))
        s=self.play(s)
        self.assertEqual(s.selection['player'],1)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_reveal_hand_discard','index':1},{'kind':'vm_reveal_hand_discard','index':2}])
        s=self.e.step(s,{'kind':'vm_reveal_hand_discard','index':2})
        self.assertEqual(s.players[1].discard,['item'])

    def test_7_1_4_private_search_can_fail_to_find_matching_card(self):
        self.e.cards['hero']['classifications']=['Hunny']
        self.card('Search your deck for a Hunny card, reveal it, and put it in your hand. If you do, shuffle your deck.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item'],[]],ink=(2,0))
        s=self.play(s)
        self.assertEqual(self.e.observation(s,0)['selection']['visible_cards'],['hero','item'])
        self.assertIsNone(self.e.observation(s,1)['selection']['visible_cards'])
        self.assertIn({'kind':'vm_reveal_search_fail'},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'vm_reveal_search_fail'})
        self.assertEqual(s.players[0].hand,[])
        self.assertEqual(s.players[0].deck,['hero','item'])
        self.assertEqual(s.shuffle_counter,0)
        self.assertFalse(s.public_events)

    def test_7_1_search_reveals_and_shuffles_only_after_taking_card(self):
        self.e.cards['hero']['classifications']=['Hunny']
        self.card('Search your deck for a Hunny card, reveal it, and put it in your hand. If you do, shuffle your deck.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item','song'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_reveal_search_take','index':0})
        self.assertEqual(s.players[0].hand,['hero'])
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.shuffle_counter,1)
        self.assertEqual(s.public_events[-1]['card'],'hero')

    def test_6_7_name_is_selected_before_top_card_becomes_visible(self):
        self.card("Name a card, then reveal the top card of your deck. If it's the named card, put that card into your hand and gain 3 lore. Otherwise, put it on the top of your deck.")
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item'],[]],ink=(2,0))
        s=self.play(s)
        self.assertNotIn('visible_cards',self.e.observation(s,0)['selection'])
        self.assertFalse(s.public_events)
        s=self.e.step(s,{'kind':'vm_reveal_name','name':'hero'})
        self.assertEqual(s.players[0].hand,['hero'])
        self.assertEqual(s.players[0].lore,3)
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.public_events[0],{'event':'name_card','player':0,'name':'hero'})
        self.assertEqual(s.public_events[1]['card'],'hero')

    def test_6_7_wrong_name_leaves_revealed_card_on_top(self):
        self.card("Name a card, then reveal the top card of your deck. If it's the named card, put that card into your hand and gain 3 lore. Otherwise, put it on the top of your deck.")
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_reveal_name','name':'item'})
        self.assertEqual(s.players[0].hand,[])
        self.assertEqual(s.players[0].deck,['hero','item'])
        self.assertEqual(s.players[0].lore,0)

    def test_6_7_revealed_multicolor_cards_count_each_unique_ink_once(self):
        self.e.cards['hero']['colors']=['Amber']
        self.e.cards['item']['colors']=['Amber','Steel']
        self.card('Each player reveals the top card of their deck. Draw a card for each different ink type of cards revealed this way.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','song','other'],['item']],ink=(2,0))
        s=self.play(s)
        self.assertEqual(s.players[0].hand,['hero','song'])
        self.assertEqual(s.players[0].drawn,2)
        self.assertEqual(s.players[1].deck,['item'])
        self.assertEqual(len(s.public_events),2)

    def test_6_7_selected_top_card_is_not_accidentally_put_into_inkwell(self):
        self.card('Look at the top 2 cards of your deck. Put one on either the top or the bottom of your deck and the other into your inkwell facedown and exerted.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item','song'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_reveal_deck_either','index':1,'destination':'top'})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_reveal_order','index':1}])
        s=self.e.step(s,{'kind':'vm_reveal_order','index':1})
        self.assertEqual(s.players[0].deck,['item','song'])
        self.assertEqual(s.players[0].inkwell[-1],'hero')
        self.assertEqual(s.players[0].ready_ink,0)

    def test_6_7_matching_named_card_reveals_only_when_taken_and_gains_reward(self):
        self.e.cards['hero'].update(names=['Kevin'],base_name='Kevin')
        self.card("Look at the top card of your deck. If it's a character card named Kevin, you may reveal it and put it into your hand to gain 3 lore. Otherwise, put it on either the top or the bottom of your deck.")
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item'],[]],ink=(2,0))
        s=self.play(s)
        self.assertFalse(s.public_events)
        s=self.e.step(s,{'kind':'vm_reveal_take','index':0})
        self.assertEqual(s.players[0].hand,['hero'])
        self.assertEqual(s.players[0].lore,3)
        self.assertEqual(s.public_events[-1]['card'],'hero')

    def test_6_7_mandatory_take_two_requires_two_available_choices(self):
        self.card('Look at the top 7 cards of your deck. Put 2 into your hand. Put the rest on the bottom of your deck in any order.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item','song'],[]],ink=(2,0))
        s=self.play(s)
        self.assertNotIn({'kind':'vm_reveal_decline'},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'vm_reveal_take','index':1})
        self.assertEqual(s.selection['kind'],'reveal_take')
        self.assertNotIn({'kind':'vm_reveal_decline'},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'vm_reveal_take','index':1})
        s=self.e.step(s,{'kind':'vm_reveal_order','index':0})
        self.assertEqual(s.players[0].hand,['item','song'])
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.players[0].deck,['hero'])

    def test_6_7_mixed_quotas_allow_at_most_one_of_each_type(self):
        self.card('Look at the top 4 cards of your deck. You may reveal up to 1 character card and up to 1 item card and put them into your hand. Put the rest on the bottom of your deck in any order.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','other','item','song'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_reveal_take','index':0})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_reveal_take','index':1},{'kind':'vm_reveal_decline'}])
        s=self.e.step(s,{'kind':'vm_reveal_take','index':1})
        s=self.e.step(s,{'kind':'vm_reveal_order','index':1})
        s=self.e.step(s,{'kind':'vm_reveal_order','index':0})
        self.assertEqual(s.players[0].hand,['hero','item'])
        self.assertEqual([r['card'] for r in s.public_events],['hero','item'])

    def test_7_6_look_rest_discard_is_one_instruction_with_all_remaining_cards(self):
        self.card('Look at the top 3 cards of your deck. You may reveal a song card and put it into your hand. Put the rest into your discard.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','song','item','other'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_reveal_take','index':1})
        self.assertIsNone(s.selection)
        self.assertEqual(s.players[0].hand,['song'])
        self.assertEqual(s.players[0].discard,['hero','item','action'])
        self.assertEqual(s.players[0].deck,['other'])

    def ink_scenario(self):
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item','song'],[]])
        s.players[0].inkwell.extend(s.players[0].deck);s.players[0].deck=[]
        s.players[0].ready_ink=3
        return s

    def test_7_5_inkwell_faces_hidden_before_choice_and_after_look_only_opponent_hidden(self):
        self.card('You may look at the cards in your inkwell and then you may return one to your hand. If you do either, exert all cards in your inkwell.')
        s=self.play(self.ink_scenario())
        self.assertIsNone(self.e.observation(s,0)['selection']['visible_cards'])
        self.assertIsNone(self.e.observation(s,1)['selection']['visible_cards'])
        s=self.e.step(s,{'kind':'vm_reveal_inkwell_look','accept':True})
        self.assertEqual(self.e.observation(s,0)['selection']['visible_cards'],['hero','item','song'])
        self.assertIsNone(self.e.observation(s,1)['selection']['visible_cards'])
        s=self.e.step(s,{'kind':'vm_reveal_inkwell_finish'})
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(len(s.players[0].inkwell),3)
        self.assertFalse(s.public_events)

    def test_6_1_4_declining_both_inkwell_mays_preserves_ready_ink(self):
        self.card('You may look at the cards in your inkwell and then you may return one to your hand. If you do either, exert all cards in your inkwell.')
        s=self.play(self.ink_scenario())
        self.assertEqual(s.players[0].ready_ink,1)
        s=self.e.step(s,{'kind':'vm_reveal_inkwell_look','accept':False})
        self.assertIsNone(self.e.observation(s,0)['selection']['visible_cards'])
        s=self.e.step(s,{'kind':'vm_reveal_inkwell_finish'})
        self.assertEqual(s.players[0].ready_ink,1)
        self.assertEqual(len(s.players[0].inkwell),3)

    def test_6_1_4_return_without_look_is_blind_and_exerts_remaining_ink(self):
        self.card('You may look at the cards in your inkwell and then you may return one to your hand. If you do either, exert all cards in your inkwell.')
        s=self.play(self.ink_scenario())
        s=self.e.step(s,{'kind':'vm_reveal_inkwell_look','accept':False})
        s=self.e.step(s,{'kind':'vm_reveal_inkwell_take','index':2})
        self.assertEqual(s.players[0].hand,['song'])
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.players[0].inkwell,['hero','item'])
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertFalse(s.public_events)

    def test_6_7_top_of_looked_group_protected_from_bottom_reordering(self):
        self.card('Look at the top 4 cards of your deck. Put 1 on the top of your deck and the rest on the bottom in any order.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item','song','other','shift'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_reveal_take','index':2})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_reveal_order','index':1},{'kind':'vm_reveal_order','index':2},{'kind':'vm_reveal_order','index':3}])
        for index in [3,2,1]:
            s=self.e.step(s,{'kind':'vm_reveal_order','index':index})
        self.assertEqual(s.players[0].deck,['song','shift','other','item','hero'])

    def test_6_5_6_drop_self_replacement_changes_number_looked_at(self):
        self.card('Look at the top 2 cards of your deck, then put one into your hand and the rest on the bottom of your deck in any order. If you removed an ink drop to play this action, look at the top 5 cards of your deck instead.')
        initial=self.e.scenario(hands=[['action'],[]],decks=[['hero','other','item','song','shift'],[]],ink=(2,0))
        normal=self.play(initial)
        self.assertEqual(normal.selection['count'],2)
        initial.players[0].ink_drops=1
        paid=self.e.step(initial,{'kind':'play','index':0,'exerted':False,'drops':1})
        paid=self.e.step(paid,next(a for a in self.e.legal_actions(paid) if not a.get('skip')))
        self.assertEqual(paid.selection['count'],5)
        self.assertIn({'kind':'vm_reveal_take','index':4},self.e.legal_actions(paid))
        self.assertIsNone(self.e.observation(paid,1)['selection']['visible_cards'])

    def test_6_7_three_way_partition_places_distinct_cards_in_each_destination(self):
        self.card('Look at the top 3 cards of your deck. Put one into your inkwell facedown and exerted, one on the top of your deck, and one on the bottom of your deck.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item','song','other'],[]],ink=(2,0))
        s=self.play(s)
        self.assertEqual(self.e.observation(s,0)['selection']['visible_cards'],['hero','item','song'])
        self.assertIsNone(self.e.observation(s,1)['selection']['visible_cards'])
        s=self.e.step(s,{'kind':'vm_reveal_partition','index':1})
        self.assertEqual(s.players[0].inkwell[-1],'item')
        self.assertEqual(s.players[0].ready_ink,0)
        s=self.e.step(s,{'kind':'vm_reveal_partition','index':1})
        self.assertEqual(s.players[0].deck,['song','other','hero'])
        self.assertFalse(s.public_events)
        self.e.assert_invariants(s)

    def test_6_7_partition_with_one_card_performs_only_possible_first_instruction(self):
        self.card('Look at the top 3 cards of your deck. Put one into your inkwell facedown and exerted, one on the top of your deck, and one on the bottom of your deck.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_reveal_partition','index':0})
        self.assertEqual(s.players[0].inkwell[-1],'hero')
        self.assertEqual(s.players[0].deck,[])
        self.assertEqual(s.players[0].hand,[])

    def test_6_7_independent_song_tail_uses_actual_singing_payment_fact(self):
        self.card('Look at the top 2 cards of your deck. Put one into your hand and the other into your inkwell facedown and exerted. If a character sang this song, your characters gain Ward until the start of your next turn.')
        self.e.cards['action']['song']=True
        initial=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],decks=[['item','song'],[]],ink=(2,0))
        paid=self.play(initial)
        paid=self.e.step(paid,{'kind':'vm_reveal_take','index':0})
        paid=self.e.step(paid,{'kind':'vm_reveal_order','index':0})
        self.assertNotIn('Ward',self.e.keywords(paid,paid.players[0].board[0]))
        sung=self.e.step(initial,{'kind':'sing','index':0,'source':1})
        sung=self.e.step(sung,next(a for a in self.e.legal_actions(sung) if not a.get('skip')))
        sung=self.e.step(sung,{'kind':'vm_reveal_take','index':0})
        sung=self.e.step(sung,{'kind':'vm_reveal_order','index':0})
        self.assertIn('Ward',self.e.keywords(sung,sung.players[0].board[0]))
        self.assertEqual(sung.players[0].ready_ink,2)
        self.assertEqual(len(sung.players[0].inkwell),3)

    def test_7_1_entire_hand_revealed_before_all_noncharacters_discard(self):
        self.card('Chosen opponent reveals their hand and discards each non-character card revealed this way.')
        s=self.e.scenario(hands=[['action'],['hero','item','song','other']],ink=(2,0))
        s=self.play(s)
        self.assertEqual(s.players[1].hand,['hero','other'])
        self.assertEqual(s.players[1].discard,['item','song'])
        self.assertEqual([r['card'] for r in s.public_events],['hero','item','song','other'])
        self.assertEqual([r['card'] for r in s.history if r['event']=='discarded'],['item','song'])
        self.assertIsNone(s.selection)

    def test_7_1_4_failed_private_search_still_shuffles_and_checks_independent_tail(self):
        ability=compile_effect({'type':'action','effect':"Search your deck for a Princess character card, reveal that card to all players, and put it into your hand. Then, shuffle your deck. If you have 2 or more Seven Dwarfs characters in play, draw 2 cards and gain 2 lore."})
        self.assertIsNotNone(ability)
        self.e.cards['action']['effects']=[ability]
        self.e.cards['hero']['classifications']=['Princess']
        self.e.cards['other']['classifications']=['Seven Dwarfs']
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item','song'],[]],boards=[['other','other'],[]],ink=(2,0))
        s=self.play(s)
        self.assertIn({'kind':'vm_reveal_search_take','index':0},self.e.legal_actions(s))
        self.assertIsNone(self.e.observation(s,1)['selection']['visible_cards'])
        s=self.e.step(s,{'kind':'vm_reveal_search_fail'})
        self.assertEqual(s.shuffle_counter,1)
        self.assertEqual((s.players[0].drawn,s.players[0].lore),(2,2))
        self.assertFalse(s.public_events)

    def test_search_reveal_is_public_but_taking_is_not_draw(self):
        ability=compile_effect({'type':'action','effect':'Search your deck for a Princess character card, reveal that card to all players, and put it into your hand. Then, shuffle your deck.'})
        self.assertIsNotNone(ability)
        self.e.cards['action']['effects']=[ability]
        self.e.cards['hero']['classifications']=['Princess']
        s=self.e.scenario(hands=[['action'],[]],decks=[['item','hero','song'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_reveal_search_take','index':1})
        self.assertEqual(s.players[0].hand,['hero'])
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.shuffle_counter,1)
        self.assertEqual(s.public_events,[{'event':'reveal','player':0,'card':'hero'}])

    def test_name_pair_reveals_only_chosen_hand_card_and_matches_dual_printed_names(self):
        ability=compile_effect({'type':'triggered','effect':'Whenever this character quests, you may choose another character and reveal a character card in your hand. If they have the same name, draw a card.'})
        self.assertIsNotNone(ability)
        self.e.cards['hero']['effects']=[ability]
        self.e.cards['other']['base_name']='Flynn Rider'
        self.e.cards['shift']['base_name']='Rapunzel & Flynn Rider'
        s=self.e.scenario(hands=[['shift','item'],[]],boards=[['hero','other'],[]],decks=[['song'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_reveal_character','target':2}])
        s=self.e.step(s,{'kind':'vm_reveal_character','target':2})
        self.assertIsNone(self.e.observation(s,1)['selection']['visible_cards'])
        s=self.e.step(s,{'kind':'vm_reveal_name_pair','index':0})
        self.assertEqual(s.players[0].hand,['shift','item','song'])
        self.assertEqual(s.public_events,[{'event':'reveal','player':0,'card':'shift'}])
        self.assertEqual(s.players[0].drawn,1)

    def test_name_pair_shift_alias_does_not_change_printed_card_name(self):
        self.card('Choose another character and reveal a character card in your hand. If they have the same name, draw a card.')
        self.e.cards['other']['base_name']='Flynn Rider'
        self.e.cards['shift'].update(names=['Flynn Rider'],shift_names=['Flynn Rider'],base_name='Morph')
        s=self.e.scenario(hands=[['action','shift'],[]],boards=[['other'],[]],decks=[['song'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_reveal_character','target':1})
        s=self.e.step(s,{'kind':'vm_reveal_name_pair','index':0})
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.players[0].hand,['shift'])

    def test_prophetic_vision_miss_or_declined_action_performs_bottom_lore_branch(self):
        text="Shuffle your deck, then reveal the top card. If it's an action card, you may play it for free. Otherwise, put it on the bottom of your deck, then each opponent loses 1 lore and you gain 1 lore."
        self.card(text)
        miss=self.e.scenario(hands=[['action'],[]],decks=[['hero'],[]],ink=(2,0),lore=(0,4))
        miss=self.play(miss)
        self.assertEqual([p.lore for p in miss.players],[1,3])
        self.assertEqual(miss.players[0].deck,['hero'])
        declined=self.e.scenario(hands=[['action'],[]],decks=[['song'],[]],ink=(2,0),lore=(0,4))
        declined=self.play(declined)
        self.assertEqual([p.lore for p in declined.players],[0,4])
        declined=self.e.step(declined,{'kind':'vm_reveal_decline'})
        self.assertEqual([p.lore for p in declined.players],[1,3])
        self.assertEqual(declined.players[0].deck,['song'])

    def test_prophetic_vision_played_action_gets_free_effect_without_otherwise_lore(self):
        self.card("Shuffle your deck, then reveal the top card. If it's an action card, you may play it for free. Otherwise, put it on the bottom of your deck, then each opponent loses 1 lore and you gain 1 lore.")
        self.e.cards['song']['effects']=[compile_effect({'type':'action','effect':'Gain 2 lore.'})]
        s=self.e.scenario(hands=[['action'],[]],decks=[['song'],[]],ink=(2,0),lore=(0,4))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_reveal_play','exerted':False})
        self.assertEqual([p.lore for p in s.players],[0,4])
        self.assertEqual(s.pending[0]['card'],'song')
        s=self.e.step(s,{'kind':'resolve_action','target':None})
        self.assertEqual([p.lore for p in s.players],[2,4])

    def test_prophetic_vision_empty_deck_does_possible_otherwise_lore_instruction(self):
        self.card("Shuffle your deck, then reveal the top card. If it's an action card, you may play it for free. Otherwise, put it on the bottom of your deck, then each opponent loses 1 lore and you gain 1 lore.")
        s=self.e.scenario(hands=[['action'],[]],ink=(2,0),lore=(0,4))
        s=self.play(s)
        self.assertEqual([p.lore for p in s.players],[1,3])
        self.assertFalse(s.public_events)

    def test_lets_get_dangerous_reveals_both_before_owner_controlled_free_plays(self):
        self.card("Each player shuffles their deck and then reveals the top card. Each player who reveals a character card may play that character for free. Otherwise, put the revealed cards on the bottom of their player's deck.")
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero'],['other']],ink=(2,0))
        s=self.play(s)
        self.assertEqual([r['card'] for r in s.public_events],['hero','other'])
        self.assertEqual(s.shuffle_counter,2)
        self.assertEqual(s.selection['player'],0)
        s=self.e.step(s,{'kind':'vm_reveal_play','exerted':False})
        self.assertEqual(s.selection['player'],1)
        self.assertEqual(s.players[0].board[0].card,'hero')
        s=self.e.step(s,{'kind':'vm_reveal_play','exerted':False})
        self.assertEqual(s.players[1].board[0].card,'other')
        self.assertEqual(s.players[1].ready_ink,0)

    def test_lets_get_dangerous_declined_revealed_character_goes_bottom(self):
        self.card("Each player shuffles their deck and then reveals the top card. Each player who reveals a character card may play that character for free. Otherwise, put the revealed cards on the bottom of their player's deck.")
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','other'],[]],ink=(2,0))
        s=self.play(s)
        revealed=s.public_events[0]['card']
        s=self.e.step(s,{'kind':'vm_reveal_decline'})
        self.assertEqual(s.players[0].deck[-1],revealed)
        self.assertFalse(s.players[0].board)


if __name__=='__main__':
    unittest.main()
