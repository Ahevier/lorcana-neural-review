"""The learned board score: a small neural network that reads a position (planner/encode.py)
and predicts the chance that the player it describes goes on to win.

Written in plain numpy so every step is visible:

  forward    inputs -> 128 ReLU units -> 64 ReLU units -> 1 number (the "logit");
             sigmoid(logit) is the win chance
  loss       binary cross-entropy: how surprised the network was by who actually won
  backward   backpropagation: each weight's share of the blame, layer by layer
  update     Adam: a gradient step with per-weight step sizes, plus a little weight decay

Data is split by deck pairing, never by position: positions from one game are near
copies with the same label, so mixing them across the split would turn the exam into
an open-book test. 80% of pairings train, 10% decide when to stop (validation),
10% give the final numbers (test).

  python3 -B -m planner.valuenet --data planner/runs/valuenet-1 --out planner/runs/valuenet-1/model.npz

Every data folder must carry its feature schema (schema.json, planner/feature_schema.py), and
all folders one schema; the model is saved with it (<model>.schema.json, and its id in the npz).
A folder of evaluation games (an EVAL_ONLY file) is refused outright: evaluation never trains.
--init MODEL starts from a saved model (warm start: its weights and standardisation, which must
read the same schema) instead of fresh weights.
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np


# ---------------------------------------------------------------------------- metrics
def auc(p, y):
    """Chance that a random winner's position is scored above a random loser's (ties count half)."""
    p, y = np.asarray(p, dtype=np.float64), np.asarray(y)
    order = np.argsort(p, kind='mergesort')
    ranks = np.empty(len(p))
    sp = p[order]
    i = 0
    while i < len(p):                      # average ranks over ties
        j = i
        while j + 1 < len(p) and sp[j + 1] == sp[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    pos = y == 1
    n1, n0 = pos.sum(), (~pos).sum()
    return float((ranks[pos].sum() - n1 * (n1 + 1) / 2) / max(1, n1 * n0))


def log_loss(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def sigmoid(z):
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


# ---------------------------------------------------------------------------- the network
class Net:
    def __init__(self, sizes, seed=0):
        rng = np.random.default_rng(seed)
        self.sizes = list(sizes)
        # He initialisation: start the weights at a scale that keeps ReLU activations steady.
        self.W = [rng.normal(0, np.sqrt(2 / a), (a, b)).astype(np.float32) for a, b in zip(sizes[:-1], sizes[1:])]
        self.b = [np.zeros(b, dtype=np.float32) for b in sizes[1:]]
        self.mean = np.zeros(sizes[0], dtype=np.float32)
        self.std = np.ones(sizes[0], dtype=np.float32)

    def params(self):
        return self.W + self.b

    def forward(self, X, drop=0.0, in_drop=0.0, rng=None):
        """Returns the logits and every layer's activations (kept for the backward pass).

        drop / in_drop: dropout while training. Each hidden unit (or input) is silenced at
        random with that probability and the survivors are scaled up to compensate, so the
        network cannot lean on any one feature or memorise a game by its fingerprint."""
        h = X
        masks = [None]
        if in_drop:
            masks[0] = (rng.random(h.shape) >= in_drop).astype(np.float32) / (1 - in_drop)
            h = h * masks[0]
        acts = [h]
        for i, (W, b) in enumerate(zip(self.W, self.b)):
            h = h @ W + b
            if i < len(self.W) - 1:
                h = np.maximum(h, 0)       # ReLU: a unit stays at 0 until its weighted sum passes 0
                m = None
                if drop:
                    m = (rng.random(h.shape) >= drop).astype(np.float32) / (1 - drop)
                    h = h * m
                masks.append(m)
            acts.append(h)
        self._masks = masks
        return h[:, 0], acts

    def backward(self, acts, dlogit):
        """Gradients of the loss with respect to every weight and bias."""
        gW, gb = [None] * len(self.W), [None] * len(self.b)
        masks = getattr(self, '_masks', [None] * len(self.W))
        d = dlogit[:, None]
        for i in reversed(range(len(self.W))):
            gW[i] = acts[i].T @ d
            gb[i] = d.sum(axis=0)
            if i:
                d = (d @ self.W[i].T) * (acts[i] > 0)   # pass the blame back through the ReLU
                if masks[i] is not None:
                    d = d * masks[i]                   # ...and through the dropout scaling
        return gW + gb

    def logits(self, X):
        return self.forward((X - self.mean) / self.std)[0]

    def predict(self, X):
        return sigmoid(self.logits(X))

    def save(self, path, extra=None):
        data = {f'W{i}': W for i, W in enumerate(self.W)} | {f'b{i}': b for i, b in enumerate(self.b)}
        np.savez(path, mean=self.mean, std=self.std, sizes=np.asarray(self.sizes),
                 extra=np.asarray(json.dumps(extra or {})), **data)

    @classmethod
    def load(cls, path):
        d = np.load(path, allow_pickle=False)
        net = cls([int(x) for x in d['sizes']])
        net.W = [d[f'W{i}'] for i in range(len(net.sizes) - 1)]
        net.b = [d[f'b{i}'] for i in range(len(net.sizes) - 1)]
        net.mean, net.std = d['mean'], d['std']
        net.extra = json.loads(str(d['extra']))
        return net


class Adam:
    def __init__(self, params, lr=1e-3, b1=0.9, b2=0.999, eps=1e-8):
        self.lr, self.b1, self.b2, self.eps = lr, b1, b2, eps
        self.m = [np.zeros_like(p) for p in params]
        self.v = [np.zeros_like(p) for p in params]
        self.t = 0

    def step(self, params, grads):
        self.t += 1
        for p, g, m, v in zip(params, grads, self.m, self.v):
            m *= self.b1
            m += (1 - self.b1) * g
            v *= self.b2
            v += (1 - self.b2) * g * g
            mh = m / (1 - self.b1 ** self.t)
            vh = v / (1 - self.b2 ** self.t)
            p -= self.lr * mh / (np.sqrt(vh) + self.eps)


def fit(Xtr, ytr, Xva, yva, hidden=(128, 64), epochs=40, batch=512, lr=1e-3, decay=1e-3, patience=4, seed=0,
        drop=0.3, in_drop=0.1, log=print, init=None):
    """Train with early stopping on validation loss. hidden=() gives plain logistic regression.

    init: a Net to start from (warm start) instead of fresh He-initialised weights. Its weights and
    its standardisation (mean, std) are copied and kept, since the weights only mean something on
    inputs standardised that way; it must have this data's input count and these hidden sizes.
    Early stopping then also counts the starting weights (epoch 0): training never returns a
    network worse on validation than the one it started from."""
    sizes = [Xtr.shape[1], *hidden, 1]
    net = Net(sizes, seed)
    if init is None:
        net.mean = Xtr.mean(axis=0)
        net.std = np.maximum(Xtr.std(axis=0), 1e-3)     # features that never vary stay put
    else:
        if list(init.sizes) != sizes:
            raise ValueError(f'warm start from a {list(init.sizes)} network, this training needs {sizes}')
        net.W = [np.array(w, dtype=np.float32) for w in init.W]
        net.b = [np.array(b, dtype=np.float32) for b in init.b]
        net.mean = np.array(init.mean, dtype=np.float32)
        net.std = np.array(init.std, dtype=np.float32)
    Ztr = (Xtr - net.mean) / net.std
    Zva = (Xva - net.mean) / net.std
    opt = Adam(net.params(), lr)
    rng = np.random.default_rng(seed)
    best, best_state, bad, history = np.inf, None, 0, []
    if init is not None:
        p_tr = sigmoid(net.forward(Ztr[:200_000])[0])
        p_va = sigmoid(net.forward(Zva)[0])
        row = {'epoch': 0, 'train_loss': log_loss(p_tr, ytr[:200_000]), 'val_loss': log_loss(p_va, yva),
               'val_auc': auc(p_va, yva), 'seconds': 0.0}
        history.append(row)
        log(f"  epoch  0  train loss {row['train_loss']:.4f}  val loss {row['val_loss']:.4f}  val AUC {row['val_auc']:.4f}  (start)")
        best, best_state = row['val_loss'], ([W.copy() for W in net.W], [b.copy() for b in net.b])
        chosen = 0
    for epoch in range(1, epochs + 1):
        t = time.time()
        order = rng.permutation(len(Ztr))
        for i in range(0, len(order), batch):
            idx = order[i:i + batch]
            logit, acts = net.forward(Ztr[idx], drop if hidden else 0.0, in_drop if hidden else 0.0, rng)
            dlogit = (sigmoid(logit) - ytr[idx]) / len(idx)         # gradient of mean cross-entropy
            grads = net.backward(acts, dlogit.astype(np.float32))
            for g, W in zip(grads, net.W):                          # weight decay on weights, not biases
                g += decay * W
            opt.step(net.params(), grads)
        p_tr = sigmoid(net.forward(Ztr[:200_000])[0])
        p_va = sigmoid(net.forward(Zva)[0])
        row = {'epoch': epoch, 'train_loss': log_loss(p_tr, ytr[:200_000]), 'val_loss': log_loss(p_va, yva),
               'val_auc': auc(p_va, yva), 'seconds': round(time.time() - t, 1)}
        history.append(row)
        log(f"  epoch {epoch:2d}  train loss {row['train_loss']:.4f}  val loss {row['val_loss']:.4f}  val AUC {row['val_auc']:.4f}  ({row['seconds']}s)")
        if row['val_loss'] < best - 1e-4:
            best, bad = row['val_loss'], 0
            best_state = ([W.copy() for W in net.W], [b.copy() for b in net.b])
            chosen = epoch
        else:
            bad += 1
            if bad >= patience:
                break
    net.W, net.b = best_state
    net.chosen_epoch = chosen           # the epoch whose weights were kept (0: the warm start's own)
    return net, history


# ---------------------------------------------------------------------------- data
# A folder of evaluation games holds this file (crates/planner/src/bin/eval_games.rs writes it
# before any game). Training refuses such a folder, whatever else is in it.
EVAL_ONLY = 'EVAL_ONLY'
# Data and checkpoints made while the rules are unfinished carry this file and a
# `disposable_test_data` flag (planner/rust_selfplay_data.py, planner/rust_learning.py).
DISPOSABLE = 'DISPOSABLE_TEST_DATA'


class EvalDataError(Exception):
    """Evaluation games offered as training data."""


def refuse_eval_folder(folder):
    folder = Path(folder)
    if (folder / EVAL_ONLY).exists():
        raise EvalDataError(f'{folder} holds evaluation games ({EVAL_ONLY}); evaluation games never train a network')


def disposable(folder):
    """True unless the folder says it is not test data (settings.json disposable_test_data false
    and no DISPOSABLE_TEST_DATA file). Folders that say nothing count as disposable."""
    folder = Path(folder)
    if (folder / DISPOSABLE).exists():
        return True
    try:
        flag = json.loads((folder / 'settings.json').read_text()).get('disposable_test_data')
    except (OSError, ValueError):
        return True
    return flag is not False


def load_with_schema(folder):
    """A folder's rows and the feature schema they were encoded with. Refuses an evaluation folder,
    a folder without schema.json and rows whose width is not the schema's."""
    from planner.feature_schema import SchemaError, data_schema
    folder = Path(folder)
    refuse_eval_folder(folder)
    schema = data_schema(folder)
    files = sorted(folder.glob('rows-*.npz'))
    if not files:
        raise FileNotFoundError(f'{folder}: no rows-*.npz')
    parts = [np.load(f) for f in files]
    cat = lambda k: np.concatenate([p[k] for p in parts])
    X = cat('X')
    if X.ndim != 2 or X.shape[1] != schema.dim:
        raise SchemaError(f'{folder}: rows have {X.shape[1:]} features, the schema {schema.short()} lists {schema.dim}')
    return (X, cat('y').astype(np.float32), cat('old'), cat('ended'), cat('game')), schema


