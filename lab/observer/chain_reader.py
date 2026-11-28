"""Bounded, read-only dashboard for the Air's learning-chain diagnosis.

Only fixed mirrored telemetry and public replay artifacts are read. No remote
access, process execution, model loading, inference or experiment writes.
"""
from datetime import datetime, timezone
from pathlib import Path
import re

from observer.transfer_reader import read, safe, obj, seq, number, text, frame, source, cards, comparison, outcome

RUN = 'air-learning-chain-20261127'
PREFIX = 'lc27-'
MOMENT = re.compile(r'lc27-[0-9a-f]{20}\Z')
LINKS = (
    ('teacher_correction_quality', 'Are the corrections worth learning?'),
    ('exact_network_fit', 'Does the network learn those corrections?'),
    ('deployed_search', 'Does deployed search use what it learned?'),
)


def stamp(epoch):
    try:
        return datetime.fromtimestamp(epoch, timezone.utc).isoformat() if number(epoch) is not None else None
    except (ValueError, OSError, OverflowError):
        return None


def is_chain_run(folder):
    return folder.name == RUN and safe(folder, 'PLAN.md') is not None


def folder_for(root):
    base = Path(root).resolve(); folder = base / 'planner/runs' / RUN
    if folder.is_symlink() or not folder.resolve().is_relative_to(base):
        raise ValueError('Learning-chain run must remain inside the lab')
    return folder


def observations(folder, now):
    value = obj(read(folder, 'remote-observation.json', {}))
    epoch = number(value.get('observed_epoch'))
    fresh = epoch is not None and -5 <= now - epoch <= 90
    alive = value.get('supervisor_alive', value.get('owned_supervisor_alive', value.get('controller_alive')))
    child = value.get('owned_child_alive', value.get('child_alive'))
    return {'state': 'running' if fresh and alive is True else 'not_running' if fresh and alive is False else 'unknown',
            'supervisor_alive': alive if fresh and type(alive) is bool else None,
            'child_alive': child if fresh and type(child) is bool else None,
            'ac_power': value.get('ac_power') if fresh and type(value.get('ac_power')) is bool else None,
            'verified_at': stamp(epoch) if fresh else None, 'stale': not fresh,
            'method': 'mirrored_owned_air_supervisor_observation'}


def metrics(value):
    result = []
    for row in seq(value)[:32]:
        row = obj(row)
        if not text(row.get('label')):
            continue
        val = row.get('value')
        if type(val) not in (str, int, float, bool, type(None)) or (type(val) in (int,float) and number(val) is None):
            continue
        result.append({'label': text(row['label'], 200), 'value': val, 'unit': text(row.get('unit'), 100),
                       'scope': text(row.get('scope'), 400)})
    return result


def case_rows(folder, report):
    result = []
    for c in seq(report.get('cases'))[:72]:
        c = obj(c)
        mid = text(c.get('id'), 100)
        replay = c.get('replay')
        available = (bool(MOMENT.fullmatch(mid)) and replay == 'observer/replays/' + mid + '.json'
                     and safe(folder, replay) is not None)
        contrasts = []
        raw_contrasts = obj(c.get('contrasts'))
        names = list(raw_contrasts)
        if c.get('cohort') in {'teacher_correction','regression_control'}:
            names = list(dict.fromkeys(['teacher','student',*names]))
        for name in names[:8]:
            value = raw_contrasts.get(name)
            missing = value is None
            value = obj(value)
            derived = obj(value.get('derived')) or value
            interval = derived.get('interval95', derived.get('interval'))
            if isinstance(interval,dict):
                interval = [interval.get('lower',interval.get('lo')), interval.get('upper',interval.get('hi'))]
            contrast = {'label':text(name,160), 'valid': False if missing else value.get('valid') if type(value.get('valid')) is bool else None,
                        'difference':number(derived.get('difference',derived.get('effect',derived.get('estimate')))),
                        'interval':[number(v) for v in interval[:2]] if isinstance(interval,list) else [],
                        'paired_deals':number(value.get('paired_deals',derived.get('paired_deals',derived.get('planned_pairs')))),
                        'conclusion':text(derived.get('conclusion'),100),
                        'reason':'No valid paired contrast published' if missing else text(value.get('reason',value.get('status')),600)}
            contrasts.append(contrast)
        labels = {text(k,100):text(v,600) for k,v in obj(c.get('labels')).items() if isinstance(v,str)}
        for key,title in [('baseline_label','Deployed G8'),('student_label','Deployed student'),('teacher_label','Original teacher')]:
            if isinstance(c.get(key),str):
                labels[title] = text(c[key],600)
        metric_rows = metrics(c.get('metrics'))
        if number(c.get('teacher_max_mass_change')) is not None:
            metric_rows.append({'label':'Teacher-max probability change','value':100*c['teacher_max_mass_change'],'unit':'percentage_points','scope':'Student minus G8 on the raw policy'})
        if number(c.get('student_raw_tie_fraction_in_teacher_max')) is not None:
            metric_rows.append({'label':'Raw top-tie set agreeing with teacher','value':c['student_raw_tie_fraction_in_teacher_max'],'unit':'probability','scope':'This position only'})
        result.append({'id': mid, 'title': text(c.get('title'), 250), 'summary': text(c.get('summary')),
                       'status': text(c.get('status'), 100), 'link': text(c.get('link'), 100),
                       'metrics': metric_rows, 'cards': cards(c.get('cards')),
                       'replay_available': available,
                       'game': c.get('game') if type(c.get('game')) is int else None,
                       'ply': c.get('ply') if type(c.get('ply')) is int else None,
                       'cohort': text(c.get('cohort'),200), 'split':text(c.get('split'),200),
                       'labels': labels,
                       'baseline_guard':text(c.get('baseline_guard'),150), 'student_guard':text(c.get('student_guard'),150),
                       'contrasts':contrasts,
                       'source': source(c.get('source'))})
    return result


