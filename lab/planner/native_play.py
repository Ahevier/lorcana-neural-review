"""Persistent native Lorcana sessions for human play. No Python game referee.

Python validates public input, pins completed models and transports commands.
The Rust process owns the actual Game, rules, mulligans, legal actions, Know and
neural search policy. A session never changes its model or delegates to another bot.
"""
from collections import Counter
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import queue
import random
import re
import secrets
import subprocess
import threading
import time

from planner import ROOT, art
from planner.play_models import resolve_model, list_models

PROTOCOL = 'lorcana-native-play/1'
BINARY = ROOT / 'worktrees/planner-play-memory/target/planner/planner_native'
CARDNET_BINARY = ROOT / 'worktrees/planner-play-cardnet/target/planner/planner_native_cardnet'
WATCH_BINARY = ROOT / 'worktrees/planner-watch-native/target/planner/planner_native_cardnet'
PUBLIC_TRACKS = {'cardnet': 'cardnet_air_g8', 'cardnet_t39_d': 'cardnet_t39_d',
                 'champion': 't7_confirmed', 'training': 't11_experimental'}
COLORS = ('Amber', 'Amethyst', 'Emerald', 'Ruby', 'Sapphire', 'Steel')
DECK_MODES = {'az_random': 'Independent random deck',
              'az_discovery': 'Saved discovery deck', 'az_mirror': 'Mirror your deck'}
DISCOVERY_NOTE = ('Top ten evolved decks in the latest completed Air G8 development field. '
                  'Scores describe that fixed field, not an overall tournament ranking.')


class NativePlayError(ValueError):
    pass


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def model_choices():
    aliases = {v: k for k, v in PUBLIC_TRACKS.items()}
    return [{**m, 'track': aliases[m['track']], 'default': m.get('recommended', False)} for m in list_models()]


def _normalized_name(name):
    return name.replace(' – ', ' - ').replace(' — ', ' - ').casefold()