def load(folder):
    return load_with_schema(folder)[0]


def _games(folder):
    with open(Path(folder) / 'games.jsonl') as f:
        return [json.loads(line) for line in f if line.strip()]


def load_many_with_schema(folders, exclude_pilots=(), forbid_seeds=()):
    """load_many, and the one feature schema every folder shares (SchemaError if they differ).
    forbid_seeds: [lo, hi) seed ranges no game may come from (the evaluation seeds)."""
    from planner.feature_schema import same
    parts, schema = [], None
    for folder in folders:
        (X, y, old, ended, game), s = load_with_schema(folder)
        schema = s if schema is None else same(schema, s, f'{folders[0]} and {folder}')
        if forbid_seeds:
            for g in _games(folder):
                for lo, hi in forbid_seeds:
                    if lo <= int(g['seed']) < hi:
                        raise EvalDataError(f"{folder}: game {g['pair']}/{g['start']} has seed {g['seed']}, inside the "
                                            f'forbidden range [{lo}, {hi}) (evaluation seeds never train)')
        if exclude_pilots:
            bad = []
            with open(Path(folder) / 'games.jsonl') as f:
                for line in f:
                    g = json.loads(line)
                    if any(p in exclude_pilots for p in g['pilots']):
                        bad.append(g['pair'] * 2 + g['start'])
            keep = ~np.isin(game, np.asarray(bad, dtype=np.int64))
            X, y, old, ended, game = X[keep], y[keep], old[keep], ended[keep], game[keep]
        parts.append((X, y, old, ended, game))
    if not parts:
        raise ValueError('no data folders')
    if len(parts) == 1:
        return parts[0], schema
    return tuple(np.concatenate([p[k] for p in parts]) for k in range(5)), schema


