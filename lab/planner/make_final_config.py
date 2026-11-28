"""Write the held-out benchmark config.

The final tuning run's champion is `planner_tuned`, chosen by the tuner alone (no
held-out result picks or changes any pilot). Earlier champions are included only to
show, on held-out decks, what each tuning stage did relative to the default weights.

An earlier run whose champion is identical to the final one (the final run accepted
nothing) is recorded as an alias of `planner_tuned` instead of a separate pilot:
bench seeds depend only on the deck pairing, so a duplicate matchup would replay the
same games, and a pilot against itself measures nothing.

  python3 -B -m planner.make_final_config --final planner/runs/tune-20261116-c \
      --earlier planner_run1=planner/runs/tune-20261116 planner_run2=planner/runs/tune-20261116-b \
      --learned planner_learned=planner/runs/learned-weights-final.json \
                planner_learned_0222=planner/runs/learned-weights-0222.json \
      --learned-staged planner_learned_staged=planner/runs/learned-weights-final.json \
      --out planner/runs/final-matchups.json
"""
import argparse
import json
from pathlib import Path

from planner import ROOT
from planner.evaluation import Weights

LEGACY = str(ROOT / 'output/experiments/second-window-20261115/run-r2/neural_control/checkpoint.json')


def staged_from_report(report):
    """Early/late weights from a planner.learn report, built the way the hybrid tuner's
    staged refit builds them: raw logistic coefficients for turns <= 8 and > 8."""
    return {'early': report['early_turns_le_8']['coefficients'],
            'late': report['late_turns_gt_8']['coefficients'], 't0': 4.0, 't1': 12.0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--final', required=True, help='final tuning run folder; its champion is planner_tuned')
    ap.add_argument('--earlier', nargs='*', default=[], help='name=folder of earlier tuning runs')
    ap.add_argument('--learned', nargs='+', required=True,
                    help='name=planner.learn report (flat weights); the first is compared with planner_tuned')
    ap.add_argument('--learned-staged', nargs='*', default=[],
                    help='name=planner.learn report; its early/late fits, each compared with planner_tuned')
    ap.add_argument('--reply', default='yes')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    champion = lambda folder: json.loads((Path(folder) / 'champion.json').read_text())
    tuned = champion(a.final)
    pilots = {'planner_default': {'kind': 'planner', 'weights': Weights().as_dict()}}
    aliases, distinct_earlier, matchups = {}, [], []
    for item in a.earlier:
        name, folder = item.split('=', 1)
        w = champion(folder)
        if w == tuned:
            aliases[name] = 'planner_tuned'
            continue
        pilots[name] = {'kind': 'planner', 'weights': w}
        distinct_earlier.append(name)
        matchups.append([name, 'planner_default'])
    pilots |= {
        'planner_tuned': {'kind': 'planner', 'weights': tuned},
        'heuristic': {'kind': 'heuristic'},
        'quest_first': {'kind': 'quest_first'},
        'legacy_net': {'kind': 'legacy_net', 'snapshot': LEGACY},
    }
    matchups += [['planner_tuned', 'planner_default']]
    if distinct_earlier:
        matchups.append(['planner_tuned', distinct_earlier[-1]])
    learned = [item.split('=', 1) for item in a.learned]
    for name, path in learned:
        pilots[name] = {'kind': 'planner', 'weights': json.loads(Path(path).read_text())['planner_weights']}
        matchups.append([name, 'planner_default'])
    matchups.append(['planner_tuned', learned[0][0]])
    for item in a.learned_staged:
        name, path = item.split('=', 1)
        pilots[name] = {'kind': 'planner', 'weights': staged_from_report(json.loads(Path(path).read_text()))}
        matchups.append(['planner_tuned', name])
    matchups += [['planner_default', 'heuristic'], ['planner_tuned', 'heuristic'],
                 ['planner_tuned', 'quest_first'], ['planner_tuned', 'legacy_net'],
                 ['heuristic', 'legacy_net']]
    if a.reply == 'yes':
        pilots['reply_tuned'] = {'kind': 'reply_planner', 'weights': tuned}
        matchups.append(['reply_tuned', 'planner_tuned'])
    seen = set()
    for x, y in matchups:
        key = (json.dumps(pilots[x], sort_keys=True), json.dumps(pilots[y], sort_keys=True))
        assert key[0] != key[1], f'{x} and {y} are the same pilot'
        assert key not in seen, f'duplicate matchup {x} vs {y}'
        seen.add(key)
    Path(a.out).write_text(json.dumps({'pilots': pilots, 'matchups': matchups, 'aliases': aliases}, indent=1))
    print(f'{len(pilots)} pilots, {len(matchups)} matchups written to {a.out}')
    for name, target in aliases.items():
        print(f'  {name} has the same weights as {target}; benchmarked under that name')
    for x, y in matchups:
        print(f'  {x} vs {y}')


if __name__ == '__main__':
    main()
