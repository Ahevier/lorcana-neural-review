"""Read only the small, mirrored outputs of the bounded full-policy attempt."""
from datetime import datetime, timezone
from pathlib import Path
import json
import re

from observer.argon_reader import bounded, game_progress, load, observation, take
from observer.transfer_reader import number, obj, safe
from observer.full_policy_examples import moments_index as current_examples

RUN = 'argon-full-policy-20261128'
HEAD_RUN = 'argon-head-only-20261128'
VALUE_RUN = 'argon-value-head-20261128'
RUNS = {RUN, HEAD_RUN, VALUE_RUN}
PARENT = 'argon-repair-20261128'
G8_SHA = 'c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab'


def completed_teacher(value):
    score, lower = number(value.get('score')), number(value.get('one_sided95_lower'))
    return (value.get('valid') is True and value.get('complete') is True
            and value.get('qualifies_for_collection') is True
            and value.get('games') == 384 and value.get('deal_clusters') == 96
            and score is not None and .52 <= score <= 1
            and lower is not None and .5 < lower <= 1
            and obj(value.get('model')).get('bin_sha256') == G8_SHA
            and all(value.get(k) == 0 for k in ('errors', 'unfinished', 'missing', 'replay_failures')))


def completed_gate(value, phase):
    score, lower = number(value.get('score')), number(value.get('one_sided95_lower'))
    return (value.get('valid') is True and value.get('passed') is True
            and value.get('phase') == phase and value.get('games') == 4032
            and value.get('deal_clusters') == 1008
            and score is not None and .52 <= score <= 1
            and lower is not None and .5 < lower <= 1
            and all(value.get(k) == 0 for k in ('errors', 'unfinished', 'missing', 'replay_failures')))


def development_results(value, scheduled_steps=(0, 32, 64, 128, 256, 512, 1024)):
    """Fixed development matches select a checkpoint; they never prove strength."""
    rows = []
    raw_rows = value.get('models')
    for raw in raw_rows[:16] if isinstance(raw_rows, list) else []:
        raw = obj(raw)
        row = take(raw, ('tag', 'step', 'valid', 'complete', 'games', 'score', 'lower95', 'upper95', 'model_sha256'))
        # Initialization/parent is update zero within this attempt.
        if raw.get('tag') in {'init', 'parent'} and raw.get('step') is None:
            row['source_step'] = None
            row['step'] = 0
        score, lower, upper = (number(raw.get(k)) for k in ('score', 'lower95', 'upper95'))
        row['measured'] = (raw.get('valid') is True and raw.get('complete') is True
                           and raw.get('games') == 384 and type(row.get('step')) is int
                           and (row['step'] >= 0 if scheduled_steps is None else row['step'] in scheduled_steps)
                           and isinstance(raw.get('tag'), str) and bool(raw['tag'])
                           and isinstance(raw.get('model_sha256'), str)
                           and re.fullmatch('[0-9a-fA-F]{64}', raw['model_sha256']) is not None
                           and score is not None and lower is not None and upper is not None
                           and 0 <= lower <= score <= upper <= 1)
        rows.append(row)
    return {'phase': 'development_selection', 'independent_proof': False, 'models': rows,
            'measured_models': sum(r['measured'] for r in rows),
            'status': 'measured' if any(r['measured'] for r in rows) else 'not_measured',
            'source': 'analysis/development-summary.json'}


