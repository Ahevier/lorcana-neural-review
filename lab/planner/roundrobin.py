"""Deck round robin under one pilot: which decks win when both sides play the same way?

The same pilot spec sits in both seats. Every pair of decks is played in both seat
assignments, for --seeds shuffle seeds and both starting players. Seeds come from a
fixed evaluation block (92,000,000+) that is the same for every pilot, so two pilots'
round robins see identical deals and their deck rankings can be compared directly.
Nothing here feeds back into tuning, deck building or pilot selection.

Output: the matchup matrix (row deck's win rate against column deck), each deck's
average win rate against the field with a bootstrap interval, how often each deck
ranks first, and the Nash equilibrium mix of the symmetric deck-choice game, with the
share of bootstrap resamples in which each deck carries at least 5% of the mix.

  python3 -B -m planner.roundrobin --name heuristic --pilot '{"kind": "heuristic"}' \
      --out planner/runs/rr-heuristic.json
  python3 -B -m planner.roundrobin --compare planner/runs/rr-heuristic.json planner/runs/rr-tuned.json
"""
import argparse
import json
import time
from itertools import combinations
from multiprocessing import Pool

import numpy as np

from planner import ROOT

RR_SEED_BASE = 92_000_000


def _game(job):
    from planner import fastsim
    from planner.match import play
    fastsim.enable()
    spec, decks, i, j, seed, start = job
    t = time.time()
    r = play([spec, spec], decks, seed, start)
    return {'i': i, 'j': j, 'seed': seed, 'start': start, 'status': r['status'],
            'win': int(r['winner'] == 0) if r['status'] == 'completed' else None,
            'turns': r['turns'], 'seconds': round(time.time() - t, 2), 'error': r['error']}


def pair_outcomes(rows):
    """{(p, q): [1 if the lower-numbered deck won else 0, ...]} over completed games."""
    by = {}
    for r in rows:
        if r['win'] is None:
            continue
        p, q = min(r['i'], r['j']), max(r['i'], r['j'])
        by.setdefault((p, q), []).append(r['win'] if r['i'] == p else 1 - r['win'])
    return by


def matrix_from(by, n):
    m = np.full((n, n), 0.5)
    for (p, q), wins in by.items():
        v = sum(wins) / len(wins)
        m[p, q], m[q, p] = v, 1 - v
    return m


def field_scores(m):
    n = len(m)
    return (m.sum(1) - 0.5) / (n - 1)


def nash(m, iters=20000):
    """Symmetric equilibrium of the zero-sum game with payoff m - 0.5 (regret matching+).

    Returns (mix, exploitability): exploitability is the best pure deck's edge over 50%
    against the mix, which is 0 at an exact equilibrium.
    """
    a = m - 0.5
    n = len(a)
    regret = np.zeros(n)
    total = np.zeros(n)
    for t in range(1, iters + 1):
        s = regret.sum()
        x = regret / s if s > 0 else np.full(n, 1.0 / n)
        u = a @ x
        regret = np.maximum(regret + u - x @ u, 0.0)
        total += t * x
    x = total / total.sum()
    return x, float(np.max(a @ x))


def bootstrap(by, n, reps, seed=1, nash_iters=3000):
    rng = np.random.default_rng(seed)
    arrays = {k: np.asarray(v, float) for k, v in by.items()}
    scores, firsts, support = [], np.zeros(n), np.zeros(n)
    for _ in range(reps):
        m = np.full((n, n), 0.5)
        for (p, q), arr in arrays.items():
            v = arr[rng.integers(0, len(arr), len(arr))].mean()
            m[p, q], m[q, p] = v, 1 - v
        s = field_scores(m)
        scores.append(s)
        firsts[np.flatnonzero(s == s.max())] += 1.0 / np.count_nonzero(s == s.max())
        x, _ = nash(m, nash_iters)
        support += x >= 0.05
    scores = np.array(scores)
    return {'score_95': [[round(float(np.percentile(scores[:, k], 2.5)), 4),
                          round(float(np.percentile(scores[:, k], 97.5)), 4)] for k in range(n)],
            'p_first': [round(float(f / reps), 3) for f in firsts],
            'p_in_nash_support': [round(float(c / reps), 3) for c in support]}


