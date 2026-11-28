"""Independent Ready/Set/Draw and pinned end-of-own-turn deck-out checks.

CR3.2.1.1–.4 orders atomic Ready before during-turn activation, start-duration
expiry and at-start triggers; CR1.8.1 checks state only after the step completes.
"""
import unittest

import test_resolution
from rules_catalog import compile_effect,condition


class PhaseAuditChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def event(testcase,event,amount=1,**listen):
        return {'trigger':'event','listen':{'events':[event],'side':'own',**listen},
                'operations':[{'op':'lore','amount':amount}],'cost':{},'optional':False,'alternative':None}

    def test_atomic_ready_observers_see_every_card_and_ink_ready(self):
        self.e.cards['hero']['effects']=[self.event('readied',self=True,source_condition=condition('you have 2 or more ready characters in play'))]
        s=self.e.scenario(boards=[[],[{'card':'hero','ready':False},{'card':'other','ready':False},{'card':'item','ready':False}]],decks=[['song']*3,['song']*3],ink=(0,2))
        s.players[1].ready_ink=0
        snapshots=[];emit=self.e._emit
        def capture(state,event,*args,**kwargs):
            if event=='readied':
                snapshots.append(([b.ready for b in state.players[1].board],state.players[1].ready_ink))
            return emit(state,event,*args,**kwargs)
        self.e._emit=capture
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual(snapshots,[([True,True,True],2)]*3)
        self.assertEqual(len(s.bag),1)
        self.assertEqual((s.starting_stage,s.players[1].drawn),('set',0))
        s=self.resolve(s)
        self.assertEqual((s.players[1].lore,s.players[1].drawn),(1,1))

    def test_ready_attempt_happens_before_start_duration_expires(self):
        s=self.e.scenario(boards=[[],[{'card':'hero','ready':False}]],decks=[['song']*3,['song']*3])
        self.e.add_timed(s,1,s.players[1].board[0],{'duration':'next_start','restrictions':{'ready':True}})
        s=self.e.step(s,{'kind':'end'})
        self.assertFalse(s.players[1].board[0].ready)
        self.assertTrue(self.e.can_ready(s,1,s.players[1].board[0]))

    def test_start_trigger_source_condition_is_checked_after_ready(self):
        self.e.cards['hero']['effects']=[self.event('turn_start',source_condition={'kind':'source_exerted'})]
        s=self.e.scenario(boards=[[],[{'card':'hero','ready':False}]],decks=[['song']*3,['song']*3])
        s=self.e.step(s,{'kind':'end'})
        self.assertTrue(s.players[1].board[0].ready)
        self.assertFalse(s.bag)
        self.assertEqual(s.players[1].lore,0)

    def test_readied_grant_triggers_before_its_start_duration_expires(self):
        s=self.e.scenario(boards=[[],[{'card':'hero','ready':False}]],decks=[['song']*3,['song']*3])
        self.e.add_timed(s,1,s.players[1].board[0],{'duration':'next_start','effects':[self.event('readied',self=True)]})
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual(len(s.bag),1)
        self.assertFalse(s.timed)
        s=self.resolve(s)
        self.assertEqual(s.players[1].lore,1)

    def test_during_own_and_opponent_turn_effects_begin_after_readied_events(self):
        self.e.cards['hero']['effects']=[self.event('readied',1,self=True,during='own'),self.event('turn_start',2,during='own')]
        self.e.cards['other']['effects']=[self.event('readied',4,side='opponent',during='opponent')]
        s=self.e.scenario(boards=[['other'],[{'card':'hero','ready':False}]],decks=[['song']*3,['song']*3])
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual(len(s.bag),1)
        self.assertEqual(s.bag[0]['effect']['operations'][0]['amount'],2)
        s=self.resolve(s)
        self.assertEqual([p.lore for p in s.players],[0,2])

    def test_during_turn_statics_are_absent_in_ready_gap_then_active_at_start_trigger(self):
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'During your turn, this character gets +2 ¤.'})]
        s=self.e.scenario(boards=[[],[{'card':'hero','ready':False}]],decks=[['song']*3,['song']*3])
        values=[];emit=self.e._emit
        def capture(state,event,*args,**kwargs):
            if event in {'readied','turn_start'}:
                values.append((event,self.e.stat(state.players[1].board[0],'strength',state)))
            return emit(state,event,*args,**kwargs)
        self.e._emit=capture
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual(values,[('readied',2),('turn_start',4)])

    def test_explicit_target_next_ready_restriction_remains_active_during_ready_gap(self):
        s=self.e.scenario(boards=[[],[{'card':'hero','ready':False}]],decks=[['song']*3,['song']*3])
        self.e.add_timed(s,0,s.players[1].board[0],{'duration':'target_next_ready','restrictions':{'ready':True}})
        s=self.e.step(s,{'kind':'end'})
        self.assertFalse(s.players[1].board[0].ready)
        self.assertFalse(s.timed)

    def test_ready_cap_excludes_stone_by_day_native_restriction(self):
        self.e.cards['other']['statics']=[{'static':'cannot_ready_hand_at_least','amount':3,'ability_name':'Stone by Day'}]
        s=self.e.scenario(hands=[[],['hero','song','item']],boards=[[],[{'card':'other','ready':False},{'card':'shift','ready':False},{'card':'item','ready':False}]],decks=[['song']*3,['song']*3])
        self.e._run_program(s,[{'op':'next_ready_cap','maximum':1}],0,None,{'success':True,'event':{}})
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_applied_ready','target':2}])
        s=self.e.step(s,{'kind':'vm_applied_ready','target':2})
        self.assertFalse(s.players[1].board[0].ready)
        self.assertTrue(s.players[1].board[1].ready)
        self.assertTrue(s.players[1].board[2].ready)

    def test_nonactive_empty_deck_loses_only_at_its_own_turn_end(self):
        s=self.e.scenario(decks=[['song'],[]])
        s=self.e.step(s,{'kind':'end'})
        self.assertIsNone(s.winner)
        self.assertEqual(s.active,1)
        self.assertTrue(s.players[1].failed_draw)
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual(s.winner,0)

    def test_end_trigger_can_refill_empty_deck_before_final_end_check(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'At the end of your turn, put this card on the top of your deck.'})]
        self.assertIsNotNone(self.e.cards['hero']['effects'][0])
        s=self.e.scenario(boards=[['hero'],[]],decks=[[],['song']*2])
        self.e._draw(s.players[0],1,s,0)
        self.assertTrue(s.players[0].failed_draw)
        s=self.e.step(s,{'kind':'end'})
        self.assertIsNone(s.winner)
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_zone_stack_order','index':0})
        self.assertIsNone(s.winner)
        self.assertEqual((s.active,s.players[0].deck),(1,['hero']))


if __name__=='__main__':
    unittest.main()
