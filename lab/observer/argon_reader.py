"""Output-only view of the V6 repair. Never read corpora, weights or remote hosts."""
from datetime import datetime, timezone
from pathlib import Path
from observer.transfer_reader import obj, seq, number, text, read, safe
from observer.argon_examples import moments_index as repair_examples

RUN = 'argon-repair-20261128'
PARENT = 'air-learning-chain-20261127'
WITHHELD = {'Amber/Sapphire', 'Amethyst/Emerald', 'Ruby/Steel'}
PAIRS = ('Amber/Amethyst', 'Amber/Emerald', 'Amber/Ruby', 'Amber/Steel',
         'Amethyst/Ruby', 'Amethyst/Sapphire', 'Amethyst/Steel', 'Emerald/Ruby',
         'Emerald/Sapphire', 'Emerald/Steel', 'Ruby/Sapphire', 'Sapphire/Steel')


def is_argon_run(folder):
    if folder.name in {'argon-policy-only-20261128', 'argon-no-weight-decay-20261128'}:
        return safe(folder, 'PLAN.md') is not None
    if folder.name == 'argon-frozen-critic-20261128':
        return safe(folder, 'PLAN.md') is not None
    if folder.name == 'argon-expert-selfplay-20261128':
        return safe(folder, 'PLAN.md') is not None or safe(folder, 'DATA_CONTRACT.md') is not None
    return folder.name in {RUN, 'argon-full-policy-20261128', 'argon-head-only-20261128', 'argon-value-head-20261128'} and safe(folder, 'PLAN.md') is not None


def load(folder, path):
    return obj(read(folder, path, {}, limit=2 * 1024 * 1024))


def bounded(value, depth=0):
    """Display scalar metrics, never follow referenced files or model paths."""
    if depth > 5:
        return None
    if type(value) in (str, bool, type(None)):
        return value[:2000] if isinstance(value, str) else value
    if type(value) in (int, float):
        return number(value)
    if isinstance(value, list):
        return [bounded(v, depth + 1) for v in value[:64]]
    if isinstance(value, dict):
        return {str(k)[:120]: bounded(v, depth + 1) for k, v in list(value.items())[:64]}
    return None


def take(value, keys):
    return {k: bounded(value[k]) for k in keys if k in value}


def observation(status):
    epoch = number(status.get('observed_epoch'))
    fresh = epoch is not None and -5 <= datetime.now(timezone.utc).timestamp() - epoch <= 180
    child = status.get('owned_child_alive', status.get('child_alive'))
    alive = status.get('supervisor_alive')
    return {'state': 'running' if fresh and child is True else 'not_running' if fresh and child is False else 'unknown',
            'child_alive': child if fresh and type(child) is bool else None,
            'supervisor_alive': alive if fresh and type(alive) is bool else None,
            'ac_power': status.get('ac_power') if fresh and type(status.get('ac_power')) is bool else None,
            'stale': not fresh, 'verified_at': datetime.fromtimestamp(epoch, timezone.utc).isoformat() if fresh else None,
            'method': 'mirrored_owned_air_repair_job'}


def game_progress(status, phase):
    """Count recorded games only; a partial shard supplies no strength verdict."""
    rows, seen = [], set()
    for raw in seq(status.get(phase + '_shards'))[:12]:
        row = obj(raw)
        shard, done, planned = row.get('shard'), row.get('completed_games'), row.get('planned_games')
        if (type(shard) is not int or not 0 <= shard < 12 or shard in seen
                or type(done) is not int or type(planned) is not int or not 0 <= done <= planned or planned <= 0):
            continue
        seen.add(shard)
        rows.append({'shard': shard, 'games_recorded': done, 'games_planned': planned,
                     'complete': row.get('complete') is True and done == planned})
    return {'available': bool(rows), 'games_recorded': sum(r['games_recorded'] for r in rows),
            'games_planned': sum(r['games_planned'] for r in rows),
            'shards_completed': sum(r['complete'] for r in rows),
            'shards_planned': number(status.get(phase + '_shards_planned')), 'shards': rows,
            'source': 'status.' + phase + '_shards', 'final_score_pending': True}


