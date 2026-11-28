"""Learn the board evaluation from game outcomes (logistic regression).

Input: positions.jsonl written by planner.tune — one line per recorded
position: [kind, turn, *features (planner.evaluation.FEATURES order), won].
'turn_end' rows are positions right after the recording player ended a turn,
which is exactly what the planner's evaluation scores.

The fitted logit is linear in the same features the planner uses, so its
coefficients can be used directly as planner weights (only their ratios
matter for choosing a line; wins/losses are scored separately).

  python3 -B -m planner.learn planner/runs/tune-20261116/positions.jsonl --out planner/runs/learned-weights.json
"""
import argparse
import json
import math

import numpy as np

from planner import ROOT  # noqa: F401
from planner.evaluation import FEATURES, Weights


def load(path, kind='turn_end'):
    X, y, turns = [], [], []
    with open(path) as f:
        for line in f:
            row = json.loads(line)
            if row[0] != kind or any(v is None for v in row[2:-1]):
                continue
            turns.append(row[1])
            X.append(row[2:2 + len(FEATURES)])
            y.append(row[-1])
    return np.asarray(X, float), np.asarray(y, float), np.asarray(turns, float)


def fit_logistic(X, y, l2=1e-3, iters=50):
    """Newton/IRLS on standardized features; returns raw-scale (bias, coef)."""
    mu, sd = X.mean(0), X.std(0)
    sd[sd == 0] = 1
    Z = np.hstack([np.ones((len(X), 1)), (X - mu) / sd])
    w = np.zeros(Z.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(Z @ w, -30, 30)))
        g = Z.T @ (p - y) / len(y) + l2 * np.r_[0, w[1:]]
        H = (Z * (p * (1 - p))[:, None]).T @ Z / len(y) + l2 * np.diag(np.r_[0, np.ones(len(w) - 1)])
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    coef = w[1:] / sd
    bias = w[0] - (mu / sd) @ w[1:]
    return bias, coef


def metrics(X, y, bias, coef):
    z = np.clip(X @ coef + bias, -30, 30)
    p = 1 / (1 + np.exp(-z))
    eps = 1e-12
    logloss = float(-np.mean(y * np.log(p + eps) + (1 - y) * np.log(1 - p + eps)))
    acc = float(np.mean((p > .5) == (y > .5)))
    order = np.argsort(p)
    ranks = np.empty(len(p))
    ranks[order] = np.arange(1, len(p) + 1)
    pos = y > .5
    auc = float((ranks[pos].sum() - pos.sum() * (pos.sum() + 1) / 2) / max(1, pos.sum() * (~pos).sum()))
    return {'logloss': round(logloss, 4), 'accuracy': round(acc, 4), 'auc': round(auc, 4)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('positions')
    ap.add_argument('--out', required=True)
    ap.add_argument('--kind', default='turn_end')
    a = ap.parse_args()
    X, y, turns = load(a.positions, a.kind)
    n = len(y)
    cut = int(n * .8)   # file order follows play order: later games are the test set
    bias, coef = fit_logistic(X[:cut], y[:cut])
    base = float(np.mean(y[:cut]))
    report = {'positions': n, 'train': cut, 'test': n - cut, 'kind': a.kind,
              'train_win_rate': round(base, 4),
              'test_metrics': metrics(X[cut:], y[cut:], bias, coef),
              'test_baseline_logloss': round(float(-np.mean(y[cut:] * math.log(base) + (1 - y[cut:]) * math.log(1 - base))), 4),
              'bias': float(bias), 'coefficients': dict(zip(FEATURES, map(float, coef)))}
    # Stage view: refit on early (turns <= 8) and late (> 8) positions separately.
    for name, mask in (('early_turns_le_8', turns <= 8), ('late_turns_gt_8', turns > 8)):
        if mask.sum() > 1000:
            b2, c2 = fit_logistic(X[mask], y[mask])
            report[name] = {'positions': int(mask.sum()), 'coefficients': dict(zip(FEATURES, map(float, c2)))}
    # Planner weights: scale so the lore coefficient matches the hand-written scale (1.0).
    scale = 1.0 / coef[0] if coef[0] > 0 else 1.0
    report['planner_weights'] = Weights.from_vector(coef * scale).as_dict()
    report['planner_weights_scale'] = scale
    with open(a.out, 'w') as f:
        json.dump(report, f, indent=1)
    print(json.dumps({k: report[k] for k in ('positions', 'test_metrics', 'test_baseline_logloss', 'planner_weights')}, indent=1))


if __name__ == '__main__':
    main()