class NativeCatalog:
    """Public card data/deck inputs only; imports no Python Engine."""
    def __init__(self, catalog=None, images=None):
        if catalog is None:
            from rules_catalog import load_catalog
            catalog = load_catalog(ROOT / 'output/core/executable-graph.jsonld')
        self.catalog = catalog
        self.cards = catalog['definitions']
        self.names = {_normalized_name(c['label']): cid for cid, c in self.cards.items()}
        if images is None:
            raw = json.loads((ROOT / 'data/allCards.json').read_text())['cards']
            images = {'card:' + str(c['id']): c.get('images', {}).get('full') for c in raw}
        self.images = images

    def validate(self, deck):
        if len(deck) != 60 or any(c not in self.cards for c in deck):
            raise NativePlayError('Choose exactly 60 cards from the executable Core snapshot.')
        colors = {color for c in deck for color in self.cards[c]['colors']}
        # Native rules validate copy/color restrictions and card-text overrides.
        # Python checks only the bounded input format and pinned Core identities.
        return sorted(colors)

    def parse(self, text):
        if not isinstance(text, str) or len(text) > 24000:
            raise NativePlayError('Paste a deck list as text.')
        deck = []
        for line in text.splitlines():
            if not line.strip():
                continue
            match = re.fullmatch(r'\s*(\d+)\s*[xX]?\s+(.+?)\s*', line)
            if not match or not 1 <= int(match[1]) <= 60:
                raise NativePlayError('Use one card per line, for example: 4 Card Name - Version.')
            cid = self.names.get(_normalized_name(match[2]))
            if cid is None:
                raise NativePlayError('Not in this executable Core snapshot: ' + match[2])
            deck.extend([cid] * int(match[1]))
        self.validate(deck)
        return deck

    def generate(self, colors, rng):
        if (not isinstance(colors, (list, tuple)) or len(colors) != 2 or len(set(colors)) != 2
                or any(c not in COLORS for c in colors)):
            raise NativePlayError('Choose two different ink colors.')
        pool = sorted(c for c, row in self.cards.items() if set(row['colors']) <= set(colors))
        if len(pool) < 15:
            raise NativePlayError('This color pair has too few available cards.')
        # Independent generic starts, without tournament lists or recipes.
        return [c for c in rng.sample(pool, 15) for _ in range(4)]

    def wire_deck(self, deck):
        return [{'card': self.cards[c]['label'], 'count': n} for c, n in sorted(Counter(deck).items())]

    def count_deck(self, deck):
        return [{'id': c, 'count': n} for c, n in sorted(Counter(deck).items())]

    def card_def(self, cid):
        card = self.cards[cid]
        fields = ('label', 'type', 'cost', 'strength', 'willpower', 'lore', 'source_text',
                  'colors', 'inkable', 'classifications', 'move_cost', 'song')
        return {'id': cid, **{k: card.get(k) for k in fields},
                'image': art.local(self.images.get(cid))}

    def discovery(self, path=None):
        path = Path(path or ROOT / 'planner/play_discovery_decks.json')
        try:
            raw = path.read_bytes()
            if len(raw) > 2 * 1024 * 1024:
                raise ValueError('Oversized saved deck bank')
            bank = json.loads(raw)
            if bank.get('schema') != 'lorcana-play-discovery-decks/1':
                raise ValueError('Unsupported saved deck bank')
            rows, ids = [], set()
            for row in bank['decks']:
                did, counts = row['id'], {}
                if not isinstance(did, str) or did in ids:
                    raise ValueError('Duplicate saved deck identity')
                for c in row['cards']:
                    cid, n = c['id'], c['count']
                    if cid in counts or type(n) is not int or not 1 <= n <= 60:
                        raise ValueError('Invalid saved card count')
                    counts[cid] = n
                deck = [c for c, n in sorted(counts.items()) for _ in range(n)]
                colors = self.validate(deck)
                rows.append({'id': did, 'label': row.get('label') or did, 'colors': colors,
                             'cards': self.count_deck(deck), 'origin': {**row.get('origin', {}),
                                 'bank_sha256': hashlib.sha256(raw).hexdigest(),
                                 'ranking_note': DISCOVERY_NOTE}})
                ids.add(did)
            if not rows:
                raise ValueError('Empty saved deck bank')
            return rows
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise NativePlayError('Saved discovery decks are unavailable; no substitute deck was loaded.') from exc

    def tournament(self, path=None):
        """Read the collected lists for exhibitions, separately from discovery ranks."""
        path = Path(path or ROOT / 'planner/play_tournament_decks.json')
        try:
            raw = path.read_bytes()
            if len(raw) > 16 * 1024 * 1024:
                raise ValueError('Oversized tournament bank')
            bank = json.loads(raw)
            if bank.get('schema') != 'lorcana-play-tournament-decks/1':
                raise ValueError('Unsupported tournament bank')
            bank_hash = hashlib.sha256(raw).hexdigest()
            rows, ids = [], set()
            for row in bank['decks']:
                did, counts = row['id'], {}
                if not isinstance(did, str) or not did.startswith('tournament:') or did in ids:
                    raise ValueError('Invalid tournament deck identity')
                for card in row['cards']:
                    cid, n = card['id'], card['count']
                    if cid in counts or type(n) is not int or not 1 <= n <= 60:
                        raise ValueError('Invalid tournament card count')
                    counts[cid] = n
                self.validate([cid for cid, n in counts.items() for _ in range(n)])
                origin = deepcopy(row.get('origin', {}))
                if origin.get('kind') != 'tournament':
                    raise ValueError('Tournament provenance is required')
                rows.append({'id': did, 'label': row.get('label') or did,
                             'colors': row.get('colors') or sorted({c for cid in counts for c in self.cards[cid]['colors']}),
                             'cards': self.count_deck([cid for cid, n in counts.items() for _ in range(n)]),
                             'origin': {**origin, 'bank_sha256': bank_hash}})
                ids.add(did)
            if not rows:
                raise ValueError('Empty tournament bank')
            return rows
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise NativePlayError('Collected tournament decks are unavailable; no substitute deck was loaded.') from exc

    def watch_decks(self):
        return {'discovered': self.discovery(), 'tournament': self.tournament()}

    def translate(self, value, field=None):
        """Translate only DTO card references. UIDs, labels and free text stay exact."""
        card_fields = {'card', 'choice_card', 'source_card', 'about_card', 'aux_card',
                       'deck_top', 'discard_top', 'public_deck_top'}
        card_arrays = {'hand', 'hand_cards', 'discard', 'under_cards', 'visible_cards',
                       'shown_deck', 'shown_hand', 'shown_ink'}
        if isinstance(value, dict):
            return {k: self.translate(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [self.translate(v, 'card' if field in card_arrays else None) for v in value]
        if isinstance(value, str) and field in card_fields:
            return self.names.get(_normalized_name(value), value)
        return value


def verify_configuration(config, descriptor):
    if not isinstance(config, dict):
        raise NativePlayError('Native process did not identify its loaded model.')
    expected = descriptor.verify()
    if (config.get('referee') != 'persistent-native-game'
            or config.get('kind') != expected.get('kind', 'az')
            or config.get('policy_mode') != 'evaluation'
            or config.get('moves') != expected['move_feature_version']
            or config.get('schema_id') != expected['schema_id']
            or config.get('noise') is not False
            or config.get('redeal') != 'known'
            or not str(config.get('mulligan', '')).startswith('value')
            or config.get('simulations', config.get('sims')) != 64
            or config.get('cpuct') != expected.get('cpuct', 1.5)
            or type(config.get('fpu')) not in (int, float)
            or abs(config['fpu'] - .2) > 1e-6
            or (config.get('net') or {}).get('sha256') != expected['model_sha256']
            or (config.get('bin') or {}).get('sha256') != expected['weights_sha256']
            or (config.get('encoder') or {}).get('sha256') != expected['encoder_sha256']
            or not isinstance(config.get('memory_version'), str)):
        raise NativePlayError('Native process loaded a different model, referee or search configuration.')
    if expected.get('kind') == 'cardnet' and (
            config.get('reader') != expected['reader']
            or config.get('residual') != expected['residual']
            or config.get('tokens_sha256') != expected['tokens_sha256']
            or config.get('graph_sha256') != expected['graph_sha256']
            or config.get('parts_sha256') != expected['parts_sha256']):
        raise NativePlayError('Native CardNet loaded different card meanings or observation tables.')
    return deepcopy(config)


class NativeRPC:
    """One JSON-lines process; its Game persists for the entire match."""
    def __init__(self, descriptor, binary=None, timeout=60):
        self.binary = Path(binary or (CARDNET_BINARY if getattr(descriptor, 'kind', 'az') == 'cardnet' else BINARY))
        self.timeout = timeout
        self.configuration = None
        self.proc = None
        self.lines = queue.Queue()
        self.lock = threading.Lock()
        descriptor.verify()
        if not self.binary.is_file():
            raise NativePlayError('The native game service is unavailable; no replacement bot was loaded.')
        self.binary_sha256 = sha256(self.binary)
        command = [str(self.binary), '--net', str(descriptor.model), '--encoder', str(descriptor.encoder),
                   '--az-sims', '64', '--az-cpuct', str(getattr(descriptor, 'cpuct', 1.5)), '--az-fpu', '.2',
                   '--az-redeal', 'known', '--az-mulligan', 'value']
        try:
            env = os.environ.copy()
            if getattr(descriptor, 'kind', 'az') == 'cardnet':
                # A diagnostic shell setting must never disable the selected
                # checkpoint's residual reader in a human game.
                env['CARDNET_RESIDUAL'] = 'on'
            self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, text=True, encoding='utf-8', bufsize=1, env=env)
            threading.Thread(target=self._read, daemon=True).start()
            hello = self.ask({'type': 'hello', 'protocol': PROTOCOL})
            if hello.get('type') != 'hello' or hello.get('protocol') != PROTOCOL:
                raise NativePlayError('The native game service speaks an incompatible protocol.')
            self.configuration = verify_configuration(hello.get('configuration'), descriptor)
            descriptor.verify()
        except Exception:
            self.close()
            raise

    def _read(self):
        stream = self.proc.stdout
        try:
            while stream:
                line = stream.readline(8 * 1024 * 1024 + 1)
                if not line:
                    break
                if len(line) > 8 * 1024 * 1024:
                    self.lines.put(NativePlayError('Oversized native response'))
                    break
                self.lines.put(line)
        except (OSError, ValueError):
            pass
        finally:
            self.lines.put(None)

    def ask(self, message):
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                raise NativePlayError('The native game process stopped; no replacement bot took over.')
            try:
                self.proc.stdin.write(json.dumps(message, separators=(',', ':')) + '\n')
                self.proc.stdin.flush()
                line = self.lines.get(timeout=self.timeout)
                if line is None or isinstance(line, Exception):
                    raise NativePlayError('The native game process returned no valid response.')
                reply = json.loads(line)
                if not isinstance(reply, dict):
                    raise ValueError('Native response must be an object')
                if reply.get('type') == 'error':
                    raise NativePlayError(str(reply.get('error', 'Native game rejected this request.')))
                return reply
            except (OSError, ValueError, queue.Empty) as exc:
                if isinstance(exc, NativePlayError):
                    raise
                raise NativePlayError('The native game could not answer; no replacement bot took over.') from exc

    def close(self):
        proc, self.proc = self.proc, None
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=2)
            for stream in (proc.stdin, proc.stdout):
                if stream:
                    stream.close()


