"""Win rates with uncertainty for evaluation games (crates/planner/src/bin/eval_games.rs records,
lorcana-rust-eval/1). Evaluation only: nothing here feeds training or chooses anything.

Score of side A: a win counts 1, a draw 1/2, a loss 0. Games that ended in an engine error or at
the ply limit are not scored; they are counted (errors, unfinished) and reported beside the score.

Two intervals:
  wilson     the Wilson score interval, treating every scored game as independent (draws count
             as half a success). Games of one deal are not independent, and here they mostly lean
             the other way: each task is played from both seats and the deal often decides which
             seat wins, so A tends to win one of the pair and lose the other. This interval is then
             wider than the deal bootstrap, not narrower (smoke calibration: 0.412-0.549 against
             0.455-0.505). Shown for reference only.
  bootstrap  resamples deals with replacement (a deal = one seed: its 4 games, both starting
             seats x both seat assignments), recomputes the pooled score each time, and takes the
             percentile interval. This is the interval decisions use.

Seat checks. bin fixed_tasks (crates/planner/src/tasks.rs fixed_deals) always gives seat 0 the
lower-index deck of the deal's pairing, so on a deal of two different decks "A from seat 1" is also
"A with the other deck": that split measures deck strength as much as seat. It cancels in A's score
(A plays both seats of every task) but it is not a seat check. The seat check proper is
seat1_win_rate_mirror: the share of decided games won by seat 1 on mirror deals (the same deck in
both seats), where seat is the only difference between the two players' positions.
paired_difference resamples the deals two comparisons share, the same resample for both, and
reports the difference of their pooled scores: the comparisons are played on the same deals, so
deal luck cancels from the difference.

  python3 -B -m planner.eval_stats <eval folder> [...]
"""
import json
import math
import sys
from pathlib import Path

import numpy as np

FORMAT = 'lorcana-rust-eval/1'
EVAL_ONLY = 'EVAL_ONLY'
Z95 = 1.959963984540054


def load_games(folder):
    """The games of an evaluation folder (must hold EVAL_ONLY and lorcana-rust-eval/1 lines)."""
    folder = Path(folder)
    if not (folder / EVAL_ONLY).exists():
        raise ValueError(f'{folder} is not an evaluation folder (no {EVAL_ONLY})')
    games = []
    for f in sorted(folder.glob('eval-*.jsonl')):
        for k, line in enumerate(f.read_text().splitlines(), 1):
            if not line.strip():
                continue
            g = json.loads(line)
            if g.get('format') != FORMAT:
                raise ValueError(f'{f}:{k}: format {g.get("format")!r}, expected {FORMAT!r}')
            games.append(g)
    ids = [g['game'] for g in games]
    if len(ids) != len(set(ids)):
        raise ValueError(f'{folder}: a game id appears twice')
    return sorted(games, key=lambda g: g['game'])


def points(g, side='a'):
    """Side's points for one game, or None when the game is not scored (error, ply limit)."""
    if g['status'] == 'completed':
        return 1.0 if g['winner_side'] == side else 0.0
    if g['status'] == 'draw':
        return 0.5
    return None


def tally(games, side='a'):
    other = 'b' if side == 'a' else 'a'
    t = {'games': len(games), 'wins': 0, 'losses': 0, 'draws': 0, 'errors': 0, 'unfinished': 0}
    for g in games:
        if g['status'] == 'completed':
            t['wins' if g['winner_side'] == side else 'losses'] += 1
            assert g['winner_side'] in (side, other)
        elif g['status'] == 'draw':
            t['draws'] += 1
        elif g['status'] == 'error':
            t['errors'] += 1
        else:
            t['unfinished'] += 1
    t['scored'] = t['wins'] + t['losses'] + t['draws']
    t['score'] = (t['wins'] + 0.5 * t['draws']) / t['scored'] if t['scored'] else float('nan')
    t['error_rate'] = t['errors'] / t['games'] if t['games'] else float('nan')
    return t


def by_deal(games, side='a'):
    """{deal (pair id): [points, scored games]}"""
    out = {}
    for g in games:
        p = points(g, side)
        if p is None:
            continue
        d = out.setdefault(int(g['pair']), [0.0, 0])
        d[0] += p
        d[1] += 1
    return out


