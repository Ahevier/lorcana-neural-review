"""Native session transport and privacy contracts; no training or real games."""
from collections import Counter
from copy import deepcopy
import http.client
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from planner.native_play import (NativeApp, NativeCatalog, NativePlayError, NativeTable,
                                 NativeRPC, COLORS, PROTOCOL, verify_configuration)
from planner.native_play_server import make_server


class Descriptor:
    label = 'Confirmed test checkpoint'
    checkpoint_id = 'test-net'
    def __init__(self, moves=2):
        self.moves = moves
    def verify(self):
        return {'checkpoint_id': self.checkpoint_id, 'model_sha256': 'net-hash',
                'weights_sha256': 'weights-hash', 'encoder_sha256': 'encoder-hash',
                'move_feature_version': self.moves, 'schema_id': 'schema', 'frozen_for_game': True}


def configuration(descriptor):
    return {'kind': 'az', 'referee': 'persistent-native-game', 'policy_mode': 'evaluation',
            'moves': descriptor.moves, 'schema_id': 'schema', 'noise': False,
            'redeal': 'known', 'mulligan': 'value:4,4,32', 'simulations': 64,
            'cpuct': 1.5, 'fpu': .2, 'memory_version': 'native-know/1',
            'net': {'sha256': 'net-hash'}, 'bin': {'sha256': 'weights-hash'},
            'encoder': {'sha256': 'encoder-hash'}}


class FakeRPC:
    def __init__(self, descriptor):
        self.configuration = configuration(descriptor)
        self.binary_sha256, self.closed, self.messages = 'native-hash', False, []
        self.revision = -1
        self.bad_private_hand = False
        self.bad_config = False
        self.bad_game = False
        self.bad_action_visibility = False

    def ask(self, message):
        self.messages.append(deepcopy(message))
        kind = message['type']
        if kind == 'new_game':
            self.game = message['game']
            self.hand = [row['card'] for row in message['decks'][0] for _ in range(row['count'])][:7]
            self.opening, self.actor, self.winner = True, 0, None
        elif kind == 'mulligan':
            self.opening, self.actor = False, 0
        elif kind == 'act':
            self.actor = 1
        elif kind == 'advance':
            self.actor, self.winner = 0, 1
        self.revision += 1
        actions = ([{'id': 7, 'kind': 'quest', 'label': 'Native legal choice', 'source_ref': 3}]
                   if not self.opening and self.actor == 0 and self.winner is None else [])
        if self.bad_action_visibility:
            actions = [{'id': 0, 'label': 'Would expose private bot action'}]
            self.actor = 1
        snapshot = {'native_engine': True, 'opening': self.opening, 'actor': self.actor,
                    'winner': self.winner, 'prompt': 'Native prompt',
                    'native_choice_context': 'human choice' if self.actor == 0 else 'private bot stage',
                    'observation': {'players': [
                        {'hand': self.hand, 'hand_size': 7, 'deck_size': 53, 'discard': [], 'board': []},
                        {'hand': ['MUST NOT LEAK'] if self.bad_private_hand else None,
                         'hand_size': 7, 'deck_size': 53, 'discard': [], 'board': []}]},
                    'view': {'sides': [{'hand': 7, 'deck': 53}, {'hand': 7, 'deck': 53}]}}
        config = deepcopy(self.configuration)
        if self.bad_config:
            config['net']['sha256'] = 'different'
        return {'type': 'state', 'game': 'wrong' if self.bad_game else self.game,
                'revision': self.revision, 'snapshot': snapshot, 'actions': actions,
                'configuration': config, 'moves': [{'seat': 0, 'kind': kind, 'text': kind,
                    'before': {'sides': [{'lore': 0}, {'lore': 0}]},
                    'after': {'sides': [{'lore': 0}, {'lore': 0}]}}],
                'bot_actions': [], 'needs_advance': self.actor == 1}

    def close(self):
        self.closed = True


