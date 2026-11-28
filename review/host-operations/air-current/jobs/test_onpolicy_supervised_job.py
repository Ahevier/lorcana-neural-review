"""Lightweight Air-only ownership/cleanup tests; no games, models or fitting.

Each integration fixture gets its own short-lived group, then the test cleans
only that fixture group. Native Python fixtures emulate the Rust child process.
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from onpolicy_supervised_job import SupervisedJob


FIXTURE=r'''
import json,os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from onpolicy_supervised_job import SupervisedJob
root=Path(sys.argv[2]);spec=json.loads(sys.argv[3])
job=SupervisedJob(root,spec['seconds']);job.poll_seconds=.02;job.termination_grace=.1
child_code="""
import json,os,signal,sys,time
from pathlib import Path
root=Path(sys.argv[1]);mode=sys.argv[2]
if mode=='ignore-term':signal.signal(signal.SIGTERM,signal.SIG_IGN)
(root/'native.json').write_text(json.dumps({'pid':os.getpid(),'pgid':os.getpgrp(),'parent':os.getppid(),
    'service':os.environ.get('AIR_LAB_SERVICE_ID'),'job':os.environ.get('AIR_LAB_JOB_ID')}))
if mode!='exit':time.sleep(60)
"""
error=None
try:job.run([sys.executable,'-c',child_code,str(root),spec['mode']],'fixture-native')
except Exception as exc:error=str(exc)
finally:job.close()
result={'wrapper_pid':os.getpid(),'wrapper_pgid':os.getpgrp(),'error':error,
        'child_returncode':None if job.child is None else job.child.poll()}
(root/'fixture-result.json').write_text(json.dumps(result))
'''


class SupervisedJobTests(unittest.TestCase):
    def fixture(self,root,mode,seconds):
        env=os.environ.copy();env.update(AIR_LAB_SERVICE_ID='test-supervisor-fixture',AIR_LAB_JOB_ID='test-owned-job')
        return subprocess.Popen([sys.executable,'-c',FIXTURE,str(Path(__file__).resolve().parent),str(root),
                                 json.dumps({'mode':mode,'seconds':seconds})],env=env,
                                stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                start_new_session=True)

    def finish(self,proc):
        try:
            stdout,stderr=proc.communicate(timeout=8)
            self.assertEqual(proc.returncode,0,(stdout,stderr))
        finally:
            # This is ONLY the separately grouped, short-lived test fixture.
            try:os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            if proc.poll() is None:proc.wait(timeout=2)

    def ready(self,path,proc):
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            if path.exists():return json.loads(path.read_text())
            if proc.poll() is not None:break
            time.sleep(.02)
        self.fail('short-lived native fixture did not become ready')

    def assert_gone(self,pid):
        with self.assertRaises(ProcessLookupError):os.kill(pid,0)

    def test_requires_both_supervisor_identity_fields(self):
        for values in ({},{'AIR_LAB_SERVICE_ID':'service'},{'AIR_LAB_JOB_ID':'job'}):
            with mock.patch.dict(os.environ,values,clear=True):
                with self.assertRaisesRegex(RuntimeError,'require AIR_LAB_SERVICE_ID'):
                    SupervisedJob(Path('/unused'),1)

    def test_wrapper_must_be_group_leader(self):
        with mock.patch.dict(os.environ,{'AIR_LAB_SERVICE_ID':'service','AIR_LAB_JOB_ID':'job'}), \
             mock.patch('onpolicy_supervised_job.os.getpid',return_value=123), \
             mock.patch('onpolicy_supervised_job.os.getpgrp',return_value=456):
            with self.assertRaisesRegex(RuntimeError,'must lead'):
                SupervisedJob(Path('/unused'),1)

    def test_native_inherits_owned_group_and_job_environment(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);proc=self.fixture(root,'exit',3)
            try:
                self.finish(proc)
                native=json.loads((root/'native.json').read_text())
                result=json.loads((root/'fixture-result.json').read_text())
                self.assertEqual(native['pgid'],proc.pid)
                self.assertEqual(native['parent'],proc.pid)
                self.assertEqual(result['wrapper_pgid'],proc.pid)
                self.assertEqual(native['service'],'test-supervisor-fixture')
                self.assertEqual(native['job'],'test-owned-job')
                self.assertIsNone(result['error'])
                command=json.loads((root/'fixture-native-command.json').read_text())
                self.assertTrue(command['native_inherits_supervisor_group'])
                self.assertFalse(command['independent_caffeinate'])
                self.assert_gone(native['pid'])
            finally:
                if proc.poll() is None:self.finish(proc)

    def test_deadline_directly_kills_child_that_ignores_term(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);proc=self.fixture(root,'ignore-term',1)
            try:
                native=self.ready(root/'native.json',proc)
                self.finish(proc)
                result=json.loads((root/'fixture-result.json').read_text())
                self.assertIn('deadline',result['error'])
                self.assertEqual(result['child_returncode'],-signal.SIGKILL)
                self.assert_gone(native['pid'])
            finally:
                if proc.poll() is None:self.finish(proc)

    def test_group_signal_reaches_wrapper_and_native_child(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);proc=self.fixture(root,'sleep',4)
            try:
                native=self.ready(root/'native.json',proc)
                self.assertEqual(native['pgid'],proc.pid)
                os.killpg(proc.pid,signal.SIGTERM)
                self.finish(proc)
                result=json.loads((root/'fixture-result.json').read_text())
                self.assertIsNotNone(result['error'])
                self.assert_gone(native['pid'])
            finally:
                if proc.poll() is None:self.finish(proc)


if __name__=='__main__':unittest.main()
