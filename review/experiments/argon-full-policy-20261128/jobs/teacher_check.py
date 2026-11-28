#!/usr/bin/env python3
"""Bounded current-runtime G8 teacher check; never fit or promote a model."""
from collections import Counter, defaultdict
import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import statistics
import sys
import unittest

L = Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R = L / 'planner/runs/argon-full-policy-20261128'
R1 = L / 'planner/runs/argon-repair-20261128'
C = L / 'planner/runs/air-learning-chain-20261127'
OLD = L / 'planner/runs/meta-learning-repair-20261127'
BIN = R1 / 'bin/eval_games'
G8 = OLD / 'assets/g8/net-008.json'
ENC = OLD / 'assets/encoder.json'
RUNTIME_SHA = 'b1523f093479911282fd75e4adc851432ea893518875b84bc4bd179b75f074af'
G8_SHA = 'c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab'
SEED = 98_150_000_000
SAMPLE = 'argon-full-policy:teacher-001'
sys.path.insert(0, str(C / 'jobs'))
from lifecycle import LifecycleJob


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


S = module('full_policy_eval_records', C / 'jobs/paired_pilot_effect_v2.py')
P = module('full_policy_fixed_tasks', R1 / 'jobs/prepare_fixed_tasks.py')
require, load, sha, rows = S.require, S.load, S.digest, S.jsonl


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')
    temporary.replace(path)


class TeacherJob(LifecycleJob):
    def check(self):
        super().check()
        require(not (R / 'STOP').exists() and not (R1 / 'STOP').exists(), 'repair STOP requested')


def validate_teacher_side(side, identity, sims):
    require(side.get('kind') == 'az' and side.get('redeal') == 'known'
            and side.get('redeals') == 1 and side.get('gumbel') == 0
            and side.get('sims') == sims and side.get('mulligan') == S.NATIVE_VALUE_MULLIGAN,
            'teacher/student side search or opening contract differs')
    actor = side.get('scorer', {})
    require(actor.get('kind') == 'cardnet', 'actor is not CardNet')
    for key in ('net_file', 'net_sha256', 'bin_sha256', 'encoder_file', 'encoder_sha256', 'graph_sha256', 'config'):
        require(actor.get(key) == identity[key], 'actor identity differs: ' + key)
    for name in ('value_scorer', 'mulligan_scorer'):
        delegate = side.get(name, {})
        require(delegate.get('kind') == 'cardnet', 'delegate is not CardNet')
        for key in ('net_file', 'net_sha256', 'bin_sha256', 'encoder_sha256'):
            require(delegate.get(key) == identity[key], 'G8 delegate differs: ' + name + '/' + key)
    require(side['value_scorer'].get('extra_hidden_information') is False
            and side['value_scorer'].get('graph_sha256') == identity['graph_sha256'],
            'critic visibility or graph differs')


def validate_teacher_header(run, task_sha, games, identity, command, engine):
    require(run.get('format') == 'lorcana-rust-eval-run/1' and run.get('eval_only') is True
            and run.get('verify') is True and run.get('games') == games
            and run.get('tasks_sha256') == task_sha, 'teacher runtime task/replay/count mismatch')
    require(run.get('command') == list(map(str, command)) and run.get('engine') == engine,
            'teacher runtime command or frozen engine differs')
    require(run.get('tasks_with_forbid') == 0 and run.get('pilot_seeds') == S.SEED_RULE,
            'modified action set or RNG rule')
    require(run.get('workers') == 4, 'teacher worker count differs')
    az = run.get('settings', {}).get('az', {})
    require(all(az.get(k) == v for k, v in dict(sims=64, cpuct=.75, fpu=S.NATIVE_FPU,
            noise=False, move='most visited').items()), 'shared search settings differ')
    require(az.get('immediate_win_guard') == dict(enabled=True, version='certified-winning-turn/2',
            max_nodes=1024, max_depth=32), 'win guard differs')
    require(run.get('settings', {}).get('max_plies') == 3000, 'ply limit differs')
    validate_teacher_side(run.get('sides', {}).get('a', {}), identity, 1024)
    validate_teacher_side(run.get('sides', {}).get('b', {}), identity, 64)
    # The native legacy identical_search_settings flag is not evidence of equal
    # budgets. The explicit, validated per-side budgets above are authoritative.


