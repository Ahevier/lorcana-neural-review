"""Check the Rust position loader: a position rebuilt from the referee's visible state must offer Python's moves.

The bot comparisons and v4 judging read positions through the guest protocol. planner/guest_match.py builds what a
player at the table sees (`state_view`, `action_list`); the Rust adapter (engine-rs/crates/guest) rebuilds the
position from it with `Game::from_visible` plus its reconstruction of `restricted`, `lasting_effects`,
`global_effects`, `payment` and the other state fields. This check walks recorded games and, at every decision of
either player that offers a free main-phase move, builds the referee's `decide` message with guest_match.py's own
functions and sends it to the `lorcana-guest` binary with LORCANA_SELF_CHECK=1, exactly as a match would. The
adapter diffs the loaded position's legal moves against the offered list on stderr (one `self_check` row per
difference: side "engine" = only the loaded position has it, "referee" = only Python offers it).

The other decisions are in the middle of a resolution (triggered abilities in the bag, an effect resolving, a choice,
a song being sung together, any of them during a challenge): the Rust loader can't rebuild those positions and refuses
them (`mid_resolution` in engine-rs crates/guest). They are not sent, and never skipped silently: the summary counts
them by reason (`decisions_skipped`, `skipped_by_reason`; `skip_reason`), with those beyond --decisions.

Every difference is tagged with the Python state behind the cards it names, so differences group by cause:
`used:` an entry in `resolved_counts` (a once-per-turn or limited ability already used, a limited discount),
`timed:` a timed row on one of the cards (restriction, permission, keyword, stat change, damage barrier, one that
starts later), `player:` a player-level timed row (payment modifier, play permission, play_forbidden, ink allowance,
next-entry modifier, ready cap, global restriction), `history:` this turn's events, `floating` a temporary
triggered ability. Hidden cards (the other hand, deck order, face-down cards) are re-dealt by the adapter, so a
difference that depends only on them is possible; the tags show when no visible state explains a difference.

  python3 -B -m planner.loader_check --runs planner/runs/corpus-1 planner/runs/guest-grok2-v4-20261117 \\
      --games 300 --bin engine-rs/target/release/lorcana-guest --workers 6 --out planner/runs/loader-check-1
"""
import argparse
import json
import os
import random
import subprocess
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from planner import ROOT
from experiment_core import acting_seat

PROTOCOL = 'lorcana-guest/1'
BIN = ROOT / 'engine-rs/target/release/lorcana-guest'
MAIN = {'ink', 'play', 'shift', 'sing', 'begin_singing', 'quest', 'challenge', 'move', 'activate', 'boost', 'end'}


def uids_in_key(key):
    """Board uids a `resolved_counts` key names (engine.py `canonical_limit_key`)."""
    parts = str(key).split(':')
    pos = 1 if parts[0] in {'payment', 'move', 'prevent_damage'} else 0
    return {int(parts[pos])} if len(parts) > pos and parts[pos].isdigit() else set()


def timed_kind(row):
    """A short name for one Python timed row (durations.py, applied_rules.py, play_rules.py, ...)."""
    for flag in ('payment_modifier', 'play_permission', 'play_forbidden', 'ink_allowance', 'next_entry', 'ready_cap',
                 'global_restriction', 'cleanup_instance', 'damage_replacement'):
        if row.get(flag):
            return flag
    parts = [f'restrict.{k}' for k, v in sorted((row.get('restrictions') or {}).items()) if v]
    parts += [f'permit.{k}' for k, v in sorted((row.get('permissions') or {}).items()) if v]
    parts += [f'kw.{k}' for k in sorted(row.get('keywords') or {})]
    parts += ['stats' for v in (row.get('changes') or {}).values() if v][:1]
    if row.get('effects'):
        parts.append('ability')
    if row.get('classifications'):
        parts.append('classification')
    if row.get('active_turn'):
        parts.append('later')
    if row.get('expires_phase') == 'source':
        parts.append('while_source')
    return '+'.join(parts) or 'empty'


def tags_for(E, s, uids, kind):
    """The Python state that may explain a difference about `uids` (board cards) and a move of `kind`."""
    tags = set()
    for key, n in s.resolved_counts.items():
        if n and uids & {E.resolve_uid(s, u) for u in uids_in_key(key)}:
            tags.add('used:' + str(key).split(':')[0] if str(key).split(':')[0] in {'payment', 'move', 'prevent_damage'}
                     else 'used:ability')
    for row in s.timed:
        target = row.get('target')
        if target is not None:
            if E.resolve_uid(s, target) in uids:
                tags.add('timed:' + timed_kind(row))
        elif kind in ('play', 'shift', 'sing', 'begin_singing', 'ink', 'challenge') or timed_kind(row) in (
                'ready_cap', 'global_restriction'):
            tags.add('player:' + timed_kind(row))
    if s.floating:
        tags.add('floating')
    events = sorted({r['event'] for r in s.history if r.get('turn') == s.turn})
    if events and kind in ('play', 'shift', 'sing', 'begin_singing', 'challenge', 'quest', 'activate', 'move'):
        tags.add('history')
    return sorted(tags)


