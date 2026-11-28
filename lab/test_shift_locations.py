"""Independent location-choice conformance against the official 2026-09-02 FAQ.

Primary: Takara Tomy's Sulley & Boo Q&A. A two-base Shift can retain either
original position, including unlocated only when a base was unlocated, and
does not move a character. The real three Core team cards are exercised here.
"""
from copy import deepcopy
from itertools import product
import unittest

from engine import Engine,IllegalAction
from rules_catalog import compile_catalog,compile_effect


TEAMS={
    'card:3070':('card:12','card:3058'),   # Mickey / Minnie
    'card:3000':('card:3123','card:3131'), # Sulley / Boo
    'card:3104':('card:3085','card:2893'), # Dash / Violet
}
COVE='card:792'
STADIUM='card:3401'
PORT='card:3299'
FILLER='card:12'
UNSET=object()


class ShiftLocationConformanceChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog=compile_catalog()

    def setUp(self):
        self.e=Engine(deepcopy(self.catalog))

    def state(self,team='card:3070',positions=(None,None),under=False,origin='hand',extra=None,ink=8):
        first,second=TEAMS[team]
        bases=[{'card':cid,'ready':True,'dry':True,'location':position}
               for cid,position in zip((first,second),positions)]
        if under:
            bases[0]['under']=[{'card':FILLER,'faceup':False}]
            bases[1]['under']=[{'card':FILLER,'faceup':True}]
        board=bases+[COVE,STADIUM,PORT]+list(extra or [])
        s=self.e.scenario(boards=[board,[]],hands=[[team] if origin=='hand' else [],[]],
                          decks=[([team] if origin in {'discard','deck'} else [])+[FILLER]*10,[]],ink=(ink,0))
        if origin=='discard':
            s.players[0].discard.append(s.players[0].deck.pop(0))
        return s

    def two_base_actions(self,s,kind='shift_variant'):
        return [a for a in self.e.legal_actions(s) if a['kind']==kind
                and (kind!='play_rule' or a.get('method')=='shift_variant')
                and len(a.get('sources',[]))==2]

    def action(self,s,sources=(1,2),location=UNSET,kind='shift_variant'):
        choices=[a for a in self.two_base_actions(s,kind) if a['sources']==list(sources)]
        if location is not UNSET:
            choices=[a for a in choices if a.get('location',UNSET)==location]
        self.assertTrue(choices,(sources,location,self.e.legal_actions(s)))
        return choices[0]

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_all_three_whole_cards_are_compiled(self):
        for cid in TEAMS:
            with self.subTest(card=cid):
                self.assertIn(cid,self.e.cards)
                self.assertTrue(any(r.get('variant') in {'duo','combo'} for r in self.e.cards[cid]['statics']))

    def test_all_nine_position_pairs_offer_and_perform_only_original_positions(self):
        for team,positions in product(TEAMS,product((None,3,4),repeat=2)):
            original_positions=set(positions)
            initial=self.state(team,positions)
            original_cards={b.uid:b.card.instance for b in initial.players[0].board[:2]}
            for order in [(1,2),(2,1)]:
                with self.subTest(card=team,positions=positions,order=order):
                    choices=[a for a in self.two_base_actions(initial) if a['sources']==list(order)]
                    offered={a['location'] if 'location' in a else positions[order[0]-1] for a in choices}
                    self.assertEqual(offered,original_positions)
                    self.assertEqual(len(choices),len(original_positions))
                    for action in choices:
                        if len(original_positions)>1:
                            self.assertIn('location',action)
                        else:
                            self.assertNotIn('location',action)
                        expected=action.get('location',positions[order[0]-1])
                        s=self.e.step(initial,action)
                        top=self.e.find(s,action['source'])[1]
                        self.assertEqual(top.location,expected)
                        self.assertEqual(top.card,team)
                        self.assertEqual([u['card'].instance for u in top.under],
                                         [original_cards[uid] for uid in order])
                        self.assertFalse(any(row['event']=='moved' for row in s.history))
                        self.assertEqual(s.bag,[])
                        self.e.assert_invariants(s)

    def test_distinct_locations_do_not_offer_unlocated_or_a_third_location(self):
        for team in TEAMS:
            s=self.state(team,(3,4))
            for action in self.two_base_actions(s):
                self.assertIn(action['location'],{3,4})
                self.assertIsNotNone(action['location'])
                self.assertNotEqual(action['location'],5)

    def test_explicit_none_is_a_real_choice_independent_of_stack_order(self):
        for team,order in product(TEAMS,[(1,2),(2,1)]):
            s=self.state(team,(3,None))
            action=self.action(s,order,None)
            self.assertIn('location',action)
            s=self.e.step(s,action)
            self.assertIsNone(self.e.find(s,action['source'])[1].location)

    def test_missing_or_illegal_location_rejects_before_any_direct_payment_or_mutation(self):
        for team in TEAMS:
            initial=self.state(team,(3,4))
            legal=self.action(initial,location=3)
            bad_actions=[]
            missing=deepcopy(legal);del missing['location'];bad_actions.append(missing)
            bad_actions.extend({**legal,'location':value} for value in (None,5,999))
            for action in bad_actions:
                with self.subTest(card=team,action=action):
                    before=deepcopy(initial)
                    with self.assertRaises(IllegalAction):
                        self.e.step(initial,action)
                    self.assertEqual(initial,before)
                    direct=deepcopy(initial)
                    with self.assertRaises(ValueError):
                        self.e.perform_variant_shift(direct,action)
                    self.assertEqual(direct,before)

    def test_unaffordable_paid_combo_never_offers_or_mutates(self):
        for team in ['card:3000','card:3104']:
            s=self.state(team,(3,None),ink=0)
            before=deepcopy(s)
            self.assertEqual(self.two_base_actions(s),[])
            malformed={'kind':'shift_variant','index':0,'source':1,'sources':[1,2],
                       'mode':0,'location':None,'exerted':False}
            with self.assertRaises(IllegalAction):
                self.e.step(s,malformed)
            self.assertEqual(s,before)

    def test_single_base_combo_keeps_that_base_position(self):
        for team,source in product(['card:3000','card:3104'],(1,2)):
            s=self.state(team,(3,4))
            choices=[a for a in self.e.legal_actions(s) if a['kind']=='shift_variant'
                     and a['source']==source and not a.get('sources')]
            self.assertEqual(len(choices),1)
            self.assertNotIn('location',choices[0])
            s=self.e.step(s,choices[0])
            self.assertEqual(self.e.find(s,source)[1].location,source+2)
            other=3-source
            self.assertEqual(self.e.find(s,other)[1].card,TEAMS[team][other-1])
            self.assertEqual(self.e.find(s,other)[1].location,other+2)

    def test_shifting_does_not_trigger_port_authority_or_a_mine_movement_listener(self):
        # Seven Dwarfs' Mine is outside Core. This listener fixture uses the
        # moved/here condition in its official CR 6.5.7 example; no whole-card
        # or compiler coverage is claimed for the fixture.
        mine=compile_effect({'type':'action','effect':'Deal 1 damage to chosen character.'})
        mine.update(trigger='event',listen={'events':['moved'],'side':'own','during':'own','here':True},limit=1)
        self.e.cards[COVE]['effects']=[mine]
        for positions,choice in [((3,5),3),((3,5),5),((None,5),None),((None,5),5)]:
            s=self.state(positions=positions)
            s=self.e.step(s,self.action(s,location=choice))
            self.assertEqual(s.bag,[])
            self.assertEqual([p.ink_drops for p in s.players],[0,0])
            self.assertEqual([p.lore for p in s.players],[0,0])
            self.assertFalse(any(row['event']=='moved' for row in s.history))

    def test_played_here_observers_see_only_the_chosen_position(self):
        for cid,amount in [(COVE,1),(STADIUM,2)]:
            observer=compile_effect({'type':'action','effect':f'Gain {amount} lore.'})
            observer.update(trigger='event',listen={'events':['played'],'side':'own','here':True,'filter':{'type':'Character'}})
            self.e.cards[cid]['effects']=[observer]
        for destination,amount in [(3,1),(4,2)]:
            s=self.state(positions=(3,4))
            s=self.e.step(s,self.action(s,location=destination))
            self.assertEqual([row['source'] for row in s.bag],[destination])
            played=next(row for row in s.history if row['event']=='played')
            self.assertEqual(played['location'],destination)
            s=self.resolve(s)
            self.assertEqual(s.players[0].lore,amount)
        s=self.state(positions=(3,None))
        s=self.e.step(s,self.action(s,location=None))
        self.assertEqual(s.bag,[])

    def test_real_location_auras_apply_immediately_and_only_at_chosen_location(self):
        for team,destination in product(TEAMS,(3,4,None)):
            positions=(3,4) if destination is not None else (3,None)
            s=self.state(team,positions)
            s=self.e.step(s,self.action(s,location=destination))
            top=self.e.find(s,1)[1];card=self.e.cards[team]
            strength_bonus={3:1,4:2,None:0}[destination]
            self.assertEqual(self.e.stat(top,'strength',s),card['strength']+strength_bonus)
            self.assertEqual(self.e.stat(top,'willpower',s),card['willpower']+(destination==3))

    def test_both_bases_applied_effects_survive_but_old_location_auras_do_not(self):
        for team in TEAMS:
            s=self.state(team,(3,4))
            for base,amount in zip(s.players[0].board[:2],(3,4)):
                self.e.add_timed(s,0,base,{'changes':{'strength':amount}})
            s=self.e.step(s,self.action(s,location=4))
            top=self.e.find(s,1)[1]
            self.assertEqual(self.e.stat(top,'strength',s),self.e.cards[team]['strength']+3+4+2)
            self.assertEqual(self.e.stat(top,'willpower',s),self.e.cards[team]['willpower'])

    def test_dash_retains_both_under_piles_and_draws_for_all_boost_cards(self):
        s=self.state('card:3104',(3,None),under=True)
        before=len(s.players[0].deck)
        s=self.e.step(s,self.action(s,location=3))
        top=self.e.find(s,1)[1]
        self.assertEqual(len(top.under),4)
        self.assertEqual([u['faceup'] for u in top.under],[True,False,True,True])
        self.assertEqual(self.e.stat(top,'strength',s),6)
        s=self.e.step(s,{'kind':'quest','source':1})
        self.assertEqual(len(s.bag),1)
        s=self.resolve(s)
        self.assertEqual(before-len(s.players[0].deck),4)

    def test_mickey_minnie_banish_replacement_ramps_the_complete_merged_stack(self):
        s=self.state('card:3070',(3,4),under=True)
        s=self.e.step(s,self.action(s,sources=(2,1),location=3))
        top=self.e.find(s,2)[1]
        expected={top.card.instance}|{u['card'].instance for u in top.under}
        before=len(s.players[0].inkwell);ready=s.players[0].ready_ink
        self.e._remove(s,0,top,'discard')
        self.assertEqual(len(s.players[0].inkwell),before+5)
        self.assertTrue(expected<={c.instance for c in s.players[0].inkwell})
        self.assertEqual(s.players[0].ready_ink,ready)
        self.assertEqual(s.players[0].discard,[])
        self.assertIsNone(self.e.find(s,2)[1])
        self.e.assert_invariants(s)

    def test_sulley_boo_can_replay_both_former_bases_after_located_merge(self):
        s=self.state('card:3000',(3,4))
        originals={b.card.instance for b in s.players[0].board[:2]}
        s=self.e.step(s,self.action(s,location=4))
        self.e._remove(s,0,self.e.find(s,1)[1],'discard')
        s=self.resolve(s)
        while s.selection:
            s=self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('decline_play')))
        returned=[b for b in s.players[0].board if self.e.cards[b.card]['type']=='Character']
        self.assertEqual({b.card.instance for b in returned},originals)
        self.assertTrue(all(b.location is None and not b.dry for b in returned))
        self.assertEqual(s.players[0].discard,['card:3000'])
        self.e.assert_invariants(s)

    def test_discard_permission_keeps_location_choices_and_forced_exertion(self):
        for team in TEAMS:
            s=self.state(team,(3,None),origin='discard',extra=[{'card':'card:2993','ready':False,'dry':True}])
            old=s.players[0].discard[0].instance
            actions=self.two_base_actions(s,'play_rule')
            self.assertEqual({a['location'] for a in actions},{None,3})
            action=self.action(s,location=None,kind='play_rule')
            s=self.e.step(s,action)
            top=self.e.find(s,1)[1]
            self.assertEqual(top.card.instance,old)
            self.assertIsNone(top.location)
            self.assertFalse(top.ready)
            self.assertEqual(s.players[0].discard,[])
            self.e.assert_invariants(s)

    def test_black_cauldron_under_permission_keeps_both_location_choices(self):
        for team in TEAMS:
            cauldron={'card':'card:2221','ready':True,'under':[{'card':team,'faceup':True}]}
            s=self.state(team,(3,None),origin='under',extra=[cauldron])
            old=self.e.find(s,6)[1].under[0]['card'].instance
            activation=next(a for a in self.e.legal_actions(s) if a['kind']=='activate' and a['source']==6 and a['effect']==1)
            s=self.e.step(s,activation);s=self.resolve(s)
            actions=self.two_base_actions(s,'play_rule')
            self.assertEqual({a['location'] for a in actions},{None,3})
            s=self.e.step(s,self.action(s,location=3,kind='play_rule'))
            self.assertEqual(self.e.find(s,1)[1].card.instance,old)
            self.assertEqual(self.e.find(s,1)[1].location,3)
            self.assertEqual(self.e.find(s,6)[1].under,[])
            self.e.assert_invariants(s)

    def test_paid_top_deck_instruction_keeps_explicit_unlocated_choice(self):
        program=compile_effect({'type':'action','effect':'Reveal the top card of your deck. You may play it as if it were in your hand. Otherwise, put it in your discard.'})
        self.assertIsNotNone(program)
        for team in TEAMS:
            s=self.state(team,(3,None),origin='deck')
            old=s.players[0].deck[0].instance
            self.e._execute(s,program,0,None,{})
            choices=[a for a in self.e.legal_actions(s) if a.get('method')=='shift_variant' and a.get('sources')==[1,2]]
            self.assertEqual({a['location'] for a in choices},{None,3})
            s=self.e.step(s,next(a for a in choices if a['location'] is None))
            self.assertEqual(self.e.find(s,1)[1].card.instance,old)
            self.assertIsNone(self.e.find(s,1)[1].location)
            self.assertFalse(any(row['event']=='moved' for row in s.history))
            self.e.assert_invariants(s)


if __name__=='__main__':
    unittest.main()
