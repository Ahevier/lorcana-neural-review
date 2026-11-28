"""Tune the planner's board-evaluation weights by self-play.

A candidate (a perturbation of the champion's weights) plays the champion in
paired games: each sampled deck pairing is played with both deck assignments
and both starting players. Sequential test per candidate (36-game batches):
  after 72 games:  reject below 48%
  after 144 games: accept at 58% or more; reject below 52%
  after 216 games: accept at 56% or more; reject below 53%
  after 288 games: accept at 55% or more; otherwise reject
Every accepted champion is also measured against the original weights (for
information only; it never drives acceptance).

Only self-play outcomes on the tuning deck bank are inputs. The 8-deck
evaluation set and its seed range are never used here.

  python3 -B -m planner.tune --out planner/runs/tune-<date> --until "2026-11-16 06:30" --workers 9
"""
import argparse
import json
import math
import os
import random
import time
from datetime import datetime
from multiprocessing import Pool
from pathlib import Path

from planner import ROOT
from planner.evaluation import FEATURES, Weights

TUNE_SEED_BASE = 10_000_000
FLOOR = {'lore': .1, 'quest': .1, 'body': .02, 'hand': .05, 'ink_early': .05, 'ink_late': .02,
         'exposed_lore': .05, 'exposed_body': .01, 'race': .05}


def tune_decks(n=32):
    path = ROOT / 'planner/data/tune-decks-32.json'
    if path.exists():
        return json.loads(path.read_text())
    from planner.match import engine_and_cards
    from experiment_features import random_legal_deck
    _, cards = engine_and_cards()
    decks = [sorted(random_legal_deck(cards, random.Random(55_000 + i))) for i in range(n)]
    path.write_text(json.dumps(decks))
    return decks


def _game(job):
    from planner import fastsim
    from planner.match import play
    fastsim.enable()
    specs, decks, seed, start, tag = job
    r = play(specs, decks, seed, start)
    return {'tag': tag, 'status': r['status'], 'winner': r['winner'], 'turns': r['turns'],
            'records': r['records'], 'error': r['error']}


def paired_jobs(spec_a, spec_b, deck_i, deck_j, seed):
    """Four games for one deck pairing on one shuffle seed.

    Seat 0 always holds deck_i and seat 1 deck_j, and the two sides trade seats, so
    each side plays both decks against the other from identical shuffles, once per
    starting player. Tag 0 means side a sits in seat 0.

    (Before 04:05 on 2026-11-16 the second pair of games also swapped the decks,
    which left side a on deck_i in all four games; deck luck did not cancel.)
    """
    jobs = []
    for start in (0, 1):
        jobs.append(([spec_a, spec_b], [deck_i, deck_j], seed, start, 0))
        jobs.append(([spec_b, spec_a], [deck_i, deck_j], seed, start, 1))
    return jobs


def perturb(w, rng):
    v = w.as_dict()
    keys = list(FEATURES)
    if rng.random() < 0.5:
        for k in rng.sample(keys, rng.choice((1, 2))):
            scale = max(abs(v[k]), FLOOR[k])
            v[k] = v[k] + rng.choice((-1, 1)) * scale * rng.uniform(0.3, 0.8)
    else:
        for k in keys:
            v[k] = v[k] + rng.gauss(0, 0.25) * max(abs(v[k]), FLOOR[k])
    return Weights.from_dict(v)


