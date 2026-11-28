#!/usr/bin/env python3
"""Fixed development games and independent evidence validation; no adoption."""
from collections import Counter, defaultdict
import argparse
import json
import math
import os
from pathlib import Path
import statistics
import sys

from teacher_check import L, R, R1, C, OLD, BIN, G8, ENC, RUNTIME_SHA, G8_SHA, S, P, atomic
from run_native import RepairJob

FORMAT = 'lorcana-head-only-development-games/1'
SEED = 98_170_000_000
SAMPLE = 'argon-head-only:development-001'
TASKS = R / 'tasks/development/all.jsonl'
MANIFEST = TASKS.with_name('manifest.json')
INITIAL = R1 / 'assets/v6-init/net.json'


def fixed_tasks(path=TASKS, manifest_path=MANIFEST):
    path, manifest_path = Path(path).resolve(), Path(manifest_path).resolve()
    S.require(path == TASKS.resolve() and manifest_path == MANIFEST.resolve(), 'wrong fixed development schedule')
    manifest = S.load(manifest_path)
    S.require(manifest.get('sha256') == S.digest(path) and manifest.get('seed_range') == [SEED, SEED + 95]
              and manifest.get('sample_seed') == SAMPLE and manifest.get('evaluation_games') == 384
              and manifest.get('role') == 'promotion_gate' and manifest.get('deck_mutations') is False,
              'development task manifest differs')
    tasks = S.jsonl(path)
    lookup, _ = S.validate_tasks(tasks, 384)
    S.require({t['pair'] for t in tasks} == set(range(SEED, SEED + 96)), 'development seed block differs')
    bank = S.load(OLD / 'data/bank-train.json')
    source = {d['name']: (d['ink_pair'], d['cards']) for d in bank['decks']}
    for task in tasks:
        for seat in (0, 1):
            S.require(source.get(task['deal']['decks'][seat]) ==
                      (task['deal']['ink_pairs'][seat], task['decks'][seat]), 'source deck changed')
    return lookup


def prepare(out):
    out.mkdir(parents=True, exist_ok=False)
    manifest = P.write_tasks(TASKS, P.read_bank(OLD / 'data/bank-train.json'),
                             96, SEED, SAMPLE, 'promotion_gate')
    fixed_tasks()
    result = dict(complete=True, development_only=True, games=384, deal_clusters=96,
                  tasks=str(TASKS), tasks_sha256=S.digest(TASKS),
                  manifest=str(MANIFEST), manifest_sha256=S.digest(MANIFEST),
                  prepared_by=S.digest(Path(__file__)), source_bank_sha256=S.digest(OLD / 'data/bank-train.json'),
                  model_or_game_execution=False, deck_mutations=False, promotion=False)
    atomic(out / 'result.json', result)
    return result


def eval_command(candidate, native):
    return [BIN, '--tasks', TASKS, '--out', native, '--workers', '4', '--encoder', ENC,
            '--a', 'az', '--a-net', candidate, '--a-encoder', ENC, '--a-redeal', 'known',
            '--a-value-net', G8, '--a-mulligan', 'value', '--a-mulligan-net', G8,
            '--name-a', 'head-only-development-candidate',
            '--b', 'az', '--b-net', G8, '--b-encoder', ENC, '--b-redeal', 'known',
            '--b-value-net', G8, '--b-mulligan', 'value', '--b-mulligan-net', G8,
            '--name-b', 'accepted-G8', '--az-sims', '64', '--az-cpuct', '.75', '--az-fpu', '.2',
            '--max-plies', '3000', '--winning-turn-nodes', '1024', '--winning-turn-depth', '32']


def metrics(cells):
    groups = defaultdict(dict)
    for (pair, start, seat), (value, _) in cells.items():
        S.require(value in (0., .5, 1.), 'invalid scored outcome')
        groups[pair][start, seat] = value
    S.require(len(cells) == 384 and len(groups) == 96 and
              all(set(v) == {(0, 0), (0, 1), (1, 0), (1, 1)} for v in groups.values()),
              'development requires all four cells per fixed deal')
    means = [statistics.mean(v.values()) for v in groups.values()]
    mean = statistics.mean(means)
    se = statistics.stdev(means) / math.sqrt(96)
    wins = Counter(row['winner_side'] for _, row in cells.values())
    return dict(games=384, deal_clusters=96, score=mean, standard_error=se,
                lower95=max(0., mean - 1.959963984540054 * se),
                upper95=min(1., mean + 1.959963984540054 * se),
                wins=wins['a'], draws=wins[None], losses=wins['b'])


def evidence(paths):
    return [dict(path=str(p.resolve()), sha256=S.digest(p)) for p in sorted(set(map(Path, paths)))]


def with_evidence(items, paths):
    values = {v['path']: v['sha256'] for v in items}
    for item in evidence(paths):
        values[item['path']] = item['sha256']
    return [dict(path=path, sha256=values[path]) for path in sorted(values)]


