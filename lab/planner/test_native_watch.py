"""Spectator transport contracts: per-step play and visibility isolated from human games."""
from collections import Counter
from copy import deepcopy
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

from planner.native_play import NativeApp, NativePlayError, NativeTable
from planner.native_play_server import make_server
from planner.test_native_play import Descriptor, FakeRPC, catalog, configuration


class FakeWatchRPC:
    """Protocol fixture with one decision for each requested advance."""
    def __init__(self, descriptor):
        self.configuration = configuration(descriptor)
        self.binary_sha256 = 'spectator-native-hash'
        self.messages = []
        self.closed = False
        self.revision = -1
        self.strip_watch_flag = False
        self.expose_actions = False
        self.expose_deck_order = False

    def ask(self, message):
        self.messages.append(deepcopy(message))
        if message['type'] == 'new_game':
            self.game = message['game']
            self.hands = [[row['card'] for row in d for _ in range(row['count'])][:7]
                          for d in message['decks']]
            self.actor = message['first_player']
        elif message['type'] == 'advance':
            self.actor = 1 - self.actor
        else:
            raise AssertionError('A spectator must never submit a human choice')
        self.revision += 1
        players = [{'hand': list(hand), 'hand_size': 7, 'deck_size': 53,
                    'discard': [], 'board': []} for hand in self.hands]
        if self.expose_deck_order:
            players[0]['deck'] = ['hidden-order-must-not-leak']
        snapshot = {'native_engine': True, 'watch': not self.strip_watch_flag,
                    'watching': not self.strip_watch_flag, 'opening': self.revision < 2,
                    'actor': self.actor, 'winner': None, 'finished': False,
                    'observation': {'players': players},
                    'view': {'sides': [{'hand': 7, 'deck': 53}, {'hand': 7, 'deck': 53}]}}
        actions = [{'id': 8, 'kind': 'quest'}] if self.expose_actions else []
        moves = [] if message['type'] == 'new_game' else [{
            'seat': 1 - self.actor, 'kind': 'advance', 'text': 'One bot decision',
            'before': {'sides': [{'lore': 0}, {'lore': 0}]},
            'after': {'sides': [{'lore': 0}, {'lore': 0}]}}]
        return {'type': 'state', 'game': self.game, 'revision': self.revision,
                'snapshot': snapshot, 'actions': actions, 'moves': moves,
                'needs_advance': True, 'configuration': deepcopy(self.configuration)}

    def close(self):
        self.closed = True


def watch_catalog():
    result = catalog()
    rows = []
    for did, color in [('left', 'Amber'), ('right', 'Ruby')]:
        deck = [cid for cid in result.cards if color in cid][:15] * 4
        rows.append({'id': did, 'label': color + ' discovered deck', 'colors': [color],
                     'cards': result.count_deck(deck), 'origin': {'rank': len(rows) + 1}})
    result.discovery = lambda: deepcopy(rows)
    return result


