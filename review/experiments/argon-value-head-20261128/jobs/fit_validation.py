#!/usr/bin/env python3
"""Select one frozen repair snapshot from fixed development probes, before fresh games.

This is evaluation-only bookkeeping. It does not train, edit weights, play games,
open fresh gate results, promote a checkpoint, or start a long run.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

L = Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R = L / 'planner/runs/argon-value-head-20261128'
R3 = L / 'planner/runs/argon-head-only-20261128'
PARENT_BIN_SHA256 = '90a88b4b5211901e9230e615628845f9b5102f577b05efd45e9ec03b57838aa2'
PARENT_HEADER_SHA256 = '086b1c9b021781c52b43a1105cc6d0d15ebf09288792f8acee886aad6b7e0173'
PARENT_SELECTION_SHA256 = 'da33bd3904bb2a871fed2a00ea1f46d76f0027899c96b8ce4dcaec2e3c9e326c'
PARENT_FIT_SHA256 = '8986b353345e0583a6712bb427601b52d6d26ded5ed9bb119543025be2b811df'
ORIGINAL_V6_BIN_SHA256 = 'd4f76987e6f13de6ce367c686d170a34db01aaf6488036d41773ae53aedb0dc1'
R1 = L / 'planner/runs/argon-repair-20261128'
G8_BIN_SHA256 = 'c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab'
SOURCE_LABEL_SHA='02a574eaf19d682435c5f96e876e44a49e3636094e9670f366a53f57f874925a'
CASE_SEED = 98_080_000_000
CASE_LIMIT = 192
FIXED_CASE_SHA = '881166ae341f2eafc315bc50c9bb1944fcc782f1e86460e9df8ad54679d36e6c'
FIXED_MANIFEST_SHA = 'c220fe3e009644f753deb12508ff526ec7f3a292aacfbe30b62609401ce68f1e'
CHECKPOINTS = [32, 64, 128, 256, 512, 1024]
EPS = 1e-12
MASK = (1 << 64) - 1
SETTINGS = {'sims': 64, 'cpuct': .75, 'fpu': 0.20000000298023224,
            'known_worlds': 1, 'noise': False, 'temperature_moves': 0,
            'critic': 'candidate:self', 'mulligan': 'originalG8 value:4,4,32',
            'guard_version': 'certified-winning-turn/2', 'guard_nodes': 1024,
            'guard_depth': 32, 'per_case_seed': CASE_SEED}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def load(path):
    return json.loads(Path(path).read_text())


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()


def rows(path):
    with Path(path).open() as f:
        return [json.loads(s) for s in f if s.strip()]


def artifact(path):
    p = Path(path).resolve()
    return {'path': str(p), 'sha256': sha(p)}


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def mix64(x):
    z = (x + 0x9E3779B97F4A7C15) & MASK
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
    return z ^ (z >> 31)


def seed_for(game, ply):
    return mix64(CASE_SEED ^ game ^ ((ply << 32) & MASK))


def model_identity(path, encoder):
    """Exactly the paired_pilot_effect_v2.model_identity schema operate.py uses."""
    path, encoder = Path(path).resolve(), Path(encoder).resolve()
    h = load(path)
    binary = h.get('bin')
    require(isinstance(binary, str) and Path(binary).name == binary,
            'invalid model sidecar filename')
    b = path.with_name(binary)
    require(h.get('bin_sha256') == sha(b), 'model sidecar differs from header')
    return {'net_file': str(path), 'net_sha256': sha(path), 'bin_sha256': sha(b),
            'encoder_file': str(encoder), 'encoder_sha256': sha(encoder),
            'graph_sha256': h.get('graph_sha256'), 'config': h.get('config')}


def probe_model(identity):
    return {'path': identity['net_file'], 'header_sha256': identity['net_sha256'],
            'bin_sha256': identity['bin_sha256'], 'encoder': identity['encoder_file'],
            'encoder_sha256': identity['encoder_sha256']}


def flag(argv, name, default=None):
    positions = [i for i, value in enumerate(argv) if value == name]
    if not positions:
        require(default is not None, 'missing command flag: ' + name)
        return default
    require(len(positions) == 1 and positions[0] + 1 < len(argv),
            'duplicate/missing flag value: ' + name)
    return argv[positions[0] + 1]


def same_path(a, b):
    return Path(a).resolve() == Path(b).resolve()


def pinned(command, path, why):
    path = Path(path).resolve()
    require(command['input_hashes'].get(str(path)) == sha(path), why)


def check_wrapper(folder, binary_name, run_root, required_binary=None):
    folder = Path(folder).resolve()
    result_path = folder / 'result.json'
    result = load(result_path)
    require(result.get('format') == 'lorcana-argon-native-stage/1'
            and result.get('complete') is True, 'native wrapper is incomplete')
    for key in ('deck_mutations', 'deck_search', 'promotion', 'automatic_long_run'):
        require(result.get(key) is False, 'wrapper side effect flag: ' + key)
    command_path = Path(result['command']).resolve()
    require(sha(command_path) == result.get('command_sha256'), 'wrapper command changed')
    command = load(command_path)
    require(command.get('format') == 'lorcana-argon-native-command/1', 'wrong native command format')
    for key in ('deck_mutations', 'deck_search', 'promote', 'automatic_long_run'):
        require(command.get(key) is False, 'command side effect flag: ' + key)
    argv = command.get('argv')
    require(isinstance(argv, list) and argv and all(isinstance(s, str) for s in argv),
            'invalid native argv')
    binary = Path(argv[0]).resolve()
    require(binary.name == binary_name and (same_path(binary, required_binary) if required_binary is not None else binary.parent == Path(run_root).resolve() / 'bin'),
            'wrapper ran a different native binary')
    if required_binary is not None:
        require(same_path(binary, required_binary), 'wrapper binary path changed')
    require(sha(binary) == result.get('binary_sha256'), 'wrapper binary changed')
    inputs = command.get('input_hashes')
    require(isinstance(inputs, dict) and inputs, 'wrapper lacks pinned immutable inputs')
    for name, expected in inputs.items():
        path = Path(name)
        require(path.is_absolute() and not path.is_symlink() and path.is_file()
                and sha(path) == expected, 'pinned native input changed: ' + name)
    pinned(command, binary, 'native executable was not pinned')
    for value in argv:
        path = Path(value)
        if path.is_absolute() and path.is_file():
            pinned(command, path, 'native file argument was not pinned: ' + value)
            if path.suffix == '.json':
                header = load(path)
                if isinstance(header, dict) and isinstance(header.get('bin'), str):
                    name = header['bin']
                    require(Path(name).name == name, 'unsafe model sidecar in native argv')
                    pinned(command, path.with_name(name), 'native model sidecar was not pinned')
    require(not (folder / 'FAILED.json').exists(), 'native wrapper has a failure record')
    require(result.get('stage') == command.get('stage'), 'wrapper stage differs from command')
    return {'directory': folder, 'result': result, 'command': command,
            'native': Path(flag(argv, '--out')).resolve(), 'binary_sha256': sha(binary),
            'evidence': {'wrapper_result': artifact(result_path),
                         'command': artifact(command_path), 'binary': artifact(binary)}}


def read_cases(path):
    path = Path(path).resolve()
    mp = Path(str(path) + '.manifest.json')
    manifest = load(mp)
    require(manifest.get('format') == 'lorcana-repair-development-cases/1'
            and manifest.get('complete') is True and manifest.get('case_seed') == CASE_SEED,
            'wrong fixed case manifest')
    require(manifest.get('case_file_sha256') == sha(path)
            and same_path(manifest['case_file'], path), 'fixed cases changed')
    labels = manifest.get('labels_file')
    require(isinstance(labels, str) and sha(labels) == manifest.get('labels_file_sha256'),
            'source development labels changed')
    require(sha(manifest['source_run']) == manifest.get('source_run_sha256'),
            'source data run changed')
    values = rows(path)
    require(0 < len(values) <= CASE_LIMIT and manifest.get('cases') == len(values),
            'wrong fixed case budget')
    out = {}
    seen_positions = set()
    counts = Counter()
    for c in values:
        name = c.get('case_id')
        game, ply = c.get('game'), c.get('ply')
        require(isinstance(name, str) and name and name not in out
                and type(game) is int and type(ply) is int and game >= 0 and 0 <= ply < 2**32
                and (game, ply) not in seen_positions, 'duplicate/invalid development case')
        require(c.get('format') == 'lorcana-repair-development-case/1'
                and mix64(game // 2) % 5 == 0 and c.get('validation') is True,
                'case is not original-deal development')
        require(c.get('case_seed') == seed_for(game, ply), 'case RNG seed differs')
        require(c.get('kind') in ('proof', 'verified_teacher'), 'unknown case kind')
        require(c.get('ink_pair') not in ('Amber/Sapphire', 'Amethyst/Emerald', 'Ruby/Steel'),
                'final reporting-only pair entered development selection')
        legal = c.get('legal_index')
        require(isinstance(legal, list) and sorted(legal) == list(range(len(legal))),
                'case legal mapping is not a permutation')
        accepted = c.get('acceptable_rows')
        require(isinstance(accepted, list) and accepted and len(set(accepted)) == len(accepted)
                and all(type(i) is int and 0 <= i < len(legal) for i in accepted),
                'case accepted action set invalid')
        if c['kind'] == 'verified_teacher':
            pair = c.get('compared_rows')
            require(isinstance(pair, list) and len(pair) == 2 and len(set(pair)) == 2
                    and all(type(i) is int and 0 <= i < len(legal) for i in pair)
                    and accepted == [pair[0]], 'invalid within-pair preference')
        require(all(isinstance(c.get(k), str) and len(c[k]) == 64 for k in
                    ('record_payload_sha256', 'source_cnr_payload_sha256')),
                'case lacks source payload identities')
        out[name] = c
        seen_positions.add((game, ply))
        counts[c['kind']] += 1
    require(all(n <= 96 for n in counts.values()), 'per-kind case cap exceeded')
    require(manifest.get('deck_mutations') is False and manifest.get('deck_search') is False
            and manifest.get('promotion') is False, 'case preparation scope differs')
    return values, out, manifest


def validate_row(row, case):
    for k in ('case_id', 'game', 'ply', 'kind', 'ink_pair', 'case_seed',
              'record_payload_sha256', 'source_cnr_payload_sha256'):
        require(row.get(k) == case.get(k), 'probe case identity differs: ' + k)
    require(row.get('format') == 'lorcana-value-head-development-probe/1', 'wrong self-critic probe row format')
    li = case['legal_index']
    n = len(li)
    require(row.get('legal') == n, 'probe legal count changed')
    selected, original = row.get('selected_legal_index'), row.get('unguarded_legal_index')
    require(type(selected) is int and 0 <= selected < n
            and type(original) is int and 0 <= original < n, 'probe picked an invalid action')
    accepted = [li[i] for i in case['acceptable_rows']]
    require(row.get('acceptable_legal_indices') == accepted, 'probe accepted set differs')
    if case['kind'] == 'proof':
        score, before = int(selected in accepted), int(original in accepted)
        outside, before_outside = False, False
    else:
        pair = case['compared_rows']
        require(row.get('compared_rows') == pair, 'probe compared rows changed')
        winner, loser = (li[i] for i in pair)
        score = 1 if selected == winner else -1 if selected == loser else 0
        before = 1 if original == winner else -1 if original == loser else 0
        outside, before_outside = selected not in (winner, loser), original not in (winner, loser)
    require(type(row.get('score')) is int and row['score'] == score
            and type(row.get('unguarded_score')) is int and row['unguarded_score'] == before,
            'probe score does not match its chosen actions')
    require(row.get('outside_pair_untested_neutral') is outside
            and row.get('unguarded_outside_pair_untested_neutral') is before_outside,
            'probe mislabels an outside-pair choice')
    require(row.get('gameplay_strength_claim') is False, 'development row claims gameplay strength')
    guard = row.get('guard')
    if guard is None:
        require(original == selected, 'unguarded pick differs without a guard trace')
    else:
        require(isinstance(guard, dict) and guard.get('original_pick') == original
                and guard.get('selected_pick') == selected,
                'guard trace disagrees with the selected/unguarded picks')
        wins = guard.get('winning_indices')
        require(isinstance(wins, list) and wins and len(wins) == len(set(wins))
                and all(type(i) is int and 0 <= i < n for i in wins)
                and selected in wins, 'guard trace does not certify its selected move')
        require(selected == (original if original in wins else wins[0]),
                'guard selection differs from certified guard rule')
    for representation in ('canonical_raw', 'live_raw'):
        raw = row.get(representation, {})
        metric = ('certified_set_probability_mass' if case['kind'] == 'proof'
                  else 'preferred_pair_conditional_probability')
        require(finite(raw.get(metric)) and 0 <= raw[metric] <= 1 + EPS,
                'invalid raw probability diagnostic')
        if case['kind'] == 'verified_teacher':
            a, b = raw.get('preferred_probability'), raw.get('other_pair_probability')
            require(finite(a) and finite(b) and 0 <= a <= 1 and 0 <= b <= 1 and a + b <= 1 + EPS
                    and abs(raw[metric] - a / max(a + b, 1e-300)) <= 1e-9,
                    'pair conditional probability disagrees with its probabilities')
            order = 1.0 if a > b else .5 if a == b else 0.0
            require(raw.get('preferred_pair_order') == order, 'pair ordering diagnostic differs')
            logodds = math.log(max(a, 1e-300)) - math.log(max(b, 1e-300))
            require(finite(raw.get('preferred_pair_logodds'))
                    and abs(raw['preferred_pair_logodds'] - logodds) <= 1e-9,
                    'pair log-odds diagnostic differs')


def metrics(cases, result_rows):
    pair = [r for r in result_rows.values() if r['kind'] == 'verified_teacher']
    proof = [r for r in result_rows.values() if r['kind'] == 'proof']
    probability = (sum(r['canonical_raw']['preferred_pair_conditional_probability']
                       for r in pair) / len(pair) if pair else None)
    return {'pair_cases': len(pair), 'proof_cases': len(proof),
            'guarded_pair_score_sum': sum(r['score'] for r in pair),
            'pair_conditional_probability_mean': probability,
            'unguarded_proof_score_sum': sum(r['unguarded_score'] for r in proof),
            'guarded_proof_score_sum': sum(r['score'] for r in proof),
            'pair_outside_untested_neutral': sum(r['outside_pair_untested_neutral'] for r in pair)}


def read_probe_group(folders, expected, cases_list, cases, case_path, case_manifest,
                     g8, initial, run_root, binary):
    require(bool(folders), 'a model lacks development probes')
    all_rows = {}
    common = None
    seen_shards = set()
    sources = []
    for folder in folders:
        wrapper = check_wrapper(folder, 'chain_value_head_probe', run_root, binary)
        native = wrapper['native']
        run_path, summary_path, rows_path = (native / n for n in ('run.json', 'summary.json', 'cases.jsonl'))
        run, summary = load(run_path), load(summary_path)
        require(run.get('format') == 'lorcana-value-head-development-probe/1'
                and run.get('selection_development') is True,
                'not a development-selection probe')
        require(summary.get('complete') is True and summary.get('valid') is True
                and all(summary.get(k) == 0 for k in ('errors', 'replay_failures')),
                'incomplete/invalid development probe')
        for k in ('deck_mutations', 'deck_search', 'promotion', 'automatic_long_run'):
            require(run.get(k) is False and summary.get(k) is False,
                    'development probe side effect flag differs')
        identity = run.get('identity')
        require(isinstance(identity, dict) and identity == summary.get('identity'),
                'probe run/summary identities differ')
        require(identity.get('candidate') == probe_model(expected), 'probe candidate identity differs')
        require(identity.get('critic') == identity.get('candidate'), 'probe is not using its candidate as critic')
        require(identity.get('g8') == probe_model(g8)
                and identity.get('initialization') == probe_model(initial),
                'probe G8 or initialization control changed')
        require(identity.get('case_file_sha256') == sha(case_path)
                and identity.get('case_manifest_sha256') == sha(str(case_path) + '.manifest.json'),
                'probe fixed case manifest differs')
        original = case_manifest['original_source']
        require(identity.get('original_source_run_sha256') == original['run_sha256']
                and identity.get('original_source_summary_sha256') == original['summary_sha256'],
                'probe original source differs')
        require(identity.get('settings') == SETTINGS and isinstance(identity.get('engine'), dict)
                and bool(identity['engine']), 'probe deployed settings/engine absent or changed')
        shard, shards = identity.get('shard_index'), identity.get('shards')
        require(type(shard) is int and type(shards) is int and 0 <= shard < shards
                and shard not in seen_shards, 'duplicate/invalid probe shard')
        seen_shards.add(shard)
        normalized = {k: v for k, v in identity.items()
                      if k not in ('candidate', 'critic', 'shard_index')}
        normalized['probe_binary_sha256'] = wrapper['binary_sha256']
        if common is None:
            common = normalized
        require(common == normalized, 'probe runtime/source/RNG identities differ across shards')
        argv = wrapper['command']['argv']
        require(same_path(flag(argv, '--cases'), case_path)
                and same_path(flag(argv, '--net'), expected['net_file'])
                and same_path(flag(argv, '--g8'), g8['net_file'])
                and same_path(flag(argv, '--encoder'), g8['encoder_file'])
                and same_path(flag(argv, '--original-source'), original['directory']),
                'probe command differs from reported controls/cases')
        pinned(wrapper['command'], case_path, 'probe cases not pinned')
        pinned(wrapper['command'], str(case_path) + '.manifest.json', 'probe case manifest not pinned')
        for identity_to_pin in (expected, g8, initial):
            model = Path(identity_to_pin['net_file'])
            for p in (model, model.with_name(load(model)['bin']), identity_to_pin['encoder_file']):
                pinned(wrapper['command'], p, 'probe transitive model/encoder input was not pinned')
        expected_ids = {c['case_id'] for i, c in enumerate(cases_list) if i % shards == shard}
        values = rows(rows_path)
        require(run.get('expected_cases') == len(expected_ids)
                and summary.get('expected_cases') == len(expected_ids)
                and summary.get('completed_cases') == len(expected_ids)
                and len(values) == len(expected_ids), 'probe shard has missing/extra cases')
        seen = set()
        for row in values:
            name = row.get('case_id')
            require(name in expected_ids and name not in seen and name not in all_rows,
                    'duplicate/extra probe case row')
            validate_row(row, cases[name])
            seen.add(name)
            all_rows[name] = row
        require(seen == expected_ids, 'probe shard case set differs')
        sources.append({**wrapper['evidence'], 'native_run': artifact(run_path),
                        'native_summary': artifact(summary_path), 'native_cases': artifact(rows_path)})
    require(common is not None and seen_shards == set(range(common['shards'])),
            'not all declared probe shards are present')
    require(set(all_rows) == set(cases), 'probe union does not cover every fixed case')
    # Models can use different numbers of disjoint shards. That is execution
    # scheduling only; their union and each case seed must still be identical.
    common.pop('shards')
    return {'identity': expected, 'common': common, 'rows': all_rows,
            'metrics': metrics(cases, all_rows), 'evidence': sources}


def require_data_pins(command, source):
    directory = Path(source['directory'])
    for name, expected in (('run.json', source['run_sha256']),
                           ('summary.json', source['summary_sha256'])):
        p = directory / name
        require(sha(p) == expected, 'fit source metadata changed: ' + name)
        pinned(command, p, 'fit source metadata was not pinned: ' + name)
    run = load(directory / 'run.json'); summary = load(directory / 'summary.json')
    require(run.get('format') == 'lorcana-full-policy-data/1' and run.get('complete') is True
            and summary.get('format') == 'lorcana-full-policy-data/1' and summary.get('complete') is True
            and summary.get('valid') is True, 'full-policy fit data contract differs')
    paths = [source['tasks'], source['labels_file']['path']]
    for item in source['record_files']:
        require(sha(item['path']) == item['sha256'], 'fit source record changed')
        paths.append(item['path'])
    require(sha(source['tasks']) == source['tasks_sha256'], 'fit tasks changed')
    require(sha(source['labels_file']['path']) == source['labels_file']['sha256'],
            'fit semantic labels changed')
    for p in paths:
        pinned(command, p, 'fit transitive data/label input was not pinned: ' + str(p))

    sd = source.get('source_data', {})
    directory = Path(sd.get('directory', ''))
    for name, key in [('run.json', 'run_sha256'), ('summary.json', 'summary_sha256')]:
        p = directory / name
        require(sha(p) == sd.get(key), 'original V6 source changed')
        pinned(command, p, 'original V6 source was not pinned')
    old_summary = load(directory / 'summary.json')
    require(old_summary['record_files'] == source['record_files'], 'full policy rewrote original CNR')
    old_labels = old_summary['labels_file']
    require(sha(old_labels['path']) == sd.get('labels_sha256') == old_labels['sha256'], 'original labels changed')
    pinned(command, old_labels['path'], 'original labels were not pinned')
    for shard in source.get('shard_inputs', []):
        for name, key in [('PLAN.json', 'plan_sha256'), ('summary.json', 'summary_sha256')]:
            p = Path(shard['directory']) / name
            require(sha(p) == shard[key], 'teacher shard metadata changed')
            pinned(command, p, 'teacher shard metadata was not pinned')
        if 'labels_file' in shard:
            f = shard['labels_file']
            require(sha(f['path']) == f['sha256'], 'teacher shard labels changed')
            pinned(command, f['path'], 'teacher shard labels were not pinned')

VALUE_ARRAYS = ['wv', 'bv']
ALL_ARRAYS = ['eh','ea','wa','ba','wc','bc','we','be','wknown','bknown','wpend','bpend','wpick','bpick','w1','b1','w2','b2','wv','bv','um','uh','bp','wp','everb','equant','epos','ebranch','ws','bs','erole','eattr','evalue','wl','bl','efull']
FROZEN_ARRAYS = [x for x in ALL_ARRAYS if x not in VALUE_ARRAYS]
HASH_ORDER = 'ALL_ARRAYS excluding wv,bv; native array index order; each f32.to_bits().to_le_bytes(); empty arrays contribute zero bytes'

def frozen_file_state(path):
    """Independent serialization check; no matrix math, inference or decoding floats.

    Files transpose matrix storage relative to native Layout. Their concatenated
    hash need not equal the native fit-report hash. Comparing every frozen file
    array byte-for-byte independently verifies the same immutable tensors.
    """
    path = Path(path).resolve(); h = load(path); arrays = h.get('arrays')
    require(isinstance(arrays, dict) and set(arrays) <= set(ALL_ARRAYS), 'model array map missing/unknown')
    blob = path.with_name(h['bin']).read_bytes()
    require(len(blob) % 4 == 0 and sha(path.with_name(h['bin'])) == h['bin_sha256'], 'model array bytes changed')
    chunks = {}; intervals = []
    for name, item in arrays.items():
        require(isinstance(item, list) and len(item) == 2 and all(type(x) is int and x >= 0 for x in item), 'bad array offset/count')
        off, count = item
        require((off+count)*4 <= len(blob), 'array exceeds checkpoint')
        chunks[name] = blob[off*4:(off+count)*4]
        if count: intervals.append((off, off+count))
    cursor = 0
    for lo, hi in sorted(intervals):
        require(lo == cursor, 'overlapping/gapped model arrays'); cursor = hi
    require(cursor*4 == len(blob), 'model arrays do not cover checkpoint')
    require(all(len(chunks.get(name,b'')) > 0 for name in VALUE_ARRAYS), 'value arrays missing')
    frozen = {name: chunks.get(name,b'') for name in FROZEN_ARRAYS}
    return {'chunks': frozen, 'frozen_parameters': sum(map(len,frozen.values()))//4,
            'trainable_parameters': sum(len(chunks[x]) for x in VALUE_ARRAYS)//4,
            'serialized_frozen_sha256': hashlib.sha256(b''.join(frozen.values())).hexdigest()}

def validate_freeze_report(value, baseline, actual):
    require(value.get('trainable_arrays') == VALUE_ARRAYS and value.get('frozen_arrays') == FROZEN_ARRAYS
            and value.get('trainable_parameters') == actual['trainable_parameters']
            and value.get('frozen_parameters') == actual['frozen_parameters']
            and value.get('hash_order') == HASH_ORDER and value.get('matches_baseline') is True,
            'frozen-array names/counts/bitwise status differ')
    digest = baseline.get('baseline_frozen_sha256')
    require(isinstance(digest,str) and len(digest)==64 and all(c in '0123456789abcdef' for c in digest)
            and value.get('baseline_frozen_sha256') == digest and value.get('current_frozen_sha256') == digest,
            'frozen native-bit hash differs from initialization')


def parent_lineage(path, encoder):
    """Bind the exact selected R3 archive without importing its failed gate data."""
    path = Path(path).resolve()
    require(same_path(path, R3 / 'analysis/selected-candidate.json') and sha(path) == PARENT_SELECTION_SHA256,
            'parent selection path/hash differs')
    selected = load(path)
    require(selected.get('format') == 'lorcana-argon-head-only-game-selection/1'
            and selected.get('complete') is True and selected.get('valid') is True
            and selected.get('status') == 'selected' and selected.get('selected_step') == 1024
            and selected.get('decision_before_fresh_gate') is True, 'parent is not selected R3 step1024')
    parent = selected.get('candidate', {})
    require(parent.get('bin_sha256') == PARENT_BIN_SHA256 and parent.get('net_sha256') == PARENT_HEADER_SHA256,
            'parent checkpoint differs from exact R3 selected weights')
    actual = model_identity(parent['net_file'], encoder)
    require(actual == parent, 'parent model/encoder identity changed')
    require(same_path(parent['net_file'], R3 / 'outputs/fit-001/snapshots/step-1024/net.json'),
            'parent archive location differs')
    matches = [c for c in selected.get('candidates', []) if c.get('step') == 1024]
    require(len(matches) == 1 and matches[0].get('identity') == parent
            and matches[0].get('eligibility', {}).get('eligible') is True,
            'selected parent is not its eligible archived candidate')
    fit_artifact = selected.get('fit', {}).get('result', {})
    fit_path = Path(fit_artifact['path']).resolve()
    require(same_path(fit_path, R3 / 'outputs/fit-001/result.json')
            and sha(fit_path) == fit_artifact.get('sha256') == PARENT_FIT_SHA256, 'parent fit artifact changed')
    fit = load(fit_path)
    require(fit.get('format') == 'lorcana-full-policy-head-fit/1' and fit.get('complete') is True
            and fit.get('trainable_arrays') == ['um', 'uh', 'bp', 'wp']
            and fit.get('nonpolicy_arrays_bitwise_unchanged') is True
            and fit.get('parameter_freeze', {}).get('matches_baseline') is True,
            'parent is not the completed policy-head-only lineage')
    archives = [a for a in fit.get('admissible_snapshots', []) if a.get('step') == 1024]
    require(len(archives) == 1 and same_path(archives[0]['path'], parent['net_file'])
            and archives[0].get('header_sha256') == parent['net_sha256']
            and archives[0].get('bin_sha256') == parent['bin_sha256'], 'parent archive was not admissible')
    original_init = fit.get('recipe', {}).get('initialization', {})
    require(original_init.get('bin_sha256') == ORIGINAL_V6_BIN_SHA256,
            'R3 parent did not start from unchanged original V6 initialization')
    source = fit.get('recipe', {}).get('source', {})
    require(source.get('labels_file', {}).get('sha256') == SOURCE_LABEL_SHA,
            'parent source labels differ from unchanged R2 labels')
    evidence = [selected['fit'][k] for k in ('binary', 'command', 'wrapper_result')]
    evidence += [selected[k] for k in ('selection_source', 'selection_protocol', 'case_file',
                                     'case_manifest', 'development_tasks', 'development_manifest')]
    for item in evidence:
        require(sha(item['path']) == item['sha256'], 'parent transitive artifact changed')
    return {'identity': parent, 'selection': artifact(path), 'fit': artifact(fit_path),
            'source': source, 'initialization': original_init, 'artifacts': evidence}


def pin_parent(command, lineage):
    for item in (lineage['selection'], lineage['fit'], *lineage['artifacts']):
        pinned(command, item['path'], 'parent selection/fit not pinned through value fitting')
    parent = Path(lineage['identity']['net_file'])
    for p in (parent, parent.with_name(load(parent)['bin'])):
        pinned(command, p, 'exact selected R3 parent weights not pinned')


def value_recipe(recipe):
    require(recipe.get('format') == 'lorcana-value-head-fit-plan/1'
            and recipe.get('move_contract') == 'role-participants/6'
            and recipe.get('steps_maximum') == 1024 and recipe.get('batch') == 128
            and recipe.get('learning_rate') == .0001 and recipe.get('threads') == 2
            and recipe.get('checkpoints') == CHECKPOINTS
            and recipe.get('trainable_arrays') == VALUE_ARRAYS
            and recipe.get('effective_loss') == 'value_mse_only'
            and recipe.get('policy_gradients_to_trainable_arrays') is False
            and recipe.get('q_weight') == 1 and recipe.get('value_weight') == 1
            and recipe.get('deck_mutations') is False and recipe.get('deck_search') is False,
            'value-head fit budget/effective loss/scope differs')
    require(recipe.get('target_rule') == 'full_teacher=mean4 root_value;proof=+1;mover perspective;no carrier root_value/z',
            'value fit target rule differs')
    require(recipe.get('policy_target_rule') == 'exact original R2 .95 teacher+.05 original V6; proof original V6 conditioned on all certified wins; constant diagnostic CE only',
            'constant policy CE changed its original R2 reference')


def value_metrics(value):
    require(isinstance(value, dict) and set(value) == {'proof', 'full_teacher'}, 'value cohorts missing')
    for cohort in value.values():
        require(type(cohort.get('records')) is int and cohort['records'] >= 0, 'invalid value cohort count')
        if cohort['records']:
            require(all(finite(cohort.get(k)) for k in ('value_mse', 'value_rmse', 'value_mae',
                    'prediction_mean', 'target_mean', 'max_abs_logit_difference'))
                    and cohort['value_mse'] >= 0 and cohort['value_rmse'] >= 0 and cohort['value_mae'] >= 0
                    and cohort.get('raw_policy_mismatched_records') == 0
                    and cohort['max_abs_logit_difference'] == 0, 'nonfinite value metrics or changed raw policy')


def runtime_core_binding(path, game_runtime=None, probe_common=None, graph_sha256=None, command=None):
    """Prove the exact two builds share their core; retain both actual IDs."""
    path = Path(path).resolve()
    require(same_path(path, R / 'inputs/core-runtime-binding.json'), 'unexpected core binding path')
    data = load(path); inputs = {path}
    require(data.get('format') == 'lorcana-value-head-core-runtime-binding/1'
            and data.get('complete') is True and data.get('valid') is True
            and data.get('allowed_engine_differences') == ['commit', 'dirty'], 'incomplete/different core binding')

    def reference(value):
        p = Path(value['path'])
        require(p.is_absolute() and p.is_file() and not p.is_symlink()
                and sha(p) == value['sha256'], 'changed core binding reference: ' + str(p))
        p = p.resolve(); inputs.add(p); return p

    game = data['game_runtime']; probe = data['probe_runtime']
    require(same_path(reference(game), R1 / 'bin/eval_games')
            and same_path(reference(probe), R / 'bin/chain_value_head_probe'), 'core binding uses different binaries')
    old_engine, new_engine = game['engine'], probe['engine']
    require(isinstance(old_engine, dict) and isinstance(new_engine, dict)
            and set(old_engine) == set(new_engine)
            and all(old_engine[k] == new_engine[k] for k in old_engine if k not in ('commit', 'dirty'))
            and all(isinstance(old_engine.get(k), str) and old_engine[k] for k in ('crate', 'rustc', 'profile')),
            'core builds differ beyond Git metadata (crate/compiler/profile)')
    for engine in (old_engine, new_engine):
        require(type(engine.get('dirty')) is bool and isinstance(engine.get('commit'), str)
                and len(engine['commit']) == 40, 'invalid actual core build identity')
    require(load(reference(game['run'])).get('engine') == old_engine
            and load(reference(probe['run'])).get('identity', {}).get('engine') == new_engine,
            'declared engine labels differ from their unchanged raw runtime records')
    if game_runtime is not None:
        require(game_runtime.get('engine') == old_engine
                and game_runtime.get('binary_sha256') == game['sha256']
                and game_runtime.get('critic_mode') == 'candidate:self', 'actual gameplay runtime differs from binding')
    if probe_common is not None:
        require(probe_common.get('engine') == new_engine
                and probe_common.get('probe_binary_sha256') == probe['sha256']
                and probe_common.get('settings') == SETTINGS, 'actual probe runtime/critic differs from binding')

    manifests = []
    for name in ('game_source_manifest', 'probe_source_manifest'):
        item = data[name]; manifest = load(reference(item)); mapping = {}
        for entry in manifest.get('files', []):
            relative = entry.get('file')
            require(isinstance(relative, str) and relative and not Path(relative).is_absolute()
                    and '..' not in Path(relative).parts and relative not in mapping, 'invalid/duplicate core manifest entry')
            mapping[relative] = entry['sha256']
        require(mapping, 'empty core source manifest')
        manifests.append((Path(item['source_root']).resolve(), mapping))
    (old_root, old_files), (new_root, new_files) = manifests
    seen = set()
    for entry in data.get('source_files', []):
        relative = entry.get('file')
        require(relative in old_files and relative not in seen
                and entry.get('sha256') == old_files[relative] == new_files.get(relative),
                'core source bytes differ or coverage is duplicated')
        for key, root in (('game_path', old_root), ('probe_path', new_root)):
            p = Path(entry[key])
            require(same_path(p, root / relative), 'core source path escaped its frozen source root')
            reference({'path': str(p), 'sha256': entry['sha256']})
        seen.add(relative)
    require(seen == set(old_files), 'core binding omitted frozen game-source files')
    require(any(p.startswith('crates/engine/src/') for p in seen)
            and 'crates/planner/src/az.rs' in seen
            and any(p.startswith('crates/planner/src/cardnet/') for p in seen), 'core binding lacks engine/search/cardnet coverage')
    reviewed_source = reference(data['probe_source'])
    relative_probe = 'crates/planner/src/bin/chain_value_head_probe.rs'
    require(same_path(reviewed_source, new_root / relative_probe)
            and data['probe_source']['sha256'] == new_files.get(relative_probe), 'reviewed self-critic probe source differs')
    build = load(reference(data['probe_build_result']))
    require(build.get('complete') is True and build.get('training_updates') == 0
            and same_path(build.get('source_manifest', ''), data['probe_source_manifest']['path'])
            and build.get('source_manifest_sha256') == data['probe_source_manifest']['sha256']
            and any(same_path(x.get('path', ''), probe['path']) and x.get('sha256') == probe['sha256']
                    for x in build.get('binaries', [])), 'probe binary/build/source manifest binding differs')

    encoder = reference(data['encoder']); models = {}; by_hash = {}
    expected = {G8_BIN_SHA256, PARENT_BIN_SHA256, ORIGINAL_V6_BIN_SHA256}
    for item in data.get('models', []):
        header_path = reference({'path': item['path'], 'sha256': item['header_sha256']})
        header = load(header_path); binary = reference({'path': item['bin_path'], 'sha256': item['bin_sha256']})
        require(isinstance(header.get('bin'), str) and Path(header['bin']).name == header['bin']
                and same_path(binary, header_path.with_name(header['bin']))
                and header.get('bin_sha256') == item['bin_sha256']
                and header.get('graph_sha256') == item['graph_sha256'], 'core binding model/graph mismatch')
        require(item['bin_sha256'] not in by_hash, 'duplicate core binding control model')
        identity = model_identity(header_path, encoder); models[item.get('role')] = identity; by_hash[item['bin_sha256']] = identity
    require(set(by_hash) == expected, 'core binding did not bind G8, originalV6 and exact R3 parent')
    graphs = {x['graph_sha256'] for x in by_hash.values()}
    require(len(graphs) == 1 and (graph_sha256 is None or graph_sha256 in graphs), 'core graph differs between runtime controls')
    tags = set(); control_models = set()
    for control in data.get('controls', []):
        tag = control.get('tag'); require(tag not in tags, 'duplicate pre-fit control binding'); tags.add(tag)
        run = load(reference(control['run'])); summary = load(reference(control['summary']))
        wrapper = load(reference(control['wrapper'])); identity = run.get('identity', {})
        current = identity.get('candidate', {}); digest = current.get('bin_sha256')
        control_models.add(digest)
        require(digest in (G8_BIN_SHA256, PARENT_BIN_SHA256)
                and current == probe_model(by_hash[digest]) and identity.get('critic') == current
                and identity.get('engine') == new_engine and identity.get('settings') == SETTINGS
                and run.get('format') == 'lorcana-value-head-development-probe/1'
                and summary.get('format') == run['format'] and summary.get('identity') == identity
                and summary.get('complete') is True and summary.get('valid') is True
                and summary.get('expected_cases') == 179 and summary.get('completed_cases') == 179
                and summary.get('errors') == 0 and summary.get('replay_failures') == 0
                and wrapper.get('format') == 'lorcana-argon-native-stage/1'
                and wrapper.get('complete') is True and wrapper.get('binary_sha256') == probe['sha256'],
                'pre-fit control does not prove the bound self-critic probe')
        control_command = reference({'path': wrapper['command'], 'sha256': wrapper['command_sha256']})
        value = load(control_command)
        require(same_path(value['argv'][0], probe['path'])
                and same_path(flag(value['argv'], '--net'), current['path']), 'pre-fit control command differs')
        for file, digest in value.get('input_hashes', {}).items(): reference({'path': file, 'sha256': digest})
    require(tags == {'g8', 'parent'} and control_models == {G8_BIN_SHA256, PARENT_BIN_SHA256},
            'both distinct pre-fit G8 and parent controls required')
    if command is not None:
        for p in inputs: pinned(command, p, 'core binding/transitive source was not pinned before fit')
    return {'artifact': artifact(path), 'value': data, 'input_paths': sorted(map(str, inputs))}


def read_fit(result_path, wrapper_path, case_path, manifest, encoder, run_root,
             selection_source, protocol_source):
    wrapper = check_wrapper(wrapper_path, 'chain_value_head_fit', run_root)
    require(same_path(result_path, wrapper['native'] / 'result.json'), 'fit result is not wrapper output')
    fit = load(result_path)
    require(fit.get('format') == 'lorcana-value-head-fit/1' and fit.get('implementation_version') == 1
            and fit.get('complete') is True and fit.get('promotion') is False
            and fit.get('automatic_long_run') is False, 'incomplete or different value fit recipe')
    recipe = fit.get('recipe', {}); value_recipe(recipe)
    command = wrapper['command']
    for p in (case_path, str(case_path) + '.manifest.json', selection_source, protocol_source, __file__):
        pinned(command, p, 'selection cases/criteria were not pinned through fitting: ' + str(p))
    source = recipe.get('source', {}); require_data_pins(command, source)
    require(source.get('labels_file', {}).get('sha256') == SOURCE_LABEL_SHA
            and source.get('source_original') == manifest['original_source']
            and source.get('source_data', {}).get('labels_sha256') == manifest['labels_file_sha256'],
            'value fit changed full-policy labels or original V6/case lineage')
    reference = recipe.get('policy_target_reference', {})
    original_v6 = source.get('actor_initialization', {})
    require(all(reference.get(k) == original_v6.get(k) for k in ('header_sha256', 'bin_sha256'))
            and same_path(reference.get('path', ''), original_v6.get('path') or original_v6.get('net', '')),
            'diagnostic policy CE reference is not original unchanged V6')
    lineage = parent_lineage(recipe['parent_selection']['path'], encoder)
    require(all(recipe.get('parent_selection', {}).get(k) == v for k, v in lineage['selection'].items())
            and recipe.get('parent_fit') == lineage['fit'],
            'fit parent selection/fit artifact differs')
    pin_parent(command, lineage)
    init_path = Path(recipe['initialization']['path']).resolve()
    initial = model_identity(init_path, encoder)
    require(initial == lineage['identity'] and recipe['initialization']['header_sha256'] == initial['net_sha256']
            and recipe['initialization']['bin_sha256'] == initial['bin_sha256'], 'value fit init is not exact R3 parent')
    frozen_initial = frozen_file_state(init_path)
    require(frozen_initial['trainable_parameters'] == 129, 'exactly129 value-head parameters required')
    baseline = recipe.get('parameter_freeze', {}); validate_freeze_report(baseline, baseline, frozen_initial)
    require(fit.get('trainable_arrays') == VALUE_ARRAYS and fit.get('nonvalue_arrays_bitwise_unchanged') is True
            and fit.get('raw_policy_bitwise_unchanged') is True, 'completion changed policy/body weights')
    validate_freeze_report(fit.get('parameter_freeze', {}), baseline, frozen_initial)
    argv = command['argv']
    require(same_path(flag(argv, '--init'), init_path)
            and same_path(flag(argv, '--parent-selection'), lineage['selection']['path'])
            and same_path(flag(argv, '--source'), source['directory'])
            and same_path(flag(argv, '--labels'), source['labels_file']['path'])
            and flag(argv, '--max-steps') == '1024' and flag(argv, '--seed') == '98320000000'
            and flag(argv, '--threads') == '2' and flag(argv, '--max-seconds') == '1600', 'value fit command differs')
    snaps = fit.get('snapshots'); require(isinstance(snaps, list), 'value archives absent')
    require([s.get('step') for s in snaps] == CHECKPOINTS[:len(snaps)], 'value archives are not scheduled prefix')
    steps = fit.get('optimizer_steps')
    require(type(steps) is int and steps == (snaps[-1]['step'] if snaps else 0) and 0 <= steps <= 1024,
            'value optimizer step/archive accounting differs')
    require(fit.get('training_draws_total') == steps * 128, 'value training draw count differs')
    draws = fit.get('training_draws_by_kind', {})
    require(isinstance(draws, dict) and all(k in ('proof', 'full_teacher') and type(v) is int and v >= 0
            for k, v in draws.items()) and sum(draws.values()) == steps * 128, 'value per-kind draws differ')
    admissible = {}; expected = []
    for snap in snaps:
        require(snap.get('admissible') is True and snap.get('trainable_arrays') == VALUE_ARRAYS
                and snap.get('nonvalue_arrays_bitwise_unchanged') is True
                and snap.get('raw_policy_bitwise_unchanged') is True, 'value archive freeze/parity differs')
        validate_freeze_report(snap.get('parameter_freeze', {}), baseline, frozen_initial)
        value_metrics(snap.get('training')); value_metrics(snap.get('validation'))
        weights = snap.get('weights', {}); identity = model_identity(weights['path'], encoder)
        require(weights.get('step') == snap['step'] and weights.get('header_sha256') == identity['net_sha256']
                and weights.get('bin_sha256') == identity['bin_sha256'], 'value archive bytes changed')
        frozen = frozen_file_state(weights['path'])
        require(frozen['chunks'] == frozen_initial['chunks'] and frozen['trainable_parameters'] == 129
                and identity['graph_sha256'] == initial['graph_sha256'] and identity['config'] == initial['config'],
                'value archive changed nonvalue/policy bytes or architecture')
        require(identity['net_file'] not in admissible, 'duplicate value archive')
        admissible[identity['net_file']] = {'step': snap['step'], 'identity': identity, 'weights': weights}; expected.append(weights)
    require(fit.get('admissible_snapshots') == expected, 'value admissible list differs from all finite archives')
    return {'fit': fit, 'initial': initial, 'snapshots': admissible, 'parent': lineage,
            'evidence': {'result': artifact(result_path), **wrapper['evidence']}}

def assert_gate_unopened(run_root):
    root = Path(run_root)
    for name in ('gate-score.json', 'confirmation-score.json'):
        require(not (root / 'analysis' / name).exists(), 'fresh gate results already exist')
    outputs = root / 'outputs'
    if outputs.exists():
        for p in outputs.iterdir():
            if p.is_dir() and (p.name.startswith('gate-') or p.name.startswith('confirmation-')):
                require(not (p / 'native' / 'run.json').exists(), 'fresh game gate was already opened')


