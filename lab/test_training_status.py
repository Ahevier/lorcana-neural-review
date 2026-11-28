"""Read-only status must distinguish stopped, restricted and current workers."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import training_status


class TrainingStatusChecks(unittest.TestCase):
    def fixture(self,path,phase='training'):
        (path/'run.json').write_text(json.dumps({'pid':91,'deadline_unix':1000}))
        (path/'status.json').write_text(json.dumps({'pid':92,'phase':phase,'worker_exit_codes':{'neural':None}}))
        (path/'neural').mkdir();(path/'neural/progress.json').write_text(json.dumps({'pid':93,'updated_at_unix':90,'status':'training'}))

    def test_current_supervisor_and_control_evaluation_layout_are_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory);self.fixture(p);(p/'neural_control').mkdir()
            stage=p/'evaluations/final-retry1';stage.mkdir(parents=True);(stage/'completion.json').write_text('{}')
            with patch('training_status.os.kill'),patch('training_status.time.time',return_value=100):d=training_status.status(p)
            self.assertEqual(d['pid'],92);self.assertTrue(d['supervisor_alive'])
            self.assertIn('neural_control',d['tracks']);self.assertTrue(d['final_evaluation_complete'])
            self.assertEqual(d['tracks']['neural']['heartbeat_age_seconds'],10)

    def test_restricted_process_probe_is_unknown_rather_than_false_or_crash(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory);self.fixture(p)
            with patch('training_status.os.kill',side_effect=PermissionError):d=training_status.status(p)
            self.assertIsNone(d['supervisor_alive']);self.assertIsNone(d['tracks']['neural']['process_alive'])

    def test_stopped_phase_overrides_a_reused_live_pid(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory);self.fixture(p,'stopped')
            with patch('training_status.os.kill'):d=training_status.status(p)
            self.assertFalse(d['supervisor_alive'])

    def test_fixed_deck_status_reports_arm_learning_and_stopped_workers(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)
            original={'phase':'stopped','pid':92,'deadline_unix':1000,'updated_at_unix':90,
                      'arms':{'r0-lr0p3-ent0p02':{'pid':93,'completed':2000,'updates':2000,
                                               'errors':0,'status':'deadline_reached'}},
                      'curves_html':str(p/'curves.html'),'evaluation':{'completed':12}}
            (p/'status.json').write_text(json.dumps(original))
            with patch('training_status.os.kill'),patch('training_status.time.time',return_value=100):
                d=training_status.status(p)
            self.assertEqual(d['experiment_type'],'fixed_deck_curriculum')
            self.assertEqual(d['tracks']['r0-lr0p3-ent0p02']['completed'],2000)
            self.assertFalse(d['tracks']['r0-lr0p3-ent0p02']['process_alive'])
            self.assertFalse(d['supervisor_alive']);self.assertFalse(d['training_feedback'])
            self.assertEqual(d['curves_html'],str(p/'curves.html'))
            self.assertEqual(json.loads((p/'status.json').read_text()),original)


if __name__=='__main__':unittest.main()
