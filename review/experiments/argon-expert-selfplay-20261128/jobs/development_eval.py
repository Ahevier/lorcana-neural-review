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

from teacher_check import L, R, R1, C, OLD, BIN, G8, ENC, RUNTIME_SHA, G8_SHA, S, P, atomic, PARENT, ORIGINAL_V6, CRITIC_MODE, validate_composed_run
import fit_validation as V
from resource_budget import BudgetJob
from teacher_check import AUDIT_BIN
from replay_knowledge import validate_knowledge_audit

FORMAT = 'lorcana-expert-development-games/1'
SEED = 98_240_000_000
SAMPLE = 'argon-expert-selfplay:development-001'
TASKS = R / 'tasks/development/all.jsonl'
MANIFEST = TASKS.with_name('manifest.json')
INITIAL = PARENT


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
            '--a-value-net', candidate, '--a-mulligan', 'value', '--a-mulligan-net', G8,
            '--name-a', 'expert-apprentice-development-candidate',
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
    validate_composed_run(run, S.digest(TASKS), 384, candidate, baseline, BIN,
                          S.load(R1 / 'outputs/gate-00/native/run.json')['engine'])
    S.require(run.get('command') == list(map(str, eval_command(Path(candidate['net_file']), native))),
              'development native command differs')
    S.require(run.get('engine') == S.load(R1 / 'outputs/gate-00/native/run.json')['engine'], 'frozen engine identity differs')
    command = S.load(folder / 'games-command.json')
    S.require(command.get('argv') == run['command'] and command.get('native_inherits_supervisor_group') is True
              and command.get('process_group') == command.get('wrapper_pid')
              and command.get('service_id') and command.get('job_id'), 'supervised command provenance differs')
    cells = S.read_eval(native, tasks, run, 384)
    binding = V.runtime_core_binding(R / 'inputs/core-runtime-binding.json', graph_sha256=candidate['graph_sha256'])
    audited = validate_knowledge_audit(folder / 'knowledge-audit', TASKS, native, 384)
    knowledge = audited['knowledge_validation']
    paths = [TASKS, MANIFEST, OLD / 'data/bank-train.json', BIN, ENC, G8, INITIAL,
             R1 / 'outputs/gate-00/native/run.json', R1 / 'inputs/source-manifest.json',
             R / 'SELECTION.md', Path(__file__), R / 'jobs/teacher_check.py',
             R / 'jobs/resource_budget.py', R / 'jobs/replay_knowledge.py', AUDIT_BIN, R / 'inputs/core-runtime-binding.json', R / 'jobs/fit_validation.py', R / 'jobs/lifecycle.py', C / 'jobs/onpolicy_supervised_job.py',
             C / 'jobs/paired_pilot_effect_v2.py', R1 / 'jobs/prepare_fixed_tasks.py',
             folder / 'games-command.json', native / 'run.json', native / 'summary.json', native / 'EVAL_ONLY']
    for model in (Path(candidate['net_file']), G8, INITIAL, ORIGINAL_V6):
        header = S.load(model)
        paths.extend((model, model.with_name(header['bin'])))
    paths.extend(sorted(native.glob('eval-*.jsonl')))
    paths.extend(map(Path, binding['input_paths']))
    sources = with_evidence(evidence(paths), [item['path'] for item in audited['evidence']])
    return cells, metrics(cells), dict(binary_sha256=RUNTIME_SHA, engine=run['engine'], settings=run['settings'], critic_mode=CRITIC_MODE), sources, knowledge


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
    fit = result.get('fit_result')
    fit_path = None
    if fit is not None:
        S.require(isinstance(fit, dict) and fit.get('path') and S.digest(fit['path']) == fit.get('sha256'), 'development fit provenance changed')
        fit_path = Path(fit['path'])
    admitted, passes, _ = admitted_candidate(Path(expected_model['net_file']), fit_path)
    S.require(admitted == expected_model and result.get('passes') == passes, 'development model is not admitted by fixed fit')
    S.require(isinstance(result.get('knowledge_validation'), dict) and result['knowledge_validation'].get('complete') is True, 'explicit complete knowledge audit required')
    cells, computed, runtime, sources, knowledge = _native(score_path.parent, expected_model, fixed_task_path, manifest_path)
    if fit_path is not None:
        sources = with_evidence(sources, [fit_path])
    S.require(result['knowledge_validation'] == knowledge, 'knowledge audit report differs from checked native evidence')
    S.require(result.get('source_files') == sources, 'development transitive evidence is incomplete or reordered')
    S.require(result.get('baseline') == S.model_identity(G8, ENC), 'development baseline identity differs')
    S.require(result.get('tasks_sha256') == S.digest(fixed_task_path)
              and result.get('manifest_sha256') == S.digest(manifest_path)
              and result.get('runtime_sha256') == runtime['binary_sha256'], 'development task/runtime identity differs')
    S.require(result.get('native') == str(score_path.parent / 'native'), 'development native path differs')
    S.require(all(result.get(k) == value for k, value in computed.items()), 'development scalar/outcome counts differ from native games')
    return dict(identity=expected_model, metrics=computed, runtime=runtime, knowledge_validation=knowledge,
                evidence=[dict(path=str(score_path), sha256=S.digest(score_path)), *sources])


