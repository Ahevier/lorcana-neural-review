"""Unit boost_empty_deck (known issue A27, measured as B14): Boost with an empty deck.

Rule 8.4.1: "Boost N ⬡ means 'Once during your turn, you may pay N ⬡ to put the top card of your deck
facedown under this card.' A player can choose to resolve this effect any time they could use an
activated ability." Paying N ⬡ is a cost (6.1.5: "If [A] instructs a player to pay ⬡, [A] is considered
a cost rather than an effect"), payable in full with an empty deck (1.5.3; decision 1,
engine-rs/docs/RULES-DECISIONS.md §1). Once it is paid the ability is activated and resolved (4.4.4)
as far as it can be (1.2.3): with no top card nothing goes under. That effect didn't happen, so Boost
hasn't fully resolved (6.1.1) and its once isn't used up (6.1.13.2: the ability "checks to see if it has
fully resolved previously"): it can be paid again that turn while the ink lasts (RULES-DECISIONS §15).
Python offered it once and then spent the once. Rules references are to references/rules-2026-10.txt.
Real catalog cards, compiled from the current compiler.

Run from the lab root: python3 -B -m unittest rules_tests.test_boost_empty_deck
"""
import unittest

from engine import Engine
from rules_catalog import compile_catalog


class BoostEmptyDeckChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.gaston=cls.by['Gaston - Frightful Bully']
        cls.fred=cls.by['Donald Duck - Fred Honeywell']
        cls.house=cls.by["Scrooge's Counting House - Ebenezer's Office"]
        cls.filler=cls.by['Tod - All Alone']

    def scen(self,board,ink,deck):
        return self.e.scenario(boards=[board,[]],decks=[deck,[self.filler]*8],ink=(ink,0))

    def boosts(self,s):
        if s.pending or s.bag or s.selection:
            return []
        return [a['source'] for a in self.e.legal_actions(s) if a['kind']=='boost']

    def boost(self,s,uid):
        return self.e.step(s,next(a for a in self.e.legal_actions(s) if a['kind']=='boost' and a['source']==uid))

    def settle(self,s):
        for _ in range(60):
            if not (s.pending or s.bag or s.selection):
                return s
            s=self.e.step(s,self.e.legal_actions(s)[0])
        self.fail('did not settle')

    def test_gaston_boost_with_an_empty_deck_is_paid_and_leaves_its_once_unused(self):
        """Gaston - Frightful Bully, Boost 2 ⬡: "Once during your turn, you may pay 2 ⬡ to put the top
        card of your deck facedown under this character." 4 ready ink, empty deck: Boost is offered (its
        cost can be paid: 1.5.3, 6.1.5); after it 2 ink are left and nothing is under him (4.4.4, 1.2.3);
        Boost hasn't fully resolved (6.1.1), so its once isn't used (6.1.13.2) and it is offered again;
        after the second, 0 ink and no third (1.5.3)."""
        s=self.scen([self.gaston],4,[])
        self.assertEqual(self.boosts(s),[1],'8.4.1, 1.5.3: Boost 2 ⬡ can be paid with an empty deck')
        s=self.settle(self.boost(s,1))
        self.assertEqual(s.players[0].ready_ink,2,'2 ⬡ paid')
        self.assertEqual(s.players[0].board[0].under,[],'1.2.3: no top card, nothing under him')
        self.assertEqual(self.boosts(s),[1],'6.1.1, 6.1.13.2: nothing went under, so the once is not used up')
        s=self.settle(self.boost(s,1))
        self.assertEqual(s.players[0].ready_ink,0,'2 ⬡ paid again')
        self.assertEqual(s.players[0].board[0].under,[])
        self.assertEqual(self.boosts(s),[],'1.5.3: no ink for a third')

    def test_fred_honeywell_triggers_on_each_empty_deck_boost_and_puts_nothing_under(self):
        """Donald Duck - Fred Honeywell, SPIRIT OF GIVING: "Whenever you use the Boost ability of a
        character, you may put the top card of your deck under them facedown." Each paid Boost is a use
        of the ability (4.4.4), so SPIRIT OF GIVING triggers on each; with an empty deck it has no top
        card to put under either (1.2.3), and Gaston - Frightful Bully's Boost keeps its once (6.1.1,
        6.1.13.2)."""
        s=self.scen([self.gaston,self.fred],4,[])
        for use,ink_left in ((1,2),(2,0)):
            self.assertEqual(self.boosts(s),[1],f'use {use}: Boost is offered')
            s=self.boost(s,1)
            self.assertEqual([x['card'] for x in s.bag],[self.fred],f'use {use}: SPIRIT OF GIVING triggers')
            s=self.settle(self.e.step(s,next(a for a in self.e.legal_actions(s) if not a.get('skip'))))
            self.assertEqual(s.players[0].ready_ink,ink_left)
            self.assertEqual([b.under for b in s.players[0].board],[[],[]],f'use {use}: nothing to put under him')
            self.assertEqual(s.players[0].deck,[])
        self.assertEqual(self.boosts(s),[],'no ink for a third')

    def test_counting_house_boosts_twice_with_an_empty_deck_and_five_ink(self):
        """Scrooge's Counting House - Ebenezer's Office, a location with Boost 2 ⬡ ("Once during your
        turn, you may pay 2 ⬡ to put the top card of your deck facedown under this location."). 5 ink,
        empty deck: two uses, each paying 2 ⬡ and putting nothing under (8.4.1, 1.2.3, 6.1.1, 6.1.13.2),
        then none with 1 ink left (1.5.3)."""
        s=self.scen([{'card':self.house,'dry':False}],5,[])
        for ink_left in (3,1):
            self.assertEqual(self.boosts(s),[1],f'Boost with {ink_left+2} ink')
            s=self.settle(self.boost(s,1))
            self.assertEqual(s.players[0].ready_ink,ink_left)
            self.assertEqual(s.players[0].board[0].under,[])
        self.assertEqual(self.boosts(s),[],'1 ink can\'t pay Boost 2 ⬡')

    def test_willie_boosted_with_an_empty_deck_still_cant_quest(self):
        """Willie the Giant - Ghost of Christmas Present, Boost 3 ⬡ and THE FOOD OF GENEROSITY: "This
        character can't quest or challenge unless you put a card under him this turn." 6 ink, empty
        deck: he is boosted twice (8.4.1, 6.1.1, 6.1.13.2), but no card was put under him (1.2.3), so
        he still can't quest. Control: with a 1-card deck the Boost puts it under him and he can."""
        willie=self.by['Willie the Giant - Ghost of Christmas Present']
        quests=lambda s:[a['source'] for a in self.e.legal_actions(s) if a['kind']=='quest']
        s=self.scen([willie],6,[])
        self.assertEqual(quests(s),[],'nothing under him yet')
        for ink_left in (3,0):
            self.assertEqual(self.boosts(s),[1],f'Boost with {ink_left+3} ink')
            s=self.settle(self.boost(s,1))
            self.assertEqual(s.players[0].ready_ink,ink_left)
            self.assertEqual(s.players[0].board[0].under,[])
            self.assertEqual(quests(s),[],'THE FOOD OF GENEROSITY: no card was put under him')
        s=self.settle(self.boost(self.scen([willie],3,[self.filler]),1))
        self.assertEqual(len(s.players[0].board[0].under),1)
        self.assertEqual(quests(s),[1],'a card was put under him this turn')

    def test_gaston_boost_that_puts_a_card_under_uses_its_once(self):
        """Control: Gaston - Frightful Bully with a 1-card deck and 4 ink. Boost puts the card under him
        (8.4.1); the ability fully resolved, so its once is used (6.1.13.2) and Boost isn't offered again
        that turn though 2 ink are left; with the deck now empty it still isn't."""
        s=self.scen([self.gaston],4,[self.filler])
        self.assertEqual(self.boosts(s),[1])
        s=self.settle(self.boost(s,1))
        self.assertEqual(s.players[0].ready_ink,2)
        self.assertEqual(s.players[0].deck,[])
        self.assertEqual([u['faceup'] for u in s.players[0].board[0].under],[False],'the top card went under facedown')
        self.assertEqual(self.boosts(s),[],'6.1.13.2: fully resolved, once per turn')


if __name__=='__main__':
    unittest.main()
