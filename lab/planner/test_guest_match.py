"""Checks for planner/guest_match.py: one real game against the stand-in guest, through the protocol.

  python3 -B -m unittest planner.test_guest_match -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

from planner import ROOT


class GuestMatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from planner.guest_match import Guest, home_spec, make_jobs, play_one
        raw = json.loads((ROOT / 'planner/data/eval-decks-8.json').read_text())
        decks = [d['deck'] if isinstance(d, dict) else d for d in raw]
        cls.job = make_jobs(decks, 1, 0, 1)[0]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'transcript.jsonl'
            guest = Guest([sys.executable, '-B', str(ROOT / 'planner/guest_random.py'), '--mulligan', '--seed', '5'],
                          30, transcript=str(path))
            try:
                cls.row = play_one(guest, cls.job, home_spec('random'), 30)
            finally:
                guest.close()
            cls.log = [json.loads(line) for line in path.open()]
        cls.sent = [r['message'] for r in cls.log if r['dir'] == 'to_guest']

    def test_game_completes(self):
        self.assertEqual(self.row['status'], 'completed')
        self.assertIn(self.row['guest_won'], (0, 1))
        self.assertEqual([m['type'] for m in self.sent][:2], ['hello', 'game_start'])
        self.assertEqual(self.sent[-1]['type'], 'bye')

    def test_every_move_reaches_the_guest(self):
        seen = sum(len(m.get('moves', [])) for m in self.sent)
        self.assertEqual(seen, self.row['actions'])

    def test_decision_numbers_and_ids(self):
        decisions = [m for m in self.sent if m['type'] == 'decide']
        self.assertEqual([m['decision'] for m in decisions], list(range(1, len(decisions) + 1)))
        for m in decisions:
            self.assertEqual([a['id'] for a in m['actions']], list(range(len(m['actions']))))

    def test_hidden_cards_stay_hidden(self):
        for m in self.sent:
            state = m.get('state')
            if not state:
                continue
            me, other = m['you'], 1 - m['you']
            self.assertIsNone(state['players'][other]['hand'])
            self.assertNotIn('card:', json.dumps(m))            # engine ids never leak; names only
            for move in m.get('moves', []):
                for ev in move['events']:
                    if ev.get('player') == other and ev.get('uid') is None and ev['event'] in ('draw', 'inked'):
                        self.assertNotIn('card', ev)

    def test_seats_and_decks_match_the_job(self):
        start = next(m for m in self.sent if m['type'] == 'game_start')
        self.assertEqual(start['you'], self.job['guest_seat'])
        self.assertEqual(start['first_player'], self.job['start'])
        self.assertEqual([sum(c['count'] for c in d) for d in start['decks']], [60, 60])

    def test_added_fields_are_present(self):
        plays = 0
        for m in self.sent:
            if m['type'] != 'decide':
                continue
            self.assertIn('global_effects', m['state'])
            for p in m['state']['players']:
                for b in p['board']:
                    self.assertIsInstance(b['restricted'], list)
                    self.assertIsInstance(b['lasting_effects'], list)
            for a in m['actions']:
                if a['kind'] == 'play':
                    plays += 1
                    self.assertIsInstance(a['payment']['ready_ink'], int)
        self.assertGreater(plays, 0)


class LastingEffectsTest(unittest.TestCase):
    """A restriction that starts later must be visible in `state` (Dr. Hamsterviel's case)."""

    def setUp(self):
        from planner.match import engine_and_cards
        from planner.guest_match import state_view
        self.E, _ = engine_and_cards()
        self.view = state_view
        self.by = {c['label']: cid for cid, c in self.E.cards.items()}

    def test_next_turn_restriction(self):
        E = self.E
        s = E.scenario(boards=[[self.by['Baloo - Friend and Guardian']], [self.by['Dr. Hamsterviel - Infamous Scientist']]])
        s.active, s.turn = 1, 1                       # applied on the opponent's turn ...
        _, baloo = E.find(s, 1)
        E.add_timed(s, 1, baloo, {'duration': 'next_start', 'restrictions': {'challenge': True}})
        s.turn, s.active = 2, 0                       # ... and binding on Baloo's next turn
        b = self.view(E, s, 0, 1)['players'][0]['board'][0]
        self.assertFalse(b['no_challenge'])            # the old flag never showed it
        self.assertEqual(b['restricted'], ['challenge'])
        effect = b['lasting_effects'][0]
        self.assertEqual((effect['restrictions'], effect['active_now'], effect['applied_by']), (['challenge'], True, 1))
        self.assertEqual(effect['until'], {'turn': 3, 'phase': 'start'})

    def test_card_text_restriction(self):
        s = self.E.scenario(boards=[[self.by['Chief Powhatan - Protective Leader']], []])
        b = self.view(self.E, s, 0, 0)['players'][0]['board'][0]
        self.assertEqual(b['restricted'], ['challenge'])       # "This character can't challenge."
        self.assertEqual(b['lasting_effects'], [])


class TurnStateTest(unittest.TestCase):
    """Turn state a rebuilt position needs (added Nov 17, night): limited abilities used this turn,
    this turn's events, player-level timed effects and `played_with_drop`."""

    def setUp(self):
        from planner.match import engine_and_cards
        from planner.guest_match import state_view
        self.E, _ = engine_and_cards()
        self.view = state_view
        self.by = {c['label']: cid for cid, c in self.E.cards.items()}

    def test_used_once_per_turn_ability(self):
        E = self.E
        s = E.scenario(boards=[[self.by['Rapunzel - Escaping the Tower']], []])
        b = self.view(E, s, 0, 0)['players'][0]['board'][0]
        self.assertEqual(b['used_this_turn'], [])
        _, rapunzel = E.find(s, 1)
        effect = E.abilities(s, rapunzel)[0]
        s.resolved_counts[E.ability_limit_key(s, effect, 1, instance=rapunzel.card.instance)] = 1
        used = self.view(E, s, 0, 0)['players'][0]['board'][0]['used_this_turn']
        self.assertEqual([(u['kind'], u['index'], u['uses']) for u in used], [('ability', 0, 1)])
        self.assertTrue(used[0]['text'].startswith('THE CALL OF ADVENTURE'))

    def test_turn_history_hides_the_other_players_hidden_cards(self):
        E = self.E
        s = E.scenario(boards=[[self.by['Baloo - Delivery Pilot']], []])
        E._emit(s, 'gain_drop', 0, amount=1)
        s.history.append({'event': 'inkwell_entered', 'player': 1, 'uid': None, 'turn': s.turn,
                          'card': self.by['Baloo - Delivery Pilot']})
        mine = self.view(E, s, 0, 0)['turn_history']
        self.assertIn({'event': 'gain_drop', 'player': 0}, mine)
        self.assertIn({'event': 'inkwell_entered', 'player': 1}, mine)           # their card, unnamed
        theirs = self.view(E, s, 1, 0)['turn_history']
        self.assertIn({'event': 'inkwell_entered', 'player': 1, 'card': 'Baloo - Delivery Pilot'}, theirs)

    def test_turn_history_says_who_removed_the_damage(self):
        """A `healed` event belongs to the healed character's player; `by_owner` is who removed the
        damage (Isabela Madrigal - Such a Lovely Voice: "if you removed 1 or more damage from one of
        your characters this turn")."""
        E = self.E
        s = E.scenario(boards=[[self.by['Baloo - Delivery Pilot']], []])
        _, baloo = E.find(s, 1)
        E._emit(s, 'healed', 0, baloo, amount=1, by_owner=1)
        healed = [ev for ev in self.view(E, s, 0, 0)['turn_history'] if ev['event'] == 'healed']
        self.assertEqual([(ev['player'], ev['by_owner']) for ev in healed], [(0, 1)])

    def test_player_effects_and_played_with_drop(self):
        E = self.E
        s = E.scenario(hands=[[self.by['Card Advantage']], []], boards=[[self.by['Baloo - Delivery Pilot']], []])
        s.timed.append({'target': None, 'owner': 1, 'play_forbidden': True, 'filter': {'type': 'Action'},
                        'expires_phase': 'start', 'expires_turn': 3})
        s.timed.append({'target': None, 'owner': 0, 'payment_modifier': True, 'filter': {'type': 'Character'},
                        'amount': 1, 'shift_only': False, 'expires_phase': 'end', 'expires_turn': 1})
        _, baloo = E.find(s, 1)
        baloo.played_with_drop = True
        view = self.view(E, s, 0, 0)
        forbid, discount = view['player_effects']
        self.assertEqual((forbid['kind'], forbid['applied_by'], forbid['cards']), ('play_forbidden', 1, ['Card Advantage']))
        self.assertEqual(forbid['until'], {'turn': 3, 'phase': 'start'})
        self.assertEqual((discount['kind'], discount['player'], discount['amount'], discount['cards']),
                         ('payment_modifier', 0, 1, ['Baloo - Delivery Pilot']))
        self.assertTrue(view['players'][0]['board'][0]['played_with_drop'])


if __name__ == '__main__':
    unittest.main()
