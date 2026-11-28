"""The Rust learning pipeline on fixed decks: self-play -> rows -> a trained network -> a checkpoint,
round after round, then evaluation against the unchanged starting checkpoint and frozen opponents.

  nice -n 15 python3 -B -m planner.rust_learning init   --exp DIR [--config FILE] [options]
  nice -n 15 python3 -B -m planner.rust_learning round  --exp DIR [--arm NAME]
  nice -n 15 python3 -B -m planner.rust_learning eval   --exp DIR
  nice -n 15 python3 -B -m planner.rust_learning report --exp DIR
  python3 -B -m planner.rust_learning status --exp DIR

init writes protocol.json before anything is trained: the decks, the training and evaluation seed
ranges, the arms, the opponents and the games per comparison, the search settings (one set, for
every game, both sides), the budget (rounds, deals per round, a wall-clock cap, a disk cap), the
training settings, the metrics, the decision rule for "convincing improvement", the engine build
and the feature schema. Its sha256 goes in protocol.sha256 and in the ledger's first line; every
later step refuses to run if protocol.json changed, or if the Rust binaries changed since init.

A round, per arm: bin fixed_tasks deals the arm's training deals for that round; bin selfplay plays
them with the round's parent in both seats (the arm's latest checkpoint; with gating, its champion
unless `gating.follow` is latest); planner/rust_selfplay_data.py turns the records
into rows (schema checked: the rows must follow the protocol's schema); planner/valuenet.py's fit
trains the next network on the arm's data window (warm start from the parent checkpoint, or fresh
weights; true or shuffled outcome labels); planner/rust_weights_export.py writes the Rust network
files (schema id stamped); bin eval_games --check loads them through V4::load (schema ids must
match). The checkpoint folder holds the weights, the schema, the parent, the data folders with
their digests, the engine commit and dirty flag, the training settings, the seeds and the timings.

No selection by evaluation: evaluation never chooses a checkpoint, gates a round or feeds training.
`round` never reads eval/ or report/; the training loader refuses evaluation folders (EVAL_ONLY)
and any game dealt from the evaluation seeds. Without gating, a round always continues from the
arm's latest checkpoint. With gating (protocol `gating.enabled`), a round's network is a candidate:
it plays the arm's champion on that round's gate deals, dealt from the arm's own training seed
block (never from the evaluation seeds), and becomes the champion only when the lower end of the
deal-bootstrap interval of its score is above the gate threshold. The next round self-plays with
the champion and warm-starts from it, or with `gating.follow` = latest with the arm's latest
checkpoint, accepted or not (its games keep the training data varied; the gate still decides the
champion). The decision rule judges each arm's final champion.
Every arm keeps its own checkpoints; arms may share training deals (seed_block) so that a control
differs from the treatment only in what it is testing.

Disposable test data: unless init gets --final-engine COMMIT and the binaries were built from
exactly that commit with no uncommitted changes, the protocol, every data folder and every
checkpoint are marked disposable test data, and the report says the results cannot be read as
learning.
"""
import os

for _v in ('VECLIB_MAXIMUM_THREADS', 'OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_v, '6')          # numpy's BLAS: at most 6 threads, like the Rust workers

import argparse  # noqa: E402
import copy  # noqa: E402
import csv  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from datetime import datetime  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402

from planner import ROOT  # noqa: E402

FORMAT = 'lorcana-rust-learning-protocol/1'
CHECKPOINT_FORMAT = 'lorcana-rust-learning-checkpoint/1'
RESULT_FORMAT = 'lorcana-rust-learning-eval-result/1'
DECKS_FORMAT = 'lorcana-fixed-decks/1'
BINARIES = ('selfplay', 'eval_games', 'fixed_tasks')
NICE = 15
MAX_WORKERS = 6
HELD_OUT_DECKS = ROOT / 'planner/data/eval-decks-8.json'
V4_MODEL = ROOT / 'planner/runs/night-20261117/v4/model.npz'

# Seed and pair-id blocks. Training deals: arm seed block b, round r, deal k ->
#   seed TRAIN_SEED_BASE + b * BLOCK + r * ROUND + k, pair TRAIN_PAIR_BASE + the same offset.
# Evaluation deals: seed EVAL_SEED_BASE + k, pair EVAL_PAIR_BASE + k. Both clear of every seed the
# lab used before (Python self-play 300,000,000 + pair; benches and gates below 100,000,000).
TRAIN_SEED_BASE = 4_000_000_000
TRAIN_PAIR_BASE = 20_000_000
EVAL_SEED_BASE = 3_000_000_000
EVAL_PAIR_BASE = 10_000_000
BLOCK = 10_000_000
ROUND = 100_000
# A round's gate deals (gating): the same round slot from GATE_OFFSET on; its self-play deals stay below.
GATE_OFFSET = 50_000

ARM_PRESETS = {
    'main': {'name': 'main', 'role': 'treatment: warm start from the parent, true outcome labels',
             'init': 'warm', 'labels': 'true', 'seed': 1, 'seed_block': 0},
    'shuffled': {'name': 'shuffled', 'role': 'control: the same pipeline on shuffled outcome labels (should not improve)',
                 'init': 'warm', 'labels': 'shuffled', 'seed': 1, 'seed_block': 0},
    'scratch': {'name': 'scratch', 'role': 'variant: fresh weights every round (no warm start), true labels',
                'init': 'scratch', 'labels': 'true', 'seed': 1, 'seed_block': 0},
}
for _k in (2, 3, 4):
    ARM_PRESETS[f'rep{_k}'] = {'name': f'rep{_k}', 'role': f'replicate of main: training seed {_k}, its own deals',
                               'init': 'warm', 'labels': 'true', 'seed': _k, 'seed_block': _k}

DEFAULTS = {
    'name': None,
    'purpose': 'Does training on Rust self-play make the board score stronger than the unchanged start, on fixed decks?',
    'decks': {'source': 'output/experiments/fixed-deck-20261116/deck-bank.json', 'indices': None},
    'workers': 6,
    'search': {'width': 8, 'depth': 12, 'lethal': True, 'dedupe': True, 'quiesce': True, 'lethal_width': 32,
               'lethal_depth': 20, 'quiet_budget': 8, 'samples': 1, 'aggregate': 'mean', 'keep_looked_at': False,
               'hide_all': False, 'max_plies': 3000},
    # keep_records false: after conversion the raw Rust records (about 5x the rows) are deleted; the rows,
    # games.jsonl (every game's moves) and a manifest of the records' sha256 stay.
    'selfplay': {'deals_per_round': 2000, 'mid_turn_rate': 0.15, 'opponents': 'the arm\'s latest checkpoint in both seats',
                 'keep_records': False},
    'training': {'window': 'all', 'hidden': [128, 64], 'epochs': 60, 'batch': 512, 'lr': 3e-4, 'decay': 3e-3,
                 'drop': 0.5, 'in_drop': 0.3, 'patience': 5, 'split_seed': 0,
                 'split': 'planner/valuenet.py split: by deal pairing, 80% train / 10% validation (early stopping) / 10% test'},
    'arms': ['main', 'shuffled'],
    'budget': {'rounds': 4, 'wall_clock_seconds': 4 * 3600, 'disk_bytes': 1_500_000_000},
    # seed_offset: a later experiment's evaluation deals start this far past the first one's, so each
    # experiment is judged on deals no earlier experiment was judged on.
    'evaluation': {'deals': 250, 'opponents': ['start', 'standin', 'random'], 'calibration': True,
                   'resamples': 2000, 'bootstrap_seed': 20261118, 'level': 0.95, 'seed_offset': 0},
    # Gating: a round's network replaces the arm's champion only when it beats it on the round's gate
    # deals (training-side seeds); off by default.
    # follow: which network a round self-plays with and warm-starts from. 'champion' (the gate's winner) or
    # 'latest' (the arm's latest checkpoint, accepted or not: its games keep the data varied, while the gate
    # still decides the champion the arm hands on).
    'gating': {'enabled': False, 'deals': 1000, 'threshold': 0.5, 'follow': 'champion'},
    'decision_rule': {'treatment_arm': 'main', 'control_arm': 'shuffled', 'replicate_arms': None,
                      'threshold': 0.5, 'regression_margin': 0.05, 'max_error_rate': 0.01},
}


class ProtocolError(Exception):
    """The protocol, the build or an input does not allow this step."""


class BudgetError(ProtocolError):
    """The protocol's budget is used up."""


# ---------------------------------------------------------------------------- small helpers
def now():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def sha256_json(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text())


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, indent=1) + '\n')


def folder_digest(folder, exclude=('MANIFEST.json',)):
    """A folder's identity: sha256 of the sorted list of (relative path, bytes, sha256) of its files."""
    folder = Path(folder)
    files = [{'path': str(p.relative_to(folder)), 'bytes': p.stat().st_size, 'sha256': sha256_file(p)}
             for p in sorted(folder.rglob('*')) if p.is_file() and p.name not in exclude]
    return sha256_json(files), files


def folder_bytes(folder):
    return sum(p.stat().st_size for p in Path(folder).rglob('*') if p.is_file() and not p.is_symlink())


def deep_merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def lab_path(p):
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def ckpt_id(arm, r):
    return 'start' if r == 0 else f'{arm}/ckpt-{r:03d}'


class Experiment:
    def __init__(self, path):
        self.dir = Path(path).resolve()

    def p(self, *parts):
        return self.dir.joinpath(*parts)

    def round_dir(self, arm, r):
        return self.p('arms', arm, f'round-{r:03d}')

    def ckpt_dir(self, cid):
        if cid == 'start':
            return self.p('start')
        arm, name = cid.split('/')
        return self.p('arms', arm, name)

    def checkpoints(self, arm):
        """The arm's finished checkpoints, in order (a checkpoint is finished when checkpoint.json exists)."""
        out = []
        r = 1
        while self.p('arms', arm, f'ckpt-{r:03d}', 'checkpoint.json').exists():
            out.append(ckpt_id(arm, r))
            r += 1
        return out

    def ledger(self):
        f = self.p('ledger.jsonl')
        return [json.loads(line) for line in f.read_text().splitlines() if line.strip()] if f.exists() else []

    def log_step(self, entry):
        with open(self.p('ledger.jsonl'), 'a') as f:
            f.write(json.dumps(entry) + '\n')


