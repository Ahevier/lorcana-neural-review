"""Self-play games for the learned board score and the deck model.

Each job is a pair of games with the same two decks and the same shuffle seed, one
with each player going first. Opponents are mixed so the network does not learn one
bot's habits, but only among the project's own learned or learning planners: AGENTS.md
keeps fixed handcrafted reference pilots (the heuristic, quest-first) in evaluation only.
The first run (planner/runs/valuenet-1, November 16) broke that rule: 35% of its games
had the heuristic as a player. planner/valuenet.py --exclude-pilots heuristic drops them.
--specs adds named pilots (the overnight runner's champion and earlier champions).

Decks are never the held-out evaluation decks. Half are the project's uniform random
piles (random_legal_deck); half are "random cores": 15 to 30 distinct cards drawn
uniformly from one or two inks, with copies spread at random up to four each. That
widens the range of deck SHAPES (piles are 93% single copies) without preferring any
card, curve or archetype, which AGENTS.md rules out.

Rows recorded per game, each labeled 1 if that player went on to win:
  * every position right after a player ends their turn, from that player's side
    (the kind of position the planner scores at the end of its search);
  * a random 15% of the positions in the middle of a turn, from the active player's
    side (the planner also ranks half-finished turns while it searches).

  python3 -B -m planner.selfplay --pairs 8000 --workers 10 --out planner/runs/valuenet-1

The folder's feature schema (schema.json, planner/feature_schema.py) says which inputs the rows
hold, in which order: --schema FILE, else --vocab FILE, else the --value-model's own schema (a
model without one is refused), else the order built from the catalog. A folder that already
holds another schema, or old rows without one, is refused. Every folder is marked disposable
test data (DISPOSABLE_TEST_DATA, settings.json): the rules are still being fixed.
"""
import argparse
import json
import random
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from planner import ROOT

SEED_BASE = 300_000_000
MAIN = {'ink', 'play', 'shift', 'sing', 'begin_singing', 'quest', 'challenge', 'boost', 'move', 'activate', 'end'}
MATCHUPS = [(('tuned', 'tuned'), 0.70), (('tuned', 'default'), 0.30)]
EVALUATOR_ONLY = {'heuristic', 'quest_first'}
MID_TURN_RATE = 0.15


def specs(value_model=None, extra=None):
    tuned = json.loads((ROOT / 'planner/runs/tune-20261116-c/champion.json').read_text())
    out = {'tuned': {'kind': 'planner', 'weights': tuned}, 'default': {'kind': 'planner'},
           'fixed': {'kind': 'planner2', 'weights': tuned}}
    if value_model:              # later rounds: the bot with the learned score plays too
        out['value'] = {'kind': 'planner_value', 'model': str(value_model)}
    out.update(extra or {})
    for name, spec in out.items():
        if spec['kind'] in EVALUATOR_ONLY:
            raise ValueError(f'{name}: {spec["kind"]} is an evaluator-only reference pilot (AGENTS.md)')
    return out


def random_core_deck(E, pub, rng):
    import search
    from experiment_features import legal_deck, random_legal_deck
    colors = sorted({col for c in E.cards.values() for col in c['colors']})
    groups = [(c,) for c in colors] + [(a, b) for i, a in enumerate(colors) for b in colors[i + 1:]]
    for _ in range(60):
        group = rng.choice(groups)
        pool = sorted(search._deck_pool(E.cards, group))
        k = rng.randint(15, 30)
        if len(pool) < k:
            continue
        chosen = rng.sample(pool, k)
        counts = dict.fromkeys(chosen, 1)
        left = 60 - k
        while left:
            cid = rng.choice(chosen)
            if counts[cid] < 4:
                counts[cid] += 1
                left -= 1
        deck = sorted(cid for cid, n in counts.items() for _ in range(n))
        if not E.validate_deck(deck) and legal_deck(pub, deck):
            return deck
    return sorted(random_legal_deck(pub, rng))


def sample_deck(E, pub, rng):
    from experiment_features import random_legal_deck
    if rng.random() < 0.5:
        return sorted(random_legal_deck(pub, rng)), 'pile'
    return random_core_deck(E, pub, rng), 'core'


_STATE = {}