def teacher_passes(games, score, lower):
    return (games == 384 and all(type(x) in (int, float) and math.isfinite(x) for x in (score, lower))
            and .52 <= score <= 1 and .5 < lower <= 1)


def cluster_result(cells):
    groups = defaultdict(dict)
    for (pair, start, seat), (score, _) in cells.items():
        require(start in (0, 1) and seat in (0, 1) and score in (0., .5, 1.), 'invalid outcome cell')
        groups[pair][start, seat] = score
    require(len(groups) == 96 and all(set(v) == {(0, 0), (0, 1), (1, 0), (1, 1)} for v in groups.values()),
            'teacher result lacks all four cells of every deal')
    means = [statistics.mean(v.values()) for v in groups.values()]
    score = statistics.mean(means)
    se = statistics.stdev(means) / math.sqrt(len(means))
    lower = max(0., score - statistics.NormalDist().inv_cdf(.95) * se)
    return dict(games=len(cells), deal_clusters=len(means), score=score, standard_error=se,
                lower95=max(0., score - 1.959963984540054 * se),
                upper95=min(1., score + 1.959963984540054 * se), one_sided95_lower=lower,
                qualifies_for_collection=teacher_passes(len(cells), score, lower))


def identity():
    require(sha(BIN) == RUNTIME_SHA, 'frozen R1 gameplay binary changed')
    result = S.model_identity(G8, ENC)
    require(result['bin_sha256'] == G8_SHA, 'accepted G8 weights changed')
    return result


def command(tasks, output):
    return [BIN, '--tasks', tasks, '--out', output, '--workers', '4', '--encoder', ENC,
            '--a', 'az', '--a-net', G8, '--a-encoder', ENC, '--a-redeal', 'known',
            '--a-value-net', G8, '--a-mulligan', 'value', '--a-mulligan-net', G8,
            '--name-a', 'G8-teacher1024', '--a-sims', '1024',
            '--b', 'az', '--b-net', G8, '--b-encoder', ENC, '--b-redeal', 'known',
            '--b-value-net', G8, '--b-mulligan', 'value', '--b-mulligan-net', G8,
            '--name-b', 'G8-student64', '--b-sims', '64', '--az-sims', '64',
            '--az-cpuct', '.75', '--az-fpu', '.2', '--max-plies', '3000',
            '--winning-turn-nodes', '1024', '--winning-turn-depth', '32']


def fixed_tasks():
    path = R / 'tasks/teacher/all.jsonl'
    manifest = load(path.with_name('manifest.json'))
    require(manifest.get('sha256') == sha(path) and manifest.get('seed_range') == [SEED, SEED + 95]
            and manifest.get('sample_seed') == SAMPLE and manifest.get('evaluation_games') == 384
            and manifest.get('role') == 'promotion_gate' and manifest.get('deck_mutations') is False,
            'fixed teacher task plan changed')
    tasks = rows(path)
    S.validate_tasks(tasks, 384)
    require({t['pair'] for t in tasks} == set(range(SEED, SEED + 96)), 'teacher seed block differs')
    bank = load(OLD / 'data/bank-train.json')
    source = {d['name']: (d['ink_pair'], d['cards']) for d in bank['decks']}
    for task in tasks:
        for seat in (0, 1):
            require(source.get(task['deal']['decks'][seat]) ==
                    (task['deal']['ink_pairs'][seat], task['decks'][seat]), 'provided deck changed')
    return tasks


def prepare(job, out, args):
    model = identity()
    manifest = P.write_tasks(R / 'tasks/teacher/all.jsonl', P.read_bank(OLD / 'data/bank-train.json'),
                             96, SEED, SAMPLE, 'promotion_gate')
    fixed_tasks()
    atomic(out / 'result.json', dict(complete=True, model=model, runtime_sha256=RUNTIME_SHA,
                                   manifest=manifest, deck_mutations=False, promotion=False))


def tests(job, out, args):
    os.chdir(R / 'jobs')
    suite = unittest.defaultTestLoader.loadTestsFromNames(['test_teacher_check', 'test_lifecycle'])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    atomic(out / 'result.json', dict(complete=result.wasSuccessful(), tests=result.testsRun,
                                   failures=len(result.failures), errors=len(result.errors)))
    require(result.wasSuccessful(), 'teacher contract tests failed')


