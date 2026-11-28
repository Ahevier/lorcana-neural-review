"""Checks for the learned board score and the deck model.

  python3 -B -m unittest planner.test_encode -v

Includes gradient checks: the hand-written backpropagation is compared with a
finite-difference estimate (nudge one weight, see how the loss moves).
"""
import json
import random
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

import numpy as np

from planner import ROOT
from planner.valuenet import Net, sigmoid


def _loss(net, Z, y):
    p = np.clip(sigmoid(net.forward(Z)[0]), 1e-9, 1 - 1e-9)
    return -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))


class NetworkMath(unittest.TestCase):
    def test_backprop_matches_finite_differences(self):
        rng = np.random.default_rng(0)
        net = Net([6, 5, 4, 1], seed=1)
        net.W = [w.astype(np.float64) for w in net.W]
        net.b = [b.astype(np.float64) + rng.normal(0, 0.1, b.shape) for b in net.b]
        Z = rng.normal(0, 1, (32, 6))
        y = (rng.random(32) < 0.5).astype(np.float64)
        logit, acts = net.forward(Z)
        grads = net.backward(acts, (sigmoid(logit) - y) / len(y))
        eps = 1e-6
        for p, g in zip(net.params(), grads):
            for idx in [tuple(rng.integers(0, s) for s in p.shape) for _ in range(5)]:
                old = p[idx]
                p[idx] = old + eps
                up = _loss(net, Z, y)
                p[idx] = old - eps
                down = _loss(net, Z, y)
                p[idx] = old
                self.assertAlmostEqual(g[idx], (up - down) / (2 * eps), places=5)


class DeckModelMath(unittest.TestCase):
    def test_gradients_match_finite_differences(self):
        from planner.deckmodel import DeckModel
        rng = np.random.default_rng(3)
        n_cards, n_feat, n_decks, n_games = 9, 5, 6, 20
        m = DeckModel([str(i) for i in range(n_cards)], rng.normal(0, 1, (n_cards, n_feat)), k=3, seed=2)
        for p in m.params():
            p[...] = rng.normal(0, 0.3, p.shape)
        Q = rng.random((n_decks, n_cards)) * (rng.random((n_decks, n_cards)) < 0.6) / 10
        A, B = rng.integers(0, n_decks, n_games), rng.integers(0, n_decks, n_games)
        sign = rng.choice([-1.0, 1.0], n_games)
        pa, pb = rng.integers(0, 3, n_games), rng.integers(0, 3, n_games)
        y = (rng.random(n_games) < 0.5).astype(np.float64)
        reg = {'w': 0.01, 'own': 0.02, 'V': 0.03, 'e': 0.04}

        def loss():
            z = m.logits(Q, A, B, sign, pa, pb)[0]
            p = np.clip(sigmoid(z), 1e-12, 1 - 1e-12)
            data = -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))
            return data + sum(0.5 * reg[k] * np.sum(getattr(m, k) ** 2) for k in reg)

        grads, _ = m.grads(Q, Q * Q, A, B, sign, pa, pb, y, reg, pairs=True)
        eps = 1e-6
        for p, g in zip(m.params(), grads):
            for idx in [tuple(rng.integers(0, s) for s in p.shape) for _ in range(4)]:
                old = p[idx]
                p[idx] = old + eps
                up = loss()
                p[idx] = old - eps
                down = loss()
                p[idx] = old
                self.assertAlmostEqual(g[idx], (up - down) / (2 * eps), places=5)


