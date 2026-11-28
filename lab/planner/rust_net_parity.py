"""Parity of the Rust network (crates/planner/src/net.rs) with ValuePlannerPilot._value.

  make     real feature vectors and random ones, each with the logit ValuePlannerPilot._value
           gives it, written to a folder for the Rust side (and, with --fixture, the small
           committed fixture crates/planner/data/v4-net.parity.bin that `cargo test` checks):
             corpus   rows of a stored self-play corpus (encode.py's vectors of real positions;
                      default planner/runs/night-20261117/bank-1, which no network trained on)
             search   positions v4's own search scored in fresh Python games (v4 against v4):
                      a random 35% of the _value calls, captured with the logit _value returned
             uniform / normal / perturbed / extreme   random vectors
           Every logit comes from ValuePlannerPilot._value itself (the search ones as the
           search computed them; the rest through a stub encoder that hands _value the stored
           vector), so nothing here re-implements the Python arithmetic.
  report   compares the Rust logits (<dir>/rust.f64, written by
           `cargo test -p lorcana-planner --test net_parity -- --ignored`) with Python's, and
           both with an exact reference: every layer's sum of exact products plus bias,
           correctly rounded (Dekker products, math.fsum), ReLU, next layer.

numpy (here linked to Accelerate) sums each matrix-vector product in an order of its own (a
probe found neither a plain nor a fused-multiply-add input-by-input order reproducing it);
net.rs sums input by input, products then sums, each rounded. Both are correct to a few ulps,
so the two logits can differ in their last few bits.

  python3 -B -m planner.rust_net_parity make --out <dir> --fixture worktrees/planner-net/crates/planner/data/v4-net.parity
  (cd worktrees/planner-net && PLANNER_NET_PARITY_DIR=<dir> cargo test --offline -p lorcana-planner \
      --profile planner --test net_parity -- --ignored --nocapture)
  python3 -B -m planner.rust_net_parity report --dir <dir> --summary worktrees/planner-net/crates/planner/data/v4-net.parity.json
"""
import argparse
import hashlib
import json
import math
import platform
import random
import struct
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from planner import ROOT

MODEL = 'planner/runs/night-20261117/v4/model.npz'
KINDS = ['corpus', 'search', 'uniform', 'normal', 'perturbed', 'extreme']
FIXTURE_MAGIC = b'V4NETPAR'
FIXTURE_QUOTA = {'corpus': 64, 'search': 64, 'uniform': 4, 'normal': 4, 'perturbed': 4, 'extreme': 3}


def _rel(path):
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------------ Python's logits
def stub_pilot(model):
    """A ValuePlannerPilot whose encoder hands _value a stored vector (s.x)."""
    from planner.pilot3 import ValuePlannerPilot, _model
    p = ValuePlannerPilot.__new__(ValuePlannerPilot)
    p.model_path = str(model)
    p.layers = _model(str(model))
    p.enc = SimpleNamespace(position=lambda s, me: s.x)
    return p


def python_logits(model, X):
    p = stub_pilot(model)
    out = np.empty(len(X), dtype=np.float64)
    for k, x in enumerate(X):
        out[k] = p._value(SimpleNamespace(winner=None, x=np.asarray(x, dtype=np.float32)), 0)
    return out


def search_positions(model, games, rate, seed, deck_source, log=print):
    """Play `games` Python games, v4 against v4, capturing a `rate` share of the positions
    the search scores, each with the logit ValuePlannerPilot._value returned for it."""
    from experiment_core import GameRunner
    from planner import fastsim
    from planner.match import engine_and_cards
    from planner.pilot3 import ValuePlannerPilot

    class Recording(ValuePlannerPilot):
        def __init__(self, *a, sink, rate, rng_seed, **kw):
            super().__init__(*a, **kw)
            self.sink, self.rate, self.pick = sink, rate, random.Random(rng_seed)

        def _value(self, s, me):
            v = super()._value(s, me)
            if s.winner is None and self.pick.random() < self.rate:
                # encode() is deterministic, so this is the vector _value just scored.
                self.sink.append((self.enc.position(s, me).copy(), v))
            return v

    fastsim.enable()
    E, _ = engine_and_cards()
    decks = []
    with open(_rel(deck_source) / 'games.jsonl') as f:
        for line in f:
            decks.append(json.loads(line)['decks'])
            if len(decks) >= games:
                break
    sink, info = [], []
    for g in range(games):
        t = time.time()
        game_seed = seed + g
        pilots = [Recording(E, decks[g][i], game_seed * 10 + i, model=str(model), sink=sink, rate=rate,
                            rng_seed=game_seed * 10 + i) for i in (0, 1)]
        runner = GameRunner(E, [list(decks[g][0]), list(decks[g][1])], pilots, game_seed, starting_player=g % 2,
                            max_actions=3000, max_turns=240, max_wall_seconds=1800, max_cpu_seconds=1800,
                            decision_wall_seconds=600)
        for p in pilots:
            p.attach(runner)
        before = len(sink)
        r = runner.run()
        nodes = sum(p.stats['nodes'] for p in pilots)
        info.append({'seed': game_seed, 'status': r['status'], 'turns': r['turns'], 'captured': len(sink) - before,
                     'nodes': nodes, 'seconds': round(time.time() - t, 1)})
        log(f"  game {g}: {r['status']}, {r['turns']} turns, {nodes:,} search nodes, "
            f"{len(sink) - before:,} positions captured, {time.time() - t:.1f}s")
    X = np.asarray([x for x, _ in sink], dtype=np.float32)
    v = np.asarray([v for _, v in sink], dtype=np.float64)
    return X, v, info


