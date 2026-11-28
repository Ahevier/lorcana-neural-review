#!/usr/bin/env python3
"""AIR ONLY: select actual evaluation games, then package already-replayed frames.

No engine, subprocess, model loader, inference or search is imported or invoked.
The separate approved native replay command must run on Air between these steps.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

RUN = Path(__file__).resolve().parents[1]
LAB = RUN.parents[2]
sys.path.insert(0, str(LAB))
from observer.transfer_reader import frame

G8 = 'c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab'
SELECTION = 'lorcana-argon-expert-game-selection/1'


def require(ok, why):
    if not ok: raise ValueError(why)


def load(path):
    return json.loads(Path(path).read_text())


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def artifact(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), 'Missing/symbolic artifact: ' + str(path))
    return {'path': str(path.resolve()), 'sha256': sha(path)}


def checked(item):
    require(artifact(item['path']) == item, 'Changed source artifact: ' + item['path'])
    return Path(item['path'])


def write(path, value):
    path = Path(path)
    require(not path.exists(), 'Never overwrite a replay artifact: ' + str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    require(len(raw.encode()) <= 8 * 1024 * 1024, 'Replay metadata exceeds 8 MiB bound')
    path.write_text(raw)


def rows(path):
    with Path(path).open() as stream:
        for line_number, line in enumerate(stream, 1):
            if line.strip(): yield line_number, line.rstrip('\n'), json.loads(line)


def flag(command, key):
    require(command.count(key) == 1, 'Missing/duplicate native flag: ' + key)
    return command[command.index(key) + 1]


def selection():
    path = RUN / 'analysis/selected-candidate.json'
    value = load(path)
    require(value.get('format') == SELECTION and value.get('complete') is True and value.get('valid') is True
            and value.get('status') == 'selected', 'No complete immutable R5 candidate selection')
    candidate = value.get('candidate', {})
    require(all(re.fullmatch('[0-9a-f]{64}', str(candidate.get(k, ''))) for k in ('bin_sha256', 'net_sha256')),
            'Candidate model hashes are missing')
    return value, artifact(path)


def valid_score(value):
    return (value.get('complete') is True and value.get('valid') is True
            and all(value.get(k) == 0 for k in ('errors', 'unfinished', 'missing', 'replay_failures'))
            and value.get('knowledge_failures', 0) == 0
            and value.get('knowledge_validation', {}).get('complete') is True)


def native_groups(phase, selected):
    if phase == 'gate':
        report_path = RUN / 'analysis/gate-score.json'
        report = load(report_path)
        require(valid_score(report) and report.get('candidate') == selected['candidate']
                and report.get('games') == 4032, 'Complete selected-candidate gate required')
        directories = sorted((RUN / 'outputs').glob('gate-[0-9][0-9]/native'))
        require(len(directories) == 12, 'Exactly twelve complete gate shards required')
        return [(directory, report_path, report) for directory in directories]
    result = []
    for directory in sorted((RUN / 'outputs').glob('development-*/native')):
        report_path = directory.parent / 'result.json'
        if not report_path.is_file(): continue
        report = load(report_path)
        if report.get('candidate') != selected['candidate']: continue
        require(valid_score(report) and report.get('games') == 384, 'Selected development result incomplete')
        result.append((directory, report_path, report))
    require(len(result) == 1, 'Exactly one complete development batch for the selected candidate required')
    return result


def select(phase, out):
    selected, selected_artifact = selection()
    require(not out.exists(), 'Use a new output bundle directory')
    sources = {selected_artifact['path']: selected_artifact}
    found, seen, total, engine = {}, set(), 0, None
    for directory, score_path, score in native_groups(phase, selected):
        require(directory.resolve().is_relative_to(RUN), 'Native games must belong to R5')
        run_path, summary_path = directory / 'run.json', directory / 'summary.json'
        native, summary = load(run_path), load(summary_path)
        a, b = native.get('sides', {}).get('a', {}), native.get('sides', {}).get('b', {})
        require(native.get('format') == 'lorcana-rust-eval-run/1' and native.get('eval_only') is True,
                'Expected native evaluation, never expert-source training games')
        require(all(a.get('scorer', {}).get(k) == selected['candidate'][k] for k in ('bin_sha256', 'net_sha256'))
                and b.get('scorer', {}).get('bin_sha256') == G8, 'Actual candidate/G8 role identities differ')
        require(a.get('value_scorer', {}).get('bin_sha256') == selected['candidate']['bin_sha256']
                and b.get('value_scorer', {}).get('bin_sha256') == G8
                and all(side.get('mulligan_scorer', {}).get('bin_sha256') == G8 for side in (a, b)),
                'Actual self-critic/G8 opening composition differs')
        require(native.get('settings', {}).get('az', {}).get('sims') == 64, 'Recorded match was not the declared 64-simulation player')
        require(all(summary.get(k) == 0 for k in ('errors', 'unfinished'))
                and summary.get('verify', {}).get('failed') in (0, []),
                'Native summary has errors or unfinished games')
        if engine is None: engine = native['engine']
        require(engine == native.get('engine'), 'Mixed native game engines')
        tasks_path = Path(flag(native['command'], '--tasks'))
        require(tasks_path.resolve().is_relative_to(RUN), 'Task source must belong to R5')
        source_hashes = {row['path']: row['sha256'] for row in score.get('source_files', [])}
        required = [score_path, run_path, summary_path, directory / 'EVAL_ONLY', tasks_path, *sorted(directory.glob('eval-*.jsonl'))]
        require(len(required) > 5, 'No native game records')
        for path in required:
            item = artifact(path)
            if path != score_path:
                require(source_hashes.get(item['path']) == item['sha256'], 'Game source not hash-bound by validated result: ' + str(path))
            sources[item['path']] = item
        tasks = {task['game']: task for _, _, task in rows(tasks_path)}
        count = 0
        for file in sorted(directory.glob('eval-*.jsonl')):
            for line_number, line, game in rows(file):
                count += 1
                require(game.get('verified') is True and game.get('status') in ('completed', 'draw'),
                        'Only complete verified actual games are eligible')
                require(game.get('sides') == native['sides'] and game.get('engine') == engine,
                        'Game identity differs from its native run')
                gid, seat, winner = game.get('game'), game.get('a_seat'), game.get('winner')
                require(type(gid) is int and gid not in seen and seat in (0, 1), 'Duplicate/bad actual evaluation cell')
                seen.add(gid)
                expected_side = None if winner is None else 'a' if winner == seat else 'b'
                require(game.get('winner_side') == expected_side, 'Physical seat and pilot-role outcomes disagree')
                require(game.get('seats') == (['a', 'b'] if seat == 0 else ['b', 'a']), 'Pilot seat mapping differs')
                task = tasks.get(game.get('task_game'))
                require(task is not None
                        and all(task.get('setup', {}).get(k) == game.get('setup', {}).get(k)
                                for k in ('decks_top_first', 'hands', 'starting', 'rng_seed'))
                        and task.get('opening', 'keep') == game.get('setup', {}).get('opening')
                        and task.get('seed') == game.get('seed') and task.get('decks') == game.get('decks'),
                        'Actual game/task deal, opening, seed or decks differ')
                outcome = 'win' if expected_side == 'a' else 'loss' if expected_side == 'b' else None
                key = (gid, str(file.relative_to(RUN)), line_number)
                if outcome and (outcome not in found or key < found[outcome]['key']):
                    found[outcome] = {'key': key, 'outcome': outcome, 'record': game, 'task': task,
                                      'native': str(directory.relative_to(RUN)), 'record_file': str(file.relative_to(RUN)),
                                      'record_line': line_number, 'record_line_sha256': hashlib.sha256(line.encode()).hexdigest(),
                                      'candidate_seat': seat}
        require(count == native.get('games'), 'Native batch game count incomplete')
        total += count
    require(total == (4032 if phase == 'gate' else 384), 'Full requested evaluation scope is required')
    out.mkdir(parents=True)
    entries, task_rows, game_rows = [], [], []
    for outcome in ('win', 'loss'):
        if outcome not in found: continue
        item = found[outcome]
        game, task = item.pop('record'), dict(item.pop('task'))
        # Only the lookup key is aliased: no deal, seed, setup or actual move changes.
        task['game'] = game['game']
        game_rows.append(game); task_rows.append(task)
        item['game'] = game['game']; item['task_game'] = game['task_game']; entries.append(item)
    for name, values in (('records.jsonl', game_rows), ('tasks.jsonl', task_rows)):
        (out / name).write_text(''.join(json.dumps(v, ensure_ascii=False) + '\n' for v in values))
    manifest = {'format': 'lorcana-recorded-game-export-bundle/1', 'run': RUN.name, 'scope': phase,
                'status': 'selected_not_replayed', 'candidate': selected['candidate'], 'game_engine': engine,
                'selection': selected_artifact, 'source_artifacts': list(sources.values()),
                'records': artifact(out / 'records.jsonl'), 'tasks': artifact(out / 'tasks.jsonl'),
                'selection_rule': 'Lowest native game ID within the complete declared evaluation scope, independently for a win and a loss; file/line only break ties. This is not earliest wall-clock completion.',
                'games_in_scope': total, 'entries': entries,
                'missing_outcomes': [x for x in ('win', 'loss') if x not in found]}
    write(out / 'manifest.json', manifest)


def publish(bundle, traces_path, approval_path):
    manifest_path = bundle / 'manifest.json'
    manifest, approval = load(manifest_path), load(approval_path)
    require(manifest.get('format') == 'lorcana-recorded-game-export-bundle/1' and manifest.get('run') == RUN.name,
            'Wrong actual-game bundle')
    checked(manifest['selection'])
    for item in manifest['source_artifacts']: checked(item)
    records = {row['game']: row for _, _, row in rows(checked(manifest['records']))}
    checked(manifest['tasks'])
    require(approval.get('format') == 'lorcana-recorded-game-replay-approval/1'
            and approval.get('approved') is True and approval.get('run') == RUN.name
            and approval.get('evaluated_engine') == manifest['game_engine']
            and isinstance(approval.get('replay_engine'), dict) and approval['replay_engine']
            and approval.get('model_arguments') == [] and approval.get('search_arguments') == [],
            'Root-approved model-free replay helper/core binding is required')
    checked(approval['helper']); checked(approval['core_runtime_binding'])
    trace_rows = [trace for _, _, trace in rows(traces_path)]
    traces = {trace['game']: trace for trace in trace_rows}
    require(len(trace_rows) == len(traces) == len(records) and set(traces) == set(records),
            'Replay must contain exactly the selected actual games, without duplicate traces')
    examples = []
    for entry in manifest['entries']:
        game, trace = records[entry['game']], traces[entry['game']]
        require(trace.get('format') == 'lorcana-concept-raw-replay/1' and trace.get('replay_verified') is True
                and trace.get('source') == game and trace.get('winner') == game.get('winner')
                and trace.get('engine') == approval['replay_engine'] and trace.get('comparisons') == [],
                'Frames are not a verified model-free replay of this exact actual game')
        seat = entry['candidate_seat']
        views, actions = trace['views'][seat], trace['actions']
        require(len(actions) == len(game['moves']) and len(views) == len(actions) + 1
                and 1 <= len(views) <= 3001, 'Incomplete full-game replay')
        public_actions = []
        for action in actions:
            clean = {key: action[key] for key in ('ply', 'player', 'label', 'kind', 'card', 'before_frame', 'after_frame', 'turn') if key in action}
            if clean.get('kind') == 'mulligan': clean['label'] = 'Resolve opening hand'
            if clean.get('kind') == 'choose': clean['label'] = 'Resolve an ability choice'
            public_actions.append(clean)
        token = json.dumps([manifest['selection']['sha256'], manifest['scope'], entry['game'], entry['outcome']], sort_keys=True)
        mid = 'esg28-' + hashlib.sha256(token.encode()).hexdigest()[:20]
        title = 'First recorded candidate ' + entry['outcome'] + ' against G8'
        summary = 'Actual selected-candidate gameplay, chosen by the fixed lowest-game-ID rule. This single result does not establish a learned combo or a better decision.'
        source = {'run': RUN.name, 'game': entry['game'], 'player': seat, 'record': entry['record_file'],
                  'source_record_line': entry['record_line'], 'source_record_line_sha256': entry['record_line_sha256'],
                  'played_checkpoint': 'R5 selected candidate', 'played_weights_sha256': manifest['candidate']['bin_sha256'],
                  'played_model_sha256': manifest['candidate']['bin_sha256'],
                  'model_sha256': manifest['candidate']['net_sha256'], 'selection': manifest['selection']['sha256'],
                  'record_sha256': manifest['records']['sha256'], 'task_sha256': manifest['tasks']['sha256'],
                  'engine_commit': manifest['game_engine'].get('commit'), 'replay_verified': True}
        detail = {'format': 'lorcana-concept-replay/1', 'id': mid, 'title': title, 'summary': summary,
                  'status': 'observed_sequence', 'concept': 'actual_candidate_game', 'source': source,
                  'replay_scope': 'recorded_full_game', 'frames': [frame(value) for value in views], 'actions': public_actions,
                  'focus_ply': 0, 'setup_ply': 0, 'effect_ply': max(0, len(actions) - 1),
                  'available_steps': len(views), 'comparison': {'available': False, 'reason': 'Actual game only; no counterfactual search or continuation was generated.'},
                  'outcome': {'winner': game.get('winner'), 'perspective_player': seat, 'won': entry['outcome'] == 'win'},
                  'facts': ['The candidate actually played every displayed candidate action.',
                            'The opponent was original accepted G8.', 'Physical pilot seats are preserved.'],
                  'limitations': [manifest['selection_rule'], 'A single win/loss establishes no general skill or useful combo.',
                                  'Opponent hidden hand and deck order are redacted. No older G8 source trajectory is substituted.'],
                  'gameplay_strength_claim': False, 'benefit_established': False,
                  'replay_helper': approval['helper'], 'replay_engine': approval['replay_engine']}
        write(RUN / 'observer/replays' / (mid + '.json'), detail)
        examples.append({key: detail[key] for key in ('id', 'title', 'summary', 'status', 'concept', 'source', 'available_steps', 'outcome')}
                        | {'replay': 'observer/replays/' + mid + '.json'})
    index = {'format': 'lorcana-recorded-evaluation-games/1', 'run': RUN.name, 'complete': True,
             'selection_sha256': manifest['selection']['sha256'], 'candidate_bin_sha256': manifest['candidate']['bin_sha256'],
             'examples': examples, 'missing_outcomes': manifest['missing_outcomes'], 'scope': manifest['scope'],
             'bundle': artifact(manifest_path), 'traces': artifact(traces_path), 'approval': artifact(approval_path),
             'updated_at': datetime.now(timezone.utc).isoformat()}
    write(RUN / 'observer/recorded-games.json', index)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    pick = commands.add_parser('select'); pick.add_argument('--scope', choices=('development', 'gate'), required=True)
    pick.add_argument('--out', type=Path, required=True)
    emit = commands.add_parser('publish'); emit.add_argument('--bundle', type=Path, required=True)
    emit.add_argument('--traces', type=Path, required=True); emit.add_argument('--approval', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'select': select(args.scope, args.out.resolve())
    else: publish(args.bundle.resolve(), args.traces.resolve(), args.approval.resolve())


if __name__ == '__main__': main()