def catalog():
    cards = {}
    for color in COLORS:
        for i in range(20):
            cid = f'card:{color}-{i}'
            cards[cid] = {'id': cid, 'label': f'{color} Card {i}', 'type': 'Character',
                          'colors': [color], 'cost': i % 5, 'inkable': True}
    return NativeCatalog({'definitions': cards, 'catalog_sha256': 'public-catalog',
                          'counts': {'executable_cards': len(cards)}}, images={})


class NativeTableTests(unittest.TestCase):
    def setUp(self):
        self.catalog = catalog()
        self.deck = [c for c in self.catalog.cards if 'Amber' in c][:15] * 4

    def table(self):
        table = NativeTable(self.catalog, [self.deck, self.deck], 0, 'az_mirror', 'champion',
                            {'kind': 'mirror'}, descriptor=Descriptor(), rpc_factory=FakeRPC, seed=19)
        self.addCleanup(table.close)
        return table

    def test_same_process_owns_mulligan_action_and_bot_advance_with_revision_guard(self):
        table = self.table()
        rpc = table.rpc
        table.command('mulligan', {'revision': 0, 'indices': [0, 2]})
        self.assertEqual(rpc.messages[-1]['put_back'], [0, 2])
        with self.assertRaisesRegex(NativePlayError, 'changed'):
            table.command('act', {'revision': True, 'action': 7})
        table.command('act', {'revision': 1, 'action': 7})
        with self.assertRaisesRegex(NativePlayError, 'changed'):
            table.command('advance', {'revision': 1})
        table.command('advance', {'revision': 2})
        self.assertIsNone(table.rpc)
        self.assertTrue(rpc.closed)
        self.assertEqual([m['type'] for m in rpc.messages], ['new_game', 'mulligan', 'act', 'advance'])
        self.assertEqual(len({m['game'] for m in rpc.messages}), 1)

    def test_snapshot_contains_counts_public_lists_and_pinned_model_but_no_seed_or_bot_hand(self):
        table = self.table()
        snapshot = table.snapshot()
        self.assertIsNone(snapshot['observation']['players'][1]['hand'])
        self.assertNotIn('seed', snapshot)
        self.assertEqual(len(snapshot['public_open_decklists']), 2)
        self.assertEqual(sum(c['count'] for c in snapshot['public_open_decklists'][0]['cards']), 60)
        self.assertEqual(snapshot['opponent']['native_binary_sha256'], 'native-hash')
        self.assertEqual(snapshot['opponent']['memory_version'], 'native-know/1')
        self.assertFalse(snapshot['human_games_train_model'])
        self.assertTrue(snapshot['opponent']['frozen_for_game'])
        self.assertEqual(snapshot['mode'], 'az_mirror')
        self.assertEqual(snapshot['names'], ['You', 'test-net'])
        self.assertEqual(snapshot['first_player'], 0)
        self.assertEqual(snapshot['move_count'], 1)
        self.assertFalse(snapshot['budget_exhausted'])
        self.assertEqual(snapshot['moves'][0]['lore_delta'], [0, 0])

    def test_native_bot_hand_or_bot_legal_action_exposure_closes_without_fallback(self):
        for attribute in ('bad_private_hand', 'bad_action_visibility'):
            table = self.table()
            rpc = table.rpc
            setattr(rpc, attribute, True)
            with self.assertRaisesRegex(NativePlayError, 'observation boundary|private legal actions'):
                table.command('mulligan', {'revision': 0, 'indices': []})
            self.assertTrue(rpc.closed)
            self.assertIsNone(table.rpc)
            self.assertIn('No replacement', table.error)
        table = self.table()
        self.assertEqual(table.snapshot()['native_choice_context'], 'human choice')
        table.command('mulligan', {'revision': 0, 'indices': []})
        snapshot = table.command('act', {'revision': 1, 'action': 7})
        self.assertEqual(snapshot['actor'], 1)
        self.assertIsNone(snapshot['native_choice_context'])
        # Presentation does not change the retained native reply or game.
        self.assertEqual(table._state['native_choice_context'], 'private bot stage')

    def test_changed_identity_or_wrong_game_response_is_rejected(self):
        for attribute in ('bad_config', 'bad_game'):
            table = self.table()
            rpc = table.rpc
            setattr(rpc, attribute, True)
            with self.assertRaises(NativePlayError):
                table.command('mulligan', {'revision': 0, 'indices': []})
            self.assertTrue(rpc.closed)

    def test_only_native_legal_id_is_forwarded_not_an_old_index_guess(self):
        table = self.table()
        table.command('mulligan', {'revision': 0, 'indices': []})
        before = len(table.rpc.messages)
        with self.assertRaisesRegex(NativePlayError, 'currently legal'):
            table.command('act', {'revision': 1, 'action': 0})
        self.assertEqual(len(table.rpc.messages), before)
        table.command('act', {'revision': 1, 'action': 7})
        self.assertEqual(table.rpc.messages[-1]['action'], 7)

    def test_name_translation_does_not_rewrite_labels_text_or_public_uids(self):
        name = self.catalog.cards[self.deck[0]]['label']
        data = {'label': name, 'text': name, 'card': name, 'source_ref': 42,
                'hand': [name], 'under_cards': [None, name], 'deck_top': name,
                'shown_deck': [name], 'shown_hand': [name], 'shown_ink': [name],
                'about_card': name, 'aux_card': name,
                'observed_knowledge': [{'owner': 1, 'zone': 'floating', 'zones': 3, 'card': name}]}
        translated = self.catalog.translate(data)
        self.assertEqual(translated['card'], self.deck[0])
        self.assertEqual(translated['hand'], [self.deck[0]])
        self.assertEqual(translated['under_cards'], [None, self.deck[0]])
        self.assertEqual(translated['label'], name)
        self.assertEqual(translated['text'], name)
        self.assertEqual(translated['source_ref'], 42)
        for field in ('shown_deck', 'shown_hand', 'shown_ink'):
            self.assertEqual(translated[field], [self.deck[0]])
        self.assertEqual(translated['about_card'], self.deck[0])
        self.assertEqual(translated['aux_card'], self.deck[0])
        self.assertEqual(translated['observed_knowledge'][0]['card'], self.deck[0])

    def test_configuration_requires_exact_moves_hashes_and_evaluation_settings(self):
        for key, value in [('moves', 4), ('noise', True), ('redeal', 'legacy'), ('policy_mode', 'training'), ('kind', 'cardnet')]:
            conf = configuration(Descriptor())
            conf[key] = value
            with self.assertRaises(NativePlayError):
                verify_configuration(conf, Descriptor())

    def test_cardnet_requires_the_trained_reader_and_table_with_residual_on(self):
        descriptor = Descriptor(4)
        expected = {**descriptor.verify(), 'kind': 'cardnet', 'reader': 'parts',
                    'residual': 'on', 'tokens_sha256': 'token-hash', 'graph_sha256': 'graph-hash',
                    'parts_sha256': 'parts-hash', 'cpuct': .75}
        descriptor.verify = lambda: deepcopy(expected)
        conf = {**configuration(descriptor), 'kind': 'cardnet', 'reader': 'parts',
                'residual': 'on', 'tokens_sha256': 'token-hash', 'graph_sha256': 'graph-hash',
                    'parts_sha256': 'parts-hash', 'cpuct': .75}
        verify_configuration(conf, descriptor)
        for key, value in [('reader', 'tokens'), ('residual', 'off'),
                           ('tokens_sha256', 'wrong'), ('graph_sha256', 'wrong'), ('parts_sha256', 'wrong')]:
            with self.assertRaisesRegex(NativePlayError, 'card meanings'):
                verify_configuration({**conf, key: value}, descriptor)

    def test_cardnet_uses_its_local_binary_and_overrides_inherited_diagnostic_switch(self):
        descriptor = Descriptor(4)
        expected = {**descriptor.verify(), 'kind': 'cardnet', 'reader': 'parts',
                    'residual': 'on', 'tokens_sha256': 'token-hash', 'graph_sha256': 'graph-hash',
                    'parts_sha256': 'parts-hash', 'cpuct': .75}
        conf = {**configuration(descriptor), 'kind': 'cardnet', 'reader': 'parts',
                'residual': 'on', 'tokens_sha256': 'token-hash', 'graph_sha256': 'graph-hash',
                    'parts_sha256': 'parts-hash', 'cpuct': .75}
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder, 'native-cardnet')
            binary.write_bytes(b'local-binary')
            chosen = SimpleNamespace(kind='cardnet', cpuct=.75, model=Path(folder, 'net.json'),
                encoder=Path(folder, 'encoder.json'), verify=lambda: deepcopy(expected))
            proc = MagicMock()
            proc.stdin = io.StringIO()
            proc.stdout = io.StringIO(json.dumps({'type': 'hello', 'protocol': PROTOCOL,
                                                  'configuration': conf}) + '\n')
            proc.poll.return_value = None
            with patch('planner.native_play.CARDNET_BINARY', binary), \
                    patch('planner.native_play.subprocess.Popen', return_value=proc) as popen, \
                    patch.dict('os.environ', {'CARDNET_RESIDUAL': 'off'}):
                rpc = NativeRPC(chosen)
                try:
                    self.assertEqual(popen.call_args.args[0][0], str(binary))
                    self.assertEqual(popen.call_args.kwargs['env']['CARDNET_RESIDUAL'], 'on')
                    self.assertIn(str(chosen.model), popen.call_args.args[0])
                    self.assertEqual(popen.call_args.args[0][popen.call_args.args[0].index('--az-cpuct') + 1], '0.75')
                finally:
                    rpc.close()

    def test_native_terminal_guard_without_winner_closes_process_without_fabricating_winner(self):
        table = self.table()
        rpc = table.rpc
        original = rpc.ask
        def guarded(message):
            reply = original(message)
            if message['type'] == 'advance':
                reply['snapshot'].update(winner=None, finished=True, outcome='guard_stop')
            return reply
        rpc.ask = guarded
        table.command('mulligan', {'revision': 0, 'indices': []})
        table.command('act', {'revision': 1, 'action': 7})
        snapshot = table.command('advance', {'revision': 2})
        self.assertTrue(rpc.closed)
        self.assertIsNone(snapshot['winner'])
        self.assertTrue(snapshot['finished'])
        self.assertTrue(snapshot['budget_exhausted'])
        self.assertIn('safety guard', snapshot['error'])