def load_protocol(exp):
    """protocol.json, refusing any change since init (its sha256 against protocol.sha256 and the
    ledger's init line)."""
    pf = exp.p('protocol.json')
    if not pf.exists():
        raise ProtocolError(f'{exp.dir}: no protocol.json (run init first)')
    h = sha256_file(pf)
    stated = exp.p('protocol.sha256').read_text().split()[0] if exp.p('protocol.sha256').exists() else None
    led = exp.ledger()
    first = led[0].get('protocol_sha256') if led and led[0].get('step') == 'init' else None
    if h != stated or h != first:
        raise ProtocolError(f'{pf} changed since init (sha256 {h[:12]}, init recorded {str(first)[:12]}, '
                            f'protocol.sha256 says {str(stated)[:12]}); a protocol is fixed before the experiment starts')
    P = read_json(pf)
    if P.get('format') != FORMAT:
        raise ProtocolError(f'{pf}: format {P.get("format")!r}')
    return P, h


def check_build(P):
    """The binaries init recorded, unchanged."""
    for name, rec in P['build']['binaries'].items():
        p = Path(rec['path'])
        if not p.exists() or sha256_file(p) != rec['sha256']:
            raise ProtocolError(f'the Rust binary {p} changed or is gone since init (protocol: sha256 {rec["sha256"][:12]}); '
                                f'the protocol fixes the build')


# The pipeline's own Python sources: their sha256 go in the protocol, and every later step refuses to run
# if one changed (AGENTS.md: no edits to executable training sources during a run).
SOURCES = ('planner/rust_learning.py', 'planner/valuenet.py', 'planner/rust_selfplay_data.py', 'planner/feature_schema.py',
           'planner/rust_weights_export.py', 'planner/eval_stats.py', 'planner/encode.py', 'planner/pilot3.py')


def source_hashes():
    return {f: sha256_file(ROOT / f) for f in SOURCES}


def check_sources(P):
    now_ = source_hashes()
    changed = [f for f, h in P['code']['sha256'].items() if now_.get(f) != h]
    if changed:
        raise ProtocolError(f'pipeline sources changed since init: {changed}; finish or restart the experiment under a '
                            f'new protocol')


class Clock:
    """The wall-clock budget: every finished step's seconds (ledger) plus this one's so far."""

    def __init__(self, exp, P):
        self.cap = float(P['budget']['wall_clock_seconds'])
        self.used = sum(float(e.get('seconds', 0)) for e in exp.ledger())
        self.t0 = time.time()
        self.exp, self.disk = exp, int(P['budget']['disk_bytes'])

    def spent(self):
        return self.used + time.time() - self.t0

    def remaining(self):
        return self.cap - self.spent()

    def require(self, what):
        if self.remaining() <= 0:
            raise BudgetError(f'{what}: the wall-clock budget ({self.cap:.0f} s) is used up ({self.spent():.0f} s)')
        used = folder_bytes(self.exp.dir)
        if used > self.disk:
            raise BudgetError(f'{what}: the experiment holds {used:,} bytes, over its disk budget of {self.disk:,}')


def run_bin(P, name, args, log_path, timeout=None, capture=False):
    """A Rust binary of the protocol's build, niced, its output in log_path (or returned)."""
    path = P['build']['binaries'][name]['path']
    cmd = ['nice', '-n', str(NICE), path] + [str(a) for a in args]
    if timeout is not None and timeout <= 0:
        raise BudgetError(f'{name}: no wall-clock budget left')
    with open(log_path, 'w') as log:
        log.write('$ ' + ' '.join(cmd) + '\n')
        log.flush()
        if capture:
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=log, text=True, timeout=timeout)
        else:
            proc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=timeout)
    if proc.returncode != 0:
        tail = Path(log_path).read_text()[-2000:]
        raise RuntimeError(f'{name} failed (exit {proc.returncode}); {log_path}:\n{tail}')
    return proc.stdout if capture else None


def search_flags(S):
    f = ['--width', S['width'], '--depth', S['depth'], '--lethal-width', S['lethal_width'],
         '--lethal-depth', S['lethal_depth'], '--quiet-budget', S['quiet_budget'], '--samples', S['samples'],
         '--aggregate', S['aggregate'], '--max-plies', S['max_plies']]
    f += [x for flag, x in ((not S['lethal'], '--no-lethal'), (not S['dedupe'], '--no-dedupe'),
                            (not S['quiesce'], '--no-quiesce'), (S['keep_looked_at'], '--keep-looked-at'),
                            (S['hide_all'], '--hide-all')) if flag]
    return f


# ---------------------------------------------------------------------------- inputs
# Where the Rust planner crate is: the lab's engine-rs (a Python worktree links it to its writer's Rust
# worktree), else the planner-v4 worktree beside the lab or beside this worktree.
RUST_TREES = (ROOT / 'engine-rs', ROOT / 'worktrees/planner-v4', ROOT.parent / 'planner-v4')


def find_bin_dir(explicit=None):
    cands = [Path(explicit)] if explicit else [t / 'target/planner' for t in RUST_TREES]
    for c in cands:
        if all((c / b).exists() for b in BINARIES):
            return c.resolve()
    raise ProtocolError(f'no Rust build with {", ".join(BINARIES)} in {[str(c) for c in cands]} (pass --bin-dir)')


def find_encoder(explicit=None):
    cands = [Path(explicit)] if explicit else [t / 'crates/planner/data/encoder-v4.json' for t in RUST_TREES]
    for c in cands:
        if c.exists():
            return c.resolve()
    raise ProtocolError(f'no encoder file in {[str(c) for c in cands]} (pass --encoder)')


def build_identity(bin_dir):
    out = {}
    for b in BINARIES:
        p = Path(bin_dir) / b
        ident = subprocess.run([str(p), '--identity'], capture_output=True, text=True, check=True).stdout
        out[b] = {'path': str(p), 'sha256': sha256_file(p), 'engine': json.loads(ident)}
    engines = {json.dumps(v['engine'], sort_keys=True) for v in out.values()}
    if len(engines) != 1:
        raise ProtocolError(f'the binaries in {bin_dir} come from different builds: {sorted(engines)}')
    return out, out['selfplay']['engine']


def _deck_lists(path):
    d = read_json(path)
    if isinstance(d, dict):
        d = d['decks']
    return [list(x['deck']) if isinstance(x, dict) else list(x) for x in d]


def resolve_decks(source, indices, header):
    """Fixed decks from a deck file of the lab (card ids), as full names through the encoder file's card
    list. Refuses the held-out evaluation decks, by file and by content."""
    src = lab_path(source).resolve()
    if src == HELD_OUT_DECKS.resolve() or 'eval-decks' in src.name or 'held' in src.name.lower():
        raise ProtocolError(f'{src} holds evaluation (held-out) decks; they never enter this pipeline')
    lists = _deck_lists(src)
    held = [sorted(x) for x in _deck_lists(HELD_OUT_DECKS)] if HELD_OUT_DECKS.exists() else []
    labels = {c['id']: c['label'] for c in header['cards']}
    chosen = list(range(len(lists))) if indices is None else list(indices)
    if not chosen:
        raise ProtocolError('no decks chosen')
    decks = []
    for i in chosen:
        ids = lists[i]
        if sorted(ids) in held:
            raise ProtocolError(f'{src}#{i} is one of the held-out evaluation decks')
        missing = sorted({c for c in ids if c not in labels})
        if missing:
            raise ProtocolError(f'{src}#{i}: cards not in the encoder\'s catalog: {missing[:5]}')
        if len(ids) != 60:
            raise ProtocolError(f'{src}#{i} has {len(ids)} cards, not 60')
        decks.append({'name': f'{src.stem}-{i}', 'source': f'{src}#{i}', 'card_ids': ids,
                      'cards': [labels[c] for c in ids], 'sha256': sha256_json(sorted(ids))})
    if len({d['sha256'] for d in decks}) != len(decks):
        raise ProtocolError('a deck is chosen twice')
    return decks, sha256_file(src)


def pin_encoder(src, exp):
    """A copy of the Rust encoder tables in the experiment (so a later re-export elsewhere cannot change
    them), its schema checked, and the experiment's schema.json written from it."""
    from planner.feature_schema import FEATURES_ENCODER, FORMAT as SFORMAT, Schema, SchemaError, schema_id
    src = Path(src)
    header = read_json(src)
    sid = schema_id(header['dim'], header['names'])
    if header.get('schema_id') != sid:
        raise SchemaError(f'{src}: schema_id {header.get("schema_id")!r} is not the schema of its names ({sid})')
    bin_src = src.with_name(header['bin']['file'])
    if hashlib.sha256(bin_src.read_bytes()).hexdigest() != header['bin']['sha256']:
        raise ProtocolError(f'{bin_src}: sha256 differs from its header')
    d = exp.p('encoder')
    d.mkdir(parents=True)
    shutil.copyfile(src, d / 'encoder.json')
    shutil.copyfile(bin_src, d / header['bin']['file'])
    schema = Schema.from_dict({'format': SFORMAT, 'schema_id': sid, 'dim': header['dim'], 'names': header['names'],
                               'vocab': header['vocab'], 'features': FEATURES_ENCODER}, where=str(src))
    from planner.feature_schema import write as write_schema
    write_schema(exp.p('schema.json'), schema)
    return schema, {'file': str(d / 'encoder.json'), 'sha256': sha256_file(d / 'encoder.json'),
                    'bin_sha256': header['bin']['sha256'], 'schema_id': sid, 'copied_from': str(src),
                    'catalog_sha256': header.get('catalog_sha256')}


def make_start(model_src, exp, schema, disposable, log):
    """The starting checkpoint: a copy of the model and its schema, exported for Rust."""
    from planner.feature_schema import check_model, model_schema_path, same
    from planner.rust_weights_export import export
    from planner.valuenet import Net
    model_src = Path(model_src).resolve()
    d = exp.p('start')
    d.mkdir(parents=True)
    shutil.copyfile(model_src, d / 'model.npz')
    shutil.copyfile(model_schema_path(model_src), d / 'model.schema.json')
    net = Net.load(d / 'model.npz')
    same(schema, check_model(d / 'model.npz', net.sizes[0], net.extra), 'the start model and the encoder')
    meta = export(d / 'model.npz', d / 'net', log=log)
    ck = {'format': CHECKPOINT_FORMAT, 'id': 'start', 'arm': None, 'round': 0, 'parent': None,
          'note': 'the fixed starting point: copied unchanged, never trained here; every comparison is against it',
          'source': {'model': str(model_src), 'sha256': sha256_file(model_src)},
          'model': {'file': 'model.npz', 'sha256': sha256_file(d / 'model.npz')},
          'schema_id': schema.id, 'net': {'file': 'net', 'bin_sha256': meta['bin_sha256'], 'schema_id': meta['schema_id']},
          'disposable_test_data': disposable}
    write_json(d / 'checkpoint.json', ck)
    return ck


