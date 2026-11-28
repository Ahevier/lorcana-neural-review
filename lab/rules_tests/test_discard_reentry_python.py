"""Unit discard_reentry_python (known issue D04, part (c), the Python half): a card that left the
discard and came back is a new card, so "that card" / "this card" no longer finds it.

Rules references are to references/rules-2026-10.txt. 7.1.6: a card that enters another zone from
play "becomes a new card. Some abilities and effects may still refer to the card in its new zone" (so
"this card" / "that card" follows a banished character's card into the discard). 6.1.11.1: "If the
card referenced by 'that' has changed zones, the part of the effect checking that zone for 'that'
card fails and resolves with no effect, even if there are other cards whose full name matches the
full name of 'that' card." A card that leaves the discard and comes back has changed zones twice: it
is in the discard again, but it is not the card the reference named.

Python gives each physical card one `instance` for the whole game (engine._physical), so a reference
by instance still found the card after it left the discard and came back. card_identity.CardRef now
also carries the card's discard stay (`stay`, advanced by engine._to_discard on every entry), every
"that card in the discard" reference records the stay it names (events._emit: event_stay,
source_stay, under_stays), and the readers compare both (card_identity.same_stay). Firefly Swarm's
"other cards" count keeps comparing the physical card only (6.1.6; unit action_own_discard_trip).
Real catalog cards from output/core/executable-graph.jsonld (this unit changes no program).
"""
import unittest

import lab
from engine import Engine
from rules_catalog import load_catalog


class DiscardReentryChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(load_catalog(lab.ROOT/'output/core/executable-graph.jsonld'))
        cls.ids={c['label']:cid for cid,c in cls.e.cards.items()}

    def c(self,label):
        return self.ids[label]

    def labels(self,cards):
        return [self.e.cards[c]['label'] for c in cards]

    def act(self,s,pred):
        found=[a for a in self.e.legal_actions(s) if pred(a)]
        self.assertTrue(found,f'no matching action; legal: {self.e.legal_actions(s)}')
        return self.e.step(s,found[0])

    def bag_index(self,s,label):
        return next(i for i,q in enumerate(s.bag) if self.e.cards[q['card']]['label']==label)

    def resolve(self,s,label,accept=True):
        """Resolve the bag item of `label` (accepting its "may"), then its choices with the first option."""
        index=self.bag_index(s,label)
        s=self.act(s,lambda a:a['kind']=='resolve' and a.get('index')==index and bool(a.get('skip'))!=accept)
        for _ in range(20):
            if not s.selection:
                return s
            s=self.e.step(s,self.e.legal_actions(s)[0])
        self.fail('selection did not finish')

    def settle(self,s):
        for _ in range(60):
            if not (s.selection or s.bag or s.pending):
                return s
            s=self.e.step(s,self.e.legal_actions(s)[0])
        self.fail('position did not settle')

    def round_trip(self,s,seat,instance):
        """The card leaves its player's discard (to the hand) and is discarded again: any effect that
        does this makes it a new card in the discard (7.1.6)."""
        p=s.players[seat]
        p.hand.append(p.discard.pop(next(i for i,c in enumerate(p.discard) if c.instance==instance)))
        self.e.discard_hand_cards(s,seat,[len(p.hand)-1])
        return s

    def challenge(self,s,attacker,defender):
        return self.act(s,lambda a:a['kind']=='challenge' and a['source']==attacker and a['target']==defender)

    def test_belle_winter_stockpile_does_nothing_once_that_card_left_the_discard_and_came_back(self):
        """Belle - Snowfield Strategist, WINTER STOCKPILE: "Whenever one of your characters is banished,
        you may put that card from your discard into your inkwell facedown and exerted." With The
        Horned King - Wicked Ruler, ARISE! ("Whenever one of your other characters is banished in a
        challenge, you may return that card to your hand, then choose and discard a card.") resolved
        first, the banished Baloo goes to the hand and is discarded again: the Baloo now in the
        discard is a new card (7.1.6), so WINTER STOCKPILE's "that card" part fails and nothing is
        inked (6.1.11.1). Main inked it. Declining ARISE! leaves the same card there: it is inked."""
        baloo,bagheera=self.c('Baloo - Laid-Back Bear'),self.c('Bagheera - Cautious Explorer')
        s=self.e.scenario(boards=[[self.c('Belle - Snowfield Strategist'),self.c('The Horned King - Wicked Ruler'),
                                   {'card':baloo,'damage':3,'dry':True}],[{'card':bagheera,'ready':False}]],
                          decks=[[baloo]*4,[baloo]*4])
        s=self.challenge(s,3,4)
        self.assertEqual(sorted(self.labels(q['card'] for q in s.bag)),
                         ['Belle - Snowfield Strategist','The Horned King - Wicked Ruler'])
        returned=self.resolve(s,'The Horned King - Wicked Ruler')
        self.assertEqual((self.labels(returned.players[0].discard),returned.players[0].hand),
                         (['Baloo - Laid-Back Bear'],[]),'ARISE! returned Baloo and he was discarded again')
        returned=self.settle(self.resolve(returned,'Belle - Snowfield Strategist'))
        self.assertEqual((self.labels(returned.players[0].discard),len(returned.players[0].inkwell)),
                         (['Baloo - Laid-Back Bear'],0),'a new card in the discard: WINTER STOCKPILE does nothing')
        declined=self.resolve(s,'The Horned King - Wicked Ruler',accept=False)
        declined=self.settle(self.resolve(declined,'Belle - Snowfield Strategist'))
        self.assertEqual((declined.players[0].discard,len(declined.players[0].inkwell)),([],1),
                         'the same card is still there: it is inked')

    def test_merlin_age_of_inconvenience_moves_nothing_once_his_card_left_the_discard_and_came_back(self):
        """Merlin - Envisioning the Future, AGE OF INCONVENIENCE: "When this character is banished,
        put this card from your discard on the bottom of your deck." Banished in a challenge beside
        The Horned King - Wicked Ruler, whose ARISE! resolves first and returns Merlin's card to the
        hand, where it is discarded again: the Merlin in the discard is a new card (7.1.6), so "this
        card" isn't there and nothing moves (6.1.11.1). Main put him on the bottom of the deck. With
        AGE OF INCONVENIENCE first, his card goes to the bottom."""
        merlin,bagheera,baloo=(self.c('Merlin - Envisioning the Future'),self.c('Bagheera - Cautious Explorer'),
                               self.c('Baloo - Laid-Back Bear'))
        s=self.e.scenario(boards=[[self.c('The Horned King - Wicked Ruler'),{'card':merlin,'dry':True}],
                                  [{'card':bagheera,'ready':False}]],decks=[[baloo]*4,[baloo]*4])
        s=self.challenge(s,2,3)
        self.assertEqual(sorted(self.labels(q['card'] for q in s.bag)),
                         ['Merlin - Envisioning the Future','The Horned King - Wicked Ruler'])
        late=self.resolve(s,'The Horned King - Wicked Ruler')
        self.assertEqual(self.labels(late.players[0].discard),['Merlin - Envisioning the Future'],
                         'ARISE! returned Merlin and he was discarded again')
        late=self.settle(self.resolve(late,'Merlin - Envisioning the Future'))
        self.assertEqual((self.labels(late.players[0].discard),self.labels(late.players[0].deck)),
                         (['Merlin - Envisioning the Future'],['Baloo - Laid-Back Bear']*4),
                         'a new card in the discard: nothing moves')
        first=self.settle(self.resolve(s,'Merlin - Envisioning the Future'))
        self.assertEqual((first.players[0].discard,self.labels(first.players[0].deck)[-1]),
                         ([],'Merlin - Envisioning the Future'),'his own card goes to the bottom')

    def test_nibs_look_whos_back_returns_nothing_once_his_card_left_the_discard_and_came_back(self):
        """Nibs - Lost Boy, LOOK WHO'S BACK: "When this character is banished in a challenge, return
        this card to your hand." Banished in a challenge beside The Horned King - Wicked Ruler, whose
        ARISE! resolves first, returns his card to the hand and discards it again: the Nibs in the
        discard is a new card (7.1.6), so "this card" isn't there and nothing returns (6.1.11.1). Main
        returned him. With LOOK WHO'S BACK first, his card goes to the hand."""
        nibs,bagheera,baloo=self.c('Nibs - Lost Boy'),self.c('Bagheera - Cautious Explorer'),self.c('Baloo - Laid-Back Bear')
        s=self.e.scenario(boards=[[self.c('The Horned King - Wicked Ruler'),{'card':nibs,'dry':True}],
                                  [{'card':bagheera,'ready':False}]],decks=[[baloo]*4,[baloo]*4])
        s=self.challenge(s,2,3)
        self.assertEqual(sorted(self.labels(q['card'] for q in s.bag)),['Nibs - Lost Boy','The Horned King - Wicked Ruler'])
        late=self.resolve(s,'The Horned King - Wicked Ruler')
        self.assertEqual((self.labels(late.players[0].discard),late.players[0].hand),(['Nibs - Lost Boy'],[]),
                         'ARISE! returned Nibs and he was discarded again')
        late=self.settle(self.resolve(late,'Nibs - Lost Boy'))
        self.assertEqual((self.labels(late.players[0].discard),late.players[0].hand),(['Nibs - Lost Boy'],[]),
                         'a new card in the discard: LOOK WHO\'S BACK returns nothing')
        first=self.resolve(s,'Nibs - Lost Boy')
        self.assertEqual((first.players[0].discard,self.labels(first.players[0].hand)),([],['Nibs - Lost Boy']),
                         'his own card goes to the hand')

    def test_mother_gothel_mummys_back_does_not_offer_her_once_she_left_the_discard_and_came_back(self):
        """Mother Gothel - Evil as Ever, MUMMY'S BACK: "During your turn, when you discard this card,
        you may play this character from your discard. (You pay all costs.)" She is discarded, then
        leaves the discard and is discarded again before the first MUMMY'S BACK resolves: the Gothel in
        the discard is a new card (7.1.6), so the first one can't play her (6.1.11.1); main offered
        her. The second MUMMY'S BACK, triggered by her second discard, names the new card and plays her."""
        gothel,baloo=self.c('Mother Gothel - Evil as Ever'),self.c('Baloo - Laid-Back Bear')
        s=self.e.scenario(hands=[[gothel],[]],decks=[[baloo]*4,[baloo]*4],ink=(4,0))
        self.e.discard_hand_cards(s,0,[0])
        self.assertEqual(self.labels(q['card'] for q in s.bag),['Mother Gothel - Evil as Ever'])
        s=self.round_trip(s,0,s.players[0].discard[0].instance)
        self.assertEqual(self.labels(q['card'] for q in s.bag),['Mother Gothel - Evil as Ever']*2,
                         'her second discard triggers MUMMY\'S BACK again')
        s=self.act(s,lambda a:a['kind']=='resolve' and a.get('index')==0 and not a.get('skip'))
        self.assertFalse(s.selection and [a for a in self.e.legal_actions(s) if a['kind']=='vm_playrule'],
                         'the first MUMMY\'S BACK names the card that left: she is not offered')
        self.assertEqual((self.labels(s.players[0].discard),len(s.bag)),(['Mother Gothel - Evil as Ever'],1))
        s=self.act(s,lambda a:a['kind']=='resolve' and a.get('index')==0 and not a.get('skip'))
        s=self.act(s,lambda a:a['kind']=='vm_playrule' and a.get('method')=='paid')
        s=self.settle(s)
        self.assertEqual((s.players[0].discard,self.labels(b.card for b in s.players[0].board)),
                         ([],['Mother Gothel - Evil as Ever']),'the second one plays the new card')

    def test_jukebox_counts_a_song_that_left_the_discard_and_came_back_as_another_card(self):
        """Jukebox, ON REPEAT: "Once during your turn, whenever you play a song, if it has the same name
        as another card in your discard, you may ready chosen character." One Jump Ahead is played and
        put into the discard, where "it" still finds it (7.1.6: an effect may still refer to the card
        in its new zone), so it isn't "another card" and nothing readies. If that card leaves the
        discard and comes back before ON REPEAT resolves, the card there is a new card, not "it"
        (7.1.6, 6.1.11.1), so it is another card with the same name: the chosen character readies.
        Main read the physical card and readied nobody."""
        oja,baloo=self.c('One Jump Ahead'),self.c('Baloo - Laid-Back Bear')
        for round_trip in (False,True):
            with self.subTest(round_trip=round_trip):
                s=self.e.scenario(hands=[[oja],[]],boards=[[self.c('Jukebox'),{'card':baloo,'ready':False}],[]],
                                  decks=[[baloo]*4,[baloo]*4],ink=(2,0))
                s=self.act(s,lambda a:a['kind']=='play' and a.get('method','paid')=='paid')
                s=self.act(s,lambda a:a['kind']=='resolve_action')
                self.assertEqual((self.labels(s.players[0].discard),self.labels(q['card'] for q in s.bag)),
                                 (['One Jump Ahead'],['Jukebox']))
                if round_trip:
                    s=self.round_trip(s,0,s.players[0].discard[0].instance)
                s=self.settle(self.resolve(s,'Jukebox'))
                self.assertEqual(s.players[0].board[1].ready,round_trip,
                                 'readied only when the card in the discard is a new card')

    def test_firefly_swarms_own_earlier_trip_is_not_another_card(self):
        """Control (passes before and after this unit). Firefly Swarm: "Choose one: • Banish chosen
        character with 2 ¤ or less. • If 2 or more other cards were put into your discard this turn,
        banish chosen character." Cast, returned to the hand by Buzz Lightyear - Jungle Ranger's TAKE
        CHARGE ("When you play this character, you may return an action card with cost 7 or less from
        your discard to your hand."), then one Fire the Cannons! put into the discard and the Swarm
        cast again: its own earlier trip is the card the effect originates from, not an "other" card
        (6.1.6), so mode 2 banishes nobody. A second Fire the Cannons! makes 2 other cards: it does.
        The Swarm's return to the discard between its casts is a new stay, but "other" is about the
        physical card the effect originates from, which stays the same card (6.1.6)."""
        fs,buzz,ftc=self.c('Firefly Swarm'),self.c('Buzz Lightyear - Jungle Ranger'),self.c('Fire the Cannons!')
        geese,bagheera=self.c('Abigail & Amelia - Gossiping Geese'),self.c('Bagheera - Cautious Explorer')

        def play(s,card):
            hand=s.players[0].hand
            return self.act(s,lambda a:a['kind']=='play' and hand[a['index']]==card)

        def cast(s,mode):
            s=self.act(play(s,fs),lambda a:a['kind']=='resolve_action')
            modes=[a for a in self.e.legal_actions(s) if a['kind']=='vm_branch' and a['index']==mode]
            # A mode whose condition is false may not be offered at all (unit choose_one_modes_residue).
            return (self.e.step(s,modes[0]),True) if modes else (s,False)

        for cannons in (1,2):
            with self.subTest(other_cards=cannons):
                s=self.e.scenario(hands=[[fs,buzz]+[ftc]*cannons,[]],boards=[[],[geese,bagheera]],
                                  decks=[[geese]*6,[geese]*6],ink=(16,0))
                s=self.settle(cast(s,0)[0])
                self.assertEqual(self.labels(s.players[0].discard),['Firefly Swarm'])
                s=self.settle(play(s,buzz))
                self.assertIn(fs,s.players[0].hand,'TAKE CHARGE returned the Swarm')
                for _ in range(cannons):
                    s=self.settle(play(s,ftc))
                target=next(b.uid for b in s.players[1].board if b.card==bagheera)
                s,offered=cast(s,1)
                targets=[a for a in self.e.legal_actions(s) if a['kind']=='vm_target' and a['target']==target] if offered else []
                if cannons==1:
                    self.assertEqual(targets,[],'1 other card: mode 2 banishes nobody')
                    self.assertEqual(self.labels(b.card for b in self.settle(s).players[1].board),
                                     ['Bagheera - Cautious Explorer'])
                else:
                    self.assertTrue(targets,'2 other cards: mode 2 banishes the chosen character')
                    s=self.settle(self.e.step(s,targets[0]))
                    self.assertEqual(s.players[1].board,[],'2 other cards: the chosen character is banished')

    def test_mickey_a_giving_heart_moves_only_the_cards_still_in_the_stay_they_entered(self):
        """Mickey Mouse - Bob Cratchit, A GIVING HEART: "When this character is banished in a
        challenge, you may put all cards that were under him under another chosen character or
        location of yours facedown." One of the two cards that were under him leaves the discard and
        comes back before the ability resolves: it is a new card (7.1.6), no longer one of the cards
        that were under him (6.1.11.1), so only the other one moves. Main moved both."""
        mickey,bagheera=self.c('Mickey Mouse - Bob Cratchit'),self.c('Bagheera - Cautious Explorer')
        boo,sulley,baloo=self.c('Boo - Human Child'),self.c('Sulley - Protective Monster'),self.c('Baloo - Laid-Back Bear')
        s=self.e.scenario(boards=[[baloo,{'card':mickey,'dry':True,'under':[{'card':boo,'faceup':False},
                                                                          {'card':sulley,'faceup':False}]}],
                                  [{'card':bagheera,'ready':False}]],decks=[[baloo]*4,[baloo]*4])
        s=self.challenge(s,2,3)
        self.assertEqual(self.labels(q['card'] for q in s.bag),['Mickey Mouse - Bob Cratchit'])
        boo_card=next(c for c in s.players[0].discard if c==boo)
        s=self.round_trip(s,0,boo_card.instance)
        s=self.settle(self.resolve(s,'Mickey Mouse - Bob Cratchit'))
        self.assertEqual(self.labels(u['card'] for u in s.players[0].board[0].under),['Sulley - Protective Monster'])
        self.assertEqual(sorted(self.labels(s.players[0].discard)),
                         ['Boo - Human Child','Mickey Mouse - Bob Cratchit'],'the new Boo stays in the discard')

    def test_sulley_and_boo_the_power_of_friendship_does_not_offer_a_card_that_came_back(self):
        """Sulley & Boo - Scare Buddies, THE POWER OF FRIENDSHIP: "When this character is banished, if
        any of the cards that were under them are character cards, you may play those characters
        from your discard for free." The Boo that was under them leaves the discard and comes back
        before the ability resolves: it is a new card (7.1.6), not one of "those characters"
        (6.1.11.1), so only the Sulley is offered and played. Main offered both."""
        buddies,bagheera=self.c('Sulley & Boo - Scare Buddies'),self.c('Bagheera - Cautious Explorer')
        boo,sulley,baloo=self.c('Boo - Human Child'),self.c('Sulley - Protective Monster'),self.c('Baloo - Laid-Back Bear')
        s=self.e.scenario(boards=[[{'card':buddies,'dry':True,'damage':4,'under':[{'card':boo,'faceup':True},
                                                                               {'card':sulley,'faceup':True}]}],
                                  [{'card':bagheera,'ready':False}]],decks=[[baloo]*4,[baloo]*4])
        s=self.challenge(s,1,2)
        self.assertEqual(self.labels(q['card'] for q in s.bag),['Sulley & Boo - Scare Buddies'])
        boo_card=next(c for c in s.players[0].discard if c==boo)
        s=self.round_trip(s,0,boo_card.instance)
        s=self.act(s,lambda a:a['kind']=='resolve' and not a.get('skip'))
        offered=sorted({self.e.cards[s.players[0].discard[a['index']]]['label'] for a in self.e.legal_actions(s)
                        if a['kind']=='vm_playrule' and 'index' in a})
        self.assertEqual(offered,['Sulley - Protective Monster'],'only the card still in the stay it entered')


if __name__=='__main__':
    unittest.main()