# ------------------------------------------------------------------ exact reference
def _two_prod(a, b):
    """a * b == p + e exactly (Dekker's product with Veltkamp splitting; no overflow here)."""
    p = a * b
    c = 134217729.0
    t = c * a
    ah = t - (t - a)
    al = a - ah
    t = c * b
    bh = t - (t - b)
    bl = b - bh
    e = ((ah * bh - p) + ah * bl + al * bh) + al * bl
    return p, e


def exact_logit(layers, x):
    """Each layer's sum of exact products plus bias, correctly rounded; ReLU; next layer."""
    Ws, bs = layers
    h = np.asarray(x, dtype=np.float64)
    for i, (W, b) in enumerate(zip(Ws, bs)):
        nz = np.flatnonzero(h)
        p, e = _two_prod(h[nz, None], W[nz])
        out = np.array([math.fsum(np.concatenate([p[:, j], e[:, j], b[j:j + 1]]).tolist()) for j in range(W.shape[1])])
        if i < len(Ws) - 1:
            out = np.maximum(out, 0.0)
        h = out
    return float(h[0])


# ------------------------------------------------------------------ comparisons
def _ordered(a):
    i = np.asarray(a, dtype=np.float64).view(np.int64)
    return np.where(i < 0, np.int64(-0x8000000000000000) - i, i)


def ulps(a, b):
    """Steps between a and b along the representable doubles (0: same value; +0 equals -0)."""
    return np.abs(_ordered(a) - _ordered(b))


def compare(a, b):
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    d = np.abs(a - b)
    rel = d / np.maximum(np.abs(b), np.finfo(np.float64).tiny)
    u = ulps(a, b)
    hist = {str(int(k)): int(n) for k, n in zip(*np.unique(np.minimum(u, 8), return_counts=True))}
    if '8' in hist:
        hist['8+'] = hist.pop('8')
    return {'n': int(len(a)), 'identical': int((u == 0).sum()), 'max_abs': float(d.max(initial=0)),
            'max_rel': float(rel.max(initial=0)), 'max_ulps': int(u.max(initial=0)),
            'mean_ulps': float(u.mean()) if len(u) else 0.0, 'ulps': hist}


# ------------------------------------------------------------------ files
def write_fixture(prefix, X, logits, kinds, rng, model):
    """Small sparse copy for `cargo test`: magic, u32 version, dim, count; then per vector
    u32 kind, u32 nnz, nnz u16 indices, nnz f32 values (raw bits), f64 Python logit."""
    picks = []
    for k, name in enumerate(KINDS):
        idx = np.flatnonzero(kinds == k)
        n = min(FIXTURE_QUOTA[name], len(idx))
        picks += sorted(rng.choice(idx, n, replace=False).tolist()) if n else []
    dim = X.shape[1]
    assert dim < 65536
    buf = bytearray(FIXTURE_MAGIC + struct.pack('<III', 1, dim, len(picks)))
    for i in picks:
        x = X[i]
        nz = np.flatnonzero(x.view(np.uint32) != 0)       # keeps -0.0 and every other bit pattern
        buf += struct.pack('<II', int(kinds[i]), len(nz))
        buf += nz.astype('<u2').tobytes() + x[nz].astype('<f4').tobytes()
        buf += struct.pack('<d', float(logits[i]))
    bin_path = Path(str(prefix) + '.bin')
    bin_path.write_bytes(bytes(buf))
    counts = {name: int((kinds[picks] == k).sum()) for k, name in enumerate(KINDS)}
    return bin_path, counts


