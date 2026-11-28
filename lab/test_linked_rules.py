"""Linked player and card references resolve without equal-name substitution."""
import unittest
import test_resolution
from rules_catalog import compile_effect


class LinkedRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_banished_items_player_draws_after_item_is_gone(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Banish chosen item. Its player draws a card.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[],['item']],decks=[[],['hero']],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(s.players[1].discard,['item'])
        self.assertEqual(s.players[1].hand,['hero'])
        self.assertEqual(s.players[0].drawn,0)

    def test_banish_then_conditional_ramp_goes_to_targets_player(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Banish chosen item. If you do, its player puts the top card of their deck into their inkwell facedown and exerted.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[],['item']],decks=[[],['hero']],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(s.players[1].inkwell,['hero'])
        self.assertEqual(s.players[1].ready_ink,0)
        self.assertEqual([r['player'] for r in s.history if r['event']=='inkwell_entered'],[1])

    def test_source_shuffle_draws_whole_stack_without_copy_loss(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever this character quests, you may shuffle this card into your deck to draw 3 cards.'})]
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'under':[{'card':'item','faceup':False}]}],[]],decks=[['other'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))
        self.assertFalse(s.players[0].board)
        self.assertEqual(sorted(s.players[0].hand),['hero','item','other'])
        self.e.assert_invariants(s)

    def test_draw_stat_then_discard_and_banish_references_original_target(self):
        self.e.cards['hero']['classifications']=['Ally']
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Draw cards equal to the ¤ of chosen Ally character of yours. If you do, choose and discard 2 cards and banish that character.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],decks=[['item','other'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(s.players[0].hand,['item','other'])
        s=self.e.step(s,{'kind':'discard_choice','indices':[0,1]})
        self.assertFalse(s.players[0].board)
        self.assertCountEqual(s.players[0].discard[:2],['item','other'])
        self.assertEqual(s.players[0].discard[2:],['hero','action'])

    def test_lore_uses_live_source_strength_with_explicit_cap(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever this character quests, gain lore equal to her ¤, to a maximum of 6 lore.'})]
        s=self.e.scenario(boards=[[{'card':'hero','dry':True,'modifiers':{'strength':9}}],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,7)

    def test_lore_loss_uses_chosen_damage_cap_and_cannot_be_negative(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Each opponent loses lore equal to the damage on chosen character of yours, to a maximum of 4 lore each. Draw a card.'})]
        self.e.cards['hero']['willpower']=10
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','damage':7}],[]],decks=[['item'],[]],ink=(2,0),lore=(0,3))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(s.players[1].lore,0)
        self.assertEqual(s.players[0].hand,['item'])

    def test_selected_stat_bonus_is_frozen_when_applied(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Chosen character gets +¤ equal to their ⛉ this turn.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        b=s.players[0].board[0]
        self.assertEqual(self.e.stat(b,'strength',s),7)
        b.modifiers['willpower']=2
        self.assertEqual(self.e.stat(b,'strength',s),7)

    def test_another_selected_character_can_belong_to_opponent(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever this character quests, gain lore equal to another chosen exerted character\x27s ◊.'})]
        self.e.cards['other']['lore']=3
        s=self.e.scenario(boards=[[{'card':'hero','dry':True}],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'quest','source':1})
        choices=self.e.legal_actions(s)
        self.assertEqual([a.get('target') for a in choices],[2])
        s=self.e.step(s,choices[0])
        self.assertEqual(s.players[0].lore,4)

    def test_random_discard_is_seeded_and_has_no_player_choice(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Draw 2 cards. Then, discard a card at random.'})]
        start=self.e.scenario(hands=[['action','item'],[]],decks=[['hero','other'],[]],ink=(2,0))
        outcomes=[]
        for _ in range(2):
            s=self.e.step(start,{'kind':'play','index':0,'exerted':False})
            s=self.resolve(s)
            self.assertIsNone(s.selection)
            self.assertEqual(len(s.players[0].hand),2)
            self.assertEqual(len([row for row in s.history if row['event']=='discarded']),1)
            self.e.assert_invariants(s)
            outcomes.append(s.key())
        self.assertEqual(outcomes[0],outcomes[1])


if __name__=='__main__':
    unittest.main()
