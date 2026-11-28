"""Public reconstruction evidence must be invariant to human hidden information."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from planner.az_public_replay import PublicReplay
from planner.match import engine_and_cards


class PublicReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.E, _ = engine_and_cards()
        cls.fixture = json.loads((Path(__file__).parent/'fixtures/az-play-hades.json').read_text())
        f = cls.fixture
        s = cls.E.new_game(f['decks'], f['seed'], starting_player=f['first'], mulligans=f['mulligans'])
        cls.prefix = []
        for seat, action in f['actions']:
            before = s
            assert action in cls.E.legal_actions(s), action
            s = cls.E.step(s, action)
            cls.prefix.append((before, s, action, seat))
        cls.hades = cls.prefix[-3:]

    def recorded(self, steps=None, limit=16):
        r = PublicReplay(self.E, self.fixture['first'], limit)
        for before, after, action, seat in (self.prefix if steps is None else steps):
            r.record(before, after, action, seat)
        return r

    def test_actual_hades_trace_has_explicit_public_choices(self):
        p = self.recorded().snapshot()
        self.assertEqual([s['action']['kind'] for s in p['steps']], ['play','resolve','vm_choice_target'])
        self.assertEqual(p['steps'][0]['action']['card'], 'Hades - Looking for a Deal')
        self.assertTrue(p['steps'][1]['action']['accept'])
        self.assertEqual(p['steps'][2]['action']['target'], 10)
        self.assertEqual(p['anchor']['state']['active'], 0)
        for s in p['steps']:
            self.assertNotIn('index', s['action'])
            self.assertNotIn('indices', s['action'])
            self.assertIsNone(s['after']['players'][0]['hand'])
            self.assertIsInstance(s['after']['players'][1]['hand'], list)
        self.assertIsNone(p['anchor']['state']['players'][0]['hand'])
        self.assertNotIn('seed', p)

    def test_human_hand_and_hidden_draw_order_permutations_do_not_change_payload(self):
        original = self.recorded(self.hades).snapshot()
        s = deepcopy(self.hades[0][0])
        self.assertIsNone(original['anchor']['state']['players'][0]['public_deck_top'])
        s.players[0].hand.reverse()
        s.players[0].deck.reverse()
        r = PublicReplay(self.E, self.fixture['first'])
        for i, (_, _, action, seat) in enumerate(self.hades):
            a = dict(action)
            if i == 0:
                a['index'] = len(s.players[0].hand) - 1 - a['index']
            self.assertIn(a, self.E.legal_actions(s))
            nxt = self.E.step(s, a)
            r.record(s, nxt, a, seat)
            s = nxt
        self.assertEqual(original, r.snapshot())

    def test_private_look_choice_invalidates_anchor(self):
        r = self.recorded(self.hades[:1])
        self.assertIsNotNone(r.snapshot())
        before, after, _, _ = self.hades[0]
        step = r.record(before, after, {'kind':'vm_look_order','index':1337,'card':'PRIVATE'}, 0)
        self.assertIsNone(step)
        self.assertIsNone(r.snapshot())

    def test_bot_move_clears_anchor(self):
        r = self.recorded(self.hades[:1])
        before, after, action, _ = self.hades[0]
        self.assertIsNone(r.record(before, after, action, 1))
        self.assertIsNone(r.snapshot())

    def test_nonsettled_public_wrapper_is_available_for_existing_native_continuation(self):
        r = PublicReplay(self.E, self.fixture['first'])
        before, after, action, seat = self.hades[1]
        step = r.record(before, after, action, seat)
        self.assertEqual(step['action']['resolving_source']['card'], 'Hades - Looking for a Deal')
        self.assertTrue(step['action']['accept'])
        self.assertNotIn('index', step['action'])
        self.assertIsNone(r.snapshot())

    def test_raw_hidden_predicate_result_is_not_sent(self):
        r = PublicReplay(self.E, self.fixture['first'])
        before, after, action, seat = self.hades[1]
        step = r.record(before, after, dict(action, condition_false=True), seat)
        self.assertNotIn('condition_false', step['action'])
        self.assertTrue(step['action']['accept'])

    def test_payload_copy_and_bounded_history(self):
        r = self.recorded(self.hades)
        p = r.snapshot()
        p['anchor']['state']['players'][0]['hand'] = ['FORGED']
        self.assertIsNone(r.snapshot()['anchor']['state']['players'][0]['hand'])
        self.assertIsNone(self.recorded(self.hades, limit=2).snapshot())


if __name__ == '__main__':
    unittest.main()
