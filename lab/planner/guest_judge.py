"""How often a player's turns fall short of what v4 would have done, by v4's own judgment.

Replays games recorded by `planner.guest_match --traces`. For every turn of either player,
v4 searches from the position at the start of that turn exactly as it does in play: it
re-deals the cards it cannot see, checks for a winning line first, then beam-searches the
turn. Its board score then judges two positions, each taken right after the turn ends:
the one the player actually reached, and the one v4's best line reaches on the real cards.
The gap, as a chance of winning, is the turn's shortfall. Positive means v4 believes a
better turn was available. v4 is the judge, so this measures distance from v4's taste, not
from perfect play.

v4's own turns, judged by a fresh v4 search with a different seed, show how large a gap
search randomness alone produces: the noise floor.

Evaluation only: nothing here trains or selects anything.

  python3 -B -m planner.guest_judge --run planner/runs/guest-grok-judge --workers 8
"""
import argparse
import json
import math
import statistics
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from planner import ROOT
from experiment_core import acting_seat
from planner.evaluation import WIN_VALUE
from planner.guest_match import HOME, Table, _ObsCache
from planner.match import engine_and_cards
from planner.pilot import _norm, signature
from planner.pilot3 import ValuePlannerPilot

V4 = HOME['v4']['model']


def chance(v):
    if v >= WIN_VALUE:
        return 1.0
    if v <= -WIN_VALUE:
        return 0.0
    return 1 / (1 + math.exp(-v))


def label(E, s, action, seat):
    return Table.label(SimpleNamespace(engine=_ObsCache(E), state=s), action, seat)


def replay(E, t):
    s = E.new_game(t['decks'], t['seed'], t['start'], t['mulligans'])
    states = [s]
    for seat, index in t['moves']:
        if acting_seat(s) != seat:
            raise RuntimeError('replay out of step: wrong player to act')
        s = E.step(s, E.legal_actions(s)[index], check_legal=True)
        states.append(s)
    if E.replay_digest(s) != t['replay_sha256']:
        raise RuntimeError('replay does not reproduce the recorded game')
    return states


def turns(states, moves):
    """(seat, start index, end index) per turn: the first state in which the active player acts,
    and the first state after it in which that player's turn is over (or the game is)."""
    out, i, n = [], 0, len(moves)
    while i < n:
        s = states[i]
        me = s.active
        if s.winner is None and acting_seat(s) == me:
            j = i + 1
            while j < len(states) and states[j].winner is None and states[j].active == me:
                j += 1
            if j < len(states):
                out.append((me, i, j))
            i = j
        else:
            i += 1
    return out


def best_line(p, s, me):
    """FixedPlannerPilot.search, keeping the value of the line it picks."""
    E = p.engine
    root = p._settle_opponent(p.determinize(s, me), me)
    if root.winner is None and root.active == me and p.lethal:
        line = p._win_line(root, me)
        if line:
            return WIN_VALUE, line
    frontier, best_value, best_plan, seen = [(root, [])], -math.inf, [], set()
    for _ in range(p.depth):
        nxt = []
        for st, path in frontier:
            before = signature(st, me)
            for a in E.legal_actions(st):
                child = E.step(st, a, check_legal=False)
                plan = path + [(a, before)]
                if child.winner is None and child.active == me:
                    child = p._settle_opponent(child, me)
                if child.winner is not None or child.active != me:
                    value = p._value(child, me)
                    if value > best_value:
                        best_value, best_plan = value, plan
                    continue
                if p.dedupe:
                    k = p._key(child, me)
                    if k in seen:
                        continue
                    seen.add(k)
                nxt.append((p._score(child, me), child, plan))
        nxt.sort(key=lambda t: -t[0])
        frontier = [(c, pl) for _, c, pl in nxt[:p.width]]
        if not frontier:
            break
    return best_value, best_plan


def follow(p, s, plan, me):
    """Play v4's line on the real cards. Returns (value, labels), or (None, labels) when the
    line stops matching, which happens when it depended on a card drawn mid-turn."""
    E, st, labels = p.engine, s, []
    for a, _ in plan:
        if st.winner is not None or st.active != me:
            break
        st = p._settle_opponent(st, me)
        legal = E.legal_actions(st)
        key = _norm(a)
        match = next((b for b in legal if _norm(b) == key), None)
        if match is None:
            return None, labels
        labels.append(label(E, st, match, me))
        st = E.step(st, match, check_legal=False)
        if st.winner is None and st.active == me:
            st = p._settle_opponent(st, me)
    if st.winner is None and st.active == me:
        return None, labels
    return p._value(st, me), labels


