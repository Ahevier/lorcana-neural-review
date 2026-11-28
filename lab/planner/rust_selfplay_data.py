"""Rust self-play records (crates/planner/src/record.rs, format lorcana-rust-selfplay/1) into
the arrays planner/valuenet.py trains on.

A record file is JSON Lines, one finished game per line; crates/planner/src/record.rs
documents every key. This module turns them into exactly what planner/selfplay.py writes:

  rows-NNN.npz  X float32 [n, dim] (the scorer's features), y int8 (1 if the side a row
                describes went on to win), old float32 [n, 9], ended int8 (1: right after a
                turn ended), game int64 (pair * 2 + start)
  games.jsonl   one line per game with the keys valuenet.load_many reads (pair, start, pilots)
                plus seed, status, winner, turns, seconds, actions (the move indexes), decks
                (card full names, not the Python engine's card ids), seats (each pilot's
                settings and scorer identity) and the build (engine commit, dirty flag)
  settings.json where the rows came from: record files, engine commits, seats, row rules

Rows are taken as planner/selfplay.py `_rows` takes them (the Rust recorder applies the same
rule while the game is played), and only from games someone won. `old` holds
planner/evaluation.py's 9 numbers when the Rust driver recorded them; otherwise zeros, and then
valuenet.py's "old 9 numbers, refit" baseline means nothing (settings.json says which).

Feature schema (planner/feature_schema.py): every record must name the schema its features were
encoded with (`features.schema_id`), and that schema must be found: --schema FILE, else the
schema.json the Rust driver writes beside its record files. A record without an id, an id no
schema file matches, a schema file whose id is not its own, or two ids in one conversion are
refused, with no fallback. The folder gets schema.json, which planner/valuenet.py requires.

Evaluation games never become rows: files in a folder holding EVAL_ONLY (bin eval_games writes
it) are refused, and so is any line that is not lorcana-rust-selfplay/1 (evaluation records are
lorcana-rust-eval/1). --forbid-seeds LO:HI refuses games dealt from those seeds.

Disposable test data: a converted folder is marked disposable (settings.json
disposable_test_data, and a DISPOSABLE_TEST_DATA file) unless --final-engine COMMIT is given and
every game was played by a clean build of exactly that commit.

  python3 -B -m planner.rust_selfplay_data tasks --pairs N --offset K --out <tasks.jsonl>
  crates/planner/src/bin/selfplay.rs --tasks <tasks.jsonl> --out <dir> ...
  python3 -B -m planner.rust_selfplay_data convert --records <files or folders> --out planner/runs/<name> \
      [--schema FILE] [--final-engine COMMIT] [--forbid-seeds LO:HI ...]
  python3 -B -m planner.valuenet --data planner/runs/<name> --out planner/runs/<name>/model.npz
  python3 -B -m planner.rust_selfplay_data summary --records <files or folders>
  python3 -B -m planner.rust_selfplay_data check --records <file> --expected <dir>   (round-trip test)

In Python, load(paths) returns valuenet.load's tuple (X, y, old, ended, game) straight from
record files.
"""
import argparse
import base64
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

import numpy as np

from planner import ROOT

FORMAT = 'lorcana-rust-selfplay/1'
TASKS_FORMAT = 'lorcana-rust-selfplay-tasks/1'
OLD_DIM = 9
# Rust self-play pair blocks start here, clear of the Python runs' pairs (0-95,000 so far:
# valuenet-1, night-20261117 rounds at 20,000-70,000 and banks at 90,000-94,000).
RUST_OFFSET = 1_000_000


def record_files(paths):
    for p in paths:
        p = Path(p)
        if not p.is_absolute() and not p.exists():
            p = ROOT / p
        if p.is_dir():
            yield from sorted(p.glob('*.jsonl'))
        else:
            yield p


class RecordError(ValueError):
    """Records that must not become training rows (missing or unknown schema, evaluation games...)."""


EVAL_FORMAT = 'lorcana-rust-eval/1'


