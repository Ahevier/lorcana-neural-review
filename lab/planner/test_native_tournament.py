"""Tournament lists are a separate watch source, never discovery rankings."""
from collections import Counter
from copy import deepcopy
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

from planner.native_play import NativeApp, NativeCatalog, NativePlayError
from planner.native_play_server import make_server
from planner.test_native_play import Descriptor, catalog
from planner.test_native_watch import FakeWatchRPC, watch_catalog


def tournament_row(cat):
    amber = [c for c in cat.cards if 'Amber' in c][:8]
    sapphire = [c for c in cat.cards if 'Sapphire' in c][:7]
    return {'id': 'tournament:collected-1', 'label': 'Tournament · Amber/Sapphire · Ada',
            'cards': cat.count_deck((amber + sapphire) * 4),
            'origin': {'kind': 'tournament', 'player': 'Ada',
                       'event': 'Collected event', 'placing': 2,
                       'source_url': 'https://inkdecks.com/lorcana-metagame/deck-collected-1'}}


class NativeTournamentBankTests(unittest.TestCase):
    def setUp(self):
        self.cat = catalog()

    def load_bank(self, bank):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, 'tournament.json')
            path.write_text(json.dumps(bank))
            return self.cat.tournament(path)

    def bank(self):
        return {'schema': 'lorcana-play-tournament-decks/1',
                'decks': [tournament_row(self.cat)]}

    def test_loaded_tournament_preserves_cards_and_provenance_without_discovery_rank(self):
        original = self.bank()['decks'][0]
        rows = self.load_bank(self.bank())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['id'], original['id'])
        self.assertEqual(rows[0]['cards'], original['cards'])
        self.assertEqual(set(rows[0]['colors']), {'Amber', 'Sapphire'})
        for key, value in original['origin'].items():
            self.assertEqual(rows[0]['origin'][key], value)
        self.assertNotIn('rank', rows[0]['origin'])
        self.assertNotIn('score', rows[0]['origin'])
        self.assertNotIn('recorded_score', rows[0]['origin'])

    def test_invalid_schema_unknown_card_counts_and_duplicate_card_rows_are_rejected(self):
        cases = []
        wrong_schema = self.bank(); wrong_schema['schema'] = 'discovery/1'; cases.append(wrong_schema)
        missing = self.bank(); missing['decks'][0]['cards'][0]['id'] = 'card:unknown'; cases.append(missing)
        short = self.bank(); short['decks'][0]['cards'][0]['count'] = 3; cases.append(short)
        boolean = self.bank(); boolean['decks'][0]['cards'][0]['count'] = True; cases.append(boolean)
        fractional = self.bank(); fractional['decks'][0]['cards'][0]['count'] = 4.0; cases.append(fractional)
        duplicate = self.bank()
        duplicate['decks'][0]['cards'][0]['count'] = 2
        duplicate['decks'][0]['cards'].append(deepcopy(duplicate['decks'][0]['cards'][0]))
        cases.append(duplicate)
        for invalid in cases:
            with self.subTest(bank=invalid), self.assertRaises(NativePlayError):
                self.load_bank(invalid)


class NativeTournamentWatchTests(unittest.TestCase):
    def setUp(self):
        self.cat = watch_catalog()
        self.row = tournament_row(self.cat)
        self.cat.tournament = lambda: [deepcopy(self.row)]
        self.app = NativeApp(catalog=self.cat, rpc_factory=FakeWatchRPC,
                             model_resolver=lambda _: Descriptor())
        self.addCleanup(self.app.close)

    def create(self, **overrides):
        return self.app.create({'watch': True, 'left_deck': 'left',
                                'right_deck': self.row['id'], 'first': 'you', **overrides})

    def test_watch_sources_remain_separate_and_do_not_change_discovery_choices(self):
        bank = self.cat.watch_decks()
        self.assertEqual([d['id'] for d in bank['discovered']], ['left', 'right'])
        self.assertEqual([d['id'] for d in bank['tournament']], [self.row['id']])
        self.assertEqual([d['id'] for d in self.cat.discovery()], ['left', 'right'])

    def test_evolved_versus_tournament_uses_exact_lists_and_preserves_both_origins(self):
        _, table = self.create()
        expected = self.cat.discovery()[0]
        for actual, row in zip(table.decks, [expected, self.row]):
            self.assertEqual(Counter(actual), Counter({c['id']: c['count'] for c in row['cards']}))
        origins = table.snapshot()['deck_origins']
        self.assertEqual(origins[0]['deck_id'], 'left')
        self.assertEqual(origins[1]['deck_id'], self.row['id'])
        self.assertEqual(origins[1]['kind'], 'tournament')
        self.assertEqual(origins[1]['source_url'], self.row['origin']['source_url'])
        self.assertEqual(len(table.rpc.messages), 1)
        self.assertTrue(table.snapshot()['watch'])

    def test_tournament_may_be_selected_on_either_side_and_survives_rematch(self):
        gid, first = self.create(left_deck=self.row['id'], right_deck='right')
        _, second = self.app.create({'rematch_of': gid, 'first': 'bot'})
        self.assertEqual(second.decks, first.decks)
        self.assertEqual(second.deck_origin, first.deck_origin)
        self.assertEqual(second.first, 1)
        self.assertTrue(second.snapshot()['watch'])

    def test_human_discovery_mode_cannot_silently_use_tournament_as_an_evolved_deck(self):
        with self.assertRaises(NativePlayError):
            self.app.create({'opponent': 'az_discovery', 'model_track': 'cardnet',
                             'discovery_deck': self.row['id'], 'colors': ['Amber', 'Sapphire']})
        self.assertEqual(self.app.games, {})

    def test_http_watch_bank_has_distinct_sources_while_discovery_endpoint_is_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, 'index.html').write_text('Watch table')
            server = make_server(self.app, 0, directory, cookie_name='test_tournament_cookie')
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
            headers = {'Authorization': 'Bearer ' + self.app.key}
            try:
                connection.request('GET', '/api/watch-decks', headers=headers)
                response = connection.getresponse(); data = json.loads(response.read())
                self.assertEqual(response.status, 200)
                self.assertEqual([d['id'] for d in data['discovered']], ['left', 'right'])
                self.assertEqual([d['id'] for d in data['tournament']], [self.row['id']])
                connection.request('GET', '/api/discovery-decks', headers=headers)
                response = connection.getresponse(); data = json.loads(response.read())
                self.assertEqual(response.status, 200)
                self.assertEqual([d['id'] for d in data['decks']], ['left', 'right'])
            finally:
                connection.close(); server.shutdown(); server.server_close(); worker.join(2)


if __name__ == '__main__':
    unittest.main()
