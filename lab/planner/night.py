"""Overnight job runner: works through <night>/queue.json one job at a time.

Start it detached so a chat-session restart cannot stop it, with a process-bound
idle-sleep assertion (AGENTS.md: the display stays free to sleep):

  nohup caffeinate -i -s python3 -B -m planner.night --night planner/runs/night-20261117 > .../runner.log 2>&1 &

The queue is re-read before every job, so jobs can be appended or edited while it runs.
A job is {"id", "cmd": [...], "not_after": "YYYY-MM-DDTHH:MM", "final": false}.
  * not_after: skip the job if it has not started by then (local time);
  * final: report jobs. At final_at any running non-final job is stopped and the
    final jobs run; at hard_stop everything stops.
Each job writes jobs/<id>.log and, when it ends, jobs/<id>.done ({"rc", "seconds"}).
sources/<id>.json records the SHA-256 of every planner/*.py file the job could import, so
results can be tied to exact code. A file named STOP in the night folder ends the run.
"""
import argparse
import hashlib
import json
import os
import signal
import subprocess
import time
from datetime import datetime
from pathlib import Path

from planner import ROOT


def now():
    return datetime.now()


def parse(t):
    return datetime.fromisoformat(t) if t else None


def source_hashes():
    out = {}
    for f in sorted((ROOT / 'planner').glob('*.py')):
        out[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def stop(proc):
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        for _ in range(30):
            if proc.poll() is not None:
                return
            time.sleep(1)
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--night', required=True)
    a = ap.parse_args()
    night = ROOT / a.night if not Path(a.night).is_absolute() else Path(a.night)
    jobs_dir = night / 'jobs'
    src_dir = night / 'sources'
    jobs_dir.mkdir(parents=True, exist_ok=True)
    src_dir.mkdir(parents=True, exist_ok=True)
    status = {'pid': os.getpid(), 'started': now().isoformat(timespec='seconds'), 'done': [], 'current': None}

    def write_status():
        (night / 'status.json').write_text(json.dumps(status, indent=1))

    finals_started = False
    while True:
        queue = json.loads((night / 'queue.json').read_text())
        final_at, hard_stop = parse(queue['final_at']), parse(queue['hard_stop'])
        finished = {d['id'] for d in status['done']}
        pending = [j for j in queue['jobs'] if j['id'] not in finished]
        if (night / 'STOP').exists() or not pending or now() >= hard_stop:
            break
        if now() >= final_at:
            finals_started = True
        job = next((j for j in pending if j.get('final') or not finals_started), None)
        if job is None:
            break
        if not job.get('final') and job.get('not_after') and now() > parse(job['not_after']):
            status['done'].append({'id': job['id'], 'skipped': 'not started by ' + job['not_after']})
            write_status()
            continue
        (src_dir / f"{job['id']}.json").write_text(json.dumps(source_hashes(), indent=1))
        log = open(jobs_dir / f"{job['id']}.log", 'w')
        t0 = time.time()
        status['current'] = {'id': job['id'], 'started': now().isoformat(timespec='seconds'), 'cmd': job['cmd']}
        write_status()
        proc = subprocess.Popen(job['cmd'], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        reason = None
        while proc.poll() is None:
            time.sleep(10)
            if (night / 'STOP').exists():
                reason = 'STOP file'
            elif now() >= hard_stop:
                reason = 'hard stop'
            elif not job.get('final') and now() >= final_at:
                reason = 'final_at reached'
            if reason:
                stop(proc)
                break
        log.close()
        rc = proc.wait()
        row = {'id': job['id'], 'rc': rc, 'seconds': round(time.time() - t0),
               'ended': now().isoformat(timespec='seconds')}
        if reason:
            row['stopped'] = reason
        status['done'].append(row)
        status['current'] = None
        write_status()
        (jobs_dir / f"{job['id']}.done").write_text(json.dumps(row))
    status['finished'] = now().isoformat(timespec='seconds')
    write_status()
    (night / 'FINISHED').write_text(status['finished'])


if __name__ == '__main__':
    main()
