"""Every number in planner/MORNING_REPORT.md, recomputed from the run files.

  python3 -B -m planner.report_numbers            # prints tables, writes runs/report-numbers.json

Reads the three tuning runs, the held-out benchmark (runs/final-bench.json) and the
deck round robins (runs/rr-*.json). It only reads results; nothing here picks a pilot.

Round-robin noise check: each round robin used 20 shuffle seeds per deck pairing and
seat assignment. Splitting them into seeds 0-9 and 10-19 gives two independent half
samples of the same pilot. How well the halves agree (corrected to full length with
the Spearman-Brown formula) is the reliability of that pilot's numbers; the agreement
between two pilots can't exceed the square root of the product of their
reliabilities, so `observed / ceiling` near 1 means the pilots agree up to sampling
noise and clearly below 1 means the pilot genuinely changes the deck ranking.

The direct test uses the fact that every pilot's round robin saw identical deals. For
each deal (deck pair and seed: four games, both seat assignments and both starting
players) it takes the difference between two pilots' results. If the pilot made no
difference to any matchup, the sign of each deal's difference would be a coin flip;
flipping signs at random gives the exact null distribution of the sum of squared
matchup differences (a paired permutation test), and the same flips give one for the
decks' field scores. `true_diff_sd` is how far the pilot moves a typical matchup
once sampling noise is subtracted.
"""
import json
import math
from pathlib import Path

import numpy as np

from planner import ROOT
from planner.roundrobin import RR_SEED_BASE, _ranks, field_scores, matrix_from, nash, pair_outcomes

R = ROOT / 'planner/runs'
RUNS = [('run 1', 'tune-20261116'), ('run 2', 'tune-20261116-b'), ('run 3', 'tune-20261116-c')]
RR = ['heuristic', 'planner_default', 'planner_tuned']


def tuning():
    out = []
    for label, folder in RUNS:
        st = json.loads((R / folder / 'state.json').read_text())
        h = st['history']
        acc = [e for e in h if e['decision'] == 'accept']
        vo_w = sum(e.get('vs_original', {}).get('wins', 0) for e in acc)
        vo_g = sum(e.get('vs_original', {}).get('games', 0) for e in acc)
        games = sum(e['games'] for e in h) + sum(e.get('vs_original', {}).get('games', 0) for e in h)
        tot = sum(e['games'] for e in h)
        pooled = sum(e['rate'] * e['games'] for e in h) / max(1, tot)
        by = {}
        for e in h:
            s = e.get('source', 'perturb')
            by.setdefault(s, [0, 0])
            by[s][0] += 1
            by[s][1] += e['decision'] == 'accept'
        out.append({'run': label, 'folder': folder, 'start': h[0]['time'], 'end': h[-1]['time'],
                    'candidates': len(h), 'accepted': len(acc), 'games': games, 'by_source': by,
                    'candidate_games': tot, 'pooled_candidate_rate_vs_champion': round(pooled, 4),
                    'champions_vs_start': [vo_w, vo_g]})
    return out


def bt_ratings(summary, anchor='heuristic', iters=5000):
    """Bradley-Terry strengths from the matchup win counts, as Elo-style points (anchor = 0)."""
    names = sorted({s['pilot'] for s in summary} | {s['opponent'] for s in summary})
    k = {n: i for i, n in enumerate(names)}
    wins = np.zeros((len(names), len(names)))
    for s in summary:
        a, b = k[s['pilot']], k[s['opponent']]
        wins[a, b] += s['wins']
        wins[b, a] += s['games'] - s['wins']
    games = wins + wins.T
    p = np.ones(len(names))
    for _ in range(iters):
        denom = np.array([sum(games[i, j] / (p[i] + p[j]) for j in range(len(names)) if j != i)
                          for i in range(len(names))])
        p = np.maximum(wins.sum(1), 1e-9) / denom
        p /= p[k[anchor]]
    return {n: round(400 * math.log10(p[k[n]]), 0) for n in names}


