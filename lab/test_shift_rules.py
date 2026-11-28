"""Official 8.10 variant costs, physical stacks and delayed return examples."""
from copy import deepcopy
import unittest

import test_resolution
import test_applied_rules
from rules_catalog import compile_effect,effect
from shift_rules import compile_shift_variant


class ShiftVariantChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def mode(self,keyword='Temporary Shift',number=1):
        result=compile_shift_variant({'type':'keyword','keyword':keyword,'keywordValueNumber':number})
        self.assertIsNotNone(result,keyword)
        self.e.cards['shift']['keywords']={}
        self.e.cards['shift']['statics']=[result]

    def shift(self,s,index=0,source=1):
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='shift_variant' and a['source']==source and a['index']==index)
        return self.e.step(s,action)

    def resolve(self,s,index=0):
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='resolve' and a['index']==index and not a.get('skip'))
        return self.e.step(s,action)

    def test_temporary_restores_base_keeps_exertion_and_removes_damage(self):
        self.mode()
        s=self.e.scenario(hands=[['shift'],[]],boards=[[{'card':'hero','ready':False,'dry':True,'damage':3}],[]],
                          decks=[['item','song'],['other','song']],ink=(1,0))
        original=s.players[0].board[0].card.instance
        s=self.shift(s)
        self.assertEqual(s.players[0].board[0].damage,3)
        self.assertEqual(len(s.floating),1)
        s=self.e.step(s,{'kind':'end'})
        s=self.resolve(s)
        b=s.players[0].board[0]
        self.assertEqual(b.card,'hero')
        self.assertEqual(b.card.instance,original)
        self.assertEqual(b.damage,0)
        self.assertFalse(b.ready)
        self.assertTrue(b.dry)
        self.assertFalse(b.played_shift)
        self.assertEqual(s.players[0].hand,['shift'])

    def test_temporary_normal_play_does_not_create_delayed_return(self):
        self.mode()
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(2,0),decks=[['item'],['other']])
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual(s.floating,[])
        s=self.e.step(s,{'kind':'end'})
        self.assertEqual([b.card for b in s.players[0].board],['hero','shift'])

    def test_covered_temporary_card_returns_and_heals_active_top_per_official_notes(self):
        self.mode()
        upper=deepcopy(self.e.cards['shift'])
        upper.update(id='upper',label='upper',keywords={'Shift':1},shift_names=['hero'],statics=[])
        self.e.cards['upper']=upper
        s=self.e.scenario(hands=[['shift','upper'],[]],boards=[[{'card':'hero','damage':3,'dry':True}],[]],
                          decks=[['item'],['other']],ink=(2,0))
        temporary=s.players[0].hand[0].instance
        s=self.shift(s)
        s=self.e.step(s,{'kind':'shift','index':0,'source':1,'exerted':False})
        self.assertEqual(s.players[0].board[0].under[0]['card'].instance,temporary)
        s=self.e.step(s,{'kind':'end'})
        s=self.resolve(s)
        b=s.players[0].board[0]
        self.assertEqual(b.card,'upper')
        self.assertEqual(b.damage,0)
        self.assertEqual([u['card'] for u in b.under],['hero'])
        self.assertEqual(s.players[0].hand[0].instance,temporary)

    def test_two_temporary_returns_can_resolve_top_first_or_middle_first(self):
        self.mode()
        initial=self.e.scenario(hands=[['shift','shift'],[]],boards=[[{'card':'hero','damage':2,'dry':True}],[]],
                               decks=[['item'],['other']],ink=(2,0))
        initial=self.shift(initial); initial=self.shift(initial)
        initial=self.e.step(initial,{'kind':'end'})
        self.assertEqual(len(initial.bag),2)
        for first in (0,1):
            s=self.resolve(initial,first)
            s=self.resolve(s,0)
            self.assertEqual(s.players[0].board[0].card,'hero')
            self.assertEqual(s.players[0].board[0].damage,0)
            self.assertEqual(s.players[0].hand,['shift','shift'])
            self.e.assert_invariants(s)

    def test_banished_temporary_stays_in_discard(self):
        self.mode()
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(1,0),decks=[['item'],['other']])
        s=self.shift(s)
        self.e._remove(s,0,s.players[0].board[0],'discard')
        s=self.e.step(s,{'kind':'end'})
        s=self.resolve(s)
        self.assertEqual(s.players[0].discard,['shift','hero'])
        self.assertEqual(s.players[0].hand,[])

    def test_temporary_departure_does_not_replay_underlying_card(self):
        self.mode()
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'When you play this character, gain 2 lore.'})]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(1,0),decks=[['item'],['other']])
        s=self.shift(s)
        s=self.e.step(s,{'kind':'end'})
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,0)
        self.assertEqual(s.bag,[])

    def test_classification_temporary_uses_classification_instead_of_name(self):
        self.mode('Temporary Red Panda Shift',2)
        self.e.cards['hero']['classifications']=['Red Panda']
        self.e.cards['shift'].update(base_name='unrelated',names=['unrelated'])
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(2,0))
        s=self.shift(s)
        self.assertEqual(s.players[0].board[0].card,'shift')
        self.assertTrue(s.floating)

    def test_potato_drying_depends_on_base_presence_at_turn_start(self):
        self.mode('Potato Shift',1)
        self.e.cards['item'].update(base_name='Potato',names=['Potato'])
        for dry in (False,True):
            s=self.e.scenario(hands=[['shift'],[]],boards=[[{'card':'item','dry':dry}],[]],ink=(1,0))
            s=self.shift(s)
            b=s.players[0].board[0]
            self.assertEqual(b.dry,dry)
            self.assertEqual(any(a['kind']=='quest' for a in self.e.legal_actions(s)),dry)
            self.assertEqual([u['card'] for u in b.under],['item'])

    def test_variant_cost_combines_shift_and_next_character_discount(self):
        self.mode('Temporary Shift',3)
        self.e.cards['hero']['statics']=[{'static':'shift_discount','amount':1}]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(1,0))
        s.timed.append({'target':None,'payment_modifier':True,'owner':0,'filter':{'type':'Character'},
                        'amount':1,'expires_turn':s.turn,'expires_phase':'end'})
        s=self.shift(s)
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertFalse(any(r.get('payment_modifier') for r in s.timed))

    def test_drop_shift_pays_actual_drops_without_inventing_ready_ink(self):
        result=compile_shift_variant({'type':'keyword','keyword':'Shift','keywordValue':'Remove 2 ink drops'})
        self.assertIsNotNone(result)
        self.e.cards['shift'].update(keywords={},statics=[result])
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you remove an ink drop, gain 1 lore.'})]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]])
        s.players[0].ink_drops=1
        self.assertFalse(any(a['kind']=='shift_variant' for a in self.e.legal_actions(s)))
        s.players[0].ink_drops=2
        s=self.shift(s)
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(s.players[0].ink_drops,0)
        self.assertTrue(s.players[0].board[0].played_with_drop)
        self.assertEqual(len(s.bag),2)

    def test_removed_base_does_not_turn_facedown_boost_card_into_character(self):
        self.mode()
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero'],[]],ink=(1,0),decks=[['item','song'],['other']])
        s=self.shift(s)
        b=s.players[0].board[0]
        s.players[0].hand.append(b.under.pop(0)['card'])
        hidden=s.players[0].deck.pop(0)
        b.under.append({'card':hidden,'faceup':False})
        s=self.e.step(s,{'kind':'end'})
        s=self.resolve(s)
        self.assertEqual(s.players[0].board,[])
        self.assertEqual([e['card'] for e in s.limbo],[hidden])
        self.assertFalse(s.limbo[0]['faceup'])
        self.e.assert_invariants(s)

    def test_duo_combo_compile_and_malformed_variants_are_excluded(self):
        for keyword,variant in [('Duo Shift','duo'),('Combo Shift','combo')]:
            self.assertEqual(compile_shift_variant({'type':'keyword','keyword':keyword,'keywordValueNumber':2}),
                             {'static':'shift_mode','variant':variant,'amount':2})
        self.assertIsNone(compile_shift_variant({'type':'keyword','keyword':'Temporary Made Up Shift','keywordValueNumber':2}))
        self.assertIsNone(compile_shift_variant({'type':'keyword','keyword':'Temporary Shift','keywordValueNumber':-1}))


