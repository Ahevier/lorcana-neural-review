"""Pinned T7-same for human play through our observation-only Rust bridge.

This module never trains or reads a moving "latest" checkpoint. Each table owns
one process, loaded once from verified artifacts. The referee alone applies a
numbered legal action. Unsupported positions stop clearly; no other bot takes
over. Mirror games and explicit public open-decklist games make both supplied
decklists legitimately known.
"""
from dataclasses import dataclass
from collections import Counter
import hashlib
import json
from pathlib import Path
import secrets
import time

from planner import ROOT
from planner.guest_match import Guest, GuestError, GuestPilot, card_definition, deck_list
from planner.az_public_replay import PublicReplay
from experiment_core import acting_seat


AZ_LABELS = {
    'az_random': 'Strongest confirmed · T7-same (random deck, open lists)',
    'az_discovery': 'Strongest confirmed · T7-same (saved discovery deck, open lists)',
    'az_mirror': 'Strongest confirmed · T7-same (mirror: your deck)',
}
LABEL = AZ_LABELS['az_mirror']
DISCOVERY_BANK = ROOT / 'planner/play_discovery_decks.json'
DISCOVERY_NOTE = 'Earlier deck rankings used older pilots; these are not T7-same rankings.'
MODEL = ROOT / 'planner/runs/az-overnight-20261122/T7/nets/T7-same.json'
ENCODER = ROOT / 'planner/runs/az-scale-20261120/encoder/encoder.json'
BRIDGE = ROOT / 'worktrees/planner-play-az/target/planner/planner_guest'
MODEL_SHA256 = 'd59fbd5503a94a5cba0219e2d2f3295338801e56575664989bf321135bf50be5'
WEIGHTS_SHA256 = '1eda651bcfd0c07a511985f5096842cf09990ffc9fc2b510e0f3d0adc25bb4ec'
ENCODER_SHA256 = '1b2576e8aa3875d3b86b52cb89da6c0818e94e3b64ba62a8119742297f16a89f'
ENCODER_WEIGHTS_SHA256 = 'fe5c2b6eead219f8d828391059282915ec3d9719857d4b425d6b94802591ec8f'
SCHEMA = '35a47abe02dd4eff6bd742178d8cdb99ed6ab79cf8f1233d48566dca6fc85273'


class AZPlayError(ValueError):
    """An unavailable or failed strongest-bot game, never a fallback request."""


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _sidecar(folder, name):
    if not isinstance(name, str) or not name or Path(name).name != name:
        raise AZPlayError('T7-same artifact names are invalid; the strongest bot is unavailable.')
    return folder / name


def discovery_choices(engine, path=None):
    """Validated saved deck counts and provenance, never a moving training input."""
    path = Path(path or DISCOVERY_BANK)
    try:
        with path.open('rb') as stream:
            data = stream.read(2 * 1024 * 1024 + 1)
        if len(data) > 2 * 1024 * 1024:
            raise ValueError('oversized bank')
        bank = json.loads(data)
        if bank.get('schema') != 'lorcana-play-discovery-decks/1' or not isinstance(bank.get('decks'), list):
            raise ValueError('unsupported bank')
        rows, used = [], set()
        for row in bank['decks'][:100]:
            did = row.get('id')
            if not isinstance(did, str) or not did or did in used or not isinstance(row.get('cards'), list):
                raise ValueError('invalid saved deck identity')
            counts = {}
            for card in row['cards']:
                cid, count = card.get('id'), card.get('count')
                if (not isinstance(cid, str) or cid in counts or type(count) is not int
                        or not 1 <= count <= 4 or cid not in engine.cards):
                    raise ValueError('invalid saved card counts')
                counts[cid] = count
            deck = [c for c, n in sorted(counts.items()) for _ in range(n)]
            if len(deck) != 60 or engine.validate_deck(deck):
                raise ValueError('saved deck is not legal in the current catalog')
            origin = row.get('origin') if isinstance(row.get('origin'), dict) else {}
            rows.append({'id': did, 'label': row.get('label') or did,
                         'colors': sorted(engine.deck_ink_colors(deck)),
                         'cards': [{'id': c, 'count': n} for c, n in sorted(counts.items())],
                         'origin': {**origin, 'bank_sha256': hashlib.sha256(data).hexdigest(),
                                    'ranking_note': DISCOVERY_NOTE}})
            used.add(did)
        if not rows:
            raise ValueError('empty deck bank')
        return rows
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise AZPlayError('Saved discovery decks are unavailable or invalid; no random substitute was loaded.') from exc


