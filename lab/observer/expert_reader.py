"""Prospective expert-self-play view: fixed small native metadata only."""
from datetime import datetime, timezone
from pathlib import Path
import json

from observer.argon_reader import bounded, game_progress, load, observation, take
from observer.full_policy_reader import completed_gate, development_results, G8_SHA
from observer.transfer_reader import obj, number, safe, read

RUN = 'argon-expert-selfplay-20261128'
PARENT = 'argon-value-head-20261128'
COLLECTOR = 'lorcana-expert-selfplay-data/1'
AGGREGATE = 'lorcana-expert-selfplay-aggregate/1'
FITS = ('pass01', 'pass04', 'pass12')


def completed_collection(value, aggregate=False):
    expected = value.get('expected_games')
    return (value.get('format') == (AGGREGATE if aggregate else COLLECTOR) and value.get('valid') is True
            and value.get('complete') is True and value.get('training_data') is True
            and type(expected) is int and expected > 0
            and (expected == 768 if aggregate else True)
            and all(value.get(k) == expected for k in ('games', 'completed', 'verified_games'))
            and all(value.get(k) == 0 for k in ('errors', 'unfinished', 'missing_games', 'verify_failed', 'knowledge_failures'))
            and obj(value.get('teacher')).get('bin_sha256') == G8_SHA)


