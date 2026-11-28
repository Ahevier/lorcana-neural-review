"""Export a board-score network (planner/valuenet.py) for the Rust planner (crates/planner).

The network is loaded with valuenet.Net.load and the standardisation is folded into the
first layer exactly as planner/pilot3.py `_model` does, in float64:

    W0' = W0 / std[:, None]            b0' = b0 - (mean / std) @ W0

The folded layers are then checked bit for bit against pilot3._model itself, so the Rust
side gets exactly the numbers ValuePlannerPilot._value multiplies by.

Output (two files next to each other):
  <out>.bin   every layer's W (row-major, [inputs][outputs]) then its b, as raw
              little-endian float64, layer after layer, nothing else
  <out>.json  layer shapes and offsets (in float64 elements), activations, the sha256
              of <out>.bin and of the source model file

The .bin is read back and compared bit for bit before the script reports success.

The model must carry its feature schema (<model>.schema.json, planner/feature_schema.py); the
export refuses one without it, or whose schema does not fit the network, and writes the
schema's id into the .json header (`schema_id`). The Rust side (crates/planner/src/scorer.rs
V4::load) refuses a network whose schema_id is not the encoder file's.

  python3 -B -m planner.rust_weights_export --model planner/runs/night-20261117/v4/model.npz \
      --out worktrees/planner-net/crates/planner/data/v4-net
"""
import argparse
import hashlib
import json
import platform
from pathlib import Path

import numpy as np

from planner import ROOT
from planner.valuenet import Net

FORMAT = 'lorcana-planner-net/1'


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def fold(path):
    """planner/pilot3.py `_model`, line for line (float64)."""
    net = Net.load(path)
    W = [w.astype(np.float64) for w in net.W]
    b = [x.astype(np.float64) for x in net.b]
    std = net.std.astype(np.float64)
    mean = net.mean.astype(np.float64)
    W0 = W[0] / std[:, None]
    b0 = b[0] - (mean / std) @ W[0]
    return net, [W0] + W[1:], [b0] + b[1:]


def same_bits(a, b):
    a, b = np.ascontiguousarray(a, dtype=np.float64), np.ascontiguousarray(b, dtype=np.float64)
    return a.shape == b.shape and np.array_equal(a.view(np.uint64), b.view(np.uint64))


