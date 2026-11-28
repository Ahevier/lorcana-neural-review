"""Feature schemas: exactly which inputs a board-score network reads, in which order.

A network reads its inputs by position, so a model, the rows it trains on, the Rust encoder
tables and the Rust network file must all agree on one ordered list of feature names. A
schema is that list, its length (dim) and the vocabulary it was built from (planner/encode.py
Vocab.as_dict; None for features that do not come from the encoder), with an id:

    schema_id = sha256 of the canonical JSON of {"dim": dim, "format": FORMAT, "names": names}

Canonical JSON: keys sorted, no whitespace (separators ',' and ':'), ASCII only (every other
character written as \\uXXXX, as json.dumps(..., ensure_ascii=True) writes it).
crates/planner/src/schema.rs computes the same bytes and the same id; both test suites pin the
same known answers (test_feature_schema.py, schema.rs).

Where a schema lives. Each is mandatory: every reader refuses a missing or mismatched one, with
no fallback (it never rebuilds an order from today's catalog):

  <model>.schema.json        beside every model.npz (valuenet.py writes it; pilot3.py,
                              rust_weights_export.py and rust_encoder_export.py read it). A new
                              model also carries the id in its npz `extra`.
  <data folder>/schema.json  beside every folder of training rows (planner/selfplay.py and
                              planner/rust_selfplay_data.py convert write it; valuenet.py reads it)
  encoder file header        `schema_id` (rust_encoder_export.py; Rust Encoder::load checks it
                              against the header's own names)
  network file header        `schema_id` (rust_weights_export.py; Rust V4::load requires the
                              encoder's id to equal the network's)
  Rust self-play run folder  schema.json, and `features.schema_id` in every game record

A model's old <model>.vocab.json (v4 has one; the play server's running copy reads it) may stay
beside the schema, but it must then hold exactly the schema's vocabulary.

  python3 -B -m planner.feature_schema show <schema file | model.npz | data folder>
  python3 -B -m planner.feature_schema migrate-v4     # writes v4's model.schema.json (checked)
  python3 -B -m planner.feature_schema migrate-data --folder <data folder>   # from its vocab.json
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from planner import ROOT

FORMAT = 'lorcana-feature-schema/1'
FEATURES_ENCODER = 'planner/encode.py Encoder.position (Rust: crates/planner/src/encode.rs Encoder::position)'
V4_MODEL = ROOT / 'planner/runs/night-20261117/v4/model.npz'


class SchemaError(Exception):
    """A missing, damaged or mismatched feature schema. Never caught to fall back to anything."""


def canonical(dim, names):
    """The bytes the schema id hashes."""
    return json.dumps({'dim': int(dim), 'format': FORMAT, 'names': list(names)}, sort_keys=True,
                      separators=(',', ':'), ensure_ascii=True).encode('ascii')


def schema_id(dim, names):
    return hashlib.sha256(canonical(dim, names)).hexdigest()


def encoder_names(vocab):
    """The names planner/encode.py's Encoder gives for a vocabulary (dict or Vocab)."""
    from planner.encode import Vocab, feature_names
    return feature_names(vocab if isinstance(vocab, Vocab) else Vocab.from_dict(vocab))


