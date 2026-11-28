"""CR 6.5 partial replacement and singular ink-drop card instructions."""
from copy import deepcopy
import unittest

import test_resolution
from rules_catalog import compile_catalog,compile_effect
from engine import Engine


TEXT='If you would get an ink drop, you may put the top card of your deck into your inkwell facedown and exerted instead.'


class InkReplacementChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':TEXT})]
        self.set_gain(3)

    def set_gain(self,n):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':f'Get {n} ink drops.'})]

    def start(self,boards=None,decks=None):
        s=self.e.scenario(hands=[['action'],[]],boards=boards or [['hero'],[]],
                          decks=decks if decks is not None else [['item','song','other'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def accept(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_current_core_card_compiles_whole_card(self):
        card=compile_catalog()['definitions']['card:3423']
        self.assertTrue(any(r.get('static')=='ink_drop_replacement' and r.get('replacement')=='top_deck_for_one_drop'
                            for r in card['statics']))
        self.assertTrue(any(r.get('static')=='shift_mode' for r in card['statics']))

    def test_one_counter_is_partially_replaced_in_get_three(self):
        s=self.start()
        self.assertEqual(s.players[0].ink_drops,0)
        self.assertFalse(s.bag)
        s=self.accept(s)
        self.assertEqual(s.players[0].ink_drops,2)
        self.assertEqual(s.players[0].inkwell[-1],'item')
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(s.players[0].deck,['song','other'])
        self.assertIsNone(s.selection)

    def test_replaced_drop_never_notifies_gain_observers(self):
        self.set_gain(1)
        s=self.accept(self.start())
        self.assertEqual(s.players[0].ink_drops,0)
        self.assertFalse(any(r['event'] in {'gain_drop','gain_drops'} for r in s.history))
        self.assertEqual(len([r for r in s.history if r['event']=='inkwell_entered']),1)
        self.assertFalse(s.players[0].inked)

    def test_replacement_emits_only_actual_gain_counts_and_keeps_card_private(self):
        s=self.accept(self.start())
        self.assertEqual(len([r for r in s.history if r['event']=='gain_drop']),2)
        self.assertEqual([r['amount'] for r in s.history if r['event']=='gain_drops'],[2])
        for row in [r for r in s.history if r['event']=='inkwell_entered']:
            self.assertNotIn('card',row)
            self.assertNotIn('card_instance',row)
        self.assertFalse(s.public_events)
        self.assertNotIn('item',str(self.e.observation(s,1)))

    def test_two_instances_offer_source_choice_but_replace_only_one(self):
        s=self.start(boards=[['hero','hero'],[]])
        self.assertEqual(self.e.legal_actions(s),[
            {'kind':'vm_ink_drop_replacement','source':1},
            {'kind':'vm_ink_drop_replacement','source':2},
            {'kind':'vm_ink_drop_replacement','skip':True}])
        s=self.e.step(s,{'kind':'vm_ink_drop_replacement','source':2})
        self.assertEqual(s.players[0].ink_drops,2)
        self.assertEqual(len(s.players[0].deck),2)
        self.assertIsNone(s.selection)

    def test_declining_preserves_entire_gain(self):
        s=self.e.step(self.start(),{'kind':'vm_ink_drop_replacement','skip':True})
        self.assertEqual(s.players[0].ink_drops,3)
        self.assertEqual(s.players[0].deck,['item','song','other'])
        self.assertFalse(any(r['event']=='inkwell_entered' for r in s.history))

    def test_same_resolving_ability_has_one_chance_across_sentences(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Get 3 ink drops. Get 2 ink drops.'})]
        s=self.accept(self.start())
        self.assertEqual(s.players[0].ink_drops,4)
        self.assertEqual([r['amount'] for r in s.history if r['event']=='gain_drops'],[2,2])
        self.assertEqual(len(s.players[0].deck),2)
        self.assertIsNone(s.selection)

    def test_declining_does_not_reoffer_same_replacement_in_same_event(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Get 3 ink drops. Get 2 ink drops.'})]
        s=self.e.step(self.start(),{'kind':'vm_ink_drop_replacement','skip':True})
        self.assertEqual(s.players[0].ink_drops,5)
        self.assertIsNone(s.selection)

    def new_copy_continuation(self):
        effect=compile_effect({'type':'action','effect':'Get 1 ink drop. Play a character from your hand for free. Get 1 ink drop.'})
        self.assertIsNotNone(effect)
        s=self.e.scenario(boards=[['hero'],[]],hands=[['hero'],[]],decks=[['item','song'],[]],ink=(0,0))
        self.e._execute(s,effect,0,None,{})
        return s

    def test_decline_old_copy_does_not_exhaust_new_copy_entering_same_resolution(self):
        # 6.5.5 limits the particular replacement instance; no instance has
        # applied yet, so 6.5.8 does not prohibit this later new copy's chance.
        s=self.e.step(self.new_copy_continuation(),{'kind':'vm_ink_drop_replacement','skip':True})
        self.assertEqual(s.selection['kind'],'play_free')
        s=self.e.step(s,{'kind':'vm_play_free','index':0,'exerted':False})
        self.assertIsNotNone(s.selection)
        self.assertEqual(s.selection['kind'],'ink_drop_replacement')
        self.assertEqual(self.e.legal_actions(s),[
            {'kind':'vm_ink_drop_replacement','source':2},
            {'kind':'vm_ink_drop_replacement','skip':True}])
        s=self.accept(s)
        self.assertEqual(s.players[0].ink_drops,1)
        self.assertEqual(s.players[0].inkwell,['item'])
        self.assertIsNone(s.selection)

    def test_applied_replacement_blocks_new_identical_copy_in_same_resolution(self):
        # Unlike a decline, applying one instance invokes 6.5.8 for this event.
        s=self.accept(self.new_copy_continuation())
        self.assertEqual(s.selection['kind'],'play_free')
        s=self.e.step(s,{'kind':'vm_play_free','index':0,'exerted':False})
        self.assertIsNone(s.selection)
        self.assertEqual(s.players[0].ink_drops,1)
        self.assertEqual(s.players[0].inkwell,['item'])
        self.assertEqual(s.players[0].deck,['song'])

    def test_a_new_resolution_gets_a_new_chance(self):
        s=self.accept(self.start())
        effect=deepcopy(self.e.cards['action']['effects'][0])
        self.e._execute(s,effect,0,None,{})
        self.assertEqual(s.selection['kind'],'ink_drop_replacement')
        s=self.accept(s)
        self.assertEqual(s.players[0].ink_drops,4)
        self.assertEqual(s.players[0].deck,['other'])

    def test_optional_replacement_of_one_with_empty_deck_does_as_much_as_possible(self):
        s=self.accept(self.start(decks=[[],[]]))
        self.assertEqual(s.players[0].ink_drops,2)
        self.assertEqual(len(s.players[0].inkwell),2)
        self.assertIsNone(s.winner)

    def test_affected_player_makes_opposing_gain_replacement_choice(self):
        self.e.cards['action']['effects'][0]['operations'][0]['side']='opponent'
        s=self.start(boards=[[],['hero']],decks=[[],['item','song']])
        self.assertEqual(s.selection['player'],1)
        s=self.accept(s)
        self.assertEqual([p.ink_drops for p in s.players],[0,2])
        self.assertEqual(s.players[1].inkwell,['item'])

    def test_separate_controllers_replacements_apply_to_their_own_gains(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Each player gets 1 ink drop.'})]
        s=self.start(boards=[['hero'],['hero']],decks=[['item'],['song']])
        s=self.accept(s)
        self.assertEqual(s.selection['player'],1)
        s=self.accept(s)
        self.assertEqual([p.ink_drops for p in s.players],[0,0])
        self.assertEqual([len(p.inkwell) for p in s.players],[3,1])

    def test_nonactive_controller_gives_active_player_first_replacement_choice(self):
        # A played-character ability can resolve during the other player's
        # turn. 6.7.6 orders the affected players by turn order, not controller.
        effect=compile_effect({'type':'action','effect':'Each player gets 1 ink drop.'})
        s=self.e.scenario(boards=[['hero'],['hero']],decks=[['item'],['song']],ink=(0,0))
        s.active=1
        self.e._execute(s,effect,0,1,{})
        self.assertEqual(s.selection['player'],1)
        s=self.accept(s)
        self.assertEqual(s.players[1].inkwell,['song'])
        self.assertEqual(s.players[0].deck,['item'])
        self.assertEqual(s.selection['player'],0)
        s=self.accept(s)
        self.assertEqual([p.inkwell for p in s.players],[['item'],['song']])
        self.assertEqual([p.ink_drops for p in s.players],[0,0])
        self.assertIsNone(s.selection)

    def test_port_authority_finishes_gains_for_every_player_before_lore(self):
        # 6.1.2 allows multiple effects in a sentence. Under 6.7.6.1 the
        # gain-drop effect finishes for every player before the lore effect.
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Each player gets 1 ink drop and gains 1 lore.'})]
        s=self.start(boards=[['hero'],['hero']],decks=[['item'],['song']])
        self.assertEqual(s.selection['player'],0)
        self.assertEqual([p.lore for p in s.players],[0,0])
        s=self.accept(s)
        self.assertEqual(s.selection['player'],1)
        self.assertEqual([p.lore for p in s.players],[0,0])
        s=self.accept(s)
        self.assertEqual([p.lore for p in s.players],[1,1])
        self.assertIsNone(s.selection)

    def test_inactive_conditional_replacement_does_not_offer(self):
        self.e.cards['hero']['statics'][0]['condition']={'kind':'source_exerted'}
        s=self.start()
        self.assertIsNone(s.selection)
        self.assertEqual(s.players[0].ink_drops,3)

    def test_zero_gain_does_not_consume_replacement_chance(self):
        self.e.cards['action']['effects'][0]['operations']=[{'op':'gain_drops','amount':0},{'op':'gain_drops','amount':1}]
        s=self.accept(self.start())
        self.assertEqual(s.players[0].ink_drops,0)
        self.assertEqual(len(s.players[0].deck),2)

    def test_get_establishes_fresh_success_after_unrelated_failed_instruction(self):
        self.e.cards['action']['effects'][0]['operations']=[
            {'op':'banish','selector':{'type':'Location','side':'own'}},
            {'op':'gain_drops','amount':1},
            {'op':'lore','amount':2,'requires_previous':True}]
        s=self.e.step(self.start(),{'kind':'vm_ink_drop_replacement','skip':True})
        self.assertEqual(s.players[0].lore,2)

    def test_partial_get_does_not_complete_if_you_do_requirement(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Get 3 ink drops. If you do, gain 2 lore.'})]
        s=self.accept(self.start())
        self.assertEqual(s.players[0].ink_drops,2)
        self.assertEqual(s.players[0].lore,0)

    def test_both_players_gain_must_complete_before_if_you_do_continuation(self):
        self.e.cards['action']['effects'][0]['operations']=[
            {'op':'gain_drops','amount':1,'side':'both'},
            {'op':'lore','amount':2,'requires_previous':True}]
        s=self.accept(self.start())
        self.assertEqual([p.ink_drops for p in s.players],[0,1])
        self.assertEqual(s.players[0].lore,0)

    def test_full_core_chem_ball_followups_require_actual_ink_drop(self):
        catalog=compile_catalog()
        filler=next(cid for cid,c in catalog['definitions'].items()
                    if c['type']=='Character' and not c['effects'] and not c['statics'] and not c['keywords'])
        for ball in ('card:3431','card:3432'):
            for replace in (False,True):
                with self.subTest(ball=ball,replace=replace):
                    e=Engine(catalog)
                    s=e.scenario(boards=[['card:3423',ball],[]],decks=[[filler],[]],ink=(2,0))
                    s=e.step(s,next(a for a in e.legal_actions(s) if a['kind']=='activate'))
                    while not s.selection:
                        s=e.step(s,next(a for a in e.legal_actions(s) if not a.get('skip')))
                    self.assertEqual(s.selection['kind'],'ink_drop_replacement')
                    s=e.step(s,next(a for a in e.legal_actions(s) if bool(a.get('skip'))!=replace))
                    if not replace and s.selection:
                        s=e.step(s,next(a for a in e.legal_actions(s) if a.get('target')==1))
                    self.assertIsNone(s.selection)
                    baymax=s.players[0].board[0]
                    self.assertEqual(s.players[0].ink_drops,0 if replace else 1)
                    if ball=='card:3431':
                        self.assertEqual(e.stat(baymax,'strength',s),5 if replace else 3)
                    else:
                        self.assertEqual(e.keywords(s,baymax).get('Resist',0),0 if replace else 1)


if __name__=='__main__':
    unittest.main()
