"""Trigger-time boundaries from official rules 6.2.2–6.2.6 and 4.3.4.2."""
import unittest

import test_resolution
from event_patterns import compile_event_pattern


class EventPatternChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def ability(self,text,card='hero'):
        effect=compile_event_pattern({'type':'triggered','effect':text})
        self.assertIsNotNone(effect,text)
        self.e.cards[card]['effects']=[effect]

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_third_action_counts_songs_and_triggers_only_on_third(self):
        self.ability('During your turn, whenever you play a third action, gain 3 lore.')
        self.e.cards['action']['cost']=0
        self.e.cards['song']['cost']=0
        s=self.e.scenario(hands=[['action','song','action','action'],[]],boards=[['hero'],[]])
        for i in range(2):
            s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
            self.assertEqual(s.bag,[])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,3)
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(s.bag,[])

    def test_second_draw_fact_does_not_become_false_after_third_draw(self):
        self.ability("Whenever an opponent draws a card during their turn, if it's the second card they've drawn this turn, gain 1 lore.")
        s=self.e.scenario(boards=[['hero'],[]],decks=[[],['item','other','song']])
        s.active=1
        self.e._draw(s.players[1],3,s,1)
        self.e._check(s)
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_second_challenge_includes_previous_location_challenge(self):
        self.ability("Whenever one of your characters challenges another character, if it's the second challenge this turn, gain 3 lore.")
        self.e.cards['item'].update(type='Location',move_cost=0,willpower=10)
        s=self.e.scenario(boards=[['hero','other'],['item',{'card':'shift','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':3})
        self.assertEqual(s.bag,[])
        s=self.e.step(s,{'kind':'challenge','source':2,'target':4})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,3)

    def test_defending_banish_trigger_does_not_fire_for_attacking_death(self):
        self.ability('When this character is challenged and banished, gain 2 lore.')
        self.e.cards['other']['strength']=8
        s=self.e.scenario(boards=[['hero'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        self.assertEqual(s.players[0].discard,['hero'])
        self.assertEqual(s.bag,[])
        s=self.e.scenario(boards=[['other'],[{'card':'hero','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[1].lore,2)

    def test_challenge_requirement_uses_modified_defender_strength_when_triggered(self):
        self.ability('Whenever this character challenges a character with 2 ¤ or less, gain 1 lore.')
        self.e.cards['other']['strength']=4
        s=self.e.scenario(boards=[['hero'],[{'card':'other','ready':False}]])
        s.players[1].board[0].modifiers['strength']=-2
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        self.assertEqual(len(s.bag),1)
        s.players[1].board[0].modifiers['strength']=1
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_while_requirement_is_checked_at_trigger_not_resolution(self):
        self.ability('While this character is exerted, whenever one of your other characters quests, gain 1 lore.')
        s=self.e.scenario(boards=[[{'card':'hero','ready':False},'other'],[]])
        s=self.e.step(s,{'kind':'quest','source':2})
        self.assertEqual(len(s.bag),1)
        self.e._ready(s,0,s.players[0].board[0])
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,2)  # 1 quest lore and 1 triggered lore

    def test_first_floodborn_movement_does_not_count_nonmatching_movement(self):
        self.ability('The first time a Floodborn character moves here each turn, gain 1 lore.','item')
        self.e.cards['item'].update(type='Location',move_cost=0)
        self.e.cards['hero']['classifications']=['Floodborn']
        self.e.cards['shift']['classifications']=['Floodborn']
        s=self.e.scenario(boards=[['hero','other','shift','item'],[]])
        s=self.e.step(s,{'kind':'move','source':2,'target':4})
        self.assertEqual(s.bag,[])
        s=self.e.step(s,{'kind':'move','source':1,'target':4})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'move','source':3,'target':4})
        self.assertEqual(s.bag,[])
        self.assertEqual(s.players[0].lore,1)

    def test_under_card_trigger_checks_subject_not_observer(self):
        self.ability('Whenever one of your characters or locations with a card under them is challenged, gain 1 lore.','item')
        s=self.e.scenario(boards=[['other'],['item',{'card':'hero','ready':False,'under':[{'card':'song','faceup':False}]}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':3})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[1].lore,1)

    def test_support_choice_is_an_actual_choice_event(self):
        self.ability('Whenever one of your characters is chosen for Support, gain 1 lore.','item')
        self.e.cards['hero']['keywords']={'Support':1}
        self.e.cards['other']['keywords']={'Ward':1}
        s=self.e.scenario(boards=[['hero','other','item'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        self.assertEqual(len(s.bag),1)
        s=self.e.step(s,{'kind':'resolve','index':0,'target':2})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,2)

    def test_unknown_live_qualifier_is_rejected(self):
        self.assertIsNone(compile_event_pattern({'type':'triggered','effect':'Whenever this character challenges a character with strange magic, gain 1 lore.'}))

    def test_killer_classification_and_color_filters_use_the_killer(self):
        self.ability('During your turn, whenever one of your Detective characters banishes another character in a challenge, gain 1 lore.','item')
        self.e.cards['hero'].update(classifications=['Detective'],strength=6)
        s=self.e.scenario(boards=[['hero','item'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':3})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)
        self.ability('During your turn, whenever one of your other Steel characters banishes another character in a challenge, gain 2 lore.')
        self.e.cards['hero']['colors']=['Steel']
        self.e.cards['other']['colors']=['Steel']
        s=self.e.scenario(boards=[['hero','other'],[]])
        self.e._emit(s,'banish_in_challenge',0,s.players[0].board[0],victim_card='other')
        self.assertEqual(s.bag,[])
        self.e._emit(s,'banish_in_challenge',0,s.players[0].board[1],victim_card='other')
        self.assertEqual(len(s.bag),1)

    def test_challenge_kill_here_checks_killer_location_not_victim_location(self):
        self.ability('Once during your turn, whenever a character banishes another character in a challenge while here, gain 1 lore.','item')
        self.e.cards['item'].update(type='Location',move_cost=0)
        s=self.e.scenario(boards=[['hero','other','item'],[]])
        s.players[0].board[1].location=3
        self.e._emit(s,'banish_in_challenge',0,s.players[0].board[0],victim_card='other')
        self.assertEqual(s.bag,[])
        self.e._emit(s,'banish_in_challenge',0,s.players[0].board[1],victim_card='hero')
        self.e._check(s)
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.e._emit(s,'banish_in_challenge',0,s.players[0].board[1],victim_card='hero')
        self.e._check(s)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_opposing_villain_banish_trigger_checks_side_and_classification(self):
        self.ability('During your turn, whenever an opposing Villain character is banished, gain 1 lore.','item')
        self.e.cards['hero']['classifications']=['Villain']
        s=self.e.scenario(boards=[['item','hero'],['hero','other']])
        self.e._remove(s,0,s.players[0].board[1],'discard')
        self.e._remove(s,1,s.players[1].board[1],'discard')
        self.assertEqual(s.bag,[])
        self.e._remove(s,1,s.players[1].board[0],'discard')
        self.assertEqual(len(s.bag),1)

    def test_sung_first_ordinal_counts_only_the_event_character(self):
        self.ability('Whenever this character quests and whenever he sings a song for the first time each turn, gain 1 lore.')
        self.e.cards['hero']['keywords']={'Singer':3}
        self.e.cards['other']['keywords']={'Singer':3}
        s=self.e.scenario(boards=[['hero','other'],[]],hands=[['song','song','song'],[]])
        s=self.e.step(s,{'kind':'sing','source':2,'index':0})
        self.assertEqual(s.bag,[])
        s=self.e.step(s,{'kind':'sing','source':1,'index':0})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.e._ready(s,0,s.players[0].board[0])
        s=self.e.step(s,{'kind':'sing','source':1,'index':0})
        self.assertEqual(s.bag,[])
        self.e._ready(s,0,s.players[0].board[0])
        s=self.e.step(s,{'kind':'quest','source':1})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,3)

    def test_self_play_or_location_play_has_separate_requirements(self):
        from rules_catalog import compile_effect
        self.ability('When you play this character and whenever you play a location, gain 1 lore.')
        self.e.cards['item'].update(type='Location',cost=0,move_cost=0)
        self.e.cards['hero']['cost']=0
        self.e.cards['other']['cost']=0
        s=self.e.scenario(hands=[['hero','other','item'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(s.bag,[])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,2)

    def test_batch_deck_discard_fires_once_and_hand_discard_does_not_fire(self):
        self.ability('Whenever you put 1 or more cards into your discard from your deck, gain 1 lore.')
        s=self.e.scenario(boards=[['hero'],[]],decks=[['item','other','song'],[]],hands=[['other'],[]])
        cards=list(s.players[0].deck);s.players[0].deck=[]
        self.e._to_discard(s,0,cards,'deck')
        self.assertEqual(len(s.bag),1)
        self.e._to_discard(s,0,[s.players[0].hand.pop()],'hand')
        self.assertEqual(len(s.bag),1)
        self.e._check(s)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_departed_under_count_is_frozen_for_observer_draw(self):
        self.ability("During opponents' turns, whenever one of your other characters is banished, you may draw a card for each card that was under them.")
        s=self.e.scenario(boards=[['hero',{'card':'other','under':[{'card':'item','faceup':False},{'card':'song','faceup':False}]}],[]],decks=[['item','song','other'],[]])
        s.active=1
        self.e._remove(s,0,s.players[0].board[1],'discard')
        self.e._check(s)
        self.assertEqual(len(s.bag),1)
        self.assertEqual(s.bag[0]['effect']['event_context']['event_under_count'],2)
        s=self.resolve(s)
        self.assertEqual(s.players[0].drawn,2)

    def test_exerted_event_fires_when_source_quests(self):
        self.ability('During your turn, whenever this character becomes exerted, gain 1 lore.')
        s=self.e.scenario(boards=[['hero'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,2)

    def test_subject_deals_damage_trigger_still_fires_when_resist_reduces_taken_to_zero(self):
        self.ability('During your turn, whenever this character deals damage to another character in a challenge, gain 1 lore.')
        s=self.e.scenario(boards=[['hero'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)
        self.e.cards['other']['keywords']={'Resist':3}
        s=self.e.scenario(boards=[['hero'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        self.assertEqual(len(s.bag),1)
        self.assertEqual(s.players[1].board[0].damage,0)

    def test_stitch_fixed_played_character_exert_does_not_choose_observer(self):
        from rules_catalog import compile_effect
        ability=compile_effect({'type':'triggered','effect':'Whenever you play a character with cost 2 or less, you may exert them to draw a card.'})
        self.assertIsNotNone(ability)
        self.e.cards['hero']['effects']=[ability]
        self.e.cards['other']['cost']=0
        s=self.e.scenario(boards=[['hero'],[]],hands=[['other'],[]],decks=[['item'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertTrue(s.players[0].board[0].ready)
        self.assertFalse(s.players[0].board[1].ready)
        self.assertEqual(s.players[0].drawn,1)

    def test_stitch_already_exerted_played_character_cannot_pay_exert_to_draw(self):
        from rules_catalog import compile_effect
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you play a character with cost 2 or less, you may exert them to draw a card.'})]
        self.e.cards['other'].update(cost=0,keywords={'Bodyguard':1})
        s=self.e.scenario(boards=[['hero'],[]],hands=[['other'],[]],decks=[['item'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':True})
        s=self.resolve(s)
        self.assertEqual(s.players[0].drawn,0)
        self.assertTrue(s.players[0].board[0].ready)

    def test_boost_trigger_attaches_to_boosting_character_and_occurs_without_deck(self):
        from rules_catalog import compile_effect
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you use the Boost ability of a character, you may put the top card of your deck under them facedown.'})]
        self.e.cards['other']['keywords']={'Boost':0}
        s=self.e.scenario(boards=[['hero','other'],[]],decks=[['song','item'],[]])
        s=self.e.step(s,{'kind':'boost','source':2})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual([u['card'] for u in s.players[0].board[1].under],['song','item'])
        self.assertFalse(s.players[0].board[0].under)
        s=self.e.scenario(boards=[['hero','other'],[]])
        s=self.e.step(s,{'kind':'boost','source':2})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertFalse(s.players[0].board[1].under)

    def test_courtyard_two_may_clauses_choose_independently_and_heal_distinct_cards(self):
        from rules_catalog import compile_effect
        self.e.cards['item'].update(type='Location',move_cost=0,effects=[compile_effect({'type':'triggered','effect':'Whenever a character quests while here, you may remove up to 2 damage from them. Then, you may remove up to 2 damage from this location.'})])
        s=self.e.scenario(boards=[[{'card':'item','damage':2},{'card':'hero','damage':2,'dry':True}],[]])
        s.players[0].board[1].location=1
        s=self.e.step(s,{'kind':'quest','source':2})
        s=self.resolve(s)
        self.assertEqual(s.selection['kind'],'optional')
        s=self.e.step(s,{'kind':'vm_optional','accept':False})
        self.assertEqual(s.selection['kind'],'optional')
        s=self.e.step(s,{'kind':'vm_optional','accept':True})
        self.assertEqual(s.selection['kind'],'heal_amount')
        s=self.e.step(s,{'kind':'vm_heal_amount','amount':1})
        self.assertEqual([b.damage for b in s.players[0].board],[1,2])

    def test_when_challenged_alias_uses_defending_event(self):
        self.ability('When this character is challenged, gain 1 lore.')
        s=self.e.scenario(boards=[['other'],[{'card':'hero','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[1].lore,1)

    def test_courtyard_may_heal_resident_and_decline_location_healing(self):
        from rules_catalog import compile_effect
        self.e.cards['item'].update(type='Location',move_cost=0,effects=[compile_effect({'type':'triggered','effect':'Whenever a character quests while here, you may remove up to 2 damage from them. Then, you may remove up to 2 damage from this location.'})])
        s=self.e.scenario(boards=[[{'card':'item','damage':2},{'card':'hero','damage':2,'dry':True}],[]])
        s.players[0].board[1].location=1
        s=self.resolve(self.e.step(s,{'kind':'quest','source':2}))
        s=self.e.step(s,{'kind':'vm_optional','accept':True})
        s=self.e.step(s,{'kind':'vm_heal_amount','amount':2})
        s=self.e.step(s,{'kind':'vm_optional','accept':False})
        self.assertEqual([b.damage for b in s.players[0].board],[2,0])

    def test_played_boost_union_includes_location_and_zero_cost_boost(self):
        from rules_catalog import compile_effect
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you play a character or location with Boost, you may put the top card of your deck facedown under them.'})]
        self.e.cards['item'].update(type='Location',move_cost=0,cost=0,keywords={'Boost':0})
        s=self.e.scenario(boards=[['hero'],[]],hands=[['item'],[]],decks=[['song'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].board[1].under[0]['card'],'song')
        self.assertFalse(s.players[0].board[0].under)

    def test_played_exerted_filter_is_a_trigger_time_fact(self):
        from rules_catalog import compile_effect
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'During your turn, whenever another character of yours enters play exerted, you may draw a card.'})]
        self.e.cards['other'].update(cost=0,keywords={'Bodyguard':1})
        s=self.e.scenario(boards=[['hero'],[]],hands=[['other'],[]],decks=[['item'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':True})
        self.assertEqual(len(s.bag),1)
        self.e._ready(s,0,s.players[0].board[1])
        s=self.resolve(s)
        self.assertEqual(s.players[0].drawn,1)

    def test_shift_onto_only_old_observer_triggers_even_when_new_top_has_same_ability(self):
        self.ability('When you shift a character on top of this character, gain 1 lore.')
        self.e.cards['shift']['effects']=list(self.e.cards['hero']['effects'])
        s=self.e.scenario(boards=[['hero'],[]],hands=[['shift'],[]],ink=(1,0))
        original=s.players[0].board[0].card.instance
        s=self.e.step(s,{'kind':'shift','source':1,'index':0,'exerted':False})
        self.assertEqual(len(s.bag),1)
        self.assertEqual(s.bag[0]['effect']['event_context']['source_instance'],original)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_variant_shift_onto_fires_old_ability_and_fixed_self_target_inherits_uid(self):
        from rules_catalog import compile_effect
        from shift_rules import compile_shift_variant
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'When you shift a character on top of her, this character gains Evasive until the start of your next turn.'})]
        self.e.cards['shift'].update(keywords={},statics=[compile_shift_variant({'type':'keyword','keyword':'Hero Shift','keywordValueNumber':0})])
        s=self.e.scenario(boards=[['hero'],[]],hands=[['shift'],[]])
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='shift_variant'))
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].board[0].card,'shift')
        self.assertIn('Evasive',self.e.keywords(s,s.players[0].board[0]))

    def test_shift_this_character_does_not_fire_for_normal_play(self):
        from rules_catalog import compile_effect
        self.e.cards['shift']['effects']=[compile_effect({'type':'triggered','effect':'When you shift this character, gain 2 lore.'})]
        s=self.e.scenario(boards=[['hero'],[]],hands=[['shift'],[]],ink=(2,0))
        played=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(played.bag,[])
        shifted=self.e.step(s,{'kind':'shift','source':1,'index':0,'exerted':False})
        self.assertEqual(len(shifted.bag),1)
        shifted=self.resolve(shifted)
        self.assertEqual(shifted.players[0].lore,2)

    def test_official_merida_example_action_deals_damage_even_when_resist_reduces_to_zero(self):
        from rules_catalog import compile_effect
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever one of your actions deals damage to an opposing character, deal 2 damage to that character.'})]
        self.e.cards['other']['keywords']={'Resist':3}
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':'Deal 3 damage to chosen character.'})])
        s=self.e.scenario(boards=[['hero'],['other']],hands=[['action'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':2})
        self.assertEqual(s.players[1].board[0].damage,0)
        self.assertEqual(len(s.bag),1)
        context=s.bag[0]['effect']['event_context']
        self.assertEqual(context['source_type'],'Character')
        self.assertEqual(context['damage_source_type'],'Action')
        s=self.resolve(s)
        # Merida's own Character ability cannot recursively trigger itself.
        self.assertFalse(s.bag)
        self.assertEqual(s.players[1].board[0].damage,0)
        # Both are dealt (1.9.5); the amount dealt is the total after Resist +3 (1.9.4.3, 6.7.2.2, 8.8.1).
        self.assertEqual([(r['amount'],r['damage_source_type']) for r in s.history if r['event']=='damage_dealt'],[(0,'Action'),(0,'Character')])

    def test_merida_does_not_trigger_for_opponents_action_or_replaced_damage(self):
        from rules_catalog import compile_effect
        from damage_rules import compile_damage_rule
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever one of your actions deals damage to an opposing character, deal 2 damage to that character.'})]
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':'Deal 1 damage to chosen character.'})])
        s=self.e.scenario(boards=[['hero'],['other']],hands=[[],['action']]);s.active=1
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':2})
        self.assertFalse(s.bag)
        self.e.cards['other']['statics']=[compile_damage_rule({'type':'triggered','effect':"During each opponent's turn, the first time this character would take damage, she takes no damage instead."})]
        s=self.e.scenario(boards=[['hero'],['other']],hands=[['action'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':2})
        self.assertFalse(s.bag)
        self.assertFalse(any(r['event']=='damage_dealt' for r in s.history))


if __name__=='__main__':
    unittest.main()