def train_block(seed_block, r, deals):
    off = int(seed_block) * BLOCK + int(r) * ROUND
    return {'seed_base': TRAIN_SEED_BASE + off, 'pair_base': TRAIN_PAIR_BASE + off, 'deals': int(deals)}


def eval_range_clashes(runs_dir, eval_range, exclude=None):
    """The final (not disposable) experiments under `runs_dir` whose evaluation seed range overlaps
    `eval_range`, as {folder name: range}. Only protocol.json seed ranges are read, never results."""
    out = {}
    for f in sorted(Path(runs_dir).glob('*/protocol.json')):
        if exclude is not None and f.parent.resolve() == Path(exclude).resolve():
            continue
        try:
            Q = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if Q.get('format') != FORMAT or Q.get('disposable_test_data') is not False:
            continue
        rng = ((Q.get('seeds') or {}).get('eval') or {}).get('range')
        if rng and rng[0] < eval_range[1] and eval_range[0] < rng[1]:
            out[f.parent.name] = rng
    return out


def gate_block(seed_block, r, deals):
    """The gate deals of an arm's round r: its own training seed block, past the round's self-play deals."""
    off = int(seed_block) * BLOCK + int(r) * ROUND + GATE_OFFSET
    return {'seed_base': TRAIN_SEED_BASE + off, 'pair_base': TRAIN_PAIR_BASE + off, 'deals': int(deals)}


def eval_block(deals, offset=0):
    return {'seed_base': EVAL_SEED_BASE + int(offset), 'pair_base': EVAL_PAIR_BASE + int(offset), 'deals': int(deals)}


def check_seeds(arms, rounds, deals, eval_deals, eval_offset=0, gate_deals=0):
    """Every training and gate range against the evaluation range (disjoint), and the training and gate
    ranges of different blocks and rounds against each other. Returns (self-play ranges, the evaluation
    range, gate ranges)."""
    max_deals = GATE_OFFSET if gate_deals else ROUND          # with gating, the round slot's second half holds the gate deals
    if deals > max_deals or gate_deals > ROUND - GATE_OFFSET or eval_deals > BLOCK or rounds >= BLOCK // ROUND:
        raise ProtocolError(f'at most {max_deals} deals and {ROUND - GATE_OFFSET} gate deals per round, {BLOCK} '
                            f'evaluation deals and {BLOCK // ROUND - 1} rounds')
    if int(eval_offset) < 0 or int(eval_offset) + eval_deals > BLOCK:
        raise ProtocolError(f'the evaluation seed offset must keep the evaluation deals within {BLOCK:,} of the base')
    ev = eval_block(eval_deals, eval_offset)
    ranges = {}
    for a in arms:
        if not 0 <= int(a['seed_block']) < 100:
            raise ProtocolError(f"arm {a['name']}: seed_block must be 0..99")
        for r in range(1, rounds + 1):
            ranges[(a['seed_block'], r, 'self-play')] = train_block(a['seed_block'], r, deals)
            if gate_deals:
                ranges[(a['seed_block'], r, 'gate')] = gate_block(a['seed_block'], r, gate_deals)
    spans = sorted((b['seed_base'], b['seed_base'] + b['deals'], k) for k, b in ranges.items())
    for (lo1, hi1, k1), (lo2, hi2, k2) in zip(spans, spans[1:]):
        if lo2 < hi1:
            raise ProtocolError(f'training seed blocks {k1} and {k2} overlap')
    for lo, hi, k in spans:
        if lo < ev['seed_base'] + ev['deals'] and ev['seed_base'] < hi:
            raise ProtocolError(f'training seeds {k} overlap the evaluation seeds')
        p = ranges[k]['pair_base']
        if p < ev['pair_base'] + ev['deals'] and ev['pair_base'] < p + ranges[k]['deals']:
            raise ProtocolError(f'training pair ids {k} overlap the evaluation pair ids')

    def named(kind):
        return {f'block {k[0]} round {k[1]}': [b['seed_base'], b['seed_base'] + b['deals']]
                for k, b in sorted(ranges.items()) if k[2] == kind}
    return named('self-play'), [ev['seed_base'], ev['seed_base'] + ev['deals']], named('gate')


def decision_rule(cfg):
    d = cfg['decision_rule']
    lvl = cfg['evaluation']['level']
    pct = f'{lvl:.0%}'
    reps = d['replicate_arms']
    gated = bool(cfg['gating']['enabled'])
    return {
        'parameters': d,
        'checkpoint': ("each arm's final checkpoint is its final champion: the last checkpoint its gate accepted, or "
                       "the start when its gate accepted none") if gated else
                      "each arm's final checkpoint: the one after the protocol's last round",
        'criteria': {
            'C1': f"the treatment arm's final checkpoint scores above {d['threshold']} against the start: the lower end of "
                  f"the {pct} deal-bootstrap interval is above {d['threshold']}",
            'C2': f"calibration: the start against the start, its {pct} deal-bootstrap interval contains 0.5",
            'C3': f"learning, not the pipeline: (treatment final vs start) minus (control '{d['control_arm']}' final vs "
                  f"start), paired over the same deals, has the lower end of its {pct} interval above 0",
            'C4': f"no frozen opponent regresses: against each of standin and random, (final vs it) minus (start vs it), "
                  f"paired, has the lower end of its {pct} interval above -{d['regression_margin']}",
            'C5': f"errors: at most {d['max_error_rate']:.0%} of the evaluation games of these comparisons end in an engine error",
            'C6': ('replicates: every replicate arm ' + str(reps) + f"'s final checkpoint scores above {d['threshold']} "
                   f'against the start (point estimate)') if reps else 'replicates: none declared (not part of the verdict)',
        },
        'verdict': 'CONVINCING IMPROVEMENT only if every criterion holds; otherwise NOT SHOWN. If the protocol is '
                   'disposable test data, or not every arm finished its rounds, the verdict is reported as not '
                   'interpretable / incomplete.',
        'score': 'win 1, draw 1/2, loss 0; engine errors and ply-limit games are excluded from the score and counted',
    }


