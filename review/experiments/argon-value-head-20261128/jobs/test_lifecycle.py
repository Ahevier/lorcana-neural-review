import errno
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock
from lifecycle import LifecycleJob, SupervisedJob


class LifecycleRaceTests(unittest.TestCase):
    def exercise(self, code, timeout=False):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        job = object.__new__(LifecycleJob)
        job.evidence = Path(temporary.name)
        job.check = mock.Mock()
        job.child = mock.Mock(pid=12345)
        job.child.poll.return_value = code
        if timeout:
            job.child.wait.side_effect = subprocess.TimeoutExpired(['native'], .05)
        error = ProcessLookupError(errno.ESRCH, 'No such process')
        return job, error

    def test_exited_zero_race_is_accepted_and_recorded(self):
        job, error = self.exercise(0)
        with mock.patch.object(SupervisedJob, 'run', side_effect=error):
            job.run(['native'], 'native')
        self.assertIsNone(job.child)
        self.assertTrue((job.evidence / 'native-exit-race.json').is_file())
        job.check.assert_called_once()

    def test_nonzero_exit_race_is_not_accepted(self):
        job, error = self.exercise(7)
        with mock.patch.object(SupervisedJob, 'run', side_effect=error):
            with self.assertRaises(ProcessLookupError):
                job.run(['native'], 'native')
        self.assertFalse((job.evidence / 'native-exit-race.json').exists())

    def test_live_or_unobserved_child_is_not_accepted(self):
        job, error = self.exercise(None, timeout=True)
        with mock.patch.object(SupervisedJob, 'run', side_effect=error):
            with self.assertRaises(ProcessLookupError):
                job.run(['native'], 'native')
        self.assertFalse((job.evidence / 'native-exit-race.json').exists())