def _native(folder, expected_model, fixed_task_path, manifest_path):
    folder = Path(folder).resolve()
    S.require(not (folder / 'FAILED.json').exists(), 'failed development wrapper')
    S.require(S.digest(BIN) == RUNTIME_SHA, 'frozen gameplay executable changed')
    candidate = S.model_identity(expected_model['net_file'], ENC)
    baseline = S.model_identity(G8, ENC)
    S.require(candidate == expected_model and baseline['bin_sha256'] == G8_SHA, 'current candidate/G8 identity changed')
    tasks = fixed_tasks(fixed_task_path, manifest_path)
    native = folder / 'native'
    run = S.load(native / 'run.json')
    S.validate_run(run, S.digest(TASKS), 384, candidate, baseline, BIN)
    S.require(run.get('command') == list(map(str, eval_command(Path(candidate['net_file']), native))),
              'development native command differs')
    S.require(run.get('engine') == S.load(R1 / 'outputs/gate-00/native/run.json')['engine'], 'frozen engine identity differs')
    command = S.load(folder / 'games-command.json')
    S.require(command.get('argv') == run['command'] and command.get('native_inherits_supervisor_group') is True
              and command.get('process_group') == command.get('wrapper_pid')
              and command.get('service_id') and command.get('job_id'), 'supervised command provenance differs')
    cells = S.read_eval(native, tasks, run, 384)
    paths = [TASKS, MANIFEST, OLD / 'data/bank-train.json', BIN, ENC, G8, INITIAL,
             R1 / 'outputs/gate-00/native/run.json', R1 / 'inputs/source-manifest.json',
             R / 'SELECTION.md', Path(__file__), R / 'jobs/teacher_check.py',
             R / 'jobs/run_native.py', R / 'jobs/lifecycle.py', C / 'jobs/onpolicy_supervised_job.py',
             C / 'jobs/paired_pilot_effect_v2.py', R1 / 'jobs/prepare_fixed_tasks.py',
             folder / 'games-command.json', native / 'run.json', native / 'summary.json', native / 'EVAL_ONLY']
    for model in (Path(candidate['net_file']), G8, INITIAL):
        header = S.load(model)
        paths.extend((model, model.with_name(header['bin'])))
    paths.extend(sorted(native.glob('eval-*.jsonl')))
    return cells, metrics(cells), dict(binary_sha256=RUNTIME_SHA, engine=run['engine'], settings=run['settings']), evidence(paths)


def read_score(score_path, expected_model, fixed_task_path, manifest_path):
    """Recompute complete native evidence; never accept a scalar report alone."""
    score_path = Path(score_path).resolve()
    result = S.load(score_path)
    S.require(result.get('format') == FORMAT and result.get('complete') is True and result.get('valid') is True,
              'complete development report required')
    S.require(result.get('identity') == expected_model and result.get('candidate') == expected_model,
              'development candidate identity differs')
    S.require(all(result.get(k) == 0 for k in ('errors', 'unfinished', 'missing', 'replay_failures')),
              'development report has failures')
    for item in result.get('source_files', []):
        S.require(S.digest(item['path']) == item['sha256'], 'development source evidence changed: ' + item['path'])
    fit = result.get('fit_result', {})
    S.require(fit.get('path') and S.digest(fit['path']) == fit.get('sha256'), 'development fit provenance changed')
    admitted, _, _ = admitted_candidate(Path(expected_model['net_file']), Path(fit['path']))
    S.require(admitted == expected_model, 'development model is not admitted by fixed fit')
    cells, computed, runtime, sources = _native(score_path.parent, expected_model, fixed_task_path, manifest_path)
    sources = with_evidence(sources, [fit['path']])
    S.require(result.get('source_files') == sources, 'development transitive evidence is incomplete or reordered')
    S.require(result.get('baseline') == S.model_identity(G8, ENC), 'development baseline identity differs')
    S.require(result.get('tasks_sha256') == S.digest(fixed_task_path)
              and result.get('manifest_sha256') == S.digest(manifest_path)
              and result.get('runtime_sha256') == runtime['binary_sha256'], 'development task/runtime identity differs')
    S.require(result.get('native') == str(score_path.parent / 'native'), 'development native path differs')
    S.require(all(result.get(k) == value for k, value in computed.items()), 'development scalar/outcome counts differ from native games')
    return dict(identity=expected_model, metrics=computed, runtime=runtime,
                evidence=[dict(path=str(score_path), sha256=S.digest(score_path)), *sources])


POLICY_ARRAYS = ['um', 'uh', 'bp', 'wp']
FROZEN_ARRAYS = ['eh', 'ea', 'wa', 'ba', 'wc', 'bc', 'we', 'be', 'wknown', 'bknown',
                 'wpend', 'bpend', 'wpick', 'bpick', 'w1', 'b1', 'w2', 'b2', 'wv', 'bv',
                 'everb', 'equant', 'epos', 'ebranch', 'ws', 'bs', 'erole', 'eattr', 'evalue',
                 'wl', 'bl', 'efull']
