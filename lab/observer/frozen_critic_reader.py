"""Read-only R6 composition comparison. No fitting, models, tasks or game loads."""
from datetime import datetime, timezone
from pathlib import Path
import json

from observer.argon_reader import bounded, game_progress, load, observation, take
from observer.full_policy_reader import completed_gate, development_results
from observer.transfer_reader import number, obj, safe, read

RUN = 'argon-frozen-critic-20261128'
PARENT = 'argon-expert-selfplay-20261128'
TAGS = ('parent', 'pass01', 'pass04', 'pass12')


def detail(root, folder, warnings=None):
    if folder.name != RUN:
        raise ValueError('Unsupported frozen-critic comparison')
    status, activation = load(folder, 'status.json'), load(folder, 'inputs/activation.json')
    activated = (activation.get('format') == 'lorcana-frozen-critic-activation/1'
                 and activation.get('complete') is True and activation.get('training') is False
                 and activation.get('new_budget') is False and activation.get('reused_development') is True
                 and activation.get('new_development_deals') is False)
    aggregate = load(folder, 'analysis/development-summary.json')
    aggregate_models = aggregate.get('models') if isinstance(aggregate.get('models'), list) else []
    reports, paired = [], []
    for tag in TAGS:
        report = load(folder, f'outputs/development-{tag}/result.json')
        valid = (report.get('format') == 'lorcana-frozen-critic-development-games/1'
                 and report.get('complete') is True and report.get('valid') is True
                 and report.get('training') is False and obj(report.get('runtime')).get('critic_mode') == 'originalG8'
                 and all(report.get(k) == 0 for k in ('errors', 'unfinished', 'missing', 'replay_failures'))
                 and obj(report.get('knowledge_validation')).get('complete') is True)
        if not valid: continue
        metrics = obj(report.get('metrics'))
        reports.append({'tag': tag, 'step': report.get('passes'), 'complete': True, 'valid': True,
                        'model_sha256': obj(report.get('identity')).get('bin_sha256'),
                        **take(metrics, ('games', 'score', 'lower95', 'upper95'))})
        effect = obj(report.get('paired_self_critic'))
        if effect.get('reporting_only') is True and effect.get('reused_development') is True:
            paired.append({'tag': tag, **take(effect, ('games', 'deal_clusters', 'score_difference_frozen_minus_self',
                           'lower95', 'upper95', 'reporting_only', 'reused_development', 'randomness'))})
    models = []
    for raw in aggregate_models or reports:
        raw = obj(raw)
        models.append({**raw, 'step': raw.get('step', raw.get('passes'))})
    development = development_results({'models': models}, scheduled_steps=None)
    selected = obj(read(folder, 'analysis/selected-candidate.json', {}, limit=8 * 1024 * 1024))
    gates = []
    for phase in ('gate', 'confirmation'):
        value = load(folder, f'analysis/{phase}-score.json')
        gates.append({'id': phase, **bounded(value), 'progress': game_progress(status, phase)})
    same = (selected.get('format') == 'lorcana-argon-frozen-critic-game-selection/1'
            and selected.get('valid') is True and selected.get('complete') is True and selected.get('status') == 'selected'
            and gates[0].get('candidate') is not None
            and gates[0].get('candidate') == gates[1].get('candidate') == selected.get('candidate')
            and gates[0].get('runtime_sha256') is not None
            and gates[0].get('runtime_sha256') == gates[1].get('runtime_sha256')
            and all(g.get('critic_mode') == 'originalG8' for g in gates))
    observed = observation(status)
    stage = str(status.get('stage') or 'preparing_frozen_critic_comparison')
    data = {'frozen_critic': True, 'run_id': RUN, 'stage': stage, 'status': bounded(status),
            'observation': observed, 'activation': take(activation, ('format', 'complete', 'root_review_required',
                'development_allowance_seconds', 'new_budget', 'reused_development', 'new_development_deals', 'training')),
            'activated': activated, 'new_fit': False, 'reused_development': True,
            'runtime': {'actor': 'unchanged R5 checkpoint', 'critic': 'originalG8', 'opening': 'originalG8'},
            'development_selection': development, 'paired_effects': paired, 'selection': bounded(selected),
            'gates': gates, 'accepted_checkpoint': 'G8', 'deck_mutations': False, 'deck_search': False,
            'automatic_adoption': False, 'strength_confirmed': bool(same and all(completed_gate(g, g['id']) for g in gates)),
            'examples': [], 'prior_run': PARENT, 'report_url': '/api/argon-report?id=' + RUN,
            'sources': ['status.json', 'inputs/activation.json', 'analysis/development-summary.json',
                        'outputs/development-parent|pass01|pass04|pass12/result.json',
                        'analysis/selected-candidate.json', 'analysis/gate-score.json', 'analysis/confirmation-score.json']}
    run = {'id': RUN, 'name': 'Air: unchanged actors with the G8 critic', 'kind': 'learning_repair',
           'status': 'running' if observed['child_alive'] is True else 'waiting' if activated or status else 'preparing',
           'created': None, 'updated_at': status.get('observed_at'), 'deck_search': False, 'phase': stage,
           'purpose': 'Compare unchanged R5 actors with original G8 critic/openers on reused development deals.',
           'experiment_scope': 'No fitting or collection. Reused development selects; independent gates qualify.',
           'scope': {'description': 'Fixed twelve-pair source bank; deck mutations OFF; original G8 accepted.'},
           'progress': {'activity': stage.replace('_', ' '), 'arms': [], 'rounds_completed': 0, 'rounds_total': None,
                        'completion_recorded': stage == 'completed'}, 'process': observed, 'verdict': None}
    return {'format': 'lorcana-observer/1', 'generated_at': datetime.now(timezone.utc).isoformat(),
            'run': run, 'argon': data, 'curves': [], 'training': [], 'champions': [], 'decks': [], 'packages': [],
            'pair_coverage': None, 'events': [], 'discoveries': [], 'matchups': [], 'handoff': {},
            'capabilities': {'deck_evolution': False, 'learning_curves': False, 'training_metrics': False, 'current_replays': False},
            'warnings': [] if warnings is None else warnings}


def run_report(root):
    base = Path(root).resolve()
    folder = base / 'planner/runs' / RUN
    if folder.is_symlink() or not folder.resolve().is_relative_to(base):
        raise ValueError('Frozen-critic output must remain inside the lab')
    data = detail(root, folder)['argon']
    fence = chr(96) * 3
    output = '# Unchanged R5 actors with the original G8 critic\n\nNo fitting or new data. Development deals are reused. Accepted player: G8; mutations OFF.\n\n'
    output += fence + 'json\n' + json.dumps(data, ensure_ascii=False, indent=2) + '\n' + fence + '\n\n'
    for name in ('PLAN.md', 'SELECTION.md', 'FROZEN_PROBE_BINDING.md', 'REPORT.md'):
        path = safe(folder, name)
        if path is not None: output += path.read_text()[:100000] + '\n\n'
    return output
