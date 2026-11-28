"""R8 extra stage caps inside the ORIGINAL cumulative10800-second Air budget.

Old R5/R6/R7 spending is queried dynamically from the unchanged R7 implementation;
this module adds r8-* actual wall, including failures. No counter is reset.
"""
from __future__ import annotations
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import time

L=Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
R=L/'planner/runs/argon-no-weight-decay-20261128'
R7=L/'planner/runs/argon-policy-only-20261128'
C=L/'planner/runs/air-learning-chain-20261127'
sys.path.insert(0,str(R7/'jobs'))
spec=importlib.util.spec_from_file_location('r8_unchanged_r7_budget',R7/'jobs/resource_budget.py')
OLD=importlib.util.module_from_spec(spec);spec.loader.exec_module(OLD)
LifecycleJob=OLD.LifecycleJob
sha,_read,_seconds=OLD.sha,OLD._read,OLD._seconds
FORMAT='lorcana-r8-resource-job/1'
GLOBAL_SECONDS=10800
CATEGORY_SECONDS={'fit':300,'development':300,'gate':1500,'confirmation':1500,'preparation':600,'reporting':180}


def _job_id(value):
    if not isinstance(value,str) or not re.fullmatch(r'r8-[A-Za-z0-9][A-Za-z0-9_.-]{0,91}',value):
        raise ValueError('invalid R8 resource job id')
    return value


def resource_path(root,job_id):
    return Path(root).resolve()/'prepared-requests'/_job_id(job_id)/'resource.json'


def declaration(job_id,*,root=R):
    path=resource_path(root,job_id);value=_read(path)
    if value.get('format')!=FORMAT or value.get('job_id')!=job_id:
        raise ValueError('R8 resource declaration identity/format differs')
    category=value.get('category');seconds=value.get('max_seconds')
    if category not in CATEGORY_SECONDS or type(seconds)is not int or not 0<seconds<=min(1500,CATEGORY_SECONDS[category]):
        raise ValueError('R8 category/job cap exceeds fixed bounded plan')
    if value.get('global_cap_seconds',GLOBAL_SECONDS)!=GLOBAL_SECONDS:
        raise ValueError('R8 cannot reset or expand original global budget')
    return {'path':str(path),'sha256':sha(path),'job_id':job_id,'category':category,'max_seconds':seconds}


def resource_snapshot(root=R,service=C/'service',now=None):
    root,service=Path(root).resolve(),Path(service).resolve()
    now=_seconds(time.time() if now is None else now,'now')
    # Recompute all old costs, even failed R5/R6/R7 or optional old-prefix report
    # jobs. The old implementation remains the authority for its own prefixes.
    old=OLD.resource_snapshot(root=R7,service=service,now=now)
    if old.get('global_cap_seconds')!=GLOBAL_SECONDS or not old.get('includes_failures'):
        raise ValueError('unchanged R7 global/failure-accounting contract differs')
    old_total=_seconds(old.get('total_seconds'),'old campaign total')
    if old_total<0:raise ValueError('negative old campaign spend')
    rows=[];totals={k:0.0 for k in CATEGORY_SECONDS};active=list(old['active_jobs'])
    for directory in sorted((service/'jobs').glob('r8-*')):
        if directory.is_symlink() or not directory.is_dir():raise ValueError('invalid R8 supervisor evidence')
        job_id=_job_id(directory.name);path=directory/'execution.json';execution=_read(path)
        if execution.get('job_id',job_id)!=job_id:raise ValueError('R8 supervisor execution identity differs')
        claimed=_seconds(execution.get('claimed_epoch'),'claimed_epoch')
        finished_value=execution.get('finished_epoch')
        finished=_seconds(finished_value,'finished_epoch') if finished_value is not None else now
        if finished<claimed:raise ValueError('negative R8 claimed wall time')
        elapsed=finished-claimed;resource=declaration(job_id,root=root)
        pins=execution.get('immutable_inputs')
        if not isinstance(pins,dict) or pins.get(resource['path'])!=resource['sha256']:
            raise ValueError('R8 resource declaration was not pinned at supervisor claim')
        totals[resource['category']]+=elapsed
        if finished_value is None:active.append(job_id)
        rows.append(dict(job_id=job_id,category=resource['category'],seconds=elapsed,claimed_epoch=claimed,
            finished_epoch=finished_value,active=finished_value is None,outcome=execution.get('outcome'),
            declaration=resource,execution=str(path),execution_sha256=sha(path)))
    if len(active)>1:raise RuntimeError('one active supervised Air job across R5/R6/R7/R8 is required')
    new_total=sum(totals.values());total=old_total+new_total
    return dict(format='lorcana-r8-shared-resource-snapshot/1',now=now,jobs=[*old['jobs'],*rows],
        old_campaign_seconds=old_total,r8_seconds=new_total,total_seconds=total,
        category_seconds=totals,category_scope='R8-only stage caps; global includes all old R5/R6/R7 plus R8',
        old_campaign_category_seconds=old['category_seconds'],active_jobs=active,
        global_cap_seconds=GLOBAL_SECONDS,category_caps_seconds=CATEGORY_SECONDS,
        remaining_global_seconds=max(0.0,GLOBAL_SECONDS-total),
        remaining_category_seconds={k:max(0.0,cap-totals[k]) for k,cap in CATEGORY_SECONDS.items()},
        includes_failures=True,old_budget_source={'path':str(R7/'jobs/resource_budget.py'),'sha256':sha(R7/'jobs/resource_budget.py')},
        wall_rule='sum actual claimed_epoch to finished_epoch, or now if active; never reset across campaigns')