def init(exp_dir, cfg, bin_dir=None, encoder=None, start_model=None, final_engine=None, log=print):
    exp = Experiment(exp_dir)
    if exp.dir.exists() and any(exp.dir.iterdir()):
        raise ProtocolError(f'{exp.dir} is not empty; an experiment starts in a new folder')
    t0 = time.time()
    cfg = deep_merge(DEFAULTS, cfg)
    arms = [copy.deepcopy(ARM_PRESETS[a]) if isinstance(a, str) else dict(a) for a in cfg['arms']]
    names = [a['name'] for a in arms]
    if len(set(names)) != len(names) or not all(n.replace('-', '').replace('_', '').isalnum() for n in names):
        raise ProtocolError(f'arm names must be unique and plain: {names}')
    for a in arms:
        if a['init'] not in ('warm', 'scratch') or a['labels'] not in ('true', 'shuffled'):
            raise ProtocolError(f"arm {a['name']}: init is warm|scratch, labels true|shuffled")
    if not 1 <= int(cfg['workers']) <= MAX_WORKERS:
        raise ProtocolError(f'workers must be 1..{MAX_WORKERS}')
    win = cfg['training']['window']
    if not (win == 'all' or (isinstance(win, int) and win >= 1)):
        raise ProtocolError('training.window is "all" or a number of rounds')
    ops = cfg['evaluation']['opponents']
    if not set(ops) <= {'start', 'standin', 'random', 'previous'}:
        raise ProtocolError(f'evaluation opponents are start, standin, random, previous: {ops}')
    rule = cfg['decision_rule']
    if rule['treatment_arm'] not in names or (rule['control_arm'] and rule['control_arm'] not in names):
        raise ProtocolError('the decision rule names an arm the protocol does not run')
    if not 0.5 <= float(rule['threshold']) < 1:
        raise ProtocolError('the decision rule\'s threshold must be in [0.5, 1): below 0.5 the start would pass')
    if rule['replicate_arms'] is None:
        rule['replicate_arms'] = [a['name'] for a in arms if a['name'].startswith('rep')]
    rounds, deals, eval_deals = int(cfg['budget']['rounds']), int(cfg['selfplay']['deals_per_round']), int(cfg['evaluation']['deals'])
    if min(rounds, deals, eval_deals) < 1:
        raise ProtocolError('rounds, deals per round and evaluation deals must each be at least 1')
    G = cfg['gating']
    if not isinstance(G['enabled'], bool) or (G['enabled'] and (int(G['deals']) < 1 or not 0 <= float(G['threshold']) < 1)):
        raise ProtocolError('gating: enabled true|false; with gating, at least 1 gate deal and a threshold in [0, 1)')
    if G.get('follow', 'champion') not in ('champion', 'latest'):
        raise ProtocolError('gating.follow is champion or latest')
    follow_latest = bool(G['enabled']) and G.get('follow') == 'latest'
    gate_deals = int(G['deals']) if G['enabled'] else 0
    eval_offset = int(cfg['evaluation']['seed_offset'])
    train_ranges, eval_range, gate_ranges = check_seeds(arms, rounds, deals, eval_deals, eval_offset, gate_deals)

    bins, engine = build_identity(find_bin_dir(bin_dir))
    if final_engine:
        if engine['commit'] != final_engine or engine['dirty'] is not False:
            raise ProtocolError(f"--final-engine {final_engine}: the binaries were built from {engine['commit']} "
                                f"(dirty {engine['dirty']}); build the frozen commit cleanly first")
        disposable = False
        # A final experiment is judged on evaluation deals no earlier final experiment was judged on.
        clash = eval_range_clashes(ROOT / 'planner' / 'runs', eval_range, exp.dir)
        if clash:
            raise ProtocolError(f'evaluation seeds {eval_range} overlap those of earlier experiments {clash}; set '
                                f'evaluation.seed_offset so this experiment is judged on fresh deals')
    else:
        disposable = True
    exp.dir.mkdir(parents=True, exist_ok=True)
    if disposable:
        (exp.p('DISPOSABLE_TEST_DATA')).write_text('Made while the rules are still being fixed (no --final-engine): '
                                                   'disposable test data. Do not read its results as learning.\n')
    schema, enc = pin_encoder(find_encoder(encoder), exp)
    header = read_json(exp.p('encoder', 'encoder.json'))
    decks, deck_file_sha = resolve_decks(cfg['decks']['source'], cfg['decks']['indices'], header)
    write_json(exp.p('decks.json'), {'format': DECKS_FORMAT, 'decks': [{'name': d['name'], 'cards': d['cards']} for d in decks]})
    start = make_start(start_model or V4_MODEL, exp, schema, disposable, log)
    # The Rust side must load the start through V4::load (schema ids of encoder and network equal).
    check = run_bin({'build': {'binaries': bins}}, 'eval_games',
                    ['--check', '--a', 'v4', '--a-net', exp.p('start', 'net'), '--encoder', enc['file'], '--b', 'standin'],
                    exp.p('start', 'rust-check.log'), capture=True)
    if json.loads(check)['a']['scorer']['schema_id'] != schema.id:
        raise ProtocolError('the Rust side reports another schema for the start')
    P = {
        'format': FORMAT,
        'name': cfg['name'] or exp.dir.name,
        'created': now(),
        'experiment_dir': str(exp.dir),
        'purpose': cfg['purpose'],
        'disposable_test_data': disposable,
        'final_engine': final_engine,
        'build': {'engine': engine, 'binaries': {k: {'path': v['path'], 'sha256': v['sha256']} for k, v in bins.items()}},
        'code': {'root': str(ROOT), 'sha256': source_hashes(),
                 'rule': 'every later step refuses to run if one of these files changed (by content)'},
        'schema': {'id': schema.id, 'dim': schema.dim, 'file': 'schema.json', 'sha256': sha256_file(exp.p('schema.json'))},
        'encoder': enc,
        'start': {'id': 'start', 'model_source': start['source'], 'model_sha256': start['model']['sha256'],
                  'net_bin_sha256': start['net']['bin_sha256'], 'schema_id': schema.id},
        'decks': {'file': 'decks.json', 'sha256': sha256_file(exp.p('decks.json')), 'source': cfg['decks']['source'],
                  'source_sha256': deck_file_sha, 'list': [{k: d[k] for k in ('name', 'source', 'sha256', 'card_ids')} for d in decks],
                  'deck_search': False,
                  'pairings': 'deal k uses the decks of pairing k mod P, P = every unordered pair i <= j, mirrors included '
                              '(crates/planner/src/tasks.rs fixed_deals); each deal played with both starting seats'},
        'seeds': {
            'train': {'rule': f'arm seed block b, round r, deal k: seed {TRAIN_SEED_BASE:,} + b*{BLOCK:,} + r*{ROUND:,} + k, '
                              f'pair id {TRAIN_PAIR_BASE:,} + the same offset', 'ranges': train_ranges},
            'eval': {'rule': f'deal k: seed {EVAL_SEED_BASE:,} + {eval_offset:,} + k, pair id {EVAL_PAIR_BASE:,} + '
                             f'{eval_offset:,} + k', 'range': eval_range, 'offset': eval_offset,
                     'pair_range': [EVAL_PAIR_BASE + eval_offset, EVAL_PAIR_BASE + eval_offset + eval_deals]},
            **({'gate': {'rule': f'arm seed block b, round r, gate deal k: seed {TRAIN_SEED_BASE:,} + b*{BLOCK:,} + '
                                 f'r*{ROUND:,} + {GATE_OFFSET:,} + k, pair id {TRAIN_PAIR_BASE:,} + the same offset '
                                 '(the arm\'s own training block, past its self-play deals)', 'ranges': gate_ranges}}
               if gate_deals else {}),
            'disjoint': 'checked at init: no training or gate seed or pair id lies in the evaluation ranges; training '
                        'and gate blocks of different rounds and seed blocks never overlap',
            'deal_streams': 'cards shuffled by Rng::new(mix64(2*seed)), the engine stream Rng::new(mix64(2*seed+1)) '
                            '(crates/planner/src/tasks.rs)',
            'pilots': 'self-play: seat s of a game seeded seed*10+s (bin selfplay); evaluation: side A mix64(2^63+2*seed), '
                      'side B mix64(2^63+2*seed+1) (bin eval_games)',
            'training': 'arm seed * 1000 + round (weights, minibatch order, dropout); shuffled labels use the same seed + 7',
        },
        'workers': int(cfg['workers']),
        'search': cfg['search'],
        'selfplay': dict(cfg['selfplay'], games_per_round=2 * deals,
                         **({'opponents': "the arm's latest checkpoint in both seats, accepted by its gate or not (gating "
                                          "with follow latest)"} if follow_latest else
                            {'opponents': "the arm's champion in both seats (gating: the last checkpoint its gate "
                                          "accepted, else the start)"} if gate_deals else {})),
        'training': cfg['training'],
        'arms': arms,
        'budget': dict(cfg['budget'], games_per_round=2 * deals, eval_games_per_comparison=4 * eval_deals,
                       gate_games_per_round=4 * gate_deals),
        'gating': dict(G, rule=(f"a round's network is a candidate: it plays the arm's champion (the start until a "
                                f"candidate is accepted) on the round's {gate_deals} gate deals, 4 games each (both "
                                f"starting seats x both sides in each seat), the protocol's search settings for both "
                                f"sides, and becomes the champion only when the lower end of the "
                                f"{float(cfg['evaluation']['level']):.0%} deal-bootstrap interval of its score is above "
                                f"{float(G['threshold'])}; "
                                + ("the next round self-plays with the arm's latest checkpoint and warm-starts from it, "
                                   "accepted or not (follow latest), so the gate decides only the champion the arm hands on. "
                                   if follow_latest else "the next round self-plays with the champion and warm-starts from it. ")
                                + "Gate games are training-side: the arm's own seed block, never the evaluation deals, and "
                                  "never rows for training") if gate_deals else 'off'),
        'evaluation': dict(cfg['evaluation'], games_per_comparison=4 * eval_deals,
                           design='each deal played 4 times: both starting seats x side A in seat 0 and in seat 1, one '
                                  'search setting for both sides (bin eval_games)',
                           checkpoints='the start and every checkpoint of every arm',
                           frozen_opponents={'start': 'the unchanged starting checkpoint',
                                             'standin': 'search::Pilot with LoreBoardScorer (lore, board, ink; not learned)',
                                             'random': 'uniform random legal moves',
                                             'previous': "the checkpoint's own parent"},
                           never_feeds='evaluation results never choose a checkpoint, gate a round or feed training'),
        'metrics': ['score (win 1, draw 1/2) against the start, standin and random, per arm and round, with Wilson and '
                    'deal-bootstrap intervals', 'paired deal-bootstrap differences against round 0 (the start) per opponent',
                    'calibration: the start against the start', 'training: train loss, validation loss and AUC at the '
                    'chosen epoch, test AUC, rows, games', 'errors, draws, unfinished games',
                    'throughput: self-play and evaluation games per hour, training seconds'],
        'decision_rule': decision_rule(cfg),
        'controls': {'identical_search_settings': 'one PlannerConfig for both sides in every evaluation game (by construction)',
                     'disjoint_eval_seeds': True, 'calibration': bool(cfg['evaluation']['calibration']),
                     'shuffled_label_arms': [a['name'] for a in arms if a['labels'] == 'shuffled'],
                     'replicates': rule['replicate_arms'],
                     'eval_games_out_of_training': 'EVAL_ONLY marker refused by planner/valuenet.py and '
                                                   'planner/rust_selfplay_data.py; lorcana-rust-eval/1 records refused; '
                                                   'evaluation seeds refused by the loader'},
        'selection': ('gated, follow latest: a round continues from the arm\'s latest checkpoint; the champion, which '
                      'the decision rule judges, changes only by the gate above (its own gate deals); no evaluation '
                      'result is read by round, gate or training') if follow_latest else
                     ('gated: a round continues from the arm\'s champion, which changes only by the gate above (its '
                      'own gate deals); no evaluation result is read by round, gate or training') if gate_deals else
                     ('none: every round continues from the arm\'s latest checkpoint; no evaluation result is read by '
                      'round or by training'),
        'made_by': 'planner/rust_learning.py',
    }
    write_json(exp.p('protocol.json'), P)
    h = sha256_file(exp.p('protocol.json'))
    exp.p('protocol.sha256').write_text(f'{h}  protocol.json\n')
    exp.log_step({'step': 'init', 'protocol_sha256': h, 'ended': now(), 'seconds': round(time.time() - t0, 2),
                  'engine': engine, 'disposable_test_data': disposable})
    log(f'{exp.dir}: protocol {h[:12]} written; schema {schema.id[:12]}; {len(decks)} decks; arms {names}; '
        f'{"DISPOSABLE test data" if disposable else "final engine " + final_engine}')
    return P


# ---------------------------------------------------------------------------- a round
def shuffled_labels(y, seed):
    """The outcome labels permuted across every row of the training window (train, validation and test
    alike): each row gets another row's label, so labels keep their overall rate and lose every link to
    the positions. Rows are permuted rather than whole games because a game-level permutation keeps each
    seat's win rate, and fixed decks reveal the seat: in the first smoke run the seat alone predicted
    game-permuted labels with AUC 0.64."""
    perm = np.random.default_rng(seed).permutation(len(y))
    y2 = y[perm].astype(y.dtype)
    return y2, {'labels': 'shuffled', 'rows': int(len(y)), 'rows_changed': int((y2 != y).sum()), 'seed': int(seed),
                'rule': 'labels permuted across the training window\'s rows (numpy default_rng(seed).permutation)'}


def winners_of(folders):
    out = {}
    for f in folders:
        for line in (Path(f) / 'games.jsonl').read_text().splitlines():
            if line.strip():
                g = json.loads(line)
                if g.get('winner') is not None:
                    out[int(g['pair']) * 2 + int(g['start'])] = int(g['winner'])
    return out


def window_rounds(window, r):
    return list(range(1, r + 1)) if window == 'all' else list(range(max(1, r - int(window) + 1), r + 1))


def gating_on(P):
    return isinstance(P.get('gating'), dict) and bool(P['gating'].get('enabled'))


def champion(exp, P, arm_name, upto=None):
    """The checkpoint an arm continues from after its first `upto` rounds (all finished rounds when None):
    without gating its latest checkpoint; with gating the latest one its gate accepted, else the start."""
    cks = exp.checkpoints(arm_name)
    if upto is not None:
        cks = cks[:upto]
    if not gating_on(P):
        return cks[-1] if cks else 'start'
    for c in reversed(cks):
        if (read_json(exp.ckpt_dir(c) / 'checkpoint.json').get('gate') or {}).get('accepted'):
            return c
    return 'start'