@dataclass(frozen=True)
class PinnedModel:
    model: Path = MODEL
    encoder: Path = ENCODER
    model_sha256: str = MODEL_SHA256
    weights_sha256: str = WEIGHTS_SHA256
    encoder_sha256: str = ENCODER_SHA256
    encoder_weights_sha256: str = ENCODER_WEIGHTS_SHA256
    schema_id: str = SCHEMA

    def verify(self):
        try:
            if sha256(self.model) != self.model_sha256 or sha256(self.encoder) != self.encoder_sha256:
                raise AZPlayError('The pinned T7-same model or encoder changed; the strongest bot is unavailable.')
            header = json.loads(self.model.read_text())
            encoder = json.loads(self.encoder.read_text())
            weights = _sidecar(self.model.parent, header.get('bin'))
            encoder_weights = _sidecar(self.encoder.parent, encoder.get('bin', {}).get('file'))
            if (header.get('bin_sha256') != self.weights_sha256
                    or encoder.get('bin', {}).get('sha256') != self.encoder_weights_sha256
                    or sha256(weights) != self.weights_sha256
                    or sha256(encoder_weights) != self.encoder_weights_sha256):
                raise AZPlayError('The pinned T7-same weights changed; the strongest bot is unavailable.')
            if (header.get('format') != 'lorcana-az-net/1' or encoder.get('format') != 'lorcana-encoder/1'
                    or header.get('moves') != 2 or header.get('dim') != encoder.get('dim')
                    or header.get('schema_id') != self.schema_id or encoder.get('schema_id') != self.schema_id):
                raise AZPlayError('T7-same and its encoder are incompatible; the strongest bot is unavailable.')
            return {'checkpoint_id': 'T7-same', 'model_file': str(self.model),
                    'model_sha256': self.model_sha256, 'weights_sha256': self.weights_sha256,
                    'encoder_file': str(self.encoder), 'encoder_sha256': self.encoder_sha256,
                    'encoder_weights_sha256': self.encoder_weights_sha256,
                    'schema_id': self.schema_id, 'move_feature_version': 2}
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            if isinstance(exc, AZPlayError):
                raise
            raise AZPlayError('The pinned T7-same artifacts could not be loaded; the strongest bot is unavailable.') from exc


class _ManagedGuest(Guest):
    def ask(self, message, expect, timeout=None):
        reply, seconds = super().ask(message, expect, timeout=timeout)
        if message.get('type') == 'hello':
            self.configuration = reply.get('configuration')
        return reply, seconds

    def __init__(self, *args, **kwargs):
        try:
            super().__init__(*args, **kwargs)
        except Exception:
            if hasattr(self, 'proc'):
                self.close()
            raise


def _verify_configuration(guest, pinned):
    config = getattr(guest, 'configuration', None)
    if not isinstance(config, dict):
        raise AZPlayError('The Rust bridge did not identify its loaded T7-same configuration.')
    fpu = config.get('fpu')
    net = config.get('net') if isinstance(config.get('net'), dict) else {}
    binary = config.get('bin') if isinstance(config.get('bin'), dict) else {}
    encoder = config.get('encoder') if isinstance(config.get('encoder'), dict) else {}
    if (config.get('kind') != 'az' or config.get('moves') != 2
            or config.get('schema_id') != pinned['schema_id']
            or config.get('simulations') != 64 or config.get('redeal') != 'known'
            or not str(config.get('mulligan', '')).startswith('value')
            or config.get('noise') is not False
            or config.get('cpuct') != 1.5 or type(fpu) not in (int, float) or abs(fpu - .2) > 1e-6
            or net.get('sha256') != pinned['model_sha256']
            or binary.get('sha256') != pinned['weights_sha256']
            or encoder.get('sha256') != pinned['encoder_sha256']):
        raise AZPlayError('The Rust bridge loaded a different model or search configuration. No replacement bot was loaded.')
    return config


def visible_look_choices(message):
    """Bind absolute look indices to the bot's already-sliced visible region.

    Presentation's generic pool lookup uses index directly; a look's index is
    absolute while visible_cards starts at offset. Only this AZ transport's
    legitimate bot-owned look is adjusted. Raw referee indices stay unchanged.
    """
    if message.get('type') != 'decide' or message.get('you') != 1:
        return
    state = message.get('state') or {}
    choice = state.get('choice') or {}
    if state.get('you') != 1 or choice.get('kind') != 'look' or choice.get('player') != 1:
        return
    visible, offset = choice.get('visible_cards'), choice.get('offset', 0)
    if not isinstance(visible, list) or type(offset) is not int:
        raise AZPlayError('The bot look-choice visibility is invalid; no replacement bot was loaded.')
    for action in message.get('actions', []):
        index = action.get('index')
        if not str(action.get('kind', '')).startswith('vm_look_') or type(index) is not int:
            continue
        relative = index - offset
        if not 0 <= relative < len(visible) or not isinstance(visible[relative], str):
            raise AZPlayError('The bot look choice does not match its visible cards; no replacement bot was loaded.')
        action['choice_card'] = visible[relative]


