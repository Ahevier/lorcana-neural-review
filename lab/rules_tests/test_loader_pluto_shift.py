"""Unit loader_pluto_shift (known issue D14): pins the referee's side of Pluto - Determined Defender's
Shift entries, which the Rust self-check (engine-rs crates/guest/src/lib.rs `normalize_exerted`) now keys
as one move onto an exerted card. Python needs no change: this file pins that premise and fails if
it stops holding. It is not a regression test of a Python fix.

Pluto - Determined Defender: "Shift 5 ⬡ (You may pay 5 ⬡ to play this on top of one of your characters
named Pluto.) Bodyguard (This character may enter play exerted. ...)". Bodyguard's first ability "means
'This character may enter play with the exerted state rather than the ready state'" (8.3.2).
- Rule 8.10.2: "If a shifted character is put on top of an exerted card, the shifted character enters
  play exerted." engine.py lists the Shift once per entry choice (`entry_options`), so onto a Pluto that
  quested this turn (corpus-r1/c09895, turn 12: Pluto - Suspicious Sentry) it lists two rows; they must
  reach the same position, as the engine-rs `legal_shifts` assumes by listing that Shift once.
- Rule 8.10.3: "If an effect on a shifted character causes it to enter play exerted, it becomes
  exerted as it enters play, even if the card it was on top of is ready." Onto a ready Pluto the two
  rows are different moves: Pluto enters ready or exerted.

Rules references are to references/rules-2026-10.txt; card text is data/allCards.json.

Run from the lab root: python3 -B -m unittest rules_tests.test_loader_pluto_shift
"""
import unittest

from planner.match import engine_and_cards
from planner.guest_match import state_view

DEFENDER = 'Pluto - Determined Defender'
SENTRY = 'Pluto - Suspicious Sentry'


class LoaderPlutoShift(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.E, _ = engine_and_cards()
        cls.by = {}
        for cid, c in cls.E.cards.items():
            cls.by.setdefault(c['label'], cid)

    def settle(self, s):
        for _ in range(16):
            if not (s.selection or s.bag or s.pending):
                return s
            s = self.E.step(s, self.E.legal_actions(s)[0])
        self.fail('the position did not settle')

    def start(self, quest):
        """Pluto - Determined Defender in hand and Pluto - Suspicious Sentry in play, 5 ink; with
        `quest`, the Sentry quests first (he is exerted, as in corpus-r1/c09895)."""
        E = self.E
        s = E.scenario(hands=[[self.by[DEFENDER]], []], boards=[[self.by[SENTRY]], []], ink=(5, 0))
        base = s.players[0].board[0].uid
        if quest:
            s = self.settle(E.step(s, next(a for a in E.legal_actions(s)
                                            if a['kind'] == 'quest' and a.get('source') == base)))
        return s, base

    def shifted(self, s, base):
        """The position after each listed Shift onto `base`, by its entry choice."""
        E = self.E
        rows = [a for a in E.legal_actions(s) if a['kind'] == 'shift' and a.get('source') == base]
        return {a['exerted']: self.settle(E.step(s, a)) for a in rows}, len(rows)

    def on_top(self, s, base):
        b = next(b for b in s.players[0].board if b.uid == base)
        return self.E.cards[b.card]['label'], b.ready

    def test_shift_onto_an_exerted_pluto_enters_exerted_either_way(self):
        s, base = self.start(quest=True)
        self.assertFalse(next(b for b in s.players[0].board if b.uid == base).ready)
        after, rows = self.shifted(s, base)
        self.assertEqual(rows, 2, 'engine.py lists one row per entry choice (entry_options)')
        for exerted, t in after.items():
            self.assertEqual(self.on_top(t, base), (DEFENDER, False), f'exerted={exerted}: enters exerted (8.10.2)')
        self.assertEqual(state_view(self.E, after[False], 0, 0), state_view(self.E, after[True], 0, 0),
                         'onto an exerted Pluto the two rows reach one position (8.10.2, 8.3.2)')

    def test_shift_onto_a_ready_pluto_keeps_the_bodyguard_choice(self):
        s, base = self.start(quest=False)
        after, rows = self.shifted(s, base)
        self.assertEqual(rows, 2)
        self.assertEqual(self.on_top(after[False], base), (DEFENDER, True), 'the ready entry onto a ready Pluto')
        self.assertEqual(self.on_top(after[True], base), (DEFENDER, False), 'exerted even onto a ready Pluto (8.10.3)')


if __name__ == '__main__':
    unittest.main()