def load_many(folders, exclude_pilots=(), forbid_seeds=()):
    """Rows from several self-play folders, minus every game in which an excluded pilot played.

    A row's game id is pair * 2 + start (planner/selfplay.py); each folder's games.jsonl says
    who played. Folders must come from disjoint pair offsets so ids stay unique, and must share
    one feature schema (load_many_with_schema)."""
    return load_many_with_schema(folders, exclude_pilots, forbid_seeds)[0]


def save_model(net, path, schema, extra=None):
    """net.save, with the model's feature schema beside it (<model>.schema.json) and its id in the
    npz. Refuses, before writing anything, a schema of another width or a different schema file
    already in place."""
    from planner.feature_schema import SchemaError, model_schema_path, read, save_model_schema
    if net.sizes[0] != schema.dim:
        raise SchemaError(f'{path}: the network takes {net.sizes[0]} inputs, schema {schema.short()} lists {schema.dim}')
    sp = model_schema_path(path)
    if sp.exists() and read(sp).id != schema.id:
        raise SchemaError(f'{sp} already holds another schema; refusing to save a model reading {schema.short()} there')
    extra = dict(extra or {}, schema_id=schema.id)
    save_model_schema(path, schema)
    net.save(path, extra=extra)
    return extra


def split(game, seed=0):
    """By deck pairing (two games share one pairing): 80% train, 10% validation, 10% test."""
    pair = game // 2
    h = (pair * 2654435761 + seed) % 1000
    return h < 800, (h >= 800) & (h < 900), h >= 900


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--hidden', default='128,64')
    ap.add_argument('--epochs', type=int, default=60)
    ap.add_argument('--drop', type=float, default=0.5, help='dropout on hidden units while training')
    ap.add_argument('--in-drop', type=float, default=0.3, help='dropout on inputs while training')
    ap.add_argument('--decay', type=float, default=3e-3)
    ap.add_argument('--lr', type=float, default=3e-4)
    ap.add_argument('--exclude-pilots', default='',
                    help='comma list; drop every game one of these pilots played (e.g. heuristic: evaluator-only)')
    ap.add_argument('--net-only', action='store_true', help='skip the two weighted-sum baselines')
    ap.add_argument('--init', help='warm start: begin from this saved model (same schema and sizes) instead of fresh weights')
    ap.add_argument('--forbid-seeds', nargs='*', default=[], help='LO:HI seed ranges no training game may come from '
                                                                 '(the evaluation seeds)')
    a = ap.parse_args()
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)   # 11/16 23:44: a missing folder lost round 1's model
    exclude = tuple(p for p in a.exclude_pilots.split(',') if p)
    folders = [d for d in a.data.split(',') if d]
    # The feature schema the rows were encoded with travels with the model (planner/feature_schema.py): a
    # network reads its inputs by position, so a folder without a schema, or folders in two orders, are refused.
    from planner.feature_schema import SchemaError, check_model, same
    try:
        ranges = [tuple(int(x) for x in r.split(':')) for r in a.forbid_seeds]
        (X, y, old, ended, game), schema = load_many_with_schema(folders, exclude, ranges)
        init = None
        if a.init:
            init = Net.load(a.init)
            same(schema, check_model(a.init, init.sizes[0], init.extra), f'--init {a.init} and the data')
    except (SchemaError, EvalDataError) as e:
        raise SystemExit(f'refusing to train: {e}')
    tr, va, te = split(game)
    print(f'{len(y):,} positions from {len(np.unique(game)):,} games; train {tr.sum():,}, validation {va.sum():,}, test {te.sum():,}')
    report = {'positions': int(len(y)), 'games': int(len(np.unique(game))), 'split': [int(tr.sum()), int(va.sum()), int(te.sum())]}
    results = {}
    t_end = te & (ended == 1)

    def scores(name, p_test):
        results[name] = {'test_auc': auc(p_test, y[te]), 'test_loss': log_loss(p_test, y[te]),
                         'test_auc_turn_ends': auc(p_test[ended[te] == 1], y[t_end])}
        print(f"{name:<34} test AUC {results[name]['test_auc']:.4f}   at turn ends {results[name]['test_auc_turn_ends']:.4f}   loss {results[name]['test_loss']:.4f}")

    report['data'] = {'folders': a.data.split(','), 'excluded_pilots': list(exclude)}
    print('\n1) Logistic regression on the old 9 board numbers (today\'s score, refit on this data)')
    base, _ = fit(old[tr], y[tr], old[va], y[va], hidden=(), epochs=15 if not a.net_only else 3, lr=3e-3,
                  log=lambda s: None)
    scores('old 9 numbers, refit', base.predict(old[te]))
    if not a.net_only:
        print('\n2) Logistic regression on all new inputs (richer description, still a weighted sum)')
        lin, hist_lin = fit(X[tr], y[tr], X[va], y[va], hidden=(), epochs=15, lr=1e-3, log=lambda s: None)
        scores('new inputs, weighted sum', lin.predict(X[te]))
    hidden = tuple(int(h) for h in a.hidden.split(',') if h)
    print(f'\n3) Neural network {X.shape[1]} -> {" -> ".join(map(str, hidden))} -> 1')
    net, hist = fit(X[tr], y[tr], X[va], y[va], hidden=hidden, epochs=a.epochs, drop=a.drop, in_drop=a.in_drop,
                    decay=a.decay, lr=a.lr, patience=5, init=init)
    p_net = net.predict(X[te])
    scores('new inputs, neural network', p_net)
    # Accuracy by stage of the game: early positions are mostly luck.
    from planner.encode import SCALAR_NAMES
    turn_col = SCALAR_NAMES.index('turn')          # stored as turn / 40
    stages = {}
    for name, lo, hi in (('turns 1-6', 0, 6.5), ('turns 7-12', 6.5, 12.5), ('turns 13+', 12.5, 999)):
        sel = (X[te][:, turn_col] * 40 >= lo) & (X[te][:, turn_col] * 40 < hi)
        if sel.sum() > 100:
            stages[name] = {'positions': int(sel.sum()), 'net_auc': auc(p_net[sel], y[te][sel]),
                            'old_auc': auc(base.predict(old[te])[sel], y[te][sel])}
            print(f"  {name:<11} net AUC {stages[name]['net_auc']:.3f}  old score {stages[name]['old_auc']:.3f}  ({sel.sum():,} positions)")
    dispo = any(disposable(d) for d in folders) or bool(init is not None and init.extra.get('disposable_test_data', True))
    report.update(results=results, by_stage=stages, history=hist, hidden=list(hidden),
                  settings={'drop': a.drop, 'in_drop': a.in_drop, 'decay': a.decay, 'lr': a.lr},
                  init=a.init or 'fresh weights', schema_id=schema.id, disposable_test_data=dispo)
    save_model(net, a.out, schema, extra={'hidden': list(hidden), 'inputs': int(X.shape[1]), 'init': a.init or 'scratch',
                                          'disposable_test_data': dispo})
    Path(a.out).with_suffix('.json').write_text(json.dumps(report, indent=1))
    print(f'\nsaved {a.out} (feature schema {schema.short()})')


if __name__ == '__main__':
    main()
