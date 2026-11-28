"""Compare the Rust port of planner/encode.py `Encoder.position` with Python on recorded games.

PARITY.md checkpoint 4 (v4's turn search and board score in Rust), the encoder part. Each recorded
game is replayed in this project's engine and cut into planner/lockstep.py's segments. The record
lockstep.py writes for the Rust engine gets, for the opening position and for the position after
every segment, Encoder.position for both seats (732 float32 values, base64), each hand in Python's
order and each board in Python's list order. The Rust program `encode_check` (engine-rs
crates/planner) replays the game as crates/engine/src/bin/lockstep.rs does and, wherever it reaches
Python's position (same `summary`), encodes it and compares bit for bit. A position matches when
some candidate this engine kept matches (the summary can't tell some positions apart: which
character an effect went to); `exact_for_every_candidate` counts those where all of them do.

--intermediate also compares positions inside segments (after each step but the last: open
choices, waiting triggers), which v4's search scores too. Those are found by a weaker key (summary,
how many triggers wait, who acts, and not at a free move), and the key can't see the order in which
two waiting triggers resolved or where a keyword went, so a difference there can be another
position with the same key; the boundaries are the exact test.

The engine and the encoder are built as v4 builds them: Engine(load_catalog(output/core/
executable-graph.jsonld)) (planner.match.engine_and_cards, the engine planner/lockstep.py uses) and
Encoder(engine). Nothing is trained or measured for strength; this only compares numbers.

  python3 -B -m planner.rust_encode_parity --runs planner/runs/corpus-r1 planner/runs/corpus-r2 \\
      planner/runs/guest-grok2-v4-20261117 planner/runs/guest-grok4-v4-20261117 planner/runs/guest-grok-judge \\
      [--intermediate] --bin <engine-rs tree>/target/planner/encode_check --workers 4 --out <folder>
  python3 -B -m planner.rust_encode_parity --runs <run> --only <run>/<game> --trim N --records-only --out <folder>
      # records only (no Rust run): for `encode_check --bench N < records.jsonl` and test fixtures
"""
import argparse
import base64
import json
import random
import subprocess
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from planner import ROOT  # noqa: F401  (sets sys.path)
from planner.lockstep import (MAIN, RECORDED_CATALOGS, canon, catalog_digest, describe, fnv, free_move, label,
                              option, summary)
from experiment_core import acting_seat


def features(enc, s, seat):
    x = enc.position(s, seat)
    if x.dtype != np.float32 or x.shape != (enc.dim,):
        raise RuntimeError(f'unexpected features {x.dtype} {x.shape}')
    return base64.b64encode(x.astype('<f4').tobytes()).decode()


def hands(E, s):
    return [[label(E, c) for c in p.hand] for p in s.players]


def boards(E, s):
    return [[label(E, b.card) for b in p.board] for p in s.players]


def inside(E, enc, states, start, end):
    """The positions inside a segment (after each of its steps but the last), for `--intermediate`:
    v4 scores positions with open choices too. The Rust side finds its positions with the same
    summary (by hash) while it replays the segment and compares their features."""
    out = []
    for j in range(start + 1, end):
        s = states[j]
        if s.winner is None:
            # The summary can't tell a trigger still waiting from one that resolved when it only
            # changes a keyword; the bag's size and who acts can (encode_check `inside_key`).
            key = {**summary(E, s), 'bag': len(s.bag), 'to_act': acting_seat(s)}
            out.append({'step': j - start, 'hash': fnv(canon(key)),
                        'features': [features(enc, s, 0), features(enc, s, 1)], 'hands': hands(E, s), 'boards': boards(E, s)})
    return out


def record_for(E, enc, t, intermediate=False):
    """planner/lockstep.py `record_for` (without outcome sets), plus features, hands and boards."""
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
        after = states[end]
        segments.append({'index': start, 'turn': states[start].turn, 'seat': acting_seat(states[start]),
                         'action': free_move(E, states[start], actions[start]),
                         'options': offered[start],
                         'labels': [describe(E, states[j], actions[j]) for j in range(start, end)],
                         'random': after.shuffle_counter != states[start].shuffle_counter,
                         'after': summary(E, after),
                         'features': [features(enc, after, 0), features(enc, after, 1)],
                         'hands': hands(E, after), 'boards': boards(E, after)})
        if intermediate:
            segments[-1]['inter'] = inside(E, enc, states, start, end)
    return {'setup': {'decks': [[label(E, c) for c in p.deck] for p in first.players],
                      'hands': [[label(E, c) for c in p.hand] for p in first.players],
                      'starting': first.starting_player},
            'initial': summary(E, first),
            'initial_features': [features(enc, first, 0), features(enc, first, 1)],
            'initial_boards': boards(E, first),
            'segments': segments}


