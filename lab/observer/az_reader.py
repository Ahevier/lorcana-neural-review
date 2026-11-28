"""Bounded, output-only adapter for this project's AlphaZero-style experiments.

No training imports, subprocesses or writes. Config paths and record-provided
paths are display data, never followed. File activity is not process liveness.
"""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re

MAX_JSON = 2 * 1024 * 1024
MAX_LOG = 64 * 1024
MAX_GENERATIONS = 512
MAX_EVALUATIONS = 2048
NAME = re.compile(r'az-[A-Za-z0-9_.-]{1,150}\Z')
GEN = re.compile(r'gen-([0-9]{3,6})\Z')
MONITOR = re.compile(r'monitor-net-([0-9]+)__vs__(random|standin|v4)\Z')
TEST_MATCH = re.compile(r'(P(?P<segment>\d*)|S|R)-(?P<candidate>[A-Za-z0-9_.-]+)__vs__(?P<opponent>[A-Za-z0-9_.-]+)\Z')
GAME_PROGRESS = re.compile(r'([0-9,]+)/([0-9,]+)\s+games(?:\s+\[([0-9,.]+)\s+games/hour\])?')
TRAIN_PROGRESS = re.compile(r'step\s+(\d+)/(\d+):\s+value\s+([0-9.eE+-]+)\s+policy\s+([0-9.eE+-]+)')
CONFIG_KEYS = ('gens', 'games', 'sims', 'fast_sims', 'full_prob', 'cpuct', 'fpu', 'alpha', 'eps',
               'temp_moves', 'window', 'passes', 'batch', 'lr', 'wd', 'q_weight', 'h1', 'h2', 'p',
               'seed', 'eval_every', 'eval_pairs', 'workers', 'base', 'prune', 'init', 'monitor_v4',
               'moves', 'keep_looked_at', 'redeal', 'opening', 'mulligan')


def _obj(value):
    return value if isinstance(value, dict) else {}


def _count(value, default=0):
    return value if type(value) is int and value >= 0 else default


def _generation_number(value):
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and re.fullmatch(r'[0-9]{1,6}', value):
        return int(value, 10)
    return None


def _safe(folder, relative, warnings, directory=False):
    path = folder / relative
    try:
        if not path.resolve().is_relative_to(folder.resolve()):
            warnings.append('Ignored unsafe AZ path: ' + relative)
            return None
        return path if (path.is_dir() if directory else path.is_file()) else None
    except (OSError, RuntimeError):
        return None