def iter_games(paths, log=print):
    """Every game line of the record files, in order. A cut-off last line (a writer stopped
    mid-line) is skipped with a note; anything else unreadable is an error. Files of an
    evaluation folder (EVAL_ONLY) and evaluation records are refused."""
    from planner.valuenet import EVAL_ONLY
    for f in record_files(paths):
        if (Path(f).parent / EVAL_ONLY).exists():
            raise RecordError(f'{f} is in an evaluation folder ({EVAL_ONLY}); evaluation games never become training rows')
        with open(f, encoding='utf-8') as fh:
            for k, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                try:
                    g = json.loads(line)
                except json.JSONDecodeError:
                    if not line.endswith('\n'):          # only the last line can lack its newline
                        log(f'{f}: skipping the cut-off last line {k}')
                        continue
                    raise
                if g.get('format') == EVAL_FORMAT:
                    raise RecordError(f'{f}:{k} is an evaluation record ({EVAL_FORMAT}); evaluation games never '
                                      f'become training rows')
                if g.get('format') != FORMAT:
                    raise ValueError(f"{f}:{k}: format {g.get('format')!r}, expected {FORMAT!r}")
                g['_source'] = f'{f}:{k}'
                g['_file'] = str(f)
                yield g


def iter_games_by_id(paths, log=print):
    """iter_games, in game-id order whatever order the workers wrote them in (bin selfplay's workers take
    games from a shared counter, so which file holds a game, and where, varies from run to run). The
    rows of a conversion are then the same, in the same order, for the same games: training on them
    is reproducible. Two passes: an index of (game id, file, offset) made with iter_games' checks
    (evaluation folders and records first, then formats), then the lines in id order."""
    from planner.valuenet import EVAL_ONLY
    index, seen = [], {}
    for f in record_files(paths):
        if (Path(f).parent / EVAL_ONLY).exists():
            raise RecordError(f'{f} is in an evaluation folder ({EVAL_ONLY}); evaluation games never become training rows')
        offset = k = 0
        with open(f, 'rb') as fh:
            for raw in fh:
                k += 1
                start, offset = offset, offset + len(raw)
                if not raw.strip():
                    continue
                try:
                    g = json.loads(raw)
                except json.JSONDecodeError:
                    if not raw.endswith(b'\n'):          # only the last line can lack its newline
                        log(f'{f}: skipping the cut-off last line {k}')
                        continue
                    raise
                if g.get('format') == EVAL_FORMAT:
                    raise RecordError(f'{f}:{k} is an evaluation record ({EVAL_FORMAT}); evaluation games never '
                                      f'become training rows')
                if g.get('format') != FORMAT:
                    raise ValueError(f"{f}:{k}: format {g.get('format')!r}, expected {FORMAT!r}")
                gid = game_id(g)
                if gid in seen:
                    raise SystemExit(f'{f}:{k}: game id {gid} appears twice (also {seen[gid]}); pairs must be unique '
                                     f'across files')
                seen[gid] = f'{f}:{k}'
                index.append((gid, str(f), start, k))
    handles = {}
    try:
        for gid, f, start, k in sorted(index):
            fh = handles.get(f) or handles.setdefault(f, open(f, 'rb'))
            fh.seek(start)
            g = json.loads(fh.readline())
            g['_source'] = f'{f}:{k}'
            g['_file'] = f
            yield g
    finally:
        for fh in handles.values():
            fh.close()


def decode(obj):
    """A feature vector from record.rs encode_features, bit for bit."""
    n = int(obj['n'])
    if 'd' in obj:
        x = np.frombuffer(base64.b64decode(obj['d'], validate=True), dtype='<f4').astype(np.float32)
    else:
        idx = np.frombuffer(base64.b64decode(obj['i'], validate=True), dtype='<u2')
        val = np.frombuffer(base64.b64decode(obj['v'], validate=True), dtype='<f4')
        if len(idx) != len(val):
            raise ValueError('sparse features: index and value counts differ')
        x = np.zeros(n, dtype=np.float32)
        x[idx] = val
    if len(x) != n:
        raise ValueError(f'{len(x)} features, header says {n}')
    return x


