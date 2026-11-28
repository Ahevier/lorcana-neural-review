"""Overnight gate and report for planner/night.py.

Gate (--candidate): should a newly trained board-score network replace the champion?
The rule is fixed in the night's protocol.json before launch:

  promote the candidate iff
    1. it beats the champion head to head, win rate above 50% over 960 games, and
    2. against the fixed planner (tuned weights, search fixes) it scores no more than
       3 points below the champion's score against the same opponent, on the same deals.

Every gate game uses the 16 practice decks (planner/data/dev-decks-16.json) with a fresh
seed block per round. Only the project's own planners play: no held-out deck, no
evaluator-only pilot and no evaluation yardstick enters the decision (AGENTS.md).

Files in the night folder:
  champion.json  {"name", "spec", "history": [...]}   (absent = the fixed planner)
  specs.json     named pilots for planner/selfplay.py --specs: champ, prev

Report (--report): run once after the last gate. Evaluation only, never feeds back:
every champion against the eval-only heuristic on the practice decks, then the final
champion on the 8 held-out decks against the tuned planner, the heuristic and the
learned-score bot on the play page.

  python3 -B -m planner.league --night planner/runs/night-20261117 --candidate v2 --model .../v2/model.npz --round 1
  python3 -B -m planner.league --night planner/runs/night-20261117 --report
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from planner import ROOT

DEV_DECKS = ROOT / 'planner/data/dev-decks-16.json'
EVAL_DECKS = ROOT / 'planner/data/eval-decks-8.json'
TUNED = ROOT / 'planner/runs/tune-20261116-c/champion.json'
PAGE_MODEL = 'planner/runs/valuenet-1/model.npz'
GATE_OFFSET = 8_600_000        # + 100,000 per round; anchors at +50,000 (8.0M and 8.5M were used on 11/16)
REPORT_OFFSET = 9_500_000
MARGIN = 0.03


def fixed_spec():
    return {'kind': 'planner2', 'weights': json.loads(TUNED.read_text())}


def value_spec(model):
    return {'kind': 'planner_value', 'model': str(model)}


def bench(folder, name, pilots, matchups, seeds, offset, decks, max_pairs=None):
    folder.mkdir(parents=True, exist_ok=True)
    cfg = folder / f'{name}-config.json'
    out = folder / f'{name}.json'
    cfg.write_text(json.dumps({'pilots': pilots, 'matchups': matchups}, indent=1))
    cmd = [sys.executable, '-B', '-m', 'planner.bench', '--config', str(cfg), '--out', str(out),
           '--decks', str(decks), '--seeds', str(seeds), '--seed-offset', str(offset)]
    if max_pairs:
        cmd += ['--max-pairs', str(max_pairs)]
    print('$', ' '.join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)
    return {(s['pilot'], s['opponent']): s for s in json.loads(out.read_text())['summary']}


def load_champion(night):
    path = night / 'champion.json'
    if path.exists():
        return json.loads(path.read_text())
    return {'name': 'fixed', 'spec': fixed_spec(), 'history': []}


def save(night, champ, prev):
    (night / 'champion.json').write_text(json.dumps(champ, indent=1))
    (night / 'specs.json').write_text(json.dumps({'champ': champ['spec'], 'prev': prev}, indent=1))


def gate(night, name, model, rnd, max_pairs=120):
    champ = load_champion(night)
    cand = value_spec(model)
    folder = night / f'gate-{rnd}'
    offset = GATE_OFFSET + 100_000 * rnd
    t0 = time.time()
    pilots = {name: cand, champ['name']: champ['spec'], 'fixed': fixed_spec()}
    h2h = bench(folder, 'head-to-head', pilots, [[name, champ['name']]], 2, offset, DEV_DECKS, max_pairs)
    h = h2h[(name, champ['name'])]
    result = {'round': rnd, 'candidate': name, 'model': str(model), 'champion': champ['name'],
              'head_to_head': {'wins': h['wins'], 'games': h['games'], 'win_rate': h['win_rate'],
                               'ci95': h['pairing_bootstrap_95']}}
    ok_h2h = h['win_rate'] > 0.5
    if champ['name'] == 'fixed':
        ok_anchor, anchors = True, None
    else:
        a = bench(folder, 'anchors', pilots, [[name, 'fixed'], [champ['name'], 'fixed']], 1, offset + 50_000,
                  DEV_DECKS, max_pairs)
        cand_fixed, champ_fixed = a[(name, 'fixed')]['win_rate'], a[(champ['name'], 'fixed')]['win_rate']
        anchors = {'candidate_vs_fixed': cand_fixed, 'champion_vs_fixed': champ_fixed,
                   'games_each': a[(name, 'fixed')]['games']}
        ok_anchor = cand_fixed >= champ_fixed - MARGIN
    promote = ok_h2h and ok_anchor
    result.update(anchors=anchors, rule={'head_to_head_above_half': ok_h2h, 'anchor_within_3_points': ok_anchor},
                  promoted=promote, seconds=round(time.time() - t0))
    history = champ.get('history', []) + [result]
    if promote:
        new = {'name': name, 'spec': cand, 'history': history}
        save(night, new, champ['spec'])
    else:
        old_prev = json.loads((night / 'specs.json').read_text())['prev'] if (night / 'specs.json').exists() else fixed_spec()
        champ['history'] = history
        save(night, champ, old_prev)
    (folder / 'decision.json').write_text(json.dumps(result, indent=1))
    print(json.dumps(result, indent=1), flush=True)


def report(night):
    champ = load_champion(night)
    names = ['fixed']
    pilots = {'fixed': fixed_spec(), 'heuristic': {'kind': 'heuristic'}, 'page_bot': value_spec(PAGE_MODEL),
              'tuned': {'kind': 'planner', 'weights': json.loads(TUNED.read_text())}}
    for h in champ.get('history', []):
        if h['promoted']:
            pilots[h['candidate']] = value_spec(h['model'])
            names.append(h['candidate'])
    folder = night / 'report'
    out = {'final_champion': champ['name'], 'champions_in_order': names[1:]}
    dev = bench(folder, 'practice-decks-vs-heuristic', pilots, [[n, 'heuristic'] for n in names], 2,
                REPORT_OFFSET, DEV_DECKS, 60)
    out['practice_decks_vs_heuristic'] = {n: dev[(n, 'heuristic')] for n in names}
    final = champ['name']
    vs = ['tuned', 'heuristic'] + (['page_bot'] if final != 'fixed' else [])
    held = bench(folder, 'held-out', pilots, [[final, o] for o in vs], 6, 0, EVAL_DECKS)
    out['held_out'] = {o: held[(final, o)] for o in vs}
    for part in ('practice_decks_vs_heuristic', 'held_out'):
        for s in out[part].values():
            s.pop('by_pilot_deck', None)
    (folder / 'summary.json').write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--night', required=True)
    ap.add_argument('--candidate')
    ap.add_argument('--model')
    ap.add_argument('--round', type=int, default=0)
    ap.add_argument('--report', action='store_true')
    ap.add_argument('--max-pairs', type=int, default=120, help='smoke tests only')
    a = ap.parse_args()
    night = Path(a.night)
    if a.report:
        report(night)
    else:
        gate(night, a.candidate, a.model, a.round, a.max_pairs)


if __name__ == '__main__':
    main()