class NativeTable:
    def __init__(self, catalog, decks, first, mode, model_track, origin, *, descriptor=None,
                 rpc_factory=NativeRPC, seed=None, watch=False):
        self.catalog, self.decks = catalog, deepcopy(decks)
        self.watch = bool(watch)
        self.first, self.mode, self.model_track = first, mode, model_track
        self.deck_origin = deepcopy(origin)
        self.lock = threading.Lock()
        self.touched = time.time()
        self.game = secrets.token_urlsafe(18)
        self.revision = -1
        self.error, self._state = None, None
        self.moves = []
        self.seed = secrets.randbelow(2 ** 63) if seed is None else seed
        self.descriptor = descriptor or resolve_model(PUBLIC_TRACKS[model_track])
        self.rpc = None
        try:
            self.rpc = (NativeRPC(self.descriptor, binary=WATCH_BINARY)
                        if self.watch and rpc_factory is NativeRPC else rpc_factory(self.descriptor))
            config = verify_configuration(self.rpc.configuration, self.descriptor)
            pinned = self.descriptor.verify()
            self.opponent_info = {**pinned, 'model_track': model_track, 'track': mode,
                'label': self.descriptor.label, 'deck_origin': deepcopy(origin),
                'native_engine': True, 'memory_version': config['memory_version'],
                'knowledge_note': 'The persistent native game keeps the same observed-card memory and known-information re-deals used by training.',
                'configuration': config, 'native_binary_sha256': self.rpc.binary_sha256,
                'loaded_at_unix': time.time(), 'frozen_for_game': True,
                'human_games_train_model': False, 'training_games': None, 'open_decklists': True}
            message = {'type': 'new_game', 'game': self.game, 'decks': [catalog.wire_deck(d) for d in decks],
                       'seed': self.seed, 'first_player': first}
            if self.watch:
                message['watch'] = True
            self._command(message)
        except Exception:
            self.close()
            raise

    @property
    def opening(self):
        return bool(self._state and self._state.get('opening'))

    def _command(self, message):
        if self.error or self.rpc is None:
            raise NativePlayError('This native game has stopped; no replacement bot took over.')
        try:
            reply = self.rpc.ask(message)
            if (reply.get('type') != 'state' or reply.get('game') != self.game
                    or type(reply.get('revision')) is not int or reply['revision'] < max(0, self.revision)
                    or not isinstance(reply.get('snapshot'), dict) or not isinstance(reply.get('actions'), list)):
                raise NativePlayError('The native game returned an invalid session response.')
            if reply.get('configuration') != self.rpc.configuration:
                raise NativePlayError('The native game changed its pinned configuration.')
            snapshot = reply['snapshot']
            players = (snapshot.get('observation') or {}).get('players')
            if (not snapshot.get('native_engine') or not isinstance(players, list) or len(players) != 2
                    or bool(snapshot.get('watch')) != self.watch
                    or (not self.watch and players[1].get('hand') is not None)
                    or (self.watch and any(not isinstance(p.get('hand'), list) for p in players))
                    or any(isinstance(p.get('deck'), list) for p in players)):
                raise NativePlayError('The native game violated the human observation boundary.')
            ids = [a.get('id') for a in reply['actions']]
            if any(type(i) is not int for i in ids) or len(ids) != len(set(ids)):
                raise NativePlayError('Native legal-action identifiers are invalid.')
            if snapshot.get('actor') != 0 and reply['actions']:
                raise NativePlayError('Native process exposed another player\'s private legal actions.')
            if self.watch and reply['actions']:
                raise NativePlayError('A spectator table cannot expose player controls.')
            self.revision = reply['revision']
            self._state = deepcopy(snapshot)
            self._state['actions'] = deepcopy(reply['actions'])
            self._state['needs_advance'] = bool(reply.get('needs_advance'))
            for move in deepcopy(reply.get('moves', reply.get('bot_actions')) or []):
                move.setdefault('n', len(self.moves) + 1)
                move.setdefault('events', [])
                move.setdefault('summary', '')
                if 'lore_delta' not in move:
                    before = (move.get('before') or {}).get('sides')
                    after = (move.get('after') or {}).get('sides')
                    if not isinstance(before, list) or not isinstance(after, list) or len(before) != 2 or len(after) != 2:
                        raise NativePlayError('Native public move log omitted its actual before/after views.')
                    move['lore_delta'] = [after[p].get('lore', 0) - before[p].get('lore', 0) for p in range(2)]
                self.moves.append(move)
            if snapshot.get('outcome') == 'guard_stop':
                self.error = snapshot.get('terminal_reason') or 'A native safety guard stopped this game without a winner.'
            if snapshot.get('winner') is not None or snapshot.get('finished') is True:
                self.close()
            return self.snapshot()
        except Exception as exc:
            self.error = 'The native game stopped. No replacement bot took over.'
            self.close()
            if isinstance(exc, NativePlayError):
                raise
            raise NativePlayError(self.error) from exc

    def command(self, kind, payload):
        if type(payload.get('revision')) is not int or payload['revision'] != self.revision:
            raise NativePlayError('The table changed. Refresh before choosing again.')
        message = {'type': kind, 'game': self.game, 'revision': self.revision}
        if self.watch and kind != 'advance':
            raise NativePlayError('Both players are controlled by the bot in watch mode.')
        if kind == 'mulligan':
            indices = payload.get('indices', [])
            if (not self.opening or not isinstance(indices, list) or len(set(indices)) != len(indices)
                    or any(type(i) is not int or not 0 <= i < 7 for i in indices)):
                raise NativePlayError('Choose valid opening cards to replace.')
            message['put_back'] = indices
        elif kind == 'act':
            action = payload.get('action')
            if (self.opening or self._state.get('actor') != 0 or type(action) is not int
                    or action not in {a['id'] for a in self._state['actions']}):
                raise NativePlayError('Choose a currently legal human action.')
            message['action'] = action
        elif kind != 'advance':
            raise NativePlayError('Unknown native game command.')
        self.touched = time.time()
        return self._command(message)

    def snapshot(self):
        result = self.catalog.translate(deepcopy(self._state or {}))
        # A bounded native advance can pause inside the bot's private effect.
        # Its internal choice stage is unnecessary for the human interface.
        if result.get('actor') != 0:
            result['native_choice_context'] = None
        result.update(revision=self.revision, opponent=deepcopy(self.opponent_info), error=self.error,
                      native_engine=True, can_undo=False, human_games_train_model=False,
                      mode=self.mode, names=['You', self.descriptor.checkpoint_id], first_player=self.first,
                      move_count=len(self.moves), budget_exhausted=(result.get('outcome') == 'guard_stop'
                          or result.get('budget_exhausted', False)), presentation_version=2,
                      counts=self.catalog.catalog.get('counts', {}),
                      catalog=self.catalog.catalog['catalog_sha256'][:12])
        if self.watch:
            result.update(watch=True, watching=True, spectator=True,
                          names=[self.descriptor.checkpoint_id + ' · ' + side for side in ('A', 'B')],
                          deck_origins=deepcopy(self.deck_origin.get('decks', [])))
        result['public_open_decklists'] = [
            {'seat': i, 'label': (self.deck_origin['decks'][i]['label'] if self.watch else
                                'Your deck' if i == 0 else self.descriptor.checkpoint_id + ' deck'),
             'cards': self.catalog.count_deck(d)} for i, d in enumerate(self.decks)]
        result['cards'] = {c: self.catalog.card_def(c) for c in sorted(set(self.decks[0]) | set(self.decks[1]))}
        result['moves'] = self.catalog.translate(deepcopy(self.moves))
        result.setdefault('log', result['moves'][-100:])
        return result

    def close(self):
        rpc, self.rpc = self.rpc, None
        if rpc is not None:
            rpc.close()