def round_parent(exp, P, arm_name):
    """(parent, champion) for an arm's next round. The parent is the network the round self-plays with and
    warm-starts from: the champion, or with gating and follow latest the arm's latest checkpoint (the start
    before the first). The champion is what the gate plays and what the arm hands on."""
    champ = champion(exp, P, arm_name)
    if gating_on(P) and P['gating'].get('follow', 'champion') == 'latest':
        return (exp.checkpoints(arm_name) or ['start'])[-1], champ
    return champ, champ


def run_gate(exp, P, arm, r, rd, cid, cdir, champ, clock):
    """The gate of an arm's round r (training-side): the candidate `cid` against the arm's champion on the
    round's gate deals, dealt from the arm's own seed block. It reads only the round's own gate folder,
    never eval/, and its games are never rows for training."""
    from planner import eval_stats
    G, E = P['gating'], P['evaluation']
    blk = gate_block(arm['seed_block'], r, G['deals'])
    t = time.time()
    clock.require(f"{arm['name']} round {r} gate")
    deals = rd / 'gate-deals.jsonl'
    run_bin(P, 'fixed_tasks', ['--decks', exp.p('decks.json'), '--seed-base', blk['seed_base'], '--pair-base', blk['pair_base'],
                               '--deals', blk['deals'], '--out', deals,
                               '--made-by', f"planner/rust_learning.py {P['name']} arm {arm['name']} round {r} gate"],
            rd / 'gate-deals.log', timeout=clock.remaining())
    out = rd / 'gate'
    if out.exists():
        shutil.rmtree(out)
    run_bin(P, 'eval_games', ['--tasks', deals, '--out', out, '--workers', P['workers'], '--encoder', P['encoder']['file'],
                              '--a', 'v4', '--a-net', cdir / 'net', '--name-a', cid] + side_args(exp, 'b', champ)
            + search_flags(P['search']), rd / 'gate.log', timeout=clock.remaining())
    if read_json(out / 'summary.json')['verify']['failed']:
        raise RuntimeError(f'{cid}: gate games failed their replay check ({out})')
    t_, _ = eval_stats.summarize(out, int(E['resamples']), int(E['bootstrap_seed']), float(E['level']))
    accepted = bool(t_['bootstrap'][0] > float(G['threshold']))
    return {'opponent': champ, 'deals': blk['deals'], 'games': t_['games'], 'errors': t_['errors'], 'score': t_['score'],
            'interval': t_['bootstrap'], 'level': float(E['level']), 'threshold': float(G['threshold']),
            'accepted': accepted, 'champion_after': cid if accepted else champ,
            'seeds': [blk['seed_base'], blk['seed_base'] + blk['deals']],
            'pairs': [blk['pair_base'], blk['pair_base'] + blk['deals']], 'tasks_sha256': sha256_file(deals),
            'seconds': round(time.time() - t, 2)}


def run_round(exp, P, h, arm, clock, log=print):
    from planner import rust_selfplay_data, valuenet
    from planner.feature_schema import check_model, data_schema, read as read_schema, same
    from planner.rust_weights_export import export
    name = arm['name']
    r = len(exp.checkpoints(name)) + 1
    if r > int(P['budget']['rounds']):
        log(f'{name}: all {P["budget"]["rounds"]} rounds done')
        return None
    clock.require(f'{name} round {r}')
    t_round = time.time()
    # The network this round self-plays with and warm-starts from (the champion, or with gating and follow
    # latest the arm's latest checkpoint), and the champion its candidate must beat at the gate.
    parent, champ = round_parent(exp, P, name)
    pdir = exp.ckpt_dir(parent)
    schema = read_schema(exp.p('schema.json'))
    if schema.id != P['schema']['id']:
        raise ProtocolError('schema.json no longer holds the protocol\'s schema')
    rd = exp.round_dir(name, r)
    if rd.exists():
        rd.rename(rd.with_name(f'{rd.name}.failed-{datetime.now():%Y%m%d-%H%M%S}'))
    rd.mkdir(parents=True)
    times = {}
    blk = train_block(arm['seed_block'], r, P['selfplay']['deals_per_round'])
    ev = P['seeds']['eval']['range']
    enc = P['encoder']['file']

    t = time.time()
    run_bin(P, 'fixed_tasks', ['--decks', exp.p('decks.json'), '--seed-base', blk['seed_base'], '--pair-base', blk['pair_base'],
                               '--deals', blk['deals'], '--out', rd / 'tasks.jsonl',
                               '--made-by', f'planner/rust_learning.py {P["name"]} arm {name} round {r}'],
            rd / 'tasks.log', timeout=clock.remaining())
    times['tasks'] = time.time() - t

    t = time.time()
    run_bin(P, 'selfplay', ['--tasks', rd / 'tasks.jsonl', '--out', rd / 'selfplay', '--workers', P['workers'],
                            '--scorer', 'v4', '--encoder', enc, '--net', pdir / 'net', '--name', parent,
                            '--mid-turn-rate', P['selfplay']['mid_turn_rate']] + search_flags(P['search']),
            rd / 'selfplay.log', timeout=clock.remaining())
    times['selfplay'] = time.time() - t
    sp = read_json(rd / 'selfplay' / 'summary.json')
    if sp['verify']['failed']:
        raise RuntimeError(f'{rd}: {len(sp["verify"]["failed"])} self-play games failed their replay check')

    t = time.time()
    clock.require(f'{name} round {r} convert')
    conv = rust_selfplay_data.convert([str(rd / 'selfplay')], rd / 'data', schema=str(exp.p('schema.json')),
                                      final_engine=P['final_engine'], forbid_seeds=[tuple(ev)], log=lambda s: None)
    same(schema, data_schema(rd / 'data'), f'{rd / "data"} and the protocol')
    if valuenet.disposable(rd / 'data') != P['disposable_test_data']:
        raise ProtocolError(f'{rd / "data"}: disposable flag differs from the protocol\'s')
    digest, files = folder_digest(rd / 'data')
    write_json(rd / 'data' / 'MANIFEST.json', {'digest': digest, 'files': files, 'rule': 'sha256 of the sorted '
                                               '(path, bytes, sha256) list, MANIFEST.json excluded'})
    if not P['selfplay']['keep_records']:
        rec_digest, rec_files = folder_digest(rd / 'selfplay')
        write_json(rd / 'selfplay' / 'MANIFEST.json', {'digest': rec_digest, 'files': rec_files, 'records_removed': True})
        for f in (rd / 'selfplay').glob('worker-*.jsonl'):
            f.unlink()
    times['convert'] = time.time() - t

    # Train: the arm's own data window, never anything else.
    t = time.time()
    clock.require(f'{name} round {r} training')
    T = P['training']
    window = window_rounds(T['window'], r)
    folders = [exp.round_dir(name, k) / 'data' for k in window]
    (X, y, old, ended, game), dschema = valuenet.load_many_with_schema([str(f) for f in folders], forbid_seeds=[tuple(ev)])
    same(schema, dschema, 'the training window and the protocol')
    train_seed = int(arm['seed']) * 1000 + r
    labels = {'labels': 'true'}
    y_used = y
    if arm['labels'] == 'shuffled':
        y_used, labels = shuffled_labels(y, train_seed + 7)
    tr, va, te = valuenet.split(game, seed=int(T['split_seed']))
    init_net = None
    if arm['init'] == 'warm':
        init_net = valuenet.Net.load(pdir / 'model.npz')
        same(schema, check_model(pdir / 'model.npz', init_net.sizes[0], init_net.extra), 'the parent and the protocol')
    lines = []
    net, hist = valuenet.fit(X[tr], y_used[tr], X[va], y_used[va], hidden=tuple(T['hidden']), epochs=int(T['epochs']),
                             batch=int(T['batch']), lr=float(T['lr']), decay=float(T['decay']), patience=int(T['patience']),
                             seed=train_seed, drop=float(T['drop']), in_drop=float(T['in_drop']), log=lines.append,
                             init=init_net)
    best = next(row for row in hist if row['epoch'] == net.chosen_epoch)
    p_te = net.predict(X[te])
    test = {'auc': valuenet.auc(p_te, y_used[te]), 'loss': valuenet.log_loss(p_te, y_used[te])}
    if arm['labels'] == 'shuffled':
        test['auc_true_labels'] = valuenet.auc(p_te, y[te])
    times['train'] = time.time() - t
    cid = ckpt_id(name, r)
    cdir = exp.ckpt_dir(cid)
    if cdir.exists():
        shutil.rmtree(cdir)                 # an unfinished checkpoint (no checkpoint.json) of a failed attempt
    cdir.mkdir(parents=True)
    training = {'init': arm['init'] + (f' from {parent}' if arm['init'] == 'warm' else ' (fresh He-initialised weights)'),
                'labels': labels, 'window_rounds': window, 'rows': int(len(y)), 'games': int(len(np.unique(game))),
                'split_rows': [int(tr.sum()), int(va.sum()), int(te.sum())], 'seed': train_seed,
                'settings': {k: T[k] for k in ('hidden', 'epochs', 'batch', 'lr', 'decay', 'drop', 'in_drop', 'patience', 'split_seed')},
                'history': hist, 'chosen_epoch': best['epoch'], 'epochs_run': hist[-1]['epoch'],
                'train_loss': best['train_loss'], 'val_loss': best['val_loss'], 'val_auc': best['val_auc'],
                'start_val_loss': hist[0]['val_loss'] if hist[0]['epoch'] == 0 else None,
                'start_val_auc': hist[0]['val_auc'] if hist[0]['epoch'] == 0 else None,
                'test': test, 'log': lines}
    valuenet.save_model(net, cdir / 'model.npz', schema, extra={'hidden': list(T['hidden']), 'inputs': schema.dim,
                                                                 'init': training['init'], 'labels': arm['labels'],
                                                                 'parent': parent, 'checkpoint': cid,
                                                                 'disposable_test_data': P['disposable_test_data']})
    write_json(cdir / 'model.json', training)

    t = time.time()
    meta = export(cdir / 'model.npz', cdir / 'net', log=lambda s: None)
    run_bin(P, 'eval_games', ['--check', '--a', 'v4', '--a-net', cdir / 'net', '--encoder', enc, '--b', 'standin'],
            cdir / 'rust-check.log', capture=True, timeout=clock.remaining())
    times['export'] = time.time() - t
    # Gating (training-side): the candidate against the champion on this round's own gate deals.
    gate = run_gate(exp, P, arm, r, rd, cid, cdir, champ, clock) if gating_on(P) else None
    if gate:
        times['gate'] = gate['seconds']
    times['round'] = time.time() - t_round
    data = [{'path': str(f), 'round': k, 'digest': read_json(f / 'MANIFEST.json')['digest']} for k, f in zip(window, folders)]
    engines = conv['engines']
    ck = {
        'format': CHECKPOINT_FORMAT, 'id': cid, 'arm': name, 'round': r,
        'parent': {'id': parent, 'model_sha256': sha256_file(pdir / 'model.npz')},
        'model': {'file': 'model.npz', 'sha256': sha256_file(cdir / 'model.npz')},
        'schema_id': schema.id, 'schema_file': 'model.schema.json',
        'net': {'file': 'net', 'bin_sha256': meta['bin_sha256'], 'schema_id': meta['schema_id']},
        'data': data,
        'selfplay': {'round_dir': str(rd), 'tasks_sha256': sha256_file(rd / 'tasks.jsonl'), 'games': sp['games'],
                     'completed': sp['completed'], 'draws': sp['draws'], 'errors': sp['errors'], 'unfinished': sp['unfinished'],
                     'games_per_hour': sp['games_per_hour'], 'wall_seconds': sp['wall_seconds'],
                     'rows': conv['rows'], 'seeds': [blk['seed_base'], blk['seed_base'] + blk['deals']],
                     'pairs': [blk['pair_base'], blk['pair_base'] + blk['deals']], 'pilot': parent},
        'engine': {'build': P['build']['engine'], 'records': engines},
        'training': {k: v for k, v in training.items() if k not in ('history', 'log')},
        'gate': gate,
        'timings_seconds': {k: round(v, 2) for k, v in times.items()},
        'protocol_sha256': h,
        'disposable_test_data': P['disposable_test_data'],
        'created': now(),
    }
    write_json(cdir / 'checkpoint.json', ck)
    if P['disposable_test_data']:
        (cdir / 'DISPOSABLE_TEST_DATA').write_text('A checkpoint trained while the rules are still being fixed.\n')
    exp.log_step({'step': 'round', 'arm': name, 'round': r, 'checkpoint': cid, 'protocol_sha256': h,
                  'seconds': round(time.time() - t_round, 2), 'ended': now()})
    log(f'{cid}: {sp["games"]} self-play games ({sp["games_per_hour"]:,.0f}/hour), {conv["rows"]:,} new rows, '
        f'window {window} = {len(y):,} rows; {training["init"]}, labels {arm["labels"]}; chosen epoch {best["epoch"]} '
        f'of {hist[-1]["epoch"]}, val loss {best["val_loss"]:.4f}, val AUC {best["val_auc"]:.4f}; '
        f'{times["round"]:.0f} s (self-play {times["selfplay"]:.0f}, convert {times["convert"]:.0f}, train {times["train"]:.0f})'
        + (f'; gate against {champ}: {gate["score"]:.3f} [{gate["interval"][0]:.3f}, {gate["interval"][1]:.3f}], '
           f'{"accepted" if gate["accepted"] else "rejected"}, champion {gate["champion_after"]}' if gate else ''))
    return ck


