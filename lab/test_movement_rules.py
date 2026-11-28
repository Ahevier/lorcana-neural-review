"""Official 4.7 movement and 6.7 partial-instruction regressions."""
from copy import deepcopy
import unittest

import test_resolution
from rules_catalog import compile_effect
from movement_rules import compile_movement


class MovementRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)
        for key in ('home','away','enemy_home'):
            self.e.cards[key]=deepcopy(self.e.cards['item'])
            self.e.cards[key].update(id=key,label=key,type='Location',move_cost=1,lore=2)

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip') and not a.get('alternative')))

    def card(self,text):
        program=compile_effect({'type':'action','effect':text})
        self.assertIsNotNone(program,text)
        self.e.cards['action']['effects']=[program]

    def play(self,s):
        return self.resolve(self.e.step(s,{'kind':'play','index':0,'exerted':False}))

    def trigger(self,text):
        effect=compile_effect({'type':'triggered','effect':text})
        self.assertIsNotNone(effect,text)
        self.e.cards['hero']['effects']=[effect]

    def quest(self,s):
        return self.resolve(self.e.step(s,{'kind':'quest','source':1}))

    # Rule 6.1.10 (loops): a loop of free moves stops after one pass. Each move is legal (4.1.1: turn
    # actions "can be taken any number of times"), but after a loop's iterations "a new action must be
    # taken": a free move already made this turn from the same position isn't offered again; it would
    # begin the second pass of a loop that has gone around once (engine.py `free_move_refused`;
    # engine-rs crates/engine/tests/fix_loop_6110.rs; docs/RULES-DECISIONS.md section 27). Uids:
    # player 0's board in order from 1.
    def free_locations(self):
        for key in ('home','away'):
            self.e.cards[key]['move_cost']=0

    def moves_of(self,s,uid):
        return [a['target'] for a in self.e.legal_actions(s) if a['kind']=='move' and a['source']==uid]

    def settle_all(self,s):
        while s.selection or s.bag or s.pending:
            s=self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip') and a.get('accept') is not False))
        return s

    def go(self,s,uid,target):
        self.assertIn(target,self.moves_of(s,uid))
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='move' and a['source']==uid and a['target']==target)
        s=self.settle_all(self.e.step(s,action))
        self.assertEqual(self.e.find(s,uid)[1].location,target)
        return s

    def test_6_1_10_free_moves_between_two_locations_stop_after_one_pass(self):
        self.free_locations()
        s=self.e.scenario(boards=[['hero','home','away'],[]])
        s=self.go(s,1,2)
        s=self.go(s,1,3)
        # From the second location the move back is new: the first move was made from off any location.
        s=self.go(s,1,2)
        self.assertEqual(self.moves_of(s,1),[],'the move to the second location would begin the second pass')
        self.assertIn({'kind':'end'},self.e.legal_actions(s))
        self.assertEqual(len([r for r in s.history if r['event']=='moved']),3)

    def test_6_1_10_moves_that_only_close_a_first_pass_are_offered(self):
        # The review's walk: three characters at the first of two locations. Six moves each reach a new
        # placement, and every free move is still offered after them, so (hero home, other away, third
        # home), never visited, is reached.
        self.free_locations()
        s=self.e.scenario(boards=[['hero','other','shift','home','away'],[]])
        for uid in (1,2,3):
            s=self.go(s,uid,4)
        for uid,target in ((3,5),(2,5),(1,5),(3,4),(2,4),(3,5)):
            s=self.go(s,uid,target)
        self.assertEqual((self.moves_of(s,1),self.moves_of(s,2),self.moves_of(s,3)),([4],[5],[4]))
        s=self.go(s,1,4)
        s=self.go(s,3,4)
        s=self.go(s,2,5)
        self.assertEqual([self.e.find(s,u)[1].location for u in (1,2,3)],[4,5,4])

    def test_6_1_10_goofys_family_vacation_doesnt_keep_the_loop_going(self):
        # Goofy - Set for Adventure's FAMILY VACATION with the other character already at that location:
        # the move doesn't happen (4.7.2), nothing is drawn and the once isn't used (6.1.1, 6.1.13.2), but
        # the choice is written down ('chosen' rows, which nothing reads afterwards). The review found that
        # this kept the first version's loop going without end, every pass a new position (engine-rs
        # fix_loop_6110.rs `goofys_family_vacation_doesnt_keep_the_loop_going`).
        self.free_locations()
        fv=compile_effect({'type':'triggered','effect':'Once during your turn, whenever this character moves to a location, you may move one of your other characters to that location for free. If you do, draw a card.'})
        self.assertIsNotNone(fv)
        self.e.cards['hero']['effects']=[fv]
        s=self.e.scenario(boards=[['hero','other','home','away'],[]],decks=[['item']*5,['item']*5])
        def move(s,uid,target,accept):
            s=self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='move' and a['source']==uid and a['target']==target))
            while s.selection or s.pending or s.bag:
                acts=self.e.legal_actions(s)
                skip=next((x for x in acts if x.get('skip')),None)
                s=self.e.step(s,skip if skip and not accept else next(x for x in acts if not x.get('skip')))
            return s
        s=move(s,1,3,False)
        s=move(s,2,4,False)
        hand=len(s.players[0].hand)
        s=move(s,1,4,True)
        self.assertEqual((self.e.find(s,1)[1].location,self.e.find(s,2)[1].location,len(s.players[0].hand)),(4,4,hand),
                         'nothing happened')
        self.assertIn(3,self.moves_of(s,1))
        s=move(s,1,3,False)
        self.assertNotIn(4,self.moves_of(s,1),'the same move from the same position again')

    def test_6_1_10_a_new_action_offers_the_free_move_again(self):
        self.free_locations()
        s=self.e.scenario(boards=[['hero','other','home','away'],[]])
        s=self.go(s,1,3)
        s=self.go(s,1,4)
        s=self.go(s,1,3)
        self.assertEqual(self.moves_of(s,1),[])
        quest=next(a for a in self.e.legal_actions(s) if a['kind']=='quest' and a['source']==2)
        s=self.settle_all(self.e.step(s,quest))
        self.assertEqual(self.moves_of(s,1),[4],'a new position: the move is offered again')
        s=self.go(s,1,4)
        s=self.go(s,1,3)
        self.assertEqual(self.moves_of(s,1),[],'the next pass stops the same way')

    def test_6_1_10_the_next_turn_offers_the_free_move_again(self):
        self.free_locations()
        s=self.e.scenario(boards=[['hero','home','away'],[]],decks=[['item']*3,['item']*3])
        s=self.go(s,1,2)
        s=self.go(s,1,3)
        s=self.go(s,1,2)
        self.assertEqual(self.moves_of(s,1),[])
        s=self.settle_all(self.e.step(s,{'kind':'end'}))
        self.assertEqual(s.active,1)
        s=self.settle_all(self.e.step(s,{'kind':'end'}))
        self.assertEqual(s.active,0)
        self.assertEqual(s.free_moves,[])
        self.assertEqual(self.moves_of(s,1),[3],'a new turn')

    def test_6_1_10_paid_moves_are_not_limited(self):
        # Move cost 1 (setUp): each move pays, so no position repeats.
        s=self.e.scenario(boards=[['hero','home','away'],[]],ink=(4,0))
        for k,target in enumerate((2,3,2,3)):
            s=self.go(s,1,target)
            self.assertEqual(s.players[0].ready_ink,3-k)
        self.assertEqual(s.free_moves,[])
        self.assertEqual(self.moves_of(s,1),[],'out of ink')

    def test_6_1_10_once_per_turn_move_triggers_make_the_first_passes_new(self):
        # Ring of Stones - Place of Legends' PART THE VEIL on both free locations: the first moves gain
        # lore, so they don't repeat a position; the first pass after both are used up does.
        self.free_locations()
        veil=compile_effect({'type':'triggered','effect':'Once during your turn, whenever a character moves here, gain 1 lore.'})
        self.assertIsNotNone(veil)
        for key in ('home','away'):
            self.e.cards[key]['effects']=[deepcopy(veil)]
        s=self.e.scenario(boards=[['hero','home','away'],[]])
        s=self.go(s,1,2)
        self.assertEqual(s.players[0].lore,1)
        s=self.go(s,1,3)
        self.assertEqual(s.players[0].lore,2)
        s=self.go(s,1,2)
        s=self.go(s,1,3)
        self.assertEqual(self.moves_of(s,1),[],'the next move would begin a second pass')
        self.assertEqual(s.players[0].lore,2)

    def test_6_1_10_a_redealt_copy_offers_the_same_moves(self):
        # A search copy re-deals the hands and decks and draws a new seed (planner/pilot.py
        # `determinize`). It must offer the moves the game offers, so the position a free move is
        # noted with counts hidden cards only by number (`State.loop_key`).
        import random
        self.free_locations()
        s=self.e.scenario(hands=[['item','action'],['song','other']],boards=[['hero','home','away'],[]],
                          decks=[['item','other','song','action']*3,['hero','item','other']*3])
        s=self.go(s,1,2)
        s=self.go(s,1,3)
        s=self.go(s,1,2)
        self.assertEqual(self.moves_of(s,1),[])
        rng=random.Random(11)
        redealt=0
        for _ in range(10):
            d=deepcopy(s)
            own=list(d.players[0].deck); rng.shuffle(own); d.players[0].deck=own
            pool=list(d.players[1].hand+d.players[1].deck); rng.shuffle(pool)
            h=len(d.players[1].hand); d.players[1].hand,d.players[1].deck=pool[:h],pool[h:]
            d.random_seed=rng.randrange(2**31)
            redealt+=d.key()!=s.key()
            self.assertEqual(self.e.legal_actions(d),self.e.legal_actions(s),'a re-dealt copy offers the same moves')
        self.assertGreater(redealt,0)

    def test_4_7_1_free_move_chooses_own_characters_and_locations(self):
        self.card('Move a character of yours to a location for free.')
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','ready':False,'dry':False},'home'],['other','enemy_home']],ink=(2,0))
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_move_character','target':1}])
        s=self.e.step(s,{'kind':'vm_move_character','target':1})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_move_location','target':2}])
        s=self.e.step(s,{'kind':'vm_move_location','target':2})
        hero=s.players[0].board[0]
        self.assertEqual(hero.location,2)
        self.assertFalse(hero.ready)
        self.assertFalse(hero.dry)
        self.assertEqual(s.players[0].ready_ink,0)
        self.assertEqual(len([r for r in s.history if r['event']=='moved']),1)

    def test_6_7_3_cannot_move_is_not_an_offered_character_choice(self):
        self.card('Move a character to a location for free.')
        self.e.cards['other']['statics']=[compile_effect({'type':'static','effect':"This character can't move to locations."})]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero','other','home'],['hero']],ink=(2,0))
        s=self.play(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_move_character','target':1}])

    def test_group_moves_all_characters_before_trigger_subscriptions(self):
        self.trigger('Whenever this character quests, you may move him and one of your other characters to the same location for free.')
        moved=compile_effect({'type':'triggered','effect':'Whenever this character moves to a location, gain 1 lore.'})
        self.e.cards['hero']['effects'].append(moved)
        self.e.cards['other']['effects']=[moved]
        seen=[];emit=self.e._emit
        def capture(state,event,*args,**kwargs):
            if event=='moved':
                seen.append([b.location for b in state.players[0].board[:2]])
            return emit(state,event,*args,**kwargs)
        self.e._emit=capture
        s=self.e.scenario(boards=[['hero','other','home'],[]])
        s=self.quest(s)
        self.assertEqual(s.selection['kind'],'move_group_other')
        s=self.e.step(s,{'kind':'vm_move_character','target':2})
        s=self.e.step(s,{'kind':'vm_move_location','target':3})
        self.assertEqual([b.location for b in s.players[0].board[:2]],[3,3])
        self.assertEqual(seen,[[3,3],[3,3]])
        self.assertEqual(len(s.bag),2)
        self.assertEqual(s.players[0].lore,1)

    def test_4_7_2_group_same_destination_moves_other_without_if_do_reward(self):
        self.trigger('Whenever this character quests, you may move him and one of your other characters to the same location for free. If you do, the other character gets +1 ◊ this turn.')
        s=self.e.scenario(boards=[[{'card':'hero','location':3,'dry':True},'other','home'],[]])
        s=self.quest(s)
        s=self.e.step(s,{'kind':'vm_move_character','target':2})
        self.assertIn({'kind':'vm_move_location','target':3},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'vm_move_location','target':3})
        self.assertEqual([b.location for b in s.players[0].board[:2]],[3,3])
        self.assertEqual(self.e.stat(s.players[0].board[1],'lore',s),1)
        self.assertEqual([r['uid'] for r in s.history if r['event']=='moved'],[2])

    def test_6_7_2_3_fixed_source_cannot_move_still_moves_legal_other(self):
        self.trigger('Whenever this character quests, you may move him and one of your other characters to the same location for free. If you do, the other character gets +1 ◊ this turn.')
        self.e.cards['hero']['statics']=[compile_effect({'type':'static','effect':"This character can't move to locations."})]
        s=self.e.scenario(boards=[['hero','other','home'],[]])
        s=self.quest(s)
        s=self.e.step(s,{'kind':'vm_move_character','target':2})
        s=self.e.step(s,{'kind':'vm_move_location','target':3})
        self.assertIsNone(s.players[0].board[0].location)
        self.assertEqual(s.players[0].board[1].location,3)
        self.assertEqual(self.e.stat(s.players[0].board[1],'lore',s),1)

    def test_group_independent_modifier_happens_after_partial_move(self):
        self.trigger('Whenever this character quests, you may move him and one of your other characters to the same location for free. The other character gets +2 ¤ this turn.')
        s=self.e.scenario(boards=[[{'card':'hero','location':3,'dry':True},'other','home'],[]])
        s=self.quest(s)
        s=self.e.step(s,{'kind':'vm_move_character','target':2})
        s=self.e.step(s,{'kind':'vm_move_location','target':3})
        self.assertEqual(self.e.stat(s.players[0].board[1],'strength',s),4)

    def test_group_success_grants_if_do_modifier(self):
        self.trigger('Whenever this character quests, you may move him and one of your other characters to the same location for free. If you do, the other character gets +1 ◊ this turn.')
        s=self.e.scenario(boards=[['hero','other','home'],[]])
        s=self.quest(s)
        s=self.e.step(s,{'kind':'vm_move_character','target':2})
        s=self.e.step(s,{'kind':'vm_move_location','target':3})
        self.assertEqual(self.e.stat(s.players[0].board[1],'lore',s),2)

    def test_played_location_reference_with_optional_zero_extra(self):
        self.trigger('Whenever you play a location, you may move this character and up to 1 of your other characters to that location for free.')
        s=self.e.scenario(hands=[['away'],[]],boards=[['hero','other','home'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(s.selection['kind'],'move_group_other')
        s=self.e.step(s,{'kind':'vm_move_skip_other'})
        self.assertEqual(s.players[0].board[0].location,4)
        self.assertIsNone(s.players[0].board[1].location)
        self.assertIsNone(s.selection)

    def test_moved_event_location_is_fixed_when_source_later_moves(self):
        self.trigger('Once during your turn, whenever this character moves to a location, you may move one of your other characters to that location for free. If you do, draw a card.')
        s=self.e.scenario(boards=[['hero','other','home','away'],[]],decks=[['item'],[]],ink=(1,0))
        s=self.e.step(s,{'kind':'move','source':1,'target':3})
        # The immutable trigger reference survives later source movement.
        s.players[0].board[0].location=4
        s=self.resolve(s)
        s=self.e.step(s,{'kind':'vm_move_character','target':2})
        self.assertEqual(s.players[0].board[1].location,3)
        self.assertEqual(s.players[0].hand,['item'])
        self.assertEqual(s.players[0].drawn,1)

    def test_location_activated_move_from_here_restricts_residents_and_gains_lore(self):
        ability=compile_effect({'type':'activated','effect':'Once during your turn, you may move chosen character from here to another location for free. If you do, gain 1 lore.'})
        self.assertIsNotNone(ability)
        self.e.cards['home']['effects']=[ability]
        s=self.e.scenario(boards=[[{'card':'hero','location':3},'other','home','away'],[]])
        action=next(a for a in self.e.legal_actions(s) if a['kind']=='activate' and a['source']==3 and not a.get('skip'))
        s=self.e.step(s,action)
        s=self.resolve(s)
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_move_character','target':1}])
        s=self.e.step(s,{'kind':'vm_move_character','target':1})
        self.assertEqual(self.e.legal_actions(s),[{'kind':'vm_move_location','target':4}])
        s=self.e.step(s,{'kind':'vm_move_location','target':4})
        self.assertEqual((s.players[0].board[0].location,s.players[0].lore),(4,1))

    def test_touch_sky_draws_current_lore_after_free_move(self):
        self.card("Move a character of yours to a location for free. Then, draw cards equal to that location's ◊.")
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero','home'],[]],decks=[['item','song','other'],[]],ink=(2,0))
        self.e.add_timed(s,0,s.players[0].board[1],{'changes':{'lore':1}})
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_move_character','target':1})
        s=self.e.step(s,{'kind':'vm_move_location','target':2})
        self.assertEqual(s.players[0].drawn,3)
        self.assertEqual(s.players[0].hand,['item','song','other'])

    def test_touch_sky_same_location_still_draws_independent_later_effect(self):
        self.card("Move a character of yours to a location for free. Then, draw cards equal to that location's ◊.")
        s=self.e.scenario(hands=[['action'],[]],boards=[[{'card':'hero','location':2},'home'],[]],decks=[['item','song'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_move_character','target':1})
        s=self.e.step(s,{'kind':'vm_move_location','target':2})
        self.assertEqual(s.players[0].drawn,2)
        self.assertFalse(any(r['event']=='moved' for r in s.history))

    def test_game_afoot_zero_character_choice_still_grants_location_resist(self):
        self.card("Move up to 2 of your characters to the same location for free. That location gains Resist +2 until the start of your next turn. (Damage dealt to it is reduced by 2.)")
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero','home'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_move_finish'})
        s=self.e.step(s,{'kind':'vm_move_location','target':2})
        self.assertIsNone(s.players[0].board[0].location)
        self.assertEqual(self.e.keywords(s,s.players[0].board[1])['Resist'],2)
        self.assertFalse(any(r['event']=='moved' for r in s.history))

    def test_game_afoot_moves_two_distinct_characters_without_paying_or_exerting(self):
        self.card('Move up to 2 of your characters to the same location for free. That location gains Resist +2 until the start of your next turn.')
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero','other','home'],[]],ink=(2,0))
        s=self.play(s)
        s=self.e.step(s,{'kind':'vm_move_character','target':2})
        self.assertNotIn({'kind':'vm_move_character','target':2},self.e.legal_actions(s))
        s=self.e.step(s,{'kind':'vm_move_character','target':1})
        s=self.e.step(s,{'kind':'vm_move_location','target':3})
        self.assertEqual([b.location for b in s.players[0].board[:2]],[3,3])
        self.assertTrue(all(b.ready for b in s.players[0].board[:2]))
        self.assertEqual(self.e.keywords(s,s.players[0].board[2])['Resist'],2)

    def test_quest_location_lore_uses_immutable_trigger_reference(self):
        self.trigger("Whenever this character quests while at a location, draw cards equal to that location's ◊.")
        s=self.e.scenario(boards=[[{'card':'hero','location':2,'dry':True},'home','away'],[]],decks=[['item','song','other'],[]])
        self.e.add_timed(s,0,s.players[0].board[2],{'changes':{'lore':1}})
        s=self.e.step(s,{'kind':'quest','source':1})
        s.players[0].board[0].location=3
        s=self.resolve(s)
        self.assertEqual(s.players[0].drawn,2)

    def test_quest_location_lore_uses_departure_lki_after_location_leaves(self):
        self.trigger("Whenever this character quests while at a location, draw cards equal to that location's ◊.")
        s=self.e.scenario(boards=[[{'card':'hero','location':2,'dry':True},'home'],[]],decks=[['item','song','other'],[]])
        s=self.e.step(s,{'kind':'quest','source':1})
        location=s.players[0].board[1]
        self.e.add_timed(s,0,location,{'changes':{'lore':1}})
        self.e._remove(s,0,location,'discard')
        self.assertIsNone(s.players[0].board[0].location)
        self.assertEqual(s.bag[0]['effect']['event_context']['location_lore'],3)
        s=self.resolve(s)
        self.assertEqual(s.players[0].drawn,3)


if __name__=='__main__':
    unittest.main()
