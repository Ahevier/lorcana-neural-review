"""Official expected outcomes for static rule modifiers and restrictions."""
from copy import deepcopy
import unittest

from engine import Engine
from static_rules import RuleModifierMixin,compile_static_rule
from rules_catalog import compile_effect
import test_resolution


# Until root integrates the hooks, this adapter demonstrates their exact sites.
# Once hooks exist on Engine, tests exercise the integrated implementation.
if hasattr(Engine,'rule_restricted'):
    Adapter=Engine
else:
    class Adapter(RuleModifierMixin,Engine):
        def restricted(self,s,b,key):
            return super().restricted(s,b,key) or self.rule_restricted(s,b,key)
        def permitted(self,s,b,key):
            return super().permitted(s,b,key) or self.rule_permitted(s,b,key)
        def stat(self,b,name,s=None):
            value=super().stat(b,name,s)
            return self.rule_stat(s,b,name,value) if s else value
        def keywords(self,s,b,only=None):
            value=super().keywords(s,b,only)
            return self.rule_keywords(s,b,value)
        def singing_value(self,s,b):
            return self.rule_singing_value(s,b,super().singing_value(s,b))
        def legal_actions(self,s):
            return self.rule_action_filter(s,super().legal_actions(s))
        def _execute_flat(self,s,effect,owner,source,choice):
            effect=deepcopy(effect)
            for operation in effect['operations']:
                if operation['op']=='grant':
                    _,target=self.find(s,choice.get('target'))
                    if target:
                        operation['keywords']={k:v for k,v in operation['keywords'].items() if not self.rule_restricted(s,target,'gain_'+k)}
            return super()._execute_flat(s,effect,owner,source,choice)
        def add_timed(self,s,owner,target,operation):
            operation=deepcopy(operation)
            operation['keywords']={k:v for k,v in operation.get('keywords',{}).items() if not self.rule_restricted(s,target,'gain_'+k)}
            return super().add_timed(s,owner,target,operation)


class StaticRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)
        self.e.__class__=Adapter

    def rule(self,text):
        compiled=compile_static_rule({'type':'static','effect':text})
        self.assertIsNotNone(compiled,text)
        return compiled

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_6_6_4_floor_applies_after_combining_all_modifiers(self):
        self.e.cards['hero']['strength']=4
        self.e.cards['item']['statics']=[self.rule("Your characters' ¤ can't be reduced below their printed value.")]
        s=self.e.scenario(boards=[['hero','item'],[]])
        b=s.players[0].board[0]
        b.modifiers['strength']=-4
        self.assertEqual(self.e.stat(b,'strength',s),4)
        b.modifiers['strength']+=1
        self.assertEqual(self.e.stat(b,'strength',s),4)
        b.modifiers['strength']+=4
        self.assertEqual(self.e.stat(b,'strength',s),5)

    def test_8_11_3_singing_bonus_combines_with_singer_only_at_location(self):
        self.e.cards['hero'].update(cost=2,keywords={'Singer':4})
        self.e.cards['item'].update(type='Location',move_cost=0,statics=[self.rule('Characters count as having +2 cost to sing songs while here.')])
        s=self.e.scenario(boards=[['hero','item'],[]])
        b=s.players[0].board[0]
        self.assertEqual(self.e.singing_value(s,b),4)
        b.location=2
        self.assertEqual(self.e.singing_value(s,b),6)
        self.assertEqual(self.e.cards[b.card]['cost'],2)
        self.assertEqual(self.e.keywords(s,b)['Singer'],4)

    def test_ready_start_restriction_does_not_prevent_effect_readying(self):
        self.e.cards['hero'].update(names=["Mor'du"])
        self.e.cards['item']['statics']=[self.rule("Your characters not named Mor'du can't ready at the start of your turn.")]
        s=self.e.scenario(boards=[[{'card':'hero','ready':False},{'card':'other','ready':False},'item'],[]])
        s.starting_stage='ready'
        self.assertTrue(self.e._ready(s,0,s.players[0].board[0]))
        self.assertFalse(self.e._ready(s,0,s.players[0].board[1]))
        s.starting_stage=None
        self.assertTrue(self.e._ready(s,0,s.players[0].board[1]))

    def test_opposing_items_ready_restriction_is_relative_to_source_owner(self):
        self.e.cards['hero']['statics']=[self.rule("Opposing items can't ready at the start of their players' turns.")]
        s=self.e.scenario(boards=[['hero',{'card':'item','ready':False}],[{'card':'item','ready':False}]])
        s.starting_stage='ready'
        self.assertTrue(self.e._ready(s,0,s.players[0].board[1]))
        self.assertFalse(self.e._ready(s,1,s.players[1].board[0]))

    def test_king_queen_restriction_affects_both_players_but_only_characters(self):
        self.e.cards['hero']['classifications']=['King']
        self.e.cards['other']['classifications']=['Queen']
        self.e.cards['item']['statics']=[self.rule("King and Queen characters can't quest.")]
        s=self.e.scenario(boards=[['hero','item'],['other']])
        self.assertFalse(any(a['kind']=='quest' for a in self.e.legal_actions(s)))
        s.active=1
        self.assertFalse(any(a['kind']=='quest' for a in self.e.legal_actions(s)))

    def test_location_protection_tracks_resident(self):
        self.e.cards['item'].update(type='Location',move_cost=0,statics=[self.rule("Characters can't be challenged while here.")])
        s=self.e.scenario(boards=[['hero'],[{'card':'other','ready':False,'location':3},'item']])
        self.assertFalse(any(a['kind']=='challenge' and a['target']==2 for a in self.e.legal_actions(s)))
        s.players[1].board[0].location=None
        self.assertTrue(any(a['kind']=='challenge' and a['target']==2 for a in self.e.legal_actions(s)))

    def test_6_1_1_challenge_cost_limiter_does_not_deadlock_reckless(self):
        self.e.cards['hero']['keywords']={'Reckless':1}
        self.e.cards['item'].update(type='Location',move_cost=0,statics=[self.rule("Your locations can't be challenged by characters with cost 2 or less.")])
        s=self.e.scenario(boards=[['hero'],['item']])
        self.assertNotIn({'kind':'challenge','source':1,'target':2},self.e.legal_actions(s))
        self.assertIn({'kind':'end'},self.e.legal_actions(s))
        self.e.cards['hero']['cost']=3
        self.assertIn({'kind':'challenge','source':1,'target':2},self.e.legal_actions(s))
        self.assertNotIn({'kind':'end'},self.e.legal_actions(s))

    def test_one_character_can_challenge_repeatedly_but_second_cannot(self):
        self.e.cards['item']['statics']=[self.rule('Each turn, only one character can challenge.')]
        s=self.e.scenario(boards=[['hero','hero','item'],[{'card':'other','ready':False} ]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':4})
        s.players[0].board[0].ready=True
        actions=self.e.legal_actions(s)
        self.assertIn({'kind':'challenge','source':1,'target':4},actions)
        self.assertNotIn({'kind':'challenge','source':2,'target':4},actions)

    # Known issue A52 (engine-rs crates/engine/tests/fix_a52_one_challenger.rs): the character that challenged is its
    # stack; a card back in play is another character (7.1.6); a card shifted onto it keeps the stack (decision 21,
    # 8.10.5), and whether that stack is still the character that challenged follows B29's interim reading.
    def test_a52_card_back_in_play_is_another_character(self):
        from engine import Permanent
        self.e.cards['item']['statics']=[self.rule('Each turn, only one character can challenge.')]
        s=self.e.scenario(boards=[['hero','item'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':3})
        s.players[0].board=[b for b in s.players[0].board if b.uid!=1]
        s.players[0].board.insert(0,Permanent(uid=s.next_uid,card=self.e._physical(s,'hero'),dry=True))
        s.next_uid+=1
        self.assertFalse(any(a['kind']=='challenge' for a in self.e.legal_actions(s)),'a new card is another character')

    def test_a52_shift_onto_the_challenger_follows_b29(self):
        from unittest import mock
        import expressions
        self.e.cards['item']['statics']=[self.rule('Each turn, only one character can challenge.')]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','hero','item'],[{'card':'other','ready':False}]],ink=(3,0))
        s=self.e.step(s,{'kind':'challenge','source':1,'target':4})
        shift=next(a for a in self.e.legal_actions(s) if a['kind']=='shift' and a['source']==1)
        s=self.e.step(s,shift)
        s.players[0].board[0].ready=True
        self.assertEqual(s.players[0].board[0].uid,1)
        actions=self.e.legal_actions(s)
        self.assertIn({'kind':'challenge','source':1,'target':4},actions,'reading (a): the stack is the character that challenged')
        self.assertNotIn({'kind':'challenge','source':2,'target':4},actions)
        with mock.patch.object(expressions,'SHIFTED_ONTO_SOURCE_IS_STACK',False):
            self.assertNotIn({'kind':'challenge','source':1,'target':4},self.e.legal_actions(s),
                             'reading (b): only the top card that challenged is')

    def test_a52_unshifted_challenger_may_challenge_under_either_reading(self):
        from unittest import mock
        import expressions
        self.e.cards['item']['statics']=[self.rule('Each turn, only one character can challenge.')]
        s=self.e.scenario(boards=[['hero','hero','item'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':4})
        s.players[0].board[0].ready=True
        for stack in (True,False):
            with mock.patch.object(expressions,'SHIFTED_ONTO_SOURCE_IS_STACK',stack):
                actions=self.e.legal_actions(s)
                self.assertIn({'kind':'challenge','source':1,'target':4},actions)
                self.assertNotIn({'kind':'challenge','source':2,'target':4},actions)

    def test_play_restriction_allows_only_after_another_character_was_played(self):
        self.e.cards['hero']['statics']=[self.rule("You can't play this character unless you played another character this turn.")]
        s=self.e.scenario(hands=[['hero','other'],[]],ink=(4,0))
        self.assertFalse(any(a['kind']=='play' and a['index']==0 for a in self.e.legal_actions(s)))
        s=self.e.step(s,{'kind':'play','index':1,'exerted':False})
        self.assertIn({'kind':'play','index':0,'exerted':False},self.e.legal_actions(s))

    def test_global_play_prohibition_blocks_song_singing_but_not_inking(self):
        row=self.rule("Opponents can't play actions with cost 4 or more.")
        row['condition']={'kind':'compare','left':{'kind':'count','zone':'hand','side':'own'},'right':0,'comparison':'eq'}
        self.e.cards['hero']['statics']=[row]
        self.e.cards['song'].update(cost=4)
        self.e.cards['other']['keywords']={'Singer':5}
        s=self.e.scenario(boards=[['hero'],['other']],hands=[[],['song']],ink=(0,4))
        s.active=1
        actions=self.e.legal_actions(s)
        self.assertFalse(any(a['kind'] in {'play','sing','begin_singing'} for a in actions))
        self.assertIn({'kind':'ink','index':0},actions)

    def test_hand_inkability_does_not_change_printed_card_definition(self):
        self.e.cards['hero']['statics']=[self.rule('All cards in your hand count as having ◉.')]
        self.e.cards['action']['inkable']=False
        s=self.e.scenario(boards=[['hero'],[]],hands=[['action'],[]])
        self.assertIn({'kind':'ink','index':0},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'ink','index':0})
        self.assertEqual(s.players[0].ready_ink,1)
        self.assertFalse(self.e.cards['action']['inkable'])

    def test_cannot_gain_blocks_temporary_keyword_instead_of_hiding_it(self):
        self.e.cards['hero']['statics']=[self.rule("This character can't gain Evasive.")]
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Chosen character gains Evasive until the start of your next turn.'})]
        s=self.e.scenario(boards=[['hero'],[]],hands=[['action'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertNotIn('Evasive',self.e.keywords(s,s.players[0].board[0]))
        self.assertTrue(all('Evasive' not in r.get('keywords',{}) for r in s.timed))

    def test_lose_and_cannot_gain_does_not_leave_a_hidden_new_grant(self):
        self.e.cards['other']['keywords']={'Rush':1}
        self.e.cards['item']['statics']=[self.rule("All characters lose Rush and can't gain Rush.")]
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Chosen character gains Rush this turn.'})]
        s=self.e.scenario(boards=[['hero','other','item'],[]],hands=[['action'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertNotIn('Rush',self.e.keywords(s,s.players[0].board[1]))
        self.e._remove(s,0,s.players[0].board[2],'discard')
        self.assertNotIn('Rush',self.e.keywords(s,s.players[0].board[0]))
        self.assertIn('Rush',self.e.keywords(s,s.players[0].board[1]))

    def test_unknown_rule_text_and_mandatory_targeting_remain_uncompiled(self):
        self.assertIsNone(compile_static_rule({'type':'static','effect':"This character can't gain Evasive. It also destroys the moon."}))
        self.assertIsNone(compile_static_rule({'type':'static','effect':'Opponents must choose this character for actions and abilities if able.'}))


if __name__=='__main__':
    unittest.main()
