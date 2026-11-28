"""Expected simultaneous outcomes from official 1.9.4 and 6.7.2."""
import unittest
import test_resolution
from rules_catalog import compile_effect
from rules_catalog import effect


class BatchRuleChecks(unittest.TestCase):
    def setUp(self):
        test_resolution.ResolutionChecks.setUp(self)

    def resolve(self,s):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip')))

    def test_6_7_all_banish_observers_see_other_simultaneous_departures(self):
        watcher=compile_effect({'type':'triggered','effect':'Whenever one of your other characters is banished, gain 1 lore.'})
        self.e.cards['hero']['effects']=[watcher]
        self.e.cards['other']['effects']=[watcher]
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Banish all characters.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[['hero','other'],[]],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual(len(s.bag),2)
        while s.bag:
            s=self.resolve(s)
        self.assertEqual(s.players[0].lore,2)

    def test_1_9_4_all_damage_uses_pre_damage_conditions(self):
        self.e.cards['other']['statics']=[compile_effect({'type':'static','effect':'While you have a damaged character in play, this character gains Resist +1.'})]
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Deal 1 damage to each opposing character.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[],['other','other']],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual([b.damage for b in s.players[1].board],[1,1])

    def test_8_8_put_counters_ignores_resist_and_unchosen_ward(self):
        self.e.cards['other']['keywords']={'Ward':1,'Resist':5}
        self.e.cards['action']['effects']=[compile_effect({'type':'action','effect':'Put 2 damage counters on each opposing character.'})]
        s=self.e.scenario(hands=[['action'],[]],boards=[[],['other','other']],ink=(2,0))
        s=self.e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.resolve(s)
        self.assertEqual([b.damage for b in s.players[1].board],[2,2])

    def evasive_until_giver_leaves(self,s,target,giver,**extra):
        self.e.add_timed(s,0,target,{'duration':'while_source','source_uid':giver.uid,
            'source_instance':giver.card.instance,'keywords':{'Evasive':1},**extra})

    def test_simultaneous_banish_keeps_keyword_and_dying_observer_until_all_events(self):
        self.e.cards['item']['effects']=[compile_effect({'type':'triggered','effect':'Whenever one of your characters with Evasive is banished, gain 1 lore.'})]
        s=self.e.scenario(boards=[['item','hero'],[]])
        giver,target=s.players[0].board
        self.evasive_until_giver_leaves(s,target,giver)
        self.e.remove_batch(s,[(0,giver),(0,target)],'discard')
        self.assertEqual(len(s.bag),1)
        self.assertEqual(s.players[0].board,[])
        self.assertFalse(any(row.get('expires_phase')=='source' for row in s.timed))
        s=self.resolve(s)
        self.assertEqual(s.players[0].lore,1)

    def test_simultaneous_return_captures_keyword_filter_and_predeparture_source_value(self):
        watcher=effect('event',[{'op':'lore','amount':1}])
        watcher['listen']={'events':['leaves'],'side':'own','subject_keyword':'Evasive','filter':{'type':'Character'}}
        self.e.cards['other']['effects']=[watcher]
        self.e.cards['other']['statics']=[compile_effect({'type':'static','effect':'Your characters with Evasive get +3 ¤.'})]
        self.e.cards['hero']['effects']=[effect('leaves',[{'op':'lore','amount':{'kind':'source_stat','stat':'strength'}}])]
        s=self.e.scenario(boards=[['item','hero','other'],[]])
        giver,target,watcher=s.players[0].board
        self.evasive_until_giver_leaves(s,target,giver)
        self.assertEqual(self.e.stat(target,'strength',s),5)
        self.e.remove_batch(s,[(0,giver),(0,target)],'hand')
        self.assertEqual(len(s.bag),2)
        target_program=next(row['effect'] for row in s.bag if row['source']==target.uid)
        self.assertEqual(target_program['event_context']['source_strength'],5)
        while s.bag:
            s=self.resolve(s)
        self.assertEqual(s.players[0].lore,6)
        self.assertEqual([card.card for card in s.players[0].board],['other'])

    def test_simultaneous_departures_keep_applied_observer_and_existing_bag_lki(self):
        observer=effect('event',[{'op':'lore','amount':1}])
        observer['listen']={'events':['banished'],'side':'own','subject_keyword':'Evasive','filter':{'type':'Character'}}
        self.e.cards['other']['statics']=[compile_effect({'type':'static','effect':'Your characters with Evasive get +3 ¤.'})]
        self.e.cards['hero']['effects']=[effect('quests',[{'op':'lore','amount':{'kind':'source_stat','stat':'strength'}}])]
        s=self.e.scenario(boards=[['item','hero','other'],[]])
        giver,target,receiver=s.players[0].board
        self.evasive_until_giver_leaves(s,target,giver)
        self.e.add_timed(s,0,receiver,{'duration':'while_source','source_uid':giver.uid,
            'source_instance':giver.card.instance,'effects':[observer]})
        self.e._queue(s,0,target,'quests')
        self.e.remove_batch(s,[(0,giver),(0,receiver),(0,target)],'discard')
        self.assertEqual(len(s.bag),2)
        original=next(row['effect'] for row in s.bag if row['source']==target.uid)
        self.assertEqual(original['event_context']['source_strength'],5)
        while s.bag:
            s=self.resolve(s)
        self.assertEqual(s.players[0].lore,6)
        self.assertFalse(s.timed)