def run(args):
    raw = json.load(open(args.decks))
    decks = [d['deck'] if isinstance(d, dict) else d for d in raw]
    labels = [d.get('label', f'deck {k}') if isinstance(d, dict) else f'deck {k}' for k, d in enumerate(raw)]
    n = len(decks)
    spec = json.loads(open(args.pilot[1:]).read() if args.pilot.startswith('@') else args.pilot)
    assert args.seeds <= 100
    jobs = []
    for p, q in combinations(range(n), 2):
        for i, j in ((p, q), (q, p)):
            for s in range(args.seeds):
                seed = RR_SEED_BASE + (p * n + q) * 100 + s
                for start in (0, 1):
                    jobs.append((spec, [decks[i], decks[j]], i, j, seed, start))
    t0 = time.time()
    rows = []
    with Pool(args.workers) as pool:
        for k, r in enumerate(pool.imap_unordered(_game, jobs, chunksize=2), 1):
            rows.append(r)
            if k % 250 == 0:
                print(f'{k}/{len(jobs)} games ({time.time() - t0:.0f}s)', flush=True)
    by = pair_outcomes(rows)
    m = matrix_from(by, n)
    scores = field_scores(m)
    mix, exploit = nash(m)
    boot = bootstrap(by, n, args.boot)
    first_player = [r for r in rows if r['win'] is not None]
    out = {'name': args.name, 'pilot': spec, 'decks_file': args.decks, 'labels': labels,
           'seeds_per_assignment': args.seeds, 'seed_base': RR_SEED_BASE,
           'scheduled': len(rows), 'completed': len(first_player),
           'errors': sum(1 for r in rows if r['error']),
           'starting_player_win_rate': round(sum((r['win'] == 1) == (r['start'] == 0) for r in first_player)
                                             / max(1, len(first_player)), 4),
           'wall_seconds': round(time.time() - t0, 1),
           'seconds_per_game': round(sum(r['seconds'] for r in rows) / max(1, len(rows)), 2),
           'matrix': np.round(m, 4).tolist(), 'field_score': np.round(scores, 4).tolist(),
           'nash_mix': np.round(mix, 4).tolist(), 'nash_exploitability': round(exploit, 5),
           'bootstrap': boot, 'rows': rows}
    json.dump(out, open(args.out, 'w'), indent=1)
    show(out)


def show(r):
    labels, n = r['labels'], len(r['labels'])
    short = [x[:14] for x in labels]
    print(f"\n{r['name']}: {r['completed']}/{r['scheduled']} games completed, {r['errors']} errors, "
          f"starting player won {r['starting_player_win_rate']:.1%}, {r['seconds_per_game']} s/game")
    print(' ' * 16 + ' '.join(f'{k:>5d}' for k in range(n)))
    for k in range(n):
        print(f'{k} {short[k]:<14s}' + ' '.join('   - ' if k == c else f"{r['matrix'][k][c]:5.2f}" for c in range(n)))
    b = r['bootstrap']
    print(f"{'deck':<17s}{'field':>6s}  {'95% interval':<15s}{'P(first)':>9s}{'Nash':>7s}{'P(Nash>=5%)':>12s}")
    for k in sorted(range(n), key=lambda k: -r['field_score'][k]):
        lo, hi = b['score_95'][k]
        print(f"{k} {short[k]:<15s}{r['field_score'][k]:6.1%}  [{lo:.1%}, {hi:.1%}]  {b['p_first'][k]:8.0%}"
              f"{r['nash_mix'][k]:7.1%}{b['p_in_nash_support'][k]:11.0%}")
    print(f"Nash exploitability {r['nash_exploitability']:.4f}")


def _ranks(v):
    order = np.argsort(v)
    ranks = np.empty(len(v))
    i = 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2
        i = j + 1
    return ranks


def compare(paths):
    rs = [json.load(open(p)) for p in paths]
    labels = rs[0]['labels']
    print(f"{'deck':<24s}" + ''.join(f"{r['name'][:16]:>18s}" for r in rs))
    for k, lab in enumerate(labels):
        print(f'{lab[:23]:<24s}' + ''.join(f"{r['field_score'][k]:9.1%} (#{int(len(labels) - _ranks(np.array(r['field_score']))[k])})"
                                            .rjust(18) for r in rs))
    for x in range(len(rs)):
        for y in range(x + 1, len(rs)):
            a, b = np.array(rs[x]['field_score']), np.array(rs[y]['field_score'])
            rho = float(np.corrcoef(_ranks(a), _ranks(b))[0, 1])
            ma, mb = np.array(rs[x]['matrix']), np.array(rs[y]['matrix'])
            iu = np.triu_indices(len(labels), 1)
            flips = int(np.sum((ma[iu] - .5) * (mb[iu] - .5) < 0))
            print(f"{rs[x]['name']} vs {rs[y]['name']}: rank correlation {rho:.2f}; matchups differ by "
                  f"{np.mean(np.abs(ma[iu] - mb[iu])):.1%} on average; {flips} of {len(iu[0])} change favourite")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pilot', help='pilot spec JSON, or @file')
    ap.add_argument('--name', default='pilot')
    ap.add_argument('--out')
    ap.add_argument('--decks', default=str(ROOT / 'planner/data/eval-decks-8.json'))
    ap.add_argument('--seeds', type=int, default=8)
    ap.add_argument('--workers', type=int, default=10)
    ap.add_argument('--boot', type=int, default=500)
    ap.add_argument('--compare', nargs='+')
    args = ap.parse_args()
    if args.compare:
        compare(args.compare)
    else:
        run(args)


if __name__ == '__main__':
    main()