def argon_detail(root, folder, warnings=None):
    if folder.name in {'argon-policy-only-20261128', 'argon-no-weight-decay-20261128'}:
        from observer.policy_only_reader import detail
        return detail(root, folder, warnings)
    if folder.name == 'argon-frozen-critic-20261128':
        from observer.frozen_critic_reader import detail
        return detail(root, folder, warnings)
    if folder.name == 'argon-expert-selfplay-20261128':
        from observer.expert_reader import detail
        return detail(root, folder, warnings)
    if folder.name in {'argon-full-policy-20261128', 'argon-head-only-20261128', 'argon-value-head-20261128'}:
        from observer.full_policy_reader import detail
        return detail(root, folder, warnings)
    warnings = [] if warnings is None else warnings
    status = load(folder, 'status.json')
    prepared = load(folder, 'data/prepared/summary.json')
    prepared_run = load(folder, 'data/prepared/run.json')
    final = load(folder, 'data/final/summary.json')
    fit = load(folder, 'outputs/fit-001/result.json')
    selected = load(folder, 'analysis/selected-candidate.json')
    observed = observation(status)
    phase = text(status.get('stage')) or 'awaiting_current_status'
    shards = []
    for i in range(8):
        value = load(folder, f'data/verification-{i:02}/summary.json')
        shards.append({'id': i, **take(value, ('complete', 'valid', 'positions', 'expected_positions', 'reliable',
                                            'remaining', 'verdict_counts', 'errors', 'budget_exhausted'))})
    measured = [s for s in shards if s.get('valid') is True and number(s.get('errors'), 0) == 0]
    verification = {'shards': shards, 'completed_shards': sum(s.get('complete') is True for s in measured),
                    'positions': sum(number(s.get('positions'), 0) for s in measured),
                    'reliable': sum(number(s.get('reliable'), 0) for s in measured),
                    'planned_positions': number(prepared.get('candidates')),
                    'final_assembled': final.get('complete') is True and final.get('valid') is True,
                    'assembled_counts': bounded(obj(final.get('counts')))}
    pair_counts = {p: {'pair': p, 'training_positions': 0, 'development_positions': 0,
                       'verified_preferences': 0, 'reverse_preferences': 0, 'gate_planned_appearances': None} for p in PAIRS}
    for key, n in obj(obj(prepared_run.get('sample')).get('counts')).items():
        parts = key.split('/')
        if len(parts) >= 4 and '/'.join(parts[:2]) in pair_counts and number(n) is not None:
            pair_counts['/'.join(parts[:2])]['development_positions' if parts[-1] == 'validation' else 'training_positions'] += n
    for shard in measured:
        for key, n in obj(shard.get('verdict_counts')).items():
            parts = key.split('/')
            if len(parts) >= 4 and '/'.join(parts[:2]) in pair_counts and number(n) is not None and parts[-1].startswith('reliable_'):
                pair_counts['/'.join(parts[:2])]['verified_preferences'] += n
                if parts[-1] == 'reliable_reverse': pair_counts['/'.join(parts[:2])]['reverse_preferences'] += n
    task_plan = load(folder, 'outputs/prepare/result.json')
    for plan in seq(task_plan.get('plans')):
        plan = obj(plan)
        if plan.get('sample_seed') == 'argon-repair:gate-001':
            for pair, n in obj(plan.get('pair_player_game_appearances')).items():
                if pair in pair_counts: pair_counts[pair]['gate_planned_appearances'] = number(n)
    # Canonical task metadata takes precedence over a preparation-wrapper copy.
    gate_manifest = load(folder, 'tasks/gate/manifest.json')
    for pair, n in obj(gate_manifest.get('pair_player_game_appearances')).items():
        if pair in pair_counts: pair_counts[pair]['gate_planned_appearances'] = number(n)
    snapshots = [take(obj(s), ('step', 'admissible', 'validation', 'training_draws_by_kind', 'training_draws_total')) for s in seq(fit.get('snapshots'))[:8]]
    fit_view = {**take(fit, ('complete', 'optimizer_steps', 'training_started', 'stop_reason', 'cohort_counts', 'training_draws_by_kind',
                           'training_draws_total', 'training_record_draws', 'frozen_value_head_unchanged', 'start')),
                'snapshots': snapshots}
    # Only actual optimizer output can establish that weights have been trained.
    fit_view['optimizer_steps'] = number(fit.get('optimizer_steps'), 0)
    fit_view['training_started'] = fit.get('training_started') is True and fit_view['optimizer_steps'] > 0
    gates = []
    for name in ('gate', 'confirmation'):
        value = load(folder, f'analysis/{name}-score.json')
        progress = game_progress(status, name)
        progress['final_score_pending'] = number(value.get('score')) is None
        gates.append({'id': name, 'progress': progress,
                      **take(value, ('phase', 'games', 'deal_clusters', 'score', 'standard_error', 'lower95',
                                     'upper95', 'one_sided95_lower', 'passed', 'errors', 'unfinished', 'missing', 'replay_failures', 'valid'))})
    cases = load(folder, 'inputs/development-cases.jsonl.manifest.json')
    examples = repair_examples(root)
    data = {'examples': examples['moments'], 'run_id': RUN, 'stage': phase, 'status': bounded(status), 'observation': observed,
            'prepared': take(prepared, ('complete', 'valid', 'games', 'records', 'candidates', 'counts', 'errors', 'unfinished', 'verify_failed')),
            'sample': take(obj(prepared_run.get('sample')), ('selection', 'pool', 'max_positions')),
            'verification': verification, 'pair_coverage': list(pair_counts.values()),
            'fit': fit_view, 'cases': take(cases, ('complete', 'counts', 'cases', 'case_seed', 'case_file_sha256')),
            'selection': take(selected, ('status', 'selected_step', 'selected_metrics', 'selected_eligibility', 'decision_written_utc',
                                          'decision_before_fresh_gate', 'candidates', 'controls', 'case_counts', 'proof_only')),
            'gates': gates, 'accepted_checkpoint': 'G8', 'deck_mutations': False, 'deck_search': False,
            'automatic_adoption': False, 'strength_confirmed': all(g.get('passed') is True and g.get('valid') is True
                and g.get('games') == 4032 and g.get('deal_clusters') == 1008
                and number(g.get('score'), 0) >= .52 and number(g.get('one_sided95_lower'), 0) > .5
                and all(g.get(k) == 0 for k in ('errors', 'unfinished', 'missing', 'replay_failures')) for g in gates),
            'prior_run': PARENT, 'report_url': '/api/argon-report?id=' + RUN,
            'sources': ['status.json', 'data/prepared/summary.json', 'data/prepared/run.json', 'data/verification-00..07/summary.json',
                        'data/final/summary.json', 'outputs/fit-001/result.json', 'analysis/selected-candidate.json',
                        'tasks/gate/manifest.json', 'analysis/gate-score.json', 'analysis/confirmation-score.json']}
    updated = status.get('updated_at') or status.get('observed_at') or observed['verified_at'] or selected.get('decision_written_utc')
    current = 'running' if observed['child_alive'] is True else 'waiting' if observed['child_alive'] is False else 'in_progress' if status else 'preparing'
    if phase in {'complete', 'completed', 'stopped', 'error', 'blocked'}: current = phase
    followup = Path(root).resolve() / 'planner/runs/argon-full-policy-20261128'
    if not followup.is_symlink() and safe(followup, 'PLAN.md') is not None:
        data['followup_url'] = '/?run=argon-full-policy-20261128&view=overview'
    run = {'id': RUN, 'name': 'Air: repair the lessons and action inputs', 'kind': 'learning_repair',
           'status': current, 'created': None, 'updated_at': updated, 'deck_search': False,
           'phase': phase, 'purpose': 'Fix verified encoding and training defects, then test an updated player against G8.',
           'experiment_scope': 'Fixed supplied decks; mutations OFF. No automatic adoption or long run.',
           'scope': {'description': 'Twelve fixed training pairs; three reporting-only pairs stay outside fitting and gates.'},
           'progress': {'activity': phase.replace('_', ' '), 'arms': [], 'rounds_completed': 0, 'rounds_total': None,
                        'completion_recorded': phase in {'complete', 'completed'}}, 'process': observed, 'verdict': None}
    return {'format': 'lorcana-observer/1', 'generated_at': datetime.now(timezone.utc).isoformat(), 'run': run,
            'argon': data, 'curves': [], 'training': [], 'champions': [], 'decks': [], 'packages': [],
            'pair_coverage': None, 'events': [], 'discoveries': [], 'matchups': [], 'handoff': {},
            'capabilities': {'deck_evolution': False, 'learning_curves': bool(snapshots), 'training_metrics': bool(fit), 'current_replays': bool(examples['moments'])},
            'warnings': warnings}


def run_report(root):
    folder = Path(root).resolve() / 'planner/runs' / RUN
    if folder.is_symlink() or not folder.resolve().is_relative_to(Path(root).resolve()):
        raise ValueError('Repair output must remain inside the lab')
    data = argon_detail(root, folder)['argon']
    import json
    output = '# Current V6 training repair\n\nAccepted checkpoint: G8. Deck mutations and deck search: OFF.\n\n'
    output += 'Current phase: ' + data['stage'] + '.\n\n'
    output += 'Data replay, verification and step-zero migration are not learning. Only a fitted candidate with passing fresh gate and independent confirmation demonstrates the required gameplay improvement. No automatic deployment follows.\n\n'
    output += '```json\n' + json.dumps(data, ensure_ascii=False, indent=2) + '\n```\n\n'
    for name in ('PLAN.md', 'SELECTION.md'):
        path = safe(folder, name)
        if path is not None:
            with path.open('rb') as stream: raw = stream.read(128 * 1024 + 1)
            if len(raw) <= 128 * 1024: output += raw.decode('utf-8') + '\n\n'
    return output.encode('utf-8')
