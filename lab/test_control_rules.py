"""Modal and refill behavior from official 6.1.3,6.1.8.1,6.7.6."""
import unittest
import test_resolution
from rules_catalog import compile_effect


class ControlRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_each_player_refills_from_their_own_hand_count(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Each player with fewer than 3 cards in their hand draws until they have 3.'})]
        s=self.e.scenario(hands=[['action','hero'],['item','song']],decks=[['other']*4,['hero']*4],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual([len(p.hand) for p in s.players],[3,3])
        self.assertEqual([p.drawn for p in s.players],[2,1])

    def test_refill_does_not_discard_an_already_larger_hand(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Draw until you have 3 cards in your hand.'})]
        s=self.e.scenario(hands=[['action']+['hero']*4,[]],decks=[['other'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(len(s.players[0].hand),4)
        self.assertEqual(s.players[0].drawn,0)

    def test_modes_choose_both_when_condition_holds_and_each_may_is_separate(self):
        self.e.cards['hero']['classifications']=['Toy']
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Choose one of the following. If you have another Toy character in play, choose both instead: • You may draw a card. • You may gain 2 lore.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],decks=[['item'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_optional','accept':False})
        s=self.e.step(s,{'kind':'vm_optional','accept':True})
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.players[0].lore,2)

    def test_banish_replacement_moves_whole_stack_without_banished_trigger(self):
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'If this character would be banished, put them into your inkwell facedown and exerted instead.'})]
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'When this character is banished, gain 2 lore.'})]
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Banish chosen character.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','under':[{'card':'other','faceup':False}]}],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(s.players[0].inkwell[-2:],['hero','other'])
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(s.players[0].lore,0)
        self.assertFalse(s.bag)

    def test_first_sentence_condition_does_not_gate_later_sentence(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'If you have a Toy character in play, draw a card. Gain 2 lore.'})]
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.players[0].lore,2)

    def test_later_sentence_evaluates_its_own_condition(self):
        self.e.cards['hero']['classifications']=['Toy']
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Draw a card. Then, if you have a Toy character in play, gain 2 lore.'})]
        for board,expected in [([],0),(['hero'],2)]:
            s=self.e.scenario(hands=[['action'],[]],boards=[board,[]],decks=[['item'],[]],ink=(2,0))
            s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
            s=self.resolve(s)
            self.assertEqual(s.players[0].drawn,1)
            self.assertEqual(s.players[0].lore,expected)

    def test_declining_first_sentence_keeps_second_condition_independent(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'You may draw a card. If you have no cards in your hand, gain 2 lore.'})]
        s=self.e.scenario(hands=[['action'],[]],decks=[['hero'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_optional','accept':False})
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.players[0].lore,2)

    def test_unknown_later_clause_rejects_whole_program(self):
        self.assertIsNone(compile_effect({'type':'action','effect':'Draw a card. If you have a Toy character in play, invent a new rule.'}))

    def test_tied_largest_hands_are_frozen_before_either_discards(self):
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':'The player or players with the most cards in their hands choose and discard 2 cards.'})])
        s=self.e.scenario(hands=[['action','hero','item'],['other','song']])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.selection['player'],0)
        s=self.e.step(s,{'kind':'discard_choice','indices':[0,1]})
        self.assertEqual(s.selection['player'],1)
        s=self.e.step(s,{'kind':'discard_choice','indices':[0,1]})
        self.assertEqual([len(p.hand) for p in s.players],[0,0])

    def test_opponent_picks_yes_or_no_but_controller_receives_yes_reward(self):
        text='Chosen opponent chooses YES! or NO!: • YES! You gain 3 lore. • NO! They choose a character of theirs and put that card on the bottom of their deck.'
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':text})])
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],['other']])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.selection['player'],1)
        s=self.e.step(s,{'kind':'vm_choice_mode','index':0})
        self.assertEqual([p.lore for p in s.players],[3,0])

    def test_opponent_no_branch_chooses_own_character_even_with_ward(self):
        text='Chosen opponent chooses YES! or NO!: • YES! You gain 3 lore. • NO! They choose a character of theirs and put that card on the bottom of their deck.'
        self.e.cards['other']['keywords']={'Ward':1}
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':text})])
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],['other']])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_choice_mode','index':1})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_choose','target':2}])
        s=self.e.step(s,{'kind':'vm_choose','target':2})
        s=self.e.step(s,{'kind':'vm_order','index':0})
        self.assertEqual(s.players[1].deck,['other'])
        self.assertEqual([p.lore for p in s.players],[0,0])

    def test_frozen_modifier_count_is_before_earlier_instruction_in_same_effect(self):
        text='Put the top card of your deck into your discard and chosen character gets +1 ¤ this turn for each card in your discard.'
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':text})])
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],decks=[['other'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_target','target':1})
        self.assertEqual(self.e.stat(s.players[0].board[0],'strength',s),2)
        self.assertEqual(s.players[0].discard,['other','action'])

    def test_separate_modifier_effect_counts_after_mill(self):
        text='Put the top card of your deck into your discard. Chosen character gets +1 ¤ this turn for each card in your discard.'
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':text})])
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],decks=[['other'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_target','target':1})
        self.assertEqual(self.e.stat(s.players[0].board[0],'strength',s),3)


if __name__=='__main__':
    unittest.main()