CAPPED = 'over the --decisions cap'


def skip_reason(s):
    """What a decision that offers no free main-phase move is in the middle of, as engine.py `_legal_actions`
    decides it (first match): a song being sung together while its singers are chosen (8.12.2), a choice made as
    an effect resolves (1.7.3, 6.1.3), an effect resolving (4.3.3.2, 4.4.4), triggered abilities in the bag (1.7.4,
    7.7.4). ', in a challenge' is added while a challenge waits for them (4.6.5: it moves to the Challenge Damage
    step once the bag is empty), which the protocol doesn't show. The Rust loader can't rebuild any of these
    positions: it refuses them (engine-rs crates/guest `mid_resolution`), and the self-check skips them."""
    reason = ('singing' if s.singing else 'choice' if s.selection else 'pending' if s.pending else 'bag' if s.bag
              else 'no main-phase move')
    return reason + (', in a challenge' if s.challenge else '')


def decisions_for(E, t, max_per_seat=None):
    """Replay a recorded game. Returns the decisions to check, {seat: [(state, decide message)]}, at every decision
    that offers a free main-phase move, and the decisions it leaves out, never silently: one row per decision,
    {'seat', 'move' (its index in the game), 'turn', 'reason'}, the reason being what the decision is in the middle
    of (`skip_reason`) or CAPPED for one beyond `max_per_seat`."""
    from planner.guest_judge import replay
    from planner.guest_match import action_list, state_view
    states = replay(E, t)
    out = {0: [], 1: []}
    skipped = []
    for i in range(len(t['moves'])):
        s = states[i]
        legal = E.legal_actions(s)
        seat = acting_seat(s)
        if not any(a['kind'] in MAIN for a in legal):
            skipped.append({'seat': seat, 'move': i, 'turn': s.turn, 'reason': skip_reason(s)})
            continue
        out[seat].append((s, legal, i))
    for seat in (0, 1):
        rows = out[seat]
        if max_per_seat and len(rows) > max_per_seat:
            kept = random.Random(f"{t['game']}:{seat}").sample(rows, max_per_seat)
            moves = {i for _, _, i in kept}
            skipped += [{'seat': seat, 'move': i, 'turn': s.turn, 'reason': CAPPED}
                        for s, _, i in rows if i not in moves]
            rows = sorted(kept, key=lambda r: r[2])
        msgs = []
        for n, (s, legal, _) in enumerate(rows, 1):
            msgs.append((s, {'type': 'decide', 'game': f"{t['game']}-s{seat}", 'decision': n, 'you': seat, 'turn': s.turn,
                             'prompt': '', 'moves': [], 'state': state_view(E, s, seat, t['start']),
                             'actions': action_list(E, s, legal, seat)}))
        out[seat] = msgs
    return out, sorted(skipped, key=lambda r: r['move'])


def check_game(job):
    t, binary, max_per_seat = job
    from planner import fastsim
    fastsim.enable()
    from planner.match import engine_and_cards
    from planner.guest_match import card_definition, deck_list
    E, _ = engine_and_cards()
    try:
        streams, skipped = decisions_for(E, t, max_per_seat)
    except Exception as exc:                                       # our replay failed: not the loader's fault
        return t['game'], 0, [], [{'game': t['game'], 'error': 'python: ' + repr(exc)[:300]}], Counter()
    skipped = Counter(row['reason'] for row in skipped)
    decks = t['decks']
    cards = {E.cards[c]['label']: card_definition(E, c) for c in sorted(set(decks[0]) | set(decks[1]))}
    env = dict(os.environ, LORCANA_SELF_CHECK='1')
    found, problems, decisions = [], [], 0
    for seat, rows in streams.items():
        if not rows:
            continue
        gid = f"{t['game']}-s{seat}"
        msgs = [{'type': 'hello', 'protocol': PROTOCOL, 'referee': 'lorcana-lab', 'decision_timeout_seconds': 30},
                {'type': 'game_start', 'game': gid, 'you': seat, 'first_player': t['start'],
                 'decks': [deck_list(E, d) for d in decks], 'cards': cards}]
        msgs += [m for _, m in rows] + [{'type': 'bye'}]
        decisions += len(rows)
        lines = ''.join(json.dumps(m, ensure_ascii=True, separators=(',', ':')) + '\n' for m in msgs)
        proc = subprocess.run([binary], input=lines, capture_output=True, text=True, env=env, timeout=900)
        replies = [line for line in proc.stdout.splitlines() if line.strip()]
        if proc.returncode != 0 or len(replies) != len(msgs):
            problems.append({'game': t['game'], 'seat': seat, 'error': f'exit {proc.returncode}',
                             'detail': proc.stderr[-400:]})
            continue
        by_decision = {m['decision']: (s, m) for s, m in rows}
        for line in proc.stderr.splitlines():
            if line.startswith(('self-check skipped', 'player effect not loaded')):
                problems.append({'game': t['game'], 'seat': seat, 'error': line[:300]})
            if not line.startswith('{'):
                continue
            d = json.loads(line)
            if d.get('type') != 'self_check':
                continue
            s, m = by_decision[d['decision']]
            side = d.get('referee') if d.get('side') == 'referee' else d.get('engine')
            uids = {u for u in (side.get('source'), side.get('target')) if isinstance(u, int) and u >= 0}
            board = {b['uid']: b for p in m['state']['players'] for b in p['board']}
            found.append({'game': t['game'], 'seat': seat, 'decision': d['decision'], 'turn': s.turn,
                          'side': d['side'], 'kind': d['kind'],
                          'card': d.get('card') or (board.get(side.get('source')) or {}).get('card') or '',
                          'target_card': (board.get(side.get('target')) or {}).get('card'),
                          'tags': tags_for(E, s, uids, d['kind']), 'detail': side})
    return t['game'], decisions, found, problems, skipped