def paired_differences(b, reps=4000, seed=1):
    """For two pilots that faced the same opponent, the difference in their results on
    identical deals (same decks, seats, shuffle seed and starting player), with a 95%
    interval from resampling deck pairings. Deal luck cancels, so this is tighter than
    comparing the two win rates."""
    cfg = b['config']
    games = {}
    for r in b['rows']:
        if r['win'] is not None:
            games.setdefault(r['m'], {})[(r['i'], r['j'], r['seed'], r['start'])] = r['win']
    rng = np.random.default_rng(seed)
    out = []
    ms = list(enumerate(cfg['matchups']))
    for x, (pa, oa) in ms:
        for y, (pb, ob) in ms:
            if y <= x or oa != ob:
                continue
            ga, gb = games.get(x, {}), games.get(y, {})
            by = {}
            for k in ga.keys() & gb.keys():
                by.setdefault((min(k[0], k[1]), max(k[0], k[1])), []).append(ga[k] - gb[k])
            if not by:
                continue
            blocks = [np.asarray(v, float) for v in by.values()]
            flat = np.concatenate(blocks)
            boot = []
            for _ in range(reps):
                pick = rng.integers(0, len(blocks), len(blocks))
                boot.append(np.concatenate([blocks[i] for i in pick]).mean())
            out.append({'a': pa, 'b': pb, 'opponent': oa, 'deals': int(len(flat)),
                        'difference': round(float(flat.mean()), 4),
                        'ci95': [round(float(np.percentile(boot, 2.5)), 4), round(float(np.percentile(boot, 97.5)), 4)],
                        'a_won_b_lost': int((flat > 0).sum()), 'b_won_a_lost': int((flat < 0).sum())})
    return out


def bench():
    path = R / 'final-bench.json'
    if not path.exists():
        return None
    b = json.loads(path.read_text())
    rows = []
    for s in b['summary']:
        rows.append({'pilot': s['pilot'], 'opponent': s['opponent'], 'wins': s['wins'], 'games': s['games'],
                     'unresolved': s['scheduled'] - s['games'], 'win_rate': s['win_rate'],
                     'ci95': s['pairing_bootstrap_95'], 'seconds_per_game': s['seconds_per_game']})
    errors = sum(1 for r in b['rows'] if r.get('error'))
    statuses = {}
    for r in b['rows']:
        statuses[r['status']] = statuses.get(r['status'], 0) + 1
    return {'wall_seconds': b['wall_seconds'], 'games_scheduled': len(b['rows']), 'statuses': statuses,
            'errors': errors, 'seeds_per_assignment': b['seeds_per_pairing_assignment'], 'seed_base': b['seed_base'],
            'aliases': b['config'].get('aliases', {}), 'matchups': rows, 'elo_vs_heuristic': bt_ratings(b['summary']),
            'paired': paired_differences(b),
            'mean_turns': round(float(np.mean([r['turns'] for r in b['rows'] if r['win'] is not None])), 1)}


def _half(rows, lo, hi):
    return [r for r in rows if lo <= (r['seed'] - RR_SEED_BASE) % 100 < hi]


def _cells(m):
    iu = np.triu_indices(len(m), 1)
    return np.asarray(m)[iu]


def _spearman(a, b):
    return float(np.corrcoef(_ranks(np.asarray(a)), _ranks(np.asarray(b)))[0, 1])


def _sb(r):
    """Spearman-Brown: reliability of the full sample from the half-sample correlation."""
    return 2 * r / (1 + r) if r > -1 else float('nan')


def clusters(r):
    """(cells, seeds) array: per deal, the lower-numbered deck's mean result over its completed games."""
    n, seeds = len(r['labels']), r['seeds_per_assignment']
    iu = list(zip(*np.triu_indices(n, 1)))
    k = {c: x for x, c in enumerate(iu)}
    tot, cnt = np.zeros((len(iu), seeds)), np.zeros((len(iu), seeds))
    for g in r['rows']:
        if g['win'] is None:
            continue
        p, q = min(g['i'], g['j']), max(g['i'], g['j'])
        s = (g['seed'] - RR_SEED_BASE) % 100
        tot[k[(p, q)], s] += g['win'] if g['i'] == p else 1 - g['win']
        cnt[k[(p, q)], s] += 1
    with np.errstate(invalid='ignore'):
        return tot / cnt, iu