def round_cmd(exp_dir, arm_name=None, log=print):
    exp = Experiment(exp_dir)
    P, h = load_protocol(exp)
    check_build(P)
    check_sources(P)
    clock = Clock(exp, P)
    arms = [a for a in P['arms'] if arm_name in (None, a['name'])]
    if not arms:
        raise ProtocolError(f'no arm {arm_name!r} in the protocol')
    done = []
    for arm in arms:
        t = time.time()
        try:
            ck = run_round(exp, P, h, arm, clock, log)
        except Exception as e:
            # A failed attempt still spends the budget; its folder is set aside by the next attempt.
            exp.log_step({'step': 'round-failed', 'arm': arm['name'], 'protocol_sha256': h,
                          'seconds': round(time.time() - t, 2), 'error': str(e)[:2000], 'ended': now()})
            raise
        if ck:
            done.append(ck['id'])
    return done


# ---------------------------------------------------------------------------- evaluation
def all_checkpoints(exp, P):
    return ['start'] + [c for a in P['arms'] for c in exp.checkpoints(a['name'])]


def parent_of(exp, cid):
    return read_json(exp.ckpt_dir(cid) / 'checkpoint.json')['parent']['id']


def comparisons(exp, P):
    E = P['evaluation']
    out = [('start', 'start', 'calibration')] if E['calibration'] else []
    for c in all_checkpoints(exp, P):
        for o in E['opponents']:
            if o == 'start' and c != 'start':
                out.append((c, 'start', 'vs_start'))
            elif o in ('standin', 'random'):
                out.append((c, o, 'vs_frozen'))
            elif o == 'previous' and c != 'start':
                out.append((c, parent_of(exp, c), 'vs_previous'))
    return out


def cmp_id(a, b):
    return f"{a.replace('/', '.')}__vs__{b.replace('/', '.')}"


def side_args(exp, which, ident):
    if ident in ('standin', 'random'):
        return [f'--{which}', ident, f'--name-{which}', ident]
    return [f'--{which}', 'v4', f'--{which}-net', exp.ckpt_dir(ident) / 'net', f'--name-{which}', ident]


def verify_checkpoint(exp, cid):
    """The checkpoint's network and model are the ones its checkpoint.json recorded."""
    ck = read_json(exp.ckpt_dir(cid) / 'checkpoint.json')
    d = exp.ckpt_dir(cid)
    if sha256_file(d / 'model.npz') != ck['model']['sha256'] or sha256_file(d / 'net.bin') != ck['net']['bin_sha256']:
        raise ProtocolError(f'{cid}: model or network files changed since the checkpoint was written')
    return ck


def eval_cmd(exp_dir, log=print):
    from planner import eval_stats
    exp = Experiment(exp_dir)
    P, h = load_protocol(exp)
    check_build(P)
    check_sources(P)
    clock = Clock(exp, P)
    E = P['evaluation']
    ev = exp.p('eval')
    ev.mkdir(exist_ok=True)
    deals = ev / 'deals.jsonl'
    blk = eval_block(E['deals'], E.get('seed_offset', 0))
    if not deals.exists():
        run_bin(P, 'fixed_tasks', ['--decks', exp.p('decks.json'), '--seed-base', blk['seed_base'], '--pair-base',
                                   blk['pair_base'], '--deals', blk['deals'], '--out', deals,
                                   '--made-by', f'planner/rust_learning.py {P["name"]} evaluation deals'],
                ev / 'deals.log', timeout=clock.remaining())
        write_json(ev / 'deals.json', {'sha256': sha256_file(deals), 'protocol_sha256': h, **blk})
    if sha256_file(deals) != read_json(ev / 'deals.json')['sha256']:
        raise ProtocolError(f'{deals} changed since it was dealt')
    results_file = ev / 'results.jsonl'
    have = {json.loads(line)['id'] for line in results_file.read_text().splitlines() if line.strip()} if results_file.exists() else set()
    if verify_checkpoint(exp, 'start')['model']['sha256'] != P['start']['model_sha256']:
        raise ProtocolError('the start checkpoint is not the one the protocol fixed')
    ran = []
    for a, b, kind in comparisons(exp, P):
        cid = cmp_id(a, b)
        if cid in have:
            continue
        clock.require(f'evaluation {cid}')
        for c in (a, b):
            if c not in ('standin', 'random'):
                verify_checkpoint(exp, c)
        out = ev / cid
        if out.exists():
            out.rename(out.with_name(f'{out.name}.failed-{datetime.now():%Y%m%d-%H%M%S}'))
        t = time.time()
        try:
            run_bin(P, 'eval_games', ['--tasks', deals, '--out', out, '--workers', P['workers'], '--encoder', P['encoder']['file']]
                    + side_args(exp, 'a', a) + side_args(exp, 'b', b) + search_flags(P['search']),
                    ev / f'{cid}.log', timeout=clock.remaining())
        except Exception as e:
            exp.log_step({'step': 'eval-failed', 'comparison': cid, 'protocol_sha256': h,
                          'seconds': round(time.time() - t, 2), 'error': str(e)[:2000], 'ended': now()})
            raise
        seconds = time.time() - t
        run = read_json(out / 'run.json')
        for side, ident in (('a', a), ('b', b)):
            sid = (run['sides'][side].get('scorer') or {}).get('schema_id')
            if ident not in ('standin', 'random') and sid != P['schema']['id']:
                raise ProtocolError(f'{cid}: side {side} reads schema {sid}, not the protocol\'s')
        summ = read_json(out / 'summary.json')
        if summ['verify']['failed']:
            raise RuntimeError(f'{cid}: {len(summ["verify"]["failed"])} evaluation games failed their replay check')
        t_, _ = eval_stats.summarize(out, int(E['resamples']), int(E['bootstrap_seed']), float(E['level']))
        res = {'format': RESULT_FORMAT, 'id': cid, 'a': a, 'b': b, 'kind': kind, 'folder': str(out), 'tally': t_,
               'games_per_hour': summ['games_per_hour'], 'wall_seconds': summ['wall_seconds'], 'seconds': round(seconds, 2),
               'protocol_sha256': h, 'engine': run['engine'], 'created': now()}
        with open(results_file, 'a') as f:
            f.write(json.dumps(res) + '\n')
        exp.log_step({'step': 'eval', 'comparison': cid, 'protocol_sha256': h, 'seconds': round(seconds, 2), 'ended': now()})
        log(f'{cid}: {t_["games"]} games, A score {t_["score"]:.3f} (bootstrap {t_["bootstrap"][0]:.3f}-'
            f'{t_["bootstrap"][1]:.3f}), {t_["errors"]} errors, {summ["games_per_hour"]:,.0f} games/hour')
        ran.append(cid)
    return ran


# ---------------------------------------------------------------------------- report
def load_results(exp):
    f = exp.p('eval', 'results.jsonl')
    return {r['id']: r for r in (json.loads(line) for line in f.read_text().splitlines() if line.strip())} if f.exists() else {}


