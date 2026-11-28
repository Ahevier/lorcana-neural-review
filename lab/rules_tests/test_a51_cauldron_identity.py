"""Unit a51_cauldron_identity (known issue A51): The Black Cauldron's RISE AND JOIN ME! is a permission of
the Cauldron that used it, and only while that card stays in play.

The Black Cauldron: "THE CAULDRON CALLS ⟳, 1 ⬡ — Put a character card from your discard under this item
faceup. RISE AND JOIN ME! ⟳, 1 ⬡ — This turn, you may play characters from under this item."

Rules references are to references/rules-2026-10.txt:
- 7.1.6: "If a card enters any other zone from play, all gained effects, damage, and other gained
  characteristics are removed, and that card becomes a new card."
- 1.2.1: the card text supersedes a rule it contradicts (4.3.2: "Cards can normally be played only from a
  player's hand") only as written: from under "this item", the card the ability came from.
- 6.3.1.2: "An activated ability on an item or location can be used the turn the item or location is
  played."
- 5.1.1.5, 5.1.1.7: a card under another card in a stack is still in the Play zone. A Shift onto the item
  (8.10.8.6, Potato Shift: "put this card on top of an item you have in play named Potato") moves it to
  no other zone, so it stays the same card (7.1.6 doesn't apply).

Python matched the permission to the Cauldron by its physical card (play_rules.py `_play_under_origin`),
so the same physical Cauldron, banished and played again the same turn, a new card, kept the old
permission. Rust ties it to the item's permanent since engine f5c7a23 (`PlayPerm::source_seq`); Python
now keeps the permanent the ability came from (the permission's `source` uid: a card entering play gets a
fresh uid, a Shift keeps its stack's) and the physical card within it. Real catalog cards, compiled from
the current compiler.

Run from the lab root: python3 -B -m unittest rules_tests.test_a51_cauldron_identity
"""
import unittest

import engine as engine_module
from engine import Engine
from rules_catalog import compile_catalog

CAULDRON = 'The Black Cauldron'
BENJA = 'Benja - Guardian of the Dragon Gem'
POOH = 'Winnie the Pooh - Hungry Bear'
MINNIE = 'Minnie Mouse - Curious Adventurer'
EDNA = 'Edna Mode - Super Suit Designer'
POSEY = 'Posey - Vampire Potato'
FILLER = 'Dr. Sara Bellum - Head of Research'


