"""Entry-state choices and generated rewards obey 6.7.8 and 6.7.9.

Official Attack of the Vine notes, Merida – Wisp Conjurer: choose exerted entry
as she is put into play. An instructing ability defers generated rewards (6.7.8).
"""
import unittest

import test_resolution
from rules_catalog import compile_effect


class EntryRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def entry(self,key,reward):
        rule=compile_effect({'type':'static','effect':'This character may enter play exerted to '+reward})
        self.assertIsNotNone(rule)
        self.e.cards[key]['statics']=[rule]

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_merida_accepted_entry_draws_during_play_without_exert_event(self):
        self.entry('hero','draw a card.')
        initial=self.e.scenario(hands=[['hero'],[]],decks=[['item'],[]],ink=(2,0))
        accepted=self.e.step(initial,{'kind':'play','index':0,'exerted':True})
        self.assertFalse(accepted.players[0].board[0].ready)
        self.assertEqual(accepted.players[0].hand,['item'])
        self.assertEqual(accepted.players[0].drawn,1)
        self.assertFalse(accepted.entry_queue)
        self.assertFalse(any(r['event']=='exerted' for r in accepted.history))
        declined=self.e.step(initial,{'kind':'play','index':0,'exerted':False})
        self.assertTrue(declined.players[0].board[0].ready)
        self.assertFalse(declined.players[0].hand)
        self.assertEqual(declined.players[0].drawn,0)

    def test_entry_reward_finishes_before_bag_can_resolve(self):
        self.entry('hero','draw a card.')
        self.e.cards['other']['effects']=[compile_effect({'type':'triggered','effect':'During your turn, whenever another character of yours enters play exerted, you may draw a card.'})]
        self.assertIsNotNone(self.e.cards['other']['effects'][0])
        s=self.e.scenario(hands=[['hero'],[]],boards=[['other'],[]],decks=[['item','song'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':True})
        self.assertEqual(s.players[0].drawn,1)
        self.assertEqual(s.players[0].hand,['item'])
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].drawn,2)

    def test_entry_target_choice_precedes_waiting_played_trigger(self):
        self.entry('hero','give chosen character Challenger +3 this turn.')
        self.e.cards['other']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you play a character, gain 1 lore.'})]
        s=self.e.scenario(hands=[['hero'],[]],boards=[['other'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':True})
        self.assertEqual(s.selection['kind'],'target')
        self.assertEqual(len(s.bag),1)
        self.assertTrue(all(a['kind']=='vm_target' for a in self.e.legal_actions(s)))
        s=self.e.step(s,{'kind':'vm_target','target':1})
        self.assertEqual(self.e.keywords(s,s.players[0].board[0])['Challenger'],3)
        self.assertEqual(s.players[0].lore,0)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_instructed_entry_reward_waits_for_parent_count_and_game_state_check(self):
        self.entry('hero','draw a card.')
        self.e.cards['other']['statics']=[compile_effect({'type':'static','effect':'While you have no cards in your hand, this character gets -5 ⛉.'})]
        ability=compile_effect({'type':'action','effect':'Play a character with cost 5 or less for free. Gain 1 lore for each card in your hand.'})
        self.assertIsNotNone(ability)
        self.e.cards['action']['effects']=[ability]
        s=self.e.scenario(hands=[['action','hero'],[]],boards=[['other'],[]],decks=[['item'],[]],ink=(2,0))
        s=self.resolve(self.e.step(s,{'kind':'play','index':0,'exerted':False}))
        choice=next(a for a in self.e.legal_actions(s) if a.get('exerted') is True)
        s=self.e.step(s,choice)
        self.assertEqual(s.players[0].hand,['item'])
        self.assertEqual(s.players[0].lore,0)
        self.assertEqual(len(s.players[0].board),1)
        self.assertIn('other',s.players[0].discard)
        self.assertFalse(s.entry_queue)

    def test_entry_reward_damage_uses_normal_damage_limiters(self):
        self.entry('hero','deal 3 damage to chosen damaged character.')
        self.e.cards['other']['keywords']={'Resist':2}
        s=self.e.scenario(hands=[['hero'],[]],boards=[[],[{'card':'other','damage':1}]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':True})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_target','target':1}])
        s=self.e.step(s,{'kind':'vm_target','target':1})
        self.assertEqual(s.players[1].board[0].damage,2)

    def test_exerted_shift_base_does_not_automatically_accept_entry_reward(self):
        self.entry('shift','draw a card.')
        initial=self.e.scenario(hands=[['shift'],[]],boards=[[{'card':'hero','ready':False,'dry':True}],[]],decks=[['item'],[]],ink=(1,0))
        declined=self.e.step(initial,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertFalse(declined.players[0].board[0].ready)
        self.assertEqual(declined.players[0].drawn,0)
        accepted=self.e.step(initial,{'kind':'shift','index':0,'source':1,'exerted':True})
        self.assertFalse(accepted.players[0].board[0].ready)
        self.assertEqual(accepted.players[0].drawn,1)

    def test_forced_exerted_permission_keeps_optional_reward_separate(self):
        self.entry('hero','draw a card.')
        self.e.cards['other']['statics']=[compile_effect({'type':'static','effect':'You may play characters from your discard. If you do, they enter play exerted.'})]
        initial=self.e.scenario(boards=[['other'],[]],decks=[['hero','item'],[]],ink=(2,0))
        initial.players[0].discard.append(initial.players[0].deck.pop(0))
        choices=[a for a in self.e.legal_actions(initial) if a['kind']=='play_rule' and a.get('method')=='paid']
        self.assertEqual({a['exerted'] for a in choices},{False,True})
        declined=self.e.step(initial,next(a for a in choices if not a['exerted']))
        self.assertFalse(declined.players[0].board[-1].ready)
        self.assertEqual(declined.players[0].drawn,0)
        accepted=self.e.step(initial,next(a for a in choices if a['exerted']))
        self.assertFalse(accepted.players[0].board[-1].ready)
        self.assertEqual(accepted.players[0].drawn,1)

    def test_entry_reward_restores_outer_controller_after_other_player_enters(self):
        self.entry('hero','draw a card.')
        s=self.e.scenario(decks=[[],['hero','item']])
        cid=s.players[1].deck.pop(0)
        self.e.enter_played(s,1,cid,exerted=True,entry_choice=True)
        self.e._run_program(s,[{'op':'lore','amount':2}],0,None,{'success':True,'event':{}})
        self.assertEqual(s.players[1].hand,['item'])
        self.assertEqual([p.lore for p in s.players],[2,0])
        self.assertFalse(s.entry_queue)
        self.e.assert_invariants(s)

    def test_deferred_entry_reward_preserves_fifo_among_generated_action_effects(self):
        self.entry('hero','draw a card.')
        self.e.cards['song']['effects']=[compile_effect({'type':'action','effect':'Draw a card.'})]
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Gain 1 lore for each card in your hand.'})]
        s=self.e.scenario(decks=[['song','hero','action','item','other'],[]])
        song,hero,action=s.players[0].deck[:3];del s.players[0].deck[:3]
        self.e.enter_played(s,0,song,deferred=True)
        self.e.enter_played(s,0,hero,exerted=True,entry_choice=True,deferred=True)
        self.e.enter_played(s,0,action,deferred=True)
        self.e.assert_invariants(s)
        self.e.advance_action_queue(s)
        self.assertEqual(s.pending[0]['card'],'song')
        self.assertFalse(s.players[0].hand)
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['item','other'])
        self.assertEqual(s.pending[0]['card'],'action')
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,2)

    def test_deferred_entry_reward_survives_its_source_banished_by_parent_game_state_check(self):
        self.entry('hero','draw a card.')
        self.e.cards['hero']['statics'].append(compile_effect({'type':'static','effect':'While you have no cards in your hand, this character gets -5 ⛉.'}))
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Play a character with cost 5 or less for free.'})]
        s=self.e.scenario(hands=[['action','hero'],[]],decks=[['item'],[]],ink=(2,0))
        s=self.resolve(self.e.step(s,{'kind':'play','index':0,'exerted':False}))
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('exerted') is True))
        self.assertFalse(s.players[0].board)
        self.assertEqual(s.players[0].hand,['item'])
        self.assertEqual(s.players[0].drawn,1)
        self.assertEqual(set(s.players[0].discard),{'hero','action'})


if __name__=='__main__':
    unittest.main()
