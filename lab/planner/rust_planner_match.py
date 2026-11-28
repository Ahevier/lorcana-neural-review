"""Games between one of our Python pilots and this project's own Rust planner, our engine refereeing.

The Rust planner is `planner_guest`, a binary of engine-rs (crates/planner): this project's rules engine, its
`lorcana-guest` protocol adapter and a chooser (the first legal move, a seeded random one, or v4's turn search,
search::Pilot, with the stand-in lore-and-board score). It is NOT the black-box guest of AGENTS.md ("Guest matches", grok-guest/), whose code is never read:
it is our own program that happens to speak the same protocol (planner/GUEST_PROTOCOL.md). That lets
planner/guest_match.py referee it unchanged: the same referee, held-out decks and seeds, sandbox, timeouts and
per-game records as the guest matches. Every file written here labels it "this project's Rust planner (not the
black-box guest)".

Evaluation only, like every guest match (AGENTS.md): these games never train a learner or choose a pilot,
weight, deck or schedule.

  python3 -B -m planner.rust_planner_match --binary engine-rs/target/planner/planner_guest --chooser first \\
      --home v4 --games 2 --self-check --out planner/runs/rust-planner-smoke

The schedule is guest_match.make_jobs (each deck pairing with both deck assignments and both starting
players, seeds from the held-out range of planner/bench.py), reordered so that consecutive games swap the Rust
planner's seat: for each pairing and seed, the same deal is played with the Rust planner in seat 0 and then
in seat 1 (seat 0 going first), then again with seat 1 going first. `--games 2` is one deal from both sides.
Game ids stay those of the full guest_match schedule, so `--only` names the same games there.

Output (--out, a new folder): config.json, games.jsonl (guest_match's rows plus `planner_guest`: the
binary's own per-game record of how it answered, and the self-check lines it logged), summary.json,
transcript.jsonl (every message both ways; one file per worker), guest-stderr-<pid>.log (the binary's log).
"""
import argparse
import hashlib
import json
import multiprocessing as mp
import os
import shlex
import shutil
import subprocess
import time
from collections import Counter
from pathlib import Path

from planner import ROOT
from planner import guest_match as gm

GUEST_LABEL = "this project's Rust planner (not the black-box guest)"
BINARY = ROOT / 'engine-rs/target/planner/planner_guest'
ROUTES = ('chooser', 'forced', 'steered', 'effect_fallback', 'rebuild_failed', 'wrong_seat', 'no_paired_move',
          'out_of_range', 'panic', 'no_game')
PAIRING = ('engine_moves', 'engine_keyless', 'engine_unoffered', 'referee_keyed', 'referee_reached',
           'referee_unkeyed', 'chooser_options')


def schedule(decks, seeds, seed_offset, max_pairs, skip=()):
    """guest_match.make_jobs, with each (pairing, seed) block ordered by (starting seat, Rust planner seat)."""
    jobs = gm.make_jobs(decks, seeds, seed_offset, max_pairs, skip)
    blocks = {}
    for job in jobs:
        blocks.setdefault((tuple(job['pair']), job['seed']), []).append(job)
    return [job for block in blocks.values() for job in sorted(block, key=lambda j: (j['start'], j['guest_seat']))]