def make(a):
    out = _rel(a.out)
    out.mkdir(parents=True, exist_ok=True)
    model = _rel(a.model)
    rng = np.random.default_rng(a.seed)
    parts, kinds, info = [], [], {}

    corpus = sorted(_rel(a.corpus).glob('rows-*.npz'))
    Xc = np.concatenate([np.load(f)['X'] for f in corpus])
    Xc = Xc[np.sort(rng.choice(len(Xc), min(a.corpus_rows, len(Xc)), replace=False))]
    parts.append(Xc)
    kinds += [0] * len(Xc)
    info['corpus'] = {'folder': str(a.corpus), 'files': [f.name for f in corpus], 'rows': int(len(Xc))}
    print(f'corpus: {len(Xc):,} rows from {a.corpus}')

    print(f'search: {a.games} fresh games, v4 against v4, capturing {a.rate:.1%} of scored positions')
    Xs, vs, games = search_positions(model, a.games, a.rate, a.game_seed, a.corpus)
    parts.append(Xs)
    kinds += [1] * len(Xs)
    info['search'] = {'games': games, 'rate': a.rate, 'decks_from': str(a.corpus), 'rows': int(len(Xs))}

    dim = Xc.shape[1]
    n = a.random
    parts.append(rng.random((n, dim), dtype=np.float32))
    kinds += [2] * n
    parts.append(rng.standard_normal((n, dim), dtype=np.float32))
    kinds += [3] * n
    base = Xc[rng.choice(len(Xc), n)]
    parts.append((base * (1 + 0.5 * rng.standard_normal(base.shape))).astype(np.float32))
    kinds += [4] * n
    ext = np.zeros((6, dim), dtype=np.float32)
    ext[1] = 1
    ext[2] = -1
    ext[3] = 10
    ext[4, ::2] = 5
    ext[5] = np.where(Xc[0] != 0, -Xc[0], np.float32(-0.0))      # negative zeros included
    parts.append(ext)
    kinds += [5] * len(ext)
    X = np.ascontiguousarray(np.concatenate(parts), dtype=np.float32)
    kinds = np.asarray(kinds, dtype=np.int32)

    t = time.time()
    logits = python_logits(model, X)
    took = time.time() - t
    # The search vectors' logits as the search itself computed them must match the stub's.
    s = kinds == 1
    if not np.array_equal(logits[s].view(np.uint64), vs.view(np.uint64)):
        raise SystemExit('stub _value differs from the search\'s own _value on the same vectors')
    print(f'python logits: {len(X):,} vectors through ValuePlannerPilot._value in {took:.2f}s '
          f'({took / len(X) * 1e6:.1f} us each, encoding excluded); search logits reproduced bit for bit')

    (out / 'vectors.f32').write_bytes(X.astype('<f4').tobytes())
    (out / 'python.f64').write_bytes(logits.astype('<f8').tobytes())
    (out / 'kinds.i32').write_bytes(kinds.astype('<i4').tobytes())
    meta = {'dim': int(dim), 'count': int(len(X)), 'kinds': KINDS,
            'counts': {name: int((kinds == k).sum()) for k, name in enumerate(KINDS)},
            'model': str(a.model), 'model_sha256': sha256(model), 'sources': info,
            'python_value_seconds_per_vector': took / len(X), 'numpy': np.__version__,
            'blas': 'accelerate' if 'accelerate' in str(np.__config__.CONFIG).lower() else 'unknown',
            'python': platform.python_version(), 'seed': a.seed}
    (out / 'meta.json').write_text(json.dumps(meta, indent=1) + '\n')
    print(f"wrote {out}: {meta['counts']}")
    if a.fixture:
        bin_path, counts = write_fixture(_rel(a.fixture), X, logits, kinds, np.random.default_rng(a.seed + 1), model)
        print(f'wrote fixture {bin_path} ({bin_path.stat().st_size:,} bytes): {counts}')


