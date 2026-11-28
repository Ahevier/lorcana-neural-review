"""Read-only adapter for the bounded Air development comparison.

This is checkpoint selection on fresh development games, plus reporting-only
constructed skill tests. No neural weights are updated and nothing is labelled
as a held-out tournament result. The reader never executes experiment code.
"""
from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path
import re

PROTOCOL = 'lorcana-air-checkpoint-skills/1'
SAFE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,159}\Z')


def is_air_eval_run(folder):
    path = folder / 'protocol.json'
    try:
        if not path.resolve().is_relative_to(folder.resolve()) or path.stat().st_size > 512 * 1024:
            return False
        return json.loads(path.read_text()).get('format') == PROTOCOL
    except (OSError, ValueError, AttributeError):
        return False


def count(value, default=0):
    return value if type(value) is int and value >= 0 else default


def snapshot(value):
    if not isinstance(value, dict):
        return None
    viewer = value.get('viewer')
    viewer = viewer if viewer in (0, 1) else None
    players = []
    for seat, player in enumerate(value.get('players', [])[:2]):
        if not isinstance(player, dict):
            continue
        entry = {key: player.get(key) for key in ('lore', 'ink', 'ready_ink', 'drops', 'inked',
                                                  'hand_count', 'deck_count', 'inkwell_count',
                                                  'public_deck_top')}
        entry['board'] = [x for x in player.get('board', [])[:40] if isinstance(x, str)]
        entry['discard'] = [x for x in player.get('discard', [])[:60] if isinstance(x, str)]
        entry['hand'] = ([x for x in player.get('hand', [])[:60] if isinstance(x, str)]
                         if seat == viewer and isinstance(player.get('hand'), list) else None)
        # These stay private even if a malformed future assessment accidentally includes them.
        entry['deck'] = entry['inkwell'] = None
        players.append(entry)
    return {'viewer': viewer, 'active': value.get('active'), 'turn': value.get('turn'),
            'winner': value.get('winner'), 'players': players}


def trace(values):
    result = []
    for value in values[:24] if isinstance(values, list) else []:
        if not isinstance(value, dict):
            continue
        result.append({key: value.get(key) for key in ('step', 'label', 'action', 'move', 'outcome')}
                      | {'snapshot': snapshot(value.get('snapshot'))})
    return result


@lru_cache(maxsize=4)
def skill_examples(folder_name, case_stamp, decision_stamp):
    folder = Path(folder_name)
    paths = [folder / 'cases.jsonl', folder / 'decisions.jsonl']
    if any(not path.resolve().is_relative_to(folder.resolve()) or path.stat().st_size > 64 * 1024 * 1024
           for path in paths):
        return []
    cases, families = {}, set()
    with paths[0].open() as stream:
        for number, line in enumerate(stream):
            if number >= 2048 or len(line) > 1024 * 1024:
                break
            try:
                row = json.loads(line)
            except ValueError:
                continue
            family, cid = row.get('family'), row.get('case')
            if not isinstance(cid, str) or not isinstance(family, str) or family in families:
                continue
            recipe = row.get('recipe') or {}
            cases[cid] = {'case': cid, 'family': family, 'constructed': True,
                          'selection_allowed': False,
                          'construction': recipe.get('construction'),
                          'initial_snapshot': snapshot(recipe.get('initial_snapshot')),
                          'verified_witness': trace(row.get('independently_verified_witness')),
                          'complete_immediate_win_set': row.get('complete_immediate_win_set') is True,
                          'decisions': []}
            families.add(family)
            if len(cases) >= 16:
                break
    with paths[1].open() as stream:
        for number, line in enumerate(stream):
            if number >= 4096 or len(line) > 1024 * 1024:
                break
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get('case') not in cases:
                continue
            case = cases[row['case']]
            if len(case['decisions']) >= 16:
                continue
            keys = ('model', 'mode', 'simulations', 'safeguard_enabled', 'steps',
                    'raw_policy_probability_of_verified_immediate_wins',
                    'first_move_terminal_win', 'first_move_preserves_verified_win',
                    'alternative_failure_not_established', 'won_before_control_or_turn_passed')
            case['decisions'].append({key: row.get(key) for key in keys}
                                     | {'trace': trace(row.get('trace')),
                                        'trace_truncated': len(row.get('trace') or []) > 24})
    return list(cases.values())


