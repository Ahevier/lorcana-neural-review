"""Source references use physical identity and last-known details (6.7.7)."""
from copy import deepcopy
import json
import unittest

import test_resolution
from rules_catalog import effect,compile_effect
from shift_rules import compile_shift_variant


class LastKnownChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def resolve(self,s,index=0,**choice):
        return self.e.step(s,{'kind':'resolve','index':index,**choice})

    def source_lore_effect(self,trigger='quests'):
        return effect(trigger,[{'op':'lore','amount':{'kind':'source_stat','stat':'strength'}}])

    def test_departure_refreshes_modified_source_stats(self):
        self.e.cards['hero']['effects']=[self.source_lore_effect()]
        s=self.e.scenario(boards=[['hero'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        b=s.players[0].board[0]
        b.modifiers.update(strength=3,willpower=2,lore=4)
        b.damage=2
        self.e._remove(s,0,b,'hand')
        context=s.bag[0]['effect']['event_context']
        self.assertEqual([context['source_strength'],context['source_willpower'],context['source_lore']],[5,7,5])
        self.assertEqual(context['damage'],2,'the snapshot records the damage it had')
        # A quest trigger reads its source's damage as it resolves: a card that left play has
        # none (1.9.6); 6.7.7 keeps characteristics only.
        self.assertEqual(self.e.quantity(s,{'kind':'source_damage'},0,1,context),0)
        s=self.resolve(s,target=None)
        self.assertEqual(s.players[0].lore,6)  # 1 quest plus last-known 5 strength

    def test_current_physical_source_is_queried_at_resolution(self):
        self.e.cards['hero']['effects']=[self.source_lore_effect()]
        s=self.e.scenario(boards=[['hero'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        s.players[0].board[0].modifiers['strength']=4
        s=self.resolve(s,target=None)
        self.assertEqual(s.players[0].lore,7)

    def test_active_resolver_keeps_snapshot_before_banishing_itself(self):
        program=effect('quests',[{'op':'self_op','operation':{'op':'modify','stat':'strength','amount':4}},
                                 {'op':'banish_source'},
                                 {'op':'lore','amount':{'kind':'source_stat','stat':'strength'}}])
        self.e.cards['hero']['effects']=[program]
        s=self.e.scenario(boards=[['hero'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        s=self.resolve(s,target=None)
        self.assertEqual(s.players[0].discard,['hero'])
        self.assertEqual(s.players[0].lore,7)

    def test_temporary_return_preserves_original_source_in_same_uid(self):
        mode=compile_shift_variant({'type':'keyword','keyword':'Temporary Shift','keywordValueNumber':1})
        end_effect=self.source_lore_effect('event')
        end_effect['listen']={'events':['turn_end'],'side':'own'}
        self.e.cards['shift'].update(keywords={},statics=[mode],strength=10,effects=[end_effect])
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(1,0),decks=[['item'],['other']])
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='shift_variant')
        s=self.e.step(s,action)
        temporary=s.players[0].board[0].card.instance
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual(len(s.bag),2)
        # Resolve Temporary return before the card's other end-turn trigger.
        s=self.resolve(s,1,target=None)
        self.assertEqual(s.players[0].board[0].card,'hero')
        self.assertEqual(s.bag[0]['effect']['event_context']['source_instance'],temporary)
        s.players[0].board[0].modifiers['strength']=90
        s=self.resolve(s,0,target=None)
        self.assertEqual(s.players[0].lore,10)

    def test_later_departure_of_replacement_does_not_overwrite_old_source(self):
        self.e.cards['hero']['keywords']={'Support':1}
        self.e.cards['shift']['strength']=50
        s=self.e.scenario(boards=[['hero','other'],[]],decks=[['shift'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        old=s.players[0].board[0]
        old.modifiers['strength']=3
        self.e._remove(s,0,old,'hand')
        replacement=deepcopy(old)
        replacement.card=s.players[0].deck.pop()
        replacement.modifiers={}; replacement.generation+=1
        s.players[0].board.append(replacement)
        self.e._remove(s,0,replacement,'discard')
        s=self.resolve(s,target=2)
        self.assertEqual(self.e.stat(s.players[0].board[0],'strength',s),7)

    def test_support_uses_live_strength_while_same_source_remains(self):
        self.e.cards['hero']['keywords']={'Support':1}
        s=self.e.scenario(boards=[['hero','other'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        s.players[0].board[0].modifiers['strength']=3
        s=self.resolve(s,target=2)
        self.assertEqual(self.e.stat(s.players[0].board[1],'strength',s),7)

    def test_restored_same_physical_card_can_use_live_values_again(self):
        s=self.e.scenario(boards=[['hero'],[]])
        b=s.players[0].board[0]
        context=self.e.source_snapshot(s,b)
        b.generation+=1
        b.modifiers['strength']=30
        self.assertIs(self.e.live_source(s,1,context),b)
        self.assertEqual(self.e.quantity(s,{'kind':'source_stat','stat':'strength'},0,1,context),32)

    def test_present_tense_under_count_finds_nothing_once_the_source_left_play(self):
        """"For each card under him" on a quest trigger is read as it resolves (6.2.4). Once the
        card has left play its cards are no longer in a stack (5.1.1.7) and 6.7.7 keeps no state:
        nothing is under him."""
        self.e.cards['hero']['effects']=[effect('quests',[{'op':'lore','amount':{'kind':'under_count'}}])]
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'under':[{'card':'item','faceup':False}]}],[]],decks=[['song'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        b=s.players[0].board[0]
        b.under.append({'card':s.players[0].deck.pop(),'faceup':False})
        self.e._remove(s,0,b,'hand')
        s=self.resolve(s,target=None)
        self.assertEqual(s.players[0].lore,1)  # the quest's 1 lore and nothing for the pile

    def test_own_departure_trigger_counts_the_cards_that_were_under_it(self):
        """"When this character is banished, … for each card that was under him" (Goofy - Ghost
        of Jacob Marley) asks, in the past tense, for the pile he had in play."""
        banished=effect('event',[{'op':'lore','amount':{'kind':'under_count'}}])
        banished['listen']={'events':['banished'],'side':'own','self':True}
        self.e.cards['hero']['effects']=[banished]
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'under':[{'card':'item','faceup':False},{'card':'song','faceup':False}]}],[]])
        self.e._remove(s,0,s.players[0].board[0],'discard')
        s=self.resolve(s,target=None)
        self.assertEqual(s.players[0].lore,2)

    def test_numeric_shift_cover_freezes_old_source_snapshot_and_reads_the_stack(self):
        self.e.cards['hero']['effects']=[self.source_lore_effect()]
        self.e.cards['shift']['strength']=50
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(1,0))
        s=self.e.step(s,{'kind':'quest','source':1})
        s.players[0].board[0].modifiers['strength']=3
        # Exercise the card-play subtransition while an older trigger waits,
        # as an explicit Shift instruction can do during another resolution.
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False},check_legal=False)
        self.assertEqual(s.bag[0]['effect']['event_context']['source_strength'],5)
        s=self.resolve(s,target=None)
        # B29's interim reading (a): the covered hero is still in play under the shifted card
        # (decision 21), and "this character" is the stack, so its ¤ is the shifted card's 50 plus
        # the +3 that applied to the card it was put on (8.10.5): 1 + 53 lore. The snapshot above
        # (5) is only the last-known value for after the stack has left play. It used to be 1 + 5.
        self.assertEqual(s.players[0].lore,54)

    def test_floating_source_snapshot_refreshes_at_actual_departure(self):
        delayed=self.source_lore_effect('event')
        delayed['listen']={'events':['turn_end'],'side':'own'}
        self.e.cards['hero']['effects']=[effect('quests',[{'op':'spawn_trigger','effect':delayed,'once':True}])]
        s=self.e.scenario(boards=[['hero'],[]],decks=[['item'],['other']])
        s=self.e.step(s,{'kind':'quest','source':1})
        s=self.resolve(s,target=None)
        s.players[0].board[0].modifiers['strength']=3
        self.e._remove(s,0,s.players[0].board[0],'hand')
        s=self.e.step(s,{'kind':'end'})
        s=self.resolve(s,target=None)
        self.assertEqual(s.players[0].lore,6)

    def test_enter_played_preserves_deferred_action_payment_context_without_charging(self):
        program=effect('action',[{'op':'lore','amount':1}])
        program['condition']={'kind':'source_played_with_drop'}
        self.e.cards['action']['effects']=[program]
        s=self.e.scenario(hands=[['action'],[]],ink=(2,0))
        cid=s.players[0].hand.pop()
        self.e.enter_played(s,0,cid,paid=2,spent_drops=1,deferred=True)
        self.assertEqual(s.players[0].ready_ink,2)
        self.assertEqual(s.players[0].ink_drops,0)
        self.e.advance_action_queue(s)
        s=self.e.step(s,{'kind':'resolve_action','target':None})
        self.assertEqual(s.players[0].lore,1)
        self.assertEqual(s.players[0].discard,['action'])

    def test_snapshots_do_not_expose_physical_or_hidden_under_ids(self):
        self.e.cards['hero']['effects']=[self.source_lore_effect()]
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'under':[{'card':'item','faceup':False}]}],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        for seat in (0,1):
            observed=self.e.observation(s,seat)
            encoded=json.dumps(observed)
            for key in ['source_instance','event_instance','card_instance','under_instances']:
                self.assertNotIn(key,encoded)
            self.assertIsNone(observed['players'][0]['board'][0]['under'][0]['card'])

    def test_under_put_records_public_receiver_not_hidden_card(self):
        s=self.e.scenario(boards=[['hero'],[]],decks=[['item'],[]])
        b=s.players[0].board[0]
        b.under.append({'card':s.players[0].deck.pop(),'faceup':False})
        self.e._emit(s,'under_put',0,b)
        self.assertEqual(s.history[-1]['card'],'hero')
        self.assertIsNone(self.e.observation(s,1)['players'][0]['board'][0]['under'][0]['card'])


class LastKnownStateCards(unittest.TestCase):
    """Real catalog cards: present-tense state conditions read the card as it is when the effect
    resolves (6.2.4); only a past-tense text on the card's own leaving reads the state it had."""

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def settle(self,s):
        while s.selection or s.bag or s.pending:
            s=self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))
        return s

    def test_john_smith_put_into_the_inkwell_first_gains_nothing(self):
        """Ursula - Deal Maker's BY THE WAY puts John Smith - Snow Tracker into the inkwell before
        his FOLLOW THE TRACKS ("if this character is exerted …, gain 1 lore") resolves. In the
        inkwell he is no character (5.3.1) and 6.7.7 keeps no state, so the "if" is false."""
        e=self.e
        john=self.by['John Smith - Snow Tracker']
        s=e.scenario(boards=[[{'card':self.by['Ursula - Deal Maker'],'dry':True,'ready':False},
                              {'card':john,'dry':True,'ready':False}],[]],
                     decks=[[self.filler]*5,[self.filler]*5])
        s=e.step(s,{'kind':'end'})
        ursula=next(i for i,q in enumerate(s.bag) if q['card']!=john)
        s=e.step(s,{'kind':'resolve','index':ursula,'target':None})
        s=e.step(s,next(a for a in e.legal_actions(s) if a.get('target')==2))
        self.assertEqual([e.cards[b.card]['label'] for b in s.players[0].board],['Ursula - Deal Maker'])
        s=self.settle(s)
        self.assertEqual(s.players[0].lore,0)

    def test_merlin_banished_in_a_challenge_remembers_his_card(self):
        """Merlin - Completing His Research: "if he had a card under him, draw 2 cards"."""
        e=self.e
        merlin={'card':self.by['Merlin - Completing His Research'],'dry':True,'ready':False,
                'under':[{'card':self.filler,'faceup':False}]}
        s=e.scenario(boards=[[self.by['Abigail Callaghan - Seasoned Test Pilot']],[merlin]],
                     decks=[[self.filler]*5,[self.filler]*5])
        s=e.step(s,{'kind':'challenge','source':1,'target':2})
        s=self.settle(s)
        self.assertEqual(s.players[1].discard.count(self.by['Merlin - Completing His Research']),1)
        self.assertEqual(len(s.players[1].hand),2)


if __name__=='__main__':
    unittest.main()
