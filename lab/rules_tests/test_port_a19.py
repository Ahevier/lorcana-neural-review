"""Unit port-A19 (known issue A19): Woody - Leader of the Toys may take a Toy character card.

Rules references are to references/rules-2026-10.txt. The card text governs (1.2.1: "If the text of a
card contradicts a game rule, the card text supersedes that rule"), in its current version (1.1.5).
LET'S GO HOME reads: "When you play this character, look at the top 4 cards of your deck. You may
reveal a Toy character card or a location card named Andy's Room and put it into your hand. Put the
rest on the bottom of your deck in any order." The two alternatives are "a Toy character card" and "a
location card named Andy's Room": "named Andy's Room" qualifies the noun phrase it follows, the
location card, not the Toy character card. A name test looks only at the card's name line (5.2.6), so
had it applied to both alternatives no Toy character could ever be taken. Real catalog cards, compiled
from the current compiler (rules_catalog.py `card_filter`).
"""
import unittest

from engine import Engine
from rules_catalog import card_filter, compile_catalog


class PortA19Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']

    def acts(self,s):
        return self.e.legal_actions(s)

    def labels(self,cards):
        return [self.e.cards[str(c)]['label'] for c in cards]

    def test_woody_lets_go_home_may_take_a_toy_character_or_a_location_named_andys_room(self):
        """Woody - Leader of the Toys, LET'S GO HOME (1.2.1, 5.2.6): with Buzz Lightyear - Space Ranger
        (a Toy character card), Andy's Room - Home Base, White Agony Plains - Golden Lagoon (another
        location) and Abuelita - Loving Grandmother (not a Toy) on top, the player may take Buzz or
        Andy's Room, or neither; Buzz goes into the hand and the rest to the bottom."""
        e,by=self.e,self.by
        top=[by['Buzz Lightyear - Space Ranger'],by["Andy's Room - Home Base"],by['White Agony Plains - Golden Lagoon'],
             by['Abuelita - Loving Grandmother']]
        s=e.scenario(hands=[[by['Woody - Leader of the Toys']],[]],decks=[top+[self.filler]*2,[self.filler]*6],ink=(4,0))
        s=e.step(s,{'kind':'play','index':0,'exerted':False})
        s=e.step(s,self.acts(s)[0])
        self.assertEqual(self.acts(s),[{'kind':'vm_look_take','index':0},{'kind':'vm_look_take','index':1},{'kind':'vm_look_finish'}],
                         'Buzz (a Toy character card) and Andy\'s Room may be taken; not another location or a non-Toy')
        s=e.step(s,{'kind':'vm_look_take','index':0})
        for _ in range(20):
            if not (s.selection or s.bag or s.pending):
                break
            s=e.step(s,self.acts(s)[0])
        self.assertFalse(s.selection or s.bag or s.pending,'did not settle')
        self.assertEqual(self.labels(s.players[0].hand),['Buzz Lightyear - Space Ranger'])
        deck=self.labels(s.players[0].deck)
        self.assertEqual(sorted(deck[-3:]),sorted(["Andy's Room - Home Base",'White Agony Plains - Golden Lagoon',
                                                   'Abuelita - Loving Grandmother']),'the rest on the bottom')
        # The compiled reveal filter: the name test sits inside the location alternative only.
        self.assertEqual(card_filter("a Toy character card or a location card named Andy's Room"),
                         {'any_of':[{'type':'Character','classification':'Toy'},{'type':'Location','names':["Andy's Room"]}]})


if __name__=='__main__':
    unittest.main()
