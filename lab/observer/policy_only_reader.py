"""Output-only fixed R7/R8 ablations; never models or game records."""
from datetime import datetime, timezone
import json
from pathlib import Path

from observer.argon_reader import bounded, game_progress, load, observation, take
from observer.full_policy_reader import completed_gate, development_results
from observer.transfer_reader import number, obj, read, safe

RUN = 'argon-policy-only-20261128'
R8 = 'argon-no-weight-decay-20261128'
PARENT = 'argon-frozen-critic-20261128'
DATA_RUN = 'argon-expert-selfplay-20261128'
LABELS = {'parent': 'Original V6 · cached R6', 'pass12': 'Joint-loss pass12 · cached R6'}


def valid_development(value, current=False, no_weight_decay=False):
    expected = ('lorcana-no-weight-decay-development-games/1' if no_weight_decay else 'lorcana-policy-only-development-games/1') if current else 'lorcana-frozen-critic-development-games/1'
    return (value.get('format') == expected
            and value.get('complete') is True and value.get('valid') is True
            and value.get('training') is False and obj(value.get('runtime')).get('critic_mode') == 'originalG8'
            and all(value.get(k) == 0 for k in ('errors', 'unfinished', 'missing', 'replay_failures'))
            and obj(value.get('metrics')).get('games') == 384
            and obj(value.get('metrics')).get('deal_clusters') == 96
            and obj(value.get('knowledge_validation')).get('complete') is True
            and obj(value.get('knowledge_validation')).get('knowledge_failures') == 0)