def admitted_candidate(path, fit_path=None):
    return V.admitted_candidate(path, fit_path, ENC)


def publish_curve(result_path, validated, tag, step):
    path = R / 'analysis/development-summary.json'
    old = S.load(path) if path.exists() else dict(format='lorcana-expert-development-curve/1', models=[])
    entry = dict(tag=tag, passes=step, step=step, valid=True, complete=True,
                 **{k: validated['metrics'][k] for k in ('games', 'score', 'lower95', 'upper95')},
                 model_sha256=validated['identity']['bin_sha256'],
                 source=dict(path=str(result_path), sha256=S.digest(result_path)))
    old['models'] = [m for m in old['models'] if m['tag'] != tag] + [entry]
    old['models'].sort(key=lambda m: -1 if m['step'] is None else m['step'])
    old.update(reporting_only=True, selection_truth=False, strength_claim=False)
    atomic(path, old)


def evaluate(out, candidate, fit_path, max_seconds=240):
    out.mkdir(parents=True, exist_ok=False)
    job = BudgetJob(out, max_seconds, category='development')
    try:
        job.check()
        policy, step, tag = admitted_candidate(candidate, fit_path)
        fixed_tasks()
        job.run(eval_command(Path(policy['net_file']), out / 'native'), 'games')
        job.run([AUDIT_BIN, '--tasks', TASKS, '--eval-dir', out / 'native', '--out', out / 'knowledge-audit'], 'knowledge-audit')
        _, measured, runtime, sources, knowledge = _native(out, policy, TASKS, MANIFEST)
        if fit_path is not None:
            sources = with_evidence(sources, [fit_path])
        result = dict(format=FORMAT, complete=True, valid=True, identity=policy, candidate=policy,
                      baseline=S.model_identity(G8, ENC), passes=step, knowledge_validation=knowledge, **measured, native=str(out / 'native'),
                      runtime_sha256=runtime['binary_sha256'], tasks_sha256=S.digest(TASKS),
                      manifest_sha256=S.digest(MANIFEST), source_files=sources,
                      errors=0, unfinished=0, missing=0, replay_failures=0,
                      development_only=True, strength_claim=False, promotion=False,
                      fit_result=dict(path=str(Path(fit_path).resolve()), sha256=S.digest(fit_path)) if fit_path is not None else None)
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
    parser.add_argument('--max-seconds', type=int, default=240)
    args = parser.parse_args()
    if args.stage == 'prepare':
        print(json.dumps(prepare(args.out)), flush=True)
    else:
        S.require(args.candidate is not None, 'candidate required')
        evaluate(args.out.resolve(), args.candidate.resolve(), args.fit_result, args.max_seconds)


if __name__ == '__main__':
    main()
