"""Rule-derived semantic fixtures, separate from card-text matching.

These fixtures encode small examples of the pinned official rules. They do not
constitute external certification or use another engine as an oracle.
"""
from copy import deepcopy
import unittest

from engine import Engine, UnsupportedCard
from rules_catalog import compile_catalog, compile_effect


class OfficialRuleFixtures(unittest.TestCase):
    def setUp(self):
        catalog=compile_catalog()
        base=next(deepcopy(c) for c in catalog['definitions'].values()
                  if c['type']=='Character' and not c['effects'] and not c['keywords'])
        defs={}
        for cid,name in [('base','Example'),('shift','Example'),('other','Different'),('location','Place'),('action','Action')]:
            c=deepcopy(base)
            c.update(id=cid,label=name,base_name=name,names=[name],shift_names=[],
                     cost=2,strength=2,willpower=5,lore=1,keywords={},effects=[],statics=[])
            defs[cid]=c
        defs['shift'].update(cost=6,keywords={'Shift':3},shift_names=['Example'])
        defs['location'].update(type='Location',strength=0,willpower=8,lore=2,move_cost=1)
        defs['action'].update(type='Action',effects=[])
        catalog['definitions']=defs
        self.e=Engine(catalog)

    def resolve(self,s,target=None):
        actions=self.e.legal_actions(s)
        action=next(a for a in actions if not a.get('skip') and (target is None or a.get('target')==target))
        return self.e.step(s,action)

    def test_8_10_shift_inherits_exertion_drying_damage_and_effects(self):
        s=self.e.scenario(hands=[['shift'],[]],boards=[[{'card':'base','ready':False,'dry':True,'damage':2,'modifiers':{'strength':1}}],[]],ink=(3,0))
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        b=s.players[0].board[0]
        self.assertEqual((b.card,b.ready,b.dry,b.damage),('shift',False,True,2))
        self.assertEqual(self.e.stat(b,'strength'),3)
        self.assertEqual([(row['card'],row['faceup']) for row in b.under],[('base',True)])

    def test_8_10_shift_onto_drying_character_stays_drying(self):
        s=self.e.scenario(hands=[['shift'],[]],boards=[[{'card':'base','dry':False}],[]],ink=(3,0))
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertFalse(s.players[0].board[0].dry)
        self.assertFalse(any(a['kind']=='quest' for a in self.e.legal_actions(s)))

    def test_8_10_7_whole_shift_stack_returns_to_hand(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':"Return chosen character to their player's hand."})]
        s=self.e.scenario(hands=[['shift','action'],[]],boards=[['base'],[]],ink=(5,0))
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s,target=1)
        self.assertCountEqual(s.players[0].hand,['shift','base'])
        self.assertFalse(s.players[0].board)

    def test_8_4_boost_hides_card_from_everyone_and_only_once(self):
        self.e.cards['base']['keywords']={'Boost':2}
        s=self.e.scenario(boards=[['base'],[]],decks=[['other']*3,[]],ink=(4,0))
        s=self.e.step(s,{'kind':'boost','source':1})
        self.assertEqual(s.players[0].ready_ink,2)
        self.assertNotIn({'kind':'boost','source':1},self.e.legal_actions(s))
        for seat in (0,1):
            self.assertIsNone(self.e.observation(s,seat)['players'][0]['board'][0]['under'][0]['card'])

    def test_8_13_support_is_optional_and_excludes_source(self):
        self.e.cards['base']['keywords']={'Support':1}
        s=self.e.scenario(boards=[['base','other'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        self.assertTrue(any(a.get('skip') for a in self.e.legal_actions(s)))
        self.assertFalse(any(a.get('target')==1 for a in self.e.legal_actions(s)))
        s=self.resolve(s,target=2)
        self.assertEqual(self.e.stat(s.players[0].board[1],'strength'),4)

    def test_8_13_support_uses_current_strength_when_resolving(self):
        self.e.cards['base']['keywords']={'Support':1}
        s=self.e.scenario(boards=[['base','other'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        # A semantic fixture for a prior effect changing the source before this
        # queued ability resolves; the card inventory remains unchanged.
        s.players[0].board[0].modifiers['strength']=3
        s=self.resolve(s,target=2)
        self.assertEqual(self.e.stat(s.players[0].board[1],'strength'),7)

    def test_4_7_moving_does_not_require_dry_or_exert(self):
        s=self.e.scenario(boards=[[{'card':'base','dry':False},'location'],[]],ink=(1,0))
        s=self.e.step(s,{'kind':'move','source':1,'target':2})
        b=s.players[0].board[0]
        self.assertEqual((b.location,b.ready,b.dry),(2,True,False))
        self.assertEqual(s.players[0].ready_ink,0)

    def test_4_6_location_can_be_challenged_ready_and_does_not_retaliate(self):
        s=self.e.scenario(boards=[['base'],['location']])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        self.assertEqual(s.players[0].board[0].damage,0)
        self.assertEqual(s.players[1].board[0].damage,2)

    def test_3_2_2_location_lore_can_win_before_drawing(self):
        s=self.e.scenario(boards=[[],['location']],decks=[['base'],['other']],lore=(0,18))
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual(s.winner,1)
        self.assertEqual(s.players[1].drawn,0)
        self.assertTrue(s.trace)

    def test_6_7_2_3_no_target_does_not_suppress_independent_draw(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Deal 2 damage to chosen character. Draw a card.'})]
        s=self.e.scenario(hands=[['action'],[]],decks=[['other'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['other'])

    def test_6_7_2_3_failed_return_does_not_grant_conditional_reward(self):
        ability=compile_effect({'type':'triggered','effect':'When you play this character, you may return another chosen character of yours to your hand. If you do, gain 1 lore.'})
        self.e.cards['base']['effects']=[ability]
        s=self.e.scenario(hands=[['base'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a.get('skip')))
        self.assertEqual(s.players[0].lore,0)

    def test_6_2_4_false_secondary_condition_still_queues_then_fizzles(self):
        ability=compile_effect({'type':'triggered','effect':'When you play this character, if you have 2 or more other characters in play, you may draw 2 cards.'})
        self.assertIsNotNone(ability)
        self.e.cards['base']['effects']=[ability]
        s=self.e.scenario(hands=[['base'],[]],decks=[['other']*3,[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(s.players[0].drawn,0)

    def test_6_2_4_condition_can_become_true_before_resolution(self):
        ability=compile_effect({'type':'triggered','effect':'When you play this character, if you have 2 or more other characters in play, you may draw 2 cards.'})
        self.e.cards['base']['effects']=[ability]
        s=self.e.scenario(hands=[['base'],[]],boards=[['other','other'],[]],decks=[['other']*3,[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.players[0].drawn,2)

    def test_6_7_discard_is_chosen_after_draw_and_before_next_action(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Draw 2 cards, then choose and discard a card.'})]
        s=self.e.scenario(hands=[['action'],[]],decks=[['base','other'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.players[0].hand,['base','other'])
        self.assertTrue(all(a['kind']=='discard_choice' for a in self.e.legal_actions(s)))
        self.assertNotIn('action',s.players[0].discard)
        s=self.e.step(s,{'kind':'discard_choice','indices':[1]})
        self.assertEqual(s.players[0].hand,['base'])
        self.assertCountEqual(s.players[0].discard,['other','action'])

    def test_3_2_ready_restriction_is_checked_before_draw(self):
        self.e.cards['base']['statics']=[{'static':'cannot_ready_hand_at_least','amount':3}]
        s=self.e.scenario(hands=[[],['other']*3],boards=[[],[{'card':'base','ready':False}]],decks=[['base'],['other']])
        s=self.e.step(s,{'kind':'end'})
        self.assertFalse(s.players[1].board[0].ready)
        self.assertTrue(s.players[1].board[0].dry)

    def test_6_4_continuous_condition_tracks_hidden_card_count(self):
        rule=compile_effect({'type':'static','effect':"While there's a card under this character, he gets +2 ¤ and +2 ⛉."})
        self.assertIsNotNone(rule)
        self.e.cards['base']['statics']=[rule]
        self.e.cards['base']['keywords']={'Boost':1}
        s=self.e.scenario(boards=[['base'],[]],decks=[['other'],[]],ink=(1,0))
        b=s.players[0].board[0]
        self.assertEqual(self.e.stat(b,'strength',s),2)
        s=self.e.step(s,{'kind':'boost','source':1})
        self.assertEqual(self.e.stat(s.players[0].board[0],'strength',s),4)
        self.assertEqual(self.e.stat(s.players[0].board[0],'willpower',s),7)

    def test_6_4_friendly_aura_excludes_other_classifications(self):
        rule=compile_effect({'type':'static','effect':'Your other Hero characters get +1 ◊.'})
        self.assertIsNotNone(rule)
        self.e.cards['base']['statics']=[rule]
        self.e.cards['other']['classifications']=['Hero']
        self.e.cards['base']['classifications']=['Hero']
        s=self.e.scenario(boards=[['base','other'],[]])
        self.assertEqual(self.e.stat(s.players[0].board[0],'lore',s),1)
        self.assertEqual(self.e.stat(s.players[0].board[1],'lore',s),2)

    def test_6_4_conditional_ward_changes_target_legality(self):
        rule=compile_effect({'type':'static','effect':"While there's a card under this character, he gains Ward."})
        self.e.cards['base']['statics']=[rule]
        s=self.e.scenario(boards=[[],[{'card':'base','under':[{'card':'other','faceup':False}]}]])
        self.assertNotIn(1,self.e.targets(s,'character',0,None))
        self.assertIn(1,self.e.targets(s,'character',1,None))

    def test_1_8_3_state_checks_repeat_after_aura_source_dies(self):
        rule=compile_effect({'type':'static','effect':'Your other Hero characters get +2 ⛉.'})
        self.e.cards['base']['statics']=[rule]
        self.e.cards['other']['classifications']=['Hero']
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Banish chosen character.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[['base',{'card':'other','damage':6}],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s,target=1)
        self.assertFalse(s.players[0].board)
        self.assertCountEqual(s.players[0].discard,['base','other','action'])

    def test_4_6_simultaneous_damage_uses_pre_damage_conditions(self):
        self.e.cards['other']['statics']=[{'static':'continuous','scope':'self',
                                          'condition':{'kind':'source_undamaged'},
                                          'changes':{'strength':3},'keywords':{}}]
        s=self.e.scenario(boards=[['base'],[{'card':'other','ready':False}]])
        s=self.e.step(s,{'kind':'challenge','source':1,'target':2})
        self.assertFalse(s.players[0].board)
        self.assertEqual(s.players[1].board[0].damage,2)

    def test_6_1_3_heal_up_to_offers_all_amounts_including_zero(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Remove up to 3 damage from chosen character.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'base','damage':2}],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        amounts={a['amount'] for a in self.e.legal_actions(s) if a.get('target')==1}
        self.assertEqual(amounts,{0,1,2})
        s=self.e.step(s,{'kind':'resolve_action','target':1,'amount':1})
        self.assertEqual(s.players[0].board[0].damage,1)

    def test_6_1_4_optional_sentence_does_not_swallow_mandatory_followup(self):
        ability=compile_effect({'type':'triggered','effect':'When you play this character, you may draw a card. Gain 1 lore.'})
        self.e.cards['base']['effects']=[ability]
        s=self.e.scenario(hands=[['base'],[]],decks=[['other'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_optional','accept':False})
        self.assertEqual(s.players[0].drawn,0)
        self.assertEqual(s.players[0].lore,1)

    def test_3_4_expiring_willpower_resolves_leaves_before_turn_changes(self):
        self.e.cards['base']['effects']=[compile_effect({'type':'triggered','effect':'When this character leaves play, gain 1 lore.'})]
        s=self.e.scenario(boards=[[{'card':'base','damage':5,'modifiers':{'willpower':1}}],[]],
                          decks=[['other'],[]],lore=(19,0))
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual(s.active,0)
        self.assertEqual(s.phase,'ending')
        self.assertTrue(s.bag)
        s=self.resolve(s)
        self.assertEqual(s.winner,0)

    def test_8_10_dual_name_shift_uses_either_printed_name(self):
        self.e.cards['shift']['shift_names']=['Example','Different']
        s=self.e.scenario(hands=[['shift'],[]],boards=[['other'],[]],ink=(3,0))
        self.assertIn({'kind':'shift','index':0,'source':1,'exerted':False},self.e.legal_actions(s))

    def test_1_13_drop_payment_enumerates_mixed_resource_choices(self):
        s=self.e.scenario(hands=[['shift'],[]],boards=[['base'],[]],ink=(2,0))
        s.players[0].ink_drops=2
        options=[a for a in self.e.legal_actions(s) if a['kind']=='shift']
        self.assertEqual({a.get('drops',0) for a in options},{1,2})
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False,'drops':1})
        self.assertEqual((s.players[0].ready_ink,s.players[0].ink_drops),(0,1))

    def test_1_13_drop_play_condition_is_historical_after_source_leaves(self):
        ability=compile_effect({'type':'triggered','effect':'When you play this character, if you removed an ink drop to play him, draw 2 cards.'})
        self.e.cards['base']['effects']=[ability]
        s=self.e.scenario(hands=[['base'],[]],decks=[['other']*3,[]],ink=(1,0))
        s.players[0].ink_drops=1
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False,'drops':1})
        self.e._remove(s,0,s.players[0].board[0],'hand')
        s=self.resolve(s)
        self.assertEqual(s.players[0].drawn,2)

    def test_7_5_effect_ramp_does_not_require_inkable_and_enters_exerted(self):
        self.e.cards['other']['inkable']=False
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Put the top card of your deck into your inkwell facedown and exerted.'})]
        s=self.e.scenario(hands=[['action'],[]],decks=[['other']*2,[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertIn('other',s.players[0].inkwell)
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(s.players[0].drawn,0)

    def test_7_5_shift_stack_to_ink_moves_every_card_exerted(self):
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':"Put chosen character into their player's inkwell facedown and exerted."})]
        s=self.e.scenario(hands=[['shift','action'],[]],boards=[['base'],[]],ink=(5,0))
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s,target=1)
        self.assertFalse(s.players[0].board)
        self.assertEqual(len(s.players[0].inkwell),7)
        self.assertEqual(s.players[0].ready_ink,0)

    def test_unknown_operator_is_rejected_before_a_game_starts(self):
        catalog=deepcopy(self.e.catalog)
        ability=compile_effect({'type':'action','effect':'Draw a card.'})
        ability['operations'][0]['op']='invented_operation'
        catalog['definitions']['action']['effects']=[ability]
        with self.assertRaises(UnsupportedCard):
            Engine(catalog)

    def test_misspelled_selector_does_not_default_to_all_characters(self):
        catalog=deepcopy(self.e.catalog)
        ability=compile_effect({'type':'action','effect':'Banish chosen character.'})
        ability['operations'][0]['selector']='oponents'
        catalog['definitions']['action']['effects']=[ability]
        with self.assertRaises(UnsupportedCard):
            Engine(catalog)


if __name__=='__main__':
    unittest.main()
