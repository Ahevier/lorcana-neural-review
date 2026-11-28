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
R = L / 'planner/runs/argon-full-policy-20261128'
R1 = L / 'planner/runs/argon-repair-20261128'
G8_BIN_SHA256 = 'c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab'
CASE_SEED = 98_080_000_000
CASE_LIMIT = 192
FIXED_CASE_SHA = '881166ae341f2eafc315bc50c9bb1944fcc782f1e86460e9df8ad54679d36e6c'
FIXED_MANIFEST_SHA = 'c220fe3e009644f753deb12508ff526ec7f3a292aacfbe30b62609401ce68f1e'
CHECKPOINTS = [32, 64, 128, 256, 512, 1024]
EPS = 1e-12
MASK = (1 << 64) - 1
SETTINGS = {'sims': 64, 'cpuct': .75, 'fpu': 0.20000000298023224,
            'known_worlds': 1, 'noise': False, 'temperature_moves': 0,
            'critic': 'originalG8', 'mulligan': 'originalG8 value:4,4,32',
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
    require(row.get('format') == 'lorcana-repair-development-probe/1', 'wrong probe row format')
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
        wrapper = check_wrapper(folder, 'chain_repair_probe', run_root, binary)
        native = wrapper['native']
        run_path, summary_path, rows_path = (native / n for n in ('run.json', 'summary.json', 'cases.jsonl'))
        run, summary = load(run_path), load(summary_path)
        require(run.get('format') == 'lorcana-repair-development-probe/1'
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
                      if k not in ('candidate', 'shard_index')}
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

def read_fit(result_path, wrapper_path, case_path, manifest, encoder, run_root,
             selection_source, protocol_source):
    wrapper = check_wrapper(wrapper_path, 'chain_full_policy_fit', run_root)
    require(same_path(result_path, wrapper['native'] / 'result.json'),
            'fit result is not the pinned wrapper output')
    fit = load(result_path)
    require(fit.get('format') == 'lorcana-full-policy-actor-fit/1'
            and fit.get('implementation_version') == 1 and fit.get('complete') is True
            and fit.get('promotion') is False and fit.get('automatic_long_run') is False,
            'fit is incomplete or uses another recipe')
    recipe = fit.get('recipe', {})
    require(recipe.get('move_contract') == 'role-participants/6'
            and recipe.get('steps_maximum') == 1024 and recipe.get('batch') == 128
            and recipe.get('learning_rate') == .0001 and recipe.get('threads') == 2
            and recipe.get('checkpoints') == CHECKPOINTS
            and recipe.get('deck_mutations') is False and recipe.get('deck_search') is False,
            'fit budget/contract/scope differs from pinned full-policy trial')
    rule = recipe.get('preservation_rule', {})
    require(rule.get('baseline_kl_diagnostic_only') is True
            and rule.get('stop_at_first_kl_breach') is False
            and rule.get('raw_top1_retention_stops_training') is False,
            'fit preservation rule differs')
    for p in (case_path, str(case_path) + '.manifest.json', selection_source, protocol_source):
        pinned(wrapper['command'], p, 'selection cases/criteria were not pinned through fitting: ' + str(p))
    source = recipe.get('source', {})
    require_data_pins(wrapper['command'], source)
    require(source.get('source_original') == manifest['original_source'],
            'fit and fixed development cases use different original trajectories')
    require(source.get('source_data', {}).get('labels_sha256') == manifest['labels_file_sha256'],
            'full-policy source is not the original fixed-case semantic data')
    init_path = Path(recipe['initialization']['path']).resolve()
    initial = model_identity(init_path, encoder)
    require(recipe['initialization']['header_sha256'] == initial['net_sha256']
            and recipe['initialization']['bin_sha256'] == initial['bin_sha256'],
            'fit initialization changed')
    require(all(manifest['actor_initialization'].get(k) == v
                for k, v in probe_model(initial).items()),
            'fit initialization differs from fixed cases')
    for p in (init_path, init_path.with_name(load(init_path)['bin']), encoder):
        pinned(wrapper['command'], p, 'fit initialization/encoder was not pinned')
    argv = wrapper['command']['argv']
    require(same_path(flag(argv, '--init'), init_path)
            and same_path(flag(argv, '--source'), source['directory'])
            and same_path(flag(argv, '--labels'), source['labels_file']['path'])
            and flag(argv, '--max-steps') == '1024'
            and flag(argv, '--seed') == '98320000000'
            and flag(argv, '--threads') == '2'
            and flag(argv, '--max-seconds') == '1600', 'fit command differs from declared recipe')
    snaps = fit.get('snapshots')
    require(isinstance(snaps, list), 'fit snapshots absent')
    require([s.get('step') for s in snaps] == CHECKPOINTS[:len(snaps)],
            'fit snapshots are not a scheduled prefix')
    steps = fit.get('optimizer_steps')
    require(type(steps) is int and 0 <= steps <= 1024
            and steps == (snaps[-1]['step'] if snaps else 0), 'fit step count differs')
    if steps:
        require(fit.get('frozen_value_head_unchanged') is True
                and fit.get('training_draws_total') == steps * 128,
                'fit frozen heads/draw counts differ')
        draws = fit.get('training_draws_by_kind', {})
        require(isinstance(draws, dict) and all(k in ('proof', 'full_teacher')
                and type(v) is int and v >= 0 for k, v in draws.items())
                and sum(draws.values()) == steps * 128, 'fit sampling accounting differs')
    admissible = {}
    expected_list = []
    for index, snapshot in enumerate(snaps):
        validation = snapshot.get('validation', {})
        require(set(validation) == {'proof', 'full_teacher'}, 'snapshot full-policy cohorts missing')
        for cohort in validation.values():
            require(type(cohort.get('records')) is int and cohort['records'] >= 0,
                    'snapshot cohort count invalid')
            if cohort['records']:
                require(all(finite(cohort.get(k)) for k in
                            ('fit_target_ce', 'kl_from_initial_v6', 'row_max_agreement')),
                        'snapshot contains nonfinite diagnostics')
        ok = snapshot.get('admissible') is True
        require(ok, 'all finite full-policy archives must be admissible')
        weights = snapshot.get('weights', {})
        path = Path(weights['path']).resolve()
        identity = model_identity(path, encoder)
        require(weights.get('step') == snapshot['step']
                and weights.get('header_sha256') == identity['net_sha256']
                and weights.get('bin_sha256') == identity['bin_sha256'],
                'archived snapshot weights changed')
        require(identity['graph_sha256'] == initial['graph_sha256']
                and identity['config'] == initial['config'], 'snapshot architecture changed')
        if ok:
            require(identity['net_file'] not in admissible, 'duplicate archived snapshot path')
            admissible[identity['net_file']] = {'step': snapshot['step'], 'identity': identity,
                                                'weights': weights}
            expected_list.append(weights)
    require(fit.get('admissible_snapshots') == expected_list,
            'fitter admissible snapshot list differs from archived metrics')
    return {'fit': fit, 'initial': initial, 'snapshots': admissible,
            'evidence': {'result': artifact(result_path), **wrapper['evidence']}}


def eligibility(candidate, g8, initial, cases):
    cm, gm, im = (x['metrics'] for x in (candidate, g8, initial))
    reasons = []
    drops = [name for name, c in cases.items() if c['kind'] == 'proof'
             and candidate['rows'][name]['score'] < g8['rows'][name]['score']]
    if drops:
        reasons.append('guarded certified-proof choice dropped below original G8')
    if cm['guarded_pair_score_sum'] <= gm['guarded_pair_score_sum']:
        reasons.append('guarded nonproof pair score does not strictly exceed original G8')
    if cm['guarded_pair_score_sum'] <= im['guarded_pair_score_sum']:
        reasons.append('guarded nonproof pair score does not strictly exceed migrated initialization')
    pair_gain = (cm['pair_conditional_probability_mean'] - im['pair_conditional_probability_mean']
                 if cm['pair_cases'] else None)
    proof_gain = cm['unguarded_proof_score_sum'] - im['unguarded_proof_score_sum']
    if not cm['pair_cases']:
        reasons.append('no reliable nonproof pair cases: proof-only improvements cannot qualify')
    if candidate['identity']['bin_sha256'] in (g8['identity']['bin_sha256'], initial['identity']['bin_sha256']):
        reasons.append('control checkpoint is not an eligible trained candidate')
    return {'eligible': not reasons, 'reasons': reasons, 'guarded_proof_drop_case_ids': drops,
            'pair_conditional_probability_gain_over_initial': pair_gain,
            'unguarded_proof_score_gain_over_initial': proof_gain,
            'proof_only': cm['pair_cases'] == 0}


def rank_key(candidate):
    m = candidate['metrics']
    return (m['guarded_pair_score_sum'],
            m['pair_conditional_probability_mean'] if m['pair_cases'] else 0.0,
            -candidate['step'])


def assert_gate_unopened(run_root):
    root = Path(run_root)
    for name in ('gate-score.json', 'confirmation-score.json'):
        require(not (root / 'analysis' / name).exists(), 'fresh gate results already exist')
    outputs = root / 'outputs'
    if outputs.exists():
        for p in outputs.iterdir():
            if p.is_dir() and (p.name.startswith('gate-') or p.name.startswith('confirmation-')):
                require(not (p / 'native' / 'run.json').exists(), 'fresh game gate was already opened')


def select(args):
    out = Path(args.out).resolve()
    require(not out.exists(), 'refuse to overwrite a pre-gate selection decision')
    assert_gate_unopened(args.run_root)
    case_path = Path(args.cases).resolve()
    require(sha(case_path) == FIXED_CASE_SHA and sha(str(case_path) + '.manifest.json') == FIXED_MANIFEST_SHA,
            'cases are not the unchanged first-repair development artifact')
    require(same_path(args.probe_binary, R1 / 'bin/chain_repair_probe'), 'frozen first-repair probe path changed')
    cases_list, cases, manifest = read_cases(case_path)
    selector = Path(__file__).resolve()
    protocol = Path(args.protocol).resolve()
    fit = read_fit(Path(args.fit_result).resolve(), args.fit_wrapper, case_path, manifest,
                   args.encoder, args.run_root, selector, protocol)
    initial = fit['initial']
    g8path = manifest['checkpoint'].get('path') or manifest['checkpoint'].get('net')
    g8identity = model_identity(g8path, args.encoder)
    require(g8identity['bin_sha256'] == G8_BIN_SHA256, 'original G8 control changed')
    require(all(manifest['checkpoint'].get(k) == v for k, v in probe_model(g8identity).items()),
            'original G8 header/encoder differs from fixed case provenance')
    g8 = read_probe_group(args.g8_probe, g8identity, cases_list, cases, case_path, manifest,
                          g8identity, initial, args.run_root, args.probe_binary)
    init = read_probe_group(args.initial_probe, initial, cases_list, cases, case_path, manifest,
                            g8identity, initial, args.run_root, args.probe_binary)
    require(g8['common'] == init['common'], 'control probes used different runtimes or cases')
    grouped = {}
    for folder in args.snapshot_probe:
        w = check_wrapper(folder, 'chain_repair_probe', args.run_root, args.probe_binary)
        identity = load(w['native'] / 'run.json')['identity']['candidate']
        path = str(Path(identity.get('path', '')).resolve())
        require(path in fit['snapshots'] and identity == probe_model(fit['snapshots'][path]['identity']),
                'probe is not an admissible archived snapshot')
        grouped.setdefault(path, []).append(folder)
    require(set(grouped) == set(fit['snapshots']),
            'every admissible snapshot must be probed before selection')
    candidates = []
    for path, meta in fit['snapshots'].items():
        candidate = read_probe_group(grouped[path], meta['identity'], cases_list, cases,
                                     case_path, manifest, g8identity, initial,
                                     args.run_root, args.probe_binary)
        require(candidate['common'] == g8['common'], 'candidate probe used a different runtime/source/RNG')
        candidate['step'] = meta['step']
        candidate['eligibility'] = eligibility(candidate, g8, init, cases)
        candidates.append(candidate)
    eligible = [c for c in candidates if c['eligibility']['eligible']]
    chosen = max(eligible, key=rank_key) if eligible else None
    decision = {'format': 'lorcana-argon-full-policy-development-selection/1',
                'complete': True, 'valid': True,
                'status': 'selected' if chosen else 'no_candidate',
                'candidate': chosen['identity'] if chosen else None,
                'selected_step': chosen['step'] if chosen else None,
                'selected_metrics': chosen['metrics'] if chosen else None,
                'selected_eligibility': chosen['eligibility'] if chosen else None,
                'decision_written_utc': datetime.now(timezone.utc).isoformat(),
                'decision_before_fresh_gate': True,
                'fresh_gate_started': False, 'fresh_gate_passed': False,
                'gameplay_strength_claim': False,
                'case_file': artifact(case_path),
                'case_manifest': artifact(str(case_path) + '.manifest.json'),
                'selection_source': artifact(selector), 'selection_protocol': artifact(protocol),
                'fit': fit['evidence'], 'cases': len(cases),
                'case_counts': dict(Counter(c['kind'] for c in cases.values())),
                'controls': {'original_g8': {'identity': g8identity, 'metrics': g8['metrics'],
                                             'probes': g8['evidence']},
                             'migrated_initialization': {'identity': initial, 'metrics': init['metrics'],
                                                        'probes': init['evidence']}},
                'candidates': [{'step': c['step'], 'identity': c['identity'],
                                'metrics': c['metrics'], 'eligibility': c['eligibility'],
                                'probes': c['evidence']} for c in candidates],
                'criteria': {'guarded_proof': 'no per-case score below original G8',
                             'guarded_pair': 'summed guarded NONPROOF pair score STRICTLY exceeds both original G8 and migrated initialization',
                             'gain': 'strict searched nonproof improvement is mandatory; raw-prior/proof-only gain cannot qualify',
                             'rank': 'greatest summed guarded pair score, then mean canonical within-pair probability, then earliest step',
                             'empty_pair_cohort': 'valid no_candidate: proof-only improvement cannot qualify',
                             'interpretation': 'development proxies only; no CE/global raw argmax selection; fresh games establish strength'},
                'deck_mutations': False, 'deck_search': False,
                'promotion': False, 'automatic_long_run': False}
    # Recheck the executable decision boundary after validation and before write.
    assert_gate_unopened(args.run_root)
    require(not out.exists(), 'selection output appeared while validating')
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = out.with_name(out.name + '.tmp')
    temp.write_text(json.dumps(decision, indent=2, sort_keys=True) + '\n')
    temp.replace(out)
    return decision


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--fit-result', type=Path, required=True)
    p.add_argument('--fit-wrapper', type=Path, required=True)
    p.add_argument('--cases', type=Path, required=True)
    p.add_argument('--g8-probe', type=Path, action='append', required=True)
    p.add_argument('--initial-probe', type=Path, action='append', required=True)
    p.add_argument('--snapshot-probe', type=Path, action='append', default=[])
    p.add_argument('--encoder', type=Path, required=True)
    p.add_argument('--probe-binary', type=Path, required=True)
    p.add_argument('--protocol', type=Path, default=R / 'SELECTION.md')
    p.add_argument('--run-root', type=Path, default=R)
    p.add_argument('--out', type=Path, default=R / 'analysis/selected-candidate.json')
    args = p.parse_args()
    result = select(args)
    print(json.dumps({'status': result['status'], 'selected_step': result['selected_step'],
                      'candidate': result['candidate'], 'gameplay_strength_claim': False}))


if __name__ == '__main__':
    main()