def _init(value_model=None, extra=None, vocab=None, schema_id=None):
    from planner import fastsim
    from planner.match import engine_and_cards
    from planner.encode import Encoder, Vocab
    from planner.feature_schema import SchemaError, schema_id as id_of
    fastsim.enable()
    E, pub = engine_and_cards()
    enc = Encoder(E, vocab=Vocab.from_dict(vocab))
    if id_of(enc.dim, enc.names) != schema_id:
        raise SchemaError(f'the worker encoder gives schema {id_of(enc.dim, enc.names)[:12]}, the folder says {schema_id}')
    _STATE.update(E=E, pub=pub, enc=enc, specs=specs(value_model, extra))


def _play(spec_pair, decks, seed, start):
    from experiment_core import GameRunner
    from planner.match import make_pilot
    from planner.pilot import TurnPlannerPilot
    E, pub = _STATE['E'], _STATE['pub']
    pilots = [make_pilot(spec_pair[i], E, pub, decks[i], seed * 10 + i) for i in (0, 1)]
    runner = GameRunner(E, [list(decks[0]), list(decks[1])], pilots, seed, starting_player=start,
                        max_actions=3000, max_turns=240, max_wall_seconds=1800, max_cpu_seconds=1800,
                        decision_wall_seconds=600)
    for p in pilots:
        if isinstance(p, TurnPlannerPilot):
            p.attach(runner)
    r = runner.run()
    return r, [a['index'] for a in runner._actions]


def _rows(decks, seed, start, actions, winner, rng):
    from experiment_core import acting_seat
    from planner.evaluation import features
    E, enc = _STATE['E'], _STATE['enc']
    s = E.new_game([list(decks[0]), list(decks[1])], seed, start)
    X, y, old, ended = [], [], [], []
    for idx in actions:
        legal = E.legal_actions(s)
        a = legal[idx]
        me = s.active
        quiet = (acting_seat(s) == me and not (s.pending or s.bag or s.selection or s.singing or s.challenge)
                 and any(x['kind'] in MAIN for x in legal))
        if quiet and a['kind'] != 'end' and rng.random() < MID_TURN_RATE:
            X.append(enc.position(s, me)); y.append(int(winner == me)); old.append(features(E, s, me)); ended.append(0)
        s = E.step(s, a, check_legal=False)
        if a['kind'] == 'end' and s.winner is None:
            X.append(enc.position(s, me)); y.append(int(winner == me)); old.append(features(E, s, me)); ended.append(1)
    return X, y, old, ended


def job(task):
    pair, (na, nb), decks, kinds, seed = task
    sp = _STATE['specs']
    out = []
    for start in (0, 1):
        t = time.time()
        r, actions = _play((sp[na], sp[nb]), decks, seed, start)
        row = {'pair': pair, 'seed': seed, 'start': start, 'pilots': [na, nb], 'deck_kinds': kinds,
               'status': r['status'], 'winner': r['winner'], 'turns': r['turns'], 'seconds': round(time.time() - t, 2)}
        if r['status'] == 'completed' and r['winner'] is not None:
            X, y, old, ended = _rows(decks, seed, start, actions, r['winner'], random.Random(seed * 2 + start))
        else:
            X, y, old, ended = [], [], [], []
        row['actions'] = actions
        out.append((row, X, y, old, ended))
    return pair, decks, out


def rows_schema(schema_file=None, vocab_file=None, value_model=None):
    """The feature schema the rows will be encoded with (see the module notes)."""
    from planner.encode import Vocab
    from planner.feature_schema import Schema, model_schema, read
    if schema_file:
        schema = read(schema_file)
    elif vocab_file:
        schema = Schema.from_vocab(json.loads(Path(vocab_file).read_text()))
    elif value_model:
        schema = model_schema(value_model)            # refuses a model without its schema
    else:
        from planner.match import engine_and_cards
        schema = Schema.from_vocab(Vocab(engine_and_cards()[0].cards))
    schema.require_vocab('the rows of planner/selfplay.py')
    return schema


def claim_folder(out, schema):
    """Writes the folder's schema.json, refusing a folder that holds another schema or rows without one,
    and marks the folder disposable test data."""
    from planner.feature_schema import SchemaError, data_schema_path, save_data_schema
    from planner.valuenet import DISPOSABLE
    out = Path(out)
    if not data_schema_path(out).exists() and (list(out.glob('rows-*.npz')) or (out / 'vocab.json').exists()):
        raise SchemaError(f'{out} holds rows without a feature schema; write these rows to a new folder')
    save_data_schema(out, schema)                       # refuses another schema already there
    (out / DISPOSABLE).write_text('Self-play rows made while the rules are still being fixed: disposable test data.\n')