class NativeAppTests(unittest.TestCase):
    def setUp(self):
        self.selected = []
        def resolve(track):
            self.selected.append(track)
            return Descriptor(4 if track == 't11_experimental' else 2)
        self.app = NativeApp(catalog=catalog(), rpc_factory=FakeRPC, model_resolver=resolve)
        self.addCleanup(self.app.close)

    def test_both_model_tracks_and_independent_random_decks(self):
        _, table = self.app.create({'model_track': 'training', 'opponent': 'az_random', 'colors': ['Amber', 'Ruby']})
        self.assertEqual(self.selected, ['t11_experimental'])
        self.assertEqual(table.snapshot()['opponent']['move_feature_version'], 4)
        self.assertNotEqual(Counter(table.decks[0]), Counter(table.decks[1]))
        self.assertEqual(table.model_track, 'training')

    def test_new_games_default_to_cardnet_without_changing_existing_tracks(self):
        _, table = self.app.create({'opponent': 'az_mirror'})
        self.assertEqual(self.selected, ['cardnet_air_g8'])
        self.assertEqual(table.model_track, 'cardnet')

    def test_historical_cardnet_remains_an_explicit_choice(self):
        self.app.create({'model_track': 'cardnet_t39_d', 'opponent': 'az_mirror'})
        self.assertEqual(self.selected, ['cardnet_t39_d'])

    def test_rematch_keeps_both_lists_and_track_while_resolving_a_new_frozen_descriptor(self):
        gid, before = self.app.create({'model_track': 'training', 'opponent': 'az_random'})
        _, after = self.app.create({'rematch_of': gid})
        self.assertEqual(before.decks, after.decks)
        self.assertEqual(after.model_track, 'training')
        self.assertEqual(self.selected, ['t11_experimental', 't11_experimental'])

    def test_mirror_uses_exact_pasted_list_and_invalid_modes_do_not_start_native(self):
        deck = [c for c in self.app.catalog.cards if 'Amber' in c][:15] * 4
        text = '\n'.join(f'{n} {self.app.catalog.cards[c]["label"]}' for c, n in Counter(deck).items())
        _, table = self.app.create({'opponent': 'az_mirror', 'deck': text})
        self.assertEqual(Counter(table.decks[0]), Counter(deck))
        self.assertEqual(table.decks[0], table.decks[1])
        for payload in ({'model_track': 'latest_file'}, {'opponent': 'legacy_fallback'},
                        {'opponent': 'az_discovery', 'discovery_deck': 'missing'}):
            with self.assertRaises(NativePlayError):
                self.app.create(payload)

    def test_python_does_not_override_native_card_text_deckbuilding_limits(self):
        # This is a transport assertion, not a claim that this synthetic list
        # is legal: authoritative validation belongs to the native process.
        cid = next(iter(self.app.catalog.cards))
        name = self.app.catalog.cards[cid]['label']
        _, table = self.app.create({'opponent': 'az_mirror', 'deck': '60 ' + name})
        self.assertEqual(table.rpc.messages[0]['decks'][0], [{'card': name, 'count': 60}])


