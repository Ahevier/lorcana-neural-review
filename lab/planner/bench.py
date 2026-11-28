"""Held-out benchmark: any pilots against each other on the 8-deck evaluation set.

Every matchup plays all 28 deck pairings with both deck assignments and both
starting players, for --seeds shuffle seeds each, from a seed range that the
tuner never uses. Intervals bootstrap whole deck pairings.

  python3 -B -m planner.bench --config planner/runs/final-matchups.json --out planner/runs/final-bench.json
Config: {"pilots": {"name": spec, ...}, "matchups": [["a", "b"], ...]}
"""
import argparse
import json
import random
import time
from itertools import combinations
from multiprocessing import Pool

from planner import ROOT

EVAL_SEED_BASE = 90_000_000


def _game(job):
    from planner import fastsim
    from planner.match import play
    fastsim.enable()
    m, specs, decks, i, j, seed, start = job
    t = time.time()
    r = play(specs, decks, seed, start)
    return {'m': m, 'i': i, 'j': j, 'seed': seed, 'start': start, 'status': r['status'],
            'win': int(r['winner'] == 0) if r['status'] == 'completed' else None,
            'turns': r['turns'], 'seconds': round(time.time() - t, 2), 'error': r['error']}


def pairing_ci(rows, reps=4000, seed=1):
    by = {}
    for r in rows:
        by.setdefault((min(r['i'], r['j']), max(r['i'], r['j'])), []).append(r['win'])
    blocks = list(by.values())
    if not blocks:
        return None
    rng = random.Random(seed)
    stats = []
    for _ in range(reps):
        flat = [x for _ in blocks for x in blocks[rng.randrange(len(blocks))]]
        stats.append(sum(flat) / len(flat))
    stats.sort()
    return [round(stats[int(.025 * reps)], 4), round(stats[int(.975 * reps)], 4)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--seeds', type=int, default=2)
    ap.add_argument('--workers', type=int, default=10)
    ap.add_argument('--seed-offset', type=int, default=0)
    ap.add_argument('--max-pairs', type=int, default=None, help='limit deck pairings (development runs)')
    ap.add_argument('--decks', default=str(ROOT / 'planner/data/eval-decks-8.json'))
    a = ap.parse_args()
    cfg = json.load(open(a.config))
    raw = json.load(open(a.decks))
    decks = [d['deck'] if isinstance(d, dict) else d for d in raw]
    labels = [d.get('label', f'deck {k}') if isinstance(d, dict) else f'deck {k}' for k, d in enumerate(raw)]
    pairs = list(combinations(range(len(decks)), 2))
    if a.max_pairs:
        random.Random(7).shuffle(pairs)
        pairs = pairs[:a.max_pairs]
    jobs = []
    for m, (x, y) in enumerate(cfg['matchups']):
        specs = [cfg['pilots'][x], cfg['pilots'][y]]
        for p, q in pairs:
            for i, j in ((p, q), (q, p)):
                for s in range(a.seeds):
                    seed = EVAL_SEED_BASE + a.seed_offset + 1000 * p + 10 * q + s
                    for start in (0, 1):
                        jobs.append((m, specs, [decks[i], decks[j]], i, j, seed, start))
    t0 = time.time()
    rows = []
    with Pool(a.workers) as pool:
        for k, r in enumerate(pool.imap_unordered(_game, jobs, chunksize=2), 1):
            rows.append(r)
            if k % 250 == 0:
                print(f'{k}/{len(jobs)} games ({time.time() - t0:.0f}s)', flush=True)
    summary = []
    for m, (x, y) in enumerate(cfg['matchups']):
        rs = [r for r in rows if r['m'] == m]
        done = [r for r in rs if r['win'] is not None]
        w = sum(r['win'] for r in done)
        summary.append({'pilot': x, 'opponent': y, 'wins': w, 'games': len(done), 'scheduled': len(rs),
                        'win_rate': round(w / max(1, len(done)), 4), 'pairing_bootstrap_95': pairing_ci(done),
                        'by_pilot_deck': {labels[k]: [sum(r['win'] for r in done if r['i'] == k),
                                                      sum(1 for r in done if r['i'] == k)] for k in range(len(decks))},
                        'seconds_per_game': round(sum(r['seconds'] for r in rs) / max(1, len(rs)), 2)})
    out = {'config': cfg, 'seeds_per_pairing_assignment': a.seeds, 'seed_base': EVAL_SEED_BASE + a.seed_offset,
           'wall_seconds': round(time.time() - t0, 1), 'summary': summary, 'rows': rows}
    json.dump(out, open(a.out, 'w'), indent=1)
    for s in summary:
        print(f"{s['pilot']:>22s} vs {s['opponent']:<22s} {s['wins']:3d}/{s['games']:3d} = {s['win_rate']:.1%}  "
              f"95% {s['pairing_bootstrap_95']}  ({s['seconds_per_game']}s/game)")


if __name__ == '__main__':
    main()