def detail(root, folder, warnings=None):
    run_id, no_decay = folder.name, folder.name == R8
    if run_id not in (RUN, R8):
        raise ValueError('Unsupported policy-only ablation')
    status = load(folder, 'status.json')
    stats, result = load(folder, 'outputs/fit-001/train.stats.json'), load(folder, 'outputs/fit-001-check/result.json')
    training = obj(stats.get('training'))
    available = (stats.get('format') == 'lorcana-cardnet-train/1'
                 and training.get('value_weight') == 0 and training.get('passes') == 12
                 and (not no_decay or training.get('wd') == 0
                      and obj(training.get('reader')).get('residual_decay') == 1
                      and obj(training.get('reader')).get('residual_drop') == .25))
    sentinel = obj(result.get('unused_value_head_sentinel'))
    verified = (available and result.get('format') == ('lorcana-no-weight-decay-generic-fit/1' if no_decay else 'lorcana-policy-only-generic-fit/1')
                and result.get('complete') is True and result.get('finite_weights') is True and result.get('value_weight') == 0)
    if no_decay:
        verified = (verified and result.get('generic_wd') == 0 and result.get('residual_decay') == 1
                    and result.get('residual_drop') == .25 and sentinel.get('arrays') == ['wv', 'bv']
                    and sentinel.get('bitwise_unchanged') is True
                    and isinstance(sentinel.get('initial_sha256'), str)
                    and sentinel.get('initial_sha256') == sentinel.get('final_sha256'))
    fit = {'tag': 'pass12', 'available': available, 'verified_complete': verified,
           'steps': number(training.get('steps')) if available else None,
           'training': take(training, ('steps', 'passes', 'batch', 'lr', 'wd', 'q_weight', 'value_weight',
                                     'records', 'reader', 'held_out_start', 'held_out_end', 'per_pass', 'seconds')) if available else {},
           'native': take(stats, ('format', 'out_sha256', 'bin_sha256')) if available else {},
           'result': take(result, ('format', 'complete', 'finite_weights', 'steps', 'total_draws', 'value_weight',
                                   'generic_wd', 'residual_decay', 'residual_drop', 'unused_value_head_sentinel'))}
    old_folder = Path(root).resolve() / 'planner/runs' / PARENT
    r7_folder = Path(root).resolve() / 'planner/runs' / RUN
    data_folder = Path(root).resolve() / 'planner/runs' / DATA_RUN
    aggregate = load(data_folder, 'data/expert/summary.json')
    reused_data = {}
    if (aggregate.get('format') == 'lorcana-expert-selfplay-aggregate/1'
            and aggregate.get('complete') is True and aggregate.get('valid') is True):
        reused_data = {'source_run': DATA_RUN, 'reused': True, 'records': aggregate.get('records'),
                       'games': aggregate.get('games'), 'train': obj(aggregate.get('generic_split')).get('train'),
                       'held_out': obj(aggregate.get('generic_split')).get('held_out')}
    report = load(folder, 'outputs/development-001/result.json')
    current = valid_development(report, current=True, no_weight_decay=no_decay)
    controls, models, paired = [], [], []
    labels = {**LABELS, **({'r7': 'Policy-only wd0.0001 · cached R7'} if no_decay else {})}
    for tag, label in labels.items():
        old = (obj(obj(report.get('controls')).get(tag)) if current else
               load(r7_folder, 'outputs/development-001/result.json') if tag == 'r7' else
               load(old_folder, f'outputs/development-{tag}/result.json'))
        if not current and not valid_development(old, current=tag == 'r7'):
            continue
        metrics = obj(old.get('metrics'))
        if metrics.get('games') != 384 or metrics.get('deal_clusters') != 96:
            continue
        controls.append({'tag': tag, 'label': label, 'cached': True, 'source_run': RUN if tag == 'r7' else PARENT,
                         'identity': take(obj(old.get('identity')), ('bin_sha256', 'net_sha256')),
                         'score_report': take(obj(old.get('score_report')), ('path', 'sha256')),
                         'metrics': take(metrics, ('games', 'deal_clusters', 'score', 'lower95', 'upper95'))})
        models.append({'tag': label, 'step': 0 if tag == 'parent' else 12, 'valid': True, 'complete': True,
                       'model_sha256': obj(old.get('identity')).get('bin_sha256'),
                       **take(metrics, ('games', 'score', 'lower95', 'upper95'))})
        effect = obj(obj(report.get('paired_differences')).get(tag)) if current else {}
        if effect.get('reporting_only') is True and effect.get('reused_development') is True:
            paired.append({'tag': tag, 'control_label': label,
                           'score_difference_policy_only_minus_control': effect.get('score_difference_frozen_minus_self'),
                           **take(effect, ('games', 'deal_clusters', 'lower95', 'upper95', 'randomness', 'reporting_only'))})
    if current:
        models.append({'tag': 'Policy-only wd0 · R8' if no_decay else 'Policy-only pass12 · R7', 'step': 12, 'valid': True, 'complete': True,
                       'model_sha256': obj(report.get('identity')).get('bin_sha256'),
                       **take(obj(report.get('metrics')), ('games', 'score', 'lower95', 'upper95'))})
    development = development_results({'models': models}, scheduled_steps=None)
    development['source'] = 'outputs/development-001/result.json + fixed cached R6' + ('/R7' if no_decay else '') + ' controls'
    selected = obj(read(folder, 'analysis/selected-candidate.json', {}, limit=8 * 1024 * 1024))
    gates = [{'id': phase, **bounded(load(folder, f'analysis/{phase}-score.json')), 'progress': game_progress(status, phase)}
             for phase in ('gate', 'confirmation')]
    same = (selected.get('format') == ('lorcana-argon-no-weight-decay-game-selection/1' if no_decay else 'lorcana-argon-policy-only-game-selection/1')
            and selected.get('valid') is True and selected.get('complete') is True and selected.get('status') == 'selected'
            and selected.get('candidate') is not None
            and all(g.get('candidate') == selected['candidate'] and g.get('campaign') == run_id
                    and g.get('critic_mode') == 'originalG8' and g.get('complete') is True
                    and g.get('knowledge_failures') == 0 for g in gates)
            and gates[0].get('runtime_sha256') is not None and gates[0].get('runtime_sha256') == gates[1].get('runtime_sha256'))
    prior_run = RUN if no_decay else PARENT
    previous_gate = load(r7_folder if no_decay else old_folder, 'analysis/gate-score.json')
    prior_context = {}
    if (previous_gate.get('valid') is True and previous_gate.get('complete') is True and previous_gate.get('passed') is False
            and previous_gate.get('games') == 4032 and previous_gate.get('deal_clusters') == 1008):
        prior_context = {'run': prior_run, 'scope': 'prior failed gate, not a current-run result',
                         **take(previous_gate, ('games', 'score', 'lower95', 'upper95', 'passed')),
                         'url': '/?run=' + prior_run + '&view=overview'}
    native_present = available or current or any(number(g.get('games'), 0) > 0 for g in gates)
    observed = observation(status)
    if not native_present:
        observed = {**observed, 'state': 'not_running', 'child_alive': None,
                    'reason': 'No native current-run fit or gameplay artifact is published.'}
    stage = str(status.get('stage') or 'prepared_only')
    failed_gate = any(g.get('complete') is True and g.get('valid') is True and g.get('passed') is False for g in gates)
    no_candidate = selected.get('complete') is True and selected.get('valid') is True and selected.get('status') == 'no_candidate'
    terminal = status.get('terminal') is True or failed_gate or no_candidate
    terminal_state = ('failed' if failed_gate or no_candidate or 'fail' in stage.lower() else
                      'stopped' if any(word in stage.lower() for word in ('stop', 'incomplete', 'budget')) else 'complete') if terminal else None
    if terminal:
        observed = {**observed, 'state': 'not_running', 'child_alive': False,
                    'reason': 'Recorded terminal outcome: ' + terminal_state}
    data = {'policy_only': True, 'no_weight_decay': no_decay, 'run_id': run_id,
            'prepared_only': not native_present and not terminal, 'stage': stage,
            'terminal': terminal, 'terminal_state': terminal_state,
            'status': bounded(status), 'observation': observed, 'fits': [fit], 'reused_data': reused_data,
            'sole_learning_change': {'generic_wd': [.0001, 0]} if no_decay else {'value_weight': [1, 0]},
            'residual_decay': 1 if no_decay else None, 'residual_drop': .25 if no_decay else None, 'reused_development': True,
            'runtime': {'actor': 'one independently trained policy-only candidate', 'critic': 'originalG8', 'opening': 'originalG8'},
            'development_selection': development, 'development_controls': controls, 'paired_effects': paired,
            'selection': bounded(selected), 'gates': gates, 'prior_context': prior_context,
            'accepted_checkpoint': 'G8', 'strength_confirmed': bool(same and all(completed_gate(g, g['id']) for g in gates)),
            'deck_mutations': False, 'deck_search': False, 'automatic_adoption': False, 'examples': [],
            'prior_run': prior_run, 'report_url': '/api/argon-report?id=' + run_id,
            'sources': ['status.json', 'outputs/fit-001/train.stats.json', 'outputs/fit-001-check/result.json',
                        'outputs/development-001/result.json', 'analysis/selected-candidate.json',
                        'analysis/gate-score.json', 'analysis/confirmation-score.json',
                        'fixed R5 data/expert/summary.json metadata; fixed cached R6/R7 development controls']}
    run = {'id': run_id, 'name': 'Air: generic weight decay zero ablation' if no_decay else 'Air: one policy-only training ablation', 'kind': 'learning_repair',
           'status': terminal_state or ('prepared_only' if not native_present else 'running' if observed['child_alive'] is True else 'waiting'),
           'updated_at': status.get('observed_at'), 'created': None, 'deck_search': False, 'phase': stage,
           'purpose': 'Test one learning change: generic weight decay zero; keep residual decay/drop.' if no_decay else 'Test one learning change: value-loss weight zero, with original G8 critic/openers.',
           'experiment_scope': 'Same expert data and original V6 initialization. Reused development selects; fresh gates qualify.',
           'scope': {'description': 'No new collection or deck mutation; G8 remains accepted.'},
           'progress': {'activity': stage.replace('_', ' '), 'arms': [], 'rounds_completed': 0,
                        'rounds_total': None, 'completion_recorded': terminal}, 'process': observed, 'verdict': terminal_state}
    return {'format': 'lorcana-observer/1', 'generated_at': datetime.now(timezone.utc).isoformat(),
            'run': run, 'argon': data, 'curves': [], 'training': [], 'champions': [], 'decks': [], 'packages': [],
            'pair_coverage': None, 'events': [], 'discoveries': [], 'matchups': [], 'handoff': {},
            'capabilities': {'deck_evolution': False, 'learning_curves': available,
                             'training_metrics': available, 'current_replays': False}, 'warnings': warnings or []}


def run_report(root, run_id=RUN):
    base = Path(root).resolve()
    if run_id not in (RUN, R8):
        raise ValueError('Unsupported policy-only report')
    folder = base / 'planner/runs' / run_id
    if folder.is_symlink() or not folder.resolve().is_relative_to(base):
        raise ValueError('Policy-only metadata must remain inside the lab')
    data = detail(root, folder)['argon']
    fence = chr(96) * 3
    output = ('# One generic-weight-decay ablation' if run_id == R8 else '# One policy-only objective ablation') + '\n\nG8 remains accepted. Deck mutations OFF. No automatic adoption.\n\n'
    output += fence + 'json\n' + json.dumps(data, ensure_ascii=False, indent=2) + '\n' + fence + '\n\n'
    for name in ('PLAN.md', 'SELECTION.md', 'REPORT.md'):
        path = safe(folder, name)
        if path is not None:
            output += path.read_text()[:100000] + '\n\n'
    return output
