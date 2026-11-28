#!/usr/bin/env python3
"""A stand-in guest for planner/guest_match.py: it plays a random move from the list.

It uses nothing but the protocol (planner/GUEST_PROTOCOL.md) and Python's standard
library, which is exactly the position an outside program is in. It exists to test
the referee before a real guest arrives, and as a working example of the protocol.

  python3 -B -m planner.guest_match --guest "python3 -B planner/guest_random.py" --home random \\
      --max-pairs 2 --seeds 1 --out planner/runs/guest-smoke

Options for testing the referee: --mulligan puts back up to two random cards,
--disagree-rate attaches a made-up disagreement note to that share of answers,
--unsupported "Name A,Name B" claims not to know those cards.
"""
import argparse
import json
import random
import sys

PROTOCOL = 'lorcana-guest/1'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--mulligan', action='store_true')
    ap.add_argument('--disagree-rate', type=float, default=0.0)
    ap.add_argument('--unsupported', default='')
    a = ap.parse_args()
    rng = random.Random(a.seed)
    unknown_names = {n.strip() for n in a.unsupported.split(',') if n.strip()}
    for line in sys.stdin:
        if not line.strip():
            continue
        msg = json.loads(line)
        kind = msg.get('type')
        if kind == 'hello':
            reply = {'type': 'hello', 'protocol': PROTOCOL, 'name': 'random stand-in', 'version': '1'}
        elif kind == 'game_start':
            names = {card['name'] for deck in msg['decks'] for card in deck}
            unknown = sorted(names & unknown_names)
            reply = {'type': 'unsupported', 'unknown_cards': unknown} if unknown else {'type': 'ready'}
        elif kind == 'mulligan':
            count = rng.randint(0, 2) if a.mulligan else 0
            reply = {'type': 'mulligan', 'put_back': sorted(rng.sample(range(len(msg['hand'])), count))}
        elif kind == 'decide':
            reply = {'type': 'choose', 'decision': msg['decision'], 'action': rng.randrange(len(msg['actions']))}
            if a.disagree_rate and rng.random() < a.disagree_rate:
                reply['disagreement'] = {'wanted': 'a move this stand-in made up', 'reason': 'testing the log'}
        elif kind == 'game_over':
            reply = {'type': 'ok'}
        elif kind == 'bye':
            print(json.dumps({'type': 'bye'}), flush=True)
            return
        else:
            reply = {'type': 'error', 'message': f'unknown message type {kind!r}'}
        print(json.dumps(reply), flush=True)


if __name__ == '__main__':
    main()
