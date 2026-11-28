"""Check the Rust engine's legal moves against ours, at every decision of recorded games.

Stage 1 of validating the Rust engine (AGENTS.md, "Rust engine, engine only"). Recorded
games (`planner.guest_match --traces`) are replayed in this project's engine. For every
decision of BOTH players, the referee message that player would receive is sent to the
engine-only build's stub adapter with LORCANA_SELF_CHECK=1. The adapter rebuilds the
position in the Rust engine, generates its own legal moves, and logs every difference from
our list: a move we offer that it lacks (side "referee"), or one it has that we lack
(side "engine"). The stub always answers with the first id, and its answers are ignored:
the recorded game is replayed exactly as it was played.

Hidden cards (the other hand, deck order, face-down cards) are guessed by the adapter from
the decklists, exactly as in a match. A difference caused only by a guessed hidden card is
possible but rare, so a difference is a lead for a rules check, never proof on its own.

  python3 -B -m planner.engine_check --runs planner/runs/guest-grok2-v4-20261117 \\
      --bin ~/Downloads/grok-engine/target/release/lorcana-guest --workers 8 --out planner/runs/engine-check-1
"""
import argparse
import json
import os
import subprocess
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from planner import ROOT
from experiment_core import acting_seat

PROTOCOL = 'lorcana-guest/1'


def messages_for(t):
    """All messages one player would have received in a recorded game, for each seat."""
    from planner import fastsim
    fastsim.enable()
    from planner.match import engine_and_cards
    from planner.guest_judge import replay
    from planner.guest_match import action_list, card_definition, deck_list, public_move, state_view
    E, _ = engine_and_cards()
    states = replay(E, t)
    decks = t['decks']
    cards = {E.cards[c]['label']: card_definition(E, c) for c in sorted(set(decks[0]) | set(decks[1]))}
    out = {}
    for seat in (0, 1):
        gid = f"{t['game']}-s{seat}"
        opening = E.new_game(decks, t['seed'], t['start'])
        msgs = [{'type': 'game_start', 'game': gid, 'you': seat, 'first_player': t['start'],
                 'decks': [deck_list(E, d) for d in decks], 'cards': cards},
                {'type': 'mulligan', 'game': gid, 'you': seat, 'first_player': t['start'],
                 'hand': [E.cards[str(c)]['label'] for c in opening.players[seat].hand]}]
        moves, decision = [], 0
        for i, (mover, index) in enumerate(t['moves']):
            s = states[i]
            if acting_seat(s) == seat:
                decision += 1
                msgs.append({'type': 'decide', 'game': gid, 'decision': decision, 'you': seat, 'turn': s.turn,
                             'prompt': '', 'moves': moves,
                             'state': state_view(E, s, seat, t['start']),
                             'actions': action_list(E, s, E.legal_actions(s), seat)})
                moves = []
            moves.append(public_move(E, s, states[i + 1], E.legal_actions(s)[index], mover, seat, i + 1))
        msgs.append({'type': 'game_over', 'game': gid, 'you': seat, 'status': 'completed', 'winner': states[-1].winner,
                     'turns': states[-1].turn, 'moves': moves, 'state': state_view(E, states[-1], seat, t['start'])})
        out[seat] = msgs
    return t['game'], out