class EveryMatchChecks(unittest.TestCase):
    """B3 (rules 6.1.3, 8.15.2): "exert all …" affects every match and chooses nothing."""

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def test_exert_all_offers_no_target(self):
        e=self.e
        s=e.scenario(hands=[[self.by["Mor'du - Savage Cursed Prince"]],[]],boards=[[self.filler,self.filler],[]],
                     decks=[[self.filler]*5,[self.filler]*5],ink=(9,0))
        s=e.step(s,next(a for a in e.legal_actions(s) if a['kind']=='play'))
        self.assertEqual([a for a in e.legal_actions(s)],[{'kind':'resolve','index':0,'target':None}],
                         'one way to resolve, with no target')
        s=e.step(s,e.legal_actions(s)[0])
        self.assertEqual([b.ready for b in s.players[0].board],[False,False,True])
        self.assertEqual([row for row in s.history if row['event']=='chosen'],[])

    def test_exert_all_opposing_includes_ward_without_a_choice(self):
        e=self.e
        kaa=self.by['Kaa - Suspicious Serpent']
        s=e.scenario(hands=[[self.by['Demona - Scourge of the Wyvern Clan']],[]],boards=[[],[self.filler,kaa]],
                     decks=[[self.filler]*5,[self.filler]*5],ink=(9,0))
        s=e.step(s,next(a for a in e.legal_actions(s) if a['kind']=='play'))
        self.assertEqual(e.legal_actions(s),[{'kind':'resolve','index':0,'target':None}])
        s=e.step(s,e.legal_actions(s)[0])
        self.assertEqual([b.ready for b in s.players[1].board],[False,False],'Ward still exerted (8.15.2)')
        self.assertEqual([row for row in s.history if row['event']=='chosen'],[])