class Schema:
    def __init__(self, names, vocab=None, features=FEATURES_ENCODER, extra=None):
        self.names = [str(n) for n in names]
        self.dim = len(self.names)
        self.vocab = None if vocab is None else {k: list(v) for k, v in dict(vocab).items()}
        self.features = features
        self.extra = dict(extra or {})
        self.id = schema_id(self.dim, self.names)

    @classmethod
    def from_vocab(cls, vocab, **kw):
        """The schema of planner/encode.py's features for this vocabulary."""
        from planner.encode import Vocab
        d = vocab.as_dict() if isinstance(vocab, Vocab) else dict(vocab)
        return cls(encoder_names(d), d, **kw)

    def as_dict(self):
        out = {'format': FORMAT, 'schema_id': self.id, 'dim': self.dim, 'features': self.features,
               'names': self.names, 'vocab': self.vocab}
        if self.extra:
            out['extra'] = self.extra
        return out

    @classmethod
    def from_dict(cls, d, where='schema'):
        """Checks everything a schema file states: format, dim, unique names, the id, and that the
        vocabulary (when there is one) gives exactly these names."""
        if not isinstance(d, dict):
            raise SchemaError(f'{where}: not a schema (a JSON object was expected)')
        if d.get('format') != FORMAT:
            raise SchemaError(f"{where}: format {d.get('format')!r}, expected {FORMAT!r}")
        names = d.get('names')
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            raise SchemaError(f'{where}: names must be a list of strings')
        if d.get('dim') != len(names):
            raise SchemaError(f"{where}: dim {d.get('dim')!r} but {len(names)} names")
        if len(set(names)) != len(names):
            raise SchemaError(f'{where}: feature names repeat')
        stated = d.get('schema_id')
        got = schema_id(len(names), names)
        if stated != got:
            raise SchemaError(f'{where}: schema_id {stated!r} does not match its names (computed {got})')
        vocab = d.get('vocab')
        if vocab is not None:
            try:
                from_vocab = encoder_names(vocab)
            except Exception as e:                          # a damaged vocabulary is a schema error
                raise SchemaError(f'{where}: vocab is not a planner/encode.py vocabulary ({e!r})') from None
            if from_vocab != names:
                raise SchemaError(f"{where}: the vocab gives other names than the schema lists "
                                  f"({_first_difference(from_vocab, names)})")
        s = cls(names, vocab, d.get('features', ''), d.get('extra'))
        assert s.id == got
        return s

    def require_vocab(self, where):
        if self.vocab is None:
            raise SchemaError(f'{where}: schema {self.id[:12]} has no vocabulary; planner/encode.py cannot build its '
                              f'features ({self.features or "unknown features"})')
        return self.vocab

    def short(self):
        return f'{self.id[:12]} ({self.dim} features)'


def _first_difference(a, b):
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return f'first difference at {i}: {x!r} vs {y!r}'
    return f'lengths {len(a)} and {len(b)}'


def read(path):
    """A schema file, checked (SchemaError if missing or damaged)."""
    path = Path(path)
    if not path.exists():
        raise SchemaError(f'{path}: missing feature schema')
    try:
        d = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        raise SchemaError(f'{path}: unreadable feature schema ({e})') from None
    return Schema.from_dict(d, where=str(path))


def write(path, schema):
    path = Path(path)
    if path.exists():
        old = read(path)
        if old.id != schema.id:
            raise SchemaError(f'{path} already holds schema {old.short()}, not {schema.short()}; refusing to replace it')
    path.write_text(json.dumps(schema.as_dict(), indent=1) + '\n')
    return path


def same(a, b, what):
    """SchemaError unless two schemas are the same (by id)."""
    if a.id != b.id:
        raise SchemaError(f'{what}: feature schemas differ: {a.short()} vs {b.short()}')
    return a


# ---------------------------------------------------------------------------- models
def model_schema_path(model_path):
    p = Path(model_path)
    return p.with_name(p.stem + '.schema.json')


def legacy_vocab_path(model_path):
    p = Path(model_path)
    return p.with_name(p.stem + '.vocab.json')


def model_schema(model_path):
    """The schema saved beside a model. SchemaError if it is missing or damaged, or if an old
    <model>.vocab.json beside it holds another vocabulary."""
    sp = model_schema_path(model_path)
    if not sp.exists():
        raise SchemaError(f'{model_path}: the model carries no feature schema ({sp.name} is missing); a model must say '
                          f'which inputs it reads, in which order (planner/feature_schema.py)')
    s = read(sp)
    old = legacy_vocab_path(model_path)
    if old.exists():
        try:
            vocab = json.loads(old.read_text())
        except ValueError as e:
            raise SchemaError(f'{old}: unreadable ({e})') from None
        if s.vocab != {k: list(v) for k, v in vocab.items()}:
            raise SchemaError(f'{old} holds another input order than {sp.name}; a model has one schema')
    return s


def check_model(model_path, inputs, extra=None):
    """A model's schema, checked against the network: its input count, and the id the npz carries
    in `extra` when it carries one (every model valuenet.py saves does; v4 predates that)."""
    s = model_schema(model_path)
    if int(inputs) != s.dim:
        raise SchemaError(f'{model_path}: the network takes {inputs} inputs, its schema {s.short()} lists {s.dim}')
    stated = (extra or {}).get('schema_id')
    if stated is not None and stated != s.id:
        raise SchemaError(f'{model_path}: the npz says schema {stated[:12]}, {model_schema_path(model_path).name} '
                          f'is {s.short()}')
    return s


def save_model_schema(model_path, schema):
    return write(model_schema_path(model_path), schema)