def paired_test(ca, cb, iu, n, perms=20000, seed=7):
    """Sign-flip permutation test that two pilots give the same matchups (and field scores)."""
    d = ca - cb
    ok = ~np.isnan(d)
    d = np.where(ok, d, 0.0)
    cnt = ok.sum(1)
    signs = np.zeros((n, len(iu)))
    for c, (p, q) in enumerate(iu):
        signs[p, c], signs[q, c] = 1.0, -1.0

    def stats(dd):
        cell = dd.sum(-1) / cnt
        field = cell @ signs.T / (n - 1)
        return (cell ** 2).sum(-1), (field ** 2).sum(-1), cell

    obs_cell, obs_field, cell = stats(d)
    rng = np.random.default_rng(seed)
    ge_cell = ge_field = 0
    for _ in range(perms // 1000):
        flip = rng.choice([-1.0, 1.0], size=(1000,) + d.shape)
        pc, pf, _ = stats(flip * d)
        ge_cell += int((pc >= obs_cell - 1e-12).sum())
        ge_field += int((pf >= obs_field - 1e-12).sum())
    noise = np.array([np.var(d[c][ok[c]], ddof=1) / cnt[c] for c in range(len(iu))])
    return {'p_matchups': round((1 + ge_cell) / (1 + perms), 4), 'p_field_scores': round((1 + ge_field) / (1 + perms), 4),
            'true_diff_sd': round(math.sqrt(max(0.0, float(np.mean(cell ** 2) - np.mean(noise)))), 4),
            'observed_diff_rms': round(float(np.sqrt(np.mean(cell ** 2))), 4)}


def roundrobins():
    rs = {}
    for name in RR:
        path = R / f'rr-{name}.json'
        if path.exists():
            rs[name] = json.loads(path.read_text())
    if not rs:
        return None
    out = {'pilots': {}, 'pairs': []}
    halves = {}
    for name, r in rs.items():
        n = len(r['labels'])
        seeds = r['seeds_per_assignment']
        h1 = matrix_from(pair_outcomes(_half(r['rows'], 0, seeds // 2)), n)
        h2 = matrix_from(pair_outcomes(_half(r['rows'], seeds // 2, seeds)), n)
        halves[name] = (h1, h2)
        cell_r = float(np.corrcoef(_cells(h1), _cells(h2))[0, 1])
        score_r = _spearman(field_scores(h1), field_scores(h2))
        m = np.asarray(r['matrix'])
        # matchup spread: SD of the 28 matchup win rates, minus what sampling noise adds (deals as clusters)
        cells = _cells(m)
        cl, _ = clusters(r)
        noise_var = np.nanmean([np.nanvar(row, ddof=1) / np.count_nonzero(~np.isnan(row)) for row in cl])
        true_sd = math.sqrt(max(0.0, np.var(cells) - noise_var))
        completed = [x for x in r['rows'] if x['win'] is not None]
        out['pilots'][name] = {
            'labels': r['labels'], 'scheduled': r['scheduled'], 'completed': r['completed'], 'errors': r['errors'],
            'starting_player_win_rate': r['starting_player_win_rate'], 'seconds_per_game': r['seconds_per_game'],
            'wall_seconds': r['wall_seconds'], 'mean_turns': round(float(np.mean([x['turns'] for x in completed])), 1),
            'field_score': r['field_score'], 'score_95': r['bootstrap']['score_95'], 'p_first': r['bootstrap']['p_first'],
            'nash_mix': r['nash_mix'], 'p_in_nash_support': r['bootstrap']['p_in_nash_support'],
            'nash_exploitability': r['nash_exploitability'], 'matrix': r['matrix'],
            'matchup_sd_observed': round(float(np.std(cells)), 4), 'matchup_sd_true': round(true_sd, 4),
            'split_half_cell_r': round(cell_r, 3), 'reliability_cells': round(_sb(cell_r), 3),
            'split_half_rank_r': round(score_r, 3), 'reliability_ranks': round(_sb(score_r), 3),
            'half_nash': [np.round(nash(h)[0], 3).tolist() for h in (h1, h2)]}
    names = list(rs)
    for x in range(len(names)):
        for y in range(x + 1, len(names)):
            a, b = out['pilots'][names[x]], out['pilots'][names[y]]
            ma, mb = np.asarray(a['matrix']), np.asarray(b['matrix'])
            cell_r = float(np.corrcoef(_cells(ma), _cells(mb))[0, 1])
            rank_r = _spearman(a['field_score'], b['field_score'])
            ceil_c = math.sqrt(max(0.0, a['reliability_cells']) * max(0.0, b['reliability_cells']))
            ceil_r = math.sqrt(max(0.0, a['reliability_ranks']) * max(0.0, b['reliability_ranks']))
            # same comparison made half against half (seeds 0-9 of one pilot vs 10-19 of the other)
            cross_half = np.mean([np.corrcoef(_cells(halves[names[x]][i]), _cells(halves[names[y]][1 - i]))[0, 1]
                                  for i in (0, 1)])
            same_half = np.mean([out['pilots'][n]['split_half_cell_r'] for n in (names[x], names[y])])
            flips = int(np.sum((_cells(ma) - .5) * (_cells(mb) - .5) < 0))
            (cla, iu), (clb, _) = clusters(rs[names[x]]), clusters(rs[names[y]])
            test = paired_test(cla, clb, iu, len(a['labels']))
            out['pairs'].append({'a': names[x], 'b': names[y], **test, 'cell_r': round(cell_r, 3),
                                 'cell_ceiling': round(ceil_c, 3),
                                 'cell_ratio': round(cell_r / ceil_c, 3) if ceil_c else None,
                                 'rank_r': round(rank_r, 3), 'rank_ceiling': round(ceil_r, 3),
                                 'half_vs_half_other_pilot': round(float(cross_half), 3),
                                 'half_vs_half_same_pilot': round(float(same_half), 3),
                                 'mean_abs_matchup_diff': round(float(np.mean(np.abs(_cells(ma) - _cells(mb)))), 4),
                                 'favourite_flips': flips, 'cells': len(_cells(ma))})
    return out


def show(t, b, rr):
    print('TUNING')
    for x in t:
        print(f"  {x['run']} {x['start'][11:16]}-{x['end'][11:16]}: {x['candidates']} candidates, {x['accepted']} accepted, "
              f"{x['games']} games; by source {x['by_source']}; candidates vs champion pooled "
              f"{x['pooled_candidate_rate_vs_champion']:.1%}; champions vs start {x['champions_vs_start']}")
    if b:
        print(f"\nHELD-OUT BENCHMARK: {b['games_scheduled']} games scheduled, statuses {b['statuses']}, errors {b['errors']}, "
              f"wall {b['wall_seconds'] / 60:.1f} min, aliases {b['aliases']}")
        print('| Pilot | Opponent | Wins / games | Win rate | 95% interval | Unresolved | s/game |')
        print('|---|---|---|---|---|---|---|')
        for m in b['matchups']:
            lo, hi = m['ci95']
            print(f"| {m['pilot']} | {m['opponent']} | {m['wins']} / {m['games']} | {m['win_rate']:.1%} | "
                  f"{lo:.1%}–{hi:.1%} | {m['unresolved']} | {m['seconds_per_game']} |")
        for q in b['paired']:
            lo, hi = q['ci95']
            print(f"  same deals vs {q['opponent']}: {q['a']} minus {q['b']} = {q['difference']:+.1%} "
                  f"[{lo:+.1%}, {hi:+.1%}] over {q['deals']} deals ({q['a_won_b_lost']} vs {q['b_won_a_lost']} split)")
        print('Elo-style (Bradley-Terry, heuristic = 0):',
              ', '.join(f'{k} {v:+.0f}' for k, v in sorted(b['elo_vs_heuristic'].items(), key=lambda kv: -kv[1])))
    if rr:
        print('\nROUND ROBINS')
        for name, p in rr['pilots'].items():
            print(f"  {name}: {p['completed']}/{p['scheduled']} completed, {p['errors']} errors, first player won "
                  f"{p['starting_player_win_rate']:.1%}, {p['mean_turns']} turns, {p['seconds_per_game']} s/game; "
                  f"matchup SD {p['matchup_sd_observed']:.3f} observed / {p['matchup_sd_true']:.3f} after noise; "
                  f"split-half r cells {p['split_half_cell_r']} (rel {p['reliability_cells']}), ranks "
                  f"{p['split_half_rank_r']} (rel {p['reliability_ranks']}); Nash exploitability {p['nash_exploitability']}")
        labels = next(iter(rr['pilots'].values()))['labels']
        print('| Deck | ' + ' | '.join(rr['pilots']) + ' |')
        print('|---|' + '---|' * len(rr['pilots']))
        for k, lab in enumerate(labels):
            cells = []
            for p in rr['pilots'].values():
                lo, hi = p['score_95'][k]
                rank = int(len(labels) - _ranks(np.asarray(p['field_score']))[k])
                cells.append(f"{p['field_score'][k]:.0%} (#{rank}; {lo:.0%}–{hi:.0%}; Nash {p['nash_mix'][k]:.0%})")
            print(f'| {lab} | ' + ' | '.join(cells) + ' |')
        for q in rr['pairs']:
            print(f"  {q['a']} vs {q['b']}: paired permutation p (matchups) {q['p_matchups']}, p (field scores) "
                  f"{q['p_field_scores']}; pilot moves a matchup by {q['true_diff_sd']:.1%} beyond noise "
                  f"(raw RMS {q['observed_diff_rms']:.1%})")
            print(f"    matchup r {q['cell_r']} (ceiling {q['cell_ceiling']}, ratio {q['cell_ratio']}); "
                  f"half-vs-half other pilot {q['half_vs_half_other_pilot']} vs same pilot {q['half_vs_half_same_pilot']}; "
                  f"rank r {q['rank_r']} (ceiling {q['rank_ceiling']}); mean |diff| {q['mean_abs_matchup_diff']:.1%}; "
                  f"{q['favourite_flips']}/{q['cells']} favourites flip")


def main():
    t, b, rr = tuning(), bench(), roundrobins()
    show(t, b, rr)
    (R / 'report-numbers.json').write_text(json.dumps({'tuning': t, 'bench': b, 'roundrobins': rr}, indent=1))
    print(f"\nwrote {R / 'report-numbers.json'}")


if __name__ == '__main__':
    main()