class ChallengeRuleChecks(unittest.TestCase):
    """B14 review: who is banished in a challenge (4.6.2, 4.6.7, 4.6.9 Example B) and the amount of
    damage a combatant deals (1.9.4.3, 4.6.6.2, 8.8.1). Real catalog cards."""

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def settle(self,s,choose=()):
        e=self.e
        while s.selection or s.bag or s.pending:
            acts=e.legal_actions(s)
            pick=next((a for a in acts if a.get('kind')=='vm_damage_choose' and a['target'] in choose),None)
            if pick:
                choose=tuple(t for t in choose if t!=pick['target'])
            s=e.step(s,pick or next(a for a in acts if not a.get('skip') and a.get('accept') is not False))
        return s

    def test_4_6_9_combatant_banished_by_an_effect_is_banished_in_the_challenge(self):
        """4.6.9 Example B with Core cards: Kuzco - Temperamental Emperor's NO TOUCHY ("When this
        character is challenged and banished, you may banish the challenging character") banishes
        Robin Hood - Champion of Sherwood while the challenge's bag resolves. He is still in the
        challenge, so THE GOOD OF OTHERS ("When this character is banished in a challenge, you may
        draw a card") triggers. Before, only the first check's challenge-damage banishes counted."""
        e=self.e
        s=e.scenario(boards=[[self.by['Robin Hood - Champion of Sherwood']],
                             [{'card':self.by['Kuzco - Temperamental Emperor'],'ready':False,'damage':1}]],
                     decks=[[self.filler]*5,[self.filler]*5])
        s=self.settle(e.step(s,{'kind':'challenge','source':1,'target':2}))
        self.assertEqual([len(p.board) for p in s.players],[0,0])
        self.assertEqual(s.players[0].lore,2,'SKILLED COMBATANT: Robin banished Kuzco in the challenge')
        self.assertEqual(len(s.players[0].hand),1,'THE GOOD OF OTHERS drew a card')

    def test_4_6_7_combatant_banished_at_a_later_check_is_banished_in_the_challenge(self):
        """Robin Hood - Champion of Sherwood (4 damage) challenges Pete - Created by the Vine. Pete is
        banished; The Vine - Towering Stalk's HOSTILE SWARM deals 1 damage to each opposing character,
        and Robin is banished at the next game state check, before the challenge's bag is empty (4.6.7):
        banished in a challenge, though not by Pete (1.8.1.4)."""
        e=self.e
        s=e.scenario(boards=[[{'card':self.by['Robin Hood - Champion of Sherwood'],'damage':4,'dry':True}],
                             [self.by['The Vine - Towering Stalk'],{'card':self.by['Pete - Created by the Vine'],'ready':False}]],
                     decks=[[self.filler]*5,[self.filler]*5])
        s=self.settle(e.step(s,{'kind':'challenge','source':1,'target':3}))
        self.assertEqual(len(s.players[0].board),0,'HOSTILE SWARM banished him')
        self.assertEqual(len(s.players[0].hand),1,'THE GOOD OF OTHERS drew a card')
        self.assertEqual([r['player'] for r in s.history if r['event']=='banish_in_challenge'],[0],
                         'only Robin banished someone by challenge damage')

    def test_mulan_deals_the_amount_she_dealt_after_resist(self):
        """Mulan - Elite Archer (2 ¤), TRIPLE SHOT: "deal the same amount of damage to up to 2 other
        chosen characters". Into Eeyore - Overstuffed Donkey (Resist +1) she deals 1: the amount dealt
        is the total after Resist (1.9.4.3, 4.6.6.2, 8.8.1). Maudie - Exasperated Nursemaid (Resist +1)
        then takes 0, Cetus - Mighty Serpent 1. It used to be her ¤ before Resist (2)."""
        e=self.e
        s=e.scenario(boards=[[self.by['Mulan - Elite Archer'],self.filler],
                             [{'card':self.by['Eeyore - Overstuffed Donkey'],'ready':False},
                              self.by['Maudie - Exasperated Nursemaid'],self.by['Cetus - Mighty Serpent']]],
                     decks=[[self.filler]*5,[self.filler]*5])
        s=self.settle(e.step(s,{'kind':'challenge','source':1,'target':3}),choose=(4,5))
        self.assertEqual([b.damage for b in s.players[1].board],[1,0,1])
        dealt=[r for r in s.history if r['event']=='damage_dealt']
        self.assertEqual([(r['uid'],r['amount']) for r in dealt],[(3,1),(1,4),(4,0),(5,1)],
                         'Eeyore deals his 4 to Mulan; Maudie is still dealt damage reduced to 0 (1.9.5)')

    def test_4_6_9_example_c_nothing_is_dealt_to_a_character_that_takes_no_damage(self):
        """4.6.9 Example C: a character that "takes no damage from the challenge" "won't be dealt any
        damage". Beast - Snowfield Troublemaker at Remote Inklands - Desert Ruins (DYNAMIC MANEUVER:
        "Whenever this character challenges, if he's at a location, he takes no damage from the
        challenge") challenges Abigail Callaghan - Seasoned Test Pilot; with Pushing Boundaries ("Chosen
        character of yours takes no damage while challenging this turn") a Beast at no location does
        too. Nothing is dealt to him: no "damage_dealt" for him, and a damage barrier on him ("the next
        time they would be dealt damage they take no damage instead") is still there afterwards, so
        Fire the Cannons! doesn't banish him. Python used to deal him Abigail's 7 and place no counters,
        which noted "damage_dealt" and used up the barrier (RULES-CHECK B14). The Rust twin is
        b14_nothing_is_dealt_to_a_character_that_takes_no_damage in lockstep_fixes.rs."""
        e,by=self.e,self.by
        beast,foe=by['Beast - Snowfield Troublemaker'],by['Abigail Callaghan - Seasoned Test Pilot']
        cannons,boundaries=by['Fire the Cannons!'],by['Pushing Boundaries']
        for pushing in (False,True):
            for barrier in (False,True):
                mine=[{'card':beast,'dry':True}] if pushing else [{'card':by['Remote Inklands - Desert Ruins'],'dry':True},
                                                                  {'card':beast,'dry':True,'location':1}]
                s=e.scenario(hands=[[boundaries,cannons] if pushing else [cannons],[]],
                             boards=[mine,[{'card':foe,'ready':False,'dry':True}]],
                             decks=[[self.filler]*5,[self.filler]*5],ink=(9,0))
                b,f=s.players[0].board[-1].uid,s.players[1].board[0].uid
                if pushing:
                    s=self.settle(e.step(s,{'kind':'play','index':0,'exerted':False}))
                if barrier:
                    s.timed.append({'target':b,'owner':0,'changes':{},'keywords':{},'restrictions':{},'permissions':{},
                                    'damage_replacement':'next_dealt_prevention','replacement_id':s.next_group,
                                    'expires_phase':'start','expires_turn':s.turn+2})
                    s.next_group+=1
                s=self.settle(e.step(s,{'kind':'challenge','source':b,'target':f}))
                dealt=[r['uid'] for r in s.history if r['event']=='damage_dealt']
                self.assertIn(f,dealt,'Beast deals his damage to Abigail')
                self.assertNotIn(b,dealt,'nothing is dealt to Beast')
                self.assertEqual(next(x for x in s.players[0].board if x.uid==b).damage,0)
                if not barrier:
                    continue
                s=e.step(s,{'kind':'play','index':0,'exerted':False})
                s=e.step(s,next(a for a in e.legal_actions(s) if a.get('target')==b))
                s=self.settle(s)
                self.assertTrue(any(x.uid==b for x in s.players[0].board),'the barrier replaced Fire the Cannons!')


