"""Hybrid tuning: start from given weights; candidates are random perturbations
plus periodic refits of the board evaluation to the latest self-play outcomes
(--refit-every 0 turns the refits off).

Same paired, sequential acceptance test as planner.tune (36-game batches; each
deck pairing gives both sides both decks, see planner.tune.paired_jobs):
  72 games: reject below 48% | 144: accept >= 58%, reject < 52%
  216: accept >= 56%, reject < 53% | 288: accept >= 55%, else reject
Every few candidates the candidate is a logistic-regression refit of the
evaluation (alternating a single weight set and an early/late staged set)
on the most recent recorded positions. Inputs remain own self-play games on
the tuning decks only.

  python3 -B -m planner.tune_hybrid --out planner/runs/tune-20261116-b \
      --start planner/runs/learned-weights-0222.json --until "2026-11-16 06:30"
"""
import argparse
import json
import os
import random
import time
from collections import deque
from datetime import datetime
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from planner import ROOT
from planner.evaluation import FEATURES, StagedWeights, Weights, weights_from_spec
from planner.learn import fit_logistic
from planner.tune import TUNE_SEED_BASE, _game, paired_jobs, perturb, tune_decks


def perturb_any(w, rng):
    if isinstance(w, StagedWeights):
        if rng.random() < 0.5:
            return StagedWeights(perturb(w.early, rng), w.late, w.t0, w.t1)
        return StagedWeights(w.early, perturb(w.late, rng), w.t0, w.t1)
    return perturb(w, rng)


def _tail_rows(path, n):
    if not Path(path).exists():
        return []
    rows = deque(maxlen=n)
    with open(path) as f:
        for line in f:
            if line.startswith('["turn_end"'):
                rows.append(line)
    return [json.loads(x) for x in rows]


class HybridTuner:
    def __init__(self, out, until, workers, seed, width, depth, start, refit_every, extra_positions, seed_block=5):
        self.out = Path(out)
        self.out.mkdir(parents=True, exist_ok=True)
        self.until, self.workers, self.width, self.depth = until, workers, width, depth
        self.refit_every = refit_every
        self.extra_positions = [p for p in extra_positions if p]
        self.decks = tune_decks()
        self.state_path = self.out / 'state.json'
        if self.state_path.exists():
            st = json.loads(self.state_path.read_text())
            self.champion = weights_from_spec(st['champion'])
            self.original = weights_from_spec(st['original'])
            self.rng = random.Random()
            self.rng.setstate(tuple(tuple(x) if isinstance(x, list) else x for x in st['rng']))
            self.next_seed, self.history = st['next_seed'], st['history']
        else:
            self.champion = self.original = start
            self.rng = random.Random(seed)
            # One million seeds per run, disjoint from every other tuning run and far below
            # the evaluation range (90,000,000+). Run 1 used block 0, run b block 5.
            self.next_seed = TUNE_SEED_BASE + seed_block * 1_000_000
            self.history = []

    def save(self):
        st = {'champion': self.champion.as_dict(), 'original': self.original.as_dict(),
              'rng': self.rng.getstate(), 'next_seed': self.next_seed, 'history': self.history,
              'width': self.width, 'depth': self.depth, 'refit_every': self.refit_every,
              'extra_positions': self.extra_positions, 'updated': time.time()}
        tmp = self.state_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(st, indent=1))
        os.replace(tmp, self.state_path)
        (self.out / 'champion.json').write_text(json.dumps(self.champion.as_dict(), indent=1))

    def spec(self, w):
        return {'kind': 'planner', 'weights': w.as_dict(), 'width': self.width, 'depth': self.depth, 'record': True}

    def refit(self, staged):
        rows = _tail_rows(self.out / 'positions.jsonl', 150_000)
        if len(rows) < 60_000:
            for p in self.extra_positions:
                rows = _tail_rows(p, 150_000 - len(rows)) + rows
        if len(rows) < 20_000:
            return None
        X = np.asarray([r[2:2 + len(FEATURES)] for r in rows], float)
        y = np.asarray([r[-1] for r in rows], float)
        turns = np.asarray([r[1] for r in rows], float)
        if not staged:
            _, coef = fit_logistic(X, y)
            if coef[0] <= 0:
                return None
            return Weights.from_vector(coef / coef[0])
        early, late = turns <= 8, turns > 8
        if early.sum() < 5000 or late.sum() < 5000:
            return None
        _, ce = fit_logistic(X[early], y[early])
        _, cl = fit_logistic(X[late], y[late])
        return StagedWeights(Weights.from_vector(ce), Weights.from_vector(cl), 4.0, 12.0)

    def propose(self):
        n = len(self.history)
        if self.refit_every and n % self.refit_every == self.refit_every - 1:
            staged = (n // self.refit_every) % 2 == 1
            cand = self.refit(staged)
            if cand is not None:
                return cand, 'refit_staged' if staged else 'refit'
        return perturb_any(self.champion, self.rng), 'perturb'

    def batch(self, pool, a, b, pairs=9):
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
            wins += int(r['winner'] == (0 if r['tag'] == 0 else 1))
        with open(self.out / 'positions.jsonl', 'a') as f:
            for rec in records:
                f.write(json.dumps([rec['kind'], rec['turn'], *rec['features'], rec['won']]) + '\n')
        return wins, games

    def run(self):
        with Pool(self.workers) as pool:
            self.save()
            while time.time() < self.until and not (self.out / 'STOP').exists():
                cand, source = self.propose()
                t0 = time.time()
                wins = games = 0
                decision = None
                for stage in range(8):
                    w, g = self.batch(pool, cand, self.champion)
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
                         'source': source, 'candidate': cand.as_dict(), 'wins': wins, 'games': games,
                         'rate': round(wins / max(1, games), 4), 'decision': decision or 'unfinished',
                         'seconds': round(time.time() - t0, 1)}
                if decision == 'accept':
                    self.champion = cand
                    w1, g1 = self.batch(pool, cand, self.original)
                    w2, g2 = self.batch(pool, cand, self.original)
                    entry['vs_original'] = {'wins': w1 + w2, 'games': g1 + g2}
                self.history.append(entry)
                self.save()
                print(json.dumps({k: entry[k] for k in ('n', 'time', 'source', 'rate', 'games', 'decision', 'seconds')}
                                 | ({'vs_original': entry['vs_original']} if 'vs_original' in entry else {})),
                      flush=True)


def load_start(path):
    d = json.loads(Path(path).read_text())
    return weights_from_spec(d.get('planner_weights', d))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--start', required=True, help='weights JSON (flat, staged, or a planner.learn report)')
    ap.add_argument('--until', required=True)
    ap.add_argument('--workers', type=int, default=9)
    ap.add_argument('--seed', type=int, default=20261117)
    ap.add_argument('--width', type=int, default=8)
    ap.add_argument('--depth', type=int, default=10)
    ap.add_argument('--refit-every', type=int, default=6)
    ap.add_argument('--extra-positions', nargs='*', default=[])
    ap.add_argument('--seed-block', type=int, default=5, help='tuning seeds start at 10,000,000 + block x 1,000,000')
    a = ap.parse_args()
    until = datetime.strptime(a.until, '%Y-%m-%d %H:%M').timestamp()
    HybridTuner(a.out, until, a.workers, a.seed, a.width, a.depth, load_start(a.start),
                a.refit_every, a.extra_positions, a.seed_block).run()


if __name__ == '__main__':
    main()