def export(model_file, out, log=print):
    """Writes <out>.bin and <out>.json for a model; returns the header. SchemaError (before writing
    anything) if the model carries no feature schema or one that does not fit it."""
    from planner.feature_schema import check_model
    model_file, out = Path(model_file), Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    net, Ws, bs = fold(model_file)
    schema = check_model(model_file, net.sizes[0], getattr(net, 'extra', {}))

    # The pilot's own fold (ValuePlannerPilot passes the spec's path string to _model).
    from planner.pilot3 import _model
    pWs, pbs = _model(str(model_file))
    if len(pWs) != len(Ws) or not all(same_bits(x, y) for x, y in zip(Ws + bs, pWs + pbs)):
        raise SystemExit('folded layers differ from planner/pilot3.py _model; not writing')
    if Ws[0].shape[0] != schema.dim:
        raise SystemExit(f'the network takes {Ws[0].shape[0]} inputs, its schema lists {schema.dim}; not writing')

    layers, chunks, offset = [], [], 0
    for i, (W, b) in enumerate(zip(Ws, bs)):
        n_in, n_out = W.shape
        if b.shape != (n_out,):
            raise SystemExit(f'layer {i}: bias shape {b.shape} does not match W {W.shape}')
        layers.append({'inputs': int(n_in), 'outputs': int(n_out),
                       'activation': 'relu' if i < len(Ws) - 1 else 'linear',
                       'w_offset': offset, 'b_offset': offset + n_in * n_out})
        chunks += [np.ascontiguousarray(W, dtype='<f8').ravel(order='C'), np.ascontiguousarray(b, dtype='<f8')]
        offset += n_in * n_out + n_out
    flat = np.concatenate(chunks)
    assert flat.dtype == np.dtype('<f8') and flat.size == offset
    if not np.all(np.isfinite(flat)):
        raise SystemExit('non-finite weight; not writing')
    bin_path, json_path = out.with_suffix('.bin'), out.with_suffix('.json')
    bin_path.write_bytes(flat.tobytes())

    # Read back and compare every element bit for bit.
    back = np.frombuffer(bin_path.read_bytes(), dtype='<f8')
    if back.size != offset:
        raise SystemExit(f'read back {back.size} values, wrote {offset}')
    for i, (W, b) in enumerate(zip(Ws, bs)):
        L = layers[i]
        rW = back[L['w_offset']:L['b_offset']].reshape(L['inputs'], L['outputs'])
        rb = back[L['b_offset']:L['b_offset'] + L['outputs']]
        if not (same_bits(rW, W) and same_bits(rb, b)):
            raise SystemExit(f'layer {i}: round trip changed a value')

    try:
        rel_model = str(model_file.resolve().relative_to(ROOT))
    except ValueError:
        rel_model = str(model_file)
    meta = {
        'format': FORMAT,
        'description': ('Board-score network for the Rust planner: inputs (Encoder.position) -> ' +
                        ' -> '.join(f"{L['outputs']} {L['activation']}" for L in layers) +
                        '; output 0 is the logit (log-odds that the side described wins).'),
        'dtype': 'f64-le',
        'layout': 'layer after layer: W row-major [inputs][outputs] (numpy C order of an (inputs, outputs) '
                  'array), then b [outputs]; offsets count float64 elements from the start of the .bin',
        'forward': 'h = x as float64; per layer h = h @ W + b; ReLU after every layer but the last; '
                   'return h[0] (planner/pilot3.py ValuePlannerPilot._value)',
        'folded': 'standardisation folded into layer 0 as planner/pilot3.py _model: '
                  'W0 = W0 / std[:, None], b0 = b0 - (mean / std) @ W0, all float64',
        'inputs': layers[0]['inputs'],
        'schema_id': schema.id,
        'schema': {'format': schema_format(), 'dim': schema.dim, 'file': model_schema_name(model_file)},
        'sizes': [layers[0]['inputs']] + [L['outputs'] for L in layers],
        'layers': layers,
        'count': int(offset),
        'bin_bytes': int(offset * 8),
        'bin_sha256': sha256(bin_path),
        'source': {'path': rel_model, 'sha256': sha256(model_file), 'sizes': [int(s) for s in net.sizes],
                   'extra': getattr(net, 'extra', {})},
        'checked': 'folded layers are bit-identical to planner/pilot3.py _model; .bin read back bit-identical',
        'exported_by': 'planner/rust_weights_export.py',
        'numpy': np.__version__,
        'python': platform.python_version(),
    }
    json_path.write_text(json.dumps(meta, indent=1) + '\n')
    log(f"wrote {bin_path} ({meta['bin_bytes']:,} bytes, sha256 {meta['bin_sha256']})")
    log(f"wrote {json_path}: sizes {meta['sizes']}, schema {schema.id[:12]}, source {rel_model} sha256 "
        f"{meta['source']['sha256']}")
    log('checks: fold == pilot3._model bit for bit; .bin round trip bit for bit')
    return meta


def schema_format():
    from planner.feature_schema import FORMAT
    return FORMAT


def model_schema_name(model_file):
    from planner.feature_schema import model_schema_path
    return model_schema_path(model_file).name


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', default='planner/runs/night-20261117/v4/model.npz',
                    help='valuenet.py model file (as the pilot spec names it; relative to the lab root)')
    ap.add_argument('--out', required=True, help='output prefix; writes <out>.bin and <out>.json')
    a = ap.parse_args()
    from planner.feature_schema import SchemaError
    model = Path(a.model)
    out = Path(a.out)
    try:
        export(model if model.is_absolute() else ROOT / model, out if out.is_absolute() else ROOT / out)
    except SchemaError as e:
        raise SystemExit(f'refusing to export: {e}')


if __name__ == '__main__':
    main()
