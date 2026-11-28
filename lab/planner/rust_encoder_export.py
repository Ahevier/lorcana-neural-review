"""Export planner/encode.py's static tables for the Rust port of Encoder.position.

The Rust encoder (engine-rs crates/planner/src/encode.rs, PARITY.md checkpoint 4) needs exactly the
numbers Python builds once per engine: every card's float32 vector (Encoder.cards), the vocabulary
it was built from, the feature names and the width. They are written as

  <out>.json  a header: format, catalog and source hashes, dim, names, vocab, and one row per card
              (Python id, label, type, cost, inkable, song, printed keywords) in vector order;
  <out>.bin   the vectors, float32 little-endian, one row of card_dim values per header card.

Raw float32 bytes round-trip exactly. The engine is built as v4 builds it (planner/play_server.py,
planner/pilot3.py): Engine(load_catalog(output/core/executable-graph.jsonld)) and Encoder(engine).
Nothing here changes or trains anything.

The input order is the model's feature schema (<model>.schema.json, planner/feature_schema.py),
required: a model without one is refused. The header carries the schema's id (`schema_id`),
which the Rust Encoder::load recomputes from the header's names and V4::load matches against the
network file's.

  python3 -B -m planner.rust_encoder_export --out <engine-rs tree>/crates/planner/data/encoder-v4.json
  python3 -B -m planner.rust_encoder_export --out <...>/encoder-v4.json --check   # are the files current?
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

from planner import ROOT
from planner.encode import SLOTS, Encoder, Vocab
from planner.feature_schema import FORMAT as SCHEMA_FORMAT, SchemaError, model_schema, model_schema_path
from planner.match import engine_and_cards

FORMAT = 'lorcana-encoder/1'


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fnv1a64(data):
    """FNV-1a, 64 bits, as hex: the checksum the Rust loader verifies (it has no SHA-256 crate)."""
    h = 0xcbf29ce484222325
    for b in data:
        h = ((h ^ b) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return f'{h:016x}'


# The input order is the model's own feature schema, saved beside it (planner/feature_schema.py), never the
# one today's catalog would build: v4's was recovered from its training rows on November 18.
V4_MODEL = ROOT / 'planner/runs/night-20261117/v4/model.npz'


def build(model=V4_MODEL):
    E, _ = engine_and_cards()
    try:
        schema = model_schema(model)
        enc = Encoder(E, vocab=Vocab.from_dict(schema.require_vocab(str(model))))
        if enc.names != schema.names:
            raise SchemaError(f'{model}: planner/encode.py no longer gives the inputs of schema {schema.short()}')
    except SchemaError as e:
        raise SystemExit(f'refusing to export the encoder: {e}')
    ids = list(E.cards)                       # vector order: the catalog's definition order
    vectors = np.stack([enc.cards[cid] for cid in ids]).astype('<f4')
    if vectors.shape != (len(ids), enc.vocab.card_dim):
        raise SystemExit(f'unexpected vector shape {vectors.shape}')
    blob = vectors.tobytes()
    cards = []
    for cid in ids:
        c = E.cards[cid]
        cards.append({'id': cid, 'label': c['label'], 'type': c['type'], 'cost': c['cost'],
                      'inkable': bool(c['inkable']), 'song': bool(c['song']),
                      'keywords': dict(c['keywords'])})
    header = {
        'format': FORMAT,
        'made_by': 'planner/rust_encoder_export.py',
        'engine': 'Engine(load_catalog(output/core/executable-graph.jsonld)), as planner/play_server.py and planner/pilot3.py build it',
        'catalog_sha256': E.catalog['catalog_sha256'],
        'executable_graph_sha256': sha256(ROOT / 'output/core/executable-graph.jsonld'),
        'encode_py_sha256': sha256(ROOT / 'planner/encode.py'),
        'dim': enc.dim,
        'schema_id': schema.id,
        'schema_format': SCHEMA_FORMAT,
        'card_dim': enc.vocab.card_dim,
        'slots': SLOTS,
        'scalar_names': enc.scalar_names,
        'slot_names': enc.slot_names,
        'card_names': enc.vocab.card_names,
        'names': enc.names,
        'vocab': enc.vocab.as_dict(),
        'bin': {'dtype': 'float32', 'byteorder': 'little', 'rows': len(ids), 'cols': enc.vocab.card_dim,
                'sha256': hashlib.sha256(blob).hexdigest(), 'fnv1a64': fnv1a64(blob)},
        'cards': cards,
    }
    return header, blob


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', required=True, help='the header path (…/encoder-v4.json); the vectors go next to it as .bin')
    ap.add_argument('--check', action='store_true', help='only report whether the files on disk are current')
    ap.add_argument('--model', default=str(V4_MODEL), help="whose input order (<model>.vocab.json); default v4's")
    a = ap.parse_args()
    out = Path(a.out)
    if out.suffix != '.json':
        raise SystemExit('--out must name the .json header')
    header, blob = build(Path(a.model))
    sfile = model_schema_path(Path(a.model).resolve())
    header['vocab_from'] = str(sfile.relative_to(ROOT)) if sfile.is_relative_to(ROOT) else sfile.name
    header['bin']['file'] = out.with_suffix('.bin').name
    text = json.dumps(header, ensure_ascii=False, indent=None, separators=(',', ':')) + '\n'
    bin_path = out.with_suffix('.bin')
    if a.check:
        same = out.exists() and bin_path.exists() and out.read_text() == text and bin_path.read_bytes() == blob
        print('current' if same else 'OUT OF DATE')
        sys.exit(0 if same else 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    bin_path.write_bytes(blob)
    print(f"wrote {out} and {bin_path.name}: {header['bin']['rows']} cards x {header['card_dim']}, dim {header['dim']}, "
          f"catalog {header['catalog_sha256'][:12]}")


if __name__ == '__main__':
    main()
