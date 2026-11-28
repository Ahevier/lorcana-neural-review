"""Unit port-A21 (known issue A21): "move all damage from chosen character" moves every damage counter
on the chosen character.

Rules references are to references/rules-2026-10.txt. To move damage is to remove a number of damage
counters from one character or location and put them on another (1.9.2.4, 1.9.2.3, 1.9.2.2). "All
damage from X" names that number: every counter on X, the card the damage moves from, when the
instruction resolves. The card's current text governs (1.1.5; 1.2.1). rules_catalog.py
`_compile_native` read the number as this card's own damage (`source_damage`), so Isabela Madrigal -
Perfectly in Control's FEEL BETTER moved what was on Isabela, nothing when she had just been played.
"Move all damage from X" now compiles to `move_damage` with `all: True`, and engine.py `_choices`
offers every counter on the chosen origin. Real catalog cards, compiled from the current compiler.
"""
import unittest

from engine import Engine
from rules_catalog import compile_catalog


class PortA21Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.filler=cls.by['Dr. Sara Bellum - Head of Research']
        cls.raven=cls.by['Diablo - Watchful Raven']
        cls.control=cls.by['Isabela Madrigal - Perfectly in Control']
        cls.luisa=cls.by['Luisa Madrigal - Confident Climber']
        cls.tomago=cls.by['Go Go Tomago - Working Late']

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

    def test_feel_better_moves_all_damage_from_the_chosen_character(self):
        """Isabela Madrigal - Perfectly in Control, FEEL BETTER: "When you play this character and
        whenever she quests, you may move all damage from chosen character of yours to this
        character." All the chosen character's damage moves (1.9.2.4; the card text governs, 1.2.1),
        not as much as Isabela has: she enters play undamaged (5.1.2.1), and that moved nothing."""
        e=self.e
        s=e.scenario(hands=[[self.control],[]],boards=[[{'card':self.raven,'dry':True,'damage':2}],[]],
                     decks=self.deck(),ink=(6,0))
        s=e.step(s,{'kind':'play','index':0,'exerted':False})
        self.assertEqual([(a['target'],a['amount']) for a in self.acts(s) if not a.get('skip')],[(1,2)],
                         'the chosen Raven: all 2 of its damage')
        s=self.settle(e.step(s,next(a for a in self.acts(s) if a.get('target')==1)))
        self.assertEqual([b.damage for b in s.players[0].board],[0,2],'played with 0 damage: Raven\'s 2 move to her')
        # Whenever she quests: with 1 damage on her, all 2 of Raven's move (not her 1).
        s=e.scenario(boards=[[{'card':self.control,'dry':True,'damage':1},{'card':self.raven,'dry':True,'damage':2}],[]],
                     decks=self.deck())
        s=e.step(s,{'kind':'quest','source':1})
        s=self.settle(e.step(s,next(a for a in self.acts(s) if a.get('target')==2)))
        self.assertEqual([b.damage for b in s.players[0].board],[3,0],'she quests with 1 damage: all 2 of Raven\'s move')

    def test_i_can_take_it_moves_all_of_luisas_damage_as_in_the_rule_1_8_5_example(self):
        """Luisa Madrigal - Confident Climber, I CAN TAKE IT: "1 ⬡ — Move up to 1 damage from chosen
        character of yours to this character. Then, if this character has 3 or more damage, move all
        damage from this character to chosen opposing character." Her program changes shape the same
        way, with the same behaviour. The rules' own example under 1.8.5: Luisa has 3 damage, 1 more
        is moved to her (4), then all 4 move to the chosen opposing character; at the game state check
        after the effect she has no damage and isn't banished (1.8.5, 1.8.1.4)."""
        e=self.e
        s=e.scenario(boards=[[{'card':self.luisa,'dry':True,'damage':3},{'card':self.raven,'dry':True,'damage':1}],
                             [{'card':self.tomago,'dry':True}]],decks=self.deck(),ink=(1,0))
        s=e.step(s,next(a for a in self.acts(s) if a['kind']=='activate'))
        most=lambda acts:max(acts,key=lambda a:a['amount']) if all('amount' in a for a in acts) else None
        s=self.settle(s,most)
        luisa,raven=s.players[0].board
        self.assertEqual((luisa.damage,raven.damage,s.players[1].board[0].damage),(0,0,4),
                         'Raven\'s 1 moved to Luisa, then all 4 of hers to the opposing character')
        # With only her own 3 (no character of yours to move from), "this character" still has all 3.
        s=e.scenario(boards=[[{'card':self.luisa,'dry':True,'damage':3}],[{'card':self.tomago,'dry':True}]],
                     decks=self.deck(),ink=(1,0))
        s=self.settle(e.step(s,next(a for a in self.acts(s) if a['kind']=='activate')))
        self.assertEqual((s.players[0].board[0].damage,s.players[1].board[0].damage),(0,3))


if __name__=='__main__':
    unittest.main()
