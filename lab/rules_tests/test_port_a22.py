"""Unit port-A22 (known issue A22): "If a character was banished this turn": a banished item or
location doesn't count.

Rules references are to references/rules-2026-10.txt. The card text governs (1.2.1: "If the text of a
card contradicts a game rule, the card text supersedes that rule"), and both cards' current text (1.1.5)
asks whether "a character" was banished this turn. An item or a location is not a character (5.3.1,
5.5.1, 5.6.1; the glossary's "banish/banished" names the three kinds of permanent separately), so
banishing one doesn't satisfy the condition. "A character" is unrestricted: either player's counts.
Real catalog cards, compiled from the current compiler.
"""
import unittest

from engine import Engine
from rules_catalog import compile_catalog


class PortA22Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']
        cls.raven=cls.by['Diablo - Watchful Raven']
        cls.gothel=cls.by['Mother Gothel - Underhanded Schemer']
        cls.march=cls.by['Marching Off to Battle']

    def acts(self,s):
        return self.e.legal_actions(s)

    def settle(self,s,prefer=None):
        for _ in range(60):
            acts=self.acts(s)
            if not (s.selection or s.bag or s.pending or any(a['kind']=='resolve_action' for a in acts)):
                return s
            s=self.e.step(s,(prefer(acts) if prefer else None) or acts[0])
        self.fail('did not settle')

    def deck(self):
        return [[self.filler]*6,[self.filler]*6]

    def march_draws(self,s):
        """Cast Marching Off to Battle (the only card in hand) and return how many cards it drew."""
        self.assertEqual([self.e.cards[c]['label'] for c in s.players[0].hand],['Marching Off to Battle'])
        s=self.settle(self.e.step(s,{'kind':'play','index':0,'exerted':False}))
        return len(s.players[0].hand)

    def test_a_banished_item_or_location_is_not_a_banished_character(self):
        """Mother Gothel - Underhanded Schemer, SOMEBODY'S GOT TO USE IT: "If a character was banished
        this turn, this character gets +2 ¤." Marching Off to Battle: "If a character was banished
        this turn, draw 2 cards." Rule 1.2.1 (the text asks about a character); 5.5.1 and 5.6.1 (an
        item or a location is not one). Judy Hopps - Optimistic Officer banishing the Jukebox, or a
        challenge banishing The Great Illuminary - Abandoned Laboratory, gives neither card anything;
        a banished character, here an opponent's, gives both."""
        e,by=self.e,self.by
        # An item: Judy Hopps - Optimistic Officer, DON'T CALL ME CUTE ("you may banish chosen item").
        s=e.scenario(hands=[[by['Judy Hopps - Optimistic Officer'],self.march],[]],
                     boards=[[self.gothel],[by['Jukebox']]],decks=self.deck(),ink=(7,0))
        s=e.step(s,{'kind':'play','index':0,'exerted':False})
        s=self.settle(s,lambda acts:next((a for a in acts if a.get('accept') is True or a.get('target')==2),None))
        self.assertFalse(s.players[1].board,'Judy banished the Jukebox')
        self.assertEqual(e.stat(s.players[0].board[0],'strength',s),2,'an item was banished, not a character')
        self.assertEqual(self.march_draws(s),0,'Marching Off to Battle draws nothing')
        # A location: the Raven's 3 ¤ banish The Great Illuminary - Abandoned Laboratory (3 ⛉) in a challenge.
        s=e.scenario(hands=[[self.march],[]],
                     boards=[[self.gothel,self.raven],[by['The Great Illuminary - Abandoned Laboratory']]],
                     decks=self.deck(),ink=(4,0))
        s=self.settle(e.step(s,{'kind':'challenge','source':2,'target':3}))
        self.assertFalse(s.players[1].board,'the location was banished')
        self.assertEqual(e.stat(s.players[0].board[0],'strength',s),2,'a location was banished, not a character')
        self.assertEqual(self.march_draws(s),0,'Marching Off to Battle draws nothing')
        # A character: the Raven banishes an exerted opposing Mother Gothel - Underhanded Schemer (1 ⛉).
        s=e.scenario(hands=[[self.march],[]],boards=[[self.gothel,self.raven],[{'card':self.gothel,'ready':False}]],
                     decks=self.deck(),ink=(4,0))
        s=self.settle(e.step(s,{'kind':'challenge','source':2,'target':3}))
        self.assertFalse(s.players[1].board,'the opposing character was banished')
        self.assertEqual(e.stat(s.players[0].board[0],'strength',s),4,'a character was banished: +2 ¤')
        self.assertEqual(self.march_draws(s),2,'a character was banished: draw 2 cards')


if __name__=='__main__':
    unittest.main()