def is_mirror(g):
    """Both seats hold the same deck (the same card list): a seat difference is not a deck difference.
    False when the record names neither its decks nor their kinds."""
    ids = g.get('deck_ids')
    if ids is not None:
        return ids[0] == ids[1]
    kinds = g.get('deck_kinds')
    return kinds is not None and kinds[0] == kinds[1]


def wilson(successes, n, z=Z95):
    if n <= 0:
        return (float('nan'), float('nan'))
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def _arrays(table, keys):
    return (np.array([table[k][0] for k in keys], dtype=np.float64), np.array([table[k][1] for k in keys], dtype=np.float64))


def bootstrap(table, resamples=2000, seed=0, level=0.95):
    """Percentile interval of the pooled score over deals resampled with replacement."""
    keys = sorted(table)
    if not keys:
        return (float('nan'), float('nan'))
    pts, n = _arrays(table, keys)
    idx = np.random.default_rng(seed).integers(0, len(keys), (resamples, len(keys)))
    tot = n[idx].sum(axis=1)
    s = np.where(tot > 0, pts[idx].sum(axis=1) / np.maximum(tot, 1), np.nan)
    a = (1 - level) / 2
    lo, hi = np.nanquantile(s, [a, 1 - a])
    return (float(lo), float(hi))


def pooled(table, keys=None):
    keys = sorted(table) if keys is None else keys
    pts, n = _arrays(table, keys)
    return float(pts.sum() / n.sum()) if n.sum() else float('nan')


def paired_difference(t1, t2, resamples=2000, seed=0, level=0.95):
    """score(t1) - score(t2) over the deals both have, with a paired deal-bootstrap interval."""
    keys = sorted(set(t1) & set(t2))
    if not keys:
        return {'deals': 0, 'difference': float('nan'), 'interval': [float('nan'), float('nan')]}
    p1, n1 = _arrays(t1, keys)
    p2, n2 = _arrays(t2, keys)
    idx = np.random.default_rng(seed).integers(0, len(keys), (resamples, len(keys)))
    d = p1[idx].sum(axis=1) / np.maximum(n1[idx].sum(axis=1), 1) - p2[idx].sum(axis=1) / np.maximum(n2[idx].sum(axis=1), 1)
    a = (1 - level) / 2
    lo, hi = np.quantile(d, [a, 1 - a])
    return {'deals': len(keys), 'difference': pooled(t1, keys) - pooled(t2, keys), 'interval': [float(lo), float(hi)]}


def summarize(folder, resamples=2000, seed=0, level=0.95, side='a'):
    games = load_games(folder)
    t = tally(games, side)
    table = by_deal(games, side)
    z = Z95 if abs(level - 0.95) < 1e-12 else _z(level)
    t['wilson'] = list(wilson(t['wins'] + 0.5 * t['draws'], t['scored'], z))
    t['bootstrap'] = list(bootstrap(table, resamples, seed, level))
    t['deals'] = len(table)
    t['level'] = level
    # A's score from each seat over all deals (deck-confounded, see the module notes), how often the
    # starter won, and the seat check proper: seat 1's share of decided mirror-deal games.
    for seat in (0, 1):
        sub = [g for g in games if g['a_seat'] == seat]
        t[f'score_from_seat_{seat}'] = tally(sub, side)['score'] if sub else float('nan')
    won = [g for g in games if g['status'] == 'completed']
    t['starter_win_rate'] = (sum(1 for g in won if g['winner'] == g['starting_player']) / len(won)) if won else float('nan')
    mirror = [g for g in won if is_mirror(g)]
    t['mirror_games'] = len(mirror)
    t['seat1_win_rate_mirror'] = (sum(1 for g in mirror if g['winner'] == 1) / len(mirror)) if mirror else float('nan')
    return t, table


def _z(level):
    """Two-sided normal quantile for `level` (bisection on erf; levels other than 0.95)."""
    target = level
    lo, hi = 0.0, 10.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if math.erf(mid / math.sqrt(2)) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def main():
    for folder in sys.argv[1:]:
        t, _ = summarize(folder)
        print(folder, json.dumps({k: t[k] for k in ('games', 'wins', 'losses', 'draws', 'errors', 'score', 'wilson',
                                                     'bootstrap', 'deals')}))


if __name__ == '__main__':
    main()