def admission(job_id,category,max_seconds,*,root=R,service=C/'service',now=None):
    job_id=_job_id(job_id);resource=declaration(job_id,root=root)
    if resource['category']!=category or resource['max_seconds']!=max_seconds:
        raise ValueError('runtime category/cap differs from pinned R8 declaration')
    snapshot=resource_snapshot(root=root,service=service,now=now)
    current=next((r for r in snapshot['jobs'] if r['job_id']==job_id),None)
    if current and not current['active']:raise RuntimeError('finished R8 job cannot be reused')
    if any(x!=job_id for x in snapshot['active_jobs']):raise RuntimeError('another old/new supervised Air job is active')
    remaining=max_seconds-(current['seconds'] if current else 0.0)
    if remaining<=0:raise RuntimeError('R8 per-job claimed wall cap exhausted')
    if snapshot['total_seconds']+remaining>GLOBAL_SECONDS:
        raise RuntimeError('insufficient ORIGINAL shared10800-second allowance')
    if snapshot['category_seconds'][category]+remaining>CATEGORY_SECONDS[category]:
        raise RuntimeError('insufficient R8 '+category+' cumulative allowance')
    return dict(admitted=True,job_id=job_id,declaration=resource,declared_remaining_seconds=remaining,snapshot=snapshot)


def _ledger(root,snapshot):
    path=Path(root)/'resource-ledger.json';temporary=path.with_name(path.name+'.tmp')
    temporary.write_text(json.dumps(snapshot,indent=2,sort_keys=True)+'\n');temporary.replace(path)


class BudgetJob(LifecycleJob):
    """Same supervisor-owned group and AC handling, no nested wrapper/session."""
    def __init__(self,evidence,seconds,*,category,root=R,service=C/'service',job_id=None):
        self.resource_root=Path(root).resolve();self.resource_service=Path(service).resolve()
        self.resource_job=_job_id(job_id or os.environ.get('AIR_LAB_JOB_ID',''))
        resource=declaration(self.resource_job,root=self.resource_root)
        if type(seconds)is not int or not 0<seconds<=resource['max_seconds']:
            raise ValueError('R8 wrapper deadline exceeds declared outer cap')
        self.resource_category=category;self.resource_seconds=resource['max_seconds']
        admitted=admission(self.resource_job,category,self.resource_seconds,root=self.resource_root,service=self.resource_service)
        self.resource_declaration=admitted['declaration'];super().__init__(evidence,seconds)
        if self.job!=self.resource_job:
            self.close();raise RuntimeError('R8 resource job differs from supervisor environment')
        _ledger(self.resource_root,admitted['snapshot'])

    def check(self):
        super().check()
        if (self.resource_root/'STOP').exists():raise RuntimeError('R8 STOP requested')
        if declaration(self.resource_job,root=self.resource_root)!=self.resource_declaration:
            raise RuntimeError('immutable R8 resource declaration changed')
        snapshot=resource_snapshot(root=self.resource_root,service=self.resource_service)
        current=next((r for r in snapshot['jobs'] if r['job_id']==self.resource_job),None)
        if current is None or not current['active'] or snapshot['active_jobs']!=[self.resource_job]:
            raise RuntimeError('R8 lacks its sole active owned supervisor execution')
        _ledger(self.resource_root,snapshot)
        if current['seconds']>=self.resource_seconds:raise RuntimeError('R8 per-job claimed wall cap reached')
        if snapshot['total_seconds']>=GLOBAL_SECONDS:raise RuntimeError('ORIGINAL shared10800-second cap reached')
        if snapshot['category_seconds'][self.resource_category]>=CATEGORY_SECONDS[self.resource_category]:
            raise RuntimeError('R8 cumulative '+self.resource_category+' cap reached')
