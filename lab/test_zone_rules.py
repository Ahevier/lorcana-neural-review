"""Official physical-reference, hidden-order, and exact zone-choice fixtures."""
import unittest

import test_resolution
from rules_catalog import compile_effect
from zone_rules import compile_zone


class ZoneRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def card(self,text):
        program=compile_zone({'type':'action','effect':text})
        self.assertIsNotNone(program,text)
        self.e.cards['action']['effects']=[program]

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip') and not a.get('alternative')))

    def play(self,s):
        return self.resolve(self.e.step(s,{'kind':'play','index':0,'exerted':False}))

    def test_6_1_5_1_accepting_zero_cards_draws_nothing_as_declining_may_does(self):
        # Decision 10 (engine-rs/docs/RULES-DECISIONS.md section 14): putting 0 cards on the bottom moves no
        # card, so [A] wasn't done (6.1.1) and the draw doesn't happen (6.1.5.1 and its Example B).
        # This test used to pin the rejected reading: accepting and putting 0 cards drew 1.
        self.card('You may put any number of cards from your hand on the bottom of your deck in any order. If you do, draw that number of cards plus 1.')
        s=self.e.scenario(hands=[['action','hero'],[]],decks=[['item','song'],[]],ink=(2,0))
        skipped=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        skipped=self.e.step(skipped,{'kind':'resolve_action','skip':True})
        self.assertEqual(skipped.players[0].hand,['hero'])
        self.assertEqual(skipped.players[0].drawn,0)
        accepted=self.play(s)
        accepted=self.e.step(accepted,{'kind':'vm_zone_finish'})
        self.assertEqual(accepted.players[0].hand,['hero'])
        self.assertEqual(accepted.players[0].deck,['item','song'])
        self.assertEqual(accepted.players[0].drawn,0)
        self.assertFalse(accepted.public_events)

    def test_7_2_hand_bottom_order_is_private_and_reward_uses_selected_count(self):
        self.card('You may put any number of cards from your hand on the bottom of your deck in any order. If you do, draw that number of cards plus 1.')
        s=self.e.scenario(hands=[['action','hero','item'],[]],decks=[['song','other'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_zone_bottom','index':1})
        s=self.e.step(s,{'kind':'vm_zone_bottom','index':0})
        self.assertNotIn('visible_cards',self.e.observation(s,1)['selection'])
        s=self.e.step(s,{'kind':'vm_zone_finish'})
        self.assertEqual(s.players[0].hand,['song','other','item'])
        self.assertEqual(s.players[0].deck,['hero'])
        self.assertEqual(s.players[0].drawn,3)
        self.assertFalse(s.public_events)

    def test_6_1_11_played_this_turn_matches_physical_copy_not_same_name(self):
        self.card('Return a song card you played this turn with cost 3 or less from your discard to your hand.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['song','song'],[]],ink=(2,0))
        old,played=s.players[0].deck;s.players[0].deck=[]
        s.players[0].discard.extend([old,played])
        self.e._emit(s,'played',0,card=played,paid=2)
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_zone_pick','index':1}])
        s=self.e.step(s,{'kind':'vm_zone_pick','index':1})
        self.assertEqual(s.players[0].hand[0].instance,played.instance)
        self.assertEqual(s.players[0].discard[0].instance,old.instance)

    def test_7_1_native_discard_stat_does_not_receive_in_play_aura(self):
        self.e.cards['hero']['willpower']=3
        self.e.cards['other']['willpower']=4
        self.e.cards['item']['statics']=[compile_effect({'type':'static','effect':'Your characters get +3 ⛉.'})]
        self.card('Return a character card with 4 ⛉ or more from your discard to your hand.')
        s=self.e.scenario(hands=[['action'],[]],boards=[['item'],[]],decks=[['hero','other'],[]],ink=(2,0))
        s.players[0].discard.extend(s.players[0].deck);s.players[0].deck=[]
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_zone_pick','index':1}])
        s=self.e.step(s,{'kind':'vm_zone_pick','index':1})
        self.assertEqual(s.players[0].hand,['other'])

    def test_7_2_public_discard_bottom_order_is_reported_to_both_players(self):
        self.card("Put up to 2 cards from chosen player's discard on the bottom of their deck in any order.")
        s=self.e.scenario(hands=[['action'],[]],decks=[[],['hero','item','song']],ink=(2,0))
        s.players[1].discard.extend(s.players[1].deck);s.players[1].deck=[]
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_zone_player','player':1})
        s=self.e.step(s,{'kind':'vm_zone_pick','index':1})
        s=self.e.step(s,{'kind':'vm_zone_pick','index':0})
        self.assertEqual(s.players[1].deck,['item','hero'])
        self.assertEqual(s.players[1].discard,['song'])
        self.assertEqual(s.public_events[-1],{'event':'known_bottom_order','player':1,'cards':['item','hero']})

    def test_7_1_up_to_can_choose_zero_from_public_discard(self):
        self.card("Put up to 2 cards from chosen player's discard on the bottom of their deck in any order.")
        s=self.e.scenario(hands=[['action'],[]],decks=[[],['hero']],ink=(2,0))
        s.players[1].discard.extend(s.players[1].deck);s.players[1].deck=[]
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_zone_player','player':1})
        s=self.e.step(s,{'kind':'vm_zone_finish'})
        self.assertEqual(s.players[1].discard,['hero'])
        self.assertEqual(s.players[1].deck,[])

    def test_6_1_11_under_transfer_takes_only_departed_stack_physical_cards(self):
        for suffix,faceup in [(' facedown',False),('',True)]:
            with self.subTest(suffix=suffix):
                self.e.cards['other']['strength']=7
                self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'When this character is banished in a challenge, you may put all cards that were under him under another chosen character or location of yours'+suffix+'.'})]
                s=self.e.scenario(boards=[['other'],[{'card':'hero','ready':False,'under':[{'card':'item','faceup':False},{'card':'song','faceup':False}]},'other']],decks=[[],['item']])
                duplicate=s.players[1].deck.pop();s.players[1].discard.append(duplicate)
                instances=[u['card'].instance for u in s.players[1].board[0].under]
                s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
                s=self.resolve(s)
                s=self.e.step(s,{'kind':'vm_zone_target','target':3})
                for instance in reversed(instances):
                    action=next(a for a in self.e.legal_actions(s) if s.players[1].discard[a['index']].instance==instance)
                    s=self.e.step(s,action)
                target=s.players[1].board[0]
                self.assertEqual([u['card'].instance for u in target.under],list(reversed(instances)))
                self.assertTrue(all(u['faceup']==faceup for u in target.under))
                self.assertEqual(s.players[1].discard[0].instance,duplicate.instance)
                self.e.assert_invariants(s)

    def test_7_2_source_stack_to_top_keeps_hidden_cards_hidden_and_chooses_order(self):
        ability=compile_zone({'type':'action','effect':'Put this card on the top of your deck.'})
        ability['trigger']='quests'
        self.e.cards['hero']['effects']=[ability]
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'under':[{'card':'item','faceup':True},{'card':'song','faceup':False}]}],[]],decks=[['other'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        s=self.resolve(s)
        self.assertEqual(self.e.observation(s,0)['selection']['visible_cards'],['hero','item',None])
        self.assertEqual(self.e.observation(s,1)['selection']['visible_cards'],['hero','item',None])
        s=self.e.step(s,{'kind':'vm_zone_stack_order','index':2})
        s=self.e.step(s,{'kind':'vm_zone_stack_order','index':1})
        s=self.e.step(s,{'kind':'vm_zone_stack_order','index':0})
        self.assertEqual(s.players[0].deck,['song','item','hero','other'])
        self.assertFalse(s.players[0].board)
        self.e.assert_invariants(s)

    def test_7_6_source_discard_reference_does_not_select_duplicate(self):
        self.e.cards['other']['strength']=7
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'When this character is banished, put this card from your discard on the bottom of your deck.'})]
        s=self.e.scenario(boards=[['other'],[{'card':'hero','ready':False}]],decks=[[],['hero']])
        original=s.players[1].board[0].card
        duplicate=s.players[1].deck.pop();s.players[1].discard.append(duplicate)
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_zone_pick','index':1})
        self.assertEqual(s.players[1].deck[0].instance,original.instance)
        self.assertEqual(s.players[1].discard[0].instance,duplicate.instance)

    def test_6_7_bottom_draw_is_still_a_draw_for_trigger_and_count(self):
        self.card('Draw a card from the bottom of your deck.')
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you draw a card, gain 1 lore.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],decks=[['item','song'],[]],ink=(2,0))
        s=self.play(s)
        self.assertEqual(s.players[0].hand,['song'])
        self.assertEqual(s.players[0].deck,['item'])
        self.assertEqual(s.players[0].drawn,1)
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_6_1_5_1_empty_all_under_transfer_does_not_banish(self):
        # Decision 2 (engine-rs/docs/RULES-DECISIONS.md section 6): with no card under it, "put all cards
        # from under this location into your hand" moves no card, so [A] didn't happen (6.1.1) and
        # "If you do, banish this location" doesn't follow (6.1.5.1): accepting ends as declining
        # does. This test used to pin the rejected reading: accepting put the card in the discard.
        ability=compile_zone({'type':'action','effect':'You may put all cards from under this location into your hand. If you do, banish this location.'})
        ability['trigger']='quests'
        self.e.cards['hero']['effects']=[ability]
        initial=self.e.scenario(boards=[['hero'],[]])
        initial=self.e.step(initial,{'kind':'quest','source':1})
        skipped=self.e.step(initial,{'kind':'resolve','index':0,'skip':True})
        self.assertEqual(skipped.players[0].board[0].card,'hero')
        accepted=self.resolve(initial)
        self.assertEqual([b.card for b in accepted.players[0].board],['hero'])
        self.assertEqual(accepted.players[0].discard,[])
        self.assertEqual(accepted.players[0].hand,[])

    def test_6_1_5_missing_under_source_is_not_replaced_by_other_stack(self):
        ability=compile_zone({'type':'action','effect':'Put all cards from under this location into your hand. If you do, banish this location.'})
        ability['trigger']='quests'
        self.e.cards['hero']['effects']=[ability]
        s=self.e.scenario(boards=[['hero',{'card':'other','under':[{'card':'item','faceup':False}]}],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        self.e._remove(s,0,s.players[0].board[0],'discard')
        s=self.resolve(s)
        self.assertEqual(s.players[0].board[0].card,'other')
        self.assertEqual(len(s.players[0].board[0].under),1)
        self.assertEqual(s.players[0].hand,[])

    def test_6_1_5_inkwell_transfer_requires_a_card_before_drawing_reward(self):
        self.card('Put a card from your hand into your inkwell facedown to draw a card.')
        empty=self.e.scenario(hands=[['action'],[]],decks=[['song'],[]],ink=(2,0))
        empty=self.play(empty)
        self.assertEqual(empty.players[0].drawn,0)
        self.assertEqual(empty.players[0].inkwell.count('fixture:ink'),2)
        s=self.e.scenario(hands=[['action','hero'],[]],decks=[['song'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_zone_pick','index':0})
        self.assertEqual(s.players[0].inkwell[-1],'hero')
        self.assertEqual(s.players[0].ready_ink,1)
        self.assertEqual(s.players[0].hand,['song'])
        self.assertEqual(s.players[0].drawn,1)

    def test_6_1_5_recovery_reward_requires_actual_recovery(self):
        self.card('Return an item card from your discard to your hand. If you do, get 1 ink drop.')
        empty=self.e.scenario(hands=[['action'],[]],ink=(2,0))
        empty=self.play(empty)
        self.assertEqual(empty.players[0].ink_drops,0)
        s=self.e.scenario(hands=[['action'],[]],decks=[['item'],[]],ink=(2,0))
        s.players[0].discard.append(s.players[0].deck.pop())
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_zone_pick','index':0})
        self.assertEqual(s.players[0].hand,['item'])
        self.assertEqual(s.players[0].ink_drops,1)

    def test_7_6_mill_moves_only_available_deck_cards_and_is_not_draw_or_discard(self):
        self.card('Put the top 3 cards of your deck into your discard.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero','item'],[]],ink=(2,0))
        s=self.play(s)
        self.assertEqual(s.players[0].deck,[])
        self.assertEqual(s.players[0].discard,['hero','item','action'])
        self.assertEqual(s.players[0].drawn,0)
        entered=[r for r in s.history if r['event']=='discard_entered' and r['origin_zone']=='deck']
        self.assertEqual([r['card'] for r in entered],['hero','item'])
        self.assertFalse(any(r['event']=='discarded' for r in s.history))
        self.assertIsNone(s.winner)

    def test_6_7_milled_card_is_available_to_later_recovery_choice(self):
        self.card('Put the top 2 cards of your deck into your discard. Then, you may return an action card with cost 4 or less from your discard to your hand.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['song','hero'],[]],ink=(2,0))
        s=self.play(s)
        self.assertEqual(s.players[0].discard,['song','hero'])
        s=self.e.step(s,{'kind':'vm_optional','accept':True})
        s=self.e.step(s,{'kind':'vm_recover','index':0})
        self.assertEqual(s.players[0].hand,['song'])
        self.assertEqual(s.players[0].discard,['hero','action'])

    def test_6_1_2_later_damage_effect_counts_actual_prior_milled_items(self):
        self.card('Put the top 4 cards of your deck into your discard. You may deal 1 damage to chosen character for each item card put into your discard this way.')
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],['other']],decks=[['item','item','hero','song'],[]],ink=(2,0))
        s=self.play(s)
        self.assertEqual(s.players[0].discard,['item','item','hero','song'])
        self.assertEqual(s.selection['kind'],'optional')
        self.assertEqual(s.players[1].board[0].damage,0)
        s=self.e.step(s,{'kind':'vm_optional','accept':True})
        s=self.e.step(s,{'kind':'vm_target','target':2})
        self.assertEqual(s.players[1].board[0].damage,2)
        self.assertEqual(s.players[0].discard,['item','item','hero','song','action'])

    def test_7_2_random_under_bottom_does_not_reveal_hidden_cards_and_replays(self):
        self.card("Put all cards from under chosen character, item, or location on the bottom of their player's deck in a random order.")
        initial=self.e.scenario(hands=[['action'],[]],boards=[[],[{'card':'hero','under':[{'card':'item','faceup':False},{'card':'song','faceup':False}]}]],ink=(2,0))
        def execute(state):
            state=self.play(state)
            return self.e.step(state,{'kind':'vm_zone_permanent','target':1})
        first=execute(initial);second=execute(initial)
        self.assertEqual(first.key(),second.key())
        self.assertEqual(sorted(first.players[1].deck),['item','song'])
        self.assertEqual(first.players[1].board[0].under,[])
        self.assertFalse(first.public_events)
        self.assertNotIn('song',str(self.e.observation(first,0)))
        self.e.assert_invariants(first)

    def test_1_9_all_other_damage_moves_ignore_ward_resist_and_emit_removals(self):
        self.e.cards['other']['keywords']={'Ward':1,'Resist':5}
        self.card('Move all damage counters from all other characters to that character.')
        ability=self.e.cards['action']['effects'][0]
        self.e.cards['action']['effects']=[{'trigger':'action','operations':[{'op':'exert','selector':'character'},
                    {'op':'effect_block','operations':ability['operations']}],'optional':False,'cost':{},'alternative':None}]
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','damage':1}],[{'card':'other','damage':2},{'card':'hero','damage':1}]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(s.players[0].board[0].damage,4)
        self.assertTrue(all(b.damage==0 for b in s.players[1].board))
        removals=[r for r in s.history if r['event']=='healed']
        self.assertEqual(sorted(r['amount'] for r in removals),[1,2])

    def test_6_7_up_to_return_distinct_targets_depart_simultaneously(self):
        self.card("Return up to 2 chosen characters, items, or locations with cost 2 or less each to their player's hand.")
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever one of your other characters leaves play, gain 1 lore.'})]
        # The local listener is represented directly to test observer lifetime.
        self.e.cards['hero']['effects']=[{'trigger':'event','listen':{'events':['leaves'],'side':'own','other':True,'filter':{'type':'Character'}},'operations':[{'op':'lore','amount':1}],'optional':False,'cost':{},'alternative':None}]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero','other'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_zone_permanent','target':1})
        self.assertEqual(len(s.players[0].board),2)
        self.assertNotIn({'kind':'vm_zone_permanent','target':1},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'vm_zone_permanent','target':2})
        self.assertEqual(s.players[0].hand,['hero','other'])
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_7_2_mass_bottom_bypasses_ward_and_owner_orders_all_stacks_together(self):
        self.e.cards['other']['keywords']={'Ward':1}
        self.card("Put all opposing characters with 2 ¤ or less on the bottom of their players' decks in any order.")
        s=self.e.scenario(hands=[['action'],[]],boards=[[],[{'card':'hero','under':[{'card':'song','faceup':False}]},'other']],decks=[[],['item']],ink=(2,0))
        s=self.play(s)
        self.assertEqual(s.selection['player'],1)
        self.assertEqual(len(s.players[1].board),0)
        self.assertEqual(self.e.observation(s,0)['selection']['visible_cards'],['hero',None,'other'])
        for index in [2,1,0]:
            s=self.e.step(s,{'kind':'vm_zone_mass_order','index':index})
        self.assertEqual(s.players[1].deck,['item','other','song','hero'])
        self.e.assert_invariants(s)

    def test_7_5_required_two_selection_can_choose_highest_uid_first(self):
        self.card('Each player chooses 2 of their characters and puts them into their inkwell facedown and exerted.')
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero','other','shift'],['hero']],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_zone_permanent','target':3})
        self.assertIn({'kind':'vm_zone_permanent','target':1},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'vm_zone_permanent','target':1})
        self.assertEqual(s.selection['player'],1)
        s=self.e.step(s,{'kind':'vm_zone_permanent','target':4})
        self.assertEqual(s.players[0].inkwell[-2:],['shift','hero'])
        self.assertEqual(s.players[1].inkwell,['hero'])
        self.assertEqual(s.players[0].inked_count,0)
        self.assertEqual(s.players[1].ready_ink,0)

    def test_7_5_all_selected_under_cards_leave_before_ink_entry_triggers_observe(self):
        self.card('Put any number of cards from under your characters and locations into your inkwell facedown and exerted.')
        # Grant exists only while the character has at least one under-card.
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':"While there's a card under this character, this character gains “Whenever a card is put into your inkwell, gain 1 lore.”"})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','under':[{'card':'item','faceup':False},{'card':'song','faceup':False}]}],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_zone_under_ink','target':1,'index':0})
        s=self.e.step(s,{'kind':'vm_zone_under_ink','target':1,'index':1})
        self.assertEqual(len(s.players[0].board[0].under),2)
        self.assertNotIn('selected_under',self.e.observation(s,1)['selection'])
        s=self.e.step(s,{'kind':'vm_zone_finish'})
        self.assertEqual(s.players[0].inkwell[-2:],['item','song'])
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(len(s.bag),0)
        self.assertEqual(s.players[0].lore,0)
        self.assertFalse(s.public_events)

    def test_7_5_each_player_controls_own_up_to_discard_ramp_choice(self):
        self.card('Each player may put up to 5 cards from their discard into their inkwell facedown and exerted.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero'],['item']],ink=(2,0))
        for p in s.players:
            p.discard.extend(p.deck);p.deck=[]
        s=self.play(s)
        self.assertEqual(s.selection['player'],0)
        s=self.e.step(s,{'kind':'vm_zone_finish'})
        self.assertEqual(s.selection['player'],1)
        s=self.e.step(s,{'kind':'vm_zone_pick','index':0})
        self.assertEqual(s.players[0].discard,['hero','action'])
        self.assertEqual(s.players[1].discard,[])
        self.assertEqual(s.players[1].inkwell,['item'])
        self.assertEqual(s.players[1].ready_ink,0)

    def test_discard_bottom_count_reward_requires_entire_number(self):
        self.card('Put 3 item cards from your discard on the bottom of your deck in any order. If you do, deal 3 damage to chosen character.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['item','item'],[]],boards=[[],['hero']],ink=(2,0))
        s.players[0].discard.extend(s.players[0].deck);s.players[0].deck=[]
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_zone_pick','index':1})
        s=self.e.step(s,{'kind':'vm_zone_pick','index':0})
        self.assertIsNone(s.selection)
        self.assertEqual(s.players[1].board[0].damage,0)
        self.assertEqual(s.players[0].deck,['item','item'])

    def test_discard_bottom_reward_damage_target_chosen_after_complete_transfer(self):
        self.card('Put 3 item cards from your discard on the bottom of your deck in any order. If you do, deal 3 damage to chosen character.')
        s=self.e.scenario(hands=[['action'],[]],decks=[['item']*3,[]],boards=[[],['hero']],ink=(2,0))
        s.players[0].discard.extend(s.players[0].deck);s.players[0].deck=[]
        s=self.play(s)
        for index in (2,1,0):
            s=self.e.step(s,{'kind':'vm_zone_pick','index':index})
        self.assertEqual(s.selection['kind'],'target')
        self.assertEqual(s.players[0].deck,['item']*3)
        s=self.e.step(s,{'kind':'vm_target','target':1})
        self.assertEqual(s.players[1].board[0].damage,3)

    def test_roller_bob_bottom_transfer_grants_source_rush(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever this character quests, you may put 2 character cards from your discard on the bottom of your deck to give this character Rush this turn.'})]
        self.assertIsNotNone(self.e.cards['hero']['effects'][0])
        s=self.e.scenario(boards=[['hero'],[]],decks=[['other','shift'],[]])
        s.players[0].discard.extend(s.players[0].deck);s.players[0].deck=[]
        s=self.resolve(self.e.step(s,{'kind':'quest','source':1}))
        s=self.e.step(s,{'kind':'vm_zone_pick','index':0})
        s=self.e.step(s,{'kind':'vm_zone_pick','index':1})
        self.assertIn('Rush',self.e.keywords(s,s.players[0].board[0]))

    def test_top_deck_under_location_is_private_and_triggers_under_put(self):
        self.e.cards['item']['type']='Location';self.e.cards['item']['move_cost']=1
        self.e.cards['item']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you move a character here, put the top card of your deck under this location facedown.'})]
        self.assertIsNotNone(self.e.cards['item']['effects'][0])
        s=self.e.scenario(boards=[['hero','item'],[]],decks=[['song'],[]],ink=(1,0))
        s=self.resolve(self.e.step(s,{'kind':'move','source':1,'target':2}))
        location=s.players[0].board[1]
        self.assertEqual(location.under[0]['card'],'song')
        self.assertFalse(location.under[0]['faceup'])
        self.assertEqual(self.e.observation(s,0)['players'][0]['board'][1]['under'],[{'card':None,'faceup':False}])
        self.assertFalse(s.public_events)

    def test_minnie_top_under_boost_location_draws_after_placement(self):
        self.card('Put the top card of your deck facedown under one of your characters or locations with Boost. If you do, draw a card.')
        self.e.cards['item']['type']='Location';self.e.cards['item']['move_cost']=1
        self.e.cards['item']['keywords']={'Boost':1}
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero','item'],[]],decks=[['song','other'],[]],ink=(2,0))
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_zone_under_recipient','target':2}])
        s=self.e.step(s,{'kind':'vm_zone_under_recipient','target':2})
        self.assertEqual(s.players[0].board[1].under[0]['card'],'song')
        self.assertEqual(s.players[0].hand,['other'])
        self.assertEqual(s.players[0].drawn,1)

    def test_each_other_under_placements_choose_order_without_looking(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever this character quests, you may put a card from the top of your deck facedown under each of your other characters. If you do, those characters gain Ward until the start of your next turn.'})]
        self.assertIsNotNone(self.e.cards['hero']['effects'][0])
        s=self.e.scenario(boards=[['hero','other','shift'],[]],decks=[['item','song'],[]])
        s=self.resolve(self.e.step(s,{'kind':'quest','source':1}))
        self.assertNotIn('item',str(self.e.observation(s,0)['selection']))
        s=self.e.step(s,{'kind':'vm_zone_under_recipient','target':3})
        self.assertFalse(s.players[0].board[2].under)
        s=self.e.step(s,{'kind':'vm_zone_under_recipient','target':2})
        self.assertEqual(s.players[0].board[2].under[0]['card'],'item')
        self.assertEqual(s.players[0].board[1].under[0]['card'],'song')
        self.assertTrue(all('Ward' in self.e.keywords(s,b) for b in s.players[0].board[1:]))

    def test_short_deck_under_each_other_is_partial_and_does_not_grant_ward(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever this character quests, you may put a card from the top of your deck facedown under each of your other characters. If you do, those characters gain Ward until the start of your next turn.'})]
        s=self.e.scenario(boards=[['hero','other','shift'],[]],decks=[['item'],[]])
        s=self.resolve(self.e.step(s,{'kind':'quest','source':1}))
        s=self.e.step(s,{'kind':'vm_zone_under_recipient','target':3})
        self.assertFalse(s.players[0].board[1].under)
        self.assertEqual(s.players[0].board[2].under[0]['card'],'item')
        self.assertFalse(any('Ward' in self.e.keywords(s,b) for b in s.players[0].board))

    def test_un_poco_loco_selects_two_then_returns_both_with_stacks(self):
        self.card('Choose 2 characters of yours. If one of them is cost 3 or less, return both to your hand.')
        self.e.cards['shift']['cost']=5
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero',{'card':'shift','under':[{'card':'item','faceup':False}]}],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_zone_return_character','target':2})
        self.assertEqual(len(s.players[0].board),2)
        s=self.e.step(s,{'kind':'vm_zone_return_character','target':1})
        self.assertFalse(s.players[0].board)
        self.assertEqual(s.players[0].hand,['shift','item','hero'])

    def test_un_poco_loco_may_choose_two_expensive_characters_and_return_none(self):
        self.card('Choose 2 characters of yours. If one of them is cost 3 or less, return both to your hand.')
        self.e.cards['other']['cost']=5;self.e.cards['shift']['cost']=5
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero','other','shift'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_zone_return_character','target':2})
        s=self.e.step(s,{'kind':'vm_zone_return_character','target':3})
        self.assertEqual(len(s.players[0].board),3)
        self.assertFalse(s.players[0].hand)

    def test_un_poco_loco_one_available_character_does_as_much_as_possible(self):
        self.card('Choose 2 characters of yours. If one of them is cost 3 or less, return both to your hand.')
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_zone_return_character','target':1})
        self.assertEqual(s.players[0].hand,['hero'])

    def test_pluto_recovery_selects_same_discard_filter_in_either_condition_branch(self):
        text='If you have a Detective character in play, return an item card from your discard to your hand. Otherwise, put it on the top of your deck.'
        self.card(text)
        initial=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],decks=[['item','song'],[]],ink=(2,0))
        initial.players[0].discard.append(initial.players[0].deck.pop(0))
        no_detective=self.play(initial)
        no_detective=self.e.step(no_detective,{'kind':'vm_zone_pick','index':0})
        self.assertEqual(no_detective.players[0].deck,['item','song'])
        self.assertFalse(no_detective.players[0].hand)
        self.assertIn({'event':'known_top_order','player':0,'cards':['item']},no_detective.public_events)
        self.e.cards['hero']['classifications']=['Detective']
        with_detective=self.play(initial)
        with_detective=self.e.step(with_detective,{'kind':'vm_zone_pick','index':0})
        self.assertEqual(with_detective.players[0].hand,['item'])
        self.assertEqual(with_detective.players[0].deck,['song'])

    def test_source_return_during_challenge_moves_full_stack_and_prevents_combat_damage(self):
        ability=compile_effect({'type':'triggered','effect':'Whenever this character is challenged, return this card to your hand.'})
        self.assertIsNotNone(ability)
        self.e.cards['hero']['effects']=[ability]
        s=self.e.scenario(boards=[['other'],[{'card':'hero','ready':False,'dry':True,'under':[{'card':'item','faceup':False}]}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        s=self.resolve(s)
        self.assertEqual(s.players[1].hand,['hero','item'])
        self.assertFalse(s.players[1].board)
        self.assertEqual(s.players[0].board[0].damage,0)
        self.assertIsNone(s.challenge)

    def test_banished_source_return_only_takes_its_physical_card_not_under_or_duplicate(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'When this character is banished, return this card to your hand.'})]
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Banish chosen character.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','under':[{'card':'item','faceup':False}]}],[]],decks=[['hero'],[]],ink=(2,0))
        duplicate=s.players[0].deck.pop(0);s.players[0].discard.append(duplicate)
        source_instance=s.players[0].board[0].card.instance
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['hero'])
        self.assertEqual(s.players[0].hand[0].instance,source_instance)
        self.assertEqual(s.players[0].discard,['hero','item','action'])
        self.assertEqual(s.players[0].discard[0].instance,duplicate.instance)

    def test_dangerous_plan_random_discard_is_seeded_and_emits_discard_event(self):
        ability=compile_effect({'type':'action','effect':'Draw 2 cards. Then, discard a card at random.'})
        self.assertIsNotNone(ability)
        self.e.cards['action']['effects']=[ability]
        initial=self.e.scenario(hands=[['action','hero','item'],[]],decks=[['other','song'],[]],ink=(2,0))
        first=self.play(initial);second=self.play(initial)
        self.assertEqual(first.players[0].hand,second.players[0].hand)
        self.assertEqual(len(first.players[0].hand),3)
        self.assertEqual(first.players[0].drawn,2)
        self.assertEqual(len([r for r in first.history if r['event']=='discarded']),1)
        self.assertEqual(len(first.players[0].discard),2)
        self.e.assert_invariants(first)

    def jack_jack(self):
        text='Whenever this character quests, you may put the top card of your deck into your discard. If its card type is: • character, this character gets +2 ¤ this turn. • action or item, this character gets +2 ◊ this turn. • location, banish chosen character.'
        ability=compile_effect({'type':'triggered','effect':text})
        self.assertIsNotNone(ability)
        self.e.cards['hero']['effects']=[ability]

    def test_jack_jack_character_mill_grants_strength_without_drawing(self):
        self.jack_jack()
        s=self.e.scenario(boards=[['hero'],[]],decks=[['other'],[]])
        s=self.resolve(self.e.step(s,{'kind':'quest','source':1}))
        self.assertEqual(s.players[0].discard,['other'])
        self.assertEqual(self.e.stat(s.players[0].board[0],'strength',s),4)
        self.assertEqual(s.players[0].drawn,0)

    def test_jack_jack_action_or_item_mill_grants_lore_stat(self):
        self.jack_jack()
        for kind in ['song','item']:
            with self.subTest(kind=kind):
                s=self.e.scenario(boards=[['hero'],[]],decks=[[kind],[]])
                s=self.resolve(self.e.step(s,{'kind':'quest','source':1}))
                self.assertEqual(self.e.stat(s.players[0].board[0],'lore',s),3)
                self.assertEqual(s.players[0].lore,1)

    def test_jack_jack_location_mill_selects_banish_after_discard(self):
        self.jack_jack()
        self.e.cards['item'].update(type='Location',move_cost=0)
        s=self.e.scenario(boards=[['hero'],['other']],decks=[['item'],[]])
        s=self.resolve(self.e.step(s,{'kind':'quest','source':1}))
        self.assertEqual(s.players[0].discard,['item'])
        self.assertEqual(s.selection['kind'],'target')
        s=self.e.step(s,{'kind':'vm_target','target':2})
        self.assertFalse(s.players[1].board)
        self.assertEqual(s.players[1].discard,['other'])

    def test_horned_king_returns_only_event_physical_card_then_discards(self):
        ability=compile_effect({'type':'triggered','effect':'Whenever one of your other characters is banished in a challenge, you may return that card to your hand, then choose and discard a card.'})
        self.assertIsNotNone(ability)
        self.e.cards['hero']['effects']=[ability]
        self.e.cards['other'].update(strength=1,willpower=1)
        self.e.cards['shift']['strength']=3
        s=self.e.scenario(boards=[['hero','other'],[{'card':'shift','ready':False,'dry':True}]],decks=[['other'],[]])
        duplicate=s.players[0].deck.pop();s.players[0].discard.append(duplicate)
        event_instance=s.players[0].board[1].card.instance
        s=self.e.step(s,{'kind':'challenge','source':2,'target':3})
        s=self.resolve(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_zone_pick','index':1}])
        s=self.e.step(s,{'kind':'vm_zone_pick','index':1})
        self.assertEqual(s.players[0].hand[0].instance,event_instance)
        self.assertEqual(s.players[0].discard[0].instance,duplicate.instance)
        s=self.e.step(s,{'kind':'discard_choice','indices':[0]})
        self.assertFalse(s.players[0].hand)

    def test_frozen_vine_uses_exerted_resident_snapshot_and_exact_source_recovery(self):
        self.e.cards['item'].update(type='Location',move_cost=0)
        ability=compile_effect({'type':'triggered','effect':'When this location is banished, if there was an exerted character here, return this card from your discard to your hand.'})
        self.assertIsNotNone(ability)
        self.e.cards['item']['effects']=[ability]
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Banish chosen location.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','ready':False,'location':2},'item'],[]],ink=(2,0))
        instance=s.players[0].board[1].card.instance
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':2})
        self.assertIsNone(s.players[0].board[0].location)
        s.players[0].board[0].ready=True
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_zone_pick','index':0})
        self.assertEqual(s.players[0].hand[0].instance,instance)

    def test_type_modal_children_must_pass_complete_program_validation(self):
        from engine import validate_programs,UnsupportedCard
        self.e.cards['action']['effects']=[{'trigger':'action','operations':[{'op':'zone_mill_type','branches_by_type':
            {'Character':[{'op':'unknown_unexecutable_effect'}]}}],'optional':False,'cost':{},'alternative':None}]
        with self.assertRaises(UnsupportedCard):
            validate_programs(self.e.cards)

    def roo(self):
        # Roo 2600, pinned official gallery. The transfer is derived from CR
        # 5.1.1.7/.8, not from a card-specific FAQ or another implementation.
        self.e.cards['hero']['effects']=[compile_effect({'type':'activated','costs':['⟳'],
            'effect':'Put this character facedown under one of your characters or locations with Boost.'})]
        self.e.cards['other']['keywords']={'Boost':1}

    def hop(self,s):
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='activate' and a['source']==1))
        self.assertFalse(s.players[0].board[0].ready)
        return self.resolve(s)

    def test_roo_full_official_card_compiles(self):
        from rules_catalog import compile_catalog
        card=compile_catalog()['definitions']['card:2600']
        self.assertEqual(card['label'],'Roo - Little Helper')
        self.assertEqual(card['effects'][0]['operations'][0]['op'],'zone_source_under')
        self.assertEqual(card['effects'][0]['cost'],{'exert':True})

    def test_roo_entire_stack_facedown_preserves_physical_cards_and_receiver_state(self):
        self.roo()
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'damage':2,
            'under':[{'card':'item','faceup':True},{'card':'song','faceup':False}]},
            {'card':'other','ready':False,'dry':False,'damage':1}],[]])
        cards=[s.players[0].board[0].card]+[u['card'] for u in s.players[0].board[0].under]
        leaving=[];emit=self.e._emit
        def observe(state,event,actor,subject=None,**kwargs):
            if event=='leaves':
                leaving.append(subject)
            return emit(state,event,actor,subject,**kwargs)
        self.e._emit=observe
        s=self.e.step(self.hop(s),{'kind':'vm_zone_source_under','target':2})
        self.assertEqual([b.uid for b in s.players[0].board],[2])
        target=s.players[0].board[0]
        self.assertEqual([u['card'].instance for u in target.under],[c.instance for c in cards])
        self.assertEqual([u['faceup'] for u in target.under],[False]*3)
        self.assertEqual((target.ready,target.dry,target.damage),(False,False,1))
        self.assertEqual(leaving[0].damage,0) # 1.9.6, not a healed event.
        self.assertEqual(leaving[0].under,[])
        self.assertFalse(s.limbo)
        self.e.assert_invariants(s)

    def test_roo_explicit_insertion_positions_preserve_both_prior_orders(self):
        self.roo()
        original=self.e.scenario(boards=[[{'card':'hero','dry':True,'under':[{'card':'song','faceup':False}]},
            {'card':'other','under':[{'card':'item','faceup':True},{'card':'shift','faceup':False}]}],[]])
        selected=self.e.step(self.hop(original),{'kind':'vm_zone_source_under','target':2})
        self.assertEqual(self.e.legal_actions(selected),[{'kind':'vm_zone_under_position','index':i} for i in range(3)])
        self.assertEqual(len(selected.players[0].board),2)
        self.assertFalse(any(e['event']=='under_put' for e in selected.history))
        for position in range(3):
            with self.subTest(position=position):
                s=self.e.step(selected,{'kind':'vm_zone_under_position','index':position})
                expected=['item','shift'];expected[position:position]=['hero','song']
                self.assertEqual([u['card'] for u in s.players[0].board[0].under],expected)
                self.assertEqual(next(u['faceup'] for u in s.players[0].board[0].under if u['card']=='item'),True)
                self.e.assert_invariants(s)

    def test_roo_recipient_union_boost_zero_and_no_self_receiver(self):
        self.roo()
        self.e.cards['hero']['keywords']={'Boost':1}
        self.e.cards['other']['keywords']={'Boost':0}
        self.e.cards['item'].update(type='Location',move_cost=0,keywords={'Boost':1})
        self.e.cards['song'].update(type='Item',keywords={'Boost':1})
        s=self.e.scenario(boards=[['hero','other','item','song','shift'],['other']])
        s=self.hop(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_zone_source_under','target':2},{'kind':'vm_zone_source_under','target':3}])
        s=self.e.step(s,{'kind':'vm_zone_source_under','target':3})
        self.assertEqual([u['card'] for u in s.players[0].board[1].under],['hero'])

    def test_roo_hidden_old_faces_are_private_to_both_players_after_transfer(self):
        self.roo()
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'under':[{'card':'item','faceup':True},{'card':'song','faceup':False}]},'other'],[]])
        s=self.e.step(self.hop(s),{'kind':'vm_zone_source_under','target':2})
        for seat in (0,1):
            visible=self.e.observation(s,seat)
            self.assertEqual(visible['players'][0]['board'][0]['under'],[{'card':None,'faceup':False}]*3)
            self.assertNotIn('song',str(visible))
            self.assertNotIn('item',str(visible))
        under_events=[e for e in s.history if e['event']=='under_put']
        self.assertEqual([e['card'] for e in under_events],['other']*3)
        self.assertTrue(all('under_instances' not in e for e in under_events))

    def test_roo_under_notifications_follow_complete_batch_and_leaves_has_old_lki(self):
        self.roo()
        self.e.cards['hero']['effects'].append({'trigger':'leaves','operations':[{'op':'draw','amount':1}],
            'optional':False,'cost':{},'alternative':None})
        self.e.cards['other']['effects']=[compile_effect({'type':'triggered',
            'effect':'Whenever you put a card under one of your characters, gain 1 lore.'})]
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'under':[{'card':'item','faceup':True},{'card':'song','faceup':False}]},'other'],[]],decks=[['shift'],[]])
        states=[];emit=self.e._emit
        def observe(state,event,actor,subject=None,**kwargs):
            if event=='under_put':
                states.append(([b.uid for b in state.players[0].board],len(subject.under)))
            return emit(state,event,actor,subject,**kwargs)
        self.e._emit=observe
        s=self.e.step(self.hop(s),{'kind':'vm_zone_source_under','target':2})
        self.assertEqual(states,[([2],3)]*3)
        self.assertEqual([e['event'] for e in s.history].count('leaves'),1)
        self.assertFalse(any(e['event'] in {'played','banished','discard_entered','healed'} for e in s.history))
        departures=[e for e in s.bag if e['source']==1]
        self.assertEqual(len(departures),1)
        self.assertEqual(departures[0]['effect']['event_context']['under_count'],2)
        arrivals=[e for e in s.bag if e['source']==2]
        self.assertEqual(len(arrivals),3)
        self.assertEqual([e['effect']['event_context']['event_under_count'] for e in arrivals],[3]*3)

    def test_roo_departure_ends_source_bound_effects_before_under_notifications(self):
        self.roo()
        s=self.e.scenario(boards=[['hero','other','shift'],[]])
        source,receiver,other=s.players[0].board
        self.e.add_timed(s,0,receiver,{'duration':'while_source','source_uid':1,
            'source_instance':source.card.instance,'changes':{'strength':3}})
        self.e.add_timed(s,0,other,{'duration':'while_source','source_uid':2,
            'source_instance':receiver.card.instance,'changes':{'strength':2}})
        self.assertEqual(self.e.stat(receiver,'strength',s),5)
        s=self.e.step(self.hop(s),{'kind':'vm_zone_source_under','target':2})
        self.assertEqual(self.e.stat(s.players[0].board[0],'strength',s),2)
        self.assertEqual(self.e.stat(s.players[0].board[1],'strength',s),4)
        self.assertEqual([r['source_uid'] for r in s.timed],[2])

    def test_roo_without_receiver_pays_exert_cost_and_does_not_move(self):
        self.roo()
        self.e.cards['hero']['keywords']={'Boost':1}
        s=self.hop(self.e.scenario(boards=[['hero'],[]]))
        self.assertIsNone(s.selection)
        self.assertEqual([b.card for b in s.players[0].board],['hero'])
        self.assertFalse(s.players[0].board[0].ready)
        self.assertFalse(any(e['event'] in {'leaves','under_put','chosen'} for e in s.history))

    def test_roo_covered_source_is_still_this_character_its_stack(self):
        # B29's interim reading (a): a card shifted onto the source while its ability waits leaves
        # the source in play under it (decision 21), and "this character" is the stack, so it can
        # still be put under the Boost character, with every card of the stack (5.1.1.7). A card
        # put into play later has a fresh uid and is never the source. It used to find no source.
        self.roo()
        s=self.e.scenario(boards=[['hero','other'],[]],decks=[['shift'],[]])
        source=s.players[0].board[0];old=source.card
        context={'event':self.e.source_snapshot(s,source)}
        source.card=s.players[0].deck.pop();source.under=[{'card':old,'faceup':True}]
        operation=self.e.cards['hero']['effects'][0]['operations'][0]
        self.assertTrue(self.e.start_zone(s,operation,[],0,1,context))
        self.assertEqual(s.selection['pool'],[2])
        self.assertEqual(source.card,'shift')
        s=self.e.step(s,{'kind':'vm_zone_source_under','target':2})
        self.assertEqual([b.uid for b in s.players[0].board],[2])
        self.assertEqual(sorted(str(u['card']) for u in s.players[0].board[0].under),sorted(['hero','shift']))
        self.e.assert_invariants(s)

    def test_roo_stack_metadata_and_physical_cards_survive_later_under_recovery(self):
        self.roo()
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'under':[{'card':'song','faceup':False,'shift_restore':{'ready':True}}]},'other'],[]])
        identities=[s.players[0].board[0].card.instance,s.players[0].board[0].under[0]['card'].instance]
        s=self.e.step(self.hop(s),{'kind':'vm_zone_source_under','target':2})
        target=s.players[0].board[0]
        self.assertEqual(target.under[1]['shift_restore'],{'ready':True})
        operation={'op':'zone_take_under'}
        self.assertFalse(self.e.start_zone(s,operation,[],0,2,{'event':self.e.source_snapshot(s,target)}))
        self.assertEqual([c.instance for c in s.players[0].hand],identities)
        self.assertFalse(target.under)
        self.e.assert_invariants(s)


if __name__=='__main__':
    unittest.main()