def check_game(job):
    """Run one game's two message streams through the stub with self-check; return its findings."""
    t, binary = job
    game, streams = messages_for(t)
    found, decisions = [], 0

    def describe(msg, side):
        """Name the cards and our move's label behind a difference, from the message that showed it."""
        if msg is None or not isinstance(side, dict):
            return {}
        board = {b['uid']: b for p in msg['state']['players'] for b in p['board']}
        src, tgt = board.get(side.get('source')), board.get(side.get('target'))
        out = {'turn': msg['turn'], 'source_card': src['card'] if src else None,
               'target_card': tgt['card'] if tgt else None}
        same = [a['label'] for a in msg['actions'] if a['kind'] == side.get('kind')
                and (side.get('source') in (None, -1) or a.get('source') == side.get('source'))
                and (side.get('target') in (None, -1) or a.get('target') == side.get('target'))]
        if same:
            out['referee_label'] = same[0]
        return out
    env = dict(os.environ, LORCANA_SELF_CHECK='1')
    for seat, msgs in streams.items():
        decisions += sum(m['type'] == 'decide' for m in msgs)
        hello = {'type': 'hello', 'protocol': PROTOCOL, 'referee': 'lorcana-lab', 'decision_timeout_seconds': 30}
        lines = ''.join(json.dumps(m, ensure_ascii=True, separators=(',', ':')) + '\n'
                        for m in [hello] + msgs + [{'type': 'bye'}])
        proc = subprocess.run([binary], input=lines, capture_output=True, text=True, env=env, timeout=600)
        replies = [l for l in proc.stdout.splitlines() if l.strip()]
        if proc.returncode != 0 or len(replies) != len(msgs) + 2:
            found.append({'game': game, 'seat': seat, 'side': 'crash', 'kind': f'exit {proc.returncode}',
                          'card': '', 'detail': proc.stderr[-300:]})
            continue
        by_decision = {m['decision']: m for m in msgs if m['type'] == 'decide'}
        for line in proc.stderr.splitlines():
            if line.startswith('{'):
                d = json.loads(line)
                if d.get('type') == 'self_check':
                    side = d.get('referee') if d.get('side') == 'referee' else d.get('engine')
                    named = describe(by_decision.get(d.get('decision')), side)
                    found.append({'game': game, 'seat': seat, 'decision': d.get('decision'), 'side': d.get('side'),
                                  'kind': d.get('kind'), 'card': d.get('card') or named.get('source_card') or '',
                                  **named, 'detail': {k: d[k] for k in ('engine', 'referee') if k in d}})
    return game, decisions, found


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--runs', required=True, help='comma list of guest_match folders made with --traces')
    ap.add_argument('--bin', required=True, help='the engine-only build of the guest adapter')
    ap.add_argument('--max-games', type=int, default=None)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    traces = []
    for run in a.runs.split(','):
        rows = {r['game']: r for r in map(json.loads, (Path(run) / 'games.jsonl').open())}
        for t in map(json.loads, (Path(run) / 'traces.jsonl').open()):
            if rows[t['game']]['status'] == 'completed':
                traces.append(t | {'game': f"{Path(run).name}/{t['game']}"})
    traces = traces[:a.max_games]
    binary = str(Path(a.bin).expanduser().resolve())
    t0, decisions, games_with, findings = time.time(), 0, 0, []
    print(f'checking {len(traces)} games, both seats', flush=True)
    with ProcessPoolExecutor(a.workers) as pool, open(out / 'findings.jsonl', 'w') as f:
        for n, (game, d, found) in enumerate(pool.map(check_game, [(t, binary) for t in traces]), 1):
            decisions += d
            games_with += bool(found)
            findings += found
            for x in found:
                f.write(json.dumps(x, ensure_ascii=False) + '\n')
            if n % 50 == 0:
                print(f'{n}/{len(traces)} games, {decisions} decisions, {len(findings)} differences, '
                      f'{(time.time() - t0) / 60:.1f} min', flush=True)
    by = Counter((x['side'], x['kind'], x['card']) for x in findings)
    decided = Counter((x['game'], x['seat'], x.get('decision')) for x in findings if x['side'] in ('engine', 'referee'))
    summary = {'games': len(traces), 'decisions': decisions, 'differences': len(findings),
               'decisions_with_a_difference': len(decided), 'games_with_a_difference': games_with,
               'crashes': sum(x['side'] == 'crash' for x in findings),
               'by_side_kind': {f'{s}/{k}': n for (s, k), n in Counter((x['side'], x['kind']) for x in findings).most_common()},
               'top_cards': [[s, k, c, n] for (s, k, c), n in by.most_common(40)],
               'binary': binary, 'minutes': round((time.time() - t0) / 60, 1)}
    (out / 'summary.json').write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    print(json.dumps({k: v for k, v in summary.items() if k != 'top_cards'}, indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main()