def value_fit_metrics(fit):
    """Keep the optimized value error distinct from diagnostic policy CE."""
    rows = []
    checkpoints = [(0, obj(fit.get('start')))]
    snapshots = fit.get('snapshots') if isinstance(fit.get('snapshots'), list) else []
    checkpoints.extend((s.get('step'), s) for s in (obj(v) for v in snapshots[:8])
                       if type(s.get('step')) is int)
    for update, snapshot in checkpoints:
        for split in ('training', 'validation'):
            cohort = obj(snapshot.get(split, snapshot.get('train') if split == 'training' else None))
            for kind in ('proof', 'full_teacher'):
                metrics = obj(cohort.get(kind))
                measured = {k: number(metrics.get(k)) for k in ('value_mse', 'value_rmse', 'policy_reference_cross_entropy',
                            'raw_policy_mismatched_records', 'max_abs_logit_difference') if number(metrics.get(k)) is not None}
                if measured:
                    rows.append({'update': update, 'split': split, 'kind': kind, **measured})
    return rows[:32]


def detail(root, folder, warnings=None):
    warnings = [] if warnings is None else warnings
    if folder.name not in RUNS:
        raise ValueError('Unsupported full-policy repair run')
    run_id, value_only = folder.name, folder.name == VALUE_RUN
    head_only = run_id in {HEAD_RUN, VALUE_RUN}
    status = load(folder, 'status.json')
    teacher = {} if head_only else load(folder, 'analysis/teacher-score.json')
    if not head_only:
        teacher['passed'] = completed_teacher(teacher)
    collected = load(folder, 'data/final/summary.json')
    fit = load(folder, 'outputs/fit-001/result.json')
    selected = load(folder, 'analysis/selected-candidate.json')
    development = development_results(load(folder, 'analysis/development-summary.json'))
    observed = observation(status)
    gates = []
    for phase in ('gate', 'confirmation'):
        value = load(folder, 'analysis/' + phase + '-score.json')
        gates.append({'id': phase, **bounded(value), 'progress': game_progress(status, phase)})
    same = (gates[0].get('candidate') is not None
            and gates[0].get('candidate') == gates[1].get('candidate') == selected.get('candidate')
            and gates[0].get('runtime_sha256') is not None
            and gates[0].get('runtime_sha256') == gates[1].get('runtime_sha256'))
    confirmed = same and all(completed_gate(g, g['id']) for g in gates)
    phase = str(status.get('stage') or ('preparing_value_head_repair' if value_only else 'preparing_head_only_repair' if head_only else 'preparing_full_policy_repair'))
    examples = {'moments': []} if head_only else current_examples(root)
    source = obj(obj(fit.get('recipe')).get('source'))
    worlds = number(obj(source.get('teacher_recipe')).get('worlds'))
    cohorts = obj(fit.get('cohort_counts'))
    ordinary = [number(cohorts.get(k)) for k in ('training/full_teacher', 'validation/full_teacher')]
    data = {'full_policy': True, 'head_only': head_only, 'value_only': value_only, 'run_id': run_id, 'stage': phase, 'status': bounded(status),
            'observation': observed, 'teacher_check': bounded(teacher),
            'teacher_progress': game_progress(status, 'teacher'),
            'collection': bounded(collected), 'fit': bounded(fit),
            'selection': bounded(selected), 'development_selection': development, 'gates': gates,
            'accepted_checkpoint': 'G8', 'deck_mutations': False, 'deck_search': False,
            'automatic_adoption': False, 'strength_confirmed': bool(confirmed),
            'examples': examples['moments'], 'prior_run': HEAD_RUN if value_only else RUN if head_only else PARENT, 'report_url': '/api/argon-report?id=' + run_id,
            'sources': ['status.json', 'analysis/teacher-score.json', 'data/final/summary.json',
                        'outputs/fit-001/result.json', 'analysis/selected-candidate.json',
                        'analysis/development-summary.json',
                        'analysis/gate-score.json', 'analysis/confirmation-score.json']}
    if head_only:
        data['sources'] = [name for name in data['sources'] if name not in {'analysis/teacher-score.json', 'data/final/summary.json'}]
        data['head_scope'] = {**take(obj(fit.get('parameter_freeze')), ('trainable_arrays', 'trainable_parameters', 'frozen_parameters', 'matches_baseline')),
                              'nonpolicy_arrays_bitwise_unchanged': fit.get('nonpolicy_arrays_bitwise_unchanged'),
                              'nonvalue_arrays_bitwise_unchanged': fit.get('nonvalue_arrays_bitwise_unchanged')}
        data['reused_data'] = {'source_run': RUN, 'records': number(obj(source.get('labels_file')).get('records')),
                               'worlds_per_nonproof_position': worlds,
                               'source_world_samples': sum(ordinary) * worlds if all(v is not None for v in ordinary) and worlds is not None else None}
    if value_only:
        data['value_fit_metrics'] = value_fit_metrics(fit)
        data['runtime'] = {'actor': 'candidate', 'critic': 'candidate:self', 'opening': 'G8',
                           'scope': 'Declared runtime; completed game identity is validated separately.'}
    if run_id in {RUN, HEAD_RUN}:
        next_run = VALUE_RUN if run_id == HEAD_RUN else HEAD_RUN
        followup = Path(root).resolve() / 'planner/runs' / next_run
        if not followup.is_symlink() and safe(followup, 'PLAN.md') is not None:
            data['followup_url'] = '/?run=' + next_run + '&view=overview'
            data['followup_kind'] = 'value' if run_id == HEAD_RUN else 'policy'
    run = {'id': run_id, 'name': 'Air: train the value readout with policy frozen' if value_only else 'Air: preserve the player, train its move head' if head_only else 'Air: learn full deeper-search policies', 'kind': 'learning_repair',
           'status': 'running' if observed['child_alive'] is True else 'waiting' if status else 'preparing',
           'created': None, 'updated_at': status.get('observed_at'), 'deck_search': False,
           'phase': phase, 'purpose': 'Fit the value readout, then test self-critic play against G8.' if value_only else 'Teach strategic decisions broadly, then test the updated player at 64 simulations against G8.',
           'experiment_scope': 'Supplied decks unchanged; no mutations, automatic adoption or long run.',
           'scope': {'description': 'Twelve training pairs; three reporting-only pairs stay outside training and gates.'},
           'progress': {'activity': phase.replace('_', ' '), 'arms': [], 'rounds_completed': 0,
                        'rounds_total': None, 'completion_recorded': phase == 'completed'},
           'process': observed, 'verdict': None}
    return {'format': 'lorcana-observer/1', 'generated_at': datetime.now(timezone.utc).isoformat(),
            'run': run, 'argon': data, 'curves': [], 'training': [], 'champions': [], 'decks': [],
            'packages': [], 'pair_coverage': None, 'events': [], 'discoveries': [], 'matchups': [],
            'handoff': {}, 'capabilities': {'deck_evolution': False, 'learning_curves': bool(fit.get('snapshots')),
            'training_metrics': bool(fit), 'current_replays': bool(examples['moments'])}, 'warnings': warnings}


def run_report(root, run_id=RUN):
    if run_id not in RUNS:
        raise ValueError('Unsupported full-policy repair report')
    folder = Path(root).resolve() / 'planner/runs' / run_id
    if folder.is_symlink() or not folder.resolve().is_relative_to(Path(root).resolve()):
        raise ValueError('Repair output must remain inside the lab')
    data = detail(root, folder)['argon']
    output = '# Bounded value-head repair\n\n' if run_id == VALUE_RUN else '# Bounded head-only repair\n\n' if run_id == HEAD_RUN else '# Bounded full-policy learning repair\n\n'
    output += 'Accepted player: G8. Deck mutations OFF. A deeper-search teacher result is not a trained-bot improvement.\n\n'
    output += '```json\n' + json.dumps(data, ensure_ascii=False, indent=2) + '\n```\n\n'
    for name in ('PLAN.md', 'SELECTION.md', 'SELECTION_GAMES_PROTOCOL.md', 'REPORT.md'):
        path = safe(folder, name)
        if path is not None:
            output += path.read_text()[:100000] + '\n\n'
    return output
