"""Affected-player replacement order and simultaneous placement (6.5.7–6.5.8)."""
import unittest

import test_resolution
from damage_rules import compile_damage_rule
from rules_catalog import compile_effect


class DamageReplacementChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)
        self.e.cards['hero']['willpower']=12
        self.e.cards['other']['willpower']=12

    def lilo(self):
        self.e.cards['hero']['statics']=[compile_damage_rule({'type':'triggered','effect':"During each opponent's turn, the first time this character would take damage, she takes no damage instead."})]

    def barrier(self,s,uid,owner=0):
        self.e.start_damage(s,{'op':'damage_barrier','ref':'event_subject'},[],owner,None,{'event':{'event_uid':uid}})

    def hit(self,s,uid,amount=2,method='deal',remaining=None,owner=1):
        self.e._run_program(s,[{'op':'damage','ref_uid':uid,'amount':amount,'method':method}]+list(remaining or []),owner,None,{'success':True,'event':{}})
        return s

    def choose(self,s,name):
        index=next(i for i,r in enumerate(s.selection['options']) if r['replacement']==name)
        return self.e.step(s,{'kind':'vm_damage_replacement','index':index})

    def test_lilo_or_barrier_is_controlled_by_affected_player(self):
        self.lilo()
        initial=self.e.scenario(boards=[['hero'],[]]);self.barrier(initial,1);initial.active=1
        initial=self.hit(initial,1,remaining=[{'op':'lore','amount':3}])
        self.assertEqual((initial.selection['owner'],initial.selection['player']),(1,0))
        self.assertEqual(initial.players[0].board[0].damage,0)
        self.assertEqual([a['kind'] for a in self.e.legal_actions(initial)],['vm_damage_replacement','vm_damage_replacement'])
        # Known issue B01 (rules 1.2.1, 6.5.1, 6.5.7): the event is the occasion both name ("the
        # first time ... would take damage", "the next time ... would be dealt damage"), so either
        # choice uses up both: the barrier rows are gone and Lilo's use is counted. (This used to
        # pin the one not chosen staying.)
        lilo=self.choose(initial,'first_damage_prevention')
        self.assertEqual(lilo.players[1].lore,3)
        self.assertFalse([r for r in lilo.timed if r.get('damage_replacement')])
        self.assertTrue(any(k.startswith('prevent_damage:') for k in lilo.resolved_counts))
        shield=self.choose(initial,'next_dealt_prevention')
        self.assertEqual(shield.players[1].lore,3)
        self.assertFalse([r for r in shield.timed if r.get('damage_replacement')])
        self.assertTrue(any(k.startswith('prevent_damage:') for k in shield.resolved_counts))

    def test_unselected_protection_is_used_up_by_the_same_event(self):
        # Known issue B01 (rules 1.2.1, 6.5.1, 6.5.7.3; the Winterspell Q&A on Lilo - Bundled Up:
        # "It doesn't apply to damage she would take after that"): the one not selected was waiting
        # for this same event, so it is used up too and the next positive event is taken in full.
        # (This test used to pin it remaining for that event, as
        # test_unselected_protection_remains_for_next_positive_event.)
        self.lilo()
        initial=self.e.scenario(boards=[['hero'],[]]);self.barrier(initial,1);initial.active=1
        initial=self.hit(initial,1)
        for selected in ('first_damage_prevention','next_dealt_prevention'):
            with self.subTest(selected=selected):
                s=self.choose(initial,selected)
                self.assertEqual(s.players[0].board[0].damage,0)
                s=self.hit(s,1)
                self.assertIsNone(s.selection)
                self.assertEqual(s.players[0].board[0].damage,2)

    def test_duplicate_barriers_choose_one_then_all_instances_cease(self):
        s=self.e.scenario(boards=[['hero'],[]]);self.barrier(s,1);self.barrier(s,1);s.active=1
        s=self.hit(s,1)
        self.assertEqual(len(s.selection['options']),2)
        self.assertTrue(all(r['replacement']=='next_dealt_prevention' for r in s.selection['options']))
        s=self.e.step(s,{'kind':'vm_damage_replacement','index':1})
        self.assertFalse(s.timed)
        s=self.hit(s,1)
        self.assertEqual(s.players[0].board[0].damage,2)

    def test_resist_zero_consumes_would_dealt_barrier_but_not_would_take_lilo(self):
        self.lilo();self.e.cards['hero']['keywords']={'Resist':2}
        s=self.e.scenario(boards=[['hero'],[]]);self.barrier(s,1);s.active=1
        s=self.hit(s,1,amount=2)
        self.assertIsNone(s.selection)
        self.assertEqual(len(s.timed),0)
        self.assertFalse(s.resolved_counts)
        s=self.hit(s,1,amount=3)
        self.assertIsNone(s.selection)
        self.assertTrue(s.resolved_counts)
        self.assertEqual(s.players[0].board[0].damage,0)
        s=self.hit(s,1,amount=3)
        self.assertEqual(s.players[0].board[0].damage,1)

    def test_would_be_dealt_barrier_does_not_prevent_put_or_move(self):
        s=self.e.scenario(boards=[['hero','other'],[]]);self.barrier(s,1)
        s=self.hit(s,1,method='put')
        self.assertEqual(s.players[0].board[0].damage,2)
        self.assertEqual(len(s.timed),1)
        self.assertEqual(self.e.modify_damage(s,s.players[0].board[0],1,'move'),1)
        self.assertEqual(len(s.timed),1)
        s=self.hit(s,1)
        self.assertEqual(s.players[0].board[0].damage,2)
        self.assertFalse(s.timed)

    def test_simultaneous_damage_waits_for_replacements_before_any_placement(self):
        self.lilo()
        effect=compile_effect({'type':'action','effect':'Deal 2 damage to each opposing character.'})
        self.e.cards['action'].update(cost=0,effects=[effect])
        s=self.e.scenario(boards=[['hero','other'],[]],hands=[[],['action']]);self.barrier(s,1);s.active=1
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':None})
        self.assertEqual([b.damage for b in s.players[0].board],[0,0])
        self.assertFalse(any(r['event']=='damage' for r in s.history))
        s=self.choose(s,'first_damage_prevention')
        self.assertEqual([b.damage for b in s.players[0].board],[0,2])
        self.assertEqual([r['uid'] for r in s.history if r['event']=='damage'],[2])
        self.assertEqual(s.players[1].discard,['action'])

    def test_batch_opcode_resumes_independent_following_effect(self):
        self.lilo()
        effect=compile_effect({'type':'action','effect':'Put 2 damage counters on each opposing character.'})
        self.assertEqual(effect['operations'][0]['op'],'batch_damage')
        s=self.e.scenario(boards=[['hero','other'],[]]);s.active=1
        self.e._run_program(s,effect['operations']+[{'op':'lore','amount':1}],1,None,{'success':True,'event':{}})
        # Rapunzel cannot replace putting counters. Lilo applies automatically.
        self.assertIsNone(s.selection)
        self.assertEqual([b.damage for b in s.players[0].board],[0,2])
        self.assertEqual(s.players[1].lore,1)

    def test_combat_snapshots_both_sides_and_uses_active_player_choice_order(self):
        self.lilo()
        s=self.e.scenario(boards=[['other'],[{'card':'hero','ready':False}]],decks=[['item'],['song']])
        self.barrier(s,1);self.barrier(s,1);self.barrier(s,2,owner=1)
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        self.assertEqual(s.selection['player'],0)
        self.assertEqual([b.damage for p in s.players for b in p.board],[0,0])
        s=self.e.step(s,{'kind':'vm_damage_replacement','index':0})
        self.assertEqual(s.selection['player'],1)
        self.assertEqual([b.damage for p in s.players for b in p.board],[0,0])
        self.assertFalse(any(r['event']=='damage' for r in s.history))
        s=self.choose(s,'first_damage_prevention')
        self.assertIsNone(s.challenge)
        self.assertEqual([b.damage for p in s.players for b in p.board],[0,0])

    def test_multiple_simultaneous_instances_on_same_target_are_one_would_take(self):
        self.lilo()
        s=self.e.scenario(boards=[['hero'],[]]);s.active=1
        self.e.start_damage_batch(s,[{'target':1,'amount':2,'method':'deal'},{'target':1,'amount':3,'method':'deal'}])
        self.assertEqual(s.players[0].board[0].damage,0)
        self.assertEqual(len(s.resolved_counts),1)

    def test_damage_cost_choice_blocks_effect_until_cost_fully_resolves(self):
        effect=compile_effect({'type':'activated','costs':['Deal 1 damage to this character'],'effect':'Gain 2 lore.'})
        self.assertIsNotNone(effect)
        self.e.cards['hero']['effects']=[effect]
        s=self.e.scenario(boards=[['hero'],[]]);self.barrier(s,1);self.barrier(s,1)
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='activate')
        s=self.e.step(s,action)
        self.assertEqual(s.selection['kind'],'damage_replacement')
        self.assertEqual(len(s.pending),1)
        self.assertEqual(s.players[0].lore,0)
        s=self.e.step(s,{'kind':'vm_damage_replacement','index':0})
        self.assertEqual(s.players[0].board[0].damage,0)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'resolve_action','target':None}])
        s=self.e.step(s,{'kind':'resolve_action','target':None})
        self.assertEqual(s.players[0].lore,2)

    def test_barrier_duration_survives_ability_source_departure_and_expires_next_start(self):
        s=self.e.scenario(boards=[['hero','item'],[]])
        self.barrier(s,1)
        self.e._remove(s,0,s.players[0].board[1],'discard')
        s.turn=2;self.e.expire_timed(s,'start')
        self.assertEqual(len(s.timed),1)
        s.turn=3;self.e.expire_timed(s,'start')
        self.assertFalse(s.timed)
        s=self.hit(s,1)
        self.assertEqual(s.players[0].board[0].damage,2)

    def test_actual_support_event_creates_barrier_bound_to_chosen_character(self):
        effect=compile_effect({'type':'triggered','effect':'Whenever one of your characters is chosen for Support, until the start of your next turn, the next time they would be dealt damage they take no damage instead.'})
        self.assertIsNotNone(effect)
        self.e.cards['hero']['effects']=[effect]
        self.e.cards['other']['keywords']={'Support':1}
        s=self.e.scenario(boards=[['hero','other','shift'],[]])
        s=self.e.step(s,{'kind':'quest','source':2})
        s=self.e.step(s,{'kind':'resolve','index':0,'target':3})
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual(s.timed[-1]['target'],3)
        self.e._remove(s,0,s.players[0].board[0],'discard')
        s.active=1
        s=self.hit(s,3)
        self.assertEqual(self.e.find(s,3)[1].damage,0)
        self.assertFalse(s.timed)

    def test_damage_cost_is_affordable_when_resist_reduces_taken_damage_to_zero(self):
        effect=compile_effect({'type':'activated','costs':['Deal 1 damage to this character'],'effect':'Gain 2 lore.'})
        self.e.cards['hero'].update(effects=[effect],keywords={'Resist':1})
        s=self.e.scenario(boards=[['hero'],[]])
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='activate'))
        self.assertEqual(s.players[0].board[0].damage,0)
        record=next(r for r in s.history if r['event']=='damage_dealt')
        # 1.9.5: still dealt; the amount dealt is the total after Resist (1.9.4.3, 8.8.1).
        self.assertEqual((record['amount'],record['taken_amount']),(0,0))
        s=self.e.step(s,{'kind':'resolve_action','target':None})
        self.assertEqual(s.players[0].lore,2)

    def test_cannot_be_dealt_damage_prevents_paying_a_deal_damage_cost(self):
        effect=compile_effect({'type':'activated','costs':['Deal 1 damage to this character'],'effect':'Gain 2 lore.'})
        self.e.cards['hero'].update(effects=[effect],statics=[compile_effect({'type':'static','effect':"This character can't be dealt damage."})])
        s=self.e.scenario(boards=[['hero'],[]])
        self.assertFalse(any(a['kind']=='activate' for a in self.e.legal_actions(s)))


if __name__=='__main__':
    unittest.main()