def _read(folder, relative, warnings):
    path = _safe(folder, relative, warnings)
    if path is None:
        return None
    try:
        with path.open('rb') as stream:
            raw = stream.read(MAX_JSON + 1)
        if len(raw) > MAX_JSON:
            warnings.append('Ignored oversized AZ metadata: ' + relative)
            return None
        return json.loads(raw, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    except (OSError, ValueError, UnicodeError) as exc:
        warnings.append('Unreadable or partial AZ metadata: ' + relative + ' (' + type(exc).__name__ + ')')
        return None


def _tail(folder, relative, warnings):
    path = _safe(folder, relative, warnings)
    if path is None:
        return ''
    try:
        with path.open('rb') as stream:
            stream.seek(0, 2)
            stream.seek(max(0, stream.tell() - MAX_LOG))
            return stream.read(MAX_LOG).decode('utf-8', errors='replace')
    except OSError:
        return ''


def _stamp(folder, relative):
    try:
        path = folder / relative
        if path.resolve().is_relative_to(folder.resolve()) and path.is_file():
            return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
    except (OSError, RuntimeError):
        pass
    return None


def _loop_relative(folder):
    for relative in ('loop/loop.json', 'loop.json'):
        p = folder / relative
        try:
            if p.is_file() and p.resolve().is_relative_to(folder.resolve()):
                return relative
        except (OSError, RuntimeError):
            pass
    return None


def is_az_run(folder):
    folder = Path(folder)
    return bool(not folder.is_symlink() and NAME.fullmatch(folder.name) and _loop_relative(folder))


def _records(folder, relative, warnings):
    path = _safe(folder, relative, warnings)
    if path is None:
        return []
    try:
        with path.open('rb') as stream:
            raw = stream.read(MAX_JSON + 1)
        if len(raw) > MAX_JSON:
            warnings.append('AZ generation journal exceeds the bounded read; only its prefix is shown.')
            raw = raw[:MAX_JSON]
        rows = []
        for line in raw.splitlines():
            try:
                value = json.loads(line, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
                if isinstance(value, dict) and type(value.get('gen')) is int:
                    rows.append(value)
            except (ValueError, UnicodeError):
                warnings.append('Skipped malformed or partial AZ generation journal line.')
        return rows[:MAX_GENERATIONS + 1]
    except OSError:
        return []


def _history(row):
    sp, tr = _obj(row.get('selfplay')), _obj(row.get('training'))
    end, start = _obj(tr.get('validation_end')), _obj(tr.get('validation_start'))
    generation = row['gen'] + 1
    return {'generation': generation, 'source_generation': row['gen'], 'round': generation,
            'checkpoint': f'net-{generation:03d}', 'arm': 'az', 'phase': 'training',
            'selfplay_games': _count(sp.get('games')), 'completed_games': _count(sp.get('completed')),
            'errors': _count(sp.get('errors')), 'draws': _count(sp.get('draws')),
            'unfinished': _count(sp.get('ply_limit')), 'replay_failures': _count(sp.get('verify_failed')),
            'decisions': _count(sp.get('decisions_recorded')), 'train_steps': tr.get('steps'),
            'selfplay_seconds': sp.get('wall_seconds'), 'training_seconds': tr.get('seconds'),
            'generation_seconds': row.get('seconds'), 'games_per_hour': sp.get('games_per_hour'),
            'value_loss': end.get('value_loss'), 'policy_loss': end.get('policy_loss'),
            'policy_entropy': end.get('policy_entropy'), 'target_entropy': end.get('target_entropy'),
            'top1_agree': end.get('top1_agree'), 'validation_decisions': end.get('decisions'),
            'value_loss_before': start.get('value_loss'), 'policy_loss_before': start.get('policy_loss')}


def _evaluation(raw, generation, opponent, phase, source, **extra):
    interval = raw.get('bootstrap', raw.get('interval'))
    if not isinstance(interval, list) or len(interval) != 2:
        interval = None
    wins = raw.get('wins')
    losses = raw.get('losses')
    if isinstance(wins, dict):
        losses, wins = wins.get('b'), wins.get('a')
    checkpoint = f'net-{generation:03d}' if type(generation) is int else None
    return {'generation': generation, 'round': generation, 'checkpoint': checkpoint,
            'arm': 'az', 'opponent': opponent, 'phase': phase, 'source': source,
            'score': raw.get('score', raw.get('a_score')), 'interval': interval,
            'bootstrap': interval, 'games': _count(raw.get('games')), 'wins': wins, 'losses': losses,
            'draws': _count(raw.get('draws')), 'errors': _count(raw.get('errors')),
            'unfinished': _count(raw.get('unfinished')), 'deals': raw.get('deals'), **extra}


def _result_outputs(folder, container, warnings):
    """Identities from confined result directories and their recorded settings."""
    directory = _safe(folder, container, warnings, directory=True)
    if directory is None:
        return []
    result = []
    for path in sorted(directory.glob('net-*__vs__*'))[:64]:
        match = re.fullmatch(r'net-(\d+)(?:-s(\d+))?__vs__(.+)', path.name)
        if not match or not path.is_dir() or not path.resolve().is_relative_to(folder):
            continue
        relative = str(path.relative_to(folder))
        meta = _obj(_read(folder, relative + '/run.json', warnings))
        sims = _generation_number(_obj(_obj(meta.get('settings')).get('az')).get('sims'))
        if sims is None and match[2]:
            sims = int(match[2])
        result.append({'generation': int(match[1]), 'simulations': sims,
                       'opponent': match[3], 'output': relative, 'metadata': meta})
    return result


def _scope_decks(folder, warnings):
    # The size is declared in this experiment's bounded plan, never inferred
    # from its score or fetched through a record-provided absolute task path.
    for name in ('README.md', 'CONTINUATION.md'):
        match = re.search(r'\b(\d+)\s+held-out decks\b', _tail(folder, name, warnings), re.IGNORECASE)
        if match:
            return int(match[1]), name
    return None, None


def _final_row(raw, number, opponent, source, test_id, stage, kind, simulations,
               verdict=None, validity=None, scope_decks=None, scope_source=None, **extra):
    phase = 'evaluation' if kind == 'progress' else 'held_out'
    scope = 'held_out_decks' if kind in ('benchmark', 'timecheck', 'calibration') else 'fresh_random_decks'
    row = _evaluation(raw, number, opponent, phase, source, test_id=test_id, stage=stage,
        measurement_kind=kind, simulations=simulations, verdict=verdict,
        validity=validity or {}, scope=scope, scope_decks=scope_decks if scope == 'held_out_decks' else None,
        deck_count=scope_decks if scope == 'held_out_decks' else None, scope_source=scope_source,
        benchmark_reused=scope == 'held_out_decks', **extra)
    row['id'] = f"az:{source}:{test_id}:{row['checkpoint'] or 'unknown'}:s{simulations}:vs{opponent}"
    row['score_denominator'] = (row['wins'] + row['losses']) if type(row['wins']) is int and type(row['losses']) is int else None
    row['limitations'] = []
    if row['benchmark_reused']:
        row['limitations'].append('This fixed benchmark has been used in earlier evaluations; it is not a pristine independent test.')
    if row['unfinished']:
        row['limitations'].append(f"{row['unfinished']} unfinished game(s) excluded from the score denominator.")
    return row


def _final_tests(folder, warnings):
    stages, rows = [], []
    deck_count, scope_source = _scope_decks(folder, warnings)
    for source in ('results.json', 'cont/results.json'):
        report = _read(folder, source, warnings)
        if not isinstance(report, dict):
            continue
        stage = 'continuation' if source.startswith('cont/') else 'proof' if 'confirm' in report else 'scaled'
        container = 'cont' if stage == 'continuation' else 'confirm' if stage == 'proof' else 'final'
        outputs = _result_outputs(folder, container, warnings)
        explicit = _generation_number(report.get('final'))
        generations = {d['generation'] for d in outputs}
        confirmation = _obj(report.get('confirm'))
        confirm_numbers = [int(m[1]) for name in confirmation
            if (m := re.fullmatch(r'net-(\d+)__vs__.+', name))]
        number = explicit if explicit is not None else next(iter(generations)) if len(generations) == 1 else max(confirm_numbers, default=None)
        stages.append({'source': source, 'stage': stage, 'generation': number,
            'checkpoint': f'net-{number:03d}' if number is not None else None, 'phase': 'held_out',
            **{key: report[key] for key in ('primary', 'secondary', 'progress', 'validity', 'games', 'errors', 'final') if key in report}})
        validity = _obj(report.get('validity'))
        for name, raw in confirmation.items():
            match = re.fullmatch(r'net-(\d+)__vs__(.+)', name)
            if not match or not isinstance(raw, dict):
                continue
            gen, opponent = int(match[1]), match[2]
            identity = next((d for d in outputs if d['generation'] == gen and d['opponent'] == opponent), {})
            verdict = report.get('secondary') if gen == number and opponent == 'standin' else None
            rows.append(_final_row(raw, gen, opponent, source, name, stage, 'confirmation',
                identity.get('simulations'), verdict, validity))
        yardstick = _obj(report.get('yardstick'))
        if isinstance(yardstick.get('result'), dict):
            outputs_yard = _result_outputs(folder, 'yardstick', warnings)
            identity = next((d for d in outputs_yard if d['opponent'] == 'v4'), {})
            rows.append(_final_row(yardstick['result'], identity.get('generation', number), 'v4',
                source, 'yardstick', stage, 'benchmark', identity.get('simulations'),
                yardstick.get('verdict'), validity, deck_count, scope_source))
        for name, raw in _obj(report.get('results')).items():
            if not isinstance(raw, dict):
                continue
            kind = 'progress' if name == 'progress' else 'benchmark'
            expected_sims = {'primary': 64, 'secondary': 256}.get(name)
            matching = [d for d in outputs if (number is None or d['generation'] == number) and
                ((d['opponent'].startswith('net-') and name == 'progress') or
                 (d['opponent'] == 'v4' and d['simulations'] == expected_sims))]
            identity = matching[0] if len(matching) == 1 else {}
            opponent = raw.get('opponent') or identity.get('opponent') or ('v4' if name in ('primary', 'secondary') else 'previous checkpoint')
            gen = identity.get('generation', number)
            sims = identity.get('simulations', _generation_number(raw.get('simulations')))
            rows.append(_final_row(raw, gen, opponent, source, name, stage, kind, sims,
                report.get(name), validity, deck_count, scope_source,
                opponent_simulations=sims if opponent.startswith('net-') else None,
                output=identity.get('output')))
            if gen is None:
                warnings.append('Final test checkpoint identity is missing: ' + source + '/' + name)
    return stages, rows


def _scalar(value):
    """The v2 analyzer wrote singleton arrays; accept no wider array as a score."""
    for _ in range(2):
        if isinstance(value, list) and len(value) == 1:
            value = value[0]
    return value


def _net_identity(side, fallback, folder):
    scorer = _obj(side.get('scorer'))
    file = scorer.get('net_file')
    name = side.get('name') if isinstance(side.get('name'), str) else fallback
    match = re.search(r'(?:^|-)net-(\d+)\Z', name or '')
    source_run = re.search(r'/planner/runs/([A-Za-z0-9_.-]+)/', file or '')
    return {'checkpoint': name, 'generation': int(match[1]) if match else None,
            'run_id': source_run[1] if source_run else None,
            'net_file': file, 'net_sha256': scorer.get('net_sha256'),
            'move_feature_version': scorer.get('moves'), 'redeal': side.get('redeal'),
            'mulligan': side.get('mulligan')}


def _published_test(folder, raw, match_name, source, warnings, role=None, validity=None):
    """Normalize v2 reports and v3 per-segment tests without merging identities."""
    match = TEST_MATCH.fullmatch(match_name) if isinstance(match_name, str) else None
    if not match:
        return None
    output = 'tests/' + match_name
    meta = _obj(_read(folder, output + '/run.json', warnings))
    measured = _obj(_read(folder, output + '/summary.json', warnings))
    sides = _obj(meta.get('sides'))
    candidate = _net_identity(_obj(sides.get('a')), match['candidate'], folder)
    opponent = _net_identity(_obj(sides.get('b')), match['opponent'], folder)
    valid = _obj(raw.get('validity')) or _obj(validity)
    interval = _scalar(raw.get('interval95', raw.get('interval')))
    point = _scalar(raw.get('point', measured.get('a_score')))
    if type(point) not in (int, float) or not 0 <= point <= 1:
        warnings.append('Ignored malformed published AZ score: ' + source)
        return None
    if (not isinstance(interval, list) or len(interval) != 2
            or any(type(v) not in (int, float) for v in interval)
            or not 0 <= interval[0] <= interval[1] <= 1):
        interval = None
    normalized = {**measured, **valid, 'score': point,
                  'interval': interval, 'deals': raw.get('pairs', measured.get('deals'))}
    if type(raw.get('finished_games')) is int:
        normalized['finished_games'] = raw['finished_games']
    promotion = bool(match['segment']) and match_name.startswith('P')
    kind = 'promotion' if promotion else 'progress' if match_name.startswith('P') else 'benchmark'
    phase = 'training_gate' if promotion else 'evaluation' if kind == 'progress' else 'held_out'
    sims = _generation_number(_obj(_obj(meta.get('settings')).get('az')).get('sims'))
    scope_decks, scope_source = _scope_decks(folder, warnings)
    row = _final_row(normalized, candidate['generation'], opponent['checkpoint'], source,
                     role or match_name, 'pilot_segment_' + match['segment'] if promotion else 'pilot_v2',
                     kind, sims, raw.get('verdict'), valid, scope_decks, scope_source,
                     output=output, selection_used=promotion, candidate_identity=candidate,
                     opponent_identity=opponent)
    row.update(checkpoint=candidate['checkpoint'], candidate_checkpoint=candidate['checkpoint'],
               phase=phase, segment=int(match['segment']) if promotion else None,
               passed_gate=raw.get('verdict') == 'STRONGER' if promotion else None,
               promoted=None,
               score_denominator=raw.get('finished_games') or
                   (row['wins'] + row['losses'] if type(row['wins']) is int and type(row['losses']) is int else None),
               summary=raw.get('summary'))
    row['id'] = f"az:{source}:{match_name}:s{sims}:vs{opponent['checkpoint']}"
    return row


def _published_tests(folder, warnings):
    rows = []
    report = _obj(_read(folder, 'results.json', warnings))
    for role in ('primary', 'secondary', 'reference'):
        raw = report.get(role)
        if isinstance(raw, dict) and isinstance(raw.get('match'), str):
            row = _published_test(folder, raw, raw['match'], 'results.json', warnings, role,
                                  _obj(report.get('validity')).get(raw['match']))
            if row:
                rows.append(row)
    tests = _safe(folder, 'tests', warnings, directory=True)
    if tests:
        for path in sorted(tests.glob('*.result.json'))[:64]:
            name = path.name[:-len('.result.json')]
            if not TEST_MATCH.fullmatch(name):
                continue
            source = str(path.relative_to(folder))
            raw = _obj(_read(folder, source, warnings))
            if raw and raw.get('match', name) == name:
                row = _published_test(folder, raw, name, source, warnings)
                if row:
                    rows.append(row)
    champion = {}
    for source in ('champion.json', 'tests/champion.json'):
        raw = _obj(_read(folder, source, warnings))
        if isinstance(raw.get('name'), str) and isinstance(raw.get('net'), str):
            champion = {k: raw[k] for k in ('name', 'net', 'encoder', 'stopped_because', 'written_at') if k in raw}
            champion.update(source=source, recorded=True, phase='training_gate',
                            selection='Recorded controller champion; never inferred from the latest checkpoint.')
            confirmed = {r.get('match'): r.get('verdict') for r in raw.get('progress_tests', [])
                         if isinstance(r, dict)} if isinstance(raw.get('progress_tests'), list) else {}
            for row in rows:
                if row.get('measurement_kind') == 'promotion' and row.get('test_id') in confirmed:
                    row['promoted'] = confirmed[row['test_id']] == 'STRONGER'
            break
    return rows, champion


def _pending_published_test(folder, warnings, completed=()):
    tests = _safe(folder, 'tests', warnings, directory=True)
    if tests is None:
        return None
    pending = []
    completed = {row.get('output', '').split('/')[-1] for row in completed}
    for path in list(tests.glob('*.log'))[:128]:
        match = TEST_MATCH.fullmatch(path.stem)
        if not match or path.stem in completed or _safe(folder, 'tests/' + path.name, warnings) is None:
            continue
        if _safe(folder, 'tests/' + path.stem + '.result.json', warnings):
            continue
        pending.append(path)
    if not pending:
        return None
    path = max(pending, key=lambda p: p.stat().st_mtime)
    match = TEST_MATCH.fullmatch(path.stem)
    number = re.search(r'net-(\d+)\Z', match['candidate'])
    current = _progress_from_log(folder, 'tests/' + path.name,
        'promotion_test' if match['segment'] else 'final_evaluation',
        int(number[1]) if number else None, warnings)
    current.update(candidate_checkpoint=match['candidate'], opponent=match['opponent'],
                   segment=int(match['segment']) if match['segment'] else None,
                   phase_label='Fresh-deck promotion gate' if match['segment'] else 'Reported benchmark')
    return current


def _initialization_identity(folder, cfg, net0):
    file = cfg.get('init') or net0.get('copied_from')
    source = _obj(net0.get('source'))
    generation = _generation_number(source.get('generation'))
    run_id, evidence = None, None
    if isinstance(file, str):
        found = re.search(r'/planner/runs/([A-Za-z0-9_.-]+)/', file)
        if found and found[1] != folder.name:
            run_id, evidence = found[1], 'declared initialization path'
    training_runs = set()
    if run_id is None:
        trained_on = source.get('trained_on', [])
        trained_on = trained_on if isinstance(trained_on, list) else []
        training_runs = {m[1] for value in trained_on if isinstance(value, str)
                         and (m := re.search(r'/planner/runs/([A-Za-z0-9_.-]+)/', value))}
        # Training folders identify training data, not arbitrary intermediates
        # such as a widened A2 network. Only a matching numbered source net and
        # declared source generation support this immediate provenance label.
        if (len(training_runs) == 1 and generation is not None
                and isinstance(file, str) and Path(file).stem == f'net-{generation:03d}'):
            run_id, evidence = next(iter(training_runs)), 'copied numbered network training provenance'
    name = Path(file).stem if isinstance(file, str) else None
    return {'run_id': run_id, 'checkpoint': name, 'generation': generation,
            'source_file': file, 'provenance': evidence,
            'training_data_runs': sorted(training_runs),
            'local_checkpoint': 'net-000', 'copied_from_sha256': net0.get('copied_from_sha256'),
            'note': 'Local generations stay local; the initialization generation is not added to chart indices.'}


def _timecheck(folder, warnings, scope_decks, scope_source):
    source = 'timecheck/results.json'
    report = _read(folder, source, warnings)
    if not isinstance(report, dict):
        return None
    chosen = _generation_number(report.get('chosen_sims'))
    estimates = _obj(report.get('time_seconds_per_game_per_side'))
    method = 'estimated aggregate worker-time'
    rows = []
    for name, raw in _obj(report.get('results')).items():
        if not isinstance(raw, dict):
            continue
        match = re.search(r'net-(\d+)\s+s(\d+)\s+vs\s+v4', name)
        number, sims = (int(match[1]), int(match[2])) if match else (None, None)
        samples = re.search(r'v4\s+(\d+)\s+samples', name)
        samples = int(samples[1]) if samples else 1
        verdict = report.get('equal_time') if sims == chosen else report.get('v4_scaled_up') if samples > 1 else None
        row = _final_row(raw, number, 'v4', source, name, 'timecheck',
            'timecheck' if match else 'calibration', sims, verdict, _obj(report.get('validity')),
            scope_decks, scope_source, opponent_samples=samples, time_method=method,
            cpu_seconds_per_game=raw.get('cpu_seconds_per_game'), replay_failed=raw.get('replay_failed'))
        if not match:
            row['checkpoint'] = 'v4'
        if sims == chosen:
            row['cpu_ratio'] = report.get('chosen_time_ratio')
        rows.append(row)
    number = next((r['generation'] for r in rows if r['generation'] is not None), None)
    return {'source': source, 'generation': number,
            'checkpoint': f'net-{number:03d}' if number is not None else None,
            'scope_decks': scope_decks, 'deck_count': scope_decks, 'scope_source': scope_source,
            'chosen_sims': chosen, 'chosen_time_ratio': report.get('chosen_time_ratio'),
            'time_matched': report.get('time_matched'), 'equal_time': report.get('equal_time'),
            'v4_scaled_up': report.get('v4_scaled_up'), 'time_method': method, 'time_estimates': estimates,
            'time_caveat': 'Estimated as workers × elapsed wall time / games, subtracting half the V4 mirror estimate; not measured CPU counters or per-move timing.',
            'benchmark_reused': True, 'validity': _obj(report.get('validity')), 'rows': rows,
            'limitations': ['Checkpoint 48 time-check results do not establish equal-compute strength for checkpoint 76.',
                           'The fixed benchmark was used in earlier evaluations.']}


def _progress_from_log(folder, relative, phase, generation, warnings):
    text = _tail(folder, relative, warnings)
    pattern = TRAIN_PROGRESS if phase == 'training' else GAME_PROGRESS
    matches = list(pattern.finditer(text))
    out = {'generation': generation, 'phase': phase, 'completed': None, 'planned': None,
           'recorded_at': _stamp(folder, relative), 'source': relative}
    if matches:
        match = matches[-1]
        out.update(completed=int(match[1].replace(',', '')), planned=int(match[2].replace(',', '')))
        if phase == 'training':
            out.update(training_value_loss=float(match[3]), training_policy_loss=float(match[4]))
        elif match[3]:
            out['games_per_hour'] = float(match[3].replace(',', ''))
    return out


def _sample_decks(folder, prefix, generations, warnings):
    """One actual self-play task, at most two decks; never scan the task bank."""
    for g in sorted(generations, reverse=True):
        relative = prefix + f'gen-{g:03d}/tasks.jsonl'
        path = _safe(folder, relative, warnings)
        if path is None:
            continue
        try:
            with path.open('rb') as stream:
                line = stream.readline(MAX_LOG + 1)
            if len(line) > MAX_LOG:
                warnings.append('AZ sample task line exceeds the bounded read.')
                continue
            task = json.loads(line)
            names, ids = task.get('decks', []), task.get('deck_ids_python', [])
            result = []
            for seat in range(min(2, len(names), len(ids))):
                if len(names[seat]) != 60 or len(ids[seat]) != 60 or not all(
                    isinstance(cid, str) and re.fullmatch(r'card:\d+', cid) for cid in ids[seat]):
                    continue
                labels = dict(zip(ids[seat], names[seat]))
                counts = Counter(ids[seat])
                result.append({'id': f'az-sample-g{g:03d}-seat{seat}', 'generation': g + 1,
                    'source_generation': g, 'phase': 'training', 'source': 'selfplay_sample',
                    'purpose': 'Sample self-play deck; not ranked or evolved.', 'status': 'sample_only',
                    'description': 'Actual generated deck from one self-play task, not a strongest-deck claim.',
                    'parent_ids': [], 'score': None, 'source_file': relative,
                    'source_pair': task.get('pair'), 'source_seat': seat,
                    'cards': [{'id': cid, 'name': labels[cid], 'count': n} for cid, n in sorted(counts.items())]})
            if result:
                return result
        except (OSError, ValueError, UnicodeError, TypeError):
            warnings.append('Unreadable or partial AZ sample task: ' + relative)
    return []


def az_detail(root, folder, warnings=None):
    """Normalize a direct planner/runs/az-* directory using only bounded outputs."""
    warnings = warnings if warnings is not None else []
    root, folder = Path(root).resolve(), Path(folder)
    runs = (root / 'planner/runs').resolve()
    if not runs.is_relative_to(root) or folder.is_symlink() or folder.resolve().parent != runs or not is_az_run(folder):
        raise ValueError('AZ run must be a confined, direct az-* directory')
    folder = folder.resolve()
    loop_json = _loop_relative(folder)
    prefix = 'loop/' if loop_json.startswith('loop/') else ''
    cfg = _obj(_read(folder, loop_json, warnings))
    config = {key: cfg[key] for key in CONFIG_KEYS if key in cfg}
    planned = min(_count(cfg.get('gens')), MAX_GENERATIONS)
    if _count(cfg.get('gens')) > MAX_GENERATIONS:
        warnings.append('AZ generation listing capped at 512.')
    per_gen = _count(cfg.get('games'))
    raw_records = {row['gen']: row for row in _records(folder, prefix + 'gens.jsonl', warnings)
                   if -1 <= row['gen'] < MAX_GENERATIONS}
    done = {g: row for g, row in raw_records.items() if g >= 0 and
            isinstance(row.get('training'), dict) and isinstance(row.get('selfplay'), dict)}
    history = [_history(row) for g, row in sorted(done.items())]
    selfplay = {g: _obj(row.get('selfplay')) for g, row in done.items()}
    generation_dirs = []
    loopdir = _safe(folder, prefix.rstrip('/') or '.', warnings, directory=True)
    if loopdir:
        for path in sorted(loopdir.glob('gen-*'))[:MAX_GENERATIONS]:
            match = GEN.fullmatch(path.name)
            if match and path.is_dir() and path.resolve().is_relative_to(folder):
                g = int(match[1]); generation_dirs.append(g)
                sp = _read(folder, prefix + path.name + '/selfplay/summary.json', warnings)
                if isinstance(sp, dict) and sp.get('format') == 'lorcana-az-selfplay-summary/1':
                    selfplay[g] = sp
    net0 = _obj(_read(folder, prefix + 'nets/net-000.json', warnings))
    architecture = {'type': 'policy_value', 'input_dim': net0.get('dim'),
                    'hidden_layers': [net0.get('h1', cfg.get('h1')), net0.get('h2', cfg.get('h2'))],
                    'policy_dim': net0.get('p', cfg.get('p')), 'move_dim': net0.get('move_dim'),
                    'card_dim': net0.get('card_dim'), 'move_feature_version': net0.get('moves'),
                    'schema_id': net0.get('schema_id'), 'search': 'Monte Carlo tree search'}
    evaluations = {}
    for g, row in raw_records.items():
        for item in row.get('eval', []) if isinstance(row.get('eval'), list) else []:
            if isinstance(item, dict) and isinstance(item.get('opponent'), str):
                key = ('monitoring', g + 1, item['opponent'])
                evaluations[key] = _evaluation(item, g + 1, item['opponent'], 'monitoring',
                    prefix + 'gens.jsonl', simulations=cfg.get('sims'))
    evaldir = _safe(folder, prefix + 'eval', warnings, directory=True)
    if evaldir:
        for path in sorted(evaldir.glob('monitor-net-*__vs__*'))[:MAX_EVALUATIONS]:
            match = MONITOR.fullmatch(path.name)
            if not match:
                continue
            number, opponent = int(match[1]), match[2]
            key = ('monitoring', number, opponent)
            if key in evaluations:
                continue
            relative = prefix + 'eval/' + path.name + '/summary.json'
            item = _read(folder, relative, warnings)
            if isinstance(item, dict) and item.get('score', item.get('a_score')) is not None:
                evaluations[key] = _evaluation(item, number, opponent, 'monitoring', relative,
                    simulations=cfg.get('sims'))
    # Older local variants wrote a dedicated V4 monitoring record in a generation.
    for g in generation_dirs:
        relative = prefix + f'gen-{g:03d}/evalV4.json'
        item = _read(folder, relative, warnings)
        if isinstance(item, dict) and item.get('score', item.get('a_score')) is not None:
            evaluations.setdefault(('monitoring', g + 1, 'v4'),
                _evaluation(item, g + 1, 'v4', 'monitoring', relative, simulations=cfg.get('sims')))
    finals, final_tests = _final_tests(folder, warnings)
    published, champion = _published_tests(folder, warnings)
    final_tests += published
    for row in final_tests:
        evaluations[('final', row['id'])] = row
    deck_count, scope_source = _scope_decks(folder, warnings)
    timecheck = _timecheck(folder, warnings, deck_count, scope_source)
    completed = sum(1 for g in range(planned) if g in done)
    complete = bool(planned and completed == _count(cfg.get('gens')))
    # Loop completion precedes the run script's independent final tests. A prior
    # results file must not complete a later continuation of the same loop.
    journal_stamp = _stamp(folder, prefix + 'gens.jsonl')
    final_ready = any(_stamp(folder, r['source']) and
        (not journal_stamp or _stamp(folder, r['source']) >= journal_stamp) for r in finals)
    # Segmented v3 runs publish their controller champion separately. A promoted
    # champion still has a reporting-only V4 benchmark to finish afterward.
    if champion and not final_ready:
        promoted_name = champion['name']
        benchmark_ready = any(r.get('measurement_kind') == 'benchmark'
                              and r.get('checkpoint') == promoted_name for r in published)
        initial_file = cfg.get('init') or net0.get('copied_from')
        final_ready = benchmark_ready or (bool(initial_file) and champion.get('net') == initial_file)
    campaign_complete = complete and final_ready
    current_g = next((g for g in range(planned) if g not in done), planned)
    latest = max([0] + [g + 1 for g in done])
    if complete:
        current = {'generation': latest, 'phase': 'finished' if final_ready else 'final_evaluation', 'completed': None, 'planned': None,
                   'recorded_at': _stamp(folder, prefix + 'gens.jsonl')}
        if not final_ready:
            candidates = []
            for dirname in ('final', 'cont', 'confirm', 'yardstick'):
                directory = _safe(folder, dirname, warnings, directory=True)
                if directory:
                    candidates += [p for p in list(directory.glob('*.log'))[:64]
                        if p.is_file() and p.resolve().is_relative_to(folder)]
            if candidates:
                path = max(candidates, key=lambda p: p.stat().st_mtime)
                current = _progress_from_log(folder, str(path.relative_to(folder)),
                    'final_evaluation', latest, warnings)
    elif current_g not in generation_dirs:
        phase = 'monitoring' if -1 not in raw_records and _count(cfg.get('eval_every')) else 'preparing_deals'
        current = {'generation': current_g + 1, 'phase': phase, 'completed': None, 'planned': None,
                   'recorded_at': _stamp(folder, prefix + 'run.log')}
    elif current_g not in selfplay:
        current = _progress_from_log(folder, prefix + f'gen-{current_g:03d}/selfplay.log',
                                     'selfplay', current_g + 1, warnings)
    else:
        trained = _obj(_read(folder, prefix + f'nets/net-{current_g + 1:03d}.json', warnings))
        if trained.get('format') == 'lorcana-az-net/1' and isinstance(trained.get('training'), dict):
            latest = max(latest, current_g + 1)
            candidates = []
            if evaldir:
                for path in evaldir.glob(f'monitor-net-{current_g + 1:03d}__vs__*.log'):
                    if path.is_file() and path.resolve().is_relative_to(folder):
                        candidates.append(path)
            if candidates:
                path = max(candidates, key=lambda p: p.stat().st_mtime)
                current = _progress_from_log(folder, str(path.relative_to(folder)), 'monitoring',
                                             current_g + 1, warnings)
                current['opponent'] = path.stem.split('__vs__')[-1]
            else:
                current = {'generation': current_g + 1, 'phase': 'monitoring', 'completed': None,
                           'planned': None, 'recorded_at': _stamp(folder, prefix + f'nets/net-{current_g + 1:03d}.json')}
        else:
            current = _progress_from_log(folder, prefix + f'gen-{current_g:03d}/train.log',
                                         'training', current_g + 1, warnings)
    pending = _pending_published_test(folder, warnings, published)
    if complete and pending:
        current = pending
        campaign_complete = False
    measured = sum(_count(row.get('games')) for row in selfplay.values())
    partial = _count(current.get('completed')) if current['phase'] == 'selfplay' else 0
    progress = {'generations_completed': completed, 'generations_planned': _count(cfg.get('gens')),
                'selfplay_games_completed': measured, 'selfplay_games_planned': per_gen * _count(cfg.get('gens')),
                'games_completed': measured, 'games_planned': per_gen * _count(cfg.get('gens')),
                'selfplay_games_observed': measured + partial, 'partial_selfplay_games': partial,
                'successful_selfplay_games': sum(_count(s.get('completed')) for s in selfplay.values()),
                'errors': sum(_count(s.get('errors')) for s in selfplay.values()),
                'unfinished': sum(_count(s.get('ply_limit')) for s in selfplay.values()),
                'draws': sum(_count(s.get('draws')) for s in selfplay.values()),
                'replay_failures': sum(_count(s.get('verify_failed')) for s in selfplay.values()),
                'current_generation': current['generation'], 'current_step': current['phase'],
                'current_step_games': current.get('completed'), 'current_step_planned': current.get('planned'),
                'latest_checkpoint': f'net-{latest:03d}',
                'champion_checkpoint': champion.get('name'),
                'decisions_recorded': sum(_count(s.get('decisions_recorded')) for s in selfplay.values())}
    stamps = [x for x in (_stamp(folder, relative) for relative in
        (loop_json, prefix + 'gens.jsonl', prefix + 'run.log', 'run.log', 'results.json', 'cont/results.json',
         'timecheck/results.json', 'champion.json', 'tests/champion.json')) if x]
    stamps += [stamp for row in published if (stamp := _stamp(folder, row['source']))]
    if current.get('recorded_at'):
        stamps.append(current['recorded_at'])
    created = min([s for s in (_stamp(folder, loop_json), _stamp(folder, prefix + 'nets/net-000.json')) if s], default=None)
    notes = ['Random decks are generated afresh during self-play; deck search is not enabled.',
             'Periodic opponent scores are monitoring, not independent final results.',
             'Value/policy losses measure fit to self-play targets; they are not win rates.',
             'File timestamps and log progress do not establish whether a process is running.',
             'Repeated fixed-deck benchmark results are not a pristine independent test.',
             'Zero errors and replay consistency do not certify every official rule or exclude simulator exploits.']
    evaluations = list(evaluations.values())[:MAX_EVALUATIONS]
    decks = _sample_decks(folder, prefix, generation_dirs, warnings)
    run = {'id': folder.name, 'name': folder.name, 'kind': 'az_learning', 'algorithm': 'AlphaZero-style',
           'status': 'completed' if campaign_complete else 'incomplete', 'deck_search': False, 'evaluation_only': False,
           'phase': 'training', 'purpose': 'Policy and value learning from random-deck self-play with Monte Carlo tree search.',
           'created': created, 'updated_at': max(stamps, default=None), 'progress': progress,
           'scope': {'deck_source': 'Fresh generated legal random decks', 'meta_claim': False}}
    if champion:
        run['stop_reason'] = champion.get('stopped_because')
    champion_rows = [{**champion, 'id': folder.name + ':' + champion['name'],
                      'checkpoint': champion['name'], 'pilot_id': champion['name']} ] if champion else []
    return {'format': 'lorcana-observer/1', 'generated_at': datetime.now(timezone.utc).isoformat(),
            'run': run, 'az': {'config': config, 'architecture': architecture, 'history': history,
                'evaluations': evaluations, 'current_step': current, 'notes': notes,
                'initialization': 'continued' if cfg.get('init') or net0.get('copied_from') else 'random weights',
                'source_checkpoint': cfg.get('init') or net0.get('copied_from'),
                'source_identity': _initialization_identity(folder, cfg, net0),
                'champion': champion or None,
                'promotions': [r for r in final_tests if r.get('measurement_kind') == 'promotion'],
                'loop_completed': complete, 'final_results_available': final_ready, 'final_results': finals,
                'final_tests': final_tests,
                'benchmarks': [r for r in final_tests if r['measurement_kind'] == 'benchmark'],
                'progress_tests': [r for r in final_tests if r['measurement_kind'] in ('progress', 'promotion')],
                'timecheck': timecheck},
            'training': history, 'curves': evaluations, 'decks': decks, 'events': [], 'packages': [],
            'champions': champion_rows, 'discoveries': [], 'matchups': [],
            'capabilities': {'learning_curves': bool(evaluations), 'training_metrics': bool(history),
                'az_learning': True, 'policy_value_network': True, 'mcts': True,
                'deck_compositions': bool(decks), 'deck_evolution': False, 'combo_packages': False,
                'combo_trials': False, 'combo_sequences': False, 'interaction_tests': False,
                'rules_verification': False, 'events': False, 'champions': bool(champion_rows)},
            'warnings': list(dict.fromkeys(warnings + notes))}
