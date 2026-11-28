"""Watch one game turn by turn, with card names, to look for a pilot's mistakes.

Plays a game between two pilot specs (same specs as planner.match), then replays
the recorded actions from the start so every decision can be printed next to the
position it was made in. Omniscient view: both hands are shown.

  python3 -B -m planner.watch --a tuned --b heuristic --deck-a 0 --deck-b 1 --seed 7
  python3 -B -m planner.watch --a tuned --b tuned --deck-a 3 --deck-b 9 --seed 2 --out game.txt

Decks come from the tuning bank (planner/data/tune-decks-32.json) by default,
never from the held-out evaluation set.
"""
import argparse
import json
from pathlib import Path

from planner import ROOT
from experiment_core import GameRunner, acting_seat
from planner.match import engine_and_cards, make_pilot
from planner.pilot import TurnPlannerPilot

TUNED = ROOT / 'planner/runs/tune-20261116-c/champion.json'


def spec_for(name):
    if name == 'tuned':
        return {'kind': 'planner', 'weights': json.loads(TUNED.read_text())}
    if name == 'default':
        return {'kind': 'planner'}
    if name == 'reply':
        return {'kind': 'reply_planner', 'weights': json.loads(TUNED.read_text())}
    if name == 'fixed':
        return {'kind': 'planner2', 'weights': json.loads(TUNED.read_text())}
    if name == 'fixed_default':
        return {'kind': 'planner2'}
    if name == 'value':
        return {'kind': 'planner_value', 'model': str(ROOT / 'planner/runs/valuenet-1/model.npz')}
    if name in ('heuristic', 'quest_first', 'random'):
        return {'kind': name}
    return json.loads(name)


def card_name(E, cid):
    c = E.cards[str(cid)]
    return c['label']


def short(E, cid):
    c = E.cards[str(cid)]
    bits = [f"{c['label']} ({c['cost']}"]
    if c['type'] == 'Character':
        bits.append(f" {c['strength']}/{c['willpower']} L{c['lore']}")
    elif c['type'] != 'Action' or c['song']:
        bits.append(' ' + ('Song' if c['song'] else c['type']))
    else:
        bits.append(' Action')
    if not c['inkable']:
        bits.append(' uninkable')
    bits.append(')')
    return ''.join(bits)


def perm(E, s, b):
    c = E.cards[str(b.card)]
    if c['type'] == 'Character':
        st = E.stat(b, 'strength', s)
        wp = E.stat(b, 'willpower', s)
        lo = E.stat(b, 'lore', s)
        kws = [k for k in E.keywords(s, b)]
        status = 'ready' if b.ready else 'EXERTED'
        if not b.dry:
            status += ',drying'
        dmg = f' dmg{b.damage}' if b.damage else ''
        kw = (' [' + ','.join(kws) + ']') if kws else ''
        return f"#{b.uid} {c['label']} {st}/{wp}{dmg} L{lo} {status}{kw}"
    return f"#{b.uid} {c['label']} ({c['type']}{', exerted' if not b.ready else ''})"


def describe(E, s, a):
    p = s.players[s.active]
    k = a['kind']
    hand = s.players[acting_seat(s)].hand
    def uid_name(u):
        found = E.find(s, u)
        return f"#{u} {E.cards[str(found[1].card)]['label']}" if found and found[1] is not None else f'#{u}'
    if k in ('ink', 'play', 'shift', 'sing', 'begin_singing'):
        zone = p.discard if a.get('zone') == 'discard' else hand
        i = a.get('index')
        cname = short(E, zone[i]) if isinstance(i, int) and i < len(zone) else '?'
        extra = ''
        if k == 'sing':
            extra = ' sung by ' + uid_name(a['source'])
        if k == 'shift':
            extra = ' onto ' + uid_name(a['source'])
        return f'{k.upper()} {cname}{extra}'
    if k == 'quest':
        return f"QUEST {uid_name(a['source'])}"
    if k == 'challenge':
        return f"CHALLENGE {uid_name(a['target'])} with {uid_name(a['source'])}"
    if k == 'end':
        return 'END TURN'
    rest = {x: v for x, v in a.items() if x != 'kind'}
    for key in ('source', 'target'):
        if key in rest and isinstance(rest[key], int):
            rest[key] = uid_name(rest[key])
    if 'targets' in rest and isinstance(rest['targets'], list):
        rest['targets'] = [uid_name(t) if isinstance(t, int) else t for t in rest['targets']]
    return f'{k} {rest}'