def report_cmd(exp_dir, log=print):
    from planner import eval_stats
    exp = Experiment(exp_dir)
    P, h = load_protocol(exp)
    E, rule = P['evaluation'], P['decision_rule']['parameters']
    res = load_results(exp)
    tables = {}

    def table(cid):
        if cid not in tables:
            tables[cid] = eval_stats.by_deal(eval_stats.load_games(res[cid]['folder']))
        return tables[cid]

    def paired(c1, c2):
        if c1 not in res or c2 not in res:
            return None
        return eval_stats.paired_difference(table(c1), table(c2), int(E['resamples']), int(E['bootstrap_seed']), float(E['level']))

    frozen = [o for o in E['opponents'] if o in ('standin', 'random')]
    curves, training_rows, champions = [], [], []
    for arm in P['arms']:
        cks = ['start'] + exp.checkpoints(arm['name'])
        for r, c in enumerate(cks):
            for opp in ['start'] + frozen:
                cid = cmp_id(c, opp)
                if cid not in res:
                    continue
                t = res[cid]['tally']
                row = {'arm': arm['name'], 'round': r, 'checkpoint': c, 'opponent': opp, 'games': t['games'],
                       'scored': t['scored'], 'wins': t['wins'], 'losses': t['losses'], 'draws': t['draws'],
                       'errors': t['errors'], 'unfinished': t['unfinished'], 'score': t['score'],
                       'wilson_lo': t['wilson'][0], 'wilson_hi': t['wilson'][1],
                       'bootstrap_lo': t['bootstrap'][0], 'bootstrap_hi': t['bootstrap'][1]}
                d = paired(cid, cmp_id('start', opp)) if r > 0 else None
                row.update(diff_vs_round0=d['difference'] if d else None, diff_lo=d['interval'][0] if d else None,
                           diff_hi=d['interval'][1] if d else None)
                curves.append(row)
            if r > 0:
                ck = read_json(exp.ckpt_dir(c) / 'checkpoint.json')
                tr = ck['training']
                training_rows.append({'arm': arm['name'], 'round': r, 'checkpoint': c, 'rows': tr['rows'], 'games': tr['games'],
                                      'init': arm['init'], 'labels': arm['labels'], 'chosen_epoch': tr['chosen_epoch'],
                                      'epochs_run': tr['epochs_run'], 'train_loss': tr['train_loss'], 'val_loss': tr['val_loss'],
                                      'val_auc': tr['val_auc'], 'start_val_auc': tr['start_val_auc'],
                                      'test_auc': tr['test']['auc'], 'test_auc_true_labels': tr['test'].get('auc_true_labels'),
                                      'selfplay_games': ck['selfplay']['games'],
                                      'selfplay_games_per_hour': ck['selfplay']['games_per_hour'],
                                      **({'parent': ck['parent']['id'], 'champion_after': champion(exp, P, arm['name'], upto=r)}
                                         if gating_on(P) else {}),
                                      **({'gate_opponent': ck['gate']['opponent'], 'gate_score': ck['gate']['score'],
                                          'gate_lo': ck['gate']['interval'][0],
                                          'gate_hi': ck['gate']['interval'][1], 'gate_accepted': ck['gate']['accepted'],
                                          'gate_games': ck['gate']['games'], 'gate_errors': ck['gate']['errors']}
                                         if ck.get('gate') else {}),
                                      **{f'{k}_seconds': v for k, v in ck['timings_seconds'].items()}})
        # The arm's champion after each round, read off the curves (the bot it would hand on).
        if gating_on(P):
            for r in range(len(cks)):
                c = champion(exp, P, arm['name'], upto=r)
                for opp in ['start'] + frozen:
                    t = (res.get(cmp_id(c, opp)) or {}).get('tally')
                    if t:
                        champions.append({'arm': arm['name'], 'round': r, 'champion': c, 'opponent': opp, 'score': t['score'],
                                          'bootstrap_lo': t['bootstrap'][0], 'bootstrap_hi': t['bootstrap'][1]})
    verdict = decide(exp, P, res, paired)
    out = exp.p('report')
    out.mkdir(exist_ok=True)
    for name, rows in (('curves.csv', curves), ('training.csv', training_rows), ('champions.csv', champions)):
        if name == 'champions.csv' and not gating_on(P):
            continue
        with open(out / name, 'w', newline='') as f:
            if rows:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
    calib = res.get(cmp_id('start', 'start'))
    evals = [r for r in res.values()]
    throughput = {
        'selfplay_games_per_hour': [t['selfplay_games_per_hour'] for t in training_rows],
        'eval_games_per_hour': [r['games_per_hour'] for r in evals],
        'train_seconds': [t['train_seconds'] for t in training_rows],
        'round_seconds': [t['round_seconds'] for t in training_rows],
        'ledger_seconds': sum(float(e.get('seconds', 0)) for e in exp.ledger()),
    }
    doc = {'protocol_sha256': h, 'name': P['name'], 'disposable_test_data': P['disposable_test_data'],
           'curves': curves, 'training': training_rows, 'champions': champions, 'calibration': calib and calib['tally'],
           'verdict': verdict, 'throughput': throughput, 'determinism': determinism(exp, P), 'created': now()}
    write_json(out / 'report.json', doc)
    chart = chart_png(out / 'curves.png', curves, P)
    (out / 'report.md').write_text(markdown(P, h, doc, chart))
    exp.log_step({'step': 'report', 'protocol_sha256': h, 'seconds': 0, 'ended': now()})
    log(f'{out / "report.md"}: verdict {verdict["verdict"]}')
    return doc


def decide(exp, P, res, paired):
    rule = P['decision_rule']['parameters']
    th, margin, max_err = rule['threshold'], rule['regression_margin'], rule['max_error_rate']
    rounds = int(P['budget']['rounds'])
    # The checkpoint each arm hands on: with gating its final champion (the start if its gate accepted none).
    final = {a['name']: champion(exp, P, a['name']) if gating_on(P) else (exp.checkpoints(a['name']) or [None])[-1]
             for a in P['arms']}
    complete = all(len(exp.checkpoints(a['name'])) == rounds for a in P['arms'])
    crit = {}
    tm, ct = rule['treatment_arm'], rule['control_arm']
    fm = final.get(tm)

    def got(cid):
        return res.get(cid, {}).get('tally')

    # An arm whose final checkpoint is the start (its gate accepted nothing) has not improved: C1, C3 and C6
    # fail for it outright instead of reading the start-against-start calibration.
    STAYED = 'the final checkpoint is the start (its gate accepted no candidate)'
    t1 = got(cmp_id(fm, 'start')) if fm and fm != 'start' else None
    crit['C1'] = {'holds': bool(t1 and t1['bootstrap'][0] > th),
                  'value': {'score': t1['score'], 'interval': t1['bootstrap']} if t1 else (STAYED if fm == 'start' else None)}
    cal = got(cmp_id('start', 'start'))
    crit['C2'] = {'holds': bool(cal and cal['bootstrap'][0] <= 0.5 <= cal['bootstrap'][1]),
                  'value': cal and {'score': cal['score'], 'interval': cal['bootstrap']}}
    fc = final.get(ct) if ct else None
    # A control that stayed at the start is compared as the start against the start (the calibration games).
    d3 = paired(cmp_id(fm, 'start'), cmp_id(fc, 'start')) if fm and fm != 'start' and fc else None
    crit['C3'] = {'holds': bool(d3 and d3['interval'][0] > 0), 'value': d3 if d3 or fm != 'start' else STAYED}
    c4 = {}
    for o in ('standin', 'random'):
        if o in P['evaluation']['opponents'] and fm:
            d = paired(cmp_id(fm, o), cmp_id('start', o))
            c4[o] = {'holds': bool(d and d['interval'][0] > -margin), 'value': d}
    crit['C4'] = {'holds': bool(c4) and all(v['holds'] for v in c4.values()), 'value': c4}
    used = [cmp_id(fm, 'start'), cmp_id('start', 'start')] + ([cmp_id(fc, 'start')] if fc else []) + \
        [cmp_id(fm, o) for o in c4] + [cmp_id('start', o) for o in c4]
    errs = sum(res[c]['tally']['errors'] for c in used if c in res)
    games = sum(res[c]['tally']['games'] for c in used if c in res)
    crit['C5'] = {'holds': games > 0 and errs / games <= max_err, 'value': {'errors': errs, 'games': games}}
    reps = rule.get('replicate_arms') or []
    if reps:
        vals = {a: got(cmp_id(final.get(a), 'start')) if final.get(a) and final.get(a) != 'start' else None for a in reps}
        crit['C6'] = {'holds': all(v and v['score'] > th for v in vals.values()),
                      'value': {a: v['score'] if v else (STAYED if final.get(a) == 'start' else None)
                                for a, v in vals.items()}}
    holds = all(c['holds'] for c in crit.values())
    if P['disposable_test_data']:
        verdict = 'NOT INTERPRETABLE: disposable test data (the rules were not frozen)'
    elif not complete:
        verdict = 'INCOMPLETE: not every arm finished its rounds'
    else:
        verdict = 'CONVINCING IMPROVEMENT' if holds else 'NOT SHOWN'
    return {'verdict': verdict, 'criteria_all_hold': holds, 'criteria': crit, 'final_checkpoints': final, 'complete': complete}


def determinism(exp, P):
    """Arms that share a seed block start from the same checkpoint on the same deals, so their round-1
    self-play games must be move for move the same (the pipeline is deterministic)."""
    by_block = {}
    for a in P['arms']:
        by_block.setdefault(a['seed_block'], []).append(a['name'])
    out = {}
    for blk, arms in by_block.items():
        files = [exp.round_dir(a, 1) / 'data' / 'games.jsonl' for a in arms]
        if len(arms) < 2 or not all(f.exists() for f in files):
            continue
        games = [{(g['pair'], g['start']): g['actions'] for g in map(json.loads, f.read_text().splitlines())} for f in files]
        same = sum(1 for k in games[0] if all(g.get(k) == games[0][k] for g in games[1:]))
        out[f'seed block {blk}: {", ".join(arms)} round 1'] = {'games': len(games[0]), 'identical_moves': same}
    return out


def chart_png(path, curves, P):
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        return None
    opps = sorted({c['opponent'] for c in curves})
    fig, axes = plt.subplots(1, len(opps), figsize=(5 * len(opps), 4), squeeze=False)
    for ax, o in zip(axes[0], opps):
        for arm in P['arms']:
            pts = sorted((c['round'], c['score'], c['bootstrap_lo'], c['bootstrap_hi']) for c in curves
                         if c['arm'] == arm['name'] and c['opponent'] == o)
            if pts:
                x, s, lo, hi = zip(*pts)
                ax.errorbar(x, s, yerr=[np.subtract(s, lo), np.subtract(hi, s)], marker='o', capsize=3, label=arm['name'])
        ax.axhline(0.5, color='grey', lw=0.8)
        ax.set_title(f'score against {o}')
        ax.set_xlabel('round')
        ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    return path


