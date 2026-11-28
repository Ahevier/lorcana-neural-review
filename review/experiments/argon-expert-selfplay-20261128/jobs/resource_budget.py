"""R5 cumulative supervised wall-clock limits; no launches or model updates.

Fixed per-job resource.json files and supervisor execution.json records are the
inputs. resource-ledger.json is an expendable reporting view, never authority.
BudgetJob stays in the already-owned supervisor process group.
"""
from __future__ import annotations
import hashlib
import json
import math
import os
from pathlib import Path
import re
import time

from lifecycle import LifecycleJob

L = Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R = L / 'planner/runs/argon-expert-selfplay-20261128'
C = L / 'planner/runs/air-learning-chain-20261127'
FORMAT = 'lorcana-expert-resource-job/1'
GLOBAL_SECONDS = 10800
CATEGORY_SECONDS = {'smoke': 300, 'collection': 3600, 'development': 1200,
                    'gate': 1500, 'confirmation': 1500}
JOB_SECONDS = {'preparation': 1500, 'smoke': 300, 'collection': 1500,
               'development': 1200, 'gate': 1500, 'confirmation': 1500, 'fit': 600}
HISTORICAL_PREPARATION = 'r5-001-collector-focused-build'


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _read(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('missing or symbolic resource evidence: ' + str(path))
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError('resource evidence must be an object: ' + str(path))
    return value


def _seconds(value, label):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(label + ' must be a finite number')
    return float(value)


def _job_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'r5-[A-Za-z0-9][A-Za-z0-9_.-]{0,91}', value):
        raise ValueError('invalid R5 resource job id')
    return value


def resource_path(root, job_id):
    return Path(root).resolve() / 'prepared-requests' / _job_id(job_id) / 'resource.json'


def declaration(job_id, *, root=R):
    path = resource_path(root, job_id)
    value = _read(path)
    if value.get('format') != FORMAT or value.get('job_id') != job_id:
        raise ValueError('resource declaration identity/format differs: ' + str(path))
    category = value.get('category')
    seconds = value.get('max_seconds')
    if category not in JOB_SECONDS or type(seconds) is not int or not 0 < seconds <= JOB_SECONDS[category]:
        raise ValueError('undeclared category or job cap exceeds fixed R5 plan: ' + str(path))
    return {'path': str(path), 'sha256': sha(path), 'job_id': job_id,
            'category': category, 'max_seconds': seconds}


def resource_snapshot(root=R, service=C / 'service', now=None):
    """Actual sum of claimed→finished/now wall time, including failed jobs.

    Every R5 execution needs an immutable, pinned resource declaration, except
    the already-completed initial collector build, which predates this module.
    Empty/malformed/unclassified evidence fails closed, never resets spending.
    """
    root, service = Path(root).resolve(), Path(service).resolve()
    now = _seconds(time.time() if now is None else now, 'now')
    rows = []
    totals = {category: 0.0 for category in JOB_SECONDS}
    active = []
    for directory in sorted((service / 'jobs').glob('r5-*')):
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError('invalid R5 supervisor job evidence: ' + str(directory))
        job_id = _job_id(directory.name)
        path = directory / 'execution.json'
        execution = _read(path)
        if execution.get('job_id', job_id) != job_id:
            raise ValueError('supervisor execution identity differs: ' + str(path))
        claimed = _seconds(execution.get('claimed_epoch'), 'claimed_epoch')
        finished_value = execution.get('finished_epoch')
        finished = _seconds(finished_value, 'finished_epoch') if finished_value is not None else now
        if finished < claimed:
            raise ValueError('negative supervisor wall time: ' + str(path))
        elapsed = finished - claimed
        if job_id == HISTORICAL_PREPARATION:
            if finished_value is None:
                raise ValueError('historical preparation must already be finished')
            resource = {'path': None, 'sha256': None, 'job_id': job_id,
                        'category': 'preparation', 'max_seconds': 1500,
                        'historical_exception': True, 'previously_reported_seconds': 35.393466}
        else:
            resource = declaration(job_id, root=root)
            pins = execution.get('immutable_inputs')
            if not isinstance(pins, dict) or pins.get(resource['path']) != resource['sha256']:
                raise ValueError('resource declaration was not pinned at supervisor claim: ' + job_id)
        category = resource['category']
        totals[category] += elapsed
        if finished_value is None:
            active.append(job_id)
        rows.append(dict(job_id=job_id, category=category, seconds=elapsed,
                         claimed_epoch=claimed, finished_epoch=finished_value,
                         outcome=execution.get('outcome'), active=finished_value is None,
                         declaration=resource, execution=str(path), execution_sha256=sha(path)))
    if len(active) > 1:
        raise RuntimeError('R5 admits one active supervised job at a time')
    total = sum(totals.values())
    return dict(format='lorcana-r5-resource-snapshot/1', now=now, jobs=rows,
                total_seconds=total, category_seconds=totals, active_jobs=active,
                global_cap_seconds=GLOBAL_SECONDS, category_caps_seconds=CATEGORY_SECONDS,
                remaining_global_seconds=max(0.0, GLOBAL_SECONDS-total),
                remaining_category_seconds={k: max(0.0, v-totals[k]) for k, v in CATEGORY_SECONDS.items()},
                includes_failures=True, wall_rule='sum claimed_epoch to finished_epoch, or now if active')


