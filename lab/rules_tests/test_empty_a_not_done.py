"""Fix unit empty_a_not_done (known issues A05 and A06): "[A]. If you do, [B]" after an [A] that moved
no card.

Rule 6.1.1: "If an ability has an effect that has yet to fully resolve, such as one that didn't happen or
resolved with no effect, that ability isn't fully resolved." Rule 6.1.5.1: in "[A]. If you do, [B],"
"[A] is required as a part of the resolving effect. ... If [A] can't be completely performed, the effect
can't continue in sequence." Its Example B: "If the player chooses not to do [A] or is unable to do part
of [A] for any reason, they don't draw".
- Decision 2 (engine-rs/docs/RULES-DECISIONS.md section 6): with no card under Graveyard of Christmas
  Future - Lonely Resting Place, "put all cards from under this location into your hand" moves no card,
  so [A] didn't happen and "If you do, banish this location" doesn't follow.
- Decision 10 (section 14): Aladdin & Genie - Mischievous Pals putting 0 cards on the bottom of the deck
  moves no card, so [A] wasn't done and "draw that number of cards plus 1" doesn't happen.
The rules make one exception, for "discard your hand" only (glossary "discard", verb: "the player can
choose to discard a hand that has 0 cards in it"); Hercules - Young Rescuer's empty-hand case stays pinned
by audit_tests/test_audit_12.py. Python already offered every order of the cards put on the bottom
(A07 is Rust only). Real catalog cards; rules references are to references/rules-2026-10.txt. The Rust
side is engine-rs/crates/engine/tests/fix_empty_a_not_done.rs.

Run from the lab root: python3 -B -m unittest rules_tests.test_empty_a_not_done
"""
import unittest

GRAVEYARD = 'Graveyard of Christmas Future - Lonely Resting Place'
PALS = 'Aladdin & Genie - Mischievous Pals'
PEDRO = 'Pedro Madrigal - Family Patriarch'
MICKEY = 'Mickey Mouse - True Friend'
ABUELITA = 'Abuelita - Loving Grandmother'
CALLAGHAN = 'Abigail Callaghan - Seasoned Test Pilot'
FILLER = "Hen Wen's Visions"


class EmptyANotDone(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from planner.match import engine_and_cards
        cls.e, _ = engine_and_cards()
        cls.by = {c['label']: cid for cid, c in cls.e.cards.items()}

    def acts(self, s):
        return self.e.legal_actions(s)

    def labels(self, cards):
        return [self.e.cards[c]['label'] for c in cards]

    def step(self, s, pred):
        matches = [a for a in self.acts(s) if pred(a)]
        self.assertTrue(matches, f'no legal action matches; legal: {self.acts(s)}')
        return self.e.step(s, matches[0])

    def settle(self, s):
        for _ in range(60):
            if not (s.bag or s.pending or s.selection):
                return s
            s = self.e.step(s, self.acts(s)[0])
        self.fail('did not settle')

    @staticmethod
    def accepts(a):
        return not a.get('skip') and a.get('accept') is not False

    def graveyard_at_turn_start(self, under):
        """Graveyard of Christmas Future in play for player 0 with `under` facedown under it, the
        opponent's turn ending: at the start of player 0's turn ANOTHER CHANCE asks its "may"."""
        s = self.e.scenario(boards=[[{'card': self.by[GRAVEYARD], 'dry': True,
                                      'under': [{'card': self.by[name], 'faceup': False} for name in under]}], []],
                            decks=[[self.by[CALLAGHAN]] * 3, [self.by[FILLER]] * 3])
        s.active = 1
        s = self.e.step(s, {'kind': 'end'})
        self.assertEqual(len(self.acts(s)), 2, 'ANOTHER CHANCE: accept or decline')
        return s

    def test_graveyard_of_christmas_future_with_no_card_under_it_is_not_banished(self):
        """Graveyard of Christmas Future - Lonely Resting Place, ANOTHER CHANCE: "At the start of your
        turn, you may put all cards from under this location into your hand. If you do, banish this
        location." Decision 2 (6.1.1, 6.1.5.1): accepted with no card under it, [A] moves no card and
        the location stays. With two cards under it, both go to the hand and it is banished."""
        s = self.settle(self.step(self.graveyard_at_turn_start([]), self.accepts))
        self.assertEqual(self.labels([b.card for b in s.players[0].board]), [GRAVEYARD], 'not banished')
        self.assertEqual(s.players[0].discard, [])
        self.assertEqual(self.labels(s.players[0].hand), [CALLAGHAN], 'only the draw step drew')

        s = self.settle(self.step(self.graveyard_at_turn_start([PEDRO, ABUELITA]), self.accepts))
        self.assertEqual(s.players[0].board, [], 'two cards moved: banished')
        self.assertEqual(self.labels(s.players[0].discard), [GRAVEYARD])
        self.assertEqual(sorted(self.labels(s.players[0].hand)), sorted([PEDRO, ABUELITA, CALLAGHAN]))

    def pals_played(self):
        """Aladdin & Genie - Mischievous Pals played with Pedro Madrigal and Mickey Mouse also in hand:
        SLEIGHT OF HAND asks its "may"."""
        e = self.e
        pals = self.by[PALS]
        s = e.scenario(hands=[[pals, self.by[PEDRO], self.by[MICKEY]], []],
                       decks=[[self.by[FILLER]] * 6, [self.by[FILLER]] * 6], ink=(5, 0))
        s = self.step(s, lambda a: a['kind'] == 'play' and s.players[0].hand[a['index']] == pals)
        self.assertEqual(len(s.bag), 1, 'SLEIGHT OF HAND waits in the bag')
        return s

    def test_aladdin_and_genie_putting_no_card_on_the_bottom_draws_nothing(self):
        """Aladdin & Genie - Mischievous Pals, SLEIGHT OF HAND: "When you play this character, you may
        put any number of cards from your hand on the bottom of your deck in any order. If you do, draw
        that number of cards plus 1." Decision 10 (6.1.1, 6.1.5.1 and its Example B): accepting and
        putting 0 cards on the bottom isn't doing [A], so nothing is drawn, as when the "may" is
        declined (6.1.4). Putting 2 draws 3."""
        s = self.step(self.pals_played(), self.accepts)
        self.assertEqual({a['kind'] for a in self.acts(s)}, {'vm_zone_finish', 'vm_zone_bottom'})
        s = self.settle(self.step(s, lambda a: a['kind'] == 'vm_zone_finish'))
        self.assertEqual(sorted(self.labels(s.players[0].hand)), [MICKEY, PEDRO], '0 cards put on the bottom: no draw')
        self.assertEqual((len(s.players[0].deck), s.players[0].drawn), (6, 0))

        s = self.step(self.pals_played(), self.accepts)
        s = self.step(s, lambda a: a['kind'] == 'vm_zone_bottom')
        s = self.step(s, lambda a: a['kind'] == 'vm_zone_bottom')
        s = self.settle(self.step(s, lambda a: a['kind'] == 'vm_zone_finish'))
        self.assertEqual(self.labels(s.players[0].hand), [FILLER] * 3, '2 put on the bottom, 3 drawn')
        self.assertEqual((len(s.players[0].deck), s.players[0].drawn), (5, 3))

        s = self.settle(self.step(self.pals_played(), lambda a: a.get('skip')))
        self.assertEqual(sorted(self.labels(s.players[0].hand)), [MICKEY, PEDRO], 'declined: no draw')
        self.assertEqual((len(s.players[0].deck), s.players[0].drawn), (6, 0))


if __name__ == '__main__':
    unittest.main()