def decode_old(text):
    old = np.frombuffer(base64.b64decode(text, validate=True), dtype='<f4').astype(np.float32)
    if len(old) != OLD_DIM:
        raise ValueError(f'{len(old)} old features, expected {OLD_DIM}')
    return old


def game_id(g):
    return int(g['pair']) * 2 + int(g['start'])


def trains(g):
    """planner/selfplay.py keeps rows only from completed games with a winner."""
    return g['status'] == 'completed' and g.get('winner') is not None


def game_rows(g, dim=None):
    """(X, y, old, ended, game, old_recorded) for one game; empty arrays if it gives no rows."""
    d = int(g['features']['dim'])
    if dim is not None and d != dim:
        raise ValueError(f"{g['_source']}: {d} features, earlier games had {dim}")
    rows = g['rows'] if trains(g) else []
    n = len(rows)
    X = np.zeros((n, d), dtype=np.float32)
    old = np.zeros((n, OLD_DIM), dtype=np.float32)
    y = np.zeros(n, dtype=np.int8)
    ended = np.zeros(n, dtype=np.int8)
    has_old = [('old' in r) for r in rows]
    for k, r in enumerate(rows):
        X[k] = decode(r['x'])
        y[k] = int(g['winner'] == r['seat'])
        ended[k] = int(r['ended'])
        if 'old' in r:
            old[k] = decode_old(r['old'])
    return X, y, old, ended, np.full(n, game_id(g), dtype=np.int64), has_old


def _stack(parts, dim):
    if not parts:
        return (np.zeros((0, dim or 0), np.float32), np.zeros(0, np.int8), np.zeros((0, OLD_DIM), np.float32),
                np.zeros(0, np.int8), np.zeros(0, np.int64))
    return tuple(np.concatenate([p[k] for p in parts]) for k in range(5))


def record_schema_id(g):
    """The feature schema a record names (RecordError if it names none)."""
    sid = (g.get('features') or {}).get('schema_id')
    if not sid:
        raise RecordError(f"{g['_source']}: the record names no feature schema (features.schema_id); the input order "
                          f"of its rows is unknown, so they cannot train a network")
    return sid


def rows(games):
    """Arrays for valuenet.py from parsed games: X, y (int8), old, ended, game. Every game must name
    one and the same feature schema (record_schema_id)."""
    parts, dim, seen, sid = [], None, set(), None
    for g in games:
        gid = game_id(g)
        if gid in seen:
            raise ValueError(f"{g['_source']}: game id {gid} (pair {g['pair']}, start {g['start']}) appears twice")
        seen.add(gid)
        this = record_schema_id(g)
        if sid is not None and this != sid:
            raise RecordError(f"{g['_source']}: feature schema {this[:12]}, earlier games {sid[:12]}")
        sid = this
        part = game_rows(g, dim)
        dim = int(g['features']['dim'])
        parts.append(part[:5])
    return _stack(parts, dim)


def load(paths):
    """valuenet.load's tuple (X, y as float32, old, ended, game) straight from record files."""
    X, y, old, ended, game = rows(iter_games(paths))
    return X, y.astype(np.float32), old, ended, game


def games_line(g):
    """planner/selfplay.py's games.jsonl line for a Rust game (plus the record's identity)."""
    return {'pair': g['pair'], 'seed': g['seed'], 'start': g['start'], 'pilots': g['pilots'],
            'deck_kinds': g.get('deck_kinds'), 'status': g['status'], 'winner': g.get('winner'),
            'turns': g['turns'], 'seconds': round(float(g['seconds']), 2), 'actions': g['moves'], 'decks': g['decks'],
            'engine': g['engine'], 'opening': g['opening'], 'starting_player': g['starting_player'],
            'seats': g['seats'], 'rows': len(g['rows']) if trains(g) else 0, 'record': g['_source']}