def _fmt(x, nd=3):
    return '-' if x is None or (isinstance(x, float) and np.isnan(x)) else f'{x:.{nd}f}'


def markdown(P, h, doc, chart):
    L = [f"# {P['name']}: learning report", '']
    if P['disposable_test_data']:
        L += ['**DISPOSABLE TEST DATA.** The engine was not frozen when this ran (no `--final-engine`). The numbers below '
              'exercise the pipeline; they are not evidence of learning.', '']
    v = doc['verdict']
    L += [f"Protocol `{h}` ({P['created']}); engine {P['build']['engine']['commit'][:12]} (dirty "
          f"{P['build']['engine']['dirty']}); schema `{P['schema']['id'][:12]}`; decks: "
          + ', '.join(d['name'] for d in P['decks']['list']) + '.', '',
          f"**Verdict: {v['verdict']}.** Criteria all hold: {v['criteria_all_hold']}.", '']
    for k, c in v['criteria'].items():
        L.append(f"- {k} {'holds' if c['holds'] else 'fails'}: {P['decision_rule']['criteria'][k]}. Value: "
                 f"`{json.dumps(c['value'], default=str)[:300]}`")
    L += ['', '## Scores per round (side A = the row\'s checkpoint)', '',
          '| arm | round | checkpoint | against | games | W-L-D | errors | score | Wilson 95% | deal bootstrap 95% | vs round 0 (paired) |',
          '|---|---|---|---|---|---|---|---|---|---|---|']
    for c in doc['curves']:
        d = '-' if c['diff_vs_round0'] is None else f"{c['diff_vs_round0']:+.3f} [{c['diff_lo']:+.3f}, {c['diff_hi']:+.3f}]"
        L.append(f"| {c['arm']} | {c['round']} | {c['checkpoint']} | {c['opponent']} | {c['games']} | "
                 f"{c['wins']}-{c['losses']}-{c['draws']} | {c['errors']} | {_fmt(c['score'])} | "
                 f"{_fmt(c['wilson_lo'])}-{_fmt(c['wilson_hi'])} | {_fmt(c['bootstrap_lo'])}-{_fmt(c['bootstrap_hi'])} | {d} |")
    cal = doc['calibration']
    if cal:
        # Results written before the mirror-deal seat check have no seat1_win_rate_mirror: shown as '-'.
        L += ['', f"Calibration, the start against the start: score {_fmt(cal['score'])}, deal bootstrap "
                  f"{_fmt(cal['bootstrap'][0])}-{_fmt(cal['bootstrap'][1])} over {cal['deals']} deals. Seat check: seat 1 "
                  f"won {_fmt(cal.get('seat1_win_rate_mirror'))} of {cal.get('mirror_games', '-')} decided mirror-deal games "
                  f"(the same deck in both seats); starter won {_fmt(cal['starter_win_rate'])} of decided games. A from seat 0 "
                  f"{_fmt(cal['score_from_seat_0'])}, from seat 1 {_fmt(cal['score_from_seat_1'])} over all deals: seat 0 always "
                  f"holds the lower-index deck of a pairing, so this split is deck strength as much as seat."]
    L += ['', '## Training per round', '',
          '| arm | round | init | labels | rows | games | epoch (of) | train loss | val loss | val AUC | start val AUC | test AUC | test AUC, true labels |',
          '|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    for t in doc['training']:
        L.append(f"| {t['arm']} | {t['round']} | {t['init']} | {t['labels']} | {t['rows']:,} | {t['games']:,} | "
                 f"{t['chosen_epoch']} ({t['epochs_run']}) | {_fmt(t['train_loss'], 4)} | {_fmt(t['val_loss'], 4)} | "
                 f"{_fmt(t['val_auc'], 4)} | {_fmt(t['start_val_auc'], 4)} | {_fmt(t['test_auc'], 4)} | {_fmt(t['test_auc_true_labels'], 4)} |")
    if any('gate_score' in t for t in doc['training']):
        L += ['', '## Gate per round (training-side deals; never the evaluation deals)', '',
              '| arm | round | candidate | against (champion) | games | errors | score | deal bootstrap 95% | accepted | champion after |',
              '|---|---|---|---|---|---|---|---|---|---|']
        for t in doc['training']:
            if 'gate_score' in t:
                L.append(f"| {t['arm']} | {t['round']} | {t['checkpoint']} | {t['gate_opponent']} | {t['gate_games']} | "
                         f"{t['gate_errors']} | {_fmt(t['gate_score'])} | {_fmt(t['gate_lo'])}-{_fmt(t['gate_hi'])} | "
                         f"{'yes' if t['gate_accepted'] else 'no'} | {t['champion_after']} |")
    if doc.get('champions'):
        L += ['', '## Champion after each round, on the evaluation deals', '',
              '| arm | round | champion | against | score | deal bootstrap 95% |', '|---|---|---|---|---|---|']
        L += [f"| {c['arm']} | {c['round']} | {c['champion']} | {c['opponent']} | {_fmt(c['score'])} | "
              f"{_fmt(c['bootstrap_lo'])}-{_fmt(c['bootstrap_hi'])} |" for c in doc['champions']]
    th = doc['throughput']
    L += ['', '## Throughput', '',
          f"- Self-play games per hour by round: {', '.join(f'{x:,.0f}' for x in th['selfplay_games_per_hour'])}",
          f"- Evaluation games per hour by comparison: {', '.join(f'{x:,.0f}' for x in th['eval_games_per_hour'])}",
          f"- Training seconds by round: {', '.join(f'{x:.1f}' for x in th['train_seconds'])}; whole rounds: "
          f"{', '.join(f'{x:.1f}' for x in th['round_seconds'])}",
          f"- Wall clock used by all steps: {th['ledger_seconds']:.0f} s of {P['budget']['wall_clock_seconds']} s"]
    if doc['determinism']:
        L += ['', '## Determinism', '']
        L += [f"- {k}: {v['identical_moves']} of {v['games']} games identical move for move" for k, v in doc['determinism'].items()]
    L += ['', f"Chart: {'curves.png' if chart else 'none (matplotlib is not installed)'}. Files: curves.csv, training.csv, "
              + ('champions.csv, ' if gating_on(P) else '') + 'report.json. Evaluation never fed training or chose a checkpoint'
              + (' (the gate plays its own training-side deals).' if gating_on(P) else '.'), '']
    return '\n'.join(L)


def status_cmd(exp_dir, log=print):
    exp = Experiment(exp_dir)
    P, h = load_protocol(exp)
    used = sum(float(e.get('seconds', 0)) for e in exp.ledger())
    log(f"{P['name']}: protocol {h[:12]}, {'DISPOSABLE' if P['disposable_test_data'] else 'final'}; wall clock "
        f"{used:.0f}/{P['budget']['wall_clock_seconds']} s; disk {folder_bytes(exp.dir):,}/{P['budget']['disk_bytes']:,} bytes")
    for a in P['arms']:
        log(f"  {a['name']}: {len(exp.checkpoints(a['name']))}/{P['budget']['rounds']} rounds"
            + (f"; champion {champion(exp, P, a['name'])}" if gating_on(P) else ''))
    res = load_results(exp)
    log(f'  evaluations: {len(res)} of {len(comparisons(exp, P))} comparisons done')


def config_from_args(a):
    cfg = read_json(a.config) if a.config else {}
    if a.name:
        cfg['name'] = a.name
    if a.decks:
        src, _, idx = a.decks.partition(':')
        cfg['decks'] = {'source': src, 'indices': [int(i) for i in idx.split(',')] if idx else None}
    for key, path in (('rounds', ('budget', 'rounds')), ('deals_per_round', ('selfplay', 'deals_per_round')),
                      ('eval_deals', ('evaluation', 'deals')), ('workers', ('workers',))):
        v = getattr(a, key)
        if v is not None:
            d = cfg
            for p in path[:-1]:
                d = d.setdefault(p, {})
            d[path[-1]] = v
    if a.wall_clock_hours is not None:
        cfg.setdefault('budget', {})['wall_clock_seconds'] = int(a.wall_clock_hours * 3600)
    if a.arms:
        cfg['arms'] = a.arms.split(',')
    return cfg


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    i = sub.add_parser('init')
    i.add_argument('--exp', required=True)
    i.add_argument('--config', help='JSON overrides of the defaults (rust_learning.DEFAULTS)')
    i.add_argument('--name')
    i.add_argument('--decks', help='deck file[:i,j,...] (card ids; never the held-out evaluation decks)')
    i.add_argument('--rounds', type=int)
    i.add_argument('--deals-per-round', type=int, help='self-play deals per round (2 games each)')
    i.add_argument('--eval-deals', type=int, help='evaluation deals per comparison (4 games each)')
    i.add_argument('--workers', type=int)
    i.add_argument('--wall-clock-hours', type=float)
    i.add_argument('--arms', help=f'comma list of presets: {", ".join(ARM_PRESETS)}')
    i.add_argument('--final-engine', help='the frozen engine commit; required to make non-disposable data')
    i.add_argument('--bin-dir')
    i.add_argument('--encoder')
    i.add_argument('--start-model', help=f'default {V4_MODEL.relative_to(ROOT)}')
    for name in ('round', 'eval', 'report', 'status'):
        s = sub.add_parser(name)
        s.add_argument('--exp', required=True)
        if name == 'round':
            s.add_argument('--arm')
    a = ap.parse_args()
    cur = os.nice(0)
    if cur < NICE:
        os.nice(NICE - cur)
    from planner.feature_schema import SchemaError
    from planner.rust_selfplay_data import RecordError
    from planner.valuenet import EvalDataError
    try:
        if a.cmd == 'init':
            init(a.exp, config_from_args(a), a.bin_dir, a.encoder, a.start_model, a.final_engine)
        elif a.cmd == 'round':
            round_cmd(a.exp, a.arm)
        elif a.cmd == 'eval':
            eval_cmd(a.exp)
        elif a.cmd == 'report':
            report_cmd(a.exp)
        else:
            status_cmd(a.exp)
    except (ProtocolError, SchemaError, RecordError, EvalDataError) as e:
        sys.exit(f'rust_learning {a.cmd}: refused: {e}')


if __name__ == '__main__':
    main()
