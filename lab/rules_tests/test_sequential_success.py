"""Unit sequential_success (known issue A14 (b), the Python half): in "[A]. If you do, [B]", [B]
follows only an [A] that was completely performed.

Rules references are to references/rules-2026-10.txt. Rule 6.1.5.1: "If the effect is '[A} to [B}' or
'[A]. If you do, [B],' [A] is required as a part of the resolving effect. ... If [A] can't be completely
performed, the effect can't continue in sequence." Its Example B: "If the player chooses not to do [A] or
is unable to do part of [A] for any reason, they don't draw 3 cards as listed in [B]." Rule 1.12.1: "To
draw a card, a player places the top card of their deck into their hand", so a deck with fewer cards
than the number to draw draws fewer, and [A] isn't completely performed. The card text governs (1.2.1)
and its current wording is official (1.1.5). Real catalog cards, compiled from the current compiler.
The Rust half of the unit is in engine-rs/crates/engine/tests/fix_sequential_success.rs.
"""
import unittest

from engine import Engine
from rules_catalog import compile_catalog


class SequentialSuccessChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine(compile_catalog())
        cls.by={}
        for cid,c in cls.e.cards.items():
            cls.by.setdefault(c['label'],cid)
        cls.scar=cls.by['Scar - Finally King']
        cls.baloo=cls.by['Baloo - Laid-Back Bear']
        cls.filler=cls.by["Hen Wen's Visions"]

    def end_turn_accepting(self,s):
        """End the turn and resolve what it triggers, accepting every "may" (the first non-skip choice)."""
        s=self.e.step(s,{'kind':'end'})
        for _ in range(30):
            if s.winner is not None or not (s.selection or s.bag or s.pending):
                return s
            acts=self.e.legal_actions(s)
            s=self.e.step(s,next((a for a in acts if not a.get('skip') and a.get('accept') is not False),acts[0]))
        self.fail('did not settle')

    def test_scar_discards_and_banishes_only_after_drawing_every_card(self):
        """Scar - Finally King, STICK WITH ME: "At the end of your turn, if this character is exerted, you
        may draw cards equal to the ¤ of chosen Ally character of yours. If you do, choose and discard 2
        cards and banish that character." BE GRATEFUL ("Your Ally characters get +1 ¤") makes Baloo -
        Laid-Back Bear (2 ¤) a 3 ¤ Ally. Rule 6.1.5.1 with 1.12.1: with 0 or 1 card in the deck the draw
        isn't completely performed, so no card is discarded and Baloo stays; with 5 cards all 3 are drawn,
        then 2 are discarded and Baloo is banished. `linked_draw` set no `success`, so a short draw went on
        to the discard and the banish. (With 0 or 1 card left the player loses as the turn ends, rule
        1.8.1.2; STICK WITH ME resolves first, at the end of the turn.)"""
        e=self.e
        for deck_len,drawn,completed in [(0,0,False),(1,1,False),(5,3,True)]:
            with self.subTest(deck=deck_len):
                s=e.scenario(hands=[[self.filler]*3,[]],
                             boards=[[{'card':self.scar,'ready':False,'dry':True},self.baloo],[]],
                             decks=[[self.filler]*deck_len,[self.filler]*6])
                self.assertEqual(e.stat(s.players[0].board[1],'strength',s),3,'BE GRATEFUL: Baloo is a 3 ¤ Ally')
                s=self.end_turn_accepting(s)
                p=s.players[0]
                labels=[e.cards[b.card]['label'] for b in p.board]
                self.assertEqual(len(p.deck),deck_len-drawn,f'{deck_len} in deck: {drawn} drawn')
                if completed:
                    self.assertEqual(len(p.hand),3+drawn-2,'all 3 cards drawn, then 2 discarded')
                    self.assertEqual(len(p.discard),3,'the 2 discarded cards and Baloo')
                    self.assertNotIn('Baloo - Laid-Back Bear',labels,'the Ally is banished')
                else:
                    self.assertEqual(len(p.hand),3+drawn,f'{deck_len} in deck: no discard (6.1.5.1)')
                    self.assertEqual(p.discard,[],f'{deck_len} in deck: nothing discarded')
                    self.assertIn('Baloo - Laid-Back Bear',labels,f'{deck_len} in deck: the Ally stays (6.1.5.1)')


if __name__=='__main__':
    unittest.main()
