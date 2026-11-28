"""Pinned artifacts and observation-only human-play bridge; no native jobs/games."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import patch

from experiment_core import _sanitize
from planner.az_play_pilot import AZPlayError, AzPlayPilot, PinnedModel, sha256, visible_look_choices, discovery_choices
from planner.match import engine_and_cards


class FakeGuest:
    def __init__(self, command, timeout):
        self.command, self.messages, self.closed = command, [], False
        net = Path(command[command.index('--net') + 1])
        encoder = Path(command[command.index('--encoder') + 1])
        header = json.loads(net.read_text())
        self.configuration = {'kind': 'az', 'moves': 2, 'schema_id': header['schema_id'],
            'simulations': 64, 'redeal': 'known', 'mulligan': 'value:4,4,32', 'noise': False,
            'cpuct': 1.5, 'fpu': .2, 'net': {'sha256': sha256(net)},
            'bin': {'sha256': sha256(net.parent/header['bin'])}, 'encoder': {'sha256': sha256(encoder)}}
        self.bad_decision = False
        self.disagreement = False

    def ask(self, message, expect):
        self.messages.append(message)
        if message['type'] == 'game_start':
            return {'type': 'ready'}, 0
        if message['type'] == 'mulligan':
            return {'type': 'mulligan', 'put_back': [1, 3]}, 0
        if message['type'] == 'decide':
            return {'type': 'choose', 'decision': -1 if self.bad_decision else message['decision'],
                    'action': 0, 'disagreement': {'message': 'mismatch'} if self.disagreement else None}, 0
        raise AssertionError(message)

    def close(self):
        self.closed = True


class AzPlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine, _ = engine_and_cards()
        cls.deck = [c for c in sorted(cls.engine.cards)
                    if set(cls.engine.cards[c]['colors']) <= {'Amber', 'Ruby'}][:15] * 4

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.bridge = self.folder / 'planner_guest'
        self.bridge.write_bytes(b'fake bridge, never executed')
        self.model_file, self.encoder_file = self.folder / 'model.json', self.folder / 'encoder.json'
        weights, encoder_weights = self.folder / 'model.bin', self.folder / 'encoder.bin'
        weights.write_bytes(b'model weights')
        encoder_weights.write_bytes(b'encoder weights')
        self.header = {'format': 'lorcana-az-net/1', 'moves': 2, 'dim': 1000, 'schema_id': 'fixture',
                       'bin': weights.name, 'bin_sha256': sha256(weights)}
        self.encoder = {'format': 'lorcana-encoder/1', 'dim': 1000, 'schema_id': 'fixture',
                        'bin': {'file': encoder_weights.name, 'sha256': sha256(encoder_weights)}}
        self.write_headers()

    def write_headers(self):
        self.model_file.write_text(json.dumps(self.header))
        self.encoder_file.write_text(json.dumps(self.encoder))
        self.model = PinnedModel(self.model_file, self.encoder_file, sha256(self.model_file),
                                sha256(self.folder / 'model.bin'), sha256(self.encoder_file),
                                sha256(self.folder / 'encoder.bin'), 'fixture')

    def pilot(self, **kwargs):
        p = AzPlayPilot(self.engine, [self.deck, self.deck], first_player=1,
                        model=self.model, bridge=self.bridge, guest_factory=FakeGuest, **kwargs)
        self.addCleanup(p.close)
        return p

    def test_all_four_artifacts_are_pinned_and_changes_are_rejected(self):
        self.assertEqual(self.model.verify()['checkpoint_id'], 'T7-same')
        for file in (self.model_file, self.folder/'model.bin', self.encoder_file, self.folder/'encoder.bin'):
            original = file.read_bytes()
            file.write_bytes(original + b'changed')
            with self.assertRaises(AZPlayError):
                self.model.verify()
            file.write_bytes(original)

    def test_incompatible_feature_version_is_rejected_even_with_matching_file_hash(self):
        self.header['moves'] = 1
        self.write_headers()
        with self.assertRaisesRegex(AZPlayError, 'incompatible'):
            self.model.verify()

    def test_bridge_must_confirm_the_exact_loaded_configuration(self):
        guests = []
        class WrongGuest(FakeGuest):
            def __init__(self, *args):
                super().__init__(*args)
                self.configuration['net']['sha256'] = 'wrong'
                guests.append(self)
        with self.assertRaisesRegex(AZPlayError, 'different model'):
            AzPlayPilot(self.engine, [self.deck, self.deck], model=self.model,
                        bridge=self.bridge, guest_factory=WrongGuest)
        self.assertTrue(guests[0].closed)

    def test_start_and_mulligan_send_no_seed_or_human_hand(self):
        p = self.pilot()
        state = self.engine.new_game([self.deck, self.deck], 42, starting_player=1)
        self.assertEqual(p.mulligan(state), [1, 3])
        self.assertEqual(p.mulligan(state), [1, 3])
        messages = p.guest.messages
        self.assertEqual([m['type'] for m in messages], ['game_start', 'mulligan'])
        self.assertEqual(messages[0]['you'], 1)
        self.assertNotIn('seed', messages[0])
        self.assertNotIn('state', messages[0])
        self.assertEqual(messages[1]['hand'], [self.engine.cards[str(c)]['label'] for c in state.players[1].hand])
        self.assertEqual(set(messages[1]), {'type', 'game', 'you', 'first_player', 'hand'})
        self.assertEqual(p.guest.command[p.guest.command.index('--chooser') + 1], 'az')
        self.assertEqual(p.guest.command[p.guest.command.index('--az-sims') + 1], '64')
        self.assertFalse(p.info['human_games_train_model'])
        self.assertTrue(p.info['frozen_for_game'])
        self.assertIn('earlier reveals', p.info['knowledge_note'])

    def test_decision_contains_only_legitimate_bot_view_and_numbered_legal_actions(self):
        p = self.pilot()
        state = self.engine.new_game([self.deck, self.deck], 42, starting_player=1)
        p.attach(SimpleNamespace(_state=state))
        actions = self.engine.legal_actions(state)
        index = p.choose({'legal_actions': _sanitize(actions)})
        self.assertEqual(index, 0)
        message = p.guest.messages[-1]
        self.assertEqual(message['type'], 'decide')
        self.assertIsNone(message['state']['players'][0]['hand'])
        self.assertIsInstance(message['state']['players'][1]['hand'], list)
        self.assertTrue(all('deck' not in row for row in message['state']['players']))
        self.assertEqual(len(message['actions']), len(actions))
        self.assertNotIn('seed', message)

    def test_transport_carries_only_redacted_public_human_replay_and_clears_on_bot_move(self):
        p = self.pilot()
        state = self.engine.new_game([self.deck, self.deck], 42, starting_player=0)
        end = next(a for a in self.engine.legal_actions(state) if a['kind'] == 'end')
        after = self.engine.step(state, end, check_legal=True)
        p.record(state, after, end, 0)
        self.assertEqual(p.delegate.moves[-1]['action'], {'kind': 'end'})
        self.assertIsNone(p.delegate.moves[-1]['after']['players'][0]['hand'])
        runner = SimpleNamespace(_state=after)
        p.attach(runner)
        actions = self.engine.legal_actions(after)
        chosen = p.choose({'legal_actions': _sanitize(actions)})
        message = p.guest.messages[-1]
        replay = message['public_replay']
        self.assertIsNone(replay['anchor']['state']['players'][0]['hand'])
        self.assertEqual(replay['steps'][0]['action'], {'kind': 'end'})
        self.assertNotIn('seed', json.dumps(replay))
        after_bot = self.engine.step(after, actions[chosen], check_legal=True)
        p.record(after, after_bot, actions[chosen], 1)
        self.assertIsNone(p.public_replay.snapshot())

    def test_human_turn_cannot_be_sent_as_an_az_decision(self):
        p = self.pilot()
        state = self.engine.new_game([self.deck, self.deck], 42, starting_player=0)
        p.attach(SimpleNamespace(_state=state))
        with self.assertRaises(AZPlayError):
            p.choose({'legal_actions': _sanitize(self.engine.legal_actions(state))})
        self.assertFalse(any(m['type'] == 'decide' for m in p.delegate.guest.messages))

    def test_bad_or_disagreeing_reply_stops_instead_of_using_another_bot(self):
        for attr in ('bad_decision', 'disagreement'):
            p = self.pilot()
            state = self.engine.new_game([self.deck, self.deck], 42, starting_player=1)
            p.attach(SimpleNamespace(_state=state))
            guest = p.guest
            setattr(guest, attr, True)
            with self.assertRaisesRegex(AZPlayError, 'no replacement bot'):
                p.choose({'legal_actions': _sanitize(self.engine.legal_actions(state))})
            self.assertTrue(guest.closed)
            self.assertTrue(p.failed)
            self.assertIsNone(p.guest)

    def test_non_mirror_and_missing_bridge_are_rejected(self):
        different = list(self.deck)
        different[0] = sorted(self.engine.cards)[20]
        with self.assertRaisesRegex(AZPlayError, 'mirror'):
            AzPlayPilot(self.engine, [self.deck, different], model=self.model, bridge=self.bridge)
        self.bridge.unlink()
        with self.assertRaisesRegex(AZPlayError, 'bridge is unavailable'):
            self.pilot()

    def test_different_decks_require_explicit_open_lists_and_remain_distinct(self):
        other = list(self.deck)
        replacement = next(c for c in self.engine.cards if c not in other
                           and set(self.engine.cards[c]['colors']) <= {'Amber', 'Ruby'})
        other[0] = replacement
        p = AzPlayPilot(self.engine, [self.deck, other], model=self.model, bridge=self.bridge,
                        guest_factory=FakeGuest, open_decklists=True, mode='az_random')
        self.addCleanup(p.close)
        self.assertNotEqual(p.guest.messages[0]['decks'][0], p.guest.messages[0]['decks'][1])
        self.assertEqual(p.info['track'], 'az_random')
        self.assertTrue(p.info['open_decklists'])
        self.assertFalse(p.info['human_games_train_model'])

    def test_discovery_bank_validates_counts_and_preserves_prior_judge(self):
        path = self.folder/'discovery.json'
        row = {'id': 'old-list', 'label': 'Earlier evolved deck',
               'cards': [{'id': c, 'count': self.deck.count(c)} for c in sorted(set(self.deck))],
               'origin': {'run': 'earlier', 'judge': 'older-pilot', 'recorded_score': .6}}
        path.write_text(json.dumps({'schema': 'lorcana-play-discovery-decks/1', 'decks': [row]}))
        saved = discovery_choices(self.engine, path)[0]
        self.assertEqual(saved['origin']['judge'], 'older-pilot')
        self.assertIn('not T7-same rankings', saved['origin']['ranking_note'])
        self.assertEqual(sum(c['count'] for c in saved['cards']), 60)
        row['cards'][0]['count'] = 5
        path.write_text(json.dumps({'schema': 'lorcana-play-discovery-decks/1', 'decks': [row]}))
        with self.assertRaises(AZPlayError):
            discovery_choices(self.engine, path)

    def test_random_table_exposes_only_public_count_lists_not_hand_or_order(self):
        from planner.play_server import PlannerTable
        fake = SimpleNamespace(info={'checkpoint_id': 'T7-same'}, attach=lambda runner: fake,
                               mulligan=lambda state: [], close=lambda: None, record=lambda *args: None)
        with patch('planner.play_server.AzPlayPilot', return_value=fake), \
             patch('planner.play_server.secrets.randbelow', return_value=1234):
            table = PlannerTable(self.engine, {}, ['Amber', 'Ruby'], 'az_random')
            snap = table.snapshot()
        self.assertNotEqual(sorted(table.decks[0]), sorted(table.decks[1]))
        self.assertEqual(table.opponent_info['deck_origin']['kind'], 'random')
        self.assertEqual(len(snap['public_open_decklists']), 2)
        for row in snap['public_open_decklists']:
            self.assertEqual(set(row), {'seat', 'label', 'cards'})
            self.assertEqual(sum(c['count'] for c in row['cards']), 60)
            self.assertTrue(all(set(c) == {'id', 'count'} for c in row['cards']))
        self.assertIsNone(snap['observation']['players'][1]['hand'])

    def test_app_discovery_choice_uses_exact_selected_list_and_metadata(self):
        from planner.play_server import PlannerApp
        app = object.__new__(PlannerApp)
        app.engine, app.images, app.games, app.lock = self.engine, {}, {}, threading.Lock()
        row = {'id': 'saved-1', 'label': 'Saved list', 'colors': ['Amber', 'Ruby'],
               'cards': [{'id': c, 'count': self.deck.count(c)} for c in sorted(set(self.deck))],
               'origin': {'judge': 'older-pilot', 'ranking_scope': 'Earlier training field'}}
        fake = SimpleNamespace(info={'checkpoint_id': 'T7-same'}, attach=lambda runner: fake,
                               mulligan=lambda state: [], close=lambda: None, record=lambda *args: None)
        with patch('planner.play_server.discovery_choices', return_value=[row]), \
             patch('planner.play_server.AzPlayPilot', return_value=fake):
            gid, table = app.create({'opponent': 'az_discovery', 'discovery_deck': 'saved-1',
                                     'colors': ['Amethyst', 'Sapphire']})
            with self.assertRaisesRegex(ValueError, 'Choose one'):
                app.create({'opponent': 'az_discovery', 'discovery_deck': 'missing'})
        self.assertEqual(sorted(table.decks[1]), sorted(self.deck))
        self.assertEqual(table.opponent_info['deck_origin']['judge'], 'older-pilot')
        self.assertEqual(table.opponent_info['deck_origin']['deck_id'], 'saved-1')
        self.assertIn(gid, app.games)

    def test_nonzero_look_offset_uses_only_own_visible_region(self):
        message = {'type': 'decide', 'you': 1, 'state': {'you': 1,
            'choice': {'kind': 'look', 'player': 1, 'offset': 2, 'visible_cards': ['Seen A', 'Seen B']}},
            'actions': [{'kind': 'vm_look_order', 'index': 2, 'choice_card': 'wrong'},
                        {'kind': 'vm_look_order', 'index': 3}, {'kind': 'vm_look_finish'}]}
        visible_look_choices(message)
        self.assertEqual([a.get('choice_card') for a in message['actions']], ['Seen A', 'Seen B', None])
        self.assertEqual([a.get('index') for a in message['actions']], [2, 3, None])
        message['you'] = 0
        message['actions'][0]['choice_card'] = 'unchanged'
        visible_look_choices(message)
        self.assertEqual(message['actions'][0]['choice_card'], 'unchanged')
        message['you'] = 1
        message['state']['choice']['player'] = 0
        visible_look_choices(message)
        self.assertEqual(message['actions'][0]['choice_card'], 'unchanged')

    def test_table_applies_both_independent_mulligans_and_pins_metadata(self):
        from planner.play_server import PlannerTable
        info = {'track': 'az_mirror', 'checkpoint_id': 'T7-same', 'label': 'T7-same',
                'model_sha256': 'pinned', 'human_games_train_model': False}
        fake = SimpleNamespace(info=info, attach=lambda runner: fake,
                               mulligan=lambda state: [1, 3], close=lambda: None,
                               record=lambda *args: None)
        with patch('planner.play_server.AzPlayPilot', return_value=fake):
            table = PlannerTable(self.engine, {}, ['Amber', 'Ruby'], 'az_mirror',
                                 first=1, decks=[self.deck, self.deck])
            table.finish_opening([0, 2])
            expected = self.engine.new_game(table.decks, table.seed, starting_player=1,
                                            mulligans=[[0, 2], [1, 3]])
        self.assertEqual([str(c) for c in table.state.players[1].hand],
                         [str(c) for c in expected.players[1].hand])
        self.assertEqual(table.bot_mulligan, [1, 3])
        self.assertFalse(table.opening)
        self.assertEqual(table.opponent_info['model_sha256'], 'pinned')


if __name__ == '__main__':
    unittest.main()