def tasks(n_pairs, offset=0, mix=None):
    from planner.match import engine_and_cards
    E, pub = engine_and_cards()
    mix = mix or MATCHUPS
    names = [tuple(m) for m, _ in mix]
    weights = [w for _, w in mix]
    out = []
    for p in range(offset, offset + n_pairs):
        rng = random.Random(SEED_BASE + 7_000_000 + p)
        (da, ka), (db, kb) = sample_deck(E, pub, rng), sample_deck(E, pub, rng)
        na, nb = rng.choices(names, weights)[0]
        if rng.random() < 0.5:
            na, nb = nb, na
        out.append((p, (na, nb), [da, db], [ka, kb], SEED_BASE + p))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pairs', type=int, default=8000)
    ap.add_argument('--offset', type=int, default=0)
    ap.add_argument('--workers', type=int, default=10)
    ap.add_argument('--out', required=True)
    ap.add_argument('--chunk', type=int, default=400, help='pairs per saved chunk')
    ap.add_argument('--value-model', help='also let the learned-score planner play (name "value" in --mix)')
    ap.add_argument('--mix', help='JSON list of [[pilot_a, pilot_b], weight] pairs; default mixes tuned and default')
    ap.add_argument('--specs', help='JSON file of extra named pilot specs, e.g. {"champ": {...}}')
    ap.add_argument('--schema', help='feature schema file for the rows (planner/feature_schema.py)')
    ap.add_argument('--vocab', help="JSON input order for the rows (planner/encode.py Vocab.as_dict); default: the "
                                    "--value-model's schema, else the order built from the catalog")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    # The rows' feature schema goes in the folder (schema.json) and from there beside every model trained
    # on it (planner/valuenet.py), so a network is always fed the order it learned.
    schema = rows_schema(a.schema, a.vocab, a.value_model)
    claim_folder(out, schema)
    vocab = schema.vocab
    extra = json.loads(Path(a.specs).read_text()) if a.specs else None
    mix = json.loads(a.mix) if a.mix else None
    known = specs(a.value_model, extra)          # also refuses evaluator-only pilots
    for (na, nb), _ in (mix or MATCHUPS):
        if na not in known or nb not in known:
            raise ValueError(f'unknown pilot in --mix: {na} / {nb}')
    (out / 'settings.json').write_text(json.dumps({'pairs': a.pairs, 'offset': a.offset, 'mix': mix or MATCHUPS,
                                                   'specs': known, 'mid_turn_rate': MID_TURN_RATE,
                                                   'schema_id': schema.id, 'disposable_test_data': True}, indent=1))
    todo = tasks(a.pairs, a.offset, mix)
    t0 = time.time()
    games = open(out / 'games.jsonl', 'a')
    buf = {'X': [], 'y': [], 'old': [], 'ended': [], 'game': []}
    chunk_id = len(list(out.glob('rows-*.npz')))
    done = 0

    def flush():
        nonlocal chunk_id, buf
        if not buf['y']:
            return
        np.savez_compressed(out / f'rows-{chunk_id:03d}.npz', X=np.asarray(buf['X'], dtype=np.float32),
                            y=np.asarray(buf['y'], dtype=np.int8), old=np.asarray(buf['old'], dtype=np.float32),
                            ended=np.asarray(buf['ended'], dtype=np.int8), game=np.asarray(buf['game'], dtype=np.int64))
        chunk_id += 1
        buf = {'X': [], 'y': [], 'old': [], 'ended': [], 'game': []}

    with Pool(a.workers, initializer=_init, initargs=(a.value_model, extra, vocab, schema.id)) as pool:
        for pair, decks, results in pool.imap_unordered(job, todo, chunksize=1):
            for row, X, y, old, ended in results:
                row['decks'] = decks
                games.write(json.dumps(row) + '\n')
                gid = row['pair'] * 2 + row['start']
                buf['X'] += X; buf['y'] += y; buf['old'] += old; buf['ended'] += ended; buf['game'] += [gid] * len(y)
            done += 1
            if done % a.chunk == 0:
                flush()
                games.flush()
            if done % 50 == 0:
                rate = done / (time.time() - t0)
                print(f'{done}/{len(todo)} pairs, {rate * 7200:.0f} games/hour, eta {(len(todo) - done) / rate / 60:.0f} min',
                      flush=True)
    flush()
    games.close()
    print(f'done: {done} pairs in {(time.time() - t0) / 60:.1f} min', flush=True)


if __name__ == '__main__':
    main()