class SchemaResolver:
    """The schema file for the id the records name: the --schema file, else schema.json beside each
    record file. Refuses an id no file matches (RecordError) and a file whose id is not its own
    (feature_schema.SchemaError)."""

    def __init__(self, explicit=None):
        self.explicit = explicit
        self.found = {}

    def __call__(self, g):
        from planner.feature_schema import read
        sid = record_schema_id(g)
        path = Path(self.explicit) if self.explicit else Path(g['_file']).parent / 'schema.json'
        key = (str(path), sid)
        if key not in self.found:
            if not path.exists():
                raise RecordError(f"{g['_source']}: feature schema {sid[:12]} is unknown: no {path.name} beside the "
                                  f"records and no --schema; refusing rows whose input order cannot be checked")
            s = read(path)
            if s.id != sid:
                raise RecordError(f"{g['_source']}: the record names schema {sid[:12]}, {path} is {s.short()}")
            self.found[key] = s
        s = self.found[key]
        if int(g['features']['dim']) != s.dim:
            raise RecordError(f"{g['_source']}: {g['features']['dim']} features, schema {s.short()} lists {s.dim}")
        return s


def convert(paths, out, chunk=800, log=print, schema=None, final_engine=None, forbid_seeds=()):
    """Writes rows-NNN.npz (every `chunk` games), games.jsonl, settings.json and schema.json (the
    records' feature schema, checked: SchemaResolver) into `out`, and DISPOSABLE_TEST_DATA unless
    `final_engine` names the clean commit every game was played with. Games are taken in game-id
    order (iter_games_by_id), so the same games always give the same rows in the same order."""
    from planner.feature_schema import save_data_schema
    from planner.valuenet import DISPOSABLE
    out = Path(out)
    if not out.is_absolute():
        out = ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    if list(out.glob('rows-*.npz')) or (out / 'games.jsonl').exists() or (out / 'schema.json').exists():
        raise SystemExit(f'{out} already holds rows, games or a schema; convert into an empty folder')
    files = [str(f) for f in record_files(paths)]
    resolve, the_schema = SchemaResolver(schema), None
    buf, chunk_id, n_games, n_rows, dim, seen = [], 0, 0, 0, None, set()
    engines, seats, rules, statuses, old_flags, sources = set(), {}, set(), Counter(), Counter(), set()

    def flush():
        nonlocal buf, chunk_id
        if not buf:
            return
        X, y, old, ended, game = _stack(buf, dim)
        if len(y):
            np.savez_compressed(out / f'rows-{chunk_id:03d}.npz', X=X, y=y, old=old, ended=ended, game=game)
            chunk_id += 1
        buf = []

    with open(out / 'games.jsonl', 'w') as gl:
        for g in iter_games_by_id(files, log):
            gid = game_id(g)
            if gid in seen:
                raise SystemExit(f"{g['_source']}: game id {gid} appears twice; pairs must be unique across files")
            seen.add(gid)
            s = resolve(g)
            if the_schema is not None and s.id != the_schema.id:
                raise RecordError(f"{g['_source']}: feature schema {s.short()}, earlier games {the_schema.short()}; "
                                  f"convert records of one schema at a time")
            the_schema = s
            for lo, hi in forbid_seeds:
                if lo <= int(g['seed']) < hi:
                    raise RecordError(f"{g['_source']}: seed {g['seed']} lies in the forbidden range [{lo}, {hi}) "
                                      f"(evaluation seeds never train)")
            if final_engine is not None and (g['engine']['commit'] != final_engine or g['engine']['dirty'] is not False):
                raise RecordError(f"{g['_source']}: played by engine {g['engine']['commit'][:12]} (dirty "
                                  f"{g['engine']['dirty']}), not the clean final engine {final_engine[:12]}")
            *part, has_old = game_rows(g, dim)
            dim = int(g['features']['dim'])
            buf.append(part)
            n_rows += len(part[1])
            old_flags.update(has_old)
            n_games += 1
            statuses[g['status']] += 1
            engines.add((g['engine']['commit'], g['engine']['dirty']))
            for s in g['seats']:
                seats.setdefault(s['name'], {k: s[k] for k in ('settings', 'scorer')})
            rules.add(json.dumps(g['row_rule'], sort_keys=True))
            sources.add(g['features'].get('from', ''))
            gl.write(json.dumps(games_line(g)) + '\n')
            if n_games % chunk == 0:
                flush()
    flush()
    if the_schema is None:
        raise SystemExit(f'no games in {files}')
    save_data_schema(out, the_schema)
    dispo = final_engine is None
    if dispo:
        (out / DISPOSABLE).write_text('Rows from games played while the rules are still being fixed: disposable test '
                                      'data (planner/rust_selfplay_data.py convert, no --final-engine).\n')
    old_note = ('recorded' if old_flags and not old_flags[False] else
                'absent: zeros (valuenet.py\'s old-9-numbers baseline is meaningless here)' if not old_flags[True] else
                'mixed: zeros where absent')
    settings = {'source': 'Rust self-play records (crates/planner/src/record.rs)', 'format': FORMAT,
                'record_files': files, 'games': n_games, 'statuses': dict(statuses), 'rows': n_rows,
                'features': dim, 'engines': [{'commit': c, 'dirty': d} for c, d in sorted(engines, key=str)],
                'seats': seats, 'row_rules': [json.loads(r) for r in sorted(rules)], 'old_features': old_note,
                'schema_id': the_schema.id, 'features_from': sorted(sources),
                'disposable_test_data': dispo, 'final_engine': final_engine,
                'forbidden_seeds': [list(r) for r in forbid_seeds],
                'converted_by': 'planner/rust_selfplay_data.py'}
    (out / 'settings.json').write_text(json.dumps(settings, indent=1) + '\n')
    log(f'{out}: {n_games:,} games ({dict(statuses)}), {n_rows:,} rows of {dim} features in {chunk_id} files; '
        f'old features {old_note.split(":")[0]}')
    if any(d is not False for _, d in engines):
        log('note: some games come from a build with uncommitted changes (engine.dirty), or of unknown state')
    return settings


