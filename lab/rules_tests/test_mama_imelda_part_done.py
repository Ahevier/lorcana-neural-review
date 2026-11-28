"""Fix unit mama_imelda_part_done (known issue A08): Mamá Imelda - No-Nonsense Ancestor.

LET ME THROUGH: "When you play this character, put 3 cards from your discard on the bottom of your
deck in any order or banish her."

Rule 6.1.5.2: "If the effect is '[A] or [B],' the player is required to choose [A] or [B] as part of
the resolving effect. If [A] can't be chosen, then [B] has to be chosen, and vice versa." Decision 4
(engine-rs/docs/RULES-DECISIONS.md section 8): a mode can't be chosen only when it can't be done at
all. A mode that can be done in part can be chosen and is done as far as possible (1.2.3, 6.1.2):
with 1 or 2 cards in the discard [A] puts those cards on the bottom of the deck in the order her
player chooses (the card text's "in any order", 7.2.3) and she stays in play. With no card in the
discard [A] can't be done at all, so [B] has to be chosen; once she has left play "banish her" can't
be done (glossary "banish": put from play into the discard), so [A] has to be. Real catalog cards;
rules references are to references/rules-2026-10.txt. The Rust side is
engine-rs/crates/engine/tests/fix_mama_imelda_part_done.rs.
"""
import unittest

IMELDA = 'Mamá Imelda - No-Nonsense Ancestor'
PEDRO = 'Pedro Madrigal - Family Patriarch'
THOMAS = "Thomas O'Malley - Savvy Vagabond"
A = {'kind': 'resolve', 'index': 0, 'target': None}          # [A]: put 3 cards from the discard
B = {'kind': 'resolve', 'index': 0, 'alternative': True}     # [B]: banish her


class MamaImeldaPartDone(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e, _ = engine_and_cards()
        cls.by = {c['label']: cid for cid, c in cls.e.cards.items()}
        cls.filler = cls.by["Hen Wen's Visions"]

    def acts(self, s):
        return self.e.legal_actions(s)

    def labels(self, cards):
        return [self.e.cards[c]['label'] for c in cards]

    def played_with(self, discard):
        """Mamá Imelda played with 4 ink and `discard` (in that order) in her player's discard: her
        LET ME THROUGH waits in the bag for its mode."""
        import engine as engine_module
        e = self.e
        imelda = self.by[IMELDA]
        s = e.scenario(hands=[[imelda], []], decks=[[self.filler] * 5, [self.filler] * 5], ink=(4, 0))
        s.players[0].discard = [e._physical(s, self.by[name]) for name in discard]
        s.initial_counts = e.inventory(s)
        s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        s = e.step(s, next(a for a in self.acts(s) if a['kind'] == 'play' and s.players[0].hand[a['index']] == imelda))
        self.assertEqual(len(s.bag), 1, 'LET ME THROUGH waits in the bag')
        return s

    def step(self, s, action):
        self.assertIn(action, self.acts(s))
        return self.e.step(s, action)

    def picks(self, s, order):
        for index in order:
            s = self.step(s, {'kind': 'vm_zone_pick', 'index': index})
        return s

    def board(self, s):
        return self.labels(b.card for b in s.players[0].board)

    def test_empty_discard_only_banish_her_can_be_chosen(self):
        """6.1.5.2 and decision 4: with no card in the discard [A] can't be done at all, so it can't
        be chosen; [B] has to be, and she is banished. Both modes used to be offered."""
        s = self.played_with([])
        self.assertEqual(self.acts(s), [B], 'only [B], banish her')
        s = self.step(s, B)
        self.assertFalse(s.bag or s.selection)
        self.assertEqual(self.board(s), [])
        self.assertEqual(self.labels(s.players[0].discard), [IMELDA])
        self.assertEqual(len(s.players[0].deck), 5, 'no card goes to the deck')

    def test_one_discard_card_goes_to_the_bottom_and_she_stays(self):
        """Decision 4 with 1.2.3 and 6.1.2: with 1 card [A] can be done in part, so it can be chosen;
        the card goes on the bottom and she stays. She used to be banished whichever mode was chosen
        (zone_rules.py `fallback_banish_source`). [B] still banishes her."""
        s = self.played_with([PEDRO])
        self.assertEqual(self.acts(s), [A, B], 'both modes are open')
        t = self.picks(self.step(s, A), [0])
        self.assertFalse(t.bag or t.selection)
        self.assertEqual(self.board(t), [IMELDA], 'she stays in play')
        self.assertEqual(t.players[0].discard, [])
        self.assertEqual(self.labels(t.players[0].deck), ["Hen Wen's Visions"] * 5 + [PEDRO], 'on the bottom')
        t = self.step(s, B)
        self.assertEqual(self.board(t), [])
        self.assertEqual(sorted(self.labels(t.players[0].discard)), sorted([PEDRO, IMELDA]), 'the card stays')

    def test_two_discard_cards_go_to_the_bottom_in_the_chosen_order(self):
        """Decision 4 with 1.2.3, and "in any order" (1.2.1; 7.2.3): with 2 cards [A] puts both on
        the bottom in the order her player chooses, and she stays; [B] banishes her and leaves both.
        With 3 cards nothing changes."""
        for order, bottom in (([0, 1], [PEDRO, THOMAS]), ([1, 0], [THOMAS, PEDRO])):
            with self.subTest(order=order):
                s = self.played_with([PEDRO, THOMAS])
                self.assertEqual(self.acts(s), [A, B], 'both modes are open')
                t = self.picks(self.step(s, A), order)
                self.assertFalse(t.bag or t.selection)
                self.assertEqual(self.board(t), [IMELDA], 'she stays in play')
                self.assertEqual(t.players[0].discard, [])
                self.assertEqual(self.labels(t.players[0].deck)[-2:], bottom, 'in the order chosen')
        s = self.played_with([PEDRO, THOMAS])
        t = self.step(s, B)
        self.assertEqual(self.board(t), [])
        self.assertEqual(sorted(self.labels(t.players[0].discard)), sorted([PEDRO, THOMAS, IMELDA]))
        s = self.played_with([PEDRO, THOMAS, PEDRO])
        self.assertEqual(self.acts(s), [A, B])
        t = self.picks(self.step(s, A), [2, 1, 0])
        self.assertEqual(self.board(t), [IMELDA], 'with 3 cards she stays')
        self.assertEqual(self.labels(t.players[0].deck)[-3:], [PEDRO, THOMAS, PEDRO])

    def test_gone_before_let_me_through_resolves_only_a_can_be_chosen(self):
        """6.1.5.2's "and vice versa": once she has left play while LET ME THROUGH waits, "banish
        her" can't be done at all (glossary "banish"; 7.1.6), so [B] can't be chosen and [A] has to
        be. Constructed case: she is banished while her ability waits in the bag. [A] then puts the
        discard's cards, her own card among them, on the bottom."""
        s = self.played_with([PEDRO])
        seat, her = self.e.find(s, s.bag[0]['source'])
        self.e._remove(s, seat, her, 'discard')
        self.assertEqual(self.acts(s), [A], '[B] can\'t be chosen: [A] has to be')
        t = self.e.step(s, A)
        while t.selection or t.bag:
            t = self.e.step(t, self.acts(t)[0])
        self.assertEqual(t.players[0].discard, [], 'both discard cards were put on the bottom')
        self.assertEqual(sorted(self.labels(t.players[0].deck)[-2:]), sorted([PEDRO, IMELDA]))


if __name__ == '__main__':
    unittest.main()