class NativeWatchTests(unittest.TestCase):
    def setUp(self):
        self.selected = []
        def resolve(track):
            self.selected.append(track)
            return Descriptor()
        self.app = NativeApp(catalog=watch_catalog(), rpc_factory=FakeWatchRPC,
                             model_resolver=resolve)
        self.addCleanup(self.app.close)

    def create(self, **overrides):
        return self.app.create({'watch': True, 'left_deck': 'left', 'right_deck': 'right',
                                'model_track': 'cardnet', 'first': 'you', **overrides})

    def test_two_selected_decks_and_current_checkpoint_are_pinned_without_playing_ahead(self):
        _, table = self.create()
        self.assertEqual(self.selected, ['cardnet_air_g8'])
        expected = self.app.catalog.discovery()
        self.assertEqual(Counter(table.decks[0]),
                         Counter({c['id']: c['count'] for c in expected[0]['cards']}))
        self.assertEqual(Counter(table.decks[1]),
                         Counter({c['id']: c['count'] for c in expected[1]['cards']}))
        self.assertEqual(len(table.rpc.messages), 1)
        self.assertEqual(table.rpc.messages[0]['type'], 'new_game')
        self.assertIs(table.rpc.messages[0]['watch'], True)
        self.assertEqual(table.first, 0)

    def test_watch_rematch_keeps_both_decks_and_supports_swapping_first_player(self):
        gid, before = self.create(first='you')
        _, after = self.app.create({'rematch_of': gid, 'first': 'bot'})
        self.assertEqual(after.decks, before.decks)
        self.assertEqual(after.deck_origin, before.deck_origin)
        self.assertIs(after.snapshot()['watch'], True)
        self.assertEqual(after.model_track, 'cardnet')
        self.assertEqual(after.first, 1)
        self.assertEqual(before.first, 0)
        self.assertEqual(self.selected, ['cardnet_air_g8', 'cardnet_air_g8'])
        self.assertEqual(len(after.rpc.messages), 1)
        self.assertTrue(after.rpc.messages[0]['watch'])

    def test_spectator_sees_both_hands_and_public_lists_without_move_controls_or_draw_order(self):
        _, table = self.create()
        snap = table.snapshot()
        self.assertIs(snap['watch'], True)
        self.assertEqual(len(snap['observation']['players'][0]['hand']), 7)
        self.assertEqual(len(snap['observation']['players'][1]['hand']), 7)
        self.assertEqual(snap['actions'], [])
        self.assertEqual(len(snap['public_open_decklists']), 2)
        self.assertEqual(len(set(snap['names'])), 2)
        self.assertNotIn('You', snap['names'])
        self.assertNotIn('seed', snap)
        for player in snap['observation']['players']:
            self.assertNotIsInstance(player.get('deck'), list)
        self.assertFalse(snap['human_games_train_model'])

    def test_each_advance_is_explicit_and_stale_requests_do_not_reach_native_process(self):
        _, table = self.create()
        rpc = table.rpc
        table.command('advance', {'revision': 0})
        self.assertEqual(table.revision, 1)
        self.assertEqual([m['type'] for m in rpc.messages], ['new_game', 'advance'])
        with self.assertRaises(NativePlayError):
            table.command('advance', {'revision': 0})
        self.assertEqual(len(rpc.messages), 2)
        table.command('advance', {'revision': 1})
        self.assertEqual(table.revision, 2)
        self.assertEqual(len(rpc.messages), 3)

    def test_human_action_and_mulligan_requests_cannot_control_either_bot(self):
        _, table = self.create()
        for kind, values in [('mulligan', {'indices': []}), ('act', {'action': 8})]:
            before = len(table.rpc.messages)
            with self.assertRaises(NativePlayError):
                table.command(kind, {'revision': table.revision, **values})
            self.assertEqual(len(table.rpc.messages), before)

    def test_unknown_saved_deck_is_rejected_before_starting_a_native_process(self):
        for override in [{'left_deck': 'missing'}, {'right_deck': 'missing'}]:
            with self.assertRaises(NativePlayError):
                self.create(**override)
        self.assertEqual(self.app.games, {})

    def test_spectator_mode_requires_an_explicit_boolean_and_supported_model(self):
        for override in [{'watch': 'true'}, {'watch': 1}, {'model_track': 'training'}]:
            with self.assertRaises(NativePlayError):
                self.create(**override)
        self.assertEqual(self.app.games, {})

    def test_observation_mode_mismatch_private_actions_and_draw_order_fail_closed(self):
        for attribute in ['strip_watch_flag', 'expose_actions', 'expose_deck_order']:
            _, table = self.create()
            rpc = table.rpc
            setattr(rpc, attribute, True)
            with self.assertRaises(NativePlayError):
                table.command('advance', {'revision': table.revision})
            self.assertTrue(rpc.closed)
            self.assertIsNone(table.rpc)

    def test_human_game_cannot_be_upgraded_to_spectator_by_a_native_reply(self):
        cat = watch_catalog(); deck = [c for c in cat.cards if 'Amber' in c][:15] * 4
        table = NativeTable(cat, [deck, deck], 0, 'az_mirror', 'champion', {},
                            descriptor=Descriptor(), rpc_factory=FakeRPC)
        self.addCleanup(table.close)
        self.assertIsNone(table.snapshot()['observation']['players'][1]['hand'])
        rpc = table.rpc; original = rpc.ask
        def leak(message):
            reply = original(message)
            reply['snapshot']['watch'] = True
            reply['snapshot']['observation']['players'][1]['hand'] = ['MUST NOT LEAK']
            return reply
        rpc.ask = leak
        with self.assertRaises(NativePlayError):
            table.command('mulligan', {'revision': table.revision, 'indices': []})
        self.assertTrue(rpc.closed)


class NativeWatchHTTPTests(unittest.TestCase):
    def test_watch_health_step_and_close_lifecycle_and_human_close_protection(self):
        app = NativeApp(catalog=watch_catalog(), rpc_factory=FakeWatchRPC,
                        model_resolver=lambda track: Descriptor())
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'index.html').write_text('Watch table')
            server = make_server(app, 0, folder, cookie_name='test_watch_cookie')
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
            headers = {'Authorization': 'Bearer ' + app.key, 'Content-Type': 'application/json'}
            def request(method, route, body=None):
                connection.request(method, route, json.dumps(body) if body is not None else None, headers)
                response = connection.getresponse()
                return response.status, json.loads(response.read())
            try:
                status, health = request('GET', '/api/health')
                self.assertEqual(status, 200); self.assertTrue(health['watch_mode'])
                status, snap = request('POST', '/api/new', {'watch': True, 'left_deck': 'left',
                    'right_deck': 'right', 'model_track': 'cardnet', 'first': 'you'})
                self.assertEqual(status, 200)
                gid, rpc = snap['id'], app.games[snap['id']].rpc
                status, _ = request('POST', '/api/advance', {'id': gid, 'revision': 99})
                self.assertEqual(status, 409); self.assertEqual(len(rpc.messages), 1)
                status, snap = request('POST', '/api/advance', {'id': gid, 'revision': 0})
                self.assertEqual(status, 200); self.assertEqual(snap['revision'], 1)
                status, _ = request('POST', '/api/close', {'id': gid, 'revision': 1})
                self.assertEqual(status, 200); self.assertTrue(rpc.closed)
                self.assertNotIn(gid, app.games)
                status, _ = request('GET', '/api/table?id=' + gid)
                self.assertEqual(status, 404)
                # A separate human table must not be closed by the watch controls.
                app.rpc_factory = FakeRPC
                human_gid, human = app.create({'opponent': 'az_mirror', 'model_track': 'champion'})
                human_rpc = human.rpc
                status, _ = request('POST', '/api/close', {'id': human_gid, 'revision': 0})
                self.assertEqual(status, 400)
                self.assertIn(human_gid, app.games); self.assertFalse(human_rpc.closed)
            finally:
                connection.close(); server.shutdown(); server.server_close()
                worker.join(timeout=2); app.close()


if __name__ == '__main__':
    unittest.main()
