"""Pure R8 budget artifact checks; no native execution or process groups."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('r8_budget_under_test',HERE/'resource_budget.py')
B=importlib.util.module_from_spec(spec);spec.loader.exec_module(B)


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name).resolve();self.old=self.base/'r5';self.previous=self.base/'r7';self.root=self.base/'r8';self.service=self.base/'service'
        self.old.mkdir();self.previous.mkdir();self.root.mkdir();(self.service/'jobs').mkdir(parents=True)
        (self.old/'jobs').mkdir();(self.old/'jobs/resource_budget.py').write_text('# unchanged old-budget fixture\n')
        (self.previous/'jobs').mkdir();(self.previous/'jobs/resource_budget.py').write_text('# unchanged R7 budget fixture\n')
        for obj,name,value in ((B,'R7',self.previous),(B.OLD,'R5',self.old)):
            p=patch.object(obj,name,value);p.start();self.addCleanup(p.stop)
    def declare(self,name,category,cap):
        root=self.old if name.startswith('r5-') else self.previous if name.startswith('r7-') else self.root
        path=root/'prepared-requests'/name/'resource.json';path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(dict(format=B.OLD.OLD.FORMAT if name.startswith('r5-') else B.OLD.FORMAT if name.startswith('r7-') else B.FORMAT,
            job_id=name,category=category,max_seconds=cap,global_cap_seconds=10800)))
        return path
    def job(self,name,category='fit',cap=300,seconds=10,active=False,outcome='complete'):
        resource=self.declare(name,category,cap);directory=self.service/'jobs'/name;directory.mkdir()
        record=dict(job_id=name,claimed_epoch=20000-seconds,outcome=outcome,immutable_inputs={str(resource):B.sha(resource)})
        if not active:record['finished_epoch']=20000
        path=directory/'execution.json';path.write_text(json.dumps(record));return path
    def snapshot(self):return B.resource_snapshot(root=self.root,service=self.service,now=20000)
    def admit(self,name,category,cap):return B.admission(name,category,cap,root=self.root,service=self.service,now=20000)

    def test_old_failures_new_failures_and_active_wall_all_count(self):
        self.job('r5-r6-failed','gate',100,100,outcome='failed')
        self.job('r7-failed','fit',100,12,outcome='failed')
        self.job('r8-failed','fit',100,4,outcome='failed')
        self.job('r8-active','fit',100,3,active=True)
        s=self.snapshot();self.assertEqual(s['old_campaign_seconds'],112);self.assertEqual(s['r8_seconds'],7)
        self.assertEqual(s['total_seconds'],119);self.assertEqual(s['remaining_global_seconds'],10681)
        self.assertEqual(s['category_seconds']['fit'],7);self.assertTrue(s['includes_failures'])

    def test_no_global_reset_despite_empty_new_campaign(self):
        self.job('r5-used','preparation',1500,10550,outcome='failed');self.declare('r8-fit','fit',300)
        with self.assertRaisesRegex(RuntimeError,'ORIGINAL shared'):self.admit('r8-fit','fit',300)
        self.assertEqual(self.snapshot()['total_seconds'],10550)

    def test_old_spend_is_recomputed_not_cached(self):
        path=self.job('r5-used','reporting' if False else 'preparation',1500,100)
        self.assertEqual(self.snapshot()['old_campaign_seconds'],100)
        row=json.loads(path.read_text());row['claimed_epoch']-=7;path.write_text(json.dumps(row))
        self.assertEqual(self.snapshot()['old_campaign_seconds'],107)

    def test_old_initial_build_exception_still_counts_real_wall(self):
        directory=self.service/'jobs'/B.OLD.OLD.HISTORICAL_PREPARATION;directory.mkdir()
        (directory/'execution.json').write_text(json.dumps(dict(claimed_epoch=100,finished_epoch=135.393466)))
        self.assertAlmostEqual(self.snapshot()['total_seconds'],35.393466)

    def test_active_old_and_new_jobs_cannot_overlap(self):
        self.job('r5-r6-active','development',10,1,active=True)
        self.job('r8-active','fit',100,1,active=True)
        with self.assertRaisesRegex(RuntimeError,'across R5/R6/R7/R8'):self.snapshot()

    def test_active_old_job_blocks_new_admission(self):
        self.job('r5-r6-active','development',10,1,active=True);self.declare('r8-next','fit',300)
        with self.assertRaisesRegex(RuntimeError,'another old/new'):self.admit('r8-next','fit',300)

    def test_missing_old_or_new_evidence_is_never_zero_spend(self):
        directory=self.service/'jobs/r5-unknown';directory.mkdir()
        with self.assertRaises(ValueError):self.snapshot()
        directory.rmdir();(self.service/'jobs/r8-unknown').mkdir()
        with self.assertRaises(ValueError):self.snapshot()

    def test_unpinned_or_changed_new_declaration_fails_closed(self):
        path=self.job('r8-a');row=json.loads(path.read_text());row['immutable_inputs']={};path.write_text(json.dumps(row))
        with self.assertRaisesRegex(ValueError,'not pinned'):self.snapshot()

    def test_new_categories_have_aggregate_caps_and_global_is_original(self):
        self.assertEqual(sum(B.CATEGORY_SECONDS.values()),4380);self.assertEqual(B.GLOBAL_SECONDS,10800)
        self.job('r8-old','development',100,100);self.declare('r8-exact','development',200)
        self.assertTrue(self.admit('r8-exact','development',200)['admitted'])
        self.declare('r8-too-much','development',201)
        with self.assertRaisesRegex(RuntimeError,'development cumulative'):self.admit('r8-too-much','development',201)

    def test_exact_global_boundary_admits_but_does_not_expand(self):
        self.job('r5-used','preparation',1500,10500);self.declare('r8-exact','fit',300)
        self.assertTrue(self.admit('r8-exact','fit',300)['admitted'])
        p=self.root/'prepared-requests/r8-exact/resource.json';v=json.loads(p.read_text());v['global_cap_seconds']=12000;p.write_text(json.dumps(v))
        with self.assertRaisesRegex(ValueError,'reset or expand'):self.admit('r8-exact','fit',300)

    def test_native_and_category_caps_are_bounded(self):
        for name,category,cap in [('r8-big','gate',1501),('r8-fit','fit',301),('r8-report','reporting',181)]:
            self.declare(name,category,cap)
            with self.assertRaisesRegex(ValueError,'cap exceeds'):B.declaration(name,root=self.root)

    def test_finished_job_cannot_restart_and_ledger_is_reporting_only(self):
        self.job('r8-finished');(self.root/'resource-ledger.json').write_text('not authoritative')
        self.assertEqual(self.snapshot()['total_seconds'],10)
        with self.assertRaisesRegex(RuntimeError,'cannot be reused'):self.admit('r8-finished','fit',300)

    def test_periodic_check_stops_at_actual_shared_global_cap(self):
        self.job('r5-used','preparation',1500,10790,outcome='failed');self.job('r8-live','preparation',50,11,active=True)
        job=B.BudgetJob.__new__(B.BudgetJob);job.resource_root=self.root;job.resource_service=self.service
        job.resource_job='r8-live';job.resource_category='preparation';job.resource_seconds=50
        job.resource_declaration=B.declaration('r8-live',root=self.root)
        with patch.object(B.LifecycleJob,'check'),patch.object(B.time,'time',return_value=20000):
            with self.assertRaisesRegex(RuntimeError,'ORIGINAL shared10800'):job.check()

    def test_inherits_existing_group_owner_without_nested_runner(self):
        self.assertEqual(B.BudgetJob.__bases__,(B.LifecycleJob,));self.assertNotIn('run',B.BudgetJob.__dict__)
        self.assertNotIn('Popen',B.__dict__)


if __name__=='__main__':unittest.main()
