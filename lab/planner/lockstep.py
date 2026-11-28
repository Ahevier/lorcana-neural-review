"""Play recorded games in the Rust engine move by move and compare it with ours after every move.

Checkpoint 2 of engine-rs/PARITY.md (AGENTS.md, "Rust engine, engine only"). Each recorded game
(`planner.guest_match --traces`, `planner.trace_corpus`) is replayed in this project's engine. Both
decks (in order), both hands after mulligans and the starting player go to the Rust engine
(`engine-rs` binary `lockstep`), followed by the game in segments: one free main-phase move (ink,
play, shift, shift_variant, play_rule, sing, begin_singing, quest, challenge, move, activate, boost,
end) with every choice and triggered ability that followed it, and this engine's position at the
end of the segment (`summary`). The Rust program tries every way of finishing the segment and
reports the first segment it cannot reproduce, with what differs. Where our engine shuffled or
chose at random during a segment, deck, hand and discard are compared as one pool per player and
the Rust engine then takes our order (its random discards are given our picks as a hint).

Both directions are checked:
  * at every free-move point the moves offered (`option`: kind|card|source|target) must be equal;
  * with --outcomes N, for N sampled segments with choices per game, the sets of every position each
    engine can reach by the next free move (`outcome_set`, hashed canonical JSON) must be equal.

Both sides describe a position the same way: `summary` here and `Game::summary` in
engine-rs/crates/engine/src/game.rs. Change them together, and `option`/`canon`/`fnv` with their
twins in engine-rs/crates/engine/src/bin/lockstep.rs.

  python3 -B -m planner.lockstep --runs planner/runs/corpus-1 planner/runs/guest-grok2-v4-20261117 \\
      planner/runs/guest-grok4-v4-20261117 planner/runs/guest-grok-judge --outcomes 3 --workers 6 --out planner/runs/lockstep-c5
"""
import argparse
import json
import random
import subprocess
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from planner import ROOT

# The catalog hashes the recorded corpora were made with. A replay's digest hashes the whole trace,
# whose "setup" entry names the catalog in use; a rules correction to a card's compiled program
# changes only that field. So a replay may also match with the setup entry naming a catalog listed
# here: every move and event must still reproduce the recorded game exactly.
RECORDED_CATALOGS = ('d1a36e5d0643ae9039fed8d85a3cea68061380dd13dddb2ea670792a7384da0b',)


def catalog_digest(s, catalog):
    """The replay digest (engine.py `replay_digest`) with the setup entry naming `catalog`."""
    import hashlib
    trace = [{**e, 'catalog_sha256': catalog} if e.get('event') == 'setup' else e for e in s.trace]
    return hashlib.sha256(json.dumps(trace, sort_keys=True).encode()).hexdigest()
from experiment_core import acting_seat

BIN = ROOT / 'engine-rs/target/release/lockstep'
MAIN = {'ink', 'play', 'shift', 'shift_variant', 'sing', 'begin_singing', 'quest', 'challenge', 'boost', 'move', 'activate',
        'end', 'play_rule'}
HAND_KINDS = {'ink', 'play', 'shift', 'shift_variant', 'sing', 'begin_singing'}


def label(E, card):
    return E.cards[str(card)]['label']


def uid_card(E, s, uid):
    if not isinstance(uid, int):
        return None
    _, perm = E.find(s, uid)
    return None if perm is None else label(E, perm.card)


def summary(E, s):
    """The position as both engines describe it (mirrors `Game::summary`)."""
    players = []
    for p in s.players:
        board = []
        for b in p.board:
            at = uid_card(E, s, b.location) if b.location is not None else None
            stat = {k: max(0, E.stat(b, k, s)) for k in ('strength', 'willpower', 'lore')}
            # Only characters dry (rules 5.1.1.11-5.1.1.12, 4.4.2); items and locations act at once.
            dry = '-' if E.cards[str(b.card)].get('type') != 'Character' else 'dry' if b.dry else 'new'
            board.append(f"{label(E, b.card)}|{'R' if b.ready else 'X'}|{dry}|"
                         f"dmg{b.damage}|at:{at or '-'}|under{len(b.under)}|"
                         f"s{stat['strength']}w{stat['willpower']}l{stat['lore']}")
        players.append({'lore': p.lore, 'ink': len(p.inkwell), 'ready_ink': p.ready_ink, 'drops': p.ink_drops,
                        'inked': max(p.inked_count, int(p.inked)),
                        'hand': sorted(label(E, c) for c in p.hand),
                        'deck': [label(E, c) for c in p.deck],          # top card first
                        'discard': sorted(label(E, c) for c in p.discard),
                        'inkwell': sorted(label(E, c) for c in p.inkwell),
                        'board': sorted(board)})
    return {'turn': s.turn, 'active': s.active, 'winner': s.winner, 'players': players}