class NativeApp:
    def __init__(self, *, catalog=None, rpc_factory=NativeRPC, model_resolver=resolve_model):
        self.catalog = catalog or NativeCatalog()
        self.rpc_factory, self.model_resolver = rpc_factory, model_resolver
        self.games, self.lock = {}, threading.Lock()
        self.key = secrets.token_urlsafe(24)

    def create(self, payload):
        if 'watch' in payload and type(payload['watch']) is not bool:
            raise NativePlayError('Choose a valid play or watch mode.')
        if payload.get('watch'):
            return self._create_watch(payload)
        old = self.games.get(payload.get('rematch_of')) if payload.get('rematch_of') else None
        if old is not None and old.watch:
            origins = old.deck_origin['decks']
            return self._create_watch({**payload, 'watch': True, 'model_track': 'cardnet',
                                       'left_deck': origins[0]['deck_id'],
                                       'right_deck': origins[1]['deck_id']})
        mode = old.mode if old is not None else payload.get('opponent', 'az_random')
        track = old.model_track if old is not None else payload.get('model_track', 'cardnet')
        if mode not in DECK_MODES or track not in PUBLIC_TRACKS:
            raise NativePlayError('Choose an available native model and deck mode.')
        seed = secrets.randbelow(2 ** 63)
        rng = random.Random(seed)
        colors = payload.get('colors', ['Amber', 'Amethyst'])
        human = (list(old.decks[0]) if old is not None else self.catalog.parse(payload['deck'])
                 if payload.get('deck') else self.catalog.generate(colors, rng))
        if old is not None:
            bot, origin = list(old.decks[1]), deepcopy(old.deck_origin)
        elif mode == 'az_mirror':
            bot, origin = list(human), {'kind': 'mirror', 'note': 'Copy of your declared deck.'}
        elif mode == 'az_random':
            bot = self.catalog.generate(rng.sample(COLORS, 2), rng)
            origin = {'kind': 'random', 'note': 'Independent legal random deck; no strength ranking.'}
        else:
            choice = next((d for d in self.catalog.discovery() if d['id'] == payload.get('discovery_deck')), None)
            if choice is None:
                raise NativePlayError('Choose one of the saved discovery decks.')
            bot = [c['id'] for c in choice['cards'] for _ in range(c['count'])]
            origin = {'kind': 'discovery', 'deck_id': choice['id'], 'label': choice['label'], **choice['origin']}
        self.catalog.validate(human); self.catalog.validate(bot)
        first_choice = payload.get('first', 'you')
        if first_choice not in ('you', 'bot', 'random'):
            raise NativePlayError('Choose who takes the first turn.')
        first = rng.randrange(2) if first_choice == 'random' else int(first_choice == 'bot')
        descriptor = self.model_resolver(PUBLIC_TRACKS[track])
        with self.lock:
            for gid, table in list(self.games.items()):
                if time.time() - table.touched > 86400:
                    table.close(); del self.games[gid]
            if len(self.games) >= 32:
                raise NativePlayError('Too many open tables. Finish an existing game first.')
            table = NativeTable(self.catalog, [human, bot], first, mode, track, origin,
                                descriptor=descriptor, rpc_factory=self.rpc_factory, seed=seed)
            gid = secrets.token_urlsafe(20)
            self.games[gid] = table
        return gid, table

    def _create_watch(self, payload):
        if payload.get('model_track', 'cardnet') != 'cardnet':
            raise NativePlayError('Watch mode uses the current champion on both sides.')
        saved = {d['id']: d for d in self.catalog.discovery()}
        if any(isinstance(payload.get(k), str) and payload[k].startswith('tournament:')
               for k in ('left_deck', 'right_deck')):
            saved.update({d['id']: d for d in self.catalog.tournament()})
        choices = [saved.get(payload.get(k)) for k in ('left_deck', 'right_deck')]
        if any(c is None for c in choices):
            raise NativePlayError('Choose a saved deck for each bot.')
        decks = [[c['id'] for c in d['cards'] for _ in range(c['count'])] for d in choices]
        for deck in decks:
            self.catalog.validate(deck)
        first = payload.get('first', 'random')
        if first not in ('you', 'bot', 'random'):
            raise NativePlayError('Choose which bot takes the first turn.')
        first = secrets.randbelow(2) if first == 'random' else int(first == 'bot')
        origin = {'kind': 'watch', 'decks': [
            {'deck_id': d['id'], 'label': d['label'], **deepcopy(d['origin'])} for d in choices]}
        descriptor = self.model_resolver(PUBLIC_TRACKS['cardnet'])
        with self.lock:
            for gid, table in list(self.games.items()):
                if time.time() - table.touched > 86400:
                    table.close(); del self.games[gid]
            if len(self.games) >= 32:
                raise NativePlayError('Too many open tables. Finish an existing game first.')
            table = NativeTable(self.catalog, decks, first, 'az_watch', 'cardnet', origin,
                                descriptor=descriptor, rpc_factory=self.rpc_factory, watch=True)
            gid = secrets.token_urlsafe(20)
            self.games[gid] = table
        return gid, table

    def close_watch(self, gid, revision):
        with self.lock:
            table = self.games.get(gid)
            if table is None:
                raise NativePlayError('This watch table has already closed.')
            with table.lock:
                if not table.watch:
                    raise NativePlayError('Only watch tables can be stopped here; your game stays open.')
                if type(revision) is not int or revision != table.revision:
                    raise NativePlayError('The table changed. Refresh before stopping it.')
                table.close()
                del self.games[gid]

    def close(self):
        for table in self.games.values():
            table.close()