def air_eval_detail(root, folder, warnings):
    from observer.reader import _read
    protocol = _read(folder, 'protocol.json', warnings) or {}
    status = _read(folder, 'status.json', warnings) or {}
    results = _read(folder, 'results.json', warnings) or {}
    jobs_doc = _read(folder, 'jobs.json', warnings) or {}
    specs = jobs_doc.get('jobs', []) if isinstance(jobs_doc, dict) else jobs_doc
    specs = [row for row in specs[:16] if isinstance(row, dict) and SAFE.fullmatch(str(row.get('id', '')))]
    scored = {row.get('id'): row for row in results.get('jobs', []) if isinstance(row, dict)}
    runtime = status.get('jobs') or {}
    jobs = []
    for spec in specs:
        jid = spec['id']
        state, measurement = runtime.get(jid) or {}, scored.get(jid) or {}
        target = count(spec.get('target_games'))
        done = max(count(state.get('games_recorded')), count(measurement.get('records_seen')))
        jobs.append({'id': jid, 'a': spec.get('a'), 'b': spec.get('b'),
                     'purpose': spec.get('purpose'), 'primary': spec.get('primary') is True,
                     'games_recorded': min(done, target), 'games_planned': target,
                     'status': state.get('status', 'queued'),
                     'measurement': measurement, 'wall_seconds': state.get('wall_seconds'),
                     'active': status.get('current_job') == jid and status.get('stage') == 'running'})
    skills = _read(folder, 'skills/summary.json', warnings) or {}
    skill_progress = _read(folder, 'skills/progress.json', warnings) or {}
    examples = []
    if skills:
        try:
            c, d = folder / 'skills/cases.jsonl', folder / 'skills/decisions.jsonl'
            examples = skill_examples(str(folder / 'skills'), c.stat().st_mtime_ns, d.stat().st_mtime_ns)
        except (OSError, ValueError, TypeError) as exc:
            warnings.append('Skill examples are not yet readable: ' + type(exc).__name__)
    stage = status.get('stage', 'not_started')
    updated = status.get('updated_at') or results.get('at') or protocol.get('authorized_at')
    progress = {'games_completed': sum(row['games_recorded'] for row in jobs),
                'games_planned': sum(row['games_planned'] for row in jobs),
                'comparisons_completed': sum(row['status'] == 'complete' for row in jobs),
                'comparisons_planned': len(jobs), 'current_job': status.get('current_job')}
    run = {'id': folder.name, 'name': 'Air checkpoint and finish comparison',
           'kind': 'air_evaluation', 'status': 'completed' if stage == 'complete' else stage,
           'created': protocol.get('authorized_at'), 'updated_at': updated,
           'experiment_scope': protocol.get('scope'),
           'purpose': 'Frozen checkpoints are compared on fresh development games. The primary result can select the next checkpoint; skill tests are reporting-only. No neural weights or decks are trained here.',
           'deck_search': False, 'training': False, 'evaluation_only': True,
           'phase': 'development', 'checkpoint_selection': True,
           'deadline_eastern': protocol.get('deadline_eastern'),
           'progress': progress, 'process': {'state': 'remote_snapshot',
                                           'machine': status.get('machine', 'MacBook Air'),
                                           'recorded_stage': stage}}
    assessment = {'status': status, 'jobs': jobs, 'protocol': protocol,
                  'recommendation': results.get('recommendation'),
                  'skills': skills, 'skill_progress': skill_progress, 'examples': examples,
                  'methods': {'match_scope': 'Fresh development decks/deals from twelve training pairs; three withheld pairs excluded.',
                              'selection': 'Only the completed primary comparison selects a checkpoint. A005 remains a control.',
                              'skill_scope': 'Constructed tactical tests, not full tournament games; these results do not select a checkpoint.',
                              'immediate_metric': 'Choosing an immediate winning move and finishing before control passes are separate metrics. A different first action can still preserve a win.'}}
    return {'format': 'lorcana-observer/1', 'generated_at': datetime.now(timezone.utc).isoformat(),
            'run': run, 'air_evaluation': assessment, 'warnings': warnings,
            'training': [], 'curves': [], 'champions': [], 'decks': [], 'packages': [],
            'events': [], 'discoveries': [], 'matchups': [], 'handoff': {}, 'pair_coverage': None,
            'capabilities': {'checkpoint_comparisons': True, 'training_metrics': False,
                             'finish_assessment': bool(skills), 'finish_examples': bool(examples)}}
