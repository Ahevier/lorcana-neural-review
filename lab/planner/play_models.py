"""Frozen, verified checkpoint choices for human play; never training inputs.

The CardNet choice is an explicitly pinned, evaluated checkpoint. The legacy
experimental choice advances only when the T11 log names a finished checkpoint.
A table resolves its choice once and keeps that descriptor for the whole game.
"""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from planner import ROOT


T7_TRACK = 't7_confirmed'
T11_TRACK = 't11_experimental'
CARDNET_TRACK = 'cardnet_t39_d'
CHAMPION_TRACK = 'cardnet_air_g8'
CHAMPION_MODEL = Path('planner/play_champion/air-g8/net-008.json')
CHAMPION_RECORD = Path('planner/play_champion/air-g8/champion.json')
CHAMPION_RECORD_SHA256 = '2ba0e069176af4a6cbb51d66e594dc2127623df5c061e62328e9c63123dd50d7'
CHAMPION_MODEL_SHA256 = 'e8a50b26f24a29abe3ca1d8585a33b2459c3df89c1817b3382ec33199f4c7412'
CHAMPION_WEIGHTS_SHA256 = 'c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab'
CHAMPION_SOURCE = 'd28f5cb99c2e6f48c240e70579644b6a230042be'
CARDNET_MODEL = Path('planner/runs/cardnet-meaning-20261124/arms/D/loop/nets/net-008.json')
CARDNET_MODEL_SHA256 = '8e3eb0758916bb4696695735703c98056fccbe99ce29aafa0367b68e2dffdb8a'
CARDNET_WEIGHTS_SHA256 = '569786c68e9963396b4576c89b24e85d529283515c073f4bb0e3c277853d7677'
CARDNET_TOKENS_SHA256 = 'b02f94f2a2f36bbd7d8a738af500c80f2fe3ad0bbdaccf5247c7c8fbd3021ead'
CARDNET_GRAPH_SHA256 = '385e8f58db8b4a317bf5d9e68ae26c5863a6a45b40412c1cfcd8625fc21a7a81'
CARDNET_PARTS_SHA256 = 'e4f993c0080815a5533b827600ed65b72f184d4cf6a8d6d6b2c5ce9d1dd89354'
CARDNET_SOURCE = '8738b01cd09e6c3a5f6d99a87611f8fabb49655a'
T11_RUN = Path('planner/runs/az-loop-v4-20261122')
ENCODER_PATH = Path('planner/runs/az-scale-20261120/encoder/encoder.json')
SCHEMA = '35a47abe02dd4eff6bd742178d8cdb99ed6ab79cf8f1233d48566dca6fc85273'
ENCODER_SHA256 = '1b2576e8aa3875d3b86b52cb89da6c0818e94e3b64ba62a8119742297f16a89f'
ENCODER_WEIGHTS_SHA256 = 'fe5c2b6eead219f8d828391059282915ec3d9719857d4b425d6b94802591ec8f'
T7_MODEL_SHA256 = 'd59fbd5503a94a5cba0219e2d2f3295338801e56575664989bf321135bf50be5'
T7_WEIGHTS_SHA256 = '1eda651bcfd0c07a511985f5096842cf09990ffc9fc2b510e0f3d0adc25bb4ec'
T7_SOURCE = '7138670794dae697f348fe9091ca1a77b4dab70f'
T11_SOURCE = '5b62f4b0a6a890b0ebb50b0e057a31cc21487d66'
T11_PYTHON_SOURCE = '9074e9ccb1f0a9e7becbcefa7e06ee6043969729'
LABELS = {T7_TRACK: 'Confirmed champion · T7-same',
          T11_TRACK: 'Latest completed T11 · experimental',
          CARDNET_TRACK: 'Earlier CardNet · T39-D',
          CHAMPION_TRACK: 'Current champion · Air G8'}


class PlayModelError(ValueError):
    pass


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _sidecar(header_path, name):
    if not isinstance(name, str) or not name or Path(name).name != name:
        raise PlayModelError('Invalid checkpoint sidecar name.')
    return header_path.parent / name


def _read_pair(path):
    raw = path.read_bytes()
    header = json.loads(raw)
    blob_path = _sidecar(path, header.get('bin'))
    blob = blob_path.read_bytes()
    if _hash(blob) != header.get('bin_sha256'):
        raise PlayModelError('Checkpoint weights are incomplete or changed.')
    arrays = header.get('arrays')
    if not isinstance(arrays, dict) or not arrays:
        raise PlayModelError('Checkpoint has no weight layout.')
    ends = []
    for row in arrays.values():
        if (not isinstance(row, list) or len(row) != 2
                or any(type(n) is not int or n < 0 for n in row)):
            raise PlayModelError('Checkpoint weight layout is invalid.')
        ends.append(sum(row))
    if len(blob) != 4 * max(ends):
        raise PlayModelError('Checkpoint weights have the wrong length.')
    if path.read_bytes() != raw:
        raise PlayModelError('Checkpoint changed while it was being selected.')
    return header, _hash(raw), _hash(blob)