def run_shard(job):
    shard, binary, records_only, trim, intermediate = job
    from planner import fastsim
    fastsim.enable()
    from planner.encode import Encoder, Vocab
    from planner.feature_schema import model_schema
    from planner.match import engine_and_cards
    E, _ = engine_and_cards()
    # v4's own input order (its feature schema), the one crates/planner/data/encoder-v4.json carries.
    v4 = ROOT / 'planner/runs/night-20261117/v4/model.npz'
    enc = Encoder(E, vocab=Vocab.from_dict(model_schema(v4).require_vocab(str(v4))))
    proc = None if records_only else subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                      text=True, bufsize=1)
    out = []
    for gid, t in shard:
        started = time.time()
        try:
            rec = record_for(E, enc, t, intermediate)
        except Exception as e:                                   # our replay failed: not the Rust side's
            out.append({'game': gid, 'status': 'python_error', 'error': repr(e)})
            continue
        rec['game'] = gid
        if trim:
            rec['segments'] = rec['segments'][:trim]
        if records_only:
            out.append({'game': gid, 'status': 'record', 'record': json.dumps(rec, separators=(',', ':'))})
            continue
        proc.stdin.write(json.dumps(rec, separators=(',', ':')) + '\n')
        proc.stdin.flush()
        line = proc.stdout.readline()
        if not line:
            out.append({'game': gid, 'status': 'rust_exited', 'error': f'exit code {proc.poll()}'})
            proc = subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
            continue
        res = json.loads(line)
        res['seconds'] = round(time.time() - started, 2)
        out.append(res)
    if proc:
        proc.stdin.close()
        proc.wait()
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--runs', nargs='+', required=True, help='run folders holding traces.jsonl')
    ap.add_argument('--bin', help='the encode_check binary (required unless --records-only)')
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--max-games', type=int, help='per run folder')
    ap.add_argument('--sample', type=int, help='per run folder, a seeded random sample of this many games')
    ap.add_argument('--only', nargs='*', help='game ids as run/game')
    ap.add_argument('--out', required=True)
    ap.add_argument('--records-only', action='store_true',
                    help='write the records to <out>/records.jsonl instead of running the Rust program '
                         '(for `encode_check --bench N < records.jsonl` and test fixtures)')
    ap.add_argument('--trim', type=int, help='keep only the first N segments of each game')
    ap.add_argument('--intermediate', action='store_true',
                    help='also compare the positions inside segments (open choices, a challenge in progress, ...)')
    a = ap.parse_args()
    if not a.bin and not a.records_only:
        ap.error('--bin is required unless --records-only')
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    games = []
    for run in a.runs:
        rows = []
        for line in (Path(run) / 'traces.jsonl').read_text().splitlines():
            t = json.loads(line)
            gid = f"{Path(run).name}/{t['game']}"
            if not a.only or gid in a.only:
                rows.append((gid, t))
        if a.sample and a.sample < len(rows):
            rows = random.Random(f'rust-encode-parity:{Path(run).name}').sample(rows, a.sample)
        games += rows[:a.max_games] if a.max_games else rows
    parts = a.workers * 6
    shards = [(games[i::parts], a.bin, a.records_only, a.trim, a.intermediate) for i in range(parts)]
    started = time.time()
    with ProcessPoolExecutor(a.workers) as pool:
        results = [r for part in pool.map(run_shard, shards) for r in part]
    results.sort(key=lambda r: r['game'])
    if a.records_only:
        with open(out / 'records.jsonl', 'w') as f:
            for r in results:
                if r['status'] == 'record':
                    f.write(r['record'] + '\n')
        print(json.dumps({'records': sum(r['status'] == 'record' for r in results),
                          'status': dict(Counter(r['status'] for r in results)), 'file': str(out / 'records.jsonl')}))
        return
    with open(out / 'results.jsonl', 'w') as f:
        for r in results:
            f.write(json.dumps(r) + '\n')

    def aggregate(key):
        rows = [r[key] for r in results if key in r]
        total = lambda k: sum(e.get(k, 0) for e in rows)
        by_feature, aligned_features, disagree = Counter(), Counter(), Counter()
        for e in rows:
            by_feature.update(e['by_feature'])
            aligned_features.update(e.get('aligned_features', {}))
            disagree.update(e.get('disagree_features', {}))
        worst = max(rows, key=lambda e: e['max_abs_diff'], default=None)
        return {
            'positions_compared': total('positions'), 'python_positions_not_reached': total('unmatched'),
            'exact': total('exact'), 'exact_for_every_candidate': total('exact_all_candidates'),
            'exact_only_after_hand_order': total('exact_aligned'), 'mismatched': total('mismatched'),
            'terminal_positions': total('terminal'),
            'boundaries_with_several_candidates_x2': total('multi_candidate'),
            'positions_where_candidates_disagree': total('candidates_disagree'),
            'features_where_candidates_disagree': dict(disagree.most_common(30)),
            'boundaries_hand_order_differs': total('hand_order_differs'),
            'boundaries_board_order_differs': total('board_order_differs'),
            'max_abs_diff': worst['max_abs_diff'] if worst else 0.0,
            'max_abs_feature': worst['max_abs_feature'] if worst else None,
            'features_differing': dict(by_feature.most_common()),
            'hand_order_only': {'max_abs_diff_as_left': max((e.get('aligned_max_abs_diff', 0.0) for e in rows), default=0.0),
                                'features': dict(aligned_features.most_common())},
            'games_with_mismatch': sorted(r['game'] for r in results if r.get(key, {}).get('mismatched')),
        }

    report = {
        'games': len(results), 'status': dict(Counter(r.get('status') for r in results)),
        'boundaries': aggregate('encode'),
        'seconds': round(time.time() - started, 1),
        'runs': a.runs, 'bin': a.bin,
    }
    if a.intermediate:
        report['inside_segments'] = aggregate('inside')
    (out / 'summary.json').write_text(json.dumps(report, indent=1))
    brief = json.loads(json.dumps(report))
    for part in ('boundaries', 'inside_segments'):
        if part in brief:
            brief[part]['games_with_mismatch'] = len(brief[part]['games_with_mismatch'])
    print(json.dumps(brief, indent=1))


if __name__ == '__main__':
    main()
