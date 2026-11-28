#!/usr/bin/env python3
"""Isolated human play against frozen copies of current training checkpoints.

Reads training checkpoints only. Human games never update a learner or write
training state. This server needs no language-model service or management token.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import sys
import time
from urllib.parse import urlsplit

import server as mobile_server
from server import App, Table, Handler, COLORS, LAB, actor, title
from experiment_core import make_view, _sanitize, _PUBLIC_ACTION_FIELDS
from experiment_models import public_cards
from four_tracks import best_training_snapshot, pilot_factory, snapshot_deck, digest
from training_window import load_worker_checkpoint, restore_pilot, reset_game_transients

MOBILE = Path(__file__).resolve().parent
TRACK_LABELS = {'neural': 'Neural', 'pps': 'Program search', 'voyager': 'Voyager'}


class CheckpointLibrary:
    def __init__(self, engine, pointer=None):
        self.engine = engine
        self.cards = public_cards(engine.catalog)
        self.pointer = Path(pointer or LAB/'output/experiments/active-training.json')

    def load(self, track):
        if track not in TRACK_LABELS:
            raise ValueError('Choose Neural, Program search, Voyager, or the practice bot.')
        active = json.loads(self.pointer.read_text())
        folder = Path(active['output'])/track
        snapshot, state = load_worker_checkpoint(folder)
        if state['catalog_sha256'] != self.engine.catalog['catalog_sha256']:
            raise ValueError('This checkpoint uses a different card pool.')
        learner = restore_pilot(track, self.cards, snapshot)
        selected = best_training_snapshot(learner)
        deck = snapshot_deck(selected)
        errors = self.engine.validate_deck(deck)
        if errors:
            raise ValueError('The checkpoint deck is not legal: '+'; '.join(errors))
        pilot = pilot_factory(track, selected)(self.cards, deck, secrets.randbelow(2**31))
        reset_game_transients(pilot, track)
        return pilot, deck, {
            'track': track, 'label': TRACK_LABELS[track],
            'checkpoint_id': digest(selected)[:12],
            'training_games': state['counts']['completed'],
            'loaded_at_unix': time.time(),
            'frozen_for_game': True, 'human_games_train_model': False,
        }


class CheckpointTable(Table):
    def __init__(self, engine, images, colors, pilot, deck, info, deck_text='', seed=None):
        super().__init__(engine, images, colors, deck_text, seed)
        self.pilot = pilot
        self.opponent_info = deepcopy(info)
        self.bot_history = []
        self.decks[1] = list(deck)
        self.state = engine.new_game(self.decks, self.seed)

    def checkpoint(self):
        # Keep checkpoint matches free of undo branches and model-state copies.
        # The ordinary practice bot still supports the existing undo feature.
        pass

    def label(self, action, seat):
        if seat == 1:
            # A bot's private look/hand choice must not become a human log label.
            return title(action['kind'])
        return super().label(action, seat)

    def apply(self, action, seat):
        previous = self.state
        super().apply(action, seat)
        events = _sanitize(self.state.public_events[len(previous.public_events):])
        visible = _sanitize(action) if seat == 1 else {
            key: _sanitize(value) for key, value in action.items()
            if key in _PUBLIC_ACTION_FIELDS
        }
        self.bot_history.append({'seat': seat, 'action': visible, 'public_events': events})
        if seat == 1:
            self.log[-1]['who'] = self.opponent_info['label']

    def bot_action(self, actions):
        view = make_view(self.engine, self.state, 1, actions, self.bot_history)
        index = self.pilot.choose(view)
        if type(index) is not int or not 0 <= index < len(actions):
            raise ValueError('The checkpoint bot returned an invalid move.')
        return actions[index]

    def snapshot(self):
        result = super().snapshot()
        result['opponent'] = deepcopy(self.opponent_info)
        result['can_undo'] = False
        if not self.opening and result['actor'] == 1:
            result['prompt'] = self.opponent_info['label']+' is choosing…'
        return result


class CheckpointApp(App):
    def __init__(self, library=None):
        super().__init__()
        self.library = library or CheckpointLibrary(self.engine)

    def create(self, payload):
        track = payload.get('opponent', 'neural')
        if track == 'practice':
            return super().create(payload)
        if not isinstance(track, str) or track not in TRACK_LABELS:
            raise ValueError('Choose an available opponent.')
        colors = payload.get('colors', ['Amber', 'Amethyst'])
        text = payload.get('deck', '')
        if (not isinstance(colors, list) or len(colors) != 2 or len(set(colors)) != 2
                or any(color not in COLORS for color in colors)):
            raise ValueError('Choose two different ink colors.')
        if not isinstance(text, str):
            raise ValueError('Paste a deck list as text.')
        try:
            pilot, deck, info = self.library.load(track)
        except (OSError, KeyError) as exc:
            raise ValueError('The latest checkpoint is temporarily unavailable. Try again shortly.') from exc
        table = CheckpointTable(self.engine, self.images, colors, pilot, deck, info, text)
        with self.lock:
            for gid, old in list(self.games.items()):
                if time.time()-old.touched > 86400:
                    del self.games[gid]
            if len(self.games) >= 32:
                raise ValueError('Too many open tables. Finish an existing game first.')
            gid = secrets.token_urlsafe(20)
            self.games[gid] = table
        return gid, table


class CheckpointHandler(Handler):
    def do_GET(self):
        if urlsplit(self.path).path == '/api/opponents':
            if not self.authorized():
                self.respond(403, {'error': 'Open your private play link.'})
                return
            self.respond(200, {'opponents': [{'id': track, 'label': label} for track, label in TRACK_LABELS.items()],
                               'refresh': 'Latest checkpoint at the start of each new game.'})
            return
        super().do_GET()

    def do_POST(self):
        if urlsplit(self.path).path != '/api/advance':
            super().do_POST()
            return
        if not self.authorized():
            self.respond(403, {'error': 'Reopen your private play link.'})
            return
        origin = self.headers.get('Origin')
        if origin and urlsplit(origin).netloc != self.headers.get('Host') and not self.allowed_origin(origin):
            self.respond(403, {'error': 'Origin mismatch.'})
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 24000:
                raise ValueError('Request is too large or empty.')
            payload = json.loads(self.rfile.read(size))
            table = self.server.app.games.get(payload.get('id'))
            if table is None:
                self.respond(404, {'error': 'Table expired. Start a new game.'})
                return
            with table.lock:
                if payload.get('revision') != table.revision:
                    self.respond(409, {'error': 'The table changed. Refresh before choosing again.'})
                    return
                for _ in range(6):
                    if (table.state.winner is not None or actor(table.state) == 0 or table.opening
                            or table.error or table.steps >= 1800 or table.state.turn > 100):
                        break
                    actions = table.engine.legal_actions(table.state)
                    if not actions:
                        raise ValueError('No legal continuation at this position.')
                    if isinstance(table, CheckpointTable):
                        action = table.bot_action(actions)
                    else:
                        action = mobile_server.choose_action(table.engine.cards, table.engine.observation(table.state, 1), actions, table.rng)
                    table.apply(action, 1)
                self.respond(200, table.snapshot())
        except (ValueError, KeyError, TypeError) as exc:
            self.respond(400, {'error': str(exc)})
        except Exception as exc:
            if 'table' in locals() and table is not None:
                table.error = 'The bot could not continue. Start another game or inspect the last position.'
            print('Checkpoint play error:', type(exc).__name__, file=sys.stderr)
            self.respond(422, {'error': 'The bot could not advance this position. Refresh to inspect it.'})


def prepare_assets(destination):
    """Build a standalone client: no worker or management credentials."""
    import build
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    for name in ['index.html', 'style.css', 'icon.svg', 'manifest.webmanifest', 'interaction.js']:
        (destination/name).write_bytes((MOBILE/name).read_bytes())
    catalog = 'window.PlayCatalog='+json.dumps(build.public_catalog(), ensure_ascii=False, separators=(',', ':'))+';\n'
    bundle = 'window.PlaytestBackend=null;\nwindow.PlaytestAgents=null;\n'+catalog
    bundle += '\n'.join((MOBILE/name).read_text() for name in
                        ['effects.js', 'interaction.js', 'decks.js', 'playtable.js', 'builder.js', 'agents.js', 'checkpoint_ui.js'])
    (destination/'app.js').write_text(bundle)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8767)
    parser.add_argument('--runtime', type=Path, required=True)
    args = parser.parse_args()
    config = json.loads((args.runtime/'private.json').read_text())
    prepare_assets(args.runtime/'assets')
    app = CheckpointApp()
    app.key = config['key']
    # Only this isolated process uses its generated client directory.
    mobile_server.ROOT = args.runtime/'assets'
    httpd = ThreadingHTTPServer(('127.0.0.1', args.port), CheckpointHandler)
    httpd.app = app
    httpd.allowed_origins = set()
    print(f'Checkpoint play ready on localhost:{args.port}; training is read-only.', flush=True)
    httpd.serve_forever()


if __name__ == '__main__':
    main()
