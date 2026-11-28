"""Count obvious mistakes a pilot makes, so progress shows up as fewer blunders,
not only as a head-to-head win rate.

For every turn the measured pilot takes (omniscient check, true game state):
  missed_win   a line that reaches 20 lore this turn existed (wide lore-first search)
               and the pilot did not win that turn
  ink_skip     the pilot could add a card to its inkwell, held 3+ cards, had under
               7 ink, and did not ink
  free_kill    one of its ready characters could challenge an exerted opposing
               character, banish it and survive, and the pilot made no challenge
               that turn (not always wrong, but a strong human rarely passes it up)

  python3 -B -m planner.blunders --a tuned --b tuned --games 40 --workers 10

Decks come from the tuning bank only; seeds are offset from every other run.
"""
import argparse
import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from planner import ROOT
from experiment_core import acting_seat
from planner.evaluation import WIN_VALUE
from planner.watch import run, spec_for

SEED_BASE = 97_000_000
MAIN = {'ink', 'play', 'shift', 'sing', 'begin_singing', 'quest', 'challenge', 'boost', 'move', 'activate', 'end'}


def _settle(E, st, me):
    """Opponent choices during my turn: take the first (rare; keeps the check cheap)."""
    guard = 0
    while st.winner is None and st.active == me and acting_seat(st) != me and guard < 30:
        st = E.step(st, E.legal_actions(st)[0], check_legal=False)
        guard += 1
    return st


def lethal_available(E, s, me, width=48, depth=18):
    """Wide beam on 'lore gained this turn', with the true state. True if a win is reachable."""
    def score(st):
        if st.winner is not None:
            return WIN_VALUE if st.winner == me else -WIN_VALUE
        p = st.players[me]
        ready_lore = sum(E.stat(b, 'lore', st) for b in p.board
                         if E.cards[b.card]['type'] == 'Character' and b.ready and not b.no_quest)
        return 10 * p.lore + ready_lore + 0.01 * len(p.hand)
    frontier = [s]
    seen = set()
    for _ in range(depth):
        nxt = []
        for st in frontier:
            for a in E.legal_actions(st):
                if a['kind'] == 'end':
                    continue
                try:
                    child = E.step(st, a, check_legal=False)
                except Exception:
                    continue
                if child.winner is None and child.active == me:
                    child = _settle(E, child, me)
                if child.winner == me:
                    return True
                if child.winner is not None or child.active != me:
                    continue
                key = (child.players[me].lore, len(child.players[me].hand), len(child.players[me].inkwell),
                       child.players[me].ready_ink,
                       tuple((b.uid, b.ready, b.damage, E.stat(b, 'lore', child)) for b in child.players[me].board),
                       tuple((b.uid, b.ready, b.damage) for b in child.players[1 - me].board),
                       bool(child.pending or child.bag or child.selection or child.singing))
                if key in seen:
                    continue
                seen.add(key)
                nxt.append((score(child), child))
        if not nxt:
            break
        nxt.sort(key=lambda t: -t[0])
        frontier = [c for _, c in nxt[:width]]
    return False


def free_kills(E, s, me):
    """(attacker uid, target uid) pairs where a challenge banishes the target and the attacker survives."""
    out = []
    for a in E.legal_actions(s):
        if a['kind'] != 'challenge':
            continue
        try:
            child = E.step(s, a, check_legal=False)
            guard = 0
            while child.winner is None and acting_seat(child) == me and child.active == me and guard < 10 \
                    and not any(x['kind'] in MAIN for x in E.legal_actions(child)):
                child = E.step(child, E.legal_actions(child)[0], check_legal=False)
                guard += 1
            child = _settle(E, child, me)
        except Exception:
            continue
        mine = {b.uid for b in child.players[me].board}
        theirs = {b.uid for b in child.players[1 - me].board}
        if a['source'] in mine and a['target'] not in theirs:
            out.append((a['source'], a['target']))
    return out


def analyse(job):
    spec_a, spec_b, deck_a, deck_b, seed, start, subject = job
    E, runner, result = run(spec_a, spec_b, deck_a, deck_b, seed, start)
    s = E.new_game([list(deck_a), list(deck_b)], seed, start)
    turns = []
    cur = None
    for rec in runner._actions:
        if s.active == subject and acting_seat(s) == subject and (cur is None or cur['turn'] != s.turn) \
                and any(a['kind'] in MAIN for a in E.legal_actions(s)):
            if cur is not None:
                turns.append(cur)
            p = s.players[subject]
            legal = E.legal_actions(s)
            cur = {'turn': s.turn, 'won': False, 'inked': False, 'challenged': False,
                   'could_ink': any(a['kind'] == 'ink' for a in legal) and len(p.hand) >= 3 and len(p.inkwell) < 7,
                   'lethal': lethal_available(E, s, subject),
                   'free_kills': len(free_kills(E, s, subject)), 'ink': len(p.inkwell), 'hand': len(p.hand)}
        actions = E.legal_actions(s)
        a = actions[rec['index']]
        if cur is not None and s.active == subject and rec['seat'] == subject:
            if a['kind'] == 'ink':
                cur['inked'] = True
            if a['kind'] == 'challenge':
                cur['challenged'] = True
        s = E.step(s, a, check_legal=True)
        if cur is not None and s.winner == subject and s.turn == cur['turn']:
            cur['won'] = True
    if cur is not None:
        turns.append(cur)
    return {'seed': seed, 'winner': result['winner'], 'subject': subject, 'status': result['status'], 'turns': turns}


def summarize(games):
    t = [x for g in games for x in g['turns']]
    lethal = [x for x in t if x['lethal']]
    ink = [x for x in t if x['could_ink']]
    fk = [x for x in t if x['free_kills']]
    out = {
        'games': len(games), 'turns': len(t),
        'subject_wins': sum(g['winner'] == g['subject'] for g in games),
        'win_available_turns': len(lethal), 'missed_win': sum(not x['won'] for x in lethal),
        'ink_possible_turns': len(ink), 'ink_skipped': sum(not x['inked'] for x in ink),
        'free_kill_turns': len(fk), 'free_kill_passed': sum(not x['challenged'] for x in fk),
    }
    by_ink = {}
    for x in ink:
        k = min(x['ink'], 7)
        a, b = by_ink.get(k, (0, 0))
        by_ink[k] = (a + (not x['inked']), b + 1)
    out['ink_skip_by_ink'] = {k: f'{a}/{b}' for k, (a, b) in sorted(by_ink.items())}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--a', default='tuned', help='measured pilot (seat a)')
    ap.add_argument('--b', default='tuned', help='opponent')
    ap.add_argument('--games', type=int, default=40)
    ap.add_argument('--workers', type=int, default=10)
    ap.add_argument('--offset', type=int, default=0)
    ap.add_argument('--out')
    a = ap.parse_args()
    bank = json.loads((ROOT / 'planner/data/tune-decks-32.json').read_text())
    sa, sb = spec_for(a.a), spec_for(a.b)
    jobs = []
    for g in range(a.games):
        i, j = (2 * g) % 32, (2 * g + 7) % 32
        seed, start = SEED_BASE + a.offset + g, g % 2
        # The measured pilot alternates seats and decks.
        if g % 4 < 2:
            jobs.append((sa, sb, bank[i], bank[j], seed, start, 0))
        else:
            jobs.append((sb, sa, bank[j], bank[i], seed, start, 1))
    with ProcessPoolExecutor(a.workers) as ex:
        games = list(ex.map(analyse, jobs))
    summary = summarize(games)
    print(json.dumps(summary, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps({'summary': summary, 'games': games}, indent=1))


if __name__ == '__main__':
    main()
