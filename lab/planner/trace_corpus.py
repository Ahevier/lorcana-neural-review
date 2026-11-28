"""Record games that exercise the whole card pool, for the Rust lockstep check (engine-rs/PARITY.md).

The recorded guest games use a handful of decks and only reach about a third of the catalog. This
writes games in the format `planner.lockstep` reads (`traces.jsonl`: decks, mulligans, seed,
starting player and every move as (seat, index into the legal moves)) from:

  * random legal decks of one or two inks (`search.random_deck`), so every card turns up;
  * random mulligans;
  * pilots that mix the transparent baseline (`search.choose_action`) with uniformly random
    moves, so optional effects get declined, odd targets get chosen and turns end early.

Nothing here learns or selects anything: these games only test the engines.

  python3 -B -m planner.trace_corpus --games 3000 --workers 8 --out planner/runs/corpus-1
"""
import argparse
import json
import random
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HAND_KINDS = {'play', 'shift', 'sing', 'begin_singing'}
EPSILONS = [(0.0, 3), (0.1, 3), (0.35, 2), (1.0, 2)]      # chance of a random move, weight


def deck_for(E, rng):
    from search import random_deck
    colors = sorted({c for card in E.cards.values() for c in card['colors']})
    inks = rng.sample(colors, 2 if rng.random() < 0.85 else 1)
    return random_deck(E.cards, inks, rng), inks


def play_game(E, cards, gid, seed, max_turns, max_actions):
    from experiment_core import acting_seat, make_view, BaselinePilot
    rng = random.Random(seed)
    built = [deck_for(E, rng) for _ in range(2)]
    decks = [d for d, _ in built]
    mulligans = [sorted(rng.sample(range(7), rng.choice([0, 0, 1, 2, 3]))) for _ in range(2)]
    start = rng.randrange(2)
    eps = [rng.choices([e for e, _ in EPSILONS], [w for _, w in EPSILONS])[0] for _ in range(2)]
    pilots = [BaselinePilot(cards, None, seed * 2 + seat) for seat in range(2)]
    s = E.new_game(decks, seed, start, mulligans)
    moves, played = [], Counter()
    while s.winner is None and s.turn <= max_turns and len(moves) < max_actions:
        acts = E.legal_actions(s)
        seat = acting_seat(s)
        if len(acts) == 1:
            i = 0
        elif rng.random() < eps[seat]:
            i = rng.randrange(len(acts))
        else:
            i = pilots[seat].choose(make_view(E, s, seat, acts))
        a = acts[i]
        if a['kind'] in HAND_KINDS and isinstance(a.get('index'), int):
            hand = s.players[seat].hand
            if a['index'] < len(hand):
                played[E.cards[str(hand[a['index']])]['label']] += 1
        moves.append([seat, i])
        s = E.step(s, a, check_legal=False)
    return {'game': gid, 'seed': seed, 'start': start, 'decks': decks, 'mulligans': mulligans,
            'moves': moves, 'replay_sha256': E.replay_digest(s),
            'inks': [inks for _, inks in built], 'random_move_chance': eps,
            'turns': s.turn, 'winner': s.winner, 'played': dict(played)}


def run_shard(job):
    ids, base_seed, max_turns, max_actions = job
    from planner import fastsim
    fastsim.enable()
    from planner.match import engine_and_cards
    E, cards = engine_and_cards()
    out = []
    for n in ids:
        try:
            out.append(play_game(E, cards, f'c{n:05d}', base_seed + n, max_turns, max_actions))
        except Exception as e:                       # an engine failure is itself worth recording
            out.append({'game': f'c{n:05d}', 'seed': base_seed + n, 'error': repr(e)})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--games', type=int, default=3000)
    ap.add_argument('--first', type=int, default=0, help='number of the first game (seeds follow it)')
    ap.add_argument('--seed', type=int, default=770_000_000)
    ap.add_argument('--max-turns', type=int, default=60)
    ap.add_argument('--max-actions', type=int, default=3000)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    ids = list(range(a.first, a.first + a.games))
    chunks = [ids[i:i + 25] for i in range(0, len(ids), 25)]
    started = time.time()
    games, errors = [], []
    with ProcessPoolExecutor(a.workers) as pool, open(out / 'traces.jsonl', 'w') as f:
        for part in pool.map(run_shard, [(c, a.seed, a.max_turns, a.max_actions) for c in chunks]):
            for g in part:
                if 'error' in g:
                    errors.append(g)
                    continue
                games.append(g)
                f.write(json.dumps({k: v for k, v in g.items() if k != 'played'}) + '\n')
            f.flush()
    from planner.match import engine_and_cards
    E, _ = engine_and_cards()
    in_deck, played = Counter(), Counter()
    for g in games:
        for d in g['decks']:
            for c in set(d):
                in_deck[E.cards[E.canonical_card_id(c)]['label']] += 1
        played.update(g['played'])
    labels = sorted(card['label'] for card in E.cards.values())
    never_played = [l for l in labels if not played[l]]
    summary = {'games': len(games), 'errors': len(errors), 'seconds': round(time.time() - started, 1),
               'catalog': len(labels), 'cards_in_some_deck': sum(1 for l in labels if in_deck[l]),
               'cards_played': len(labels) - len(never_played),
               'played_times_min_median': [min(played[l] for l in labels),
                                           sorted(played[l] for l in labels)[len(labels) // 2]],
               'mean_actions': round(sum(len(g['moves']) for g in games) / max(1, len(games)), 1),
               'winners': dict(Counter(str(g['winner']) for g in games))}
    (out / 'summary.json').write_text(json.dumps(summary, indent=1))
    (out / 'coverage.json').write_text(json.dumps({'in_deck': in_deck, 'played': played,
                                                   'never_played': never_played}, indent=1))
    if errors:
        (out / 'errors.jsonl').write_text(''.join(json.dumps(e) + '\n' for e in errors))
    print(json.dumps(summary, indent=1))


if __name__ == '__main__':
    main()