FREEZE_ORDER = 'ALL_ARRAYS excluding um,uh,bp,wp; native array index order; each f32.to_bits().to_le_bytes(); empty arrays contribute zero bytes'


def freeze_contract(fit):
    frozen = fit.get('parameter_freeze', {})
    checksum = frozen.get('baseline_frozen_sha256')
    S.require(fit.get('trainable_arrays') == POLICY_ARRAYS
              and frozen.get('trainable_arrays') == POLICY_ARRAYS
              and frozen.get('frozen_arrays') == FROZEN_ARRAYS
              and frozen.get('matches_baseline') is True
              and isinstance(checksum, str) and len(checksum) == 64
              and all(c in '0123456789abcdef' for c in checksum)
              and frozen.get('current_frozen_sha256') == checksum
              and frozen.get('hash_order') == FREEZE_ORDER
              and all(type(frozen.get(k)) is int and frozen[k] > 0
                      for k in ('trainable_parameters', 'frozen_parameters')),
              'head-only frozen-array hash/count contract differs')
    S.require(fit.get('recipe', {}).get('parameter_freeze') == frozen,
              'head-only initial/final frozen metadata differs')


def admitted_candidate(path, fit_path):
    S.require(fit_path is not None, 'development games require a completed fixed fit')
    fit = S.load(fit_path)
    S.require(fit.get('format') == 'lorcana-full-policy-head-fit/1' and fit.get('complete') is True
              and fit.get('frozen_value_head_unchanged') is True
              and fit.get('nonpolicy_arrays_bitwise_unchanged') is True, 'valid fixed head-only fit required')
    freeze_contract(fit)
    policy = S.model_identity(path, ENC)
    if Path(path).resolve() == INITIAL.resolve():
        return policy, None, 'init'
    for archive in fit.get('admissible_snapshots', []):
        if Path(archive['path']).resolve() == Path(path).resolve():
            S.require(archive['header_sha256'] == policy['net_sha256']
                      and archive['bin_sha256'] == policy['bin_sha256'], 'archived candidate changed')
            return policy, archive['step'], 'step{:04}'.format(archive['step'])
    raise ValueError('candidate is not a finite archived checkpoint from the fixed fit')


def publish_curve(result_path, validated, tag, step):
    path = R / 'analysis/development-summary.json'
    old = S.load(path) if path.exists() else dict(format='lorcana-head-only-development-curve/1', models=[])
    entry = dict(tag=tag, step=step, valid=True, complete=True,
                 **{k: validated['metrics'][k] for k in ('games', 'score', 'lower95', 'upper95')},
                 model_sha256=validated['identity']['bin_sha256'],
                 source=dict(path=str(result_path), sha256=S.digest(result_path)))
    old['models'] = [m for m in old['models'] if m['tag'] != tag] + [entry]
    old['models'].sort(key=lambda m: -1 if m['step'] is None else m['step'])
    old.update(reporting_only=True, selection_truth=False, strength_claim=False)
    atomic(path, old)


def evaluate(out, candidate, fit_path):
    out.mkdir(parents=True, exist_ok=False)
    job = RepairJob(out, 1720)
    try:
        job.check()
        policy, step, tag = admitted_candidate(candidate, fit_path)
        fixed_tasks()
        job.run(eval_command(Path(policy['net_file']), out / 'native'), 'games')
        _, measured, runtime, sources = _native(out, policy, TASKS, MANIFEST)
        sources = with_evidence(sources, [fit_path])
        result = dict(format=FORMAT, complete=True, valid=True, identity=policy, candidate=policy,
                      baseline=S.model_identity(G8, ENC), **measured, native=str(out / 'native'),
                      runtime_sha256=runtime['binary_sha256'], tasks_sha256=S.digest(TASKS),
                      manifest_sha256=S.digest(MANIFEST), source_files=sources,
                      errors=0, unfinished=0, missing=0, replay_failures=0,
                      development_only=True, strength_claim=False, promotion=False,
                      fit_result=dict(path=str(Path(fit_path).resolve()), sha256=S.digest(fit_path)))
        result_path = out / 'result.json'
        atomic(result_path, result)
        checked = read_score(result_path, policy, TASKS, MANIFEST)
        publish_curve(result_path, checked, tag, step)
        job.check()
    except BaseException as exc:
        atomic(out / 'FAILED.json', dict(complete=False, reason=str(exc), promotion=False))
        raise
    finally:
        job.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('prepare', 'eval'))
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--fit-result', type=Path)
    args = parser.parse_args()
    if args.stage == 'prepare':
        print(json.dumps(prepare(args.out)), flush=True)
    else:
        S.require(args.candidate is not None, 'candidate required')
        evaluate(args.out.resolve(), args.candidate.resolve(), args.fit_result)


if __name__ == '__main__':
    main()
