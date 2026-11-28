"""Bounded native children inside the Air supervisor's owned process group.

For the new on-policy fit/gate wrappers only. No independent session/group,
power assertion, display assertion, or AC policy is created here. The outer
Air supervisor owns AC pausing and group-wide cleanup.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import signal
import subprocess
import time

RUN=Path('/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/air-learning-chain-20261127')
MAX_SECONDS=1720


def require(ok,message):
    if not ok:raise RuntimeError(message)


def atomic(path,value):
    path=Path(path);temp=path.with_name(path.name+'.tmp')
    temp.write_text(json.dumps(value,indent=2,sort_keys=True)+'\n');temp.replace(path)


class SupervisedJob:
    def __init__(self,evidence,seconds):
        self.service=os.environ.get('AIR_LAB_SERVICE_ID','')
        self.job=os.environ.get('AIR_LAB_JOB_ID','')
        require(bool(self.service.strip()) and bool(self.job.strip()),
                'on-policy jobs require AIR_LAB_SERVICE_ID and AIR_LAB_JOB_ID from the supervisor')
        self.pid=os.getpid();self.pgid=os.getpgrp()
        require(self.pid==self.pgid,'on-policy wrapper must lead the supervisor-owned process group')
        require(0<seconds<=MAX_SECONDS,'on-policy hard duration cap is 1720 seconds')
        self.evidence=Path(evidence);self.deadline=time.monotonic()+seconds
        self.deadline_epoch=time.time()+seconds;self.stopped=False;self.child=None
        self.poll_seconds=.5;self.termination_grace=5.
        self.previous_handlers={}
        for sig in (signal.SIGTERM,signal.SIGINT):
            self.previous_handlers[sig]=signal.getsignal(sig)
            signal.signal(sig,self.on_signal)

    def on_signal(self,*_):self.stopped=True

    def check(self):
        require(os.getpgrp()==self.pgid and self.pgid==os.getpid(),'supervisor process-group ownership changed')
        require(not self.stopped and not (RUN/'STOP').exists() and not (RUN/'service/STOP').exists()
                and not (self.evidence/'STOP').exists(),'on-policy stop requested')
        require(time.monotonic()<self.deadline and time.time()<self.deadline_epoch,'on-policy hard job deadline reached')
        # AC supervision intentionally stays outside: a battery transition
        # SIGSTOPs this wrapper AND its inherited native child together.

    def terminate_child(self):
        child=self.child
        if child is None or child.poll() is not None:return
        # Never killpg here: the child shares OUR supervisor-owned group.
        # Native workers are threads; the outer supervisor cleans the whole
        # owned group on every exit, including any unexpected descendants.
        try:child.send_signal(signal.SIGCONT)
        except ProcessLookupError:pass
        try:child.terminate()
        except ProcessLookupError:pass
        try:child.wait(timeout=self.termination_grace)
        except subprocess.TimeoutExpired:
            try:child.kill()
            except ProcessLookupError:pass
            child.wait(timeout=self.termination_grace)

    def run(self,cmd,label):
        self.check();env=os.environ.copy();env['CARDNET_RESIDUAL']='on'
        require(env.get('AIR_LAB_SERVICE_ID')==self.service and env.get('AIR_LAB_JOB_ID')==self.job,
                'supervisor job environment changed')
        command=list(map(str,cmd));record={'argv':command,'service_id':self.service,'job_id':self.job,
                'wrapper_pid':self.pid,'process_group':self.pgid,'deadline_epoch':self.deadline_epoch,
                'native_inherits_supervisor_group':True,'independent_caffeinate':False}
        atomic(self.evidence/(label+'-command.json'),record)
        try:
            with (self.evidence/(label+'.log')).open('wb') as stream:
                # Deliberately no start_new_session or process_group override.
                self.child=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=stream,
                                            stderr=subprocess.STDOUT,env=env)
                record['native_pid']=self.child.pid
                atomic(self.evidence/(label+'-command.json'),record)
                while self.child.poll() is None:
                    self.check()
                    try:require(os.getpgid(self.child.pid)==self.pgid,'native child escaped the supervised group')
                    except ProcessLookupError:
                        if self.child.poll() is None:raise
                    time.sleep(min(self.poll_seconds,max(.001,self.deadline-time.monotonic())))
                require(self.child.returncode==0,label+' native process failed')
            self.check();self.child=None
        except BaseException:
            self.terminate_child();raise

    def close(self):
        self.terminate_child()
        for sig,handler in self.previous_handlers.items():signal.signal(sig,handler)
        self.previous_handlers.clear()