class A51CauldronIdentity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = compile_catalog()
        cls.e = Engine(cls.catalog)
        cls.by = {}
        for cid, c in cls.e.cards.items():
            cls.by.setdefault(c['label'], cid)

    def position(self, e=None, hand=(), board=(CAULDRON, EDNA), ink=16, discard=(MINNIE,)):
        """Player 0's turn: `board` in play (dry and ready), `discard` in their discard."""
        e = e or self.e
        s = e.scenario(hands=[[self.by[n] for n in hand], []], boards=[[self.by[n] for n in board], []],
                       decks=[[self.by[FILLER]] * 6, [self.by[FILLER]] * 6], ink=(ink, 0))
        s.players[0].discard = [e._physical(s, self.by[n]) for n in discard]
        s.initial_counts = e.inventory(s)
        s.initial_physical = sorted(c.instance for c in engine_module.physical_cards(s))
        return s

    def label(self, cid, e=None):
        return (e or self.e).cards[cid]['label']

    def uid_of(self, s, name):
        uid, = [b.uid for b in s.players[0].board if self.label(b.card) == name]
        return uid

    def step(self, s, e=None, **match):
        """Take the one legal action with these fields."""
        e = e or self.e
        action, = [a for a in e.legal_actions(s) if all(a.get(k) == v for k, v in match.items())]
        return e.step(s, action)

    def activate(self, s, uid, effect, target=None, e=None):
        """An activated ability: announced, paid, then resolved (6.3)."""
        s = self.step(s, e, kind='activate', source=uid, effect=effect)
        return self.step(s, e, kind='resolve_action', target=target)

    def rise_and_join_me(self, s, uid, e=None):
        return self.activate(s, uid, 1, e=e)

    def cauldron_calls(self, s, uid):
        """THE CAULDRON CALLS, putting Minnie Mouse - Curious Adventurer from the discard under the Cauldron."""
        s = self.activate(s, uid, 0)
        index, = [i for i, c in enumerate(s.players[0].discard) if self.label(c) == MINNIE]
        s = self.step(s, kind='vm_zone_card', index=index)
        b = next(b for b in s.players[0].board if b.uid == uid)
        self.assertEqual([(self.label(u['card']), u['faceup']) for u in b.under], [(MINNIE, True)])
        return s

    def edna_readies(self, s, uid):
        """Edna Mode - Super Suit Designer, KEY ACCESSORY: "⟳ — Ready chosen item.\""""
        s = self.activate(s, self.uid_of(s, EDNA), 0, target=uid)
        self.assertTrue(next(b for b in s.players[0].board if b.uid == uid).ready)
        return s

    def play(self, s, name):
        index, = [i for i, c in enumerate(s.players[0].hand) if self.label(c) == name]
        return self.step(s, kind='play', index=index, exerted=False)

    def permissions(self, s):
        return [r['permission_id'] for r in s.timed if r.get('play_permission') and r['zone'] == 'under']

    def plays_from_under(self, s, e=None):
        return [a for a in (e or self.e).legal_actions(s) if a['kind'] == 'play_rule' and a['zone'] == 'under']

    def assert_settled(self, s):
        self.assertEqual((s.selection, s.bag, s.pending), (None, [], []))

    def test_rise_and_join_me_does_not_reach_the_cauldron_played_again_after_it_left_play(self):
        """The Core sequence of A51's "recognise", in one turn: a Cauldron uses RISE AND JOIN ME!; Benja -
        Guardian of the Dragon Gem's WE HAVE A CHOICE ("When you play this character, you may banish chosen
        item") banishes it; Winnie the Pooh - Hungry Bear's LOOKING FOR A MORSEL ("... you may return an item
        card from your discard to your hand") returns it; it is played again and its THE CAULDRON CALLS puts
        Minnie Mouse - Curious Adventurer under it (6.3.1.2). It is the same physical card, but it left play,
        so it is a new card (7.1.6), not "this item" of the first permission: Minnie can't be played through
        it. Python found the Cauldron by its physical card and offered her. Once the new Cauldron is readied
        and uses its own RISE AND JOIN ME!, she can be played, through that permission only."""
        e = self.e
        s = self.position(hand=(BENJA, POOH))
        first = self.uid_of(s, CAULDRON)
        instance = next(b.card.instance for b in s.players[0].board if b.uid == first)
        s = self.rise_and_join_me(s, first)
        old, = self.permissions(s)

        s = self.step(self.play(s, BENJA), kind='resolve', index=0, target=first)
        self.assert_settled(s)
        self.assertNotIn(first, [b.uid for b in s.players[0].board], 'WE HAVE A CHOICE banished the Cauldron')
        s = self.step(self.play(s, POOH), kind='resolve', index=0, target=None, skip=None)
        index, = [i for i, c in enumerate(s.players[0].discard) if self.label(c) == CAULDRON]
        s = self.step(s, kind='vm_recover', index=index)
        self.assert_settled(s)
        self.assertEqual([c.instance for c in s.players[0].hand], [instance], 'LOOKING FOR A MORSEL returned it')

        s = self.play(s, CAULDRON)
        second = self.uid_of(s, CAULDRON)
        self.assertNotEqual(second, first)
        self.assertEqual(next(b.card.instance for b in s.players[0].board if b.uid == second), instance,
                         'the same physical card, played again')
        s = self.cauldron_calls(s, second)
        self.assertGreaterEqual(s.players[0].ready_ink, e.cards[self.by[MINNIE]]['cost'], 'Minnie is affordable')
        self.assertEqual(self.plays_from_under(s), [],
                         '"this item" is the first Cauldron, which left play (7.1.6): its permission does not '
                         'reach the cards under the Cauldron played again')

        s = self.rise_and_join_me(self.edna_readies(s, second), second)
        new, = [p for p in self.permissions(s) if p != old]
        plays = self.plays_from_under(s)
        self.assertTrue(plays, "the new Cauldron's own RISE AND JOIN ME! lets Minnie be played")
        self.assertEqual({a['permission']['id'] for a in plays}, {new}, 'through its own permission only')
        s = e.step(s, next(a for a in plays if a['method'] == 'paid'))
        self.assertEqual(sorted(self.label(b.card) for b in s.players[0].board),
                         sorted([BENJA, CAULDRON, EDNA, MINNIE, POOH]))
        self.assertEqual(next(b for b in s.players[0].board if b.uid == second).under, [])

    def test_control_rise_and_join_me_reaches_a_card_put_later_under_the_same_cauldron(self):
        """Control, the same order with no departure: the Cauldron uses RISE AND JOIN ME!, Edna Mode - Super
        Suit Designer readies it, and its THE CAULDRON CALLS puts Minnie Mouse - Curious Adventurer under it.
        It is still "this item" (it never left play), so the permission lets her be played this turn."""
        e = self.e
        s = self.position()
        cauldron = self.uid_of(s, CAULDRON)
        s = self.rise_and_join_me(s, cauldron)
        permission, = self.permissions(s)
        self.assertEqual(self.plays_from_under(s), [], 'nothing is under the Cauldron yet')
        s = self.cauldron_calls(self.edna_readies(s, cauldron), cauldron)
        plays = self.plays_from_under(s)
        self.assertEqual({(a['permission']['id'], a['source_under'], a['index']) for a in plays},
                         {(permission, cauldron, 0)})
        ink = s.players[0].ready_ink
        s = e.step(s, next(a for a in plays if a['method'] == 'paid'))
        self.assertEqual(sorted(self.label(b.card) for b in s.players[0].board), sorted([CAULDRON, EDNA, MINNIE]))
        self.assertEqual(s.players[0].ready_ink, ink - e.cards[self.by[MINNIE]]['cost'], 'her cost is paid')

    def test_rise_and_join_me_follows_its_cauldron_into_a_stack(self):
        """A Shift onto the Cauldron puts a card on top of it in the Play zone (5.1.1.5, 5.1.1.7): no zone
        change, so it is the same card, still "this item", and the permission still reaches the cards under
        it; the card on top of it isn't under it. The permission finds the Cauldron in the stack its own
        permanent became (`source`: a Shift keeps the uid). Latent: no Core card can shift onto The Black
        Cauldron (Potato Shift, 8.10.8.6, needs an item named Potato), so this test names the Cauldron Potato
        in its own copy of the card table, for Posey - Vampire Potato's Potato Shift."""
        cauldron_id = self.by[CAULDRON]
        definitions = dict(self.catalog['definitions'])
        definitions[cauldron_id] = {**definitions[cauldron_id], 'printed_name_aliases': ['Potato']}
        e = Engine({**self.catalog, 'definitions': definitions})
        s = e.scenario(hands=[[self.by[POSEY]], []],
                       boards=[[{'card': cauldron_id, 'dry': True, 'under': [{'card': self.by[MINNIE], 'faceup': True}]}],
                               []],
                       decks=[[self.by[FILLER]] * 6, [self.by[FILLER]] * 6], ink=(8, 0))
        cauldron = s.players[0].board[0].uid
        s = self.rise_and_join_me(s, cauldron, e=e)
        permission, = self.permissions(s)
        self.assertEqual({(a['source_under'], a['index']) for a in self.plays_from_under(s, e)}, {(cauldron, 0)})

        s = self.step(s, e, kind='shift_variant', index=0, source=cauldron)
        stack, = s.players[0].board
        self.assertEqual((stack.uid, self.label(stack.card, e)), (cauldron, POSEY), 'Posey on top of the Cauldron')
        self.assertEqual([self.label(u['card'], e) for u in stack.under], [CAULDRON, MINNIE])
        plays = self.plays_from_under(s, e)
        self.assertEqual({(a['permission']['id'], a['source_under'], a['index']) for a in plays},
                         {(permission, cauldron, 1)}, 'Minnie, under the Cauldron; Posey is on top of it')
        s = e.step(s, next(a for a in plays if a['method'] == 'paid'))
        self.assertEqual(sorted(self.label(b.card, e) for b in s.players[0].board), sorted([POSEY, MINNIE]))
        self.assertEqual([self.label(u['card'], e) for u in s.players[0].board[0].under], [CAULDRON])


if __name__ == '__main__':
    unittest.main()
