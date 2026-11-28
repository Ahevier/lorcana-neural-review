"""Source-only synthetic tests prepared for execution on the Air.

No models, game corpora, inference, subprocesses or network access are required.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from observer.argon_reader import RUN, argon_detail, is_argon_run, run_report


class ArgonReaderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.folder = self.root / "planner/runs" / RUN
        self.folder.mkdir(parents=True)
        (self.folder / "PLAN.md").write_text("Fix encoding and lessons; keep G8 accepted.\n")
        (self.folder / "SELECTION.md").write_text("Development selection precedes fresh gates.\n")

    def save(self, relative, value):
        path = self.folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def status(self, **changes):
        value = {"stage": "world_verification", "observed_epoch": datetime.now(timezone.utc).timestamp(),
                 "supervisor_alive": True, "owned_child_alive": True,
                 "policy_updates": 0, "deck_mutations": False, "deck_search": False}
        value.update(changes)
        self.save("status.json", value)

    def test_pending_repair_is_visible_without_claiming_training_or_a_live_worker(self):
        self.assertTrue(is_argon_run(self.folder))
        data = argon_detail(self.root, self.folder)
        self.assertIn("argon", data)
        self.assertEqual(data["run"]["id"], RUN)
        self.assertNotEqual(data["run"]["process"]["state"], "running")
        self.assertFalse(data["run"]["deck_search"])
        self.assertEqual(data["training"], [])
        self.assertEqual(data["champions"], [])

    def test_fresh_owned_air_child_establishes_running_but_not_learning(self):
        self.status()
        data = argon_detail(self.root, self.folder)
        self.assertEqual(data["run"]["process"]["state"], "running")
        self.assertEqual(data["run"]["status"], "running")
        self.assertEqual(data["training"], [])
        self.assertEqual(data["champions"], [])

    def test_stale_worker_record_is_not_current_process_evidence(self):
        self.status(observed_epoch=0)
        data = argon_detail(self.root, self.folder)
        self.assertEqual(data["run"]["process"]["state"], "unknown")

    def test_idle_supervisor_is_not_reported_as_active_work(self):
        self.status(stage="waiting_for_next_bounded_job", owned_child_alive=False)
        data = argon_detail(self.root, self.folder)
        self.assertNotEqual(data["run"]["process"]["state"], "running")
        self.assertNotEqual(data["run"]["status"], "running")

    def test_step_zero_migration_never_creates_a_trained_candidate(self):
        self.save("outputs/fit-001/result.json", {"format": "lorcana-semantic-actor-fit/3", "complete": True,
                  "optimizer_steps": 0, "training_started": False, "snapshots": [],
                  "admissible_snapshots": [], "promotion": False})
        data = argon_detail(self.root, self.folder)
        self.assertFalse(data["run"]["deck_search"])
        self.assertEqual(data["argon"]["fit"]["optimizer_steps"], 0)
        self.assertFalse(data["argon"]["fit"]["training_started"])
        self.assertEqual(data["training"], [])
        self.assertEqual(data["champions"], [])

    def test_partial_world_shard_remains_partial_evidence(self):
        self.save("data/prepared/summary.json", {"complete": True, "valid": True,
                  "games": 288, "records": 30393, "candidates": 1024})
        self.save("data/verification-00/summary.json", {"complete": False, "valid": True,
                  "positions": 40, "expected_positions": 128, "reliable": 3,
                  "remaining": 88, "errors": 0, "budget_exhausted": True})
        verification = argon_detail(self.root, self.folder)["argon"]["verification"]
        self.assertEqual(verification["positions"], 40)
        self.assertEqual(verification["reliable"], 3)
        self.assertEqual(verification["planned_positions"], 1024)
        self.assertEqual(verification["completed_shards"], 0)
        self.assertFalse(verification["final_assembled"])

    def test_gate_and_independent_confirmation_remain_separate(self):
        self.save("analysis/gate-score.json", {"valid": True, "games": 4032, "deal_clusters": 1008,
                  "score": .54, "one_sided95_lower": .51, "passed": True,
                  "errors": 0, "unfinished": 0, "missing": 0, "replay_failures": 0})
        data = argon_detail(self.root, self.folder)["argon"]
        self.assertEqual([g["id"] for g in data["gates"]], ["gate", "confirmation"])
        self.assertFalse(data["strength_confirmed"])
        self.save("analysis/confirmation-score.json", {"valid": True, "games": 4032, "deal_clusters": 1008,
                  "score": .53, "one_sided95_lower": .505, "passed": True,
                  "errors": 0, "unfinished": 0, "missing": 0, "replay_failures": 0})
        data = argon_detail(self.root, self.folder)["argon"]
        self.assertTrue(data["strength_confirmed"])
        self.assertEqual(data["accepted_checkpoint"], "G8")
        self.assertFalse(data["automatic_adoption"])
        self.assertFalse(data["deck_mutations"])
        self.assertFalse(data["deck_search"])

    def test_passed_flag_cannot_confirm_invalid_or_incomplete_game_evidence(self):
        valid = {"valid": True, "games": 4032, "deal_clusters": 1008,
                 "score": .54, "one_sided95_lower": .51, "passed": True,
                 "errors": 0, "unfinished": 0, "missing": 0, "replay_failures": 0}
        self.save("analysis/gate-score.json", valid)
        for defect in ({"valid": False}, {"games": 4031}, {"deal_clusters": 1007},
                       {"score": .519}, {"one_sided95_lower": .5}, {"errors": 1},
                       {"unfinished": 1}, {"missing": 1}, {"replay_failures": 1}):
            with self.subTest(defect=defect):
                self.save("analysis/confirmation-score.json", dict(valid, **defect))
                data = argon_detail(self.root, self.folder)["argon"]
                self.assertFalse(data["strength_confirmed"])
                self.assertEqual(data["accepted_checkpoint"], "G8")
                self.assertFalse(data["automatic_adoption"])

    def test_planned_gate_floor_is_distinct_from_actual_sample_and_verified_labels(self):
        self.save("data/prepared/run.json", {"sample": {"counts": {
                  "Amber/Amethyst/searched_disagreement/training": 18,
                  "Amber/Amethyst/searched_disagreement/validation": 7}}})
        self.save("data/verification-00/summary.json", {"complete": True, "valid": True,
                  "positions": 128, "expected_positions": 128, "reliable": 5,
                  "verdict_counts": {"Amber/Amethyst/searched_disagreement/reliable_forward": 3,
                                     "Amber/Amethyst/searched_disagreement/reliable_reverse": 2}})
        self.save("outputs/prepare/result.json", {"plans": [{
                  "sample_seed": "argon-repair:gate-001",
                  "pair_player_game_appearances": {"Amber/Amethyst": 336}}]})
        rows = argon_detail(self.root, self.folder)["argon"]["pair_coverage"]
        self.assertEqual(len(rows), 12)
        self.assertNotIn("Amber/Sapphire", [r["pair"] for r in rows])
        self.assertNotIn("Amethyst/Emerald", [r["pair"] for r in rows])
        self.assertNotIn("Ruby/Steel", [r["pair"] for r in rows])
        row = next(r for r in rows if r["pair"] == "Amber/Amethyst")
        self.assertEqual(row["training_positions"], 18)
        self.assertEqual(row["development_positions"], 7)
        self.assertEqual(row["verified_preferences"], 5)
        self.assertEqual(row["reverse_preferences"], 2)
        self.assertEqual(row["gate_planned_appearances"], 336)

    def test_data_preparation_cannot_supply_a_gameplay_strength_curve(self):
        self.save("data/prepared/summary.json", {"complete": True, "valid": True,
                  "games": 288, "records": 30393, "candidates": 1024,
                  "counts": {"proof": 588, "hidden_invariance_checks": 477}, "errors": 0})
        data = argon_detail(self.root, self.folder)
        self.assertEqual(data["curves"], [])
        self.assertEqual(data["training"], [])
        self.assertEqual(data["champions"], [])

    def test_partial_gate_shards_show_games_without_inventing_a_score(self):
        self.status(new_gameplay_games=0, gate_shards_planned=12,
                    gate_shards=[{"shard": i, "completed_games": 336 if i < 3 else 266 if i == 3 else 0,
                                  "planned_games": 336, "complete": i < 3} for i in range(12)])
        data = argon_detail(self.root, self.folder)["argon"]
        gate, confirmation = data["gates"]
        self.assertEqual(gate["progress"]["games_recorded"], 1274)
        self.assertEqual(gate["progress"]["games_planned"], 4032)
        self.assertEqual(gate["progress"]["shards_completed"], 3)
        self.assertTrue(gate["progress"]["final_score_pending"])
        self.assertNotIn("score", gate)
        self.assertNotIn("passed", gate)
        self.assertFalse(confirmation["progress"]["available"])
        self.assertFalse(data["strength_confirmed"])

    def test_duplicate_or_invalid_partial_shards_cannot_inflate_progress(self):
        self.status(gate_shards=[{"shard": 0, "completed_games": 336, "planned_games": 336, "complete": True},
                                {"shard": 0, "completed_games": 336, "planned_games": 336, "complete": True},
                                {"shard": 1, "completed_games": 337, "planned_games": 336, "complete": True}])
        gate = argon_detail(self.root, self.folder)["argon"]["gates"][0]
        self.assertEqual(gate["progress"]["games_recorded"], 336)
        self.assertEqual(gate["progress"]["shards_completed"], 1)

    def test_canonical_gate_manifest_supplies_planned_pair_appearances(self):
        self.save("outputs/prepare/result.json", {"plans": [{"sample_seed": "argon-repair:gate-001",
                  "pair_player_game_appearances": {"Amber/Amethyst": 1}}]})
        self.save("tasks/gate/manifest.json", {"pair_player_game_appearances": {"Amber/Amethyst": 336}})
        rows = argon_detail(self.root, self.folder)["argon"]["pair_coverage"]
        self.assertEqual(next(r for r in rows if r["pair"] == "Amber/Amethyst")["gate_planned_appearances"], 336)

    def test_symlinked_plan_does_not_make_a_run_discoverable(self):
        outside = self.root / "outside-plan.md"
        outside.write_text("Outside the run\n")
        (self.folder / "PLAN.md").unlink()
        (self.folder / "PLAN.md").symlink_to(outside)
        self.assertFalse(is_argon_run(self.folder))

    def test_symlinked_telemetry_is_not_followed(self):
        outside = self.root / "outside-status.json"
        outside.write_text(json.dumps({"stage": "world_verification",
                           "observed_epoch": datetime.now(timezone.utc).timestamp(),
                           "supervisor_alive": True, "owned_child_alive": True,
                           "message": "PRIVATE_OUTSIDE_MARKER"}))
        (self.folder / "status.json").symlink_to(outside)
        data = argon_detail(self.root, self.folder)
        self.assertNotEqual(data["run"]["process"]["state"], "running")
        self.assertNotIn("PRIVATE_OUTSIDE_MARKER", json.dumps(data))

    def test_report_rejects_a_symlinked_run_directory(self):
        original = self.folder.with_name("saved-original")
        self.folder.rename(original)
        self.folder.symlink_to(original, target_is_directory=True)
        with self.assertRaises(ValueError):
            run_report(self.root)


if __name__ == "__main__":
    unittest.main()