@dataclass(frozen=True)
class ModelDescriptor:
    track: str
    label: str
    checkpoint_id: str
    model: Path
    encoder: Path
    model_sha256: str
    weights_sha256: str
    encoder_sha256: str
    encoder_weights_sha256: str
    schema_id: str
    move_feature_version: int
    dim: int
    move_dim: int
    card_dim: int
    h1: int
    h2: int
    p: int
    source_commit: str
    completion_evidence: str
    note: str

    @property
    def moves(self):
        return self.move_feature_version

    def public(self):
        return {'track': self.track, 'label': self.label,
                'checkpoint_id': self.checkpoint_id,
                'move_feature_version': self.move_feature_version,
                'available': True, 'note': self.note}

    def verify(self):
        """Verify this exact frozen choice; never resolve a newer checkpoint."""
        try:
            header, model_hash, weights_hash = _read_pair(self.model)
            eraw = self.encoder.read_bytes()
            enc = json.loads(eraw)
            eb = enc.get('bin', {})
            eblob = _sidecar(self.encoder, eb.get('file')).read_bytes()
            if (model_hash != self.model_sha256 or weights_hash != self.weights_sha256
                    or _hash(eraw) != self.encoder_sha256
                    or _hash(eblob) != self.encoder_weights_sha256
                    or eb.get('sha256') != self.encoder_weights_sha256
                    or header.get('encoder_sha256') != self.encoder_sha256):
                raise PlayModelError('The selected checkpoint or encoder changed.')
            if (header.get('format') != 'lorcana-az-net/1'
                    or enc.get('format') != 'lorcana-encoder/1'
                    or header.get('moves') != self.move_feature_version
                    or header.get('schema_id') != self.schema_id
                    or enc.get('schema_id') != self.schema_id
                    or any(header.get(k) != getattr(self, k)
                           for k in ('dim', 'move_dim', 'card_dim', 'h1', 'h2', 'p'))
                    or enc.get('dim') != self.dim or enc.get('card_dim') != self.card_dim):
                raise PlayModelError('The selected checkpoint and encoder are incompatible.')
            return {**self.public(), 'model_track': self.track,
                    'model_file': str(self.model), 'model_sha256': self.model_sha256,
                    'weights_sha256': self.weights_sha256,
                    'encoder_file': str(self.encoder), 'encoder_sha256': self.encoder_sha256,
                    'encoder_weights_sha256': self.encoder_weights_sha256,
                    'schema_id': self.schema_id, 'source_commit': self.source_commit,
                    'architecture': {k: getattr(self, k) for k in ('dim', 'move_dim', 'card_dim', 'h1', 'h2', 'p')},
                    'completion_evidence': json.loads(self.completion_evidence),
                    'frozen_for_game': True}
        except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
            if isinstance(exc, PlayModelError):
                raise
            raise PlayModelError('The selected checkpoint could not be verified.') from exc