def board_text(E, s):
    lines = []
    for seat in (0, 1):
        p = s.players[seat]
        lines.append(f'  P{seat}: lore {p.lore}  ink {len(p.inkwell)} (ready {p.ready_ink})  hand {len(p.hand)}  deck {len(p.deck)}  discard {len(p.discard)}')
        for b in p.board:
            lines.append('      ' + perm(E, s, b))
        lines.append('      hand: ' + '; '.join(short(E, c) for c in p.hand))
    return '\n'.join(lines)


def run(spec_a, spec_b, deck_a, deck_b, seed, start):
    E, cards = engine_and_cards()
    decks = [deck_a, deck_b]
    pilots = [make_pilot(spec, E, cards, decks[i], seed * 10 + i) for i, spec in enumerate((spec_a, spec_b))]
    runner = GameRunner(E, [list(deck_a), list(deck_b)], pilots, seed, starting_player=start,
                        max_actions=3000, max_turns=240, max_wall_seconds=1800, max_cpu_seconds=1800,
                        decision_wall_seconds=600)
    for p in pilots:
        if isinstance(p, TurnPlannerPilot):
            p.attach(runner)
    result = runner.run()
    return E, runner, result


def narrate(E, runner, deck_a, deck_b, seed, start, names):
    s = E.new_game([list(deck_a), list(deck_b)], seed, start)
    out = []
    last_turn = None
    for rec in runner._actions:
        if s.turn != last_turn and acting_seat(s) == s.active:
            out.append(f'\n=== Turn {s.turn}: P{s.active} ({names[s.active]}) to act ===')
            out.append(board_text(E, s))
            last_turn = s.turn
        actions = E.legal_actions(s)
        a = actions[rec['index']]
        seat = acting_seat(s)
        n = len(actions)
        line = f'  P{seat} -> {describe(E, s, a)}'
        if n > 1:
            line += f'   [{n} options]'
        before = (s.players[0].lore, s.players[1].lore)
        s = E.step(s, a, check_legal=True)
        after = (s.players[0].lore, s.players[1].lore)
        if after != before:
            line += f'   lore {before[0]}-{before[1]} -> {after[0]}-{after[1]}'
        out.append(line)
    out.append(f'\nWinner: P{s.winner} ({names[s.winner] if s.winner is not None else "none"}) on turn {s.turn}; '
               f'lore {s.players[0].lore}-{s.players[1].lore}')
    return '\n'.join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--a', default='tuned')
    ap.add_argument('--b', default='heuristic')
    ap.add_argument('--deck-a', type=int, default=0)
    ap.add_argument('--deck-b', type=int, default=1)
    ap.add_argument('--decks', default=str(ROOT / 'planner/data/tune-decks-32.json'))
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--start', type=int, default=0)
    ap.add_argument('--out')
    a = ap.parse_args()
    bank = json.loads(Path(a.decks).read_text())
    bank = [d['deck'] if isinstance(d, dict) else d for d in bank]
    deck_a, deck_b = bank[a.deck_a], bank[a.deck_b]
    E, runner, result = run(spec_for(a.a), spec_for(a.b), deck_a, deck_b, a.seed, a.start)
    text = narrate(E, runner, deck_a, deck_b, a.seed, a.start, [a.a, a.b])
    header = f'P0 = {a.a} on deck {a.deck_a}; P1 = {a.b} on deck {a.deck_b}; seed {a.seed}; P{a.start} starts\n'
    header += f"status {result['status']} winner {result['winner']} turns {result['turns']}\n"
    if a.out:
        Path(a.out).write_text(header + text)
        print(header)
    else:
        print(header + text)


if __name__ == '__main__':
    main()
