#!/usr/bin/env python3
"""Finite Pro-only mirror of Air result metadata. No models, games or jobs."""
from pathlib import Path
import json
import shlex
import signal
import subprocess
import time

ROOT = Path('/Users/alexhevier/Downloads/brain/lorcana-lab')
RUN = ROOT / 'planner/runs/argon-no-weight-decay-20261128'
STOP = False


def stop(_signal, _frame):
    global STOP
    STOP = True


def main():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    ssh = shlex.join(['ssh', '-i', '/Users/alexhevier/.ssh/lorcana_air_ed25519',
                      '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10'])
    command = ['rsync', '-rt', '--prune-empty-dirs', '-e', ssh]
    for folder in ('jobs', 'tasks', 'prepared-requests', 'bin', 'permissions'):
        command.append('--exclude=/' + folder + '/***')
    command.extend(['--include=/inputs/activation.json', '--include=*/', '--include=run.json', '--include=summary.json',
                    '--include=status.json', '--include=result.json',
                    '--include=train.stats.json', '--include=/analysis/*.json',
                    '--exclude=*', 'alexhevier@100.84.53.71:' + str(RUN) + '/',
                    str(RUN) + '/'])
    end = time.monotonic() + 10800
    while not STOP and time.monotonic() < end:
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=45)
            print(json.dumps({'epoch': time.time(), 'returncode': result.returncode,
                              'error': result.stderr[:240] if result.returncode else None}), flush=True)
        except subprocess.TimeoutExpired:
            print(json.dumps({'epoch': time.time(), 'error': 'metadata rsync timeout'}), flush=True)
        until = min(end, time.monotonic() + 20)
        while not STOP and time.monotonic() < until:
            time.sleep(max(0, min(1, until - time.monotonic())))
    print(json.dumps({'epoch': time.time(), 'stopped': True}), flush=True)


if __name__ == '__main__':
    main()
