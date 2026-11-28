"""Actual damage after Resist, first-would-take, and combat base substitution."""
import unittest

import test_resolution
from rules_catalog import compile_effect
from damage_rules import compile_damage_rule


class DamageRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def prevention(self,card='hero'):
        rule=compile_damage_rule({'type':'triggered','effect':"During each opponent's turn, the first time this character would take damage, she takes no damage instead."})
        self.assertIsNotNone(rule)
        self.e.cards[card]['statics']=[rule]

    def resolve_action(self,s,**choice):
        return self.e.step(s,{'kind':'resolve_action',**choice})

    def play_enemy(self,s,target=1):
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        return self.resolve_action(s,target=target)

    def test_post_resist_zero_does_not_consume_first_positive_damage(self):
        self.prevention()
        self.e.cards['hero']['keywords']={'Resist':2}
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':'Deal 1 damage to chosen character.'})])
        self.e.cards['song'].update(cost=0,effects=[compile_effect({'type':'action','effect':'Deal 3 damage to chosen character.'})])
        s=self.e.scenario(boards=[['hero'],[]],hands=[[],['action','song','song']])
        s.active=1
        s=self.play_enemy(s)
        self.assertEqual(s.players[0].board[0].damage,0)
        self.assertFalse(any(k.startswith('prevent_damage:') for k in s.resolved_counts))
        s=self.play_enemy(s)
        self.assertEqual(s.players[0].board[0].damage,0)
        s=self.play_enemy(s)
        self.assertEqual(s.players[0].board[0].damage,1)

    def test_own_turn_does_not_apply_or_consume_prevention(self):
        self.prevention()
        s=self.e.scenario(boards=[['hero'],[]])
        b=s.players[0].board[0]
        self.assertEqual(self.e.modify_damage(s,b,3,'ability'),3)
        self.assertEqual(s.resolved_counts,{})
        s.active=1
        self.assertEqual(self.e.modify_damage(s,b,3,'ability'),0)
        self.assertEqual(self.e.modify_damage(s,b,3,'ability'),3)

    def test_simultaneous_batch_uses_each_physical_characters_own_limit(self):
        self.prevention()
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':'Deal 1 damage to each opposing character.'})])
        s=self.e.scenario(boards=[['hero','hero'],[]],hands=[[],['action','action']])
        s.active=1
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve_action(s,target=None)
        self.assertEqual([b.damage for b in s.players[0].board],[0,0])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve_action(s,target=None)
        self.assertEqual([b.damage for b in s.players[0].board],[1,1])

    def test_put_counters_bypasses_resist_but_can_be_prevented_as_would_take(self):
        self.prevention()
        self.e.cards['hero']['keywords']={'Resist':10}
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':'Put 1 damage counter on each opposing character.'})])
        s=self.e.scenario(boards=[['hero'],[]],hands=[[],['action','action']])
        s.active=1
        for expected in (0,1):
            s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
            s=self.resolve_action(s,target=None)
            self.assertEqual(s.players[0].board[0].damage,expected)

    def test_move_removes_source_counters_even_when_recipient_is_prevented(self):
        self.prevention()
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':'Move up to 2 damage counters from chosen character to chosen opposing character.'})])
        s=self.e.scenario(boards=[['hero'],[{'card':'other','damage':2}]],hands=[[],['action']])
        s.active=1
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve_action(s,target=2,to_target=1,amount=2)
        self.assertEqual(s.players[1].board[0].damage,0)
        self.assertEqual(s.players[0].board[0].damage,0)
        self.assertTrue(any(r['event']=='healed' and r['amount']==2 for r in s.history))
        self.assertFalse(any(r['event']=='damage' and r['uid']==1 for r in s.history))

    def test_challenge_prevention_is_shared_with_later_ability_damage(self):
        self.prevention()
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':'Deal 1 damage to chosen character.'})])
        s=self.e.scenario(boards=[[{'card':'hero','ready':False}],['other']],hands=[[],['action']])
        s.active=1
        s=self.e.step(s,{'kind':'challenge','source':2,'target':1})
        self.assertEqual(s.players[0].board[0].damage,0)
        self.assertEqual(s.players[1].board[0].damage,2)
        s=self.play_enemy(s)
        self.assertEqual(s.players[0].board[0].damage,1)

    def test_cover_and_restore_does_not_reset_same_physical_limit(self):
        self.prevention()
        s=self.e.scenario(boards=[['hero'],[]],decks=[['shift'],[]])
        s.active=1
        b=s.players[0].board[0]
        self.assertEqual(self.e.modify_damage(s,b,1,'ability'),0)
        original=b.card
        replacement=s.players[0].deck.pop()
        b.card=replacement;b.generation+=1
        b.card=original;b.generation+=1
        s.players[0].hand.append(replacement)
        self.assertEqual(self.e.modify_damage(s,b,1,'ability'),1)

    def test_bounce_and_replay_is_a_new_card_for_prevention_limit(self):
        self.prevention()
        s=self.e.scenario(boards=[['hero'],[]])
        s.active=1
        b=s.players[0].board[0]
        self.assertEqual(self.e.modify_damage(s,b,1,'ability'),0)
        original=b.card.instance
        self.e._remove(s,0,b,'hand')
        cid=s.players[0].hand.pop()
        self.e.enter_played(s,0,cid)
        b=s.players[0].board[0]
        self.assertEqual(b.card.instance,original)
        self.assertEqual(self.e.modify_damage(s,b,1,'ability'),0)

    def test_new_opponent_turn_has_a_fresh_first_damage(self):
        self.prevention()
        s=self.e.scenario(boards=[['hero'],[]]);s.active=1
        b=s.players[0].board[0]
        self.assertEqual(self.e.modify_damage(s,b,1,'ability'),0)
        self.assertEqual(self.e.modify_damage(s,b,1,'ability'),1)
        s.turn+=2
        self.assertEqual(self.e.modify_damage(s,b,1,'ability'),0)

    def test_willpower_substitution_changes_both_combat_sides_not_strength(self):
        rule=compile_damage_rule({'type':'static','effect':'During challenges, your characters deal damage with their ⛉ instead of their ¤.'})
        self.assertIsNotNone(rule)
        self.e.cards['item']['statics']=[rule]
        self.e.cards['hero']['keywords']={'Challenger':4}
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever this character challenges another character, draw a card.'})]
        self.e.cards['other']['willpower']=9
        s=self.e.scenario(boards=[['hero','item'],[{'card':'other','ready':False}]],decks=[['song'],[]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':3})
        self.assertEqual(self.e.stat(s.players[0].board[0],'strength',s),6)
        s=self.e.step(s,{'kind':'resolve','index':0,'target':None})
        self.assertEqual(s.players[1].board[0].damage,5)
        self.assertEqual(s.players[0].board[0].damage,2)
        self.assertEqual(self.e.stat(s.players[0].board[0],'strength',s),2)

    def test_willpower_substitution_tracks_modifiers_and_granter_departure(self):
        self.e.cards['item']['statics']=[compile_damage_rule({'type':'static','effect':'During challenges, your characters deal damage with their ⛉ instead of their ¤.'})]
        s=self.e.scenario(boards=[['hero','item'],[]])
        b=s.players[0].board[0]
        b.modifiers['willpower']=3
        self.assertEqual(self.e.challenge_base_damage(s,b,2),8)
        self.e._remove(s,0,s.players[0].board[1],'hand')
        self.assertEqual(self.e.challenge_base_damage(s,b,2),2)

    def test_willpower_substitution_also_applies_to_defending_character(self):
        self.e.cards['item']['statics']=[compile_damage_rule({'type':'static','effect':'During challenges, your characters deal damage with their ⛉ instead of their ¤.'})]
        self.e.cards['hero']['willpower']=15
        self.e.cards['other']['willpower']=7
        s=self.e.scenario(boards=[['hero'],[{'card':'other','ready':False},'item']])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        self.assertEqual(s.players[0].board[0].damage,7)
        self.assertEqual(s.players[1].board[0].damage,2)

    def test_next_dealt_barrier_uses_choice_preserving_damage_program(self):
        effect=compile_damage_rule({'type':'action','effect':'Until the start of your next turn, the next time they would be dealt damage they take no damage instead.'})
        self.assertEqual(effect['operations'],[{'op':'damage_barrier','ref':'event_subject','duration':'next_start'}])

    def test_explicit_resist_bypass_still_applies_first_damage_replacement(self):
        self.prevention()
        self.e.cards['hero']['keywords']={'Resist':9}
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':"Deal 2 damage to chosen character. This damage can't be reduced by Resist."})])
        s=self.e.scenario(boards=[['hero'],[]],hands=[[],['action','action']])
        s.active=1
        s=self.play_enemy(s)
        self.assertEqual(s.players[0].board[0].damage,0)
        s=self.play_enemy(s)
        self.assertEqual(s.players[0].board[0].damage,2)

    def test_put_counter_bypasses_resist_and_cannot_be_dealt_damage(self):
        self.e.cards['hero']['keywords']={'Resist':9}
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':"This character can't be dealt damage."})]
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':'Put 1 damage counter on chosen character.'})])
        s=self.e.scenario(boards=[['hero'],[]],hands=[[],['action']])
        s.active=1
        s=self.play_enemy(s)
        self.assertEqual(s.players[0].board[0].damage,1)
        self.assertEqual(next(row for row in s.history if row['event']=='damage')['method'],'put')

    def test_exact_move_has_no_optional_zero_amount(self):
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':'Move 1 damage counter from chosen character to chosen opposing character.'})])
        s=self.e.scenario(boards=[[{'card':'hero','damage':2}],['other']],hands=[['action'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        choices=self.e.legal_actions(s)
        self.assertEqual(choices,[{'kind':'resolve_action','target':1,'to_target':2,'amount':1}])
        s=self.e.step(s,choices[0])
        self.assertEqual([p.board[0].damage for p in s.players],[1,1])

    def test_move_to_source_does_not_choose_or_redirect_destination(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever this character quests, you may move up to 3 damage from chosen character to this character.'})]
        s=self.e.scenario(boards=[[{'card':'hero','dry':True}],[{'card':'other','damage':2}]])
        s=self.e.step(s,{'kind':'quest','source':1})
        choices=[a for a in self.e.legal_actions(s) if not a.get('skip')]
        self.assertEqual([a['amount'] for a in choices],[0,1,2])
        self.assertEqual({a['to_target'] for a in choices},{1})
        s=self.e.step(s,choices[-1])
        self.assertEqual([p.board[0].damage for p in s.players],[2,0])

    def test_move_all_source_damage_uses_current_amount(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'activated','costs':['1 ⬡'],'effect':'Move all damage from this character to chosen opposing character.'})]
        s=self.e.scenario(boards=[[{'card':'hero','damage':3}],['other']],ink=(1,0))
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='activate'))
        self.assertEqual(self.e.legal_actions(s),[{'kind':'resolve_action','target':1,'to_target':2,'amount':3}])
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertEqual([p.board[0].damage for p in s.players],[0,3])


if __name__=='__main__':
    unittest.main()
