"""Fast checks for the turn planner (a few seconds).

  python3 -m unittest planner.test_planner -v
"""
import random
import unittest
from copy import deepcopy

from planner import fastsim
from planner.match import engine_and_cards, play
from planner.pilot import TurnPlannerPilot
from experiment_core import acting_seat, make_view
from experiment_features import random_legal_deck


class _Runner:
    def __init__(self, state):
        self._state = state


def _midgame_states(engine, cards, count, seed):
    """Seat-0 decision points with hidden cards on both sides."""
    found = []
    g = 0
    while len(found) < count and g < 200:
        rng = random.Random(seed + g)
        decks = [random_legal_deck(cards, rng), random_legal_deck(cards, rng)]
        s = engine.new_game(decks, seed + g, 0)
        for _ in range(rng.randrange(20, 90)):
            if s.winner is not None:
                break
            s = engine.step(s, rng.choice(engine.legal_actions(s)), check_legal=False)
        g += 1
        if (s.winner is None and s.active == 0 and acting_seat(s) == 0 and len(engine.legal_actions(s)) > 1
                and s.players[1].hand and len(s.players[1].deck) > 3 and len(s.players[0].deck) > 3):
            found.append(s)
    return found


def _move_hidden_cards(s, rng):
    """Same public information, same own hand; different hidden truth."""
    t = deepcopy(s)
    rng.shuffle(t.players[0].deck)
    pool = t.players[1].hand + t.players[1].deck
    rng.shuffle(pool)
    h = len(t.players[1].hand)
    t.players[1].hand, t.players[1].deck = pool[:h], pool[h:]
    t.random_seed = rng.randrange(2 ** 31)
    return t


class TurnPlannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine, cls.cards = engine_and_cards()

    def test_redealt_copy_ignores_where_hidden_cards_really_are(self):
        """The pilot only ever searches the re-dealt copy, so this is the core no-peeking check."""
        rng = random.Random(8)
        states = _midgame_states(self.engine, self.cards, 6, seed=1200)
        self.assertGreaterEqual(len(states), 4)

        def hidden(d):
            return ([(str(c), c.instance) for c in d.players[0].deck],
                    [(str(c), c.instance) for c in d.players[1].hand],
                    [(str(c), c.instance) for c in d.players[1].deck], d.random_seed)
        for s in states:
            for trial in range(3):
                variant = _move_hidden_cards(s, rng)
                copies = [TurnPlannerPilot(self.engine, seed=500 + trial).determinize(state, 0)
                          for state in (s, variant)]
                self.assertEqual(hidden(copies[0]), hidden(copies[1]),
                                 're-dealt copy depended on the true hidden arrangement')
                self.assertEqual(copies[0].players[0].hand, s.players[0].hand)

    def test_hidden_cards_never_change_a_decision(self):
        rng = random.Random(5)
        states = _midgame_states(self.engine, self.cards, 6, seed=900)
        self.assertGreaterEqual(len(states), 4)
        for s in states:
            for trial in range(2):
                variant = _move_hidden_cards(s, rng)
                plans = []
                for state in (s, variant):
                    pilot = TurnPlannerPilot(self.engine, seed=77 + trial, width=6, depth=6)
                    pilot.attach(_Runner(state))
                    actions = self.engine.legal_actions(state)
                    view = make_view(self.engine, state, 0, actions, [])
                    index = pilot.choose(view)
                    plans.append((index, [repr(a) for a, _ in pilot.plan]))
                self.assertEqual(plans[0], plans[1], 'planner decision depended on hidden cards')

    def test_games_finish_legally(self):
        rng = random.Random(11)
        decks = [random_legal_deck(self.cards, rng), random_legal_deck(self.cards, rng)]
        for opponent in ('random', 'heuristic'):
            r = play([{'kind': 'planner', 'width': 6, 'depth': 8}, {'kind': opponent}], decks, 31, 0)
            self.assertEqual(r['status'], 'completed', r)
            self.assertIsNone(r['error'])

    def test_fast_copies_give_identical_games(self):
        result = fastsim.verify(self.engine, self.cards, games=15, seed=3)
        self.assertEqual(result['mismatches'], [])

    def test_tuning_pairs_give_each_side_both_decks(self):
        """Deck luck must cancel inside a pairing: both sides play both decks, from both seats."""
        from planner.tune import paired_jobs
        jobs = paired_jobs('A', 'B', 'deck i', 'deck j', 123)
        held = {'A': [], 'B': []}
        for specs, decks, seed, start, tag in jobs:
            self.assertEqual(specs[tag], 'A', 'tag must say which seat side A is in')
            self.assertEqual(seed, 123)
            for seat in (0, 1):
                held[specs[seat]].append((decks[seat], seat, start))
        self.assertEqual(sorted(d for d, _, _ in held['A']), ['deck i', 'deck i', 'deck j', 'deck j'])
        self.assertEqual(sorted(held['A']), sorted(held['B']))


if __name__ == '__main__':
    unittest.main()
