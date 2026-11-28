import json
from pathlib import Path
import tempfile
import unittest

from observer.learning_story import learning_story, TRAINING_RUN, DISCOVERY_RUN


class LearningStoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.prior = self.root / "planner/runs" / TRAINING_RUN
        self.discovery = self.root / "planner/runs" / DISCOVERY_RUN
        self.prior.mkdir(parents=True)
        self.discovery.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, folder, name, value):
        p = folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value))

    def test_missing_evidence_never_invents_learning_or_practice_counts(self):
        result = learning_story(self.root)
        self.assertEqual(result["training_curves"], [])
        self.assertEqual(result["transfers"], [])
        self.assertEqual(result["examples"], [])
        self.assertEqual(result["combo_walkthrough"], None)
        self.assertIn("not available", result["headline"]["summary"])
        self.assertNotIn("Air improved", result["headline"]["summary"])
        self.assertTrue(all(x["practice_per_generation"] is None for x in result["pair_coverage"]))
        self.assertTrue(all(x["benefit_established"] is False for x in result["skills"]))

    def test_training_curves_keep_incumbent_and_a005_separate_and_exclude_final(self):
        common = {"valid": True, "score": .6, "lower": .55, "upper": .65, "games": 2000}
        self.write(self.prior, "pro/status.json", {"evaluations": [
            {**common, "name": "gate-g004-vs-A005"},
            {**common, "name": "gate-g004-vs-best"},
            {**common, "name": "final-vs-A005", "reporting_only": True}],
            "promotions": [{"generation": 4}]})
        result = learning_story(self.root)
        curves = result["training_curves"]
        self.assertEqual([x["series"] for x in curves], ["vs_a005", "vs_incumbent"])
        self.assertEqual([x["selection_used"] for x in curves], [False, True])
        self.assertEqual({x["phase"] for x in curves}, {"training_gate"})
        self.assertEqual(curves[1]["accepted"], True)

    def test_controls_remain_posthoc_reporting_only_and_invalid_controls_excluded(self):
        row = {"games": 100, "candidate_score": .50, "control_score": .45,
               "delta": .05, "interval": [.01, .09]}
        for lane, valid in (("pro", True), ("air", False)):
            self.write(self.discovery, "control/" + lane + "/results.json", {
                "format": "fixed-opponent-transfer-control/1", "lane": lane,
                "validity": {"valid": valid}, "overall": row,
                "by_ink_pair": {"Amber/Sapphire": row}})
        result = learning_story(self.root)
        self.assertEqual(len(result["transfers"]), 2)
        self.assertEqual({r["lane"] for r in result["transfers"]}, {"pro"})
        self.assertTrue(all(x["post_hoc"] and not x["selection_used"] for x in result["transfers"]))
        self.assertEqual({x["phase"] for x in result["transfers"]}, {"reporting_only"})

    def example(self, source_run=TRAINING_RUN, verified=True):
        mid = "mt26-" + "a" * 20
        b = "move Tinker Bell - Curious Fairy to Merlin's Shop and Smithy - Magical Market"
        a = "play Tinker Bell - Giant Fairy (Cast { exerted: false })"
        s = {"run": source_run, "replay_verified": verified, "played_checkpoint": "Pro learner before generation 14"}
        comparison = {"available": True, "baseline": {"action": b, "checkpoint": "A005"},
                      "candidate": {"action": a, "checkpoint": "Pro generation 14"},
                      "repeat": {"baseline": {"action": b, "seed": 123}, "candidate": {"action": a, "seed": 123}}}
        self.write(self.discovery, "report.json", {"learning_evidence": {"examples": [{
            "id": mid, "title": "Shift mastery", "source": s, "comparison": comparison}]}})
        self.write(self.prior, "observer/replays/" + mid + ".json", {
            "format": "lorcana-concept-replay/1", "id": mid, "source": s})
        return mid

    def test_example_describes_compared_normal_cast_not_nearby_shift_event(self):
        self.example()
        result = learning_story(self.root)
        example = result["examples"][0]
        self.assertIn("normal play", example["summary"])
        self.assertNotIn("Shift mastery", example["title"])
        self.assertFalse(example["benefit_established"])
        self.assertTrue(example["repeat_stable"])
        self.assertEqual(example["source"]["played_checkpoint"], "Pro learner before generation 14")
        self.assertEqual(example["after"]["checkpoint"], "Pro generation 14")

    def test_other_run_and_unverified_replay_never_become_learning_examples(self):
        self.example(source_run="unrelated-run")
        self.assertEqual(learning_story(self.root)["examples"], [])
        self.example(verified=False)
        self.assertEqual(learning_story(self.root)["examples"], [])

    def test_symlink_run_cannot_read_outside_evidence(self):
        self.prior.rmdir()
        outside = self.root / "outside"
        outside.mkdir()
        self.prior.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            learning_story(self.root)

    def test_combo_requires_recorded_setup_and_target_removal(self):
        mid = "mt26-7615e9c7575698f1d2be"
        luisa = {"name": "Luisa Madrigal - Pushing Through", "entity": 0,
                 "damage": 1, "strength": 0, "willpower": 3}
        duchess = {"name": "Duchess - Cosmopolitan Cat", "entity": 4,
                   "damage": 0, "strength": 1, "willpower": 2}
        frames = [{"board": []} for _ in range(40)]
        for i in (35, 36, 37, 38):
            frames[i]["board"] = [dict(luisa, damage=2 if i == 38 else 1), dict(duchess)]
        frames[36]["board"].append({"name": "Berlioz - Tiny Rascal"})
        frames[39]["board"] = [dict(duchess)]
        replay = {"id": mid, "source": {"run": TRAINING_RUN, "replay_verified": True}, "frames": frames}
        name = "observer/replays/" + mid + ".json"
        self.write(self.prior, name, replay)
        combo = learning_story(self.root)["combo_walkthrough"]
        self.assertEqual(combo["arithmetic"]["without_setup"], 2)
        self.assertEqual(combo["arithmetic"]["total"], 3)
        self.assertIsNone(combo["newly_learned"])
        self.assertFalse(combo["new_learning_established"])
        frames[39]["board"].append(dict(luisa, damage=2))
        self.write(self.prior, name, replay)
        self.assertIsNone(learning_story(self.root)["combo_walkthrough"])

    def test_historical_mulligan_benefit_is_not_current_training_improvement(self):
        folder = self.root / "planner/runs/mulligan-test-20261121"
        self.write(folder, "results.json", {"valid": True,
                   "validity": {"games": 8000, "errors": 0, "unfinished": 0, "replay_failed": 0},
                   "point": {"score": .54975}, "interval95": {"score": [.53987, .55975]}})
        (folder / "results.md").write_text("A2 value mulligan versus identical A2 keeping, on random decks")
        result = learning_story(self.root)
        row = next(x for x in result["skills"] if x["id"] == "mulligans")
        self.assertEqual(row["status"], "previously_measured")
        self.assertTrue(row["historical_benefit_established"])
        self.assertFalse(row["new_training_improvement_established"])
        self.assertEqual(row["evidence_source"]["source_run"], "mulligan-test-20261121")

    def test_capability_requires_actual_verified_action(self):
        mid = "mt26-923cb8af273777d88e5f"
        name = "observer/replays/" + mid + ".json"
        raw = {"id": mid, "source": {"run": TRAINING_RUN, "replay_verified": True},
               "actions": [{"kind": "play", "label": "play Develop Your Brain (Cast { exerted: false })", "ply": 3}]}
        self.write(self.prior, name, raw)
        row = next(x for x in learning_story(self.root)["skills"] if x["id"] == "actions")
        self.assertTrue(row["can_execute_demonstrated"])
        self.assertFalse(row["new_training_improvement_established"])
        raw["actions"] = []
        self.write(self.prior, name, raw)
        self.assertNotIn("actions", learning_story(self.root)["capability_examples"])


if __name__ == "__main__":
    unittest.main()