def admission(job_id, category, max_seconds, *, root=R, service=C / 'service', now=None):
    """Reserve this job's declared remaining allowance against actual spend."""
    job_id = _job_id(job_id)
    resource = declaration(job_id, root=root)
    if resource['category'] != category or resource['max_seconds'] != max_seconds:
        raise ValueError('runtime category/cap differs from immutable resource declaration')
    snapshot = resource_snapshot(root=root, service=service, now=now)
    current = next((row for row in snapshot['jobs'] if row['job_id'] == job_id), None)
    if current and not current['active']:
        raise RuntimeError('finished R5 job cannot be admitted again')
    if any(active != job_id for active in snapshot['active_jobs']):
        raise RuntimeError('another R5 supervised job is active')
    elapsed = current['seconds'] if current else 0.0
    remaining = max_seconds-elapsed
    if remaining <= 0:
        raise RuntimeError('R5 per-job claimed wall-clock cap exhausted')
    if snapshot['total_seconds'] + remaining > GLOBAL_SECONDS:
        raise RuntimeError('insufficient global R5 wall-clock allowance for declared job')
    if category in CATEGORY_SECONDS and snapshot['category_seconds'][category] + remaining > CATEGORY_SECONDS[category]:
        raise RuntimeError('insufficient '+category+' R5 wall-clock allowance for declared job')
    return dict(admitted=True, job_id=job_id, declaration=resource,
                declared_remaining_seconds=remaining, snapshot=snapshot)


def _ledger(root, snapshot):
    path = Path(root) / 'resource-ledger.json'
    temporary = path.with_name(path.name+'.tmp')
    temporary.write_text(json.dumps(snapshot, indent=2, sort_keys=True)+'\n')
    temporary.replace(path)


class BudgetJob(LifecycleJob):
    """One native process in the inherited supervisor group, no nested wrapper."""
    def __init__(self, evidence, seconds, *, category, root=R, service=C / 'service', job_id=None):
        self.resource_root = Path(root).resolve()
        self.resource_service = Path(service).resolve()
        self.resource_job = _job_id(job_id or os.environ.get('AIR_LAB_JOB_ID', ''))
        self.resource_category = category
        resource = declaration(self.resource_job, root=self.resource_root)
        if type(seconds) is not int or not 0 < seconds <= resource['max_seconds']:
            raise ValueError('native wrapper deadline exceeds immutable outer resource cap')
        self.resource_seconds = resource['max_seconds']
        admitted = admission(self.resource_job, category, resource['max_seconds'], root=self.resource_root,
                             service=self.resource_service)
        self.resource_declaration = admitted['declaration']
        super().__init__(evidence, seconds)
        if self.job != self.resource_job:
            self.close()
            raise RuntimeError('resource job id differs from supervisor environment')
        _ledger(self.resource_root, admitted['snapshot'])

    def check(self):
        super().check()
        if (self.resource_root/'STOP').exists():
            raise RuntimeError('R5 STOP requested')
        declared = declaration(self.resource_job, root=self.resource_root)
        if declared != self.resource_declaration:
            raise RuntimeError('immutable resource declaration changed during native work')
        snapshot = resource_snapshot(root=self.resource_root, service=self.resource_service)
        current = next((row for row in snapshot['jobs'] if row['job_id'] == self.resource_job), None)
        if current is None or not current['active'] or snapshot['active_jobs'] != [self.resource_job]:
            raise RuntimeError('native work lacks its sole active supervisor execution')
        _ledger(self.resource_root, snapshot)
        if current['seconds'] >= self.resource_seconds:
            raise RuntimeError('R5 per-job claimed wall-clock cap reached')
        if snapshot['total_seconds'] >= GLOBAL_SECONDS:
            raise RuntimeError('R5 cumulative 10800-second wall-clock cap reached')
        if self.resource_category in CATEGORY_SECONDS and snapshot['category_seconds'][self.resource_category] >= CATEGORY_SECONDS[self.resource_category]:
            raise RuntimeError('R5 cumulative '+self.resource_category+' wall-clock cap reached')
