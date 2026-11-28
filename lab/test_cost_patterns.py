"""Reveal costs retain physical cards, and named ability loss is exact."""
import unittest

from cost_patterns import CostPatternMixin,compile_cost_pattern,printed_names
from engine import Engine


if hasattr(Engine,'named_ability_lost'):
    Adapter=Engine
else:
    class Adapter(CostPatternMixin,Engine):
        def _run_program(self,s,operations,owner,source,context,initial_choice=None):
            if operations and operations[0]['op']=='named_payment_modifier':
                self.start_cost_pattern(s,operations[0],operations[1:],owner,source,context)
                return super()._run_program(s,operations[1:],owner,source,context)
            return super()._run_program(s,operations,owner,source,context,initial_choice)
        def _ready(self,s,owner,b):
            if self.restricted(s,b,'ready'):
                return False
            if any(r['static']=='cannot_ready_hand_at_least' and len(s.players[owner].hand)>=r['amount']
                   and not self.named_ability_lost(s,b,r.get('ability_name')) for r in self.cards[b.card].get('statics',[])):
                return False
            changed=not b.ready;b.ready=True
            if changed:
                self._emit(s,'readied',owner,b)
            return True


class CostPatternChecks(unittest.TestCase):
    def setUp(self):
        definitions={}
        for key,kind in [('hero','Character'),('other','Character'),('item','Item'),('song','Action'),('action','Action'),('shift','Character')]:
            definitions[key]={'id':key,'label':key,'type':kind,'cost':2,'strength':2,'willpower':5,'lore':1,
                'base_name':key,'names':[key],'keywords':{},'effects':[],'statics':[],'song':key=='song',
                'classifications':['Song'] if key=='song' else ['Hero'] if key=='hero' else [],
                'colors':['Amber'],'inkable':True,'move_cost':0}
        self.e=Adapter({'definitions':definitions,'catalog_sha256':'cost-fixture'})
        self.e.cards['item']['effects']=[self.ability()]

    def ability(self,costs=None,effect=None):
        result=compile_cost_pattern({'type':'activated','costs':costs or ['⟳','Reveal 2 cards with the same name in your hand'],
            'effect':effect or 'You pay 1 ⬡ less for the next card you play with that name this turn.'})
        self.assertIsNotNone(result)
        return result

    def named(self,key,name,names=None):
        self.e.cards[key].update(base_name=name,names=names or name.split(' & '))

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def reveal_actions(self,s):
        return [a for a in self.e.legal_actions(s) if a['kind']=='activate']

    def test_two_distinct_physical_copies_may_reveal_same_definition(self):
        s=self.e.scenario(hands=[['hero','hero','song'],[]],boards=[['item'],[]])
        actions=self.reveal_actions(s)
        self.assertEqual(len(actions),1)
        self.assertEqual(actions[0]['extra_costs'][0]['values'],[0,1])
        before=[c.instance for c in s.players[0].hand]
        s=self.e.step(s,actions[0])
        self.assertEqual([c.instance for c in s.players[0].hand],before)
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(s.players[0].discard,[])
        self.assertEqual(s.pending[0]['effect']['event_context']['revealed_name'],'hero')
        s=self.resolve(s)
        self.assertEqual(self.e.play_cost(s,self.e.cards['hero']),1)
        self.assertEqual(self.e.play_cost(s,self.e.cards['song']),2)

    def test_one_physical_card_cannot_be_revealed_twice(self):
        s=self.e.scenario(hands=[['hero'],[]],boards=[['item'],[]])
        self.assertEqual(self.reveal_actions(s),[])

    def test_no_shared_name_disallows_activation_even_with_ready_source(self):
        s=self.e.scenario(hands=[['hero','other'],[]],boards=[['item'],[]])
        self.assertTrue(s.players[0].board[0].ready)
        self.assertEqual(self.reveal_actions(s),[])

    def test_dual_names_match_individual_printed_names(self):
        self.named('hero','Mickey Mouse & Minnie Mouse')
        self.named('other','Mickey Mouse')
        self.named('shift','Minnie Mouse')
        s=self.e.scenario(hands=[['hero','other','shift'],[]],boards=[['item'],[]])
        costs=[a['extra_costs'][0] for a in self.reveal_actions(s)]
        self.assertEqual({(tuple(a['values']),a['name']) for a in costs},
                         {((0,1),'Mickey Mouse'),((0,2),'Minnie Mouse')})

    def test_two_dual_named_cards_offer_each_shared_name_as_distinct_choice(self):
        self.named('hero','Mickey Mouse & Minnie Mouse')
        s=self.e.scenario(hands=[['hero','hero'],[]],boards=[['item'],[]])
        self.assertEqual({a['extra_costs'][0]['name'] for a in self.reveal_actions(s)}, {'Mickey Mouse','Minnie Mouse','Mickey Mouse & Minnie Mouse'})

    def test_full_combined_dual_name_binds_and_consumes_discount(self):
        self.named('hero','Mickey Mouse & Minnie Mouse')
        s=self.e.scenario(hands=[['hero','hero'],[]],boards=[['item'],[]],ink=(1,0))
        action=next(a for a in self.reveal_actions(s) if a['extra_costs'][0]['name']=='Mickey Mouse & Minnie Mouse')
        s=self.e.step(s,action);s=self.resolve(s)
        self.assertEqual(self.e.play_cost(s,self.e.cards['hero']),1)
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertFalse(any(row.get('payment_modifier') for row in s.timed))

    def test_shift_only_alias_does_not_pay_ordinary_same_name_reveal_cost(self):
        self.named('hero','Incrediboy',names=['Incrediboy','Syndrome'])
        self.e.cards['hero']['statics']=[{'static':'rule_modifier','rule':'alias_for_shift_only','names':['Syndrome']}]
        self.named('other','Syndrome')
        # printed_names deliberately reads the printed English name, not a
        # Shift-only alias accidentally included in a broader name view.
        self.assertEqual(printed_names(self.e.cards['hero']),{'Incrediboy'})
        self.e.cards['hero']['statics']=[]
        s=self.e.scenario(hands=[['hero','other'],[]],boards=[['item'],[]])
        self.assertEqual(self.reveal_actions(s),[])

    def test_shared_name_choice_binds_discount_and_other_name_does_not_consume(self):
        self.named('hero','Mickey Mouse & Minnie Mouse')
        self.named('other','Mickey Mouse')
        self.named('shift','Minnie Mouse')
        self.e.cards['shift']['keywords']={}
        s=self.e.scenario(hands=[['hero','hero','other','shift'],[]],boards=[['item'],[]],ink=(3,0))
        action=next(a for a in self.reveal_actions(s) if a['extra_costs'][0]['name']=='Minnie Mouse')
        s=self.e.step(s,action);s=self.resolve(s)
        self.assertEqual(self.e.play_cost(s,self.e.cards['other']),2)
        self.assertEqual(self.e.play_cost(s,self.e.cards['shift']),1)
        s=self.e.step(s,{'kind':'play','index':2,'exerted':False})
        self.assertEqual(self.e.play_cost(s,self.e.cards['shift']),1)
        s=self.e.step(s,{'kind':'play','index':2,'exerted':False})
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertFalse(any(row.get('payment_modifier') for row in s.timed))

    def test_reveal_cost_publicizes_only_selected_cards_not_rest_of_hand(self):
        s=self.e.scenario(hands=[['hero','hero','song'],[]],boards=[['item'],[]])
        s=self.e.step(s,self.reveal_actions(s)[0])
        observation=self.e.observation(s,1)
        self.assertIsNone(observation['players'][0]['hand'])
        self.assertEqual([e['card'] for e in observation['public_events'] if e['event']=='reveal'],['hero','hero'])
        self.assertNotIn('song',[e.get('card') for e in observation['public_events']])

    def test_cost_fact_survives_source_banishment_before_body_resolves(self):
        self.e.cards['item']['effects']=[self.ability(costs=['Banish this item','Reveal 2 cards with the same name in your hand'])]
        s=self.e.scenario(hands=[['hero','hero'],[]],boards=[['item'],[]])
        s=self.e.step(s,self.reveal_actions(s)[0])
        self.assertEqual(s.players[0].discard,['item'])
        s=self.resolve(s)
        self.assertEqual(self.e.play_cost(s,self.e.cards['hero']),1)

    def test_reveal_then_discard_can_use_same_card_and_positions_are_not_shifted(self):
        self.e.cards['item']['effects']=[self.ability(costs=['Discard a card','Reveal 2 cards with the same name in your hand'])]
        s=self.e.scenario(hands=[['hero','hero','song'],[]],boards=[['item'],[]])
        action=next(a for a in self.reveal_actions(s) if a['extra_costs'][0]['values']==[0])
        s=self.e.step(s,action)
        self.assertEqual([e['card'] for e in s.public_events if e['event']=='reveal'],['hero','hero'])
        self.assertEqual(s.players[0].hand,['hero','song'])
        self.assertEqual(s.players[0].discard,['hero'])

    def test_only_named_stone_by_day_is_disabled_and_returns_with_source_loss(self):
        self.e.cards['hero']['classifications']=['Gargoyle']
        self.e.cards['hero']['statics']=[{'static':'cannot_ready_hand_at_least','amount':3,'ability_name':'STONE BY DAY'}]
        loss=compile_cost_pattern({'type':'static','effect':'Your Gargoyle characters lose the Stone by Day ability.'})
        self.assertIsNotNone(loss)
        self.e.cards['other']['statics']=[loss]
        s=self.e.scenario(hands=[['song']*3,[]],boards=[[{'card':'hero','ready':False},'other'],[]])
        self.assertTrue(self.e._ready(s,0,s.players[0].board[0]))
        s.players[0].board[0].ready=False
        self.e._remove(s,0,s.players[0].board[1],'discard')
        self.assertFalse(self.e._ready(s,0,s.players[0].board[0]))

    def test_similar_unnamed_or_different_named_restriction_is_not_disabled(self):
        self.e.cards['hero']['classifications']=['Gargoyle']
        self.e.cards['hero']['statics']=[{'static':'cannot_ready_hand_at_least','amount':3,'ability_name':'STONE BY NIGHT'}]
        self.e.cards['other']['statics']=[compile_cost_pattern({'type':'static','effect':'Your Gargoyle characters lose the Stone by Day ability.'})]
        s=self.e.scenario(hands=[['song']*3,[]],boards=[[{'card':'hero','ready':False},'other'],[]])
        self.assertFalse(self.e._ready(s,0,s.players[0].board[0]))
        self.e.cards['hero']['statics'][0].pop('ability_name')
        self.assertFalse(self.e._ready(s,0,s.players[0].board[0]))

    def test_named_loss_does_not_affect_opposing_gargoyles(self):
        self.e.cards['hero']['classifications']=['Gargoyle']
        self.e.cards['hero']['statics']=[{'static':'cannot_ready_hand_at_least','amount':3,'ability_name':'Stone by Day'}]
        self.e.cards['other']['statics']=[compile_cost_pattern({'type':'static','effect':'Your Gargoyle characters lose the Stone by Day ability.'})]
        s=self.e.scenario(hands=[['song']*3,[]],boards=[[{'card':'hero','ready':False}],['other']])
        self.assertFalse(self.e._ready(s,0,s.players[0].board[0]))

    def test_unbound_named_discount_and_unknown_cost_remain_uncompiled(self):
        self.assertIsNone(compile_cost_pattern({'type':'action','effect':'You pay 1 ⬡ less for the next card you play with that name this turn.'}))
        self.assertIsNone(compile_cost_pattern({'type':'activated','costs':['Reveal 2 cards with the same name in your hand','Destroy the moon'],'effect':'Draw a card.'}))


if __name__=='__main__':
    unittest.main()