def detail(root, folder, warnings=None):
    if folder.name != RUN:
        raise ValueError('Unsupported expert-self-play run')
    status = load(folder, 'status.json')
    aggregate = load(folder, 'data/expert/summary.json')
    native_run = load(folder, 'data/expert/run.json')
    native_present = native_run.get('format') == AGGREGATE or aggregate.get('format') == AGGREGATE
    shards = []
    for index in range(24):
        base = f'data/collection/shard-{index:03}/'
        summary, run = load(folder, base + 'summary.json'), load(folder, base + 'run.json')
        native_present |= run.get('format') == COLLECTOR or summary.get('format') == COLLECTOR
        if summary:
            shards.append({'index': index, 'accepted': completed_collection(summary),
                           **take(summary, ('complete', 'valid', 'games', 'expected_games', 'completed', 'verified_games',
                                            'errors', 'unfinished', 'missing_games', 'verify_failed', 'knowledge_failures', 'decisions'))})
    ready = completed_collection(aggregate, aggregate=True)
    fits = []
    for tag in FITS:
        stats = load(folder, f'outputs/fit-{tag}/train.stats.json')
        available = stats.get('format') == 'lorcana-cardnet-train/1'
        native_present |= available
        training = obj(stats.get('training')) if available else {}
        fits.append({'tag': tag, 'available': available, 'steps': number(training.get('steps')),
                     'training': take(training, ('steps', 'passes', 'batch', 'lr', 'wd', 'q_weight', 'value_weight',
                                                'records', 'held_out_start', 'held_out_end', 'per_pass', 'seconds')),
                     'native': take(stats, ('format', 'out_sha256', 'bin_sha256')) if available else {}})
    selected = obj(read(folder, 'analysis/selected-candidate.json', {}, limit=8 * 1024 * 1024))
    gates = []
    for phase in ('gate', 'confirmation'):
        score = load(folder, f'analysis/{phase}-score.json')
        gates.append({'id': phase, **bounded(score), 'progress': game_progress(status, phase)})
        native_present |= score.get('valid') is True and number(score.get('games'), 0) > 0
    same = (gates[0].get('candidate') is not None
            and gates[0].get('candidate') == gates[1].get('candidate') == selected.get('candidate')
            and gates[0].get('runtime_sha256') is not None
            and gates[0].get('runtime_sha256') == gates[1].get('runtime_sha256'))
    observed = observation(status)
    if not native_present:
        observed = {**observed, 'state': 'not_running', 'child_alive': None,
                    'reason': 'No native expert collection, fitting or gameplay artifact is published.'}
    phase = str(status.get('stage') or 'prepared_only')
    collection = {'ready': ready,
                  'aggregate': take(aggregate, ('format', 'complete', 'valid', 'games', 'expected_games', 'completed', 'verified_games',
                                               'errors', 'unfinished', 'missing_games', 'verify_failed', 'knowledge_failures', 'decisions')),
                  'completed_games': aggregate.get('completed') if ready else sum(number(s.get('completed'), 0) for s in shards if s['accepted']),
                  'records': aggregate.get('decisions') if ready else sum(number(s.get('decisions'), 0) for s in shards if s['accepted']),
                  'accepted_shards': sum(s['accepted'] for s in shards), 'shards': shards}
    data = {'expert_selfplay': True, 'run_id': RUN, 'prepared_only': not native_present, 'stage': phase,
            'status': bounded(status), 'observation': observed, 'collection': collection, 'fits': fits,
            'development_selection': development_results(load(folder, 'analysis/development-summary.json'), scheduled_steps=None),
            'selection': bounded(selected), 'gates': gates, 'accepted_checkpoint': 'G8',
            'strength_confirmed': bool(same and all(completed_gate(g, g['id']) for g in gates)),
            'deck_mutations': False, 'deck_search': False, 'automatic_adoption': False,
            'examples': [], 'prior_run': PARENT, 'report_url': '/api/argon-report?id=' + RUN,
            'sources': ['status.json', 'data/expert/run.json', 'data/expert/summary.json',
                        'data/collection/shard-000..023/{run,summary}.json',
                        'outputs/fit-pass01|04|12/train.stats.json', 'analysis/development-summary.json',
                        'analysis/selected-candidate.json', 'analysis/gate-score.json', 'analysis/confirmation-score.json']}
    run = {'id': RUN, 'name': 'Air: fresh expert trajectories and small learner fits', 'kind': 'learning_repair',
           'status': 'prepared_only' if not native_present else 'running' if observed['child_alive'] is True else 'waiting',
           'created': None, 'updated_at': status.get('observed_at'), 'deck_search': False, 'phase': phase,
           'purpose': 'Contingent expert-game collection, then separately measured learner fitting and gameplay.',
           'experiment_scope': 'Prepared contingency; native evidence determines executed stages. G8 accepted; mutations OFF.',
           'scope': {'description': 'Fixed supplied decks. Expert games, learner fitting and independent gameplay remain separate.'},
           'progress': {'activity': phase.replace('_', ' '), 'arms': [], 'rounds_completed': 0, 'rounds_total': None,
                        'completion_recorded': False}, 'process': observed, 'verdict': None}
    return {'format': 'lorcana-observer/1', 'generated_at': datetime.now(timezone.utc).isoformat(), 'run': run, 'argon': data,
            'curves': [], 'training': [], 'champions': [], 'decks': [], 'packages': [], 'pair_coverage': None,
            'events': [], 'discoveries': [], 'matchups': [], 'handoff': {},
            'capabilities': {'deck_evolution': False, 'learning_curves': any(f['available'] for f in fits),
                             'training_metrics': any(f['available'] for f in fits), 'current_replays': False},
            'warnings': [] if warnings is None else warnings}


def run_report(root):
    base = Path(root).resolve()
    folder = base / 'planner/runs' / RUN
    if folder.is_symlink() or not folder.resolve().is_relative_to(base):
        raise ValueError('Expert-self-play output must remain inside the lab')
    data = detail(root, folder)['argon']
    output = '# Prospective expert-self-play follow-up\n\nAccepted player: G8. Deck mutations OFF.\n\n'
    output += 'Expert data generation is not learner training or an independent strength result.\n\n'
    fence = chr(96) * 3
    output += fence + 'json\n' + json.dumps(data, ensure_ascii=False, indent=2) + '\n' + fence + '\n\n'
    for name in ('PLAN.md', 'DATA_CONTRACT.md', 'SELECTION.md', 'REPORT.md'):
        path = safe(folder, name)
        if path is not None:
            output += path.read_text()[:100000] + '\n\n'
    return output
