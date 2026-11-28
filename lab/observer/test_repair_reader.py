from pathlib import Path
import importlib.util
import json
import tempfile
import unittest

from observer.repair_reader import valid_advantage, concepts_index, concept_detail, apply_repair


def valid_rollout():
    return {"kind": "paired_continuations", "valid": True, "paired": True, "paired_deals": 32,
            "games_each": 32, "difference": .7, "interval95": [.1, 1.0],
            "method": "hoeffding_paired_familywise", "alpha_per_comparison": .05 / 6,
            "max_branches": 6, "familywise_alpha": .05, "continuation_checkpoint_sha": "c" * 64}


class RepairEvidenceTests(unittest.TestCase):
    def test_only_supported_advantages_receive_positive_label(self):
        self.assertTrue(valid_advantage(valid_rollout()))
        for change in ({"interval95": [-.1, .8]}, {"valid": False}, {"paired": False},
                       {"method": "normal"}, {"alpha_per_comparison": .05}, {"paired_deals": 4},
                       {"continuation_checkpoint_sha": ""}):
            with self.subTest(change=change):
                self.assertFalse(valid_advantage({**valid_rollout(), **change}))

    def test_different_choice_search_value_and_missing_proof_do_not_establish_improvement(self):
        self.assertFalse(valid_advantage({"changed": True, "candidate_value": .9, "baseline_value": .2}))
        self.assertFalse(valid_advantage({"kind": "terminal_proof", "valid": True,
                                         "candidate_certified_win": True, "same_position": True,
                                         "baseline_certified_no_win_this_turn": True, "proof_hash": "h"}))
        self.assertTrue(valid_advantage({"kind": "terminal_proof", "valid": True,
                                        "candidate_certified_win": True, "same_position": True,
                                        "baseline_certified_no_win": True, "baseline_proof_universal": True,
                                        "proof_hash": "h"}))

    def test_report_and_api_use_same_standard(self):
        path = Path(__file__).resolve().parents[1] / "planner/runs/meta-learning-repair-20261127/reporting/report.py"
        spec = importlib.util.spec_from_file_location("repair_report_test", path)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        for row in (valid_rollout(), {**valid_rollout(), "interval95": [-.1, .8]}, {}, {"changed": True}):
            self.assertEqual(valid_advantage(row), module.validated_advantage(row))

    def test_report_accepts_initial_null_evaluation(self):
        path = Path(__file__).resolve().parents[1] / "planner/runs/meta-learning-repair-20261127/reporting/report.py"
        spec = importlib.util.spec_from_file_location("repair_report_null_test", path)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as td:
            run = Path(td)
            (run / "protocol.json").write_text("{}")
            for arm in ("control", "clean_multi"):
                folder = run / "arms" / arm; folder.mkdir(parents=True)
                (folder / "status.json").write_text(json.dumps({"stage": "selfplay", "evaluation": None}))
            self.assertFalse(module.publish(run))
            report = json.loads((run / "report.json").read_text())
            self.assertEqual([a["score"] for a in report["arms"]], [{}, {}])
            self.assertIn("Pending", (run / "REPORT.md").read_text())
        self.assertEqual(module.score_interval(None), [None, None])

    def test_live_progress_ignores_partial_and_unverified_records(self):
        path = Path(__file__).resolve().parents[1] / "planner/runs/meta-learning-repair-20261127/reporting/report.py"
        spec = importlib.util.spec_from_file_location("repair_report_progress_test", path)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            (folder / "games-00.jsonl").write_text('{"status":"completed","verified":true}\n'
                '{"status":"completed","verified":false}\n'
                '{"status":"completed","verified":true}')
            value = module.count_finished_records(folder, "games-*.jsonl")
            self.assertEqual(value["games_completed"], 1)
            self.assertEqual(value["recorded_errors"], 1)
            self.assertEqual(value["partial_lines_ignored"], 1)
            limited = module.count_finished_records(folder, "games-*.jsonl", 1)
            self.assertEqual(limited["games_completed"], 1)
            self.assertEqual(limited["lines_inspected"], 1)

    def test_replays_are_current_and_redact_other_players_hand(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); run = root / "planner/runs/meta-learning-repair-20261127"; replay = run / "observer/replays"
            replay.mkdir(parents=True)
            mid = "mr27-" + "1" * 20
            source = {"run": run.name, "player": 0}
            row = {"id": mid, "replay": "observer/replays/" + mid + ".json", "source": source,
                   "title": "Use a card ability", "comparison": {"available": True, "changed": True},
                   "advantage": valid_rollout()}
            raw = {"format": "lorcana-concept-replay/1", **row, "frames": [{"player": 0,
                   "hand": [{"name": "Own card", "player": 0}, {"name": "Hidden opponent card", "player": 1}]}], "actions": []}
            (replay / (mid + ".json")).write_text(json.dumps(raw))
            (run / "observer/concepts.json").write_text(json.dumps({"format": "lorcana-concept-examples/1", "examples": [row]}))
            self.assertEqual(concepts_index(root)["moments"][0]["status"], "validated")
            detail = concept_detail(root, mid)
            self.assertEqual([c["name"] for c in detail["frames"][0]["hand"]], ["Own card"])
            (replay / (mid + ".json")).unlink()
            self.assertEqual(concepts_index(root)["moments"], [])

    def test_completed_arms_do_not_hide_pending_gameplay_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); run = root / "planner/runs/meta-learning-repair-20261127"; run.mkdir(parents=True)
            for arm in ("control", "clean_multi"):
                folder = run / "arms" / arm; folder.mkdir(parents=True)
                (folder / "status.json").write_text(json.dumps({"stage": "complete"}))
            (run / "status.json").write_text(json.dumps({"stage": "evidence_pending"}))
            snapshot = {"available": True, "verified_at": "now", "processes": []}
            result = apply_repair(root, run, {"run": {"progress": {}}}, snapshot)
            self.assertEqual(result["run"]["status"], "evidence_pending")
            self.assertFalse(result["run"]["deck_search"])
            self.assertEqual(result["repair"]["examples"], [])

    def test_registered_repair_protocol_is_readable_as_fixed_learning(self):
        from observer.reader import run_detail, list_runs
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); run = root / "planner/runs/meta-learning-repair-20261127"; run.mkdir(parents=True)
            (run / "protocol.json").write_text(json.dumps({"format": "lorcana-fixed-meta-repair-protocol/1",
                "name": "Fixed meta decks", "settings": {}, "deck_mutations": False}))
            data = run_detail(root, run.name)
            self.assertIn("repair", data)
            self.assertFalse(data["run"]["deck_search"])
            self.assertIn(run.name, [r["id"] for r in list_runs(root)["runs"]])

    def test_deadline_comes_from_actual_master_launch(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); run = root / "planner/runs/meta-learning-repair-20261127"; run.mkdir(parents=True)
            (run / "protocol.json").write_text(json.dumps({"deadline": None}))
            (run / "status.json").write_text(json.dumps({"stage": "running", "deadline_epoch": 1795776000}))
            snapshot = {"available": True, "verified_at": "now", "processes": []}
            result = apply_repair(root, run, {"run": {"progress": {}}}, snapshot)
            self.assertEqual(result["repair"]["deadline"], "2026-11-27T10:40:00+00:00")

    def test_followup_is_visible_only_when_started_and_keeps_its_separate_label(self):
        path = Path(__file__).resolve().parents[1] / "planner/runs/meta-learning-repair-20261127/reporting/report.py"
        spec = importlib.util.spec_from_file_location("repair_report_followup_test", path)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); run = root / "planner/runs/meta-learning-repair-20261127"; (run / "followup").mkdir(parents=True)
            snapshot = {"available": True, "verified_at": "now", "processes": []}
            (run / "followup/protocol.json").write_text(json.dumps({"status": "planned"}))
            self.assertEqual(module.active_arms(run), ("control", "clean_multi"))
            data = apply_repair(root, run, {"run": {"progress": {}}}, snapshot)
            self.assertEqual(len(data["repair"]["arms"]), 2)
            self.assertIsNone(data["repair"]["followup"])
            folder = run / "arms/policy_head"; folder.mkdir(parents=True)
            (folder / "status.json").write_text(json.dumps({"stage": "fitting"}))
            self.assertEqual(module.active_arms(run), ("control", "clean_multi", "policy_head"))
            data = apply_repair(root, run, {"run": {"progress": {}}}, snapshot)
            self.assertEqual(data["repair"]["arms"][-1]["evidence_phase"], "conditional_followup")
            self.assertEqual(data["repair"]["arms"][-1]["name"], "Policy repair: retain G8 value/opening")

    def test_opening_diagnostic_is_separate_and_can_be_live_after_arm_completion(self):
        from datetime import datetime, timezone
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); run = root / "planner/runs/meta-learning-repair-20261127"
            diag = run / "diagnostics/frozen-opening"; diag.mkdir(parents=True)
            (run / "status.json").write_text(json.dumps({"stage": "evidence_pending"}))
            (diag / "status.json").write_text(json.dumps({"stage": "running", "current_arm": "clean_multi"}))
            (diag / "remote-observation.json").write_text(json.dumps({"observed_epoch": datetime.now(timezone.utc).timestamp(), "owned_child_alive": True}))
            (diag / "live-progress.json").write_text(json.dumps({"games_completed": 1000, "games_planned": 4032}))
            snapshot = {"available": True, "verified_at": "now", "processes": []}
            result = apply_repair(root, run, {"run": {"progress": {}}}, snapshot)
            self.assertEqual(result["run"]["status"], "running")
            self.assertEqual(result["run"]["process"]["state"], "running")
            self.assertEqual(result["repair"]["frozen_opening"]["progress"]["games_completed"], 1000)
            self.assertEqual([a["id"] for a in result["repair"]["arms"]], ["control", "clean_multi"])

    def test_record_counter_source_is_captured_once_not_reread_on_each_poll(self):
        path = Path(__file__).resolve().parents[1] / "planner/runs/meta-learning-repair-20261127/reporting/report.py"
        spec = importlib.util.spec_from_file_location("repair_report_counter_cache_test", path)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        self.assertTrue(module.COUNT_RECORDS_SOURCE.startswith("def count_finished_records("))
        self.assertNotIn("inspect.getsource", __import__('inspect').getsource(module.pull_air))

    def test_teacher_followup_does_not_reopen_the_closed_training_experiment(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); run = root / 'planner/runs/meta-learning-repair-20261127'; run.mkdir(parents=True)
            (run / 'CLOSEOUT.json').write_text(json.dumps({'stage':'complete_no_promotion'}))
            teacher = root / 'planner/runs/meta-teacher-check-20261127'; teacher.mkdir()
            (teacher / 'PLAN.json').write_text(json.dumps({'format':'lorcana-meta-teacher-quality-check/1','training':False,'games_each':576}))
            (teacher / 'status.json').write_text(json.dumps({'stage':'running','current_condition':'deep_single'}))
            (teacher / 'progress.json').write_text(json.dumps({'games_completed':100,'games_planned':576}))
            snapshot={'available':True,'verified_at':'now','processes':[]}
            data=apply_repair(root,run,{'run':{'progress':{}}},snapshot)
            self.assertEqual(data['run']['status'],'completed')
            self.assertEqual(data['repair']['teacher_quality']['status']['stage'],'running')
            self.assertEqual(data['repair']['teacher_quality']['progress']['games_completed'],100)
            self.assertFalse(data['repair']['teacher_quality']['training'])

    def test_margin_repair_is_separate_and_does_not_invent_a_guard_confirmation(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);run=root/'planner/runs/meta-learning-repair-20261127';run.mkdir(parents=True)
            (run/'CLOSEOUT.json').write_text(json.dumps({'stage':'complete_no_promotion'}))
            margin=root/'planner/runs/meta-margin-repair-20261127';margin.mkdir()
            (margin/'PLAN.json').write_text(json.dumps({'format':'lorcana-fixed-meta-margin-repair/1','passes':8,'new_selfplay_games':0}))
            (margin/'status.json').write_text(json.dumps({'stage':'promotion_gate','fits':[{'lr':.0003,'rank':{'start':{'expected_accuracy':.7},'end':{'expected_accuracy':.75}}}]}))
            (margin/'progress.json').write_text(json.dumps({'games_completed':200,'games_planned':4032}))
            (margin/'deployment-condition.json').write_text(json.dumps({'trigger':'primary gate passes'}))
            snap={'available':True,'verified_at':'now','processes':[]}
            result=apply_repair(root,run,{'run':{'progress':{}}},snap)
            self.assertEqual(result['run']['status'],'completed')
            self.assertEqual(result['repair']['margin_repair']['progress']['games_completed'],200)
            self.assertEqual(result['repair']['margin_repair']['deployment_summary'],{})
            self.assertEqual(result['repair']['margin_repair']['new_selfplay_games'],0)

    def test_actor_critic_followup_preserves_old_closeout_and_reads_reserved_fit_metrics(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);run=root/'planner/runs/meta-learning-repair-20261127';run.mkdir(parents=True)
            (run/'CLOSEOUT.json').write_text(json.dumps({'stage':'complete_no_promotion'}))
            actor=root/'planner/runs/meta-actor-critic-20261127';actor.mkdir()
            (actor/'PLAN.json').write_text(json.dumps({'format':'lorcana-fixed-meta-actor-critic/1','passes':8,'winning_turn_guard':True}))
            (actor/'status.json').write_text(json.dumps({'stage':'promotion_gate','fits':[{'lr':.0003,'validation':{'start':{'policy_loss':1.2},'end':{'policy_loss':1.19}}}]}))
            (actor/'progress.json').write_text(json.dumps({'games_completed':100,'games_planned':4032}))
            snap={'available':True,'verified_at':'now','processes':[]}
            result=apply_repair(root,run,{'run':{'progress':{}}},snap)
            self.assertEqual(result['run']['status'],'completed')
            self.assertEqual(result['repair']['actor_critic']['status']['fits'][0]['validation']['end']['policy_loss'],1.19)
            self.assertEqual(result['repair']['actor_critic']['result'],{})
            self.assertEqual(result['repair']['actor_critic']['new_selfplay_games'],0)

    def test_verified_live_count_takes_priority_over_an_older_log_milestone(self):
        path = Path(__file__).resolve().parents[1] / "planner/runs/meta-learning-repair-20261127/reporting/report.py"
        spec = importlib.util.spec_from_file_location("repair_report_count_priority_test", path)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as td:
            run = Path(td); arm = run / "arms/control"; (arm / "gen-001").mkdir(parents=True)
            (arm / "status.json").write_text(json.dumps({"stage": "selfplay", "selfplay_completed": 0}))
            (arm / "live-progress.json").write_text(json.dumps({"stage": "selfplay", "games_completed": 420, "games_planned": 768}))
            (arm / "gen-001/selfplay.log").write_text('380/768 games [4000 games/hour]\n')
            self.assertEqual(module.arm_data(run, "control")["progress"]["games_completed"], 420)


if __name__ == "__main__":
    unittest.main()