def judge_game(job):
    from planner import fastsim
    fastsim.enable()
    E, _ = engine_and_cards()
    t, row = job
    states = replay(E, t)
    out = []
    for me, i, j in turns(states, t['moves']):
        who = 'guest' if me == t['guest_seat'] else 'v4'
        p = ValuePlannerPilot(E, t['decks'][me], 7_000_003 * (t['seed'] % 100_003) + 101 * states[i].turn + me,
                              model=V4)
        best, plan = best_line(p, states[i], me)
        actual = p._value(states[j], me)
        on_cards, line = follow(p, states[i], plan, me)
        moved = [label(E, states[k], E.legal_actions(states[k])[t['moves'][k][1]], me)
                 for k in range(i, j) if t['moves'][k][0] == me]
        v_best = on_cards if on_cards is not None else best
        out.append({'game': row['game'], 'turn': states[i].turn, 'seat': me, 'who': who,
                    'p_actual': round(chance(actual), 4), 'p_best': round(chance(v_best), 4),
                    'shortfall': round(chance(v_best) - chance(actual), 4),
                    'missed_win': best >= WIN_VALUE and states[j].winner != me,
                    'won_this_turn': states[j].winner == me, 'line_followed_on_real_cards': on_cards is not None,
                    'moves': moved, 'v4_line': line})
    return out


def summarize(rows):
    def block(rs):
        gaps = [r['shortfall'] for r in rs]
        if not gaps:
            return None
        return {'turns': len(rs), 'mean_points': round(100 * statistics.mean(gaps), 2),
                'median_points': round(100 * statistics.median(gaps), 2),
                'share_over_2_points': round(sum(g > .02 for g in gaps) / len(gaps), 3),
                'share_over_5_points': round(sum(g > .05 for g in gaps) / len(gaps), 3),
                'share_over_10_points': round(sum(g > .10 for g in gaps) / len(gaps), 3),
                'share_at_least_as_good': round(sum(g <= 0.005 for g in gaps) / len(gaps), 3),
                'missed_wins': sum(r['missed_win'] for r in rs),
                'line_followed_on_real_cards': round(sum(r['line_followed_on_real_cards'] for r in rs) / len(rs), 3)}
    games = sorted({r['game'] for r in rows})
    per_game = {g: sum(r['shortfall'] > .05 for r in rows if r['game'] == g and r['who'] == 'guest') for g in games}
    return {'games': len(games), 'guest': block([r for r in rows if r['who'] == 'guest']),
            'v4_noise_floor': block([r for r in rows if r['who'] == 'v4']),
            'guest_turns_over_5_points_per_game': per_game}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--run', required=True, help='a guest_match output folder made with --traces')
    ap.add_argument('--all-games', action='store_true', help='include games with disagreements')
    ap.add_argument('--workers', type=int, default=8)
    a = ap.parse_args()
    run = Path(a.run)
    rows = {r['game']: r for r in map(json.loads, (run / 'games.jsonl').open())}
    traces = [json.loads(line) for line in (run / 'traces.jsonl').open()]
    jobs = [(t, rows[t['game']]) for t in traces if rows[t['game']]['status'] == 'completed'
            and (a.all_games or not rows[t['game']].get('disagreements'))]
    print(f'judging {len(jobs)} finished games' + ('' if a.all_games else ' with no disagreements'), flush=True)
    judged = []
    with ProcessPoolExecutor(a.workers) as pool:
        for n, out in enumerate(pool.map(judge_game, jobs), 1):
            judged.extend(out)
            if n % 10 == 0:
                print(f'{n}/{len(jobs)} games', flush=True)
    with open(run / 'judge.jsonl', 'w') as f:
        for r in judged:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    summary = summarize(judged) | {'judge': 'v4 search (width 8, depth 12, win check) and v4 board score',
                                   'model': V4, 'clean_games_only': not a.all_games}
    (run / 'judge-summary.json').write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != 'guest_turns_over_5_points_per_game'}, indent=1))


if __name__ == '__main__':
    main()