def free_move(E, s, a):
    """A free move as (kind, hand card, source card, target card), named as the Rust side names them."""
    kind, seat = a['kind'], acting_seat(s)
    hand = s.players[seat].hand
    i = a.get('index')
    out = {'kind': kind, 'hand': label(E, hand[i]) if kind in HAND_KINDS and isinstance(i, int) and i < len(hand) else None,
           'source': None, 'target': None}
    if kind == 'ink' and a.get('zone') == 'discard':                # inked from the discard (an ink_permission)
        cards = s.players[seat].discard
        out['hand'] = label(E, cards[i]) if isinstance(i, int) and i < len(cards) else None
        out['source'] = 'discard'
        return out
    if kind == 'play_rule':                                         # played through a permission: card and zone
        zone, i = a.get('zone'), a.get('index')
        if zone == 'under':
            _, b = E.find(s, a.get('source_under'))
            card = b.under[i]['card'] if b is not None and isinstance(i, int) and i < len(b.under) else None
        else:
            cards = getattr(s.players[seat], zone, []) if isinstance(zone, str) else []
            card = cards[i] if isinstance(i, int) and i < len(cards) else None
        out['hand'] = label(E, card) if card is not None else None
        out['source'] = zone
        if str(a.get('method', '')).startswith('shift'):
            out['target'] = uid_card(E, s, a.get('source'))
    elif kind == 'shift':
        out['target'] = uid_card(E, s, a.get('source'))          # the character shifted onto
    elif kind in ('quest', 'challenge', 'move', 'activate', 'boost', 'sing'):
        out['source'] = uid_card(E, s, a.get('source'))
        if kind in ('challenge', 'move'):
            out['target'] = uid_card(E, s, a.get('target'))
    return out


def option(E, s, a):
    """A move offered at a free-move point, as both engines list them (`option` in lockstep.rs):
    kind|hand card|source card|target card, lower case. Songs are listed once per song, whoever sings."""
    f = free_move(E, s, a)
    low = lambda v: (v or '').lower()
    if f['kind'] in ('sing', 'begin_singing'):
        return f"sing|{low(f['hand'])}||"
    if f['kind'] == 'shift_variant':                               # a shift_mode static: which bases varies
        return f"shift_variant|{low(f['hand'])}||"
    return '|'.join([f['kind'], low(f['hand']), low(f['source']), low(f['target'])])


def describe(E, s, a):
    seat = acting_seat(s)
    parts = [f"p{seat} {a.get('kind', '?')}"]
    i = a.get('index')
    hand = s.players[seat].hand
    if a.get('kind') == 'ink' and a.get('zone') == 'discard':
        discard = s.players[seat].discard
        if isinstance(i, int) and i < len(discard):
            parts.append('discard:' + label(E, discard[i]))
    elif a.get('kind') in HAND_KINDS and isinstance(i, int) and i < len(hand):
        parts.append('hand:' + label(E, hand[i]))
    if a.get('kind') == 'resolve' and isinstance(i, int) and i < len(s.bag) and s.bag[i].get('card'):
        parts.append('from:' + label(E, s.bag[i]['card']))       # whose triggered ability resolves
    for key in ('source', 'target'):
        if isinstance(a.get(key), int):
            parts.append(f'{key}:{uid_card(E, s, a[key]) or a[key]}')
    for key in ('accept', 'indices', 'effect', 'method', 'amount', 'exerted'):
        if key in a:
            parts.append(f'{key}:{a[key]}')
    return ' '.join(parts)


