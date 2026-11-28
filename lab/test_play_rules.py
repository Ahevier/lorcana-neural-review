"""Alternate play costs and zone permissions from official 4.3/6.1.7/6.7.8."""
from copy import deepcopy
import unittest

from engine import Engine,IllegalAction
from play_rules import PlayMixin,compile_play_rule
from rules_catalog import compile_effect
import test_resolution


if hasattr(Engine,'extra_play_actions'):
    Adapter=Engine
else:
    class Adapter(PlayMixin,Engine):
        def rule_can_play(self,s,owner,cid):
            return super().rule_can_play(s,owner,cid) and self.play_rule_can_play(s,owner,cid)
        def legal_actions(self,s):
            return self.rule_action_filter(s,super().legal_actions(s)+self.extra_play_actions(s))
        def _execute(self,s,effect,owner,source,choice):
            if len(effect['operations'])==1 and effect['operations'][0]['op']=='playrule_permission':
                return self.start_play_rule(s,effect['operations'][0],[],owner,source,{'event':effect.get('event_context',{})})
            return super()._execute(s,effect,owner,source,choice)
        def step(self,state,action,check_legal=True):
            if action['kind']!='play_rule':
                return super().step(state,action,check_legal)
            if check_legal and action not in self.legal_actions(state):
                raise IllegalAction(str(action))
            s=deepcopy(state)
            self.perform_play_rule(s,action)
            s.trace.append({'seat':state.active,'turn':state.turn,'action':action})
            if not s.selection and not s.pending:
                self._check(s);self.advance_action_queue(s)
                if not s.pending:
                    self._advance_phases(s)
            self.assert_invariants(s)
            return s


class PlayRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)
        self.e.__class__=Adapter

    def compile(self,text,kind='static'):
        result=compile_play_rule({'type':kind,'effect':text})
        self.assertIsNotNone(result,text)
        return result

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def discard_first(self,s):
        card=s.players[0].deck.pop(0);s.players[0].discard.append(card)
        return card

    def give_discard_permission(self):
        self.e.cards['hero']['statics']=[self.compile('While this character is exerted, you may play characters from your discard. If you do, they enter play exerted.')]

    def grant_remember_me(self,s):
        operation=self.compile("For the rest of this turn, you may play characters from your discard. If you do, they enter play exerted and you can't play characters with the same name as characters you played this way this turn.",'action')['operations'][0]
        self.e.start_play_rule(s,operation,[],0,None,{'event':{}})

    def test_conditional_free_play_preserves_paid_and_shift_choices(self):
        self.e.cards['other'].update(names=['Lilo'],base_name='Lilo')
        self.e.cards['shift']['statics']=[self.compile('If you have a character named Lilo in play, you can play this character for free.')]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','other'],[]],ink=(2,0))
        actions=self.e.legal_actions(s)
        self.assertTrue(any(a['kind']=='play' for a in actions))
        self.assertTrue(any(a['kind']=='shift' for a in actions))
        free=next(a for a in actions if a['kind']=='play_rule')
        self.assertEqual(free['method'],'free')
        s=self.e.step(s,free)
        self.assertEqual(len(s.players[0].board),3)
        self.assertEqual(s.players[0].board[0].card,'hero')
        self.assertEqual(s.players[0].ready_ink,2)

    def test_free_play_consumes_next_payment_modifier_without_spending_ink(self):
        self.e.cards['hero']['statics']=[self.compile('You may play this character for free.')]
        s=self.e.scenario(hands=[['hero'],[]],ink=(2,0))
        s.timed.append({'target':None,'owner':0,'payment_modifier':True,'filter':{'type':'Character'},'amount':1,'expires_phase':'end','expires_turn':1})
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='play_rule'))
        self.assertEqual(s.players[0].ready_ink,2)
        self.assertFalse(any(r.get('payment_modifier') for r in s.timed))
        self.assertEqual(next(r for r in s.history if r['event']=='played')['paid'],0)

    def test_free_action_is_immediate_and_precedes_game_state_check(self):
        self.e.cards['action']['statics']=[self.compile('You may play this action for free.')]
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Draw a card.'})]
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':'While you have no cards in your hand, this character gets -5 ⛉.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero'],[]],decks=[['item'],[]])
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='play_rule'))
        self.assertTrue(s.pending)
        self.assertEqual(len(s.players[0].board),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['item'])
        self.assertEqual(len(s.players[0].board),1)

    def test_self_free_bottom_cost_chooses_exact_copy_and_is_paid_in_full(self):
        self.e.cards['hero']['statics']=[self.compile('You may put a Toy character card from your discard on the bottom of your deck to play this character for free.')]
        self.e.cards['other']['classifications']=['Toy']
        s=self.e.scenario(hands=[['hero'],[]],decks=[['other','other','item'],[]])
        first=self.discard_first(s);second=self.discard_first(s)
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='play_rule' and a['bottom_cost_index']==1)
        s=self.e.step(s,action)
        self.assertEqual(s.players[0].discard[0].instance,first.instance)
        self.assertEqual(s.players[0].deck[-1].instance,second.instance)
        self.assertEqual(s.players[0].board[0].card,'hero')

    def test_paid_discard_permission_is_live_and_enters_character_exerted(self):
        self.give_discard_permission()
        s=self.e.scenario(boards=[[{'card':'hero','ready':False,'dry':True}],[]],decks=[['other'],[]],ink=(2,0))
        card=self.discard_first(s)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='play_rule' and a['method']=='paid'))
        b=s.players[0].board[1]
        self.assertEqual(b.card.instance,card.instance)
        self.assertFalse(b.ready)
        self.assertFalse(b.dry)
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(s.players[0].discard,[])
        self.e._ready(s,0,s.players[0].board[0])
        self.assertFalse(self.e.extra_play_actions(s))

    def test_discard_permission_offers_standard_shift_and_preserves_dry_base(self):
        self.give_discard_permission()
        s=self.e.scenario(boards=[[{'card':'hero','ready':False,'dry':True}],[]],decks=[['shift'],[]],ink=(1,0))
        self.discard_first(s)
        actions=self.e.extra_play_actions(s)
        self.assertFalse(any(a['method']=='paid' for a in actions))
        s=self.e.step(s,next(a for a in actions if a['method']=='shift'))
        b=s.players[0].board[0]
        self.assertEqual(b.card,'shift')
        self.assertEqual(b.under[0]['card'],'hero')
        self.assertTrue(b.dry)
        self.assertFalse(b.ready)
        self.assertEqual(s.players[0].ready_ink,0)

    def test_discard_discount_counts_announced_discard_card_before_removal(self):
        self.give_discard_permission()
        self.e.cards['shift']['statics']=[compile_effect({'type':'static','effect':'For each character card in your discard, you pay 1 ⬡ less to play this character.'})]
        s=self.e.scenario(boards=[[{'card':'hero','ready':False,'dry':True}],[]],decks=[['shift'],[]])
        self.discard_first(s)
        s=self.e.step(s,next(a for a in self.e.extra_play_actions(s) if a['method']=='shift'))
        self.assertEqual(s.players[0].board[0].card,'shift')
        self.assertEqual(next(r for r in s.history if r['event']=='played')['paid'],0)

    def test_discard_permission_includes_temporary_shift_variant(self):
        self.give_discard_permission()
        self.e.cards['shift'].update(keywords={},statics=[{'static':'shift_mode','variant':'temporary','base':'same_name','temporary':True,'amount':1}])
        s=self.e.scenario(boards=[[{'card':'hero','ready':False,'dry':True}],[]],decks=[['shift','other','other'],['item','item']],ink=(1,0))
        card=self.discard_first(s)
        s=self.e.step(s,next(a for a in self.e.extra_play_actions(s) if a['method']=='shift_variant'))
        self.assertEqual(s.players[0].board[0].card.instance,card.instance)
        s=self.e.step(s,{'kind':'end'})
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand[0].instance,card.instance)
        self.assertEqual(s.players[0].board[0].card,'hero')

    def test_paid_from_discard_never_temporarily_adds_card_to_hand(self):
        self.give_discard_permission()
        self.e.cards['other']['statics']=[compile_effect({'type':'static','effect':'If you have 3 or more cards in your hand, you pay 1 ⬡ less to play this character.'})]
        s=self.e.scenario(hands=[['action','item'],[]],boards=[[{'card':'hero','ready':False,'dry':True}],[]],decks=[['other'],[]],ink=(1,0))
        self.discard_first(s)
        self.assertFalse(any(a['method']=='paid' for a in self.e.extra_play_actions(s)))

    def test_remember_me_name_lock_applies_to_other_play_methods_and_expires(self):
        self.e.cards['hero']['statics']=[self.compile('You may play this character for free.')]
        s=self.e.scenario(hands=[['shift','hero'],[]],decks=[['hero','other','other'],['item','item']],ink=(2,0))
        self.discard_first(s);self.grant_remember_me(s)
        s=self.e.step(s,next(a for a in self.e.extra_play_actions(s) if a['zone']=='discard' and a['method']=='paid'))
        actions=self.e.legal_actions(s)
        self.assertFalse(any(a['kind'] in {'play','shift','shift_variant','play_rule'} for a in actions))
        s=self.e.step(s,{'kind':'end'})
        s=self.e.step(s,{'kind':'end'})
        self.assertTrue(any(a['kind']=='play_rule' for a in self.e.legal_actions(s)))

    def test_under_permission_uses_faceup_cards_without_exposing_hidden_identity(self):
        s=self.e.scenario(boards=[[{'card':'item','under':[{'card':'hero','faceup':True},{'card':'other','faceup':False}]}],[]],ink=(2,0))
        operation=self.compile('This turn, you may play characters from under this item.','action')['operations'][0]
        self.e.start_play_rule(s,operation,[],0,1,{'event':{}})
        actions=self.e.extra_play_actions(s)
        self.assertEqual({a['index'] for a in actions},{0})
        s=self.e.step(s,next(a for a in actions if a['method']=='paid'))
        self.assertEqual(s.players[0].board[1].card,'hero')
        self.assertEqual(len(s.players[0].board[0].under),1)
        self.assertFalse(self.e.extra_play_actions(s))

    def test_under_permission_tracks_particular_item_below_multiple_shift_cards(self):
        self.e.cards['item'].update(names=['Potato'],base_name='Potato')
        self.e.cards['shift'].update(keywords={},statics=[{'static':'shift_mode','variant':'potato','base_filter':{'type':'Item','names':['Potato']},'amount':0}])
        self.e.cards['other'].update(names=['hero'],base_name='hero',keywords={'Shift':0},shift_names=['hero'])
        s=self.e.scenario(hands=[['shift','other'],[]],boards=[[{'card':'item','under':[{'card':'hero','faceup':True}]}],[]],ink=(2,0))
        operation=self.compile('This turn, you may play characters from under this item.','action')['operations'][0]
        self.e.start_play_rule(s,operation,[],0,1,{'event':{}})
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='shift_variant'))
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertEqual([u['card'] for u in s.players[0].board[0].under],['shift','item','hero'])
        self.assertEqual({a['index'] for a in self.e.extra_play_actions(s) if a['zone']=='under'},{2})

    def test_forbidden_action_cannot_use_self_free_or_free_instruction(self):
        self.e.cards['other'].update(type='Item',statics=[{'static':'rule_modifier','rule':'play_forbidden','scope':'opposing','filter':{'type':'Action'},'minimum_cost':4}])
        self.e.cards['song'].update(cost=4,statics=[self.compile('You may play this card for free.')])
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Play an action with cost 4 or less for free.'})]
        s=self.e.scenario(hands=[['action','song'],[]],boards=[[],['other']],ink=(2,0))
        self.assertFalse(any(a['kind']=='play_rule' and a['index']==1 for a in self.e.legal_actions(s)))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['song'])
        self.assertIsNone(s.selection)
        self.assertEqual(s.action_queue,[])
        self.assertEqual(s.players[0].discard,['action'])

    def test_name_lock_blocks_native_shift_variants_and_instruction_free_play(self):
        self.e.cards['shift'].update(keywords={},statics=[{'static':'shift_mode','variant':'temporary','base':'same_name','temporary':True,'amount':0}])
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':'Play a character with cost 2 or less for free.'})])
        s=self.e.scenario(hands=[['shift','hero','action'],[]],decks=[['hero','other'],[]],ink=(2,0))
        self.discard_first(s);self.grant_remember_me(s)
        s=self.e.step(s,next(a for a in self.e.extra_play_actions(s) if a['zone']=='discard' and a['method']=='paid'))
        self.assertTrue(self.e.variant_shift_actions(s,0,self.e.cards['shift']))
        self.assertFalse(any(a['kind']=='shift_variant' for a in self.e.legal_actions(s)))
        s=self.e.step(s,{'kind':'play','index':2,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['shift','hero'])
        self.assertIsNone(s.selection)

    def test_under_permission_does_not_switch_to_identical_giver_copy(self):
        s=self.e.scenario(boards=[[{'card':'item','under':[{'card':'hero','faceup':True}]},
                                  {'card':'item','under':[{'card':'other','faceup':True}]}],[]],ink=(2,0))
        operation=self.compile('This turn, you may play characters from under this item.','action')['operations'][0]
        self.e.start_play_rule(s,operation,[],0,1,{'event':{}})
        self.e._remove(s,0,s.players[0].board[0],'discard')
        self.assertFalse(self.e.extra_play_actions(s))
        self.assertEqual(s.players[0].board[0].under[0]['card'],'other')

    def test_free_play_consumes_conditional_modifier_before_hand_card_leaves(self):
        self.e.cards['hero']['statics']=[self.compile('You may play this character for free.')]
        self.e.cards['item']['statics']=[{'static':'payment_modifier','scope':'friendly','filter':{'type':'Character'},
            'amount':1,'limit':1,'condition':{'kind':'compare','left':{'kind':'count','zone':'hand','side':'own'},'right':3,'comparison':'ge'}}]
        s=self.e.scenario(hands=[['hero','action','song'],[]],boards=[['item'],[]])
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='play_rule'))
        self.assertEqual([value for key,value in s.resolved_counts.items() if key.startswith('payment:')],[1])
        self.assertEqual(len(s.players[0].hand),2)

    def test_instruction_free_play_consumes_modifier_before_origin_changes(self):
        self.e.cards['item']['statics']=[{'static':'payment_modifier','scope':'friendly','filter':{'type':'Character'},
            'amount':1,'limit':1,'condition':{'kind':'compare','left':{'kind':'count','zone':'hand','side':'own'},'right':3,'comparison':'ge'}}]
        self.e.cards['action'].update(cost=0,effects=[compile_effect({'type':'action','effect':'Play a character with cost 2 or less for free.'})])
        s=self.e.scenario(hands=[['action','hero','item','song'],[]],boards=[['item'],[]])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_play_free','index':0,'exerted':False})
        self.assertEqual([value for key,value in s.resolved_counts.items() if key.startswith('payment:')],[1])

    def test_unknown_cost_clause_is_not_a_free_play_permission(self):
        self.assertIsNone(compile_play_rule({'type':'static','effect':'You may put a Toy character card from your discard on the bottom of your deck to play this character for free. Destroy the moon.'}))

    def start_instruction(self,s,text,source=None):
        program=self.compile(text,'action')
        self.e._execute(s,program,0,source,{})
        return s

    def reveal_top(self,s):
        return self.start_instruction(s,'Reveal the top card of your deck. You may play it as if it were in your hand. Otherwise, put it in your discard.')

    def test_paid_top_reveal_uses_real_hand_size_when_calculating_cost(self):
        self.e.cards['hero'].update(cost=4,statics=[{'static':'payment_modifier','scope':'self','filter':{},
            'amount':{'kind':'count','zone':'hand','side':'own'}}])
        s=self.e.scenario(hands=[['song'],[]],decks=[['hero'],[]],ink=(3,0))
        s=self.reveal_top(s)
        self.assertEqual(s.public_events,[{'event':'reveal','player':0,'card':'hero'}])
        self.assertEqual(self.e.observation(s,1)['players'][0]['hand_size'],1)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='paid'))
        self.assertEqual(s.players[0].hand,['song'])
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(next(r for r in s.history if r['event']=='played')['paid'],3)

    def test_paid_top_can_decline_and_only_revealed_card_goes_to_discard(self):
        s=self.e.scenario(decks=[['hero','song'],[]],ink=(2,0))
        top=s.players[0].deck[0]
        s=self.reveal_top(s)
        self.assertTrue(any(a.get('method')=='paid' for a in self.e.legal_actions(s)))
        s=self.e.step(s,{'kind':'vm_playrule','decline':True})
        self.assertEqual(s.players[0].discard[0].instance,top.instance)
        self.assertEqual(s.players[0].deck,['song'])
        self.assertEqual(s.players[0].ready_ink,2)
        self.assertFalse(any(r['event']=='discarded' for r in s.history))

    def test_unaffordable_or_forbidden_top_play_still_reveals_then_discards(self):
        self.e.cards['item']['statics']=[compile_effect({'type':'static','effect':"Opponents can't play actions with cost 2 or more."})]
        s=self.e.scenario(decks=[['action'],[]],boards=[[],['item']],ink=(5,0))
        s=self.reveal_top(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_playrule','decline':True}])
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertEqual(s.players[0].discard,['action'])
        self.assertFalse(any(r['event']=='played' for r in s.history))

    def test_paid_top_offers_standard_shift_from_deck_without_hand_transfer(self):
        s=self.e.scenario(hands=[['song'],[]],boards=[['hero'],[]],decks=[['shift'],[]],ink=(1,0))
        s=self.reveal_top(s)
        actions=self.e.legal_actions(s)
        self.assertFalse(any(a.get('method')=='paid' for a in actions))
        s=self.e.step(s,next(a for a in actions if a.get('method')=='shift'))
        b=s.players[0].board[0]
        self.assertEqual(b.card,'shift')
        self.assertEqual(b.under[0]['card'],'hero')
        self.assertEqual(s.players[0].hand,['song'])
        self.assertEqual(s.players[0].ready_ink,0)

    def test_paid_top_song_can_be_sung_and_singing_context_reaches_queued_action(self):
        self.e.cards['song']['effects']=[compile_effect({'type':'action','effect':'If a character sang this song, draw a card.'})]
        s=self.e.scenario(boards=[['hero'],[]],decks=[['song','item'],[]])
        s=self.reveal_top(s)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='sing' and not a['together']))
        self.assertFalse(s.players[0].board[0].ready)
        self.assertTrue(s.pending[0]['effect']['event_context']['sang_this_song'])
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['item'])
        self.assertEqual(s.players[0].discard,['song'])

    def test_paid_top_song_retains_sing_together_choice(self):
        self.e.cards['song'].update(cost=5,keywords={'Sing Together':3},effects=[compile_effect({'type':'action','effect':'Gain 1 lore.'})])
        s=self.e.scenario(boards=[['hero','other'],[]],decks=[['song'],[]])
        s=self.reveal_top(s)
        choices=[a for a in self.e.legal_actions(s) if a.get('method')=='sing']
        self.assertEqual(len(choices),1)
        self.assertEqual(choices[0]['singers'],[1,2])
        s=self.e.step(s,choices[0])
        self.assertTrue(all(not b.ready for b in s.players[0].board))
        self.assertEqual(len([r for r in s.history if r['event']=='sung' and r['together']]),2)
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_paid_top_retains_conditional_self_free_option(self):
        self.e.cards['hero']['statics']=[self.compile('If you have a character named Lilo in play, you can play this character for free.')]
        self.e.cards['other'].update(base_name='Lilo',names=['Lilo'])
        s=self.e.scenario(boards=[['other'],[]],decks=[['hero'],[]])
        s=self.reveal_top(s)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='free'))
        self.assertEqual([b.card for b in s.players[0].board],['other','hero'])

    def test_optional_reveal_can_be_declined_before_card_becomes_public(self):
        program=self.compile('You may reveal the top card of your deck. If you do, you may play it. Otherwise, put it into your discard.','action')
        s=self.e.scenario(decks=[['hero'],[]])
        self.e._execute(s,program,0,None,{'skip':True})
        self.assertEqual(s.public_events,[])
        self.assertEqual(s.players[0].deck,['hero'])
        self.assertIsNone(s.selection)

    def test_free_discard_action_resolves_before_exact_card_bottom_cleanup(self):
        self.e.cards['song']['effects']=[compile_effect({'type':'action','effect':'Draw a card.'})]
        s=self.e.scenario(decks=[['song','item'],[]])
        replayed=self.discard_first(s)
        s=self.start_instruction(s,'You may play a song card with cost 4 or less from your discard for free, then put it on the bottom of your deck instead of into your discard.')
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='free'))
        self.assertEqual(s.players[0].discard,[])
        self.assertEqual(s.players[0].deck,['item'])
        self.assertTrue(s.pending)
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['item'])
        self.assertEqual(s.players[0].deck[-1].instance,replayed.instance)
        self.assertEqual(s.players[0].discard,[])
        self.assertFalse(any(r['event']=='discard_entered' and r.get('origin_zone')=='play' for r in s.history))
        self.assertFalse(any(row.get('cleanup_instance') for row in s.timed))

    def test_bottom_replay_selects_one_physical_copy_and_does_not_redirect_other_copy(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Gain 1 lore.'})]
        s=self.e.scenario(decks=[['action','action'],[]])
        first=self.discard_first(s);second=self.discard_first(s)
        s=self.start_instruction(s,'You may play an action with cost 5 or less from your discard for free, then put that action card on the bottom of your deck instead of into your discard.')
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('index')==1));s=self.resolve(s)
        self.assertEqual(s.players[0].discard[0].instance,first.instance)
        self.assertEqual(s.players[0].deck[-1].instance,second.instance)
        self.assertEqual(s.players[0].lore,1)

    def test_explicit_free_shift_from_discard_costs_no_ink_or_drops(self):
        self.e.cards['shift']['keywords']['Shift']=9
        s=self.e.scenario(boards=[[{'card':'hero','ready':False,'dry':True}],[]],decks=[['shift','other'],[]])
        shifted=self.discard_first(s)
        s.timed.append({'target':None,'owner':0,'payment_modifier':True,'filter':{'type':'Character'},'amount':1,'expires_phase':'end','expires_turn':1})
        s=self.start_instruction(s,'Shift a character from your discard for free.')
        choices=self.e.legal_actions(s)
        self.assertTrue(choices)
        self.assertTrue(all(a.get('method')=='shift' for a in choices))
        s=self.e.step(s,choices[0])
        b=s.players[0].board[0]
        self.assertEqual(b.card.instance,shifted.instance)
        self.assertTrue(b.dry)
        self.assertFalse(b.ready)
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertFalse(any(row.get('payment_modifier') for row in s.timed))
        self.assertEqual(next(r for r in s.history if r['event']=='played')['paid'],0)

    def test_explicit_free_drop_shift_waives_required_drop_cost(self):
        self.e.cards['shift'].update(keywords={},statics=[{'static':'shift_mode','variant':'drop','amount':0,'required_drops':3,'base':'same_name'}])
        s=self.e.scenario(boards=[['hero'],[]],decks=[['shift'],[]])
        self.discard_first(s)
        s=self.start_instruction(s,'Shift a character from your discard for free.')
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='shift_variant'))
        self.assertEqual(s.players[0].board[0].card,'shift')
        self.assertEqual(s.players[0].ink_drops,0)
        self.assertFalse(any(r['event']=='drop_removed' for r in s.history))

    def test_free_play_or_shift_preserves_both_choices_and_filter(self):
        self.e.cards['shift'].update(cost=8,classifications=['Robot'],keywords={'Shift':7})
        s=self.e.scenario(hands=[['shift','other'],[]],boards=[['hero'],[]])
        s=self.start_instruction(s,'You may play or shift a Robot character with cost 8 or less for free.')
        choices=self.e.legal_actions(s)
        self.assertEqual({a['method'] for a in choices},{'free','shift'})
        self.assertTrue(all(a['index']==0 for a in choices))
        s=self.e.step(s,next(a for a in choices if a['method']=='free'))
        self.assertEqual([b.card for b in s.players[0].board],['hero','shift'])

    def test_free_replay_obeys_rule_can_play_and_does_not_offer_singing_or_shift(self):
        self.e.cards['item']['statics']=[compile_effect({'type':'static','effect':"Opponents can't play actions with cost 2 or more."})]
        s=self.e.scenario(decks=[['song'],[]],boards=[['hero'],['item']])
        self.discard_first(s)
        s=self.start_instruction(s,'You may play a song card with cost 4 or less from your discard for free, then put it on the bottom of your deck instead of into your discard.')
        self.assertIsNone(s.selection)
        self.assertEqual(s.players[0].discard,['song'])
        self.e.cards['item']['statics']=[]
        s=self.start_instruction(s,'You may play a song card with cost 4 or less from your discard for free, then put it on the bottom of your deck instead of into your discard.')
        self.assertTrue(all(a['method']=='free' for a in self.e.legal_actions(s)))

    def accept_optionals(self,s):
        while s.selection and s.selection.get('kind')=='optional':
            s=self.e.step(s,{'kind':'vm_optional','accept':True})
        return s

    def test_target_cost_bound_song_permission_keeps_exerted_card_cost(self):
        program=compile_effect({'type':'action','effect':"Exert chosen opposing ready character. Then, you may play a song with cost equal to or less than the exerted character's cost for free."})
        self.assertIsNotNone(program)
        self.e.cards['song']['cost']=3
        self.e.cards['other']['cost']=3
        s=self.e.scenario(hands=[['song','action'],[]],boards=[[],['other']])
        self.e._execute(s,program,0,None,{'target':1})
        s=self.accept_optionals(s)
        self.assertFalse(s.players[1].board[0].ready)
        self.assertEqual({a['index'] for a in self.e.legal_actions(s)},{0})
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertEqual(s.players[0].hand,['action'])
        self.assertEqual(next(r for r in s.history if r['event']=='played')['paid'],0)

    def test_banished_target_name_permission_uses_printed_dual_names(self):
        self.e.cards['hero'].update(base_name='Mickey Mouse & Minnie Mouse',names=['Mickey Mouse & Minnie Mouse','Mickey Mouse','Minnie Mouse'])
        self.e.cards['other'].update(base_name='Minnie Mouse',names=['Minnie Mouse'])
        program=compile_effect({'type':'action','effect':'Banish chosen character of yours. You may play a character with the same name as that character for free.'})
        self.assertIsNotNone(program)
        s=self.e.scenario(hands=[['other','shift'],[]],boards=[['hero'],[]])
        self.e._execute(s,program,0,None,{'target':1});s=self.accept_optionals(s)
        self.assertEqual(s.players[0].discard,['hero'])
        self.assertEqual({a['index'] for a in self.e.legal_actions(s)},{0})
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertEqual(s.players[0].board[0].card,'other')

    def test_banish_cost_card_fact_survives_and_limits_free_play_by_printed_cost(self):
        self.e.cards['hero']['cost']=5
        self.e.cards['shift']['cost']=7
        ability=compile_effect({'type':'activated','costs':['⟳','1 ⬡','Banish chosen character of yours'],
            'effect':'Play a character with cost up to 2 more than the banished character for free.'})
        self.assertIsNotNone(ability)
        self.e.cards['item']['effects']=[ability]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','item'],[]],ink=(1,0))
        instance=s.players[0].board[0].card.instance
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='activate'))
        self.assertEqual(s.pending[0]['effect']['event_context']['banished_cost_card'].instance,instance)
        s=self.resolve(s)
        self.assertTrue(all(a['method']=='free' for a in self.e.legal_actions(s)))
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertEqual([b.card for b in s.players[0].board],['item','shift'])

    def test_recovered_character_reference_plays_only_recovered_physical_copy(self):
        self.e.cards['other'].update(base_name='Tod',names=['Tod'])
        program=compile_effect({'type':'action','effect':'Return a character card from your discard to your hand. If that character is named Tod, you may play him for free.'})
        self.assertIsNotNone(program)
        s=self.e.scenario(hands=[['other'],[]],decks=[['other','other'],[]])
        recovered=self.discard_first(s);self.discard_first(s)
        self.e._execute(s,program,0,None,{})
        s=self.e.step(s,{'kind':'vm_recover','index':0});s=self.accept_optionals(s)
        self.assertEqual({a['index'] for a in self.e.legal_actions(s)},{1})
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertEqual(s.players[0].board[0].card.instance,recovered.instance)
        self.assertEqual(s.players[0].hand,['other'])

    def test_wrong_recovered_name_cannot_play_an_existing_named_hand_card(self):
        self.e.cards['other'].update(base_name='Tod',names=['Tod'])
        program=compile_effect({'type':'action','effect':'Return a character card from your discard to your hand. If that character is named Tod, you may play him for free.'})
        s=self.e.scenario(hands=[['other'],[]],decks=[['hero'],[]])
        self.discard_first(s)
        self.e._execute(s,program,0,None,{})
        s=self.e.step(s,{'kind':'vm_recover','index':0});s=self.accept_optionals(s)
        self.assertIsNone(s.selection)
        self.assertEqual(s.players[0].hand,['other','hero'])
        self.assertEqual(s.players[0].board,[])

    def test_inkcaster_rush_and_delayed_banish_follow_played_target_through_shift(self):
        self.e.cards['item']['effects']=[compile_effect({'type':'activated','costs':['⟳','3 ⬡'],
            'effect':"Play a character with cost 5 or less for free. They gain Rush. At the end of your turn, banish them."})]
        s=self.e.scenario(hands=[['hero','shift'],[]],boards=[['item'],[]],decks=[['other'],['other']],ink=(4,0))
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='activate'));s=self.resolve(s)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['index']==0))
        self.assertIn('Rush',self.e.keywords(s,s.players[0].board[1]))
        self.e._remove(s,0,s.players[0].board[0],'discard')
        s=self.e.step(s,{'kind':'shift','index':0,'source':2,'exerted':False})
        self.assertIn('Rush',self.e.keywords(s,s.players[0].board[0]))
        s=self.e.step(s,{'kind':'end'});s=self.resolve(s)
        self.assertEqual(s.players[0].board,[])
        self.assertEqual(s.players[0].discard,['item','shift','hero'])

    def test_sung_location_play_retains_singer_identity_and_optional_free_move(self):
        self.e.cards['item'].update(type='Location',move_cost=4,lore=0)
        self.e.cards['song']['effects']=[compile_effect({'type':'action','effect':'Play a location from your hand or discard for free. If a character sang this song, you may move them to that location for free.'})]
        s=self.e.scenario(hands=[['song','item'],[]],boards=[['hero'],[]])
        s=self.e.step(s,{'kind':'sing','index':0,'source':1});s=self.resolve(s)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('zone')=='hand'))
        self.assertEqual(s.selection['kind'],'playrule_singer_move')
        s=self.e.step(s,{'kind':'vm_playrule','move':True})
        self.assertEqual(s.players[0].board[0].location,2)
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(s.players[0].discard,['song'])

    def test_discard_self_trigger_uses_event_copy_and_pays_normal_cost(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'During your turn, when you discard this card, you may play this character from your discard.'})]
        self.e.cards['item']['effects']=[compile_effect({'type':'activated','costs':['Discard a card'],'effect':'Gain 1 lore.'})]
        s=self.e.scenario(hands=[['hero','hero'],[]],boards=[['item'],[]],ink=(2,0))
        discarded=s.players[0].hand[1]
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='activate' and a['extra_costs'][0]['values']==[1])
        s=self.e.step(s,action)
        self.assertEqual(len(s.bag),1)
        self.assertTrue(s.pending)
        s=self.resolve(s);s=self.resolve(s)
        choices=self.e.legal_actions(s)
        self.assertTrue(choices)
        s=self.e.step(s,next(a for a in choices if a.get('method')=='paid'))
        self.assertEqual(s.players[0].board[-1].card.instance,discarded.instance)
        self.assertEqual(s.players[0].hand,['hero'])
        self.assertEqual(s.players[0].ready_ink,0)

    def test_self_discard_listener_does_not_fire_during_opponents_turn(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'During your turn, when you discard this card, you may play this character from your discard.'})]
        s=self.e.scenario(hands=[['hero'],[]])
        s.active=1
        cid=s.players[0].hand.pop(0)
        self.e._to_discard(s,0,[cid],'hand');self.e._emit(s,'discarded',0,card=cid)
        self.assertEqual(s.bag,[])

    def test_deck_discard_self_trigger_replays_exact_card_not_same_named_copy(self):
        self.e.cards['other'].update(type='Item',base_name='Rivera Family Photo',names=['Rivera Family Photo'])
        self.e.cards['item']['effects']=[compile_effect({'type':'triggered','effect':'When this card is put into your discard from your deck, if you have an item named Rivera Family Photo in play, you may play this card from your discard for free.'})]
        s=self.e.scenario(hands=[['item'],[]],decks=[['item'],[]],boards=[['other'],[]])
        cid=s.players[0].deck.pop(0);self.e._to_discard(s,0,[cid],'deck')
        other=s.players[0].hand.pop(0);self.e._to_discard(s,0,[other],'hand')
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual({a['index'] for a in self.e.legal_actions(s)},{0})
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertEqual(s.players[0].board[-1].card.instance,cid.instance)
        self.assertEqual(s.players[0].discard[0].instance,other.instance)

    def test_action_discard_subscription_is_separate_from_action_damage(self):
        compound=self.compile('Deal 2 damage to chosen character. During your turn, when you discard this card, you may play it from your discard.','action')
        self.assertIn('multiple_effects',compound)
        self.e.cards['action']['effects']=compound['multiple_effects']
        s=self.e.scenario(hands=[['action'],[]],boards=[[],['hero']],ink=(2,0))
        cid=s.players[0].hand.pop(0);self.e._to_discard(s,0,[cid],'hand');self.e._emit(s,'discarded',0,card=cid)
        s=self.resolve(s)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='paid'))
        self.assertEqual(len(s.pending),1)
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(s.players[1].board[0].damage,2)
        self.assertEqual(s.players[0].discard,['action'])
        self.assertEqual(s.bag,[])

    def test_whole_text_compile_keeps_look_what_youve_done_discard_trigger(self):
        # Rules 1.6.1, 5.4.3 and 6.1.12: the action's second sentence is a triggered ability that
        # works from the discard. The catalog compiles the whole printed text (compile_effect),
        # whose sentence splitter used to make it a step of the action's own effect: discarding the
        # card then did nothing, and playing it offered a play of "it" from the discard.
        text="Deal 2 damage to chosen character. During your turn, when you discard this card, you may play it from your discard. (You pay all costs.)"
        compound=compile_effect({'type':'action','effect':text})
        self.assertIn('multiple_effects',compound)
        action,trigger=compound['multiple_effects']
        self.assertEqual(action['trigger'],'action')
        self.assertEqual([o['op'] for o in action['operations']],['damage'])
        self.assertEqual(trigger['trigger'],'event')
        self.assertEqual(trigger['listen'],{'events':['discarded'],'side':'own','during':'own','self':True,'in_discard':True})
        self.e.cards['action']['effects']=compound['multiple_effects']
        s=self.e.scenario(hands=[['action'],[]],boards=[[],['hero']],ink=(2,0))
        cid=s.players[0].hand.pop(0);self.e._to_discard(s,0,[cid],'hand');self.e._emit(s,'discarded',0,card=cid)
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='paid'))
        self.assertEqual(len(s.pending),1)
        s=self.e.step(s,{'kind':'resolve_action','target':1})
        self.assertEqual(s.players[1].board[0].damage,2)
        self.assertEqual(s.players[0].discard,['action'])

    def test_generated_catalog_has_look_what_youve_done_discard_trigger(self):
        import lab
        from rules_catalog import load_catalog
        catalog=load_catalog(lab.ROOT/'output/core/executable-graph.jsonld')
        card=next(c for c in catalog['definitions'].values() if c['label']=="Look What You've Done")
        self.assertEqual([e['trigger'] for e in card['effects']],['action','event'])
        self.assertEqual(card['effects'][1]['listen'],{'events':['discarded'],'side':'own','during':'own','self':True,'in_discard':True})

    def test_linked_recipient_chooses_free_play_and_continuation_keeps_original_owner(self):
        op=self.compile('That player may play a character from their discard for free.','action')['operations'][0]
        s=self.e.scenario(decks=[[],['other']])
        cid=s.players[1].deck.pop(0);s.players[1].discard.append(cid)
        self.e._run_program(s,[op,{'op':'lore','amount':2}],0,None,{'target_owner':1,'event':{}})
        self.assertEqual(s.selection['player'],1)
        self.assertEqual(s.selection['owner'],0)
        self.assertIn({'kind':'vm_playrule','decline_play':True},self.e.legal_actions(s))
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='free'))
        self.assertEqual(s.players[1].board[0].card.instance,cid.instance)
        self.assertEqual(s.players[0].lore,2)
        self.assertEqual(s.players[1].lore,0)

    def test_chernabog_shuffle_link_uses_affected_players_discard(self):
        program=compile_effect({'type':'action','effect':"You may shuffle chosen opposing character into their player's deck. If you do, that player may play a character from their discard for free."})
        self.assertIsNotNone(program)
        s=self.e.scenario(boards=[[],['hero']],decks=[[],['other']])
        cid=s.players[1].deck.pop(0);s.players[1].discard.append(cid)
        self.e._execute(s,program,0,None,{'target':1})
        self.assertEqual(s.players[1].deck,['hero'])
        self.assertEqual(s.selection['player'],1)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='free'))
        self.assertEqual(s.players[1].board[0].card.instance,cid.instance)

    def test_linked_opponent_optional_reveal_can_decline_without_exposing_deck(self):
        program=self.compile('Their player may reveal the top card of their deck. If that card is a character or item card, they may play it for free. Otherwise, they put it on the bottom of their deck.','action')
        s=self.e.scenario(decks=[[],['hero','song']])
        self.e._run_program(s,program['operations'],0,None,{'target_owner':1,'event':{}})
        self.assertEqual(s.selection['player'],1)
        self.assertEqual(s.public_events,[])
        s=self.e.step(s,{'kind':'vm_playrule','reveal':False})
        self.assertEqual(s.players[1].deck,['hero','song'])
        self.assertEqual(s.public_events,[])

    def test_linked_foreign_free_top_play_or_bottom_uses_only_allowed_types(self):
        program=self.compile('Their player may reveal the top card of their deck. If that card is a character or item card, they may play it for free. Otherwise, they put it on the bottom of their deck.','action')
        s=self.e.scenario(decks=[[],['action','other']])
        self.e._run_program(s,program['operations'],0,None,{'target_owner':1,'event':{}})
        s=self.e.step(s,{'kind':'vm_playrule','reveal':True})
        self.assertEqual(s.public_events,[{'event':'reveal','player':1,'card':'action'}])
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_playrule','decline':True}])
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertEqual(s.players[1].deck,['other','action'])
        self.assertEqual(s.players[1].discard,[])

    def test_fairy_banish_then_affected_player_may_reveal_and_play(self):
        program=compile_effect({'type':'action','effect':'You may banish chosen opposing character. If you do, their player may reveal the top card of their deck. If that card is a character or item card, they may play it for free. Otherwise, they put it on the bottom of their deck.'})
        self.assertIsNotNone(program)
        s=self.e.scenario(boards=[[],['hero']],decks=[[],['other']])
        self.e._execute(s,program,0,None,{'target':1})
        self.assertEqual(s.players[1].discard,['hero'])
        self.assertEqual(s.selection['player'],1)
        s=self.e.step(s,{'kind':'vm_playrule','reveal':True})
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='free'))
        self.assertEqual(s.players[1].board[0].card,'other')

    def test_tiana_discards_then_can_play_only_that_physical_location(self):
        self.e.cards['item']['type']='Location'
        program=compile_effect({'type':'action','effect':'You may draw 2 cards, then choose and discard a card. If you discarded a location card this way, you may play it from your discard for free.'})
        self.assertIsNotNone(program)
        s=self.e.scenario(hands=[['item'],[]],decks=[['item','song'],[]])
        original=s.players[0].hand[0];drawn=s.players[0].deck[0]
        self.e._execute(s,program,0,None,{})
        s=self.accept_optionals(s)
        s=self.e.step(s,{'kind':'discard_choice','indices':[1]});s=self.accept_optionals(s)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='free'))
        self.assertEqual(s.players[0].board[0].card.instance,drawn.instance)
        self.assertEqual(s.players[0].hand[0].instance,original.instance)

    def test_fergus_free_location_permission_includes_hand_and_discard(self):
        self.e.cards['item']['type']='Location'
        program=self.compile('Play a location from your hand or discard with cost 4 or less for free.','action')
        s=self.e.scenario(hands=[['item'],[]],decks=[['item'],[]])
        self.discard_first(s)
        self.e._execute(s,program,0,None,{})
        self.assertEqual({a['zone'] for a in self.e.legal_actions(s)},{'hand','discard'})
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['zone']=='discard'))
        self.assertEqual(s.players[0].hand,['item'])
        self.assertEqual(s.players[0].board[0].card,'item')

    def test_under_character_free_play_uses_every_exact_character_once_in_chosen_order(self):
        program=compile_effect({'type':'triggered','effect':'When this character is banished, if any of the cards that were under them are character cards, you may play those characters from your discard for free.'})
        self.assertIsNotNone(program)
        self.e.cards['hero']['effects']=[program]
        s=self.e.scenario(boards=[[{'card':'hero','under':[{'card':'other','faceup':False},{'card':'item','faceup':False},{'card':'other','faceup':True}]}],[]],decks=[['other'],[]])
        unrelated=self.discard_first(s)
        under_instances={u['card'].instance for u in s.players[0].board[0].under if u['card']=='other'}
        self.e._remove(s,0,s.players[0].board[0],'discard')
        s=self.resolve(s)
        first=self.e.legal_actions(s)[-1]
        s=self.e.step(s,first)
        self.assertIsNotNone(s.selection)
        self.assertTrue(all(not a.get('decline_play') for a in self.e.legal_actions(s)))
        s=self.e.step(s,self.e.legal_actions(s)[0])
        self.assertEqual({b.card.instance for b in s.players[0].board},under_instances)
        self.assertIn(unrelated.instance,[c.instance for c in s.players[0].discard])
        self.assertIn('item',s.players[0].discard)

    def test_discard_self_reference_does_not_substitute_other_copy_if_original_moved(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'During your turn, when you discard this card, you may play this character from your discard.'})]
        s=self.e.scenario(hands=[['hero'],[]],decks=[['hero'],[]],ink=(2,0))
        cid=s.players[0].hand.pop(0);self.e._to_discard(s,0,[cid],'hand');self.e._emit(s,'discarded',0,card=cid)
        s.players[0].hand.append(s.players[0].discard.pop(0))
        unrelated=s.players[0].deck.pop(0);s.players[0].discard.append(unrelated)
        s=self.resolve(s)
        self.assertIsNone(s.selection)
        self.assertEqual(s.players[0].board,[])
        self.assertEqual(s.players[0].discard[0].instance,unrelated.instance)

    def test_other_source_discard_trigger_binds_event_copy_and_preserves_paid_shift(self):
        program=compile_effect({'type':'triggered','effect':'During your turn, whenever you discard a character card, you may play that character from your discard.'})
        self.assertIsNotNone(program)
        self.e.cards['item']['effects']=[program]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','item'],[]],decks=[['shift'],[]],ink=(1,0))
        unrelated=self.discard_first(s)
        cid=s.players[0].hand.pop(0);self.e._to_discard(s,0,[cid],'hand');self.e._emit(s,'discarded',0,card=cid)
        s=self.resolve(s)
        self.assertTrue(all(a['index']==1 for a in self.e.legal_actions(s)))
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='shift'))
        self.assertEqual(s.players[0].board[0].card.instance,cid.instance)
        self.assertEqual(s.players[0].discard[0].instance,unrelated.instance)

    def bottom_shift_rule(self):
        row=self.compile('You may put 5 character cards from your discard on the bottom of your deck in any order to shift this character for free.')
        self.e.cards['shift']['statics'].append(row)
        return row

    def move_deck_to_discard(self,s,owner=0):
        s.players[owner].discard.extend(s.players[owner].deck)
        s.players[owner].deck=[]

    def finish_bottom_cost(self,s):
        paid=[]
        for _ in range(5):
            self.assertEqual(s.selection['kind'],'playrule_shift_bottom_cost')
            action=self.e.legal_actions(s)[-1]
            paid.append(s.players[0].discard[action['index']].instance)
            s=self.e.step(s,action)
        return s,paid

    def test_bottom_five_free_shift_pays_distinct_physical_cards_in_selected_order(self):
        self.bottom_shift_rule()
        s=self.e.scenario(hands=[['shift'],[]],boards=[[{'card':'hero','ready':False,'dry':True}],[]],decks=[['other','hero','other','hero','other','item'],[]])
        self.move_deck_to_discard(s)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='shift_bottom_cost'))
        self.assertEqual(s.players[0].board[0].card,'hero')
        s,paid=self.finish_bottom_cost(s)
        self.assertEqual(len(set(paid)),5)
        self.assertEqual([c.instance for c in s.players[0].deck],paid)
        self.assertEqual(s.players[0].discard,['item'])
        self.assertEqual(s.players[0].board[0].card,'shift')
        self.assertFalse(s.players[0].board[0].ready)
        self.assertTrue(s.players[0].board[0].dry)
        self.assertEqual(s.players[0].ready_ink,0)

    def test_bottom_cost_requires_all_five_characters_and_a_legal_shift_base(self):
        self.bottom_shift_rule()
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],decks=[['other']*4+['item'],[]])
        self.move_deck_to_discard(s)
        self.assertFalse(any(a.get('method')=='shift_bottom_cost' for a in self.e.legal_actions(s)))
        s=self.e.scenario(hands=[['shift'],[]],boards=[['other'],[]],decks=[['other']*5,[]])
        self.move_deck_to_discard(s)
        self.assertFalse(any(a.get('method')=='shift_bottom_cost' for a in self.e.legal_actions(s)))

    def test_bottom_cost_consumes_only_modifiers_eligible_before_payment_once(self):
        self.bottom_shift_rule()
        discard_count={'kind':'count','zone':'discard','side':'own','filter':{'type':'Character'}}
        self.e.cards['item']['statics']=[{'static':'payment_modifier','scope':'friendly','filter':{'type':'Character'},
            'amount':1,'limit':1,'condition':{'kind':'compare','left':discard_count,'right':n,'comparison':comparison}}
            for n,comparison in [(5,'ge'),(0,'eq')]]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','item'],[]],decks=[['other']*5,[]])
        self.move_deck_to_discard(s)
        s.timed.append({'target':None,'owner':0,'payment_modifier':True,'filter':{'type':'Character'},'amount':1,'shift_only':True,'expires_phase':'end','expires_turn':1})
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='shift_bottom_cost'))
        s,_=self.finish_bottom_cost(s)
        self.assertEqual({key:value for key,value in s.resolved_counts.items() if key.startswith('payment:')},{'payment:2:'+str(s.players[0].board[1].card.instance)+':0':1})
        self.assertFalse(any(row.get('payment_modifier') for row in s.timed))

    def test_paid_top_permission_retains_free_shift_with_bottom_cost(self):
        self.bottom_shift_rule()
        s=self.e.scenario(boards=[['hero'],[]],decks=[['shift','other','other','other','other','other'],[]])
        s.players[0].discard=s.players[0].deck[1:];s.players[0].deck=s.players[0].deck[:1]
        announced=s.players[0].deck[0]
        s=self.reveal_top(s)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='shift_bottom_cost'))
        s,_=self.finish_bottom_cost(s)
        self.assertEqual(s.players[0].board[0].card.instance,announced.instance)
        self.assertEqual(len(s.players[0].deck),5)

    def test_discard_permission_bottom_cost_rebinds_announced_index_and_forces_exerted(self):
        self.bottom_shift_rule();self.give_discard_permission()
        self.e.cards['other'].update(base_name='hero',names=['hero'])
        s=self.e.scenario(boards=[[{'card':'hero','ready':False},'other'],[]],decks=[['other']*5+['shift'],[]])
        self.move_deck_to_discard(s);announced=s.players[0].discard[-1]
        action=next(a for a in self.e.legal_actions(s) if a.get('method')=='shift_bottom_cost' and a['source']==2)
        s=self.e.step(s,action)
        self.assertTrue(all(s.players[0].discard[a['index']].instance!=announced.instance for a in self.e.legal_actions(s)))
        s,_=self.finish_bottom_cost(s)
        self.assertEqual(s.players[0].board[1].card.instance,announced.instance)
        self.assertFalse(s.players[0].board[1].ready)

    def test_remember_me_bottom_cost_shift_still_sets_global_name_lock(self):
        self.bottom_shift_rule()
        s=self.e.scenario(hands=[['hero'],[]],boards=[['hero'],[]],decks=[['other']*5+['shift'],[]])
        self.move_deck_to_discard(s);self.grant_remember_me(s)
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='shift_bottom_cost'))
        s,_=self.finish_bottom_cost(s)
        self.assertFalse(self.e.rule_can_play(s,0,s.players[0].hand[0]))

    def test_under_item_permission_retains_bottom_cost_shift(self):
        self.bottom_shift_rule()
        s=self.e.scenario(boards=[['hero',{'card':'item','under':[{'card':'shift','faceup':True}]}],[]],decks=[['other']*5,[]])
        self.move_deck_to_discard(s)
        op=self.compile('This turn, you may play characters from under this item.','action')['operations'][0]
        self.e.start_play_rule(s,op,[],0,2,{'event':{}})
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('method')=='shift_bottom_cost'))
        s,_=self.finish_bottom_cost(s)
        self.assertEqual(s.players[0].board[0].card,'shift')
        self.assertEqual(s.players[0].board[1].under,[])

    def test_bottom_cost_shift_supports_variant_and_waives_drop_alternate_cost(self):
        self.e.cards['shift'].update(keywords={},statics=[{'static':'shift_mode','variant':'drop','amount':0,'required_drops':3,'base':'same_name'}])
        self.bottom_shift_rule()
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],decks=[['other']*5,[]])
        self.move_deck_to_discard(s)
        action=next(a for a in self.e.legal_actions(s) if a.get('method')=='shift_bottom_cost')
        self.assertEqual(action['shift_method'],'shift_variant')
        s=self.e.step(s,action);s,_=self.finish_bottom_cost(s)
        self.assertEqual(s.players[0].board[0].card,'shift')
        self.assertEqual(s.players[0].ink_drops,0)

    def test_discard_permission_retains_conditional_self_free_choice(self):
        self.give_discard_permission()
        self.e.cards['other']['statics']=[self.compile('If you have no cards in your hand, you may play this character for free.')]
        s=self.e.scenario(boards=[[{'card':'hero','ready':False}],[]],decks=[['other'],[]])
        self.discard_first(s)
        action=next(a for a in self.e.legal_actions(s) if a.get('method')=='free')
        s=self.e.step(s,action)
        self.assertEqual(s.players[0].board[-1].card,'other')
        self.assertFalse(s.players[0].board[-1].ready)

    def test_discard_self_free_bottom_cost_excludes_announced_copy_and_rebinds_index(self):
        self.give_discard_permission()
        self.e.cards['shift'].update(classifications=['Toy'],statics=[self.compile('You may put a Toy character card from your discard on the bottom of your deck to play this character for free.')])
        self.e.cards['other']['classifications']=['Toy']
        s=self.e.scenario(boards=[[{'card':'hero','ready':False}],[]],decks=[['other','shift'],[]])
        self.move_deck_to_discard(s);announced=s.players[0].discard[1]
        choices=[a for a in self.e.legal_actions(s) if a.get('method')=='free']
        self.assertEqual({a['bottom_cost_index'] for a in choices},{0})
        s=self.e.step(s,choices[0])
        self.assertEqual(s.players[0].board[-1].card.instance,announced.instance)
        self.assertEqual(s.players[0].deck,['other'])


if __name__=='__main__':
    unittest.main()
