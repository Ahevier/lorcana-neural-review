"""Numerical and event-history expectations from official rules/card wording."""
from copy import deepcopy
import unittest

import engine
import test_resolution
from predicate_rules import (compile_count,compile_condition,PredicateMixin,
                             PREDICATE_KINDS,QUANTITY_KINDS)


class PredicateRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)
        self.e=engine.Engine(self.e.catalog)

    def holds(self,text,s,owner=0,source=1,context=None):
        program=compile_condition(text)
        self.assertIsNotNone(program,text)
        return self.e.condition_holds(s,program,owner,source,context)

    def test_other_character_threshold_uses_modified_strength_and_excludes_source(self):
        self.e.cards['hero']['strength']=7
        self.e.cards['other']['strength']=5
        s=self.e.scenario(boards=[['hero','other','shift'],[]])
        text='you have 2 or more other characters in play with 5 ¤ or more'
        self.assertFalse(self.holds(text,s))
        s.players[0].board[2].modifiers['strength']=3
        self.assertTrue(self.holds(text,s))
        s.players[0].board[1].modifiers['strength']=-1
        self.assertFalse(self.holds(text,s))

    def test_under_card_condition_counts_locations_but_not_unrelated_items(self):
        self.e.cards['item']['type']='Location'
        s=self.e.scenario(boards=[[{'card':'item','under':[{'card':'other','faceup':False}]}],[]])
        text='you have a character or location in play with a card under them'
        self.assertTrue(self.holds(text,s))
        s.players[0].board[0].under=[]
        self.assertFalse(self.holds(text,s))

    def test_distinct_item_names_count_one_for_duplicate_copies(self):
        s=self.e.scenario(boards=[['item','item','hero'],[]])
        program=compile_count('item with a different name you have in play')
        self.assertEqual(self.e.quantity(s,program,0,3),1)
        self.e.cards['song']['type']='Item'
        second=deepcopy(self.e.cards['song'])
        second.update(id='second',label='second',base_name='second',names=['second'])
        self.e.cards['second']=second
        s2=self.e.scenario(boards=[['item','item','second'],[]])
        self.assertEqual(self.e.quantity(s2,program,0,None),2)

    def test_each_exerted_character_in_play_includes_opponents(self):
        s=self.e.scenario(boards=[[{'card':'hero','ready':False}],
                                  [{'card':'other','ready':False},'shift']])
        program=compile_count('exerted character in play')
        self.assertEqual(self.e.quantity(s,program,0,None),2)

    def test_named_conjunction_requires_both_names(self):
        self.e.cards['hero'].update(base_name='Dewey',names=['Dewey'])
        self.e.cards['other'].update(base_name='Louie',names=['Louie'])
        s=self.e.scenario(boards=[['hero'],[]])
        text='you have characters named Dewey and Louie in play'
        self.assertFalse(self.holds(text,s))
        s=self.e.scenario(boards=[['hero','other'],[]])
        self.assertTrue(self.holds(text,s))

    def test_or_classification_is_not_a_combined_classification_label(self):
        s=self.e.scenario(boards=[[],['hero']])
        self.assertTrue(self.holds('a Hero character is in play',s))
        self.assertFalse(self.holds('you have a Super or Hero character in play',s))
        s=self.e.scenario(boards=[['hero'],[]])
        self.assertTrue(self.holds('you have a Super or Hero character in play',s))
        self.assertIsNone(compile_condition('you have a Made Up classification character in play'))

    def test_play_count_uses_actual_plays_not_current_board(self):
        from rules_catalog import compile_effect
        self.e.cards['hero']['cost']=0
        s=self.e.scenario(hands=[['hero','hero'],[]])
        text='you played 2 or more characters this turn'
        self.assertFalse(self.holds(text,s))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertFalse(self.holds(text,s))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertTrue(self.holds(text,s))
        self.e._remove(s,0,s.players[0].board[0],'hand')
        self.assertTrue(self.holds(text,s))

    def test_one_song_cannot_match_itself_after_entering_discard(self):
        self.e.cards['song']['effects']=[]
        s=self.e.scenario(hands=[['song'],[]],decks=[['song'],[]],ink=(2,0))
        instance=s.players[0].hand[0].instance
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        text='it has the same name as another card in your discard'
        context={'event_card':'song','event_instance':instance}
        self.assertFalse(self.holds(text,s,context=context))
        s.players[0].discard.append(s.players[0].deck.pop())
        self.assertTrue(self.holds(text,s,context=context))

    def test_item_name_condition_excludes_only_played_instance(self):
        s=self.e.scenario(boards=[['item'],[]])
        text='the item you played has a different name than each other item you have in play'
        self.assertTrue(self.holds(text,s,context={'event_card':'item','event_uid':1}))
        s=self.e.scenario(boards=[['item','item'],[]])
        self.assertFalse(self.holds(text,s,context={'event_card':'item','event_uid':1}))

    def test_damage_sum_counts_all_counters_without_resist_reduction(self):
        self.e.cards['other']['keywords']={'Resist':2}
        s=self.e.scenario(boards=[['hero'],[{'card':'other','damage':2},{'card':'other','damage':1}]])
        q=compile_count('1 damage on opposing characters')
        self.assertEqual(self.e.quantity(s,q,0,None),3)

    def test_healing_history_checks_controller_and_target_owner_separately(self):
        s=self.e.scenario(boards=[['hero'],['other']])
        # Opponent removes damage from our character: not our removal event.
        self.e._emit(s,'healed',0,s.players[0].board[0],amount=1,by_owner=1)
        text='you removed 1 or more damage from one of your characters this turn'
        self.assertFalse(self.holds(text,s))
        # We remove damage from theirs: own operation, but not own character.
        self.e._emit(s,'healed',1,s.players[1].board[0],amount=1,by_owner=0)
        self.assertFalse(self.holds(text,s))
        self.assertTrue(self.holds('you removed damage from a character this turn',s))
        self.e._emit(s,'healed',0,s.players[0].board[0],amount=1,by_owner=0)
        self.assertTrue(self.holds(text,s))

    def test_discard_history_is_not_inferred_from_zone_size(self):
        s=self.e.scenario(decks=[['hero','item'],[]])
        s.players[0].discard.extend(s.players[0].deck)
        s.players[0].deck=[]
        text='2 or more cards were put into your discard this turn'
        self.assertFalse(self.holds(text,s))
        self.e._emit(s,'discard_entered',0,card='hero',origin_zone='deck')
        self.assertFalse(self.holds(text,s))
        self.e._emit(s,'discard_entered',0,card='item',origin_zone='deck')
        self.assertTrue(self.holds(text,s))

    def test_source_presence_checks_physical_identity_after_replacement(self):
        s=self.e.scenario(boards=[['item'],[]],decks=[['item'],[]])
        original=s.players[0].board[0].card.instance
        self.assertTrue(self.holds('this item is in play',s,context={'source_instance':original}))
        s.players[0].board[0].card=s.players[0].deck.pop()
        self.assertFalse(self.holds('this item is in play',s,context={'source_instance':original}))

    def test_exerted_named_character_uses_current_state_and_either_split_name(self):
        self.e.cards['other'].update(base_name='Sulley & Boo',names=['Sulley & Boo','Sulley','Boo'])
        s=self.e.scenario(boards=[['hero',{'card':'other','ready':False}],[]])
        text='you have an exerted character named Sulley in play'
        self.assertTrue(self.holds(text,s))
        self.e._ready(s,0,s.players[0].board[1])
        self.assertFalse(self.holds(text,s))
        s.players[0].board[1].ready=False
        self.e._remove(s,0,s.players[0].board[1],'hand')
        self.assertFalse(self.holds(text,s))

    def test_source_damage_and_under_aliases_remain_live_after_changes(self):
        s=self.e.scenario(boards=[['hero'],[]],decks=[['song'],[]])
        b=s.players[0].board[0]
        self.assertTrue(self.holds('this character has no damage on them',s))
        self.assertFalse(self.holds("there's a card under this character",s))
        b.damage=1
        b.under.append({'card':s.players[0].deck.pop(),'faceup':False})
        self.assertFalse(self.holds('this character has no damage on them',s))
        self.assertTrue(self.holds("there's a card under this character",s))

    def test_departed_subject_count_is_not_observers_live_under_count(self):
        s=self.e.scenario(boards=[[{'card':'hero','under':[{'card':'song','faceup':False}]}],[]])
        program=compile_count('card that was under them')
        self.assertEqual(self.e.quantity(s,program,0,1,{'event_under_count':3}),3)

    def test_live_filter_stat_threshold_tracks_modifiers_and_printed_fallback(self):
        s=self.e.scenario(boards=[['hero'],[]])
        b=s.players[0].board[0]
        match={'type':'Character','minimum_stat':{'stat':'strength','value':7}}
        self.assertFalse(self.e._pr_definition_matches('hero',match,b,s))
        b.modifiers['strength']=5
        self.assertTrue(self.e._pr_definition_matches('hero',match,b,s))
        self.assertFalse(self.e._pr_definition_matches('hero',match))

    def test_at_location_filter_needs_live_location_assignment(self):
        s=self.e.scenario(boards=[['hero'],[]])
        b=s.players[0].board[0];match={'type':'Character','at_location':True}
        self.assertFalse(self.e._pr_definition_matches('hero',match,b,s))
        b.location=9
        self.assertTrue(self.e._pr_definition_matches('hero',match,b,s))
        self.assertFalse(self.e._pr_definition_matches('hero',match))

    def test_shared_play_conjunction_allows_one_character_with_both_traits(self):
        self.e.cards['hero']['classifications']=['Seven Dwarfs','Princess']
        s=self.e.scenario(boards=[['hero'],[]])
        text='you have a Seven Dwarfs character and a Princess character in play'
        self.assertTrue(self.holds(text,s))
        self.e.cards['hero']['classifications']=['Seven Dwarfs']
        self.assertFalse(self.holds(text,s))

    def test_departed_location_exerted_resident_fact_is_captured_before_departure(self):
        self.e.cards['item'].update(type='Location',move_cost=0)
        s=self.e.scenario(boards=[['item',{'card':'hero','ready':False}],[]])
        location=s.players[0].board[0];resident=s.players[0].board[1]
        resident.location=location.uid
        context=self.e.source_snapshot(s,location)
        self.e._remove(s,0,location,'discard')
        self.e._ready(s,0,resident)
        self.assertIsNone(resident.location)
        self.assertTrue(self.holds('there was an exerted character here',s,source=1,context=context))
        self.assertFalse(self.holds('there was an exerted character here',s,source=1,context={}))


if __name__=='__main__':
    unittest.main()