def chain_detail(root, folder, warnings=None):
    warnings = [] if warnings is None else warnings
    state = obj(read(folder, 'status.json', {}))
    # Root mirrors the supervisor's service/status.json here. Supporting the
    # same fixed local service path also permits a direct same-host viewer.
    if not state:
        state = obj(read(folder, 'service/status.json', {}))
    progress = obj(read(folder, 'progress.json', {}))
    report = obj(read(folder, 'analysis/chain-summary.json', {}))
    if report.get('format') != 'lorcana-learning-chain-report/1':
        report = {}
    now = datetime.now(timezone.utc).timestamp()
    observed = observations(folder, now)
    phase = text(state.get('stage'), 100) or 'preparing'
    labels = {'running': 'Running a bounded diagnostic job',
              'waiting_for_next_bounded_job': 'Waiting for the next bounded job',
              'paused_on_battery': 'Paused on battery', 'job_finished': 'Bounded job finished',
              'stopped': 'Supervisor stopped'}
    links = []
    for key, title in LINKS:
        data = obj(obj(report.get('links')).get(key))
        links.append({'id': key, 'title': title, 'status': text(data.get('status'), 100) or 'not_measured',
                      'summary': text(data.get('summary')), 'metrics': metrics(data.get('metrics')),
                      'scope': text(data.get('scope')), 'limitations': [text(v) for v in seq(data.get('limitations'))[:12] if isinstance(v,str)]})
    cases = case_rows(folder, report)
    complete = report.get('complete') is True or report.get('status') == 'complete'
    run_status = ('running' if observed['child_alive'] is True and phase == 'running' else
                  'paused' if phase == 'paused_on_battery' else 'waiting' if phase == 'waiting_for_next_bounded_job' else
                  'completed' if complete else 'stopped' if phase == 'stopped' else 'preparing' if phase == 'preparing' else 'in_progress')
    updated = report.get('updated_at') or stamp(state.get('updated_epoch')) or stamp(progress.get('observed_epoch'))
    deadline = number(state.get('deadline_epoch'))
    chain = {'run_id': RUN, 'worker': {'stage': phase, 'stage_label': labels.get(phase, phase.replace('_',' ')),
              'job_id': text(state.get('job_id'), 160), 'last_job_id': text(state.get('last_job_id'),160),
              'last_outcome': text(state.get('last_outcome'),100), 'child_pid': state.get('child_pid') if type(state.get('child_pid')) is int else None,
              'deadline': stamp(deadline), 'max_job_seconds': 1800, 'observation': observed},
              'progress': {k:v for k,v in progress.items() if k in {'stage','job_id','games_completed','games_planned','completed','planned','unit','observed_epoch','message',
                'historical_records_audited','candidate_positions','selected_cases','completed_contrasts','planned_contrasts','continuation_pairs','planned_continuation_pairs'} and type(v) in (str,int,float,bool,type(None))},
              'links': links, 'cases': cases, 'updated_at': updated,
              'audit': {k:v for k,v in obj(report.get('audit')).items() if k in {'records','games','all_cnr_exactly_joined',
                'canonical_observation_mismatches','missing_move_features','played_mapping_errors','outcome_sign_errors',
                'ambiguous_record_count','truncated_record_count','certified_guard_records','ordinary_or_unknown_guard_records'} and type(v) in (str,int,float,bool,type(None))},
              'summary': text(report.get('summary')), 'historical_teacher_guard': False,
              'deployment_guard': {'enabled': True, 'nodes': 1024, 'depth': 32},
              'deck_mutations': False, 'automatic_long_run': False,
              'new_training_claimed': report.get('new_training_completed') is True,
              'champion': 'G8', 'report_available': safe(folder,'REPORT.md') is not None,
              'report_url': '/api/chain-report?id=' + RUN}
    follow = Path(root).resolve() / 'planner/runs/argon-repair-20261128'
    if not follow.is_symlink() and safe(follow, 'PLAN.md') is not None:
        chain['followup_url'] = '/?run=argon-repair-20261128&view=overview'
    run = {'id': RUN, 'name': 'Air: trace the learning chain', 'kind': 'learning_diagnosis',
           'status': run_status, 'created': None, 'updated_at': updated, 'engine_commit': None,
           'deck_search': False, 'phase': 'diagnosis', 'evaluation_only': False,
           'purpose': 'Find where useful teacher decisions stop becoming stronger deployed play.',
           'experiment_scope': 'Fixed provided meta decks; no deck mutation, automatic promotion or long training.',
           'scope': {'description': 'Twelve fixed training pairs; the three final withheld pairs stay absent.'},
           'progress': {'activity': chain['worker']['stage_label'], 'arms': [], 'rounds_completed': 0,
                        'rounds_total': None, 'completion_recorded': complete}, 'verdict': None,
           'process': observed}
    return {'format':'lorcana-observer/1','generated_at':datetime.now(timezone.utc).isoformat(),
            'run':run,'chain':chain,'handoff':{},'curves':[],'training':[],'champions':[],
            'decks':[],'packages':[],'pair_coverage':None,'events':[],'discoveries':[],'matchups':[],
            'capabilities':{'current_chain':True,'current_replays':any(c['replay_available'] for c in cases),
                            'deck_evolution':False,'learning_curves':False,'training_metrics':False},
            'warnings':warnings}