class AzPlayPilot:
    """GuestPilot-compatible chooser with strict pinned identity and no fallback."""
    def __init__(self, engine, decks, first_player=0, seat=1, *, model=None, bridge=None,
                 open_decklists=False, mode='az_mirror',
                 timeout=30, guest_factory=None):
        mirror = Counter(decks[0]) == Counter(decks[1])
        if seat != 1 or mode not in AZ_LABELS or (not mirror and open_decklists is not True):
            raise AZPlayError('Different decks require explicitly public open decklists; mirror play stays available.')
        self.engine, self.decks, self.seat = engine, [list(d) for d in decks], seat
        self.first, self.game = first_player, 'human-' + secrets.token_urlsafe(12)
        self.model = model or PinnedModel()
        pinned = self.model.verify()
        self.bridge = Path(bridge or BRIDGE)
        if not self.bridge.is_file():
            raise AZPlayError('The T7-same Rust bridge is unavailable. No replacement bot was loaded.')
        self.guest = None
        self.failed = False
        self.put_back = None
        command = [str(self.bridge), '--chooser', 'az', '--net', str(self.model.model),
                   '--encoder', str(self.model.encoder), '--az-sims', '64',
                   '--az-cpuct', '1.5', '--az-fpu', '0.2', '--az-redeal', 'known',
                   '--az-mulligan', 'value']
        try:
            self.guest = (guest_factory or _ManagedGuest)(command, timeout)
            self.model.verify()  # refuse a changed artifact during process startup
            configuration = _verify_configuration(self.guest, pinned)
            self._transport = self.guest.ask
            self.guest.ask = self._ask
            response, _ = self.guest.ask({'type': 'game_start', 'game': self.game, 'you': seat,
                'first_player': first_player, 'decks': [deck_list(engine, d) for d in decks],
                'cards': {engine.cards[c]['label']: card_definition(engine, c)
                          for c in sorted(set(decks[0]) | set(decks[1]))}}, ('ready', 'unsupported'))
            if response.get('type') != 'ready':
                raise AZPlayError('The T7-same Rust bridge does not support this deck. No replacement bot was loaded.')
            self.public_replay = PublicReplay(engine, first_player)
            self.delegate = GuestPilot(self.guest, engine, seat, self.game, first_player)
            self.info = {'track': mode, 'label': AZ_LABELS[mode], **pinned,
                         'algorithm': 'Rust policy/value network with Monte Carlo tree search',
                         'simulations': 64, 'search': {'sims': 64, 'cpuct': 1.5, 'fpu': .2},
                         'redeal': 'known', 'mulligan': 'value', 'open_decklists': True,
                         'knowledge_note': 'This web adapter may forget earlier reveals when rebuilding positions. '
                                           'It loads the confirmed T7-same network; '
                                           'its website play has not been established as identical to the benchmark.',
                         'loaded_at_unix': time.time(), 'frozen_for_game': True,
                         'human_games_train_model': False, 'training_games': None,
                         'bridge_file': str(self.bridge), 'bridge_sha256': sha256(self.bridge)}
            self.info['bridge_configuration'] = configuration
        except (GuestError, OSError, ValueError) as exc:
            self.close()
            if isinstance(exc, AZPlayError):
                raise
            raise AZPlayError('The T7-same Rust bridge could not start. No replacement bot was loaded.') from exc

    def attach(self, runner):
        self.delegate.attach(runner)
        return self

    def _ask(self, message, expect, *args, **kwargs):
        visible_look_choices(message)
        if message.get('type') == 'decide':
            replay = self.public_replay.snapshot()
            if replay is not None:
                message['public_replay'] = replay
        return self._transport(message, expect, *args, **kwargs)

    def mulligan(self, state):
        """Choose from only the bot's dealt hand, before the human submits theirs."""
        if self.put_back is not None:
            return list(self.put_back)
        try:
            hand = [self.engine.cards[str(c)]['label'] for c in state.players[self.seat].hand]
            reply, _ = self.guest.ask({'type': 'mulligan', 'game': self.game, 'you': self.seat,
                                     'first_player': self.first, 'hand': hand}, ('mulligan',))
            selected = reply.get('put_back')
            if (not isinstance(selected, list) or any(type(i) is not int or not 0 <= i < len(hand) for i in selected)
                    or len(set(selected)) != len(selected) or reply.get('disagreement')):
                raise GuestError('Invalid mulligan reply')
            self.put_back = sorted(selected)
            return list(self.put_back)
        except (GuestError, OSError, ValueError) as exc:
            self.failed = True
            self.close()
            raise AZPlayError('T7-same could not choose its opening hand. No replacement bot took over.') from exc

    def choose(self, view):
        if self.failed or self.guest is None:
            raise AZPlayError('The T7-same connection failed. This game has stopped; no other bot took over.')
        try:
            if self.delegate.runner is None or acting_seat(self.delegate.runner._state) != self.seat:
                raise GuestError('AZ bridge was asked to choose for the human seat')
            result = self.delegate.choose(view)
            if self.delegate.disagreements:
                raise GuestError('Rust bridge could not match the referee position')
            return result
        except (GuestError, OSError, ValueError, RuntimeError) as exc:
            self.failed = True
            self.close()
            raise AZPlayError('T7-same could not match this position to its Rust rules and legal actions. '
                              'The game has stopped; no replacement bot took over.') from exc

    def record(self, before, after, action, seat):
        self.delegate.record(before, after, action, seat)
        step = self.public_replay.record(before, after, action, seat)
        if step is not None:
            self.delegate.moves[-1]['action'] = step['action']
            self.delegate.moves[-1]['after'] = step['after']

    def close(self):
        if self.guest is not None:
            guest, self.guest = self.guest, None
            guest.close()