class Encoding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from planner.encode import Encoder
        from planner.match import engine_and_cards
        cls.E, _ = engine_and_cards()
        cls.enc = Encoder(cls.E)
        bank = json.loads((ROOT / 'planner/data/tune-decks-32.json').read_text())
        s = cls.E.new_game([list(bank[2]), list(bank[5])], 11, 0)
        for _ in range(40):                       # play some legal moves to reach a busy board
            acts = cls.E.legal_actions(s)
            pick = next((a for a in acts if a['kind'] in ('play', 'quest', 'challenge')), None) or \
                next((a for a in acts if a['kind'] == 'ink' and not s.players[s.active].inked), None) or acts[-1]
            s = cls.E.step(s, pick)
            if s.winner is not None:
                break
        cls.s = s

    def test_layout(self):
        x = self.enc.position(self.s, 0)
        self.assertEqual(len(x), self.enc.dim)
        self.assertEqual(len(self.enc.names), self.enc.dim)
        self.assertTrue(np.isfinite(x).all())

    def test_hidden_cards_do_not_matter(self):
        """Re-dealing what player 0 cannot see must not change player 0's description."""
        for trial in range(5):
            s2 = deepcopy(self.s)
            pool = s2.players[1].hand + s2.players[1].deck
            random.Random(trial).shuffle(pool)
            h = len(s2.players[1].hand)
            s2.players[1].hand, s2.players[1].deck = pool[:h], pool[h:]
            random.Random(trial + 9).shuffle(s2.players[0].deck)
            np.testing.assert_array_equal(self.enc.position(self.s, 0), self.enc.position(s2, 0))

    def test_planner_fast_path_matches_the_network(self):
        from planner.feature_schema import Schema, save_model_schema
        from planner.pilot3 import ValuePlannerPilot
        net = Net([self.enc.dim, 16, 8, 1], seed=4)
        net.mean = np.random.default_rng(1).normal(0, 1, self.enc.dim).astype(np.float32)
        net.std = np.random.default_rng(2).uniform(0.5, 2, self.enc.dim).astype(np.float32)
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / 'm.npz')
            net.save(path)
            save_model_schema(path, Schema.from_vocab(self.enc.vocab))   # a model carries its inputs' schema
            pilot = ValuePlannerPilot(self.E, [], 0, path)
            x = self.enc.position(self.s, 0)
            self.assertAlmostEqual(pilot._value(self.s, 0), float(net.logits(x[None])[0]), places=3)


class InputOrder(unittest.TestCase):
    """A network reads its inputs by position, so a model keeps the input order it was trained on
    (its feature schema, planner/feature_schema.py). Building the order from the catalog ranks card
    properties by use, and a catalog recompile after v4 trained reordered ties: 15 of v4's 732
    inputs moved. A model without a schema is refused, never read in today's catalog order."""

    @classmethod
    def setUpClass(cls):
        from planner.encode import Encoder
        from planner.match import engine_and_cards
        cls.E, _ = engine_and_cards()
        cls.enc = Encoder(cls.E)

    def test_saved_order_round_trips(self):
        from planner.encode import Encoder, Vocab
        again = Encoder(self.E, vocab=Vocab.from_dict(json.loads(json.dumps(self.enc.vocab.as_dict()))))
        self.assertEqual(again.names, self.enc.names)
        for cid in list(self.E.cards)[:50]:
            np.testing.assert_array_equal(again.cards[cid], self.enc.cards[cid])

    def test_the_planner_reads_its_models_saved_order(self):
        from planner.feature_schema import Schema, SchemaError, save_model_schema
        from planner.pilot3 import ValuePlannerPilot
        order = self.enc.vocab.as_dict()
        order['ops'][0], order['ops'][1] = order['ops'][1], order['ops'][0]
        net = Net([self.enc.dim, 4, 1], seed=1)
        net.mean = np.zeros(self.enc.dim, dtype=np.float32)
        net.std = np.ones(self.enc.dim, dtype=np.float32)
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / 'm.npz')
            net.save(path)
            with self.assertRaises(SchemaError):          # no schema: refused, not read in the catalog's order
                ValuePlannerPilot(self.E, [], 0, path)
            save_model_schema(path, Schema.from_vocab(order))
            self.assertEqual(ValuePlannerPilot(self.E, [], 0, path).enc.vocab.ops, order['ops'])

    def test_v4_keeps_the_order_it_was_trained_on(self):
        from planner.encode import Vocab
        from planner.feature_schema import model_schema
        schema = model_schema(ROOT / 'planner/runs/night-20261117/v4/model.npz')
        v4 = Vocab.from_dict(schema.vocab)
        self.assertEqual(schema.id, 'c0f664345fa4dbb4c6bc46ec1573f33df029275b3587a0fe7d813bf2d2fade7a')
        self.assertEqual(v4.card_dim, self.enc.vocab.card_dim)
        self.assertEqual(sorted(v4.events), sorted(self.enc.vocab.events))
        # The order recovered from v4's training rows (99.7-100% of them reproduce exactly with it).
        self.assertEqual(v4.events[15:18], ['inkwell_entered', 'chosen', 'discarded'])
        self.assertEqual(v4.ops[25:27], ['zone_card', 'playrule_instruction'])


if __name__ == '__main__':
    unittest.main()