def summary(paths):
    games = list(iter_games(paths))
    st = Counter(g['status'] for g in games)
    n_rows = sum(len(g['rows']) for g in games if trains(g))
    ends = sum(r['ended'] for g in games if trains(g) for r in g['rows'])
    dec = Counter(d['kind'] for g in games for d in g['decisions'])
    nodes = sum(d['nodes'] for g in games for d in g['decisions'])
    print(f'{len(games):,} games: {dict(st)}; {n_rows:,} training rows ({ends:,} at turn ends)')
    print(f"decisions: {dict(dec)}, {nodes:,} nodes; engines: {sorted({(g['engine']['commit'][:12], g['engine']['dirty']) for g in games}, key=str)}")
    print(f"pilots: {dict(Counter(n for g in games for n in g['pilots']))}")


# ------------------------------------------------------------------ tasks for the Rust driver
def make_tasks(pairs, offset, out, log=print):
    """The games planner/selfplay.py would play for pairs offset .. offset + pairs - 1, as the Rust
    driver (crates/planner/src/bin/selfplay.rs) plays them: selfplay.tasks' decks (half random
    piles, half random cores, drawn from random.Random(SEED_BASE + 7,000,000 + pair)), game
    seed SEED_BASE + pair, two games per pair with the starting player swapped (start 0, 1), and
    the exact opening Engine.new_game(decks, seed, start) deals (both players keep; selfplay.py
    never mulligans). Pilot names from selfplay's mix are not exported: the Rust driver seats its
    own pilot on both sides."""
    from planner.lockstep import summary
    from planner.match import engine_and_cards
    from planner.selfplay import SEED_BASE, tasks
    E, _ = engine_and_cards()
    label = lambda c: E.cards[str(c)]['label']
    labels = {}
    for cid, c in E.cards.items():
        if labels.setdefault(c['label'].lower(), cid) != cid:
            raise SystemExit(f"two cards share the label {c['label']!r}; the Rust side maps cards by label")
    out = Path(out)
    if not out.is_absolute():
        out = ROOT / out
    out.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(out, 'w') as f:
        for pair, _names, decks, kinds, seed in tasks(pairs, offset):
            for start in (0, 1):
                s = E.new_game([list(decks[0]), list(decks[1])], seed, start)
                line = {'format': TASKS_FORMAT, 'pair': pair, 'start': start, 'game': pair * 2 + start, 'seed': seed,
                        'decks': [[label(c) for c in d] for d in decks], 'deck_kinds': kinds,
                        'deck_ids_python': [list(d) for d in decks],
                        'setup': {'decks_top_first': [[label(c) for c in p.deck] for p in s.players],
                                  'hands': [[label(c) for c in p.hand] for p in s.players],
                                  'starting': s.starting_player},
                        # planner/lockstep.py's position summary, which Game::summary mirrors: the
                        # driver checks that its deal reproduces this opening exactly.
                        'initial': summary(E, s),
                        'made_by': f'planner/rust_selfplay_data.py tasks: planner/selfplay.py tasks({pairs}, {offset}) '
                                   f'decks; Engine.new_game(decks, {seed}, {start}); SEED_BASE {SEED_BASE}'}
                f.write(json.dumps(line) + '\n')
                n += 1
    log(f'{out}: {n} games, pairs {offset}..{offset + pairs - 1}, game ids {offset * 2}..{(offset + pairs) * 2 - 1}')
    return n