def report(a):
    d = _rel(a.dir)
    meta = json.loads((d / 'meta.json').read_text())
    py = np.frombuffer((d / 'python.f64').read_bytes(), dtype='<f8')
    rs = np.frombuffer((d / 'rust.f64').read_bytes(), dtype='<f8')
    kinds = np.frombuffer((d / 'kinds.i32').read_bytes(), dtype='<i4')
    X = np.frombuffer((d / 'vectors.f32').read_bytes(), dtype='<f4').reshape(-1, meta['dim'])
    if len(py) != len(rs):
        raise SystemExit(f'{len(py)} Python logits, {len(rs)} Rust logits')
    from planner.pilot3 import _model
    layers = _model(str(_rel(meta['model'])))
    out = {'model': meta['model'], 'model_sha256': meta['model_sha256'], 'numpy': meta['numpy'],
           'blas': meta['blas'], 'counts': meta['counts'], 'rust_vs_python': {}, 'python_vs_exact': {},
           'rust_vs_exact': {}}
    rows = []
    for k, name in enumerate(KINDS + ['all']):
        sel = (kinds == k) if name != 'all' else np.ones(len(kinds), dtype=bool)
        if not sel.any():
            continue
        out['rust_vs_python'][name] = compare(rs[sel], py[sel])
    t = time.time()
    take = np.arange(len(X)) if a.exact == 0 else np.random.default_rng(0).choice(len(X), min(a.exact, len(X)), replace=False)
    ex = np.array([exact_logit(layers, X[i]) for i in take])
    out['exact'] = {'vectors': int(len(take)), 'seconds': round(time.time() - t, 1),
                    'method': 'per layer: math.fsum of Dekker exact products plus bias (correctly rounded), ReLU'}
    for k, name in enumerate(KINDS + ['all']):
        sel = (kinds[take] == k) if name != 'all' else np.ones(len(take), dtype=bool)
        if not sel.any():
            continue
        out['python_vs_exact'][name] = compare(py[take][sel], ex[sel])
        out['rust_vs_exact'][name] = compare(rs[take][sel], ex[sel])
    (d / 'report.json').write_text(json.dumps(out, indent=1) + '\n')
    print(f"{'kind':<10} {'n':>6} {'identical':>9} {'<=3 ulps':>9} {'max |rust-py|':>13} {'max rel':>9}   "
          f"{'max |py-exact|':>14} {'max |rust-exact|':>16}")
    for name, r in out['rust_vs_python'].items():
        pe, re_ = out['python_vs_exact'].get(name, {}), out['rust_vs_exact'].get(name, {})
        close = sum(v for k, v in r['ulps'].items() if k in ('0', '1', '2', '3'))
        print(f"{name:<10} {r['n']:>6} {r['identical']:>9} {close:>9} {r['max_abs']:>13.3g} {r['max_rel']:>9.3g}   "
              f"{pe.get('max_abs', float('nan')):>14.3g} {re_.get('max_abs', float('nan')):>16.3g}")
    print(f"ulps Rust vs Python, all: {out['rust_vs_python']['all']['ulps']}")
    print(f'wrote {d / "report.json"}')
    if a.summary:
        real = {k: out[k][n] for k in ('rust_vs_python', 'python_vs_exact', 'rust_vs_exact')
                for n in ('corpus', 'search') if n in out[k]}
        summary = {
            'what': 'Rust net.rs logits against ValuePlannerPilot._value (numpy) on the vectors of '
                    'planner/rust_net_parity.py make; exact = per-layer correctly rounded sums',
            'model': out['model'], 'model_sha256': out['model_sha256'], 'numpy': out['numpy'], 'blas': out['blas'],
            'counts': out['counts'], 'sources': meta['sources'],
            'rust_vs_python': out['rust_vs_python'], 'python_vs_exact': out['python_vs_exact'],
            'rust_vs_exact': out['rust_vs_exact'],
            'fixture': {'file': 'v4-net.parity.bin', 'quota': FIXTURE_QUOTA,
                        'format': 'magic V4NETPAR, u32 version 1, u32 dim, u32 count; per vector u32 kind '
                                  '(index into kinds), u32 nnz, nnz u16 indices, nnz f32 values, f64 Python logit',
                        'kinds': KINDS},
            'note': 'numpy (Accelerate) sums each matrix-vector product in an order of its own; net.rs sums '
                    'input by input with separately rounded products and sums. Differences are rounding '
                    'only: a few ulps, ~1e-15 absolute on real positions.',
        }
        Path(a.summary).write_text(json.dumps(summary, indent=1) + '\n')
        print(f'wrote {a.summary}')


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    m = sub.add_parser('make')
    m.add_argument('--out', required=True)
    m.add_argument('--model', default=MODEL)
    m.add_argument('--corpus', default='planner/runs/night-20261117/bank-1')
    m.add_argument('--corpus-rows', type=int, default=3000)
    m.add_argument('--games', type=int, default=6)
    m.add_argument('--rate', type=float, default=0.35, help='share of scored positions captured in the fresh games')
    m.add_argument('--game-seed', type=int, default=881_000_000)
    m.add_argument('--random', type=int, default=500, help='vectors of each random kind')
    m.add_argument('--seed', type=int, default=20261118)
    m.add_argument('--fixture', help='also write the small committed fixture <prefix>.bin')
    r = sub.add_parser('report')
    r.add_argument('--dir', required=True)
    r.add_argument('--exact', type=int, default=0, help='vectors given the exact reference (0: all)')
    r.add_argument('--summary', help='also write a compact JSON summary here (e.g. crates/planner/data/v4-net.parity.json)')
    a = ap.parse_args()
    make(a) if a.cmd == 'make' else report(a)


if __name__ == '__main__':
    main()