def canon(value):
    """A position as canonical JSON (`canon` in lockstep.rs)."""
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def fnv(text):
    h = 0xcbf29ce484222325
    for b in text.encode():
        h = ((h ^ b) * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return f'{h:016x}'


def outcome_set(E, s0, chosen, limit=3000):
    """Every position Python can reach by the next free move from `s0` with a first move offered as
    `chosen` is (same `option`), as hashes. None when a branch shuffles or the search runs out."""
    want = option(E, s0, chosen)
    stack = [E.step(s0, a, check_legal=False) for a in E.legal_actions(s0) if option(E, s0, a) == want]
    seen, nodes = set(), 0
    while stack:
        s = stack.pop()
        nodes += 1
        if nodes > limit or s.shuffle_counter != s0.shuffle_counter:
            return None
        acts = [] if s.winner is not None else E.legal_actions(s)
        if not acts or all(a['kind'] in MAIN for a in acts):
            seen.add(fnv(canon(summary(E, s))))
            continue
        stack.extend(E.step(s, a, check_legal=False) for a in acts)
    return sorted(seen)


def record_for(E, t, outcomes=0):
    """The game as the Rust program reads it. With `outcomes`, that many segments with choices also
    carry every position Python can reach in them (`outcome_set`)."""
    s = E.new_game(t['decks'], t['seed'], t['start'], t['mulligans'])
    states, actions, offered = [s], [], []
    for seat, index in t['moves']:
        if acting_seat(s) != seat:
            raise RuntimeError('replay out of step: wrong player to act')
        legal = E.legal_actions(s)
        a = legal[index]
        offered.append(sorted({option(E, s, b) for b in legal}) if a['kind'] in MAIN else None)
        actions.append(a)
        s = E.step(s, a, check_legal=True)
        states.append(s)
    if E.replay_digest(s) != t['replay_sha256'] and not any(
            catalog_digest(s, c) == t['replay_sha256'] for c in RECORDED_CATALOGS):
        raise RuntimeError('replay does not reproduce the recorded game')
    first = states[0]
    mains = [i for i, a in enumerate(actions) if a['kind'] in MAIN]
    if mains and mains[0] != 0:
        raise RuntimeError(f'the game does not open with a free move ({actions[0]["kind"]})')
    segments = []
    for k, start in enumerate(mains):
        end = mains[k + 1] if k + 1 < len(mains) else len(actions)
        segments.append({'index': start, 'turn': states[start].turn, 'seat': acting_seat(states[start]),
                         'action': free_move(E, states[start], actions[start]),
                         'options': offered[start],
                         'labels': [describe(E, states[j], actions[j]) for j in range(start, end)],
                         'random': states[end].shuffle_counter != states[start].shuffle_counter,
                         'after': summary(E, states[end])})
    if outcomes:
        pick = [k for k, seg in enumerate(segments) if len(seg['labels']) >= 2 and not seg['random']]
        rng = random.Random(f"{t['game']}:{t['seed']}")
        for k in sorted(rng.sample(pick, min(outcomes, len(pick)))):
            got = outcome_set(E, states[mains[k]], actions[mains[k]])
            if got is not None:
                segments[k]['outcomes'] = got
    return {'setup': {'decks': [[label(E, c) for c in p.deck] for p in first.players],
                      'hands': [[label(E, c) for c in p.hand] for p in first.players],
                      'starting': first.starting_player},
            'initial': summary(E, first), 'segments': segments}


def record_as_recorded(E, t, outcomes=0):
    """`record_for`, and (record, True) for a trace that answered a "may" whose "if" was false.

    Until the rule 6.7.2.1 correction (known issue A43, engine-rs docs/known-issues.json), "If
    [those cards are X], you may play them" offered its "may" before checking its "if" (Widow Tweed
    - Kindly Soul, Tiana - Party Hostess, Sulley & Boo - Scare Buddies), so traces recorded before
    it answer a decision the engine no longer offers, and their replay falls out of step. Either answer
    did nothing: the play is bound to the cards the "if" reads, and none of them could be played. So
    such a game is replayed as it was recorded, with that check (`bound_play_condition_holds`) off:
    every position is the same, and the Rust engine, which doesn't offer the "may", is compared on
    them. A game that fails both ways raises the first error."""
    try:
        return record_for(E, t, outcomes), False
    except Exception as first:
        E.bound_play_condition_holds = lambda *args: True
        try:
            return record_for(E, t, outcomes), True
        except Exception:
            raise first
        finally:
            del E.bound_play_condition_holds


def run_shard(job):
    shard, binary, outcomes = job
    from planner import fastsim
    fastsim.enable()
    from planner.match import engine_and_cards
    E, _ = engine_and_cards()
    proc = subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    out = []
    for gid, t in shard:
        started = time.time()
        try:
            rec, as_recorded = record_as_recorded(E, t, outcomes)
        except Exception as e:                                     # our replay failed: not the Rust engine's fault
            out.append({'game': gid, 'status': 'python_error', 'error': repr(e)})
            continue
        rec['game'] = gid
        proc.stdin.write(json.dumps(rec, separators=(',', ':')) + '\n')
        proc.stdin.flush()
        line = proc.stdout.readline()
        if not line:
            out.append({'game': gid, 'status': 'rust_exited', 'error': f'exit code {proc.poll()}'})
            proc = subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
            continue
        res = json.loads(line)
        res['seconds'] = round(time.time() - started, 2)
        if as_recorded:
            res['replay'] = 'may_before_if'
        out.append(res)
    proc.stdin.close()
    proc.wait()
    return out


def category(res):
    at = res.get('at') or {}
    fields = sorted({d.split(':')[0] for d in at.get('diff') or []})
    action = at.get('action') or {}
    card = action.get('hand') or action.get('source') or ''
    return f"{action.get('kind', at.get('what', '?'))} {card} -> {', '.join(fields) or 'nothing finished'}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--runs', nargs='+', required=True, help='run folders holding traces.jsonl')
    ap.add_argument('--bin', default=str(BIN))
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--max-games', type=int)
    ap.add_argument('--only', nargs='*', help='game ids as run/game')
    ap.add_argument('--outcomes', type=int, default=0,
                    help='per game, segments with choices whose full sets of reachable positions are compared')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    games = []
    for run in a.runs:
        for line in (Path(run) / 'traces.jsonl').read_text().splitlines():
            t = json.loads(line)
            gid = f"{Path(run).name}/{t['game']}"
            if not a.only or gid in a.only:
                games.append((gid, t))
    games = games[:a.max_games] if a.max_games else games
    parts = a.workers * 6                                          # small shards keep slow games from idling workers
    shards = [(games[i::parts], a.bin, a.outcomes) for i in range(parts)]
    started = time.time()
    with ProcessPoolExecutor(a.workers) as pool:
        results = [r for part in pool.map(run_shard, shards) for r in part]
    results.sort(key=lambda r: r['game'])
    with open(out / 'results.jsonl', 'w') as f:
        for r in results:
            f.write(json.dumps(r) + '\n')
    diverged = [r for r in results if r.get('status') == 'diverged']
    with open(out / 'divergences.jsonl', 'w') as f:
        for r in diverged:
            f.write(json.dumps(r) + '\n')
    checks = [c for r in results for c in r.get('outcome_checks') or []]
    done = [c for c in checks if 'skipped' not in c]
    if checks:
        with open(out / 'outcome_checks.jsonl', 'w') as f:
            for r in results:
                for c in r.get('outcome_checks') or []:
                    f.write(json.dumps({'game': r['game'], **c}) + '\n')
    segments = sum(r.get('segments', 0) for r in results)
    passed = sum(r.get('passed', 0) for r in results)
    summary_out = {
        'games': len(results), 'status': dict(Counter(r.get('status') for r in results)),
        'replayed_as_recorded': sum(1 for r in results if r.get('replay') == 'may_before_if'),
        'segments': segments, 'segments_passed_before_first_divergence': passed,
        'levels': [sum((r.get('levels') or [0, 0, 0, 0])[i] for r in results) for i in range(4)],
        'categories': Counter(category(r) for r in diverged).most_common(),
        'outcome_checks': {'compared': len(done), 'skipped': len(checks) - len(done),
                           'rust_only': sum(1 for c in done if c['rust_only']),
                           'python_only': sum(1 for c in done if c['python_only'])},
        'seconds': round(time.time() - started, 1),
    }
    (out / 'summary.json').write_text(json.dumps(summary_out, indent=1))
    print(json.dumps({k: v for k, v in summary_out.items() if k != 'categories'}, indent=1))
    for cat, n in summary_out['categories'][:25]:
        print(f'{n:5d}  {cat}')


if __name__ == '__main__':
    main()
