"""Unit port-A01 (known issue A01): Andy's Room - Home Base, ANDY'S FAVORITE, "While you have only 1
character here, they get +2 ⛉ and +1 ◊." "They" is the one character at the location, not the
location.

Rules references are to references/rules-2026-10.txt. The card's current text governs (1.1.5, 1.2.1).
- 6.1.13.5: a "while" ability applies only while its condition is true, and "while here" appears on
  locations. Its Example B, Pride Lands - Pride Rock's "Characters get +2 ⛉ while here": "If a
  character is at this location, they get the +2 ⛉." A character that leaves loses it at once.
- 3.2.2.2: at the Set step the active player gains lore from their locations' ◊, here the printed 1.

The compiler (rules_catalog.py `_compile_native`, the "(?:While|If) (.+?), (.+)" static) compiles the
body "they get +2 ⛉ and +1 ◊." as a static of the card itself (scope "self"): the location gets 10 ⛉
and 2 ◊, so its player gains 2 lore at the Set step, and the character gets nothing. Real catalog
cards, compiled from the current compiler.
"""
import unittest

from engine import Engine
from rules_catalog import compile_catalog


class PortA01Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']
        cls.raven=cls.by['Diablo - Watchful Raven']
        cls.room=cls.by["Andy's Room - Home Base"]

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

    def stats(self,s):
        """(⛉, ◊) of each of player 0's cards, in board order."""
        return [(self.e.stat(b,'willpower',s),self.e.stat(b,'lore',s)) for b in s.players[0].board]

    def move(self,s,uid):
        """Move player 0's character `uid` to Andy's Room (uid 1), paying its move cost of 2."""
        return self.settle(self.e.step(s,next(a for a in self.acts(s) if a['kind']=='move' and a['source']==uid and a['target']==1)))

    def quest(self,s,uid):
        return self.settle(self.e.step(s,next(a for a in self.acts(s) if a['kind']=='quest' and a['source']==uid)))

    def test_andys_room_bonus_goes_to_its_one_character_not_the_location(self):
        """Andy's Room - Home Base, ANDY'S FAVORITE: "While you have only 1 character here, they get
        +2 ⛉ and +1 ◊." "They" is the character here (6.1.13.5 and its Example B); the location keeps
        its printed 8 ⛉ and 1 ◊, so the Set step gives 1 lore (3.2.2.2). With 2 characters here, the
        condition is false and nobody gets the bonus (6.1.13.5: "If the defined condition is false, the
        ability doesn't apply")."""
        e,room=self.e,self.room
        # Diablo - Watchful Raven (3 ¤, 3 ⛉, 2 ◊) alone at the location.
        s=e.scenario(boards=[[room,{'card':self.raven,'dry':True,'location':1}],[]],decks=self.deck())
        location,raven=s.players[0].board
        self.assertEqual((e.stat(location,'willpower',s),e.stat(location,'lore',s)),(8,1),
                         'the location keeps its printed 8 ⛉ and 1 ◊')
        self.assertEqual((e.stat(raven,'willpower',s),e.stat(raven,'lore',s)),(5,3),
                         'the one character here: +2 ⛉ and +1 ◊')
        self.assertEqual(self.quest(s,2).players[0].lore,3,'it quests for 2 + 1')
        s2=self.settle(e.step(self.settle(e.step(s,{'kind':'end'})),{'kind':'end'}))
        self.assertEqual(s2.players[0].lore,1,'the location\'s printed 1 lore in the Set step')
        s=e.scenario(boards=[[room]+[{'card':self.raven,'dry':True,'location':1}]*2,[]],decks=self.deck())
        self.assertEqual(self.stats(s),[(8,1),(3,2),(3,2)],'two characters here: no bonus')

        # The same through moves (4.7): the first Raven to move in gets the bonus; when a second one
        # arrives, neither has it any more, and the location never had it.
        s=e.scenario(boards=[[room,self.raven,self.raven],[]],decks=self.deck(),ink=(4,0))
        self.assertEqual(self.stats(s),[(8,1),(3,2),(3,2)],'nobody here: printed')
        s=self.move(s,2)
        self.assertEqual(self.stats(s),[(8,1),(5,3),(3,2)],'the Raven that moved in gets +2 ⛉ and +1 ◊; the other is not here')
        s=self.quest(s,2)
        self.assertEqual(s.players[0].lore,3,'it quests for 2 + 1')
        s=self.move(s,3)
        self.assertEqual(self.stats(s),[(8,1),(3,2),(3,2)],'two characters here: no bonus')


if __name__=='__main__':
    unittest.main()