def binary_info(path):
    """Where the binary came from: its hash and the git commit of the engine-rs tree that holds it."""
    path = Path(path)
    info = {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
    tree = next((p for p in path.parents if (p / '.git').exists()), None)
    if tree is not None:
        def git(*args):
            # --no-optional-locks: never refresh or lock the index of a checkout someone else may be using.
            r = subprocess.run(['git', '--no-optional-locks', '-C', str(tree), *args], capture_output=True, text=True,
                               timeout=30)
            return r.stdout.strip() if r.returncode == 0 else None
        info.update(tree=str(tree), commit=git('rev-parse', 'HEAD'), branch=git('rev-parse', '--abbrev-ref', 'HEAD'),
                    dirty=bool(git('status', '--porcelain', '--untracked-files=no')))
    return info


# --- one worker: guest_match's worker, plus the binary's own record of each game ------------------------

_LOG = {'offset': 0, 'path': None}


def _init(command, timeout, home, out, enable_fast, env, single):
    """guest_match._worker_init, with this worker's own transcript, opened by a line that names the guest."""
    name = 'transcript.jsonl' if single else f'transcript-{os.getpid()}.jsonl'
    transcript = Path(out) / name
    with open(transcript, 'a') as f:
        f.write(json.dumps({'dir': 'note', 't': round(time.time(), 3),
                            'message': {'guest': GUEST_LABEL, 'command': command, 'home': home}},
                           ensure_ascii=False) + '\n')
    gm._worker_init(command, timeout, home, out, enable_fast, str(transcript), env)
    _LOG.update(offset=0, path=Path(out) / f'guest-stderr-{os.getpid()}.log')


def _new_log_lines():
    """Lines the binary wrote to this worker's stderr log since the previous game."""
    path = _LOG['path']
    if path is None or not path.exists():
        return []
    with open(path, 'rb') as f:
        f.seek(_LOG['offset'])
        data = f.read()
    _LOG['offset'] += len(data)
    return data.decode('utf-8', 'replace').splitlines()


def _game(job):
    row = gm._worker_game(job)
    record, self_check, fallbacks, collisions, unpaired, effects = None, [], 0, 0, [], []
    for line in _new_log_lines():
        if not line.startswith('{'):
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        kind = d.get('type')
        if kind == 'self_check':
            self_check.append({k: d.get(k) for k in ('decision', 'side', 'kind', 'card', 'engine', 'referee')})
        elif kind == 'planner_guest_fallback':
            fallbacks += 1
        elif kind == 'planner_guest_collision':
            collisions += 1
        elif kind == 'planner_guest_unpaired':
            unpaired += [dict(item, decision=d.get('decision')) for item in d.get('items') or []]
        elif kind == 'planner_guest_effect':
            effects.append({k: d.get(k) for k in ('decision', 'route', 'reason', 'kinds', 'choice', 'options', 'levels')})
        elif kind == 'planner_guest_game' and d.get('game') == job['game']:
            record = d
    row['guest_label'] = GUEST_LABEL
    row['planner_guest'] = record
    row['self_check_rows'] = len(self_check)
    row['self_check_detail'] = self_check[:20]
    row['fallback_lines'] = fallbacks
    row['collision_lines'] = collisions
    row['unpaired'] = unpaired[:40]       # offered moves the chooser could not pick (see planner_guest_unpaired)
    row['unpaired_count'] = len(unpaired)
    row['effects'] = effects               # each choice inside an effect with more than one option
    return row


# --- the match ---------------------------------------------------------------------------------------------

def harness_totals(rows):
    """The binary's own records, added up: how each decision was answered and how well the lists paired."""
    records = [r['planner_guest'] for r in rows if r.get('planner_guest')]
    routes, pairing, positions, effects, payments, after, slots = (Counter() for _ in range(7))
    chooser = Counter()
    checked = mismatches = 0
    for rec in records:
        routes.update(rec.get('routes') or {})
        pairing.update(rec.get('pairing') or {})
        positions.update(rec.get('positions') or {})
        effects.update(rec.get('effects') or {})
        payments.update(rec.get('payments') or {})
        after.update(rec.get('after_steered') or {})
        slots.update(rec.get('slots') or {})
        report = rec.get('chooser_report')
        if isinstance(report, dict):
            chooser.update({k: v for k, v in report.items() if isinstance(v, int)})
        checked += (rec.get('self_check') or {}).get('checked', 0)
        mismatches += (rec.get('self_check') or {}).get('mismatches', 0)
    real = sum(effects.values())
    return {'games_with_a_record': len(records), 'games_without_one': len(rows) - len(records),
            'decisions': sum(rec.get('decisions', 0) for rec in records),
            'routes': {k: routes.get(k, 0) for k in ROUTES},
            # Free moves: the position followed from the previous decision, or rebuilt (and why).
            'free_move_positions': dict(positions.most_common()),
            'slots': dict(slots),
            # Choices inside effects with more than one option: steered on the position, or why not.
            'effect_choices': {'real': real, 'steered': effects.get('steered', 0),
                               'steered_share': round(effects.get('steered', 0) / real, 4) if real else None,
                               'by_outcome': dict(effects.most_common())},
            'after_steered': dict(after),
            'payments': dict(payments),
            'chooser': dict(chooser) or None,
            'pairing': {k: pairing.get(k, 0) for k in PAIRING},
            'collisions': sum(rec.get('collisions', 0) for rec in records),
            'ambiguous_collisions': sum(rec.get('ambiguous', 0) for rec in records),
            'self_check': {'decisions_compared': checked, 'mismatches': mismatches,
                           'rows_logged': sum(r.get('self_check_rows', 0) for r in rows)},
            'fallback_lines': sum(r.get('fallback_lines', 0) for r in rows),
            'unpaired': {'items': sum(r.get('unpaired_count', 0) for r in rows),
                         'by_side_kind': dict(Counter(f"{u['side']}/{u.get('kind') or u.get('why')}"
                                                      for r in rows for u in r.get('unpaired') or []).most_common())},
            'deck_top_duplicates': sum(rec.get('deck_top_duplicates', 0) for rec in records),
            'hand_syncs': sum(rec.get('hand_syncs', 0) for rec in records),
            'decision_ms_max': max(((rec.get('ms') or {}).get('max', 0) for rec in records), default=0)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--binary', default=str(BINARY), help='the planner_guest executable (engine-rs, crates/planner)')
    ap.add_argument('--chooser', default='first', help='planner_guest --chooser: first, random or pilot')
    ap.add_argument('--seed', type=int, default=0, help='planner_guest --seed (random chooser, pilot RNG)')
    ap.add_argument('--guest-args', default='', help='more planner_guest arguments, as one string')
    ap.add_argument('--home', default='v4', help='our Python pilot: v4, fixed, random, or a JSON pilot spec')
    ap.add_argument('--games', type=int, default=2, help='play the first N games of the schedule')
    ap.add_argument('--decks', default=str(ROOT / 'planner/data/eval-decks-8.json'))
    ap.add_argument('--seeds', type=int, default=1)
    ap.add_argument('--seed-offset', type=int, default=0)
    ap.add_argument('--max-pairs', type=int, default=None, help='limit deck pairings')
    ap.add_argument('--only', default='', help='comma list of game ids from the full schedule, e.g. g0001,g0004')
    ap.add_argument('--skip-decks', default='', help='comma list of deck indices to leave out of every pairing')
    ap.add_argument('--self-check', action='store_true',
                    help='LORCANA_SELF_CHECK=1: the binary diffs its legal moves against the referee list on stderr')
    ap.add_argument('--log-decisions', action='store_true', help='one planner_guest_decision line per decision')
    ap.add_argument('--traces', action='store_true', help='also write traces.jsonl, to replay games exactly')
    ap.add_argument('--timeout', type=float, default=30.0, help='seconds the Rust planner may take per message')
    ap.add_argument('--workers', type=int, default=1, help='games at once; each worker runs its own copy')
    ap.add_argument('--max-guest-errors', type=int, default=10, help='stop the match after this many')
    ap.add_argument('--no-sandbox', action='store_true',
                    help="skip guest_match's macOS sandbox (no network, no writes outside its scratch folder)")
    ap.add_argument('--no-fast', action='store_true', help='skip planner.fastsim (it is used in every bench)')
    ap.add_argument('--no-keep-awake', action='store_true', help='skip the idle-sleep assertion (caffeinate -i)')
    ap.add_argument('--purpose', default='functional smoke test',
                    help='recorded in config and summary (for example: functional smoke test)')
    ap.add_argument('--out', required=True, help='a new folder')
    a = ap.parse_args()

    binary = Path(a.binary).expanduser().resolve()
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise SystemExit(f'{binary} is not an executable; build it in engine-rs with\n'
                         '  cargo build --offline --profile planner -p lorcana-planner')
    out = Path(a.out)
    if (out / 'games.jsonl').exists():
        raise SystemExit(f'{out} already holds a match; choose a new folder')
    out.mkdir(parents=True, exist_ok=True)
    if not a.no_keep_awake and shutil.which('caffeinate'):
        subprocess.Popen(['caffeinate', '-i', '-w', str(os.getpid())], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)

    command = [str(binary), '--chooser', a.chooser, '--seed', str(a.seed)]
    if a.self_check:
        command.append('--self-check')
    if a.log_decisions:
        command.append('--log-decisions')
    command += shlex.split(a.guest_args)
    if a.no_sandbox:
        env = dict(os.environ)
    else:
        command, env = gm.sandboxed(command, out)
    for name in ('LORCANA_SELF_CHECK', 'PLANNER_GUEST_LOG'):
        env.pop(name, None)
    if a.self_check:
        env['LORCANA_SELF_CHECK'] = '1'

    raw = json.loads(Path(a.decks).read_text())
    decks = [d['deck'] if isinstance(d, dict) else d for d in raw]
    skip = {int(x) for x in a.skip_decks.split(',') if x.strip()}
    jobs = schedule(decks, a.seeds, a.seed_offset, a.max_pairs, skip)
    if a.only:
        wanted = {g.strip() for g in a.only.split(',') if g.strip()}
        jobs = [j for j in jobs if j['game'] in wanted]
    jobs = jobs[:a.games]
    home = gm.home_spec(a.home)
    config = {'guest_label': GUEST_LABEL, 'guest_kind': 'rust_planner', 'purpose': a.purpose,
              'protocol': gm.PROTOCOL, 'binary': binary_info(binary), 'chooser': a.chooser, 'chooser_seed': a.seed,
              'guest_command': shlex.join(command), 'sandbox': not a.no_sandbox, 'self_check': a.self_check,
              'home': a.home, 'home_spec': home, 'decks': a.decks, 'seeds': a.seeds, 'seed_offset': a.seed_offset,
              'seed_base': gm.EVAL_SEED_BASE + a.seed_offset, 'max_pairs': a.max_pairs, 'skip_decks': sorted(skip),
              'games': len(jobs), 'schedule': [{k: j[k] for k in ('game', 'pair', 'guest_seat', 'start', 'seed')}
                                               for j in jobs],
              'timeout': a.timeout, 'workers': a.workers, 'fastsim': not a.no_fast, 'evaluation_only': True,
              'started': time.strftime('%Y-%m-%dT%H:%M:%S')}
    (out / 'config.json').write_text(json.dumps(config, indent=1, ensure_ascii=False))

    print(f'{len(jobs)} games: {GUEST_LABEL}, chooser {a.chooser}, against {a.home}', flush=True)
    t0 = time.time()
    rows, errors = [], 0
    init = (command, a.timeout, home, str(out), not a.no_fast, env, a.workers == 1)
    traces = open(out / 'traces.jsonl', 'w') if a.traces else None
    with open(out / 'games.jsonl', 'w') as f:
        if a.workers == 1:
            _init(*init)
            results, pool = map(_game, jobs), None
        else:
            pool = mp.Pool(a.workers, initializer=_init, initargs=init)
            results = pool.imap_unordered(_game, jobs)
        try:
            for row in results:
                trace = row.pop('_trace', None)
                if traces is not None and trace is not None:
                    traces.write(json.dumps({'game': row['game'], **{k: row[k] for k in ('guest_seat', 'start', 'seed')},
                                             **trace}) + '\n')
                    traces.flush()
                rows.append(row)
                f.write(json.dumps(row, ensure_ascii=False) + '\n')
                f.flush()
                errors += row['status'] == 'guest_error'
                rec = row.get('planner_guest') or {}
                routes = {k: v for k, v in (rec.get('routes') or {}).items() if v}
                print(f"{row['game']}: Rust planner seat {row['guest_seat']}, seat {row['start']} first, "
                      f"{row['status']}, {row.get('turns')} turns, {rec.get('decisions', 0)} decisions {routes}, "
                      f"positions {rec.get('positions')}, effects {rec.get('effects')}, chooser {rec.get('chooser_report')}, "
                      f"self-check rows {row['self_check_rows']}, {row.get('game_seconds')} s", flush=True)
                if errors >= a.max_guest_errors:
                    print(f'stopping: {errors} guest errors', flush=True)
                    break
        finally:
            if pool is not None:
                pool.terminate()
                pool.join()
            else:
                gm._worker_close()
            if traces is not None:
                traces.close()
    summary = {'guest_label': GUEST_LABEL, 'purpose': a.purpose} | gm.summarize(rows) | {
        'harness': harness_totals(rows), 'config': config, 'minutes': round((time.time() - t0) / 60, 1)}
    (out / 'summary.json').write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    print(json.dumps({k: v for k, v in summary.items() if k != 'config'}, indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main()