class NativeHTTPTests(unittest.TestCase):
    def test_new_service_cookie_does_not_replace_legacy_cookie(self):
        app = NativeApp(catalog=catalog())
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'index.html').write_text('Champion table')
            server = make_server(app, 0, folder, cookie_name='native_table_access_8774')
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
                connection.request('GET', '/', headers={'Cookie': 'native_table_access=legacy-session'})
                response = connection.getresponse(); response.read()
                self.assertEqual(response.status, 303)
                cookie = response.getheader('Set-Cookie')
                self.assertTrue(cookie.startswith('native_table_access_8774='))
                self.assertNotIn('native_table_access=', cookie)
                connection.request('GET', '/api/health', headers={
                    'Cookie': 'native_table_access=legacy-session; native_table_access_8774=' + app.key})
                response = connection.getresponse(); response.read()
                self.assertEqual(response.status, 200)
                connection.close()
            finally:
                server.shutdown(); server.server_close(); worker.join(2); app.close()

    def test_actual_http_stale_revision_rejected_before_rpc_and_cookie_is_separate(self):
        app = NativeApp(catalog=catalog(), rpc_factory=FakeRPC, model_resolver=lambda track: Descriptor())
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'index.html').write_text('Native preview')
            server = make_server(app, 0, folder)
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
                connection.request('GET', '/api/models')
                response = connection.getresponse(); response.read()
                self.assertEqual(response.status, 403)
                headers = {'Authorization': 'Bearer ' + app.key, 'Content-Type': 'application/json'}
                connection.request('POST', '/api/new', json.dumps({'opponent': 'az_mirror'}), headers)
                response = connection.getresponse(); created = json.loads(response.read())
                self.assertEqual(response.status, 200)
                gid = created['id']; rpc = app.games[gid].rpc
                connection.request('POST', '/api/mulligan', json.dumps({'id': gid, 'revision': 99, 'indices': []}), headers)
                response = connection.getresponse(); response.read()
                self.assertEqual(response.status, 409)
                self.assertEqual(len(rpc.messages), 1)
                connection.request('POST', '/api/mulligan', json.dumps({'id': gid, 'revision': 0, 'indices': []}), headers)
                response = connection.getresponse(); result = json.loads(response.read())
                self.assertEqual(response.status, 200)
                self.assertEqual(result['revision'], 1)
                connection.close()
            finally:
                server.shutdown(); server.server_close(); worker.join(timeout=2); app.close()


if __name__ == '__main__':
    unittest.main()