def load_traces(runs, games, seed):
    traces = []
    for run in runs:
        rows = [json.loads(line) for line in (Path(run) / 'traces.jsonl').read_text().splitlines() if line.strip()]
        status = {}
        if (Path(run) / 'games.jsonl').exists():
            status = {r['game']: r.get('status') for r in map(json.loads, (Path(run) / 'games.jsonl').open())}
        rows = [r for r in rows if status.get(r['game'], 'completed') == 'completed']
        if games and len(rows) > games:
            rows = random.Random(f'{seed}:{Path(run).name}').sample(rows, games)
        traces += [r | {'game': f"{Path(run).name}/{r['game']}"} for r in rows]
    return traces


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--runs', nargs='+', required=True, help='run folders holding traces.jsonl')
    ap.add_argument('--games', type=int, default=None, help='sample this many games from each run (all if absent)')
    ap.add_argument('--decisions', type=int, default=None, help='at most this many decisions per seat and game')
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--bin', default=str(BIN))
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    traces = load_traces(a.runs, a.games, a.seed)
    binary = str(Path(a.bin).expanduser().resolve())
    t0, decisions, found, problems, games_with, skipped = time.time(), 0, [], [], 0, Counter()
    print(f'checking {len(traces)} games, both seats, with {binary}', flush=True)
    jobs = [(t, binary, a.decisions) for t in traces]
    with ProcessPoolExecutor(a.workers) as pool, open(out / 'findings.jsonl', 'w') as f:
        for n, (game, d, rows, bad, left_out) in enumerate(pool.map(check_game, jobs, chunksize=4), 1):
            decisions += d
            games_with += bool(rows)
            found += rows
            problems += bad
            skipped += left_out
            for x in rows:
                f.write(json.dumps(x, ensure_ascii=False) + '\n')
            if n % 100 == 0:
                print(f'{n}/{len(traces)} games, {decisions} decisions ({sum(skipped.values())} skipped), '
                      f'{len(found)} differences, {(time.time() - t0) / 60:.1f} min', flush=True)
    by_cause = Counter((x['side'], x['kind'], x['card'], ','.join(x['tags']) or 'no visible cause') for x in found)
    by_tag = Counter(tag for x in found for tag in (x['tags'] or ['no visible cause']))
    # The decisions not sent, by reason (`skip_reason`): the self-check compares main-phase decisions only.
    summary = {'games': len(traces), 'decisions': decisions, 'differences': len(found),
               'decisions_skipped': sum(skipped.values()), 'skipped_by_reason': dict(skipped.most_common()),
               'decisions_with_a_difference': len({(x['game'], x['seat'], x['decision']) for x in found}),
               'games_with_a_difference': games_with, 'problems': len(problems),
               'by_side_kind': {f'{s}/{k}': n for (s, k), n in Counter((x['side'], x['kind']) for x in found).most_common()},
               'by_tag': dict(by_tag.most_common()),
               'by_cause': [[s, k, c, tags, n] for (s, k, c, tags), n in by_cause.most_common(80)],
               'runs': a.runs, 'games_per_run': a.games, 'seed': a.seed, 'binary': binary,
               'minutes': round((time.time() - t0) / 60, 1)}
    (out / 'summary.json').write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    (out / 'problems.jsonl').write_text(''.join(json.dumps(p) + '\n' for p in problems))
    print(json.dumps({k: v for k, v in summary.items() if k not in ('by_cause',)}, indent=1, ensure_ascii=False))
    for s, k, c, tags, n in summary['by_cause'][:40]:
        print(f'{n:5d}  {s:8s} {k:14s} {c[:44]:44s} {tags}')


if __name__ == '__main__':
    main()