# ------------------------------------------------------------------ the round-trip test
def check(records, expected):
    """Compares what this module reads from `records` with what the Rust writer meant
    (crates/planner/tests/record_roundtrip.rs writes both): arrays bit for bit, decisions
    exactly, and the arrays again after convert() and planner/valuenet.py's own loaders."""
    from planner import valuenet
    exp_dir = Path(expected)
    exp = json.loads((exp_dir / 'expected.json').read_text())
    dim = int(exp['dim'])
    want = {'X': np.frombuffer((exp_dir / 'expected-X.f32').read_bytes(), dtype='<f4').reshape(-1, dim),
            'y': np.frombuffer((exp_dir / 'expected-y.i8').read_bytes(), dtype=np.int8),
            'ended': np.frombuffer((exp_dir / 'expected-ended.i8').read_bytes(), dtype=np.int8),
            'game': np.frombuffer((exp_dir / 'expected-game.i64').read_bytes(), dtype='<i8'),
            'old': np.frombuffer((exp_dir / 'expected-old.f32').read_bytes(), dtype='<f4').reshape(-1, OLD_DIM)}
    problems = []

    def same(name, got, ref):
        got, ref = np.ascontiguousarray(got), np.ascontiguousarray(ref)
        if got.shape != ref.shape:
            problems.append(f'{name}: shape {got.shape}, expected {ref.shape}')
        elif got.dtype.kind == 'f':
            if not np.array_equal(got.view(np.uint32 if got.itemsize == 4 else np.uint64),
                                  ref.astype(got.dtype).view(np.uint32 if got.itemsize == 4 else np.uint64)):
                problems.append(f'{name}: values differ')
        elif not np.array_equal(got, ref):
            problems.append(f'{name}: values differ')

    games = list(iter_games([records]))
    if len(games) != len(exp['games']):
        problems.append(f"{len(games)} games read, {len(exp['games'])} written")
    for g, e in zip(games, exp['games']):
        for k in ('game', 'pair', 'start', 'seed', 'status', 'winner', 'turns', 'plies', 'starting_player'):
            if g.get(k) != e[k]:
                problems.append(f"game {e['game']}: {k} {g.get(k)!r}, expected {e[k]!r}")
        if g['moves'] != e['moves']:
            problems.append(f"game {e['game']}: moves differ")
        if len(g['decisions']) != len(e['decisions']):
            problems.append(f"game {e['game']}: {len(g['decisions'])} decisions, expected {len(e['decisions'])}")
        for d, de in zip(g['decisions'], e['decisions']):
            bits = np.float64(d['value']).view(np.uint64) if d['value'] is not None else None
            if (d['ply'], d['seat'], d['kind'], d['line'], d['nodes']) != (de['ply'], de['seat'], de['kind'], de['line'], de['nodes']) \
                    or bits is None or f'{int(bits):016x}' != de['value_bits']:
                problems.append(f"game {e['game']}: decision at ply {de['ply']} differs: {d} vs {de}")
            if 'x' in de:
                if 'x' not in d:
                    problems.append(f"game {e['game']}: decision at ply {de['ply']} lost its features")
                else:
                    ref = np.frombuffer(bytes.fromhex(de['x']), dtype='<f4')
                    if not np.array_equal(decode(d['x']).view(np.uint32), ref.view(np.uint32)):
                        problems.append(f"game {e['game']}: decision features at ply {de['ply']} differ")

    X, y, old, ended, game = rows(games)
    for name, got in (('X', X), ('y', y), ('old', old), ('ended', ended), ('game', game)):
        same(f'rows {name}', got, want[name])
    with tempfile.TemporaryDirectory() as tmp:
        convert([records], Path(tmp) / 'converted', chunk=2, log=lambda s: None)
        folder = Path(tmp) / 'converted'
        for how, arrays in (('valuenet.load', valuenet.load(folder)),
                            ('valuenet.load_many', valuenet.load_many([folder], exclude_pilots=('no-such-pilot',)))):
            vX, vy, vold, vended, vgame = arrays
            for name, got in (('X', vX), ('y', vy), ('old', vold), ('ended', vended), ('game', vgame)):
                same(f'{how} {name}', got, want[name])
            if vy.dtype != np.float32 or vX.dtype != np.float32 or vold.shape != (len(vy), OLD_DIM):
                problems.append(f'{how}: dtypes/shapes {vX.dtype} {vy.dtype} {vold.shape}')
        if games:                         # excluding a pilot drops exactly the games it played
            victim = games[0]['pilots'][0]
            kept = valuenet.load_many([folder], exclude_pilots=(victim,))[4]
            gone = [game_id(g) for g in games if victim in g['pilots']]
            same(f'valuenet.load_many without {victim}', kept, want['game'][~np.isin(want['game'], gone)])
        tr, va, te = valuenet.split(want['game'])
        if int(tr.sum() + va.sum() + te.sum()) != len(want['game']):
            problems.append('valuenet.split does not cover every row')
    if problems:
        print('round trip FAILED:\n  ' + '\n  '.join(problems[:20]))
        return 1
    print(f"round trip OK: {len(games)} games, {len(want['y'])} rows of {dim} features "
          f"({int((want['old'] != 0).any(axis=1).sum())} with old numbers), "
          f"{sum(len(g['decisions']) for g in games)} decisions; arrays bit for bit through rows(), "
          f"convert() + valuenet.load and valuenet.load_many")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('convert')
    c.add_argument('--records', nargs='+', required=True, help='record files or folders of *.jsonl')
    c.add_argument('--out', required=True)
    c.add_argument('--chunk', type=int, default=800, help='games per rows-NNN.npz')
    c.add_argument('--schema', help='the feature schema file the records name (default: schema.json beside each record file)')
    c.add_argument('--final-engine', help='the frozen engine commit: clears the disposable flag if every game was played '
                                          'by a clean build of it, refuses otherwise')
    c.add_argument('--forbid-seeds', nargs='*', default=[], help='LO:HI seed ranges no game may come from')
    s = sub.add_parser('summary')
    s.add_argument('--records', nargs='+', required=True)
    t = sub.add_parser('tasks', help='games for crates/planner/src/bin/selfplay.rs, set up as planner/selfplay.py does')
    t.add_argument('--pairs', type=int, required=True)
    t.add_argument('--offset', type=int, default=RUST_OFFSET, help=f'first pair (default {RUST_OFFSET:,})')
    t.add_argument('--out', required=True)
    k = sub.add_parser('check')
    k.add_argument('--records', required=True)
    k.add_argument('--expected', required=True)
    a = ap.parse_args()
    if a.cmd == 'convert':
        from planner.feature_schema import SchemaError
        ranges = [tuple(int(x) for x in r.split(':')) for r in a.forbid_seeds]
        try:
            convert(a.records, a.out, a.chunk, schema=a.schema, final_engine=a.final_engine, forbid_seeds=ranges)
        except (RecordError, SchemaError) as e:
            sys.exit(f'refusing to convert: {e}')
    elif a.cmd == 'summary':
        summary(a.records)
    elif a.cmd == 'tasks':
        make_tasks(a.pairs, a.offset, a.out)
    else:
        sys.exit(check(a.records, a.expected))


if __name__ == '__main__':
    main()
