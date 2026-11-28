"""R2-only handling of a native process that exits during a group lookup."""
import errno
import json
from pathlib import Path
import subprocess
import sys

C = Path('/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127')
sys.path.insert(0, str(C / 'jobs'))
from onpolicy_supervised_job import SupervisedJob


class LifecycleJob(SupervisedJob):
    def run(self, command, label):
        try:
            return super().run(command, label)
        except ProcessLookupError as exc:
            child = self.child
            if exc.errno != errno.ESRCH or child is None:
                raise
            status = child.poll()
            if status is None:
                try:
                    status = child.wait(timeout=.05)
                except subprocess.TimeoutExpired:
                    raise exc
            if status != 0:
                raise
            self.check()
            record = dict(recovered=True, error='ESRCH during process-group observation',
                          native_pid=child.pid, observed_exit_code=0,
                          scope='R2 wrapper only; native command and output unchanged')
            (self.evidence / (label + '-exit-race.json')).write_text(json.dumps(record, indent=2) + '\n')
            self.child = None