@dataclass(frozen=True)
class CardNetDescriptor:
    """An explicit evaluated CardNet choice, never the newest file by timestamp."""
    model: Path
    encoder: Path
    kind: str = 'cardnet'
    track: str = CARDNET_TRACK
    label: str = LABELS[CARDNET_TRACK]
    checkpoint_id: str = 'T39-D-net-008'
    move_feature_version: int = 4
    model_sha256: str = CARDNET_MODEL_SHA256
    weights_sha256: str = CARDNET_WEIGHTS_SHA256
    encoder_sha256: str = ENCODER_SHA256
    encoder_weights_sha256: str = ENCODER_WEIGHTS_SHA256
    schema_id: str = SCHEMA
    tokens_sha256: str = CARDNET_TOKENS_SHA256
    graph_sha256: str = CARDNET_GRAPH_SHA256
    parts_sha256: str = CARDNET_PARTS_SHA256
    source_commit: str = CARDNET_SOURCE
    cpuct: float = .75
    generation: int = 8
    recommended: bool = False
    selection_file: Path = None
    selection_sha256: str = ''
    note: str = ('Earlier completed CardNet, preserved as a historical option. '
                 'Runs locally; frozen for this game.')

    @property
    def moves(self):
        return self.move_feature_version

    def public(self):
        return {'track': self.track, 'label': self.label, 'checkpoint_id': self.checkpoint_id,
                'move_feature_version': self.moves, 'available': True, 'note': self.note,
                'recommended': self.recommended, 'default': self.recommended}

    def verify(self):
        try:
            header, model_hash, weights_hash = _read_pair(self.model)
            eraw = self.encoder.read_bytes()
            enc = json.loads(eraw)
            eb = enc.get('bin', {})
            eblob = _sidecar(self.encoder, eb.get('file')).read_bytes()
            if (model_hash != self.model_sha256 or weights_hash != self.weights_sha256
                    or _hash(eraw) != self.encoder_sha256
                    or _hash(eblob) != self.encoder_weights_sha256
                    or eb.get('sha256') != self.encoder_weights_sha256):
                raise PlayModelError('The selected CardNet checkpoint or encoder changed.')
            reader = header.get('reader') or {}
            config = header.get('config') or {}
            expected_config = {'d_tok': 32, 'd_card': 48, 'd_ent': 64, 'd_known': 32,
                'd_pend': 48, 'd_pick': 32, 'h1': 256, 'h2': 128, 'p': 64,
                'n_scalars': 235, 'n_dyn': 40, 'n_zones': 5, 'n_kinds': 19,
                'move_nums': 135, 'vocab': 5231}
            if (header.get('format') != 'lorcana-cardnet/3' or header.get('generation') != self.generation
                    or header.get('tokens_sha256') != self.tokens_sha256
                    or header.get('graph_sha256') != self.graph_sha256
                    or reader.get('kind') != 'parts' or reader.get('parts_sha256') != self.parts_sha256
                    or any(config.get(k) != v for k, v in expected_config.items())
                    or enc.get('format') != 'lorcana-encoder/1'
                    or enc.get('schema_id') != self.schema_id
                    or enc.get('dim') != 1000 or enc.get('card_dim') != 134):
                raise PlayModelError('The selected CardNet and its observation tables are incompatible.')
            if self.selection_file is not None:
                selection_raw = self.selection_file.read_bytes()
                if _hash(selection_raw) != self.selection_sha256:
                    raise PlayModelError('The selected champion evidence changed.')
                record = json.loads(selection_raw)
                if (record.get('format') != 'lorcana-play-champion/1'
                        or record.get('track') != self.track
                        or record.get('checkpoint_id') != self.checkpoint_id
                        or record.get('model_file') != self.model.name
                        or record.get('model_sha256') != self.model_sha256
                        or record.get('weights_sha256') != self.weights_sha256
                        or record.get('generation') != self.generation
                        or record.get('source_commit') != self.source_commit):
                    raise PlayModelError('The selected champion evidence and checkpoint disagree.')
                evidence = record['selection']
            else:
                evidence = {'kind': 'completed_selected_cardnet',
                    'record': 'planner/runs/cardnet-meaning-20261124/result.json',
                    'completion_log': 'planner/runs/cardnet-meaning-20261124/arms/D/loop/gens.jsonl',
                    'generation': 8, 'selection': 'predeclared engineering default; transfer comparisons inconclusive',
                    'strength_reference': 'T11-b3-net-008', 'strength_win_fraction': .583}
            return {**self.public(), 'kind': self.kind, 'model_track': self.track,
                'model_file': str(self.model), 'model_sha256': self.model_sha256,
                'weights_sha256': self.weights_sha256, 'encoder_file': str(self.encoder),
                'encoder_sha256': self.encoder_sha256,
                'encoder_weights_sha256': self.encoder_weights_sha256,
                'schema_id': self.schema_id, 'source_commit': self.source_commit,
                'tokens_sha256': self.tokens_sha256, 'graph_sha256': self.graph_sha256,
                'parts_sha256': self.parts_sha256, 'reader': 'parts', 'residual': 'on',
                'cpuct': self.cpuct,
                'architecture': dict(config), 'frozen_for_game': True,
                'completion_evidence': evidence}
        except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
            if isinstance(exc, PlayModelError):
                raise
            raise PlayModelError('The selected CardNet checkpoint could not be verified.') from exc


