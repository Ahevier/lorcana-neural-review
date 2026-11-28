"""Human play must use isolated, observation-only checkpoint copies."""
from copy import deepcopy
import hashlib
import http.client
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest

from server import App, actor
from checkpoint_server import CheckpointApp, CheckpointLibrary, CheckpointHandler, prepare_assets
from experiment_models import public_cards
from neural_training import NeuralPilotV2
from training_window import ObjectStore, write


class FakePilot:
    def __init__(self):
        self.views = []

    def choose(self, view):
        self.views.append(deepcopy(view))
        return next((i for i, action in enumerate(view['legal_actions']) if action['kind'] == 'end'), 0)

    def update(self, *args, **kwargs):
        raise AssertionError('Human play must never train a pilot.')


class FakeLibrary:
    def __init__(self, deck):
        self.deck = deck
        self.version = 1
        self.loads = 0

    def load(self, track):
        self.loads += 1
        return FakePilot(), list(self.deck), {
            'track': track, 'label': 'Test '+track,
            'checkpoint_id': str(self.version), 'training_games': 12,
            'loaded_at_unix': 1, 'frozen_for_game': True,
            'human_games_train_model': False,
        }


class CheckpointPlayChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = App()
        _, table = cls.base.create({'colors': ['Amber', 'Amethyst']})
        cls.deck = table.decks[1]

    def app(self):
        return CheckpointApp(FakeLibrary(self.deck))

    def table(self):
        app = self.app()
        _, table = app.create({'opponent': 'neural', 'colors': ['Amber', 'Amethyst']})
        return table

    def test_checkpoint_refreshes_for_new_game_and_stays_frozen_in_existing_game(self):
        app = self.app()
        _, first = app.create({'opponent': 'neural'})
        app.library.version = 2
        self.assertEqual(first.snapshot()['opponent']['checkpoint_id'], '1')
        self.assertEqual(app.library.loads, 1)
        _, second = app.create({'opponent': 'neural'})
        self.assertEqual(second.snapshot()['opponent']['checkpoint_id'], '2')
        self.assertEqual(app.library.loads, 2)
        self.assertEqual(first.decks[1], self.deck)

    def test_bot_gets_its_observation_without_human_hand_seed_or_deck_order(self):
        table = self.table()
        table.opening = False
        table.state.active = 1
        actions = table.engine.legal_actions(table.state)
        action = table.bot_action(actions)
        self.assertIn(action, actions)
        view = table.pilot.views[-1]
        self.assertEqual(view['seat'], 1)
        self.assertIsNone(view['observation']['players'][0]['hand'])
        self.assertIsInstance(view['observation']['players'][1]['hand'], list)
        self.assertNotIn('seed', view)
        self.assertNotIn('decks', view)
        for player in view['observation']['players']:
            self.assertNotIn('deck', player)

    def test_human_private_action_indices_are_not_in_bot_history(self):
        table = self.table()
        table.opening = False
        actions = table.engine.legal_actions(table.state)
        ink = next(action for action in actions if action['kind'] == 'ink')
        table.apply(ink, 0)
        record = table.bot_history[-1]
        self.assertEqual(record['seat'], 0)
        self.assertEqual(record['action']['kind'], 'ink')
        self.assertNotIn('index', record['action'])

    def test_private_bot_hand_choices_do_not_reveal_names_in_human_log(self):
        table = self.table()
        table.opening = False
        table.state.active = 1
        action = next(a for a in table.engine.legal_actions(table.state) if a['kind'] == 'ink')
        label = table.engine.cards[table.state.players[1].hand[action['index']]]['label']
        table.apply(action, 1)
        self.assertNotIn(label, table.log[-1]['text'])
        self.assertIsNone(table.snapshot()['observation']['players'][1]['hand'])

    def test_checkpoint_match_has_no_undo_or_training_updates(self):
        table = self.table()
        table.opening = False
        table.checkpoint()
        self.assertFalse(table.snapshot()['can_undo'])
        table.state.active = 1
        table.apply(table.bot_action(table.engine.legal_actions(table.state)), 1)
        self.assertFalse(table.undo)

    def test_switch_is_not_restored_or_given_training_model_access(self):
        library = CheckpointLibrary(self.base.engine, '/definitely/not/a/training/pointer')
        with self.assertRaisesRegex(ValueError, 'Choose'):
            library.load('switch')

    def test_real_neural_checkpoint_is_cloned_without_writing_training_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root/'training/neural'
            store = ObjectStore(source/'objects')
            pilot = NeuralPilotV2(public_cards(self.base.engine.catalog), self.deck, seed=17)
            ref = store.pack_snapshot(pilot.snapshot())
            write(source/'state.json.gz', {'learner_ref': ref, 'catalog_sha256': self.base.engine.catalog['catalog_sha256'],
                                         'counts': {'completed': 0}}, True)
            pointer = root/'active.json'
            pointer.write_text(json.dumps({'output': str(root/'training')}))
            hashes = lambda: {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in root.rglob('*') if p.is_file()}
            before = hashes()
            clone, deck, info = CheckpointLibrary(self.base.engine, pointer).load('neural')
            self.assertEqual(deck, sorted(self.deck))
            self.assertEqual(clone.snapshot()['residual_params'], pilot.snapshot()['residual_params'])
            self.assertTrue(info['frozen_for_game'])
            self.assertEqual(before, hashes())

    def test_standalone_assets_do_not_embed_worker_or_management_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            prepare_assets(directory)
            text = (Path(directory)/'app.js').read_text()
            self.assertIn('window.PlaytestBackend=null;', text)
            self.assertIn('window.PlaytestAgents=null;', text)
            self.assertIn('checkpoint-opponent', text)

    def test_http_game_uses_checkpoint_moves_and_rejects_other_origins(self):
        app = self.app()
        httpd = ThreadingHTTPServer(('127.0.0.1', 0), CheckpointHandler)
        httpd.app = app
        httpd.allowed_origins = set()
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        def post(path, payload, origin=None):
            connection = http.client.HTTPConnection('127.0.0.1', httpd.server_port, timeout=10)
            headers = {'Cookie': 'table_access='+app.key, 'Content-Type': 'application/json'}
            if origin:
                headers['Origin'] = origin
            connection.request('POST', path, json.dumps(payload), headers)
            response = connection.getresponse()
            result = response.status, json.loads(response.read())
            connection.close()
            return result
        try:
            status, result = post('/api/new', {'opponent': 'voyager'})
            self.assertEqual(status, 200)
            gid = result['id']
            status, result = post('/api/mulligan', {'id': gid, 'revision': result['revision'], 'indices': []})
            self.assertEqual(status, 200)
            table = app.games[gid]
            end = next(i for i, action in enumerate(table.actions) if action['kind'] == 'end')
            status, result = post('/api/action', {'id': gid, 'revision': result['revision'], 'action': end})
            self.assertEqual(status, 200)
            status, result = post('/api/advance', {'id': gid, 'revision': result['revision']})
            self.assertEqual(status, 200)
            self.assertTrue(table.pilot.views)
            self.assertEqual(result['opponent']['track'], 'voyager')
            status, _ = post('/api/advance', {'id': gid, 'revision': result['revision']}, 'https://unrelated.example')
            self.assertEqual(status, 403)
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)


if __name__ == '__main__':
    unittest.main()