# ---------------------------------------------------------------------------- data folders
def data_schema_path(folder):
    return Path(folder) / 'schema.json'


def data_schema(folder):
    """The schema a folder's rows were encoded with. SchemaError if it is missing or damaged."""
    p = data_schema_path(folder)
    if not p.exists():
        raise SchemaError(f'{folder}: the rows carry no feature schema (schema.json is missing); refusing rows whose '
                          f'input order is unknown')
    return read(p)


def save_data_schema(folder, schema):
    return write(data_schema_path(folder), schema)


# ---------------------------------------------------------------------------- migration
def migrate_v4(model=V4_MODEL, encoder_file=None, log=print):
    """v4's schema, built from the input order pinned beside it (model.vocab.json, recovered from its
    training rows on November 18), checked against planner/encode.py's encoder with the real
    engine and against the Rust encoder file's names, then written as model.schema.json."""
    model = Path(model)
    vocab_file = legacy_vocab_path(model)
    vocab = json.loads(vocab_file.read_text())
    schema = Schema.from_vocab(vocab, extra={'made_from': str(vocab_file.relative_to(ROOT)),
                                             'made_by': 'planner/feature_schema.py migrate-v4'})
    from planner.encode import Encoder, Vocab
    from planner.match import engine_and_cards
    from planner.valuenet import Net
    E, _ = engine_and_cards()
    enc = Encoder(E, vocab=Vocab.from_dict(vocab))
    if enc.names != schema.names:
        raise SchemaError(f'the encoder gives other names for v4\'s order ({_first_difference(enc.names, schema.names)})')
    net = Net.load(model)
    if net.sizes[0] != schema.dim:
        raise SchemaError(f'v4 takes {net.sizes[0]} inputs, the schema lists {schema.dim}')
    if encoder_file:
        h = json.loads(Path(encoder_file).read_text())
        if h['names'] != schema.names or h['vocab'] != schema.vocab:
            raise SchemaError(f'{encoder_file}: names or vocab differ from v4\'s pinned order')
    sp = model_schema_path(model)
    if sp.exists():
        same(read(sp), schema, str(sp))
        log(f'{sp} is already current: schema {schema.id}')
    else:
        save_model_schema(model, schema)
        log(f'wrote {sp}: schema {schema.id} ({schema.dim} features)')
    model_schema(model)                       # and the old vocab.json beside it agrees
    return schema


def migrate_data(folder, log=print):
    """schema.json for an old data folder from the vocab.json written with its rows; checks that the
    rows have that many features."""
    import numpy as np
    folder = Path(folder)
    vocab = json.loads((folder / 'vocab.json').read_text())
    schema = Schema.from_vocab(vocab, extra={'made_from': 'vocab.json', 'made_by': 'planner/feature_schema.py migrate-data'})
    files = sorted(folder.glob('rows-*.npz'))
    if not files:
        raise SchemaError(f'{folder}: no rows-*.npz')
    for f in files:
        with np.load(f) as z:
            if z['X'].shape[1] != schema.dim:
                raise SchemaError(f"{f}: {z['X'].shape[1]} features, the vocab gives {schema.dim}")
    save_data_schema(folder, schema)
    log(f'wrote {data_schema_path(folder)}: schema {schema.id}')
    return schema


def describe(target):
    p = Path(target)
    if p.is_dir():
        s = data_schema(p)
    elif p.suffix == '.npz':
        s = model_schema(p)
    else:
        s = read(p)
    return s


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('show')
    s.add_argument('target')
    m = sub.add_parser('migrate-v4')
    m.add_argument('--model', default=str(V4_MODEL))
    m.add_argument('--encoder', help='also check this Rust encoder file (encoder-v4.json) against the order')
    d = sub.add_parser('migrate-data')
    d.add_argument('--folder', required=True)
    a = ap.parse_args()
    try:
        if a.cmd == 'show':
            sch = describe(a.target)
            print(json.dumps({'schema_id': sch.id, 'dim': sch.dim, 'features': sch.features,
                              'has_vocab': sch.vocab is not None, 'first': sch.names[:3], 'last': sch.names[-3:]}, indent=1))
        elif a.cmd == 'migrate-v4':
            migrate_v4(a.model, a.encoder)
        else:
            migrate_data(a.folder)
    except SchemaError as e:
        sys.exit(f'feature schema: {e}')


if __name__ == '__main__':
    main()