def _completed_t11(root):
    run = root / T11_RUN
    identity = json.loads((run / 'identity.json').read_text())
    if identity.get('commit') != T11_SOURCE or identity.get('dirty') is not False:
        raise PlayModelError('T11 does not identify the registered frozen native source.')
    candidates = []
    for block in run.glob('b[0-9]*'):
        if not block.is_dir() or not block.name[1:].isdigit():
            continue
        log = block / 'loop/gens.jsonl'
        if not log.is_file():
            continue
        raw = log.read_bytes()
        # A writer may currently be appending the final line. Only newline-terminated
        # records are completion evidence; an incomplete tail is not a checkpoint.
        lines = raw.splitlines(keepends=True)
        for line_number, line in enumerate(lines, 1):
            if not line.endswith(b'\n'):
                continue
            if not line.strip():
                continue
            row = json.loads(line)
            gen = row.get('gen')
            training = row.get('training') or {}
            if type(gen) is not int or gen < 0 or training.get('steps', 0) <= 0:
                continue
            expected = block / f'loop/nets/net-{gen + 1:03d}.json'
            if Path(row.get('next', '')).resolve() != expected.resolve():
                raise PlayModelError('T11 completion points outside its registered checkpoint path.')
            candidates.append((int(block.name[1:]), gen + 1, expected,
                               {'run': str(T11_RUN), 'block': int(block.name[1:]),
                                'generation': gen + 1, 'log': str(log.relative_to(root)),
                                'line': line_number, 'completion_row_sha256': _hash(line),
                                'training_steps': training['steps'],
                                'selfplay': row.get('selfplay', {})}))
    if not candidates:
        raise PlayModelError('T11 has no completed training checkpoint yet.')
    return max(candidates, key=lambda row: row[:2])


def resolve_model(track=T7_TRACK, root=ROOT):
    """Select and freeze a completed checkpoint at the start of one game."""
    root = Path(root).resolve()
    try:
        if track == CHAMPION_TRACK:
            descriptor = CardNetDescriptor(root / CHAMPION_MODEL, root / ENCODER_PATH,
                track=CHAMPION_TRACK, label=LABELS[CHAMPION_TRACK], checkpoint_id='Air-G8-net-008',
                model_sha256=CHAMPION_MODEL_SHA256, weights_sha256=CHAMPION_WEIGHTS_SHA256,
                encoder_sha256=ENCODER_SHA256, encoder_weights_sha256=ENCODER_WEIGHTS_SHA256,
                source_commit=CHAMPION_SOURCE, recommended=True,
                selection_file=root / CHAMPION_RECORD, selection_sha256=CHAMPION_RECORD_SHA256,
                note=('Selected Air G8: 52.1% against Pro G10 over 4,032 paired development games '
                      '(95% interval 50.6–53.5%). Uses 64 simulations and the winning-turn safeguard. '
                      'Runs offline; fixed for the whole match.'))
            descriptor.verify()
            return descriptor
        elif track == CARDNET_TRACK:
            descriptor = CardNetDescriptor(root / CARDNET_MODEL, root / ENCODER_PATH,
                encoder_sha256=ENCODER_SHA256, encoder_weights_sha256=ENCODER_WEIGHTS_SHA256)
            descriptor.verify()
            return descriptor
        elif track == T7_TRACK:
            model = root / 'planner/runs/az-overnight-20261122/T7/nets/T7-same.json'
            expected_model, expected_weights = T7_MODEL_SHA256, T7_WEIGHTS_SHA256
            checkpoint, moves, source = 'T7-same', 2, T7_SOURCE
            evidence = {'kind': 'confirmed_champion',
                        'record': 'planner/runs/az-overnight-20261122/T7/champion.json'}
            note = 'Passed its direct champion comparison. Frozen T7 checkpoint.'
        elif track == T11_TRACK:
            block, gen, model, evidence = _completed_t11(root)
            header, expected_model, expected_weights = _read_pair(model)
            if header.get('generation') != gen or header.get('moves') != 4:
                raise PlayModelError('T11 completion and checkpoint version do not agree.')
            checkpoint, moves, source = f'T11-b{block}-net-{gen:03d}', 4, T11_SOURCE
            evidence['python_source_commit'] = T11_PYTHON_SOURCE
            note = 'Completed training checkpoint; not yet confirmed stronger than T7. Frozen for this game.'
        else:
            raise PlayModelError('Choose cardnet_air_g8, cardnet_t39_d, t7_confirmed or t11_experimental.')
        descriptor = ModelDescriptor(
            track, LABELS[track], checkpoint, model, root / ENCODER_PATH,
            expected_model, expected_weights, ENCODER_SHA256, ENCODER_WEIGHTS_SHA256,
            SCHEMA, moves, 1000, {2: 752, 4: 824}[moves], 134, 256, 128, 64,
            source, json.dumps(evidence, sort_keys=True), note)
        descriptor.verify()
        return descriptor
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        if isinstance(exc, PlayModelError):
            raise
        raise PlayModelError('The requested completed checkpoint is unavailable.') from exc


def list_models(root=ROOT):
    rows = []
    for track in (CHAMPION_TRACK, CARDNET_TRACK, T7_TRACK, T11_TRACK):
        try:
            rows.append(resolve_model(track, root).public())
        except PlayModelError as exc:
            rows.append({'track': track, 'label': LABELS[track], 'checkpoint_id': None,
                         'move_feature_version': 2 if track == T7_TRACK else 4,
                         'available': False, 'note': str(exc)})
    return rows
