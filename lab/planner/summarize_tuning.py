"""Summarize a tuning run: totals, acceptances, and the champion against the starting weights.

  python3 -B -m planner.summarize_tuning planner/runs/tune-20261116-b
"""
import json
import sys
from collections import Counter
from pathlib import Path

from planner import ROOT  # noqa: F401
from planner.evaluation import FEATURES


def _columns(w):
    """[(column title, weights dict)] for a flat or an early/late staged weight set."""
    if 'early' in w:
        return [('early', w['early']), ('late', w['late'])]
    return [('flat', w)]


def main(folder):
    st = json.loads((Path(folder) / 'state.json').read_text())
    h = st['history']
    games = sum(e['games'] for e in h) + sum(e.get('vs_original', {}).get('games', 0) for e in h)
    acc = [e for e in h if e['decision'] == 'accept']
    print(f"{folder}: candidates {len(h)}, accepted {len(acc)}, games {games}, "
          f"{h[0]['time'] if h else '-'} to {h[-1]['time'] if h else '-'}")
    sources = Counter(e.get('source', 'perturb') for e in h)
    for s, c in sorted(sources.items()):
        a = sum(1 for e in acc if e.get('source', 'perturb') == s)
        print(f'  {s:13s} {c:4d} tried, {a:3d} accepted')
    print('acceptances (champion vs starting weights is informational only):')
    vo_w = vo_g = 0
    for e in acc:
        vo = e.get('vs_original', {})
        vo_w, vo_g = vo_w + vo.get('wins', 0), vo_g + vo.get('games', 0)
        rate = vo.get('wins', 0) / max(1, vo.get('games', 0))
        print(f"  #{e['n']:3d} {e['time']}  {e.get('source', 'perturb'):12s} beat champion {e['rate']:.1%} over "
              f"{e['games']}  vs start {vo.get('wins')}/{vo.get('games')} = {rate:.0%}")
    if vo_g:
        print(f'  all champions vs starting weights: {vo_w}/{vo_g} = {vo_w / vo_g:.1%}')
    print('weights: start -> champion')
    start, champ = _columns(st['original']), _columns(st['champion'])
    print(f"  {'':13s}" + ''.join(f'{"start " + t:>12s}' for t, _ in start) + ''.join(f'{"champ " + t:>12s}' for t, _ in champ))
    for k in FEATURES:
        print(f'  {k:13s}' + ''.join(f'{w[k]:12.3f}' for _, w in start) + ''.join(f'{w[k]:12.3f}' for _, w in champ))
    return st


if __name__ == '__main__':
    for folder in sys.argv[1:]:
        main(folder)
