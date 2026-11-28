"""Pure artifact tests; no native children, SSH, training or process groups."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import resource_budget as B


class Fixture:
    def __init__(self, base):
        self.root = Path(base).resolve()/'r5'
        self.service = Path(base).resolve()/'service'
        self.root.mkdir(); (self.service/'jobs').mkdir(parents=True)

    def declare(self, name, category, cap):
        path=B.resource_path(self.root,name);path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(dict(format=B.FORMAT,job_id=name,category=category,
            max_seconds=cap,global_cap_seconds=10800)))
        return path

    def job(self, name, category='preparation', cap=1500, elapsed=10,
            active=False, outcome='complete', now=10000):
        resource=self.declare(name,category,cap)
        directory=self.service/'jobs'/name;directory.mkdir()
        value=dict(format='lorcana-air-bounded-supervisor/1',job_id=name,
            claimed_epoch=now-elapsed,outcome=outcome,
            immutable_inputs={str(resource):B.sha(resource)})
        if not active:value['finished_epoch']=now
        (directory/'execution.json').write_text(json.dumps(value))
        return directory/'execution.json'

    def snapshot(self,now=10000):
        return B.resource_snapshot(root=self.root,service=self.service,now=now)

    def admit(self,name,category,cap,now=10000):
        return B.admission(name,category,cap,root=self.root,service=self.service,now=now)


class ResourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.f=Fixture(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()

    def test_failed_jobs_and_active_claims_both_count(self):
        self.f.job('r5-a','collection',100,30,outcome='failed')
        self.f.job('r5-b','collection',100,20,active=True)
        s=self.f.snapshot();self.assertEqual(s['total_seconds'],50)
        self.assertEqual(s['category_seconds']['collection'],50)
        self.assertEqual(s['active_jobs'],['r5-b']);self.assertTrue(s['includes_failures'])

    def test_historical_build_uses_real_wall_not_hardcoded_rounding(self):
        directory=self.f.service/'jobs'/B.HISTORICAL_PREPARATION;directory.mkdir()
        (directory/'execution.json').write_text(json.dumps(dict(
            claimed_epoch=100,finished_epoch=135.393466,outcome='complete')))
        s=self.f.snapshot();self.assertAlmostEqual(s['total_seconds'],35.393466)
        self.assertEqual(s['jobs'][0]['category'],'preparation')

    def test_existing_smoke_format_and_extra_fields_are_supported(self):
        self.f.job('r5-002-smoke','smoke',180,42)
        self.assertEqual(self.f.snapshot()['category_seconds']['smoke'],42)

    def test_unclassified_job_cannot_reset_accounting(self):
        d=self.f.service/'jobs/r5-unknown';d.mkdir()
        (d/'execution.json').write_text(json.dumps(dict(claimed_epoch=1,finished_epoch=2)))
        with self.assertRaisesRegex(ValueError,'resource evidence'):self.f.snapshot()

    def test_missing_execution_fails_closed(self):
        (self.f.service/'jobs/r5-unknown').mkdir()
        with self.assertRaisesRegex(ValueError,'resource evidence'):self.f.snapshot()

    def test_resource_declaration_must_have_been_pinned(self):
        path=self.f.job('r5-a','fit',600,12)
        value=json.loads(path.read_text());value['immutable_inputs']={};path.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,'not pinned'):self.f.snapshot()

    def test_changed_historical_category_is_detected(self):
        self.f.job('r5-a','collection',100,12)
        self.f.declare('r5-a','preparation',100)
        with self.assertRaisesRegex(ValueError,'not pinned'):self.f.snapshot()

    def test_collection_reserves_whole_new_job_before_start(self):
        self.f.job('r5-a','collection',1500,3500)
        self.f.declare('r5-b','collection',120)
        with self.assertRaisesRegex(RuntimeError,'collection'):self.f.admit('r5-b','collection',120)

    def test_gate_and_confirmation_are_block_totals_not_per_shard(self):
        for category in ('gate','confirmation'):
            self.f.job('r5-old-'+category,category,1500,1400)
            self.f.declare('r5-new-'+category,category,120)
            with self.assertRaisesRegex(RuntimeError,category):
                self.f.admit('r5-new-'+category,category,120)

    def test_development_and_proof_share_declared_category(self):
        self.f.job('r5-dev','development',1200,1150)
        self.f.declare('r5-proof','development',60)
        with self.assertRaisesRegex(RuntimeError,'development'):self.f.admit('r5-proof','development',60)

    def test_each_fit_cap_is_600_seconds(self):
        self.f.declare('r5-fit','fit',601)
        with self.assertRaisesRegex(ValueError,'cap exceeds'):self.f.admit('r5-fit','fit',601)

    def test_global_cap_counts_other_stages_and_failures(self):
        self.f.job('r5-failed','preparation',1500,10700,outcome='failed')
        self.f.declare('r5-fit','fit',200)
        with self.assertRaisesRegex(RuntimeError,'global'):self.f.admit('r5-fit','fit',200)

    def test_active_admission_reserves_only_remaining_declared_time(self):
        self.f.job('r5-old','collection',1500,3000)
        self.f.job('r5-current','collection',600,100,active=True)
        answer=self.f.admit('r5-current','collection',600)
        self.assertEqual(answer['declared_remaining_seconds'],500)
        self.assertEqual(answer['snapshot']['category_seconds']['collection'],3100)

    def test_another_active_job_blocks_admission(self):
        self.f.job('r5-other','fit',600,10,active=True)
        self.f.declare('r5-new','fit',600)
        with self.assertRaisesRegex(RuntimeError,'another'):self.f.admit('r5-new','fit',600)

    def test_finished_job_cannot_be_reused(self):
        self.f.job('r5-finished','fit',600,10)
        with self.assertRaisesRegex(RuntimeError,'again'):self.f.admit('r5-finished','fit',600)

    def test_malformed_epochs_and_multiple_active_jobs_fail_closed(self):
        path=self.f.job('r5-a','fit',600,10)
        value=json.loads(path.read_text());value['claimed_epoch']=float('nan');path.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,'finite'):self.f.snapshot()
        value['claimed_epoch']=10001;path.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,'negative'):self.f.snapshot()

    def test_ledger_is_reporting_only(self):
        (self.f.root/'resource-ledger.json').write_text('{not authoritative')
        self.f.job('r5-a','fit',600,10)
        self.assertEqual(self.f.snapshot()['total_seconds'],10)

    def budget_instance(self,name,category,cap):
        instance=B.BudgetJob.__new__(B.BudgetJob)
        instance.resource_root=self.f.root;instance.resource_service=self.f.service
        instance.resource_job=name;instance.resource_category=category;instance.resource_seconds=cap
        instance.resource_declaration=B.declaration(name,root=self.f.root)
        return instance

    def test_periodic_budget_check_uses_actual_elapsed_without_rereservation(self):
        self.f.job('r5-old','collection',1500,3490)
        self.f.job('r5-live','collection',100,10,active=True)
        instance=self.budget_instance('r5-live','collection',100)
        with mock.patch.object(B.LifecycleJob,'check'),mock.patch.object(B.time,'time',return_value=10000),\
             mock.patch.object(B,'admission',side_effect=AssertionError('must not reserve twice')):
            instance.check()
        self.assertTrue((self.f.root/'resource-ledger.json').is_file())

    def test_periodic_category_cap_stops_work(self):
        self.f.job('r5-old','gate',1500,1490)
        self.f.job('r5-live','gate',100,10,active=True)
        instance=self.budget_instance('r5-live','gate',100)
        with mock.patch.object(B.LifecycleJob,'check'),mock.patch.object(B.time,'time',return_value=10000):
            with self.assertRaisesRegex(RuntimeError,'gate'):instance.check()

    def test_periodic_per_job_cap_counts_claim_time(self):
        self.f.job('r5-live','fit',600,600,active=True)
        instance=self.budget_instance('r5-live','fit',600)
        with mock.patch.object(B.LifecycleJob,'check'),mock.patch.object(B.time,'time',return_value=10000):
            with self.assertRaisesRegex(RuntimeError,'per-job'):instance.check()

    def test_budget_wrapper_inherits_the_existing_group_owner(self):
        self.assertEqual(B.BudgetJob.__bases__,(B.LifecycleJob,))
        self.assertNotIn('run',B.BudgetJob.__dict__)
        self.assertNotIn('Popen',B.__dict__)


if __name__=='__main__':unittest.main()