class ChallengeBanishChecks(unittest.TestCase):
    """Rule 4.6.2 and the glossary ("challenging/challenged character"): the two characters in a
    challenge are "in a challenge" for the duration of the challenge. Rule 4.6.9, example B
    (Marshmallow - Persistent Guardian, banished by Cheshire Cat - Not All There's ability, still
    returns to hand): one banished while the challenge goes on is banished in a challenge, whatever
    banished it. Rule 1.8.1.4 makes the other character its killer only for challenge damage.
    Rules 5.1.1.7, 8.10.7 and 6.5.4 for a banishment replaced by the inkwell. The Rust twins are in
    engine-rs/crates/engine/tests/lockstep_fixes.rs."""

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e,_=engine_and_cards()
        cls.by={c['label']:cid for cid,c in cls.e.cards.items()}
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def challenge(self,boards,attacker,defender):
        """Player 0's board[attacker] challenges player 1's board[defender]; every "may" is taken."""
        e=self.e
        s=e.scenario(boards=boards,decks=[[self.filler]*5,[self.filler]*5])
        s=e.step(s,{'kind':'challenge','source':s.players[0].board[attacker].uid,'target':s.players[1].board[defender].uid})
        for _ in range(64):
            if s.winner is not None or not (s.bag or s.selection or s.challenge or s.pending):
                return s
            acts=e.legal_actions(s)
            s=e.step(s,next((a for a in acts if not a.get('skip') and a.get('kind')!='decline'),acts[0]))
        self.fail('did not settle')

    def test_4_6_9_a_combatant_banished_at_a_later_check_is_banished_in_a_challenge(self):
        # Robin Hood - Champion of Sherwood (3/6, 2 damage) banishes Bellwether - Master
        # Manipulator (SKILLED COMBATANT: +2 lore) and lives with 5 damage; VENDETTA ("put 1 damage
        # counter on each opposing character") banishes him at the next check, in the challenge:
        # THE GOOD OF OTHERS ("When this character is banished in a challenge, you may draw a card").
        by=self.by
        s=self.challenge([[{'card':by['Robin Hood - Champion of Sherwood'],'dry':True,'damage':2}],
                          [{'card':by['Bellwether - Master Manipulator'],'ready':False,'dry':True}]],0,0)
        self.assertEqual((s.players[0].board,s.players[1].board),([],[]))
        self.assertEqual(s.players[0].lore,2)
        self.assertEqual(len(s.players[0].hand),1,'THE GOOD OF OTHERS drew')

    def test_4_6_9_a_challenger_banished_by_an_ability_is_banished_in_a_challenge(self):
        # Archimedes - Messenger Owl challenges Lester the Possum - Park Mascot (Emerald) with Goofy -
        # Emerald Champion in play: EVEN THE SCORE banishes Archimedes while the challenge goes on,
        # so THE INDIGNITY! ("When this character is banished in a challenge, get 1 ink drop").
        by=self.by
        s=self.challenge([[{'card':by['Archimedes - Messenger Owl'],'dry':True}],
                          [{'card':by['Goofy - Emerald Champion'],'dry':True},
                           {'card':by['Lester the Possum - Park Mascot'],'ready':False,'dry':True}]],0,1)
        self.assertEqual(s.players[0].board,[])
        self.assertEqual(len(s.players[1].board),1,'only Goofy is left')
        self.assertEqual(s.players[0].ink_drops,1)

    def test_5_1_1_7_a_duo_replaced_into_the_inkwell_takes_its_stack(self):
        # Mickey Mouse & Minnie Mouse - Adventuring Duo, two cards under it, challenges Abigail
        # Callaghan (7/6): THINKING OF YOU puts all three cards into the inkwell, exerted, and each is a
        # card put into the inkwell for Scrooge McDuck - Miserly Ebenezer's BAH, HUMBUG ("chosen
        # character gets -1 strength this turn").
        e,by=self.e,self.by
        under=[{'card':self.filler,'faceup':True},{'card':self.filler,'faceup':True}]
        s=self.challenge([[{'card':by['Scrooge McDuck - Miserly Ebenezer'],'dry':True},
                           {'card':by['Mickey Mouse & Minnie Mouse - Adventuring Duo'],'dry':True,'under':under}],
                          [{'card':by['Abigail Callaghan - Seasoned Test Pilot'],'ready':False,'dry':True}]],1,0)
        p=s.players[0]
        self.assertEqual(len(p.board),1,'the Duo left play')
        self.assertEqual((len(p.inkwell),p.ready_ink,p.discard),(3,0,[]))
        board=[b for q in s.players for b in q.board]
        self.assertEqual(sum(e.stat(b,'strength',s) for b in board),3+7-3,'BAH, HUMBUG once per card')

if __name__=='__main__':
    unittest.main()
