"""Prepared for Air execution; no model, inference, builds or remote access."""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from observer.chain_reader import chain_detail, moments_index, is_chain_run, RUN


class ChainReaderTests(unittest.TestCase):
    def make_run(self, root):
        folder=root/'planner/runs'/RUN;folder.mkdir(parents=True)
        (folder/'PLAN.md').write_text('Fixed meta decks; three-link diagnosis.\n')
        return folder

    def save(self, folder, name, data):
        path=folder/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(data))

    def test_pending_chain_does_not_invent_measurements_or_old_replays(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);folder=self.make_run(root)
            self.assertTrue(is_chain_run(folder))
            data=chain_detail(root,folder)
            self.assertEqual(len(data['chain']['links']),3)
            self.assertTrue(all(v['status']=='not_measured' and v['metrics']==[] for v in data['chain']['links']))
            self.assertEqual(moments_index(root)['moments'],[])
            self.assertFalse(data['run']['deck_search'])
            self.assertFalse(data['chain']['new_training_claimed'])

    def test_fresh_worker_observation_and_bounded_job_are_distinct_from_training(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);folder=self.make_run(root);now=datetime.now(timezone.utc).timestamp()
            self.save(folder,'status.json',{'stage':'running','job_id':'002-original-target-trace','child_pid':123,'deadline_epoch':now+900,'updated_epoch':now})
            self.save(folder,'remote-observation.json',{'observed_epoch':now,'supervisor_alive':True,'owned_child_alive':True,'ac_power':True})
            self.save(folder,'progress.json',{'continuation_pairs':200,'planned_continuation_pairs':5120,'completed_contrasts':1,'planned_contrasts':40})
            data=chain_detail(root,folder)
            self.assertEqual(data['run']['status'],'running')
            self.assertTrue(data['chain']['worker']['observation']['ac_power'])
            self.assertEqual(data['chain']['worker']['max_job_seconds'],1800)
            self.assertFalse(data['chain']['automatic_long_run'])
            self.assertEqual(data['training'],[])
            self.assertEqual(data['chain']['progress']['planned_continuation_pairs'],5120)

    def test_idle_queue_does_not_claim_a_job_is_running(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);folder=self.make_run(root);now=datetime.now(timezone.utc).timestamp()
            self.save(folder,'status.json',{'stage':'waiting_for_next_bounded_job','child_pid':None})
            self.save(folder,'remote-observation.json',{'observed_epoch':now,'supervisor_alive':True,'owned_child_alive':False})
            data=chain_detail(root,folder)
            self.assertEqual(data['run']['status'],'waiting')
            self.assertFalse(data['chain']['worker']['observation']['child_alive'])

    def test_stale_observation_cannot_establish_current_worker_or_power(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);folder=self.make_run(root)
            self.save(folder,'status.json',{'stage':'running'})
            self.save(folder,'remote-observation.json',{'observed_epoch':0,'supervisor_alive':True,'owned_child_alive':True,'ac_power':True})
            data=chain_detail(root,folder)
            self.assertEqual(data['run']['process']['state'],'unknown')
            self.assertIsNone(data['chain']['worker']['observation']['ac_power'])

    def test_metrics_keep_cohort_scope_and_invalid_cases_visible(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);folder=self.make_run(root)
            report={'format':'lorcana-learning-chain-report/1','links':{'exact_network_fit':{'status':'complete','summary':'Measured exact tensors.','metrics':[{'label':'Policy CE','value':1.3,'unit':'CE','scope':'pair-hash-heldout'}]}},'cases':[{'game':10,'ply':7,'cohort':'regression_control','split':'heldout','contrasts':{'student_vs_G8':{'valid':False,'reason':'unfinished','derived':{'difference':.2,'interval':[-.1,.5]}}}}]}
            self.save(folder,'analysis/chain-summary.json',report)
            data=chain_detail(root,folder)
            self.assertEqual(data['chain']['links'][1]['metrics'][0]['scope'],'pair-hash-heldout')
            contrast=next(v for v in data['chain']['cases'][0]['contrasts'] if v['label']=='student_vs_G8')
            self.assertFalse(contrast['valid'])
            self.assertFalse(data['chain']['cases'][0]['replay_available'])

    def test_new_run_is_discoverable_without_writing_a_protocol(self):
        from observer.reader import run_detail,list_runs
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);folder=self.make_run(root)
            self.assertIn('chain',run_detail(root,RUN))
            self.assertIn(RUN,[r['id'] for r in list_runs(root)['runs']])

    def test_actual_postprocessor_case_shape_keeps_teacher_and_student_contrasts_distinct(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);folder=self.make_run(root)
            report={'format':'lorcana-learning-chain-report/1','status':'incomplete_or_invalid','cases':[{
              'game':10,'ply':7,'cohort':'teacher_correction','split':'heldout',
              'baseline_label':'quest with Angela','student_label':'play Flash','teacher_label':'quest with Elinor',
              'baseline_guard':'ordinary_search','student_guard':'certified_winning_turn',
              'teacher_max_mass_change':.02,'student_raw_tie_fraction_in_teacher_max':.5,
              'contrasts':{'teacher':{'format':'lorcana-chain-paired-interval/1','estimate':.1,'interval95':[-.1,.3],'planned_pairs':128,'conclusion':'unresolved'}}}]}
            self.save(folder,'analysis/chain-summary.json',report)
            case=chain_detail(root,folder)['chain']['cases'][0]
            self.assertEqual(case['labels']['Original teacher'],'quest with Elinor')
            self.assertEqual(case['contrasts'][0]['difference'],.1)
            self.assertEqual(case['contrasts'][0]['paired_deals'],128)
            self.assertFalse(case['contrasts'][1]['valid'])
            self.assertEqual(case['student_guard'],'certified_winning_turn')


if __name__=='__main__':unittest.main()
