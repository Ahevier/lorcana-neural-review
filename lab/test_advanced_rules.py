"""Challenge, duration and alternate-cost fixtures from official rules."""
import unittest
import test_resolution
from rules_catalog import compile_effect


class AdvancedRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_4_6_5_challenge_trigger_resolves_before_damage(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever this character challenges another character, draw a card.'})]
        s=self.e.scenario(boards=[['hero'],[{'card':'other','ready':False}]],decks=[['item'],[]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        self.assertEqual([p.board[0].damage for p in s.players],[0,0])
        self.assertEqual(s.challenge['phase'],'declaration')
        s=self.resolve(s)
        self.assertEqual([p.board[0].damage for p in s.players],[2,2])
        self.assertEqual(s.players[0].drawn,1)
        self.assertIsNone(s.challenge)

    def test_4_6_9_defender_removed_before_damage_ends_challenge(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever this character challenges another character, banish chosen character.'})]
        s=self.e.scenario(boards=[['hero'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        s=self.e.step(s,{'kind':'resolve','index':0,'target':2})
        self.assertFalse(s.players[1].board)
        self.assertEqual(s.players[0].board[0].damage,0)
        self.assertIsNone(s.challenge)

    def test_4_6_banished_challenge_trigger_survives_source_departure(self):
        self.e.cards['hero']['strength']=6
        self.e.cards['other']['effects']=[compile_effect({'type':'triggered','effect':'When this character is banished in a challenge, gain 1 lore.'})]
        s=self.e.scenario(boards=[['hero'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        self.assertEqual(s.players[1].discard,['other'])
        self.assertTrue(s.bag)
        s=self.resolve(s)
        self.assertEqual(s.players[1].lore,1)

    def test_6_1_13_next_start_expiry_is_not_current_turn_end(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Chosen character gains Evasive until the start of your next turn.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],decks=[['other']*2,['item']*2],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertIn('Evasive',self.e.keywords(s,s.players[0].board[0]))
        s=self.e.step(s,{'kind':'end'})
        self.assertIn('Evasive',self.e.keywords(s,s.players[0].board[0]))
        s=self.e.step(s,{'kind':'end'})
        self.assertNotIn('Evasive',self.e.keywords(s,s.players[0].board[0]))

    def test_6_1_13_next_ready_prohibition_expires_after_ready_step(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':"Chosen opposing character can't ready at the start of their next turn."})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[],[{'card':'hero','ready':False}]],decks=[['other'],['item']*2],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        s=self.e.step(s,{'kind':'end'})
        self.assertFalse(s.players[1].board[0].ready)
        self.e._ready(s,1,s.players[1].board[0])
        self.assertTrue(s.players[1].board[0].ready)

    def test_6_4_applied_group_modifier_does_not_affect_later_character(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Your Hero characters get +1 ◊ this turn.'})]
        s=self.e.scenario(hands=[['action','hero'],[]],boards=[['hero'],[]],ink=(4,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual([self.e.stat(b,'lore',s) for b in s.players[0].board],[2,1])

    def test_8_12_singers_are_selected_and_exerted_as_complete_cost(self):
        self.e.cards['song'].update(cost=3,keywords={'Sing Together':3},effects=[compile_effect({'type':'action','effect':'Gain 1 lore.'})])
        s=self.e.scenario(hands=[['song'],[]],boards=[['hero','other'],[]])
        s=self.e.step(s,{'kind':'begin_singing','index':0})
        s=self.e.step(s,{'kind':'choose_singer','source':1})
        self.assertNotIn({'kind':'finish_singing'},self.e.legal_actions(s))
        self.assertTrue(all(b.ready for b in s.players[0].board))
        s=self.e.step(s,{'kind':'choose_singer','source':2})
        s=self.e.step(s,{'kind':'finish_singing'})
        self.assertTrue(all(not b.ready for b in s.players[0].board))
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)
        self.assertEqual(s.players[0].ready_ink,0)

    def test_8_12_singer_value_can_fund_a_song_alone(self):
        self.e.cards['song'].update(cost=3,keywords={'Sing Together':3},effects=[compile_effect({'type':'action','effect':'Gain 1 lore.'})])
        self.e.cards['hero'].update(cost=1,keywords={'Singer':3})
        s=self.e.scenario(hands=[['song'],[]],boards=[['hero'],[]])
        s=self.e.step(s,{'kind':'begin_singing','index':0})
        s=self.e.step(s,{'kind':'choose_singer','source':1})
        self.assertIn({'kind':'finish_singing'},self.e.legal_actions(s))

    def test_8_12_drying_singer_is_not_eligible(self):
        self.e.cards['song'].update(cost=3,keywords={'Sing Together':3})
        s=self.e.scenario(hands=[['song'],[]],boards=[['hero',{'card':'other','dry':False}],[]])
        self.assertNotIn({'kind':'begin_singing','index':0},self.e.legal_actions(s))

    def test_4_3_2_self_discount_counts_announced_card_in_hand(self):
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'If you have 3 or more cards in your hand, you pay 1 ⬡ less to play this character.'})]
        s=self.e.scenario(hands=[['hero','item','song'],[]],ink=(1,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(s.players[0].hand,['item','song'])

    def test_4_3_6_discount_consumed_by_singing_matching_song(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever this character quests, you pay 1 ⬡ less for the next action you play this turn.'})]
        s=self.e.scenario(hands=[['song','action'],[]],boards=[['hero','other'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'quest','source':1})
        s=self.resolve(s)
        self.assertEqual(self.e.play_cost(s,self.e.cards['action']),1)
        s=self.e.step(s,{'kind':'sing','index':0,'source':2})
        self.assertEqual(self.e.play_cost(s,self.e.cards['action']),2)
        self.assertEqual(s.players[0].ready_ink,2)

    def test_4_3_6_classification_discount_survives_nonmatching_play(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever this character quests, you pay 1 ⬡ less for the next Hero character you play this turn.'})]
        s=self.e.scenario(hands=[['other','hero'],[]],boards=[['hero'],[]],ink=(3,0))
        s=self.e.step(s,{'kind':'quest','source':1})
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(self.e.play_cost(s,self.e.cards['hero']),1)
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertFalse(s.timed)

    def test_4_3_6_global_discount_begins_only_after_source_enters_play(self):
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'You pay 1 ⬡ less to play Hero characters.'})]
        s=self.e.scenario(hands=[['hero','hero'],[]],ink=(3,0))
        self.assertEqual(self.e.play_cost(s,self.e.cards['hero']),2)
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(self.e.play_cost(s,self.e.cards['hero']),1)

    def test_4_3_2_self_count_discount_applies_to_shift_alternate_cost(self):
        self.e.cards['shift']['statics']=[compile_effect({'type':'static','effect':'For each item card in your discard, you pay 1 ⬡ less to play this character using her Shift ability.'})]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],decks=[['item'],[]])
        s.players[0].discard.append(s.players[0].deck.pop())
        self.assertEqual(self.e.play_cost(s,self.e.cards['shift']),2)
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertEqual(s.players[0].board[0].card,'shift')

    def test_4_4_sacrifice_cost_is_paid_before_effect_and_bag(self):
        a=compile_effect({'type':'activated','costs':['⟳','Banish this item'],'effect':'Draw a card.'})
        self.assertIsNotNone(a)
        self.e.cards['item']['effects']=[a,compile_effect({'type':'triggered','effect':'When this item leaves play, gain 1 lore.'})]
        s=self.e.scenario(boards=[['item'],[]],decks=[['hero'],[]])
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='activate')
        s=self.e.step(s,action)
        self.assertEqual(s.players[0].discard,['item'])
        self.assertEqual(s.players[0].lore,0)
        self.assertEqual(s.players[0].hand,[])
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['hero'])
        self.assertEqual(s.players[0].lore,0)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_4_4_unpayable_discard_cost_disallows_activation(self):
        a=compile_effect({'type':'activated','costs':['Choose and discard a character card'],'effect':'Gain 1 lore.'})
        self.e.cards['item']['effects']=[a]
        s=self.e.scenario(boards=[['item'],[]],hands=[['song'],[]])
        self.assertFalse(any(a['kind']=='activate' for a in self.e.legal_actions(s)))

    def test_4_4_exert_cost_cannot_use_drying_character(self):
        a=compile_effect({'type':'activated','costs':['⟳ one of your characters'],'effect':'Draw a card.'})
        self.e.cards['item']['effects']=[a]
        s=self.e.scenario(boards=[['item',{'card':'hero','dry':False}],[]])
        self.assertFalse(any(a['kind']=='activate' for a in self.e.legal_actions(s)))

    def test_1_9_2_moving_damage_ignores_resist_and_does_not_move_back(self):
        a=compile_effect({'type':'action','effect':'Move up to 3 damage counters from chosen character to chosen opposing character.'})
        self.assertIsNotNone(a)
        self.e.cards['action']['effects']=[a]
        self.e.cards['other']['keywords']={'Resist':5}
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','damage':3}],['other']],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        choices=self.e.legal_actions(s)
        self.assertTrue(all(a.get('target')!=a.get('to_target') for a in choices))
        s=self.e.step(s,{'kind':'resolve_action','target':1,'to_target':2,'amount':2})
        self.assertEqual([p.board[0].damage for p in s.players],[1,2])

    def test_6_7_8_free_action_waits_until_parent_effect_finishes(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Play an action with cost 2 or less for free. Gain 2 lore.'})]
        self.e.cards['song']['effects']=[compile_effect({'type':'action','effect':'Draw a card.'})]
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you play a song, gain 3 lore.'})]
        s=self.e.scenario(hands=[['action','song'],[]],boards=[['hero'],[]],decks=[['item'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.selection['kind'],'play_free')
        s=self.e.step(s,{'kind':'vm_play_free','index':0,'exerted':False})
        self.assertEqual(s.players[0].lore,2)
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.players[0].discard,['action'])
        self.assertTrue(s.pending)
        self.assertTrue(s.bag)
        s=self.resolve(s)
        self.assertEqual(s.players[0].drawn,1)
        self.assertEqual(s.players[0].lore,2)
        self.assertEqual(s.players[0].discard,['action','song'])
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,5)

    def test_6_7_8_nested_free_action_preserves_each_physical_card(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Play an action with cost 2 or less for free.'})]
        self.e.cards['song']['effects']=[compile_effect({'type':'action','effect':'Gain 1 lore.'})]
        s=self.e.scenario(hands=[['action','action','song'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_play_free','index':0,'exerted':False})
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_play_free','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)
        self.assertEqual(s.players[0].discard,['action','action','song'])
        self.e.assert_invariants(s)

    def test_6_7_9_entry_damage_exists_before_played_trigger_resolves(self):
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'This character enters play with 2 damage.'})]
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'When you play this character, if this character has damage, gain 1 lore.'})]
        s=self.e.scenario(hands=[['hero'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(s.players[0].board[0].damage,2)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_8_10_3_shifted_entry_exertion_and_damage_are_applied(self):
        self.e.cards['shift']['statics']=[compile_effect({'type':'static','effect':'This character enters play exerted.'}),
                                         compile_effect({'type':'static','effect':'This character enters play with 1 damage.'})]
        s=self.e.scenario(hands=[['shift'],[]],boards=[[{'card':'hero','damage':2,'dry':True}],[]],ink=(1,0))
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        b=s.players[0].board[0]
        self.assertFalse(b.ready)
        self.assertTrue(b.dry)
        self.assertEqual(b.damage,3)

    def test_6_6_negative_strength_clamps_only_after_combining_modifiers(self):
        s=self.e.scenario(boards=[['hero'],[]])
        b=s.players[0].board[0]
        b.modifiers['strength']=-5
        self.assertEqual(self.e.stat(b,'strength',s),0)
        b.modifiers['strength']+=2
        self.assertEqual(self.e.stat(b,'strength',s),0)
        b.modifiers['strength']+=2
        self.assertEqual(self.e.stat(b,'strength',s),1)

    def test_6_4_location_aura_tracks_residence_and_named_aura_tracks_name(self):
        self.e.cards['item'].update(type='Location',move_cost=0,statics=[compile_effect({'type':'static','effect':'Characters get +1 ¤ and +1 ⛉ while here.'})])
        s=self.e.scenario(boards=[['hero','item'],[]])
        b=s.players[0].board[0]
        self.assertEqual(self.e.stat(b,'strength',s),2)
        b.location=2
        self.assertEqual(self.e.stat(b,'strength',s),3)
        self.assertEqual(self.e.stat(b,'willpower',s),6)
        b.location=None
        self.assertEqual(self.e.stat(b,'strength',s),2)

    def test_6_7_opponent_chooses_own_discard_and_history_records_it(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Each opponent chooses and discards a card.'})]
        s=self.e.scenario(hands=[['action'],['hero','item']],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.selection['player'],1)
        s=self.e.step(s,{'kind':'discard_choice','indices':[1]})
        self.assertEqual(s.players[1].hand,['hero'])
        self.assertEqual(s.players[1].discard,['item'])
        self.assertTrue(self.e.condition_holds(s,{'kind':'history','event':'discarded'},1,None))

    def test_4_3_6_shift_discount_belongs_to_the_selected_base(self):
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'You pay 1 ⬡ less to shift a character on top of this character.'})]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]])
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertEqual(s.players[0].board[0].card,'shift')

    def test_6_7_multitarget_choice_applies_no_partial_effect(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':"Exert up to 2 chosen characters. They can't ready at the start of their next turn."})]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],['other']],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_choose','target':1})
        self.assertTrue(all(p.board[0].ready for p in s.players))
        s=self.e.step(s,{'kind':'vm_choose','target':2})
        self.assertFalse(any(p.board[0].ready for p in s.players))
        self.assertEqual(len(s.timed),2)

    def test_6_7_opponent_chooses_own_banish_ward_does_not_prevent_it(self):
        self.e.cards['other']['keywords']={'Ward':1}
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Each opponent chooses and banishes one of their characters.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[],['other']],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.selection['player'],1)
        s=self.e.step(s,{'kind':'vm_choose','target':1})
        self.assertEqual(s.players[1].discard,['other'])

    def test_6_7_zone_choice_can_choose_empty_discard_without_moving_other_cards(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':"Put a card from chosen player's discard on the bottom of their deck."})]
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_zone_owner','player':1})
        self.assertEqual(s.players[0].deck,['hero'])
        self.assertEqual(s.players[0].discard,['action'])
        self.assertEqual(s.players[1].deck,[])

    def test_1_13_singular_and_plural_drop_triggers_have_different_counts(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you remove an ink drop, gain 1 lore.'}),
                                         compile_effect({'type':'triggered','effect':'Whenever you remove 1 or more ink drops, gain 2 lore.'})]
        s=self.e.scenario(hands=[['item'],[]],boards=[['hero'],[]])
        s.players[0].ink_drops=2
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False,'drops':2})
        self.assertEqual(len(s.bag),3)
        while s.bag:
            s=self.resolve(s)
        self.assertEqual(s.players[0].lore,4)

    def test_8_1_2_support_does_not_stack(self):
        self.e.cards['hero']['keywords']={'Support':1}
        self.e.cards['other']['statics']=[compile_effect({'type':'static','effect':'Your characters gain Support.'})]
        s=self.e.scenario(boards=[['hero','other'],[]])
        self.assertEqual(self.e.keywords(s,s.players[0].board[0])['Support'],1)
        s=self.e.step(s,{'kind':'quest','source':1})
        self.assertEqual(len(s.bag),1)

    def test_6_1_2_count_in_later_sentence_sees_completed_earlier_effect(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Draw a card. Gain 1 lore for each card in your hand.'})]
        s=self.e.scenario(hands=[['action','hero'],[]],decks=[['item'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['hero','item'])
        self.assertEqual(s.players[0].lore,2)

    def test_6_4_granted_activation_survives_granter_removal_after_payment(self):
        self.e.cards['item'].update(type='Location',move_cost=0,statics=[compile_effect({'type':'static','effect':'Characters gain “⟳ — Draw a card” while here.'})])
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'location':2},'item'],[]],decks=[['other'],[]])
        self.assertEqual(len(self.e.abilities(s,s.players[0].board[0])),1)
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='activate')
        s=self.e.step(s,action)
        self.e._remove(s,0,s.players[0].board[1],'discard')
        self.assertEqual(self.e.abilities(s,s.players[0].board[0]),[])
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['other'])

    def test_6_7_2_damage_is_calculated_before_discard_changes_resist(self):
        """A triggered "[A] to deal 2 damage": the discard is part of the effect (6.1.5, 6.1.5.1), and
        6.7.2.2 calculates the damage, Resist included (1.9.4.2), before 6.7.2.3 performs the
        discard. Discarding the last card gives Resist +2 too late: 2 damage. (This test used an
        activated ability before; see the next one, and engine-rs docs/RULES-DECISIONS.md section 5.)"""
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'While you have no cards in your hand, this character gains Resist +2.'})]
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever this character quests, you may choose and discard a card to deal 2 damage to chosen character.'})]
        s=self.e.scenario(boards=[['hero'],[]],hands=[['item'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        s=self.e.step(s,{'kind':'resolve','index':0,'target':1})
        s=self.e.step(s,{'kind':'vm_discard_payment','index':0})
        self.assertEqual(self.e.keywords(s,s.players[0].board[0])['Resist'],2)
        self.assertEqual(s.players[0].board[0].damage,2)

    def test_4_4_activated_discard_cost_is_paid_before_damage_is_calculated(self):
        """An activated "Once during your turn, you may [A] to [B]" (Angel - Experiment 624, GOOD AIM):
        [A] is its cost (1.6.1.2), paid at 4.4.3.4, and the effect resolves once the cost is paid
        (4.4.4). Its damage is calculated then (6.7.2.2): with the last card discarded, Resist +2
        applies and it deals 0 (engine-rs docs/RULES-DECISIONS.md section 5)."""
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'While you have no cards in your hand, this character gains Resist +2.'})]
        self.e.cards['hero']['effects']=[compile_effect({'type':'activated','effect':'Once during your turn, you may choose and discard a card to deal 2 damage to chosen character.'})]
        s=self.e.scenario(boards=[['hero'],[]],hands=[['item'],[]])
        s=self.e.step(s,{'kind':'activate','source':1,'effect':0})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        s=self.e.step(s,{'kind':'vm_discard_payment','index':0})
        self.assertEqual(self.e.keywords(s,s.players[0].board[0])['Resist'],2)
        self.assertEqual(s.players[0].board[0].damage,0)
        self.assertFalse(any(a['kind']=='activate' for a in self.e.legal_actions(s)))

    def test_6_7_6_each_player_controls_own_optional_draw(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Each player may draw a card.'})]
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero'],['item']],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.selection['player'],0)
        s=self.e.step(s,{'kind':'vm_player_draw','player':0,'accept':False})
        self.assertEqual(s.selection['player'],1)
        s=self.e.step(s,{'kind':'vm_player_draw','player':1,'accept':True})
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.players[1].hand,['item'])

    def test_8_1_2_shorter_keyword_grant_does_not_return_after_aura_leaves(self):
        self.e.cards['item']['statics']=[compile_effect({'type':'static','effect':'Your characters gain Evasive.'})]
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Chosen character gains Evasive until the start of your next turn.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero','item'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.e._remove(s,0,s.players[0].board[1],'discard')
        self.assertNotIn('Evasive',self.e.keywords(s,s.players[0].board[0]))

    def test_6_6_challenger_combines_with_negative_modifiers_before_zero_floor(self):
        self.e.cards['hero']['keywords']={'Challenger':3}
        s=self.e.scenario(boards=[['hero'],[{'card':'other','ready':False}]])
        s.players[0].board[0].modifiers['strength']=-4
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        self.assertEqual(s.players[1].board[0].damage,1)

    def test_6_1_6_recovery_uses_triggering_physical_copy(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'When this character is banished in a challenge, return this card to your hand.'})]
        self.e.cards['other']['strength']=7
        s=self.e.scenario(boards=[['other'],[{'card':'hero','ready':False}]],decks=[[],['hero']])
        duplicate=s.players[1].deck.pop()
        s.players[1].discard.append(duplicate)
        original=s.players[1].board[0].card
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        s=self.resolve(s)
        self.assertEqual(s.players[1].hand[0].instance,original.instance)
        self.assertEqual(s.players[1].discard[0].instance,duplicate.instance)

    def test_6_2_7_floating_trigger_survives_source_leaving_play(self):
        self.e.cards['item']['effects']=[compile_effect({'type':'activated','costs':['Banish this item'],'effect':'Whenever one of your characters challenges another character this turn, get 1 ink drop.'})]
        s=self.e.scenario(boards=[['hero','item'],[{'card':'other','ready':False}]])
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='activate')
        s=self.e.step(s,action)
        s=self.resolve(s)
        self.assertEqual(s.players[0].discard,['item'])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':3})
        s=self.resolve(s)
        self.assertEqual(s.players[0].ink_drops,1)

    def test_6_2_7_delayed_banish_waits_for_turn_end(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Chosen character gets +2 ¤ this turn. At the end of your turn, banish them.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],decks=[['other'],['item']],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(self.e.stat(s.players[0].board[0],'strength',s),4)
        s=self.e.step(s,{'kind':'end'})
        self.assertTrue(s.players[0].board)
        s=self.resolve(s)
        self.assertFalse(s.players[0].board)
        self.assertIn('hero',s.players[0].discard)
        self.assertFalse(s.floating)

    def test_1_8_discard_history_includes_shift_stack_and_completed_action(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Banish chosen character.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','under':[{'card':'other','faceup':False}]}],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        records=[r for r in s.history if r['event']=='discard_entered']
        self.assertEqual([r['card'] for r in records],['hero','other','action'])


if __name__=='__main__':
    unittest.main()