def moments_index(root):
    folder = folder_for(root)
    report = obj(read(folder, 'analysis/chain-summary.json', {}))
    if report.get('format') != 'lorcana-learning-chain-report/1':
        report = {}
    rows = []
    for c in case_rows(folder, report):
        if not c['replay_available']:
            continue
        rows.append({**c, 'source_run': RUN, 'kind':'game_replay', 'phase':'diagnosis_examples',
                     'description':c['summary'], 'status':'observed_sequence'})
    return {'format':'lorcana-learning-moments/1','requested_run':RUN,'moments':rows,
            'notes':['Current-chain case evidence only; no historical replay fallback.',
                     'Case outcomes and fixed-cohort measurements are separate from a new pilot-strength gate.']}


def moment_detail(root, mid):
    if not isinstance(mid,str) or not MOMENT.fullmatch(mid):
        raise ValueError('Invalid learning-chain replay id')
    folder = folder_for(root)
    row = next((r for r in moments_index(root)['moments'] if r['id']==mid),None)
    if row is None:
        raise FileNotFoundError('Learning-chain replay is not published')
    raw = obj(read(folder,'observer/replays/'+mid+'.json',{}))
    if raw.get('format') != 'lorcana-concept-replay/1' or obj(raw.get('source')).get('run') != RUN:
        raise ValueError('Replay provenance does not identify this diagnosis')
    frames = seq(raw.get('frames'))
    if not frames or len(frames)>2048:
        raise ValueError('Invalid learning-chain replay frames')
    actions = [{k:a[k] for k in ('ply','player','label','kind','card','before_frame','after_frame','turn')
                if k in a and type(a[k]) in (str,int,float,bool,type(None))} for a in seq(raw.get('actions'))[:2048] if isinstance(a,dict)]
    c = comparison(raw.get('comparison'))
    return {'format':'lorcana-learning-moments/1',**row,'frames':[frame(f) for f in frames],'actions':actions,
            'available_steps':len(frames),'focus_ply':number(raw.get('focus_ply')),
            'comparison':c,'comparisons':[c] if c.get('available') else [],
            'facts':[text(v) for v in seq(raw.get('facts'))[:32] if isinstance(v,str)],
            'explanation':text(raw.get('summary')),'source':source(raw.get('source')),
            'outcome':outcome(raw.get('outcome')),
            'limitations':[text(v) for v in seq(raw.get('limitations'))[:32] if isinstance(v,str)]}


def run_report(root):
    path = safe(folder_for(root),'REPORT.md')
    if path is None:
        raise FileNotFoundError('Learning-chain report has not been published')
    with path.open('rb') as stream:
        value = stream.read(2*1024*1024+1)
    if len(value)>2*1024*1024:
        raise ValueError('Learning-chain report exceeds presentation limit')
    return value
