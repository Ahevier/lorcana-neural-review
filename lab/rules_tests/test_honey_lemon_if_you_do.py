"""Unit honey_lemon_if_you_do (known issue A16): in a sequential effect, "[A]. If you do, [B]" or "[A] to
[B]", every part of [B] depends on [A].

Rules references are to references/rules-2026-10.txt. Rule 6.1.5: sequential effects are "normally
written as '[A] to [B],' '[A] or [B],' or '[A]. If you do, [B].' Note that both [A] and [B] can have
multiple parts." Rule 6.1.5.1: "[A] is required as a part of the resolving effect. ... If [A] can't be
completely performed, the effect can't continue in sequence." Its Example B ("you may shuffle this card
into your deck to draw 3 cards") reads "[A] to [B]" the same way as "If you do". The card text governs
(1.2.1) and its current wording is official (1.1.5).

One root cause, two abilities: rules_catalog.py `_compile_native` split the body at an "and" inside [B]
and joined the pieces, so the part after the "and" landed after the `requires_previous` block:
- Honey Lemon - Testing the Limits, ADVANCED CHEMISTRY: "When you play this character and whenever she
  quests, you may banish chosen item of yours. If you do, draw a card and get 1 ink drop." [B] is "draw
  a card and get 1 ink drop"; the program was `[banish own item, effect_block{draw, requires_previous},
  gain_drops]`.
- Syndrome's Remote, LEARN FROM THEIR LOSSES: "Whenever a Robot character is banished, you may banish
  this item to discard your hand and draw 2 cards." [B] is "discard your hand and draw 2 cards"; the
  program was `[banish this item, effect_block{discard_own_hand, requires_previous}, draw 2]`.
No Core game reaches either difference today (with no item of hers, or once the Remote has left play,
the "may" isn't offered, `_choices`; with the item there the banish happens), so the behaviour test is a
pin that passes before and after; audit_tests/test_audit_30.py already pins LEARN FROM THEIR LOSSES'
behaviour. Real catalog cards. The Rust half of the unit is in
engine-rs/crates/engine/tests/fix_honey_lemon_if_you_do.rs.
"""
import unittest

import lab
from engine import Engine
from rules_catalog import compile_catalog, load_catalog

HONEY = 'Honey Lemon - Testing the Limits'
PROGRAM = [{'op': 'banish', 'selector': {'type': 'Item', 'side': 'own', 'other': False, 'state': None}},
           {'op': 'effect_block', 'requires_previous': True,
            'operations': [{'op': 'draw', 'amount': 1}, {'op': 'gain_drops', 'amount': 1}]}]
REMOTE = "Syndrome's Remote"
REMOTE_PROGRAM = [{'op': 'banish', 'selector': {'type': 'Item', 'side': 'own', 'self': True}},
                  {'op': 'effect_block', 'requires_previous': True,
                   'operations': [{'op': 'discard_own_hand'}, {'op': 'draw', 'amount': 2}]}]


def advanced_chemistry(catalog):
    card = next(c for c in catalog['definitions'].values() if c['label'] == HONEY)
    (effect,) = card['effects']
    return effect


def learn_from_their_losses(catalog):
    card = next(c for c in catalog['definitions'].values() if c['label'] == REMOTE)
    (effect,) = [e for e in card['effects'] if e['source_text'].startswith('LEARN FROM THEIR LOSSES')]
    return effect


class HoneyLemonIfYouDoChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = compile_catalog()
        cls.e = Engine(cls.catalog)
        cls.by = {}
        for cid, c in cls.e.cards.items():
            cls.by.setdefault(c['label'], cid)
        cls.honey = cls.by[HONEY]
        cls.item = cls.by['Potato']
        cls.filler = cls.by["Hen Wen's Visions"]

    def test_advanced_chemistry_gets_the_ink_drop_only_if_the_item_was_banished(self):
        """Honey Lemon - Testing the Limits, ADVANCED CHEMISTRY: [A] is "banish chosen item of yours";
        [B], "draw a card and get 1 ink drop", is one `requires_previous` block with both parts in it and
        nothing after it (6.1.5: [B] can have multiple parts; 6.1.5.1). The compiler (and the tracked
        output/core/executable-graph.jsonld) put the ink drop after the block."""
        for name, catalog in [('compiled', self.catalog),
                              ('tracked', load_catalog(lab.ROOT / 'output/core/executable-graph.jsonld'))]:
            with self.subTest(catalog=name):
                effect = advanced_chemistry(catalog)
                self.assertTrue(effect['optional'], '"you may" (6.1.4)')
                self.assertEqual(effect['listen']['events'], ['played', 'quested'])
                self.assertEqual(effect['operations'], PROGRAM,
                                 'both parts of [B] wait on [A], and nothing follows them (6.1.5, 6.1.5.1)')

    def test_learn_from_their_losses_draws_only_if_the_remote_was_banished(self):
        """Syndrome's Remote, LEARN FROM THEIR LOSSES: [A] is "banish this item"; [B], "discard your hand
        and draw 2 cards", is one `requires_previous` block with both parts in it, in that order, and
        nothing after it (6.1.5: [B] can have multiple parts; 6.1.5.1, Example B: "[A] to [B]"). The
        compiler (and the tracked output/core/executable-graph.jsonld) put the draw after the block."""
        for name, catalog in [('compiled', self.catalog),
                              ('tracked', load_catalog(lab.ROOT / 'output/core/executable-graph.jsonld'))]:
            with self.subTest(catalog=name):
                effect = learn_from_their_losses(catalog)
                self.assertTrue(effect['optional'], '"you may" (6.1.4)')
                self.assertEqual(effect['listen'], {'events': ['banished'], 'side': 'any',
                                                    'filter': {'type': 'Character', 'classification': 'Robot'}})
                self.assertEqual(effect['operations'], REMOTE_PROGRAM,
                                 'both parts of [B] wait on [A], and nothing follows them (6.1.5, 6.1.5.1)')

    def test_advanced_chemistry_accepted_or_declined(self):
        """Honey Lemon - Testing the Limits, played and quested (a pin: the same before and after, since
        with an item of hers chosen the banish always happens): accepting banishes her item, draws one
        card and gets one ink drop; declining does none of the three (6.1.4: "no part of the 'you may'
        sentence is performed")."""
        e = self.e
        decks = [[self.filler] * 6, [self.filler] * 6]
        for trigger in ['played', 'quested']:
            for accept in [True, False]:
                with self.subTest(trigger=trigger, accept=accept):
                    if trigger == 'played':
                        s = e.scenario(hands=[[self.honey], []], boards=[[self.item], []], decks=decks, ink=(9, 0))
                        s = e.step(s, next(a for a in e.legal_actions(s) if a['kind'] == 'play'))
                    else:
                        s = e.scenario(hands=[[], []], boards=[[{'card': self.honey, 'dry': True}, self.item], []],
                                       decks=decks)
                        honey = next(b.uid for b in s.players[0].board if b.card == self.honey)
                        s = e.step(s, next(a for a in e.legal_actions(s)
                                           if a['kind'] == 'quest' and a['source'] == honey))
                    acts = e.legal_actions(s)
                    self.assertTrue(any(a.get('skip') for a in acts) and any(not a.get('skip') for a in acts),
                                    f'the "may" is offered: {acts}')
                    s = e.step(s, next(a for a in acts if bool(a.get('skip')) != accept))
                    for _ in range(20):
                        if not (s.selection or s.bag or s.pending):
                            break
                        s = e.step(s, e.legal_actions(s)[0])
                    p = s.players[0]
                    labels = [e.cards[b.card]['label'] for b in p.board]
                    self.assertEqual('Potato' not in labels, accept, 'the item is banished only when accepted')
                    self.assertEqual(len(p.hand), 1 if accept else 0, 'one card drawn only when accepted')
                    self.assertEqual(len(p.deck), 5 if accept else 6)
                    self.assertEqual(p.ink_drops, 1 if accept else 0, 'one ink drop only when accepted')


if __name__ == '__main__':
    unittest.main()