class TwoBaseShiftConformanceChecks(unittest.TestCase):
    """Physical inheritance plus the official location-choice Q&A."""
    def setUp(self):
        test_applied_rules.AppliedChecks.setUp(self)
        self.e.cards['shift'].update(base_name='hero & other',names=['hero & other','hero','other'],keywords={},
            statics=[{'static':'shift_mode','variant':'duo','amount':2}])

    def mode(self):
        return self.e.cards['shift']['statics'][0]

    def merge(self,s,sources=(1,2),**kwargs):
        action={'kind':'shift_variant','index':0,'source':sources[0],
            'sources':list(sources),'mode':0,'exerted':False}
        if 'location' in kwargs:
            action['location']=kwargs.pop('location')
        return self.e.perform_variant_shift(s,action,**kwargs)

    def test_component_names_need_distinct_bases_and_offer_both_orders(self):
        s=self.e.scenario(boards=[['hero','other','location'],[]])
        self.assertEqual(self.e.variant_shift_bases(s,0,self.e.cards['shift'],self.mode()),[(1,2),(2,1)])
        self.e.cards['hero'].update(base_name='hero & other',names=['hero & other','hero','other'])
        one=self.e.scenario(boards=[['hero'],[]])
        self.assertEqual(self.e.variant_shift_bases(one,0,self.e.cards['shift'],self.mode()),[])
        self.e.cards['other'].update(base_name='hero & other',names=['hero & other','hero','other'])
        self.assertEqual(self.e.variant_shift_bases(s,0,self.e.cards['shift'],self.mode()),[(1,2),(2,1)])
        self.mode()['variant']='combo'
        self.assertEqual(self.e.variant_shift_bases(s,0,self.e.cards['shift'],self.mode()),[(1,),(2,),(1,2),(2,1)])

    def test_morph_or_shift_alias_substitutes_only_one_required_base(self):
        self.e.cards['hero'].update(names=['different'],base_name='different',statics=[{'static':'rule_modifier','rule':'shift_any'}])
        s=self.e.scenario(boards=[['hero','other'],[]])
        self.assertEqual(self.e.variant_shift_bases(s,0,self.e.cards['shift'],self.mode()),[(1,2),(2,1)])
        self.e.cards['hero']['statics']=[{'static':'rule_modifier','rule':'shift_alias','names':['hero']}]
        self.assertEqual(self.e.variant_shift_bases(s,0,self.e.cards['shift'],self.mode()),[(1,2),(2,1)])
        self.assertEqual(self.e.variant_shift_bases(self.e.scenario(boards=[['hero'],[]]),0,self.e.cards['shift'],self.mode()),[])

    def test_both_stacks_and_physical_order_are_preserved(self):
        s=self.e.scenario(hands=[['shift'],[]],boards=[[
            {'card':'hero','under':[{'card':'item','faceup':False}]},
            {'card':'other','under':[{'card':'hero','faceup':True}]}],[]],ink=(2,0))
        expected=[s.players[0].board[1].card.instance,s.players[0].board[1].under[0]['card'].instance,
                  s.players[0].board[0].card.instance,s.players[0].board[0].under[0]['card'].instance]
        top=self.merge(s,(2,1))
        self.assertEqual(top.uid,2)
        self.assertEqual([r['card'].instance for r in top.under],expected)
        self.assertEqual([r['faceup'] for r in top.under],[True,True,True,False])
        self.assertIs(self.e.find(s,1)[1],top)
        self.assertEqual(s.uid_aliases,{1:2})
        self.e.assert_invariants(s)
        self.e._remove(s,0,top,'discard')
        self.assertEqual([c.instance for c in s.players[0].discard[1:]],expected)
        self.e.assert_invariants(s)

    def test_state_damage_additive_and_applied_effects_combine_without_printed_inheritance(self):
        self.e.cards['hero']['keywords']={'Evasive':1}
        self.e.cards['hero']['statics']=[{'static':'continuous','scope':'self','changes':{'strength':8}}]
        s=self.e.scenario(hands=[['shift'],[]],boards=[[
            {'card':'hero','ready':True,'dry':True,'damage':1,'modifiers':{'strength':1},'granted':{'Resist':1}},
            {'card':'other','ready':False,'dry':False,'damage':2,'modifiers':{'strength':2},'granted':{'Resist':2,'Rush':1}}],[]],ink=(2,0))
        for b,bonus,classification in zip(s.players[0].board,(3,4),('Detective','Villain')):
            self.e.add_timed(s,0,b,{'changes':{'strength':bonus},'classifications':[classification]})
        top=self.merge(s)
        self.assertFalse(top.ready);self.assertFalse(top.dry)
        self.assertEqual(top.damage,3)
        self.assertEqual(self.e.stat(top,'strength',s),12)
        self.assertEqual(self.e.keywords(s,top),{'Resist':3,'Rush':1})
        self.assertTrue({'Detective','Villain'}<=self.e.classifications(s,top))
        self.e.expire_timed(s,'end')
        self.assertEqual(self.e.stat(top,'strength',s),5)
        self.assertFalse({'Detective','Villain'} & self.e.classifications(s,top))

    def test_source_bound_grants_end_after_all_precover_snapshots(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you play another character, gain 1 lore.'})]
        self.e.cards['other']['effects']=[compile_effect({'type':'triggered','effect':'Whenever you play another character, gain 1 lore.'})]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','other','item'],[]],ink=(2,0))
        first,second,giver=s.players[0].board
        self.e.add_timed(s,0,first,{'duration':'while_source','source_uid':second.uid,'source_instance':second.card.instance,'changes':{'strength':5}})
        self.e.add_timed(s,0,second,{'duration':'while_source','source_uid':giver.uid,'source_instance':giver.card.instance,'changes':{'strength':3}})
        first_instance=first.card.instance;second_instance=second.card.instance
        top=self.merge(s)
        snapshots={row['effect']['event_context']['source_instance']:row['effect']['event_context'] for row in s.bag}
        self.assertEqual(snapshots[first_instance]['source_strength'],7)
        self.assertEqual(snapshots[second_instance]['source_strength'],5)
        self.assertEqual(self.e.stat(top,'strength',s),5)
        self.assertEqual(len(s.timed),1)
        self.e._remove(s,0,giver,'discard')
        self.assertEqual(self.e.stat(top,'strength',s),2)

    def test_independent_once_grants_retain_limits_and_queued_instances(self):
        grant=compile_effect({'type':'triggered','effect':'Once per turn, when this character quests, gain 1 lore.'})
        self.assertIsNotNone(grant)
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','other'],[]],ink=(2,0))
        for b in s.players[0].board:
            self.e.add_timed(s,0,b,{'effects':[grant]})
        second=s.players[0].board[1]
        self.e._emit(s,'quested',0,second)
        pending=s.bag.pop()
        self.e._execute(s,pending['effect'],0,2,{})
        self.assertEqual(s.players[0].lore,1)
        # A queued second instance must also use the migrated limit identity.
        self.e._emit(s,'quested',0,second)
        top=self.merge(s)
        queued=s.bag.pop()
        self.e._execute(s,queued['effect'],0,2,{})
        self.assertEqual(s.players[0].lore,1)
        self.e._emit(s,'quested',0,top)
        self.assertEqual(len(s.bag),2)
        while s.bag:
            row=s.bag.pop(0);self.e._execute(s,row['effect'],0,row['source'],{})
        self.assertEqual(s.players[0].lore,2)
        self.assertEqual(len({p['limit_identity'] for p in self.e.abilities(s,top)}),2)

    def test_native_activated_limit_uses_physical_identity_while_applied_limit_survives(self):
        native=effect('activate',[{'op':'lore','amount':1}]);native.update(limit=1,ontology_effect='same-text')
        self.e.cards['hero']['effects']=[native]
        self.e.cards['shift']['effects']=[deepcopy(native)]
        applied=deepcopy(native);applied['ontology_effect']='unused'
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','other'],[]],ink=(2,0))
        self.e.add_timed(s,0,s.players[0].board[1],{'effects':[applied]})
        for source in (1,2):
            program=self.e.abilities(s,self.e.find(s,source)[1])[0]
            self.e._execute(s,program,0,source,{})
        self.assertEqual(s.players[0].lore,2)
        top=self.merge(s)
        self.assertEqual([a['effect'] for a in self.e.legal_actions(s) if a['kind']=='activate'],[0])
        native_key=self.e.ability_limit_key(s,self.e.abilities(s,top)[0],top.uid)
        self.e._execute(s,self.e.abilities(s,top)[0],0,top.uid,{})
        self.assertEqual(s.players[0].lore,3)
        self.assertIn(native_key,s.resolved_counts)
        self.assertFalse(any(a['kind']=='activate' for a in self.e.legal_actions(s)))

    def test_fixed_floating_target_and_effect_follow_second_base(self):
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','other'],[]],ink=(2,0))
        child=effect('event',[{'op':'banish','ref':'last_target'}])
        child['listen']={'events':['turn_end'],'side':'own'}
        self.e.spawn_trigger(s,{'effect':child,'bind_target':True,'bind_effect_target':True,'once':True},0,None,{'target':2})
        top=self.merge(s)
        self.e._emit(s,'turn_end',0,top)
        self.assertEqual(len(s.bag),1)
        row=s.bag.pop();self.e._execute(s,row['effect'],0,row['source'],{})
        self.assertEqual(s.players[0].board,[])
        self.assertEqual(s.players[0].discard,['shift','hero','other'])
        self.e.assert_invariants(s)

    def test_history_follows_both_identities_without_rewriting_event_time_records(self):
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','other'],[]],ink=(2,0))
        for b in s.players[0].board:
            self.e._emit(s,'quested',0,b)
        before=deepcopy(s.history)
        top=self.merge(s)
        self.assertEqual(s.history[:2],before)
        self.assertTrue(self.e.condition_holds(s,{'kind':'history','event':'quested','source':True},0,top.uid))
        self.assertEqual(self.e.quantity(s,{'kind':'pr_history_count','event':'quested','source':True},0,top.uid),2)
        self.assertTrue(self.e.event_matches(s,{'events':['quested'],'ordinal':{'event':'quested','number':2,'source':True}},
            'quested',0,top,0,top.uid,self.e.cards[top.card],{}))
        self.assertEqual(self.e.targets(s,{'type':'Character','side':'own','other':True},0,None,context={'selected_targets':[2]}),[])

    def test_old_covered_self_observer_does_not_observe_the_new_top(self):
        self.e.cards['hero']['effects']=[compile_effect({'type':'triggered','effect':'When you play this character, gain 1 lore.'})]
        self.e.cards['other']['effects']=[compile_effect({'type':'triggered','effect':'When you play this character, gain 1 lore.'})]
        self.e.cards['shift']['effects']=[compile_effect({'type':'triggered','effect':'When you play this character, gain 2 lore.'})]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','other'],[]],ink=(2,0))
        self.merge(s)
        self.assertEqual(len(s.bag),1)
        self.assertEqual(s.bag[0]['card'],'shift')

    def test_all_origin_zones_use_exact_physical_card_and_consume_modifiers_once(self):
        for zone in ('hand','discard','deck','under'):
            for free in (False,True):
                with self.subTest(zone=zone,free=free):
                    s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','other','item'],[]],ink=(2,0))
                    cid=s.players[0].hand[0]
                    if zone!='hand':
                        s.players[0].hand.pop()
                        if zone=='under':
                            s.players[0].board[2].under.append({'card':cid,'faceup':False})
                        else:
                            getattr(s.players[0],zone).append(cid)
                    s.timed.append({'target':None,'payment_modifier':True,'owner':0,'filter':{'type':'Character'},
                        'amount':1,'expires_turn':s.turn,'expires_phase':'end'})
                    top=self.merge(s,zone=zone,source_under=3 if zone=='under' else None,free=free)
                    self.assertEqual(top.card.instance,cid.instance)
                    self.assertEqual(s.players[0].ready_ink,2 if free else 1)
                    self.assertFalse([r for r in s.timed if r.get('payment_modifier')])
                    self.assertEqual(any(r['event']=='discard_left' for r in s.history),zone=='discard')
                    self.e.assert_invariants(s)

    def test_shift_discounts_from_both_bases_are_applied_once(self):
        for key in ('hero','other'):
            self.e.cards[key]['statics']=[{'static':'shift_discount','amount':1}]
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','other'],[]])
        self.assertEqual(self.e.variant_shift_cost(s,self.e.cards['shift'],self.mode(),[1,2]),0)
        self.merge(s)
        self.assertEqual(s.players[0].ready_ink,0)

    def test_aliases_do_not_reconnect_to_replayed_physical_cards(self):
        s=self.e.scenario(hands=[['shift'],[]],boards=[['hero','other'],[]],ink=(2,0))
        top=self.merge(s)
        self.e._remove(s,0,top,'hand')
        original=s.players[0].hand.pop(2)
        self.e.enter_played(s,0,original)
        self.assertIsNone(self.e.find(s,2)[1])
        self.assertEqual(s.players[0].board[0].card,original)
        self.assertNotEqual(s.players[0].board[0].uid,2)
        self.e.assert_invariants(s)

    def test_alias_chains_follow_a_later_merge_without_cycles_or_catalog_mutation(self):
        catalog=deepcopy(self.e.cards)
        s=self.e.scenario(hands=[['shift','shift'],[]],boards=[['hero','other','hero'],[]],ink=(4,0))
        self.e.add_timed(s,0,s.players[0].board[1],{'changes':{'strength':3}})
        self.merge(s)
        top=self.merge(s,(3,1))
        self.assertEqual(self.e.resolve_uid(s,2),3)
        self.assertIs(self.e.find(s,1)[1],top)
        self.assertEqual(self.e.stat(top,'strength',s),5)
        self.assertEqual(len(top.under),4)
        self.assertEqual(self.e.cards,catalog)
        self.e.assert_invariants(s)

    def test_ambiguous_location_needs_explicit_choice_before_payment(self):
        for locations in ((3,4),(3,None)):
            with self.subTest(locations=locations):
                s=self.e.scenario(hands=[['shift'],[]],boards=[[
                    {'card':'hero','location':locations[0]},
                    {'card':'other','location':locations[1]},'location','location'],[]],ink=(2,0))
                before=s.key()
                with self.assertRaisesRegex(ValueError,'location choice is required'):
                    self.merge(s)
                self.assertEqual(s.key(),before)
                self.assertEqual(self.e.variant_shift_bases(s,0,self.e.cards['shift'],self.mode()),[(1,2),(2,1)])
                top=self.merge(s,location=locations[1])
                self.assertEqual(top.location,locations[1])
                self.assertFalse(any(r['event']=='moved' for r in s.history))
        s=self.e.scenario(hands=[['shift'],[]],boards=[[
            {'card':'hero','location':3},{'card':'other','location':3},'location'],[]],ink=(2,0))
        self.assertEqual(self.merge(s).location,3)


if __name__=='__main__':
    unittest.main()