def read_shard(folder, shard, model, all_tasks):
    require(not (folder / 'FAILED.json').exists(), 'failed teacher shard is not admissible')
    meta = load(folder / 'result.json')
    require(meta.get('complete') is True and meta.get('shard') == shard and meta.get('shards') == 4
            and meta.get('games') == 96 and meta.get('model') == model
            and meta.get('runtime_sha256') == RUNTIME_SHA, 'incomplete or changed teacher shard')
    chosen = [t for t in all_tasks if (t['pair'] - SEED) % 4 == shard]
    actual = rows(folder / 'tasks.jsonl')
    require(actual == chosen and meta.get('tasks_sha256') == sha(folder / 'tasks.jsonl'), 'teacher shard tasks changed')
    lookup, _ = S.validate_tasks(actual, 96, require_twelve=False)
    native = folder / 'native'
    header = load(native / 'run.json')
    validate_teacher_header(header, sha(folder / 'tasks.jsonl'), 96, model,
                            command(folder / 'tasks.jsonl', native),
                            load(R1 / 'outputs/gate-00/native/run.json')['engine'])
    return S.read_eval(native, lookup, header, 96)


def evaluate(job, out, args):
    model = identity()
    require(0 <= args.shard < 4, 'teacher shard must be 0..3')
    all_tasks = fixed_tasks()
    chosen = [t for t in all_tasks if (t['pair'] - SEED) % 4 == args.shard]
    require(len(chosen) == 48, 'wrong teacher shard size')
    path = out / 'tasks.jsonl'
    path.write_text(''.join(json.dumps(t, separators=(',', ':')) + '\n' for t in chosen))
    job.run(command(path, out / 'native'), 'games')
    identity()
    atomic(out / 'result.json', dict(complete=True, shard=args.shard, shards=4, games=96,
           model=model, runtime_sha256=RUNTIME_SHA, tasks_sha256=sha(path), diagnostic_only=True,
           deck_mutations=False, promotion=False))
    read_shard(out, args.shard, model, all_tasks)


def score(job, out, args):
    model = identity()
    tasks = fixed_tasks()
    require(args.shard_map is not None, 'explicit pinned shard path mapping required')
    mapping = load(args.shard_map)
    require(set(mapping) == {'0', '1', '2', '3'}, 'shard path mapping must name each fixed shard exactly once')
    require(len(set(mapping.values())) == 4, 'shard path mapping repeats a folder')
    cells = {}
    sources = []
    for shard in range(4):
        folder = Path(mapping[str(shard)]).resolve()
        require(folder.parent == (R / 'outputs').resolve(), 'shard folder is outside this run')
        found = read_shard(folder, shard, model, tasks)
        require(not set(cells) & set(found), 'teacher shards overlap')
        cells.update(found)
        sources.append(dict(path=str(folder / 'result.json'), sha256=sha(folder / 'result.json')))
    require(set(cells) == {(t['pair'], t['start'], seat) for t in tasks for seat in (0, 1)}, 'teacher cell set differs')
    counts = Counter(row['winner_side'] for _, row in cells.values())
    result = dict(format='lorcana-full-policy-teacher-check/1', complete=True, valid=True,
                  **cluster_result(cells), wins=counts['a'], draws=counts[None], losses=counts['b'],
                  model=model, runtime_sha256=RUNTIME_SHA, tasks_sha256=sha(R / 'tasks/teacher/all.jsonl'),
                  shard_path_mapping=dict(path=str(args.shard_map), sha256=sha(args.shard_map)),
                  sources=sources, errors=0, unfinished=0, missing=0, replay_failures=0,
                  promotion=False, automatic_long_run=False, deck_mutations=False, deck_search=False,
                  interpretation='Current-runtime G8 teacher quality only; not a learned-bot or long-run qualification.')
    atomic(out / 'result.json', result)
    atomic(R / 'analysis/teacher-score.json', result)
    print(json.dumps(result), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('prepare', 'tests', 'eval', 'score'))
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--shard', type=int, default=0)
    parser.add_argument('--shard-map', type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    job = TeacherJob(args.out, 1720)
    try:
        job.check()
        dict(prepare=prepare, tests=tests, eval=evaluate, score=score)[args.stage](job, args.out, args)
        job.check()
    except BaseException as exc:
        atomic(args.out / 'FAILED.json', dict(complete=False, reason=str(exc), promotion=False))
        raise
    finally:
        job.close()


if __name__ == '__main__':
    main()