def wilson_low(w, n, z=1.64):
    if n == 0:
        return 0.0
    p = w / n
    d = 1 + z * z / n
    return ((p + z * z / (2 * n)) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / d


class Tuner:
    def __init__(self, out, until, workers, seed, width, depth):
        self.out = Path(out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.until = until
        self.workers = workers
        self.width, self.depth = width, depth
        self.decks = tune_decks()
        self.state_path = self.out / 'state.json'
        if self.state_path.exists():
            st = json.loads(self.state_path.read_text())
            self.champion = Weights.from_dict(st['champion'])
            self.original = Weights.from_dict(st['original'])
            self.rng = random.Random()
            self.rng.setstate(tuple(tuple(x) if isinstance(x, list) else x for x in st['rng']))
            self.next_seed = st['next_seed']
            self.history = st['history']
        else:
            self.champion = self.original = Weights()
            self.rng = random.Random(seed)
            self.next_seed = TUNE_SEED_BASE
            self.history = []

    def save(self):
        st = {'champion': self.champion.as_dict(), 'original': self.original.as_dict(),
              'rng': self.rng.getstate(), 'next_seed': self.next_seed, 'history': self.history,
              'width': self.width, 'depth': self.depth, 'updated': time.time()}
        tmp = self.state_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(st, indent=1))
        os.replace(tmp, self.state_path)
        (self.out / 'champion.json').write_text(json.dumps(self.champion.as_dict(), indent=1))

    def spec(self, w):
        return {'kind': 'planner', 'weights': w.as_dict(), 'width': self.width, 'depth': self.depth, 'record': True}

    def batch(self, pool, a, b, pairs=9):
        """Paired games between weights a (counted) and b. Returns (wins_a, games, records)."""
        jobs = []
        for _ in range(pairs):
            i, j = self.rng.sample(range(len(self.decks)), 2)
            seed = self.next_seed
            self.next_seed += 1
            jobs.extend(paired_jobs(self.spec(a), self.spec(b), self.decks[i], self.decks[j], seed))
        wins = games = 0
        records = []
        for r in pool.imap_unordered(_game, jobs):
            records.extend(r['records'])
            if r['status'] != 'completed':
                continue
            games += 1
            a_seat = 0 if r['tag'] == 0 else 1
            wins += int(r['winner'] == a_seat)
        return wins, games, records

    def log_records(self, records):
        with open(self.out / 'positions.jsonl', 'a') as f:
            for rec in records:
                f.write(json.dumps([rec['kind'], rec['turn'], *rec['features'], rec['won']]) + '\n')

    def run(self):
        with Pool(self.workers) as pool:
            self.save()
            while time.time() < self.until and not (self.out / 'STOP').exists():
                cand = perturb(self.champion, self.rng)
                t0 = time.time()
                wins = games = 0
                decision = None
                for stage in range(8):
                    w, g, recs = self.batch(pool, cand, self.champion)
                    self.log_records(recs)
                    wins, games = wins + w, games + g
                    rate = wins / max(1, games)
                    if stage == 1 and rate < .48:
                        decision = 'reject'
                    elif stage == 3 and rate >= .58:
                        decision = 'accept'
                    elif stage == 3 and rate < .52:
                        decision = 'reject'
                    elif stage == 5 and rate >= .56:
                        decision = 'accept'
                    elif stage == 5 and rate < .53:
                        decision = 'reject'
                    elif stage == 7:
                        decision = 'accept' if rate >= .55 else 'reject'
                    if decision or time.time() >= self.until:
                        break
                entry = {'n': len(self.history), 'time': datetime.now().isoformat(timespec='seconds'),
                         'candidate': cand.as_dict(), 'wins': wins, 'games': games,
                         'rate': round(wins / max(1, games), 4), 'decision': decision or 'unfinished',
                         'seconds': round(time.time() - t0, 1)}
                if decision == 'accept':
                    self.champion = cand
                    w, g, recs = self.batch(pool, cand, self.original, pairs=9)
                    self.log_records(recs)
                    w2, g2, recs = self.batch(pool, cand, self.original, pairs=9)
                    self.log_records(recs)
                    entry['vs_original'] = {'wins': w + w2, 'games': g + g2}
                self.history.append(entry)
                self.save()
                print(json.dumps({k: entry[k] for k in ('n', 'time', 'rate', 'games', 'decision', 'seconds')}
                                 | ({'vs_original': entry['vs_original']} if 'vs_original' in entry else {})),
                      flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--until', required=True, help='local time, e.g. "2026-11-16 06:30"')
    ap.add_argument('--workers', type=int, default=9)
    ap.add_argument('--seed', type=int, default=20261116)
    ap.add_argument('--width', type=int, default=8)
    ap.add_argument('--depth', type=int, default=10)
    a = ap.parse_args()
    until = datetime.strptime(a.until, '%Y-%m-%d %H:%M').timestamp()
    Tuner(a.out, until, a.workers, a.seed, a.width, a.depth).run()


if __name__ == '__main__':
    main()
