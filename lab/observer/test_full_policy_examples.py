"""Run the draft adapter tests on the Air; no model or engine work."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("full_policy_examples_draft", Path(__file__).with_name("full_policy_examples.py"))
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)
MID = "afp28-" + "a" * 20


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


class RepairExamplePresentation(unittest.TestCase):
    def fixture(self, root):
        folder = root / "planner/runs" / M.RUN
        source = {"run": M.RUN, "game": 12, "ply": 7, "model_sha256": "candidate"}
        c = {"available": True, "interpretation": "Unguarded 64-simulation choices",
             "baseline": {"checkpoint": "G8 without guard", "action": "end turn"},
             "candidate": {"checkpoint": "V6 update without guard", "action": "quest"}}
        clip = {"format": "lorcana-concept-replay/1", "id": MID, "source": source,
                "replay_scope": "recorded_decision_window", "frames": [{"player": 0,
                    "hand": [{"name": "Own card", "player": 0}, {"name": "Hidden opponent", "player": 1}],
                    "unseen_pool": ["Secret card"]}], "comparisons": [c, {**c, "interpretation": "Guarded deployed choices"}],
                "facts": ["The guard was already correct"], "limitations": [], "comparison": c}
        index = {"format": "lorcana-full-policy-learning-examples/1", "run": M.RUN, "complete": True,
                 "selected_step": 64, "candidate_bin_sha256": "candidate", "examples": [{"id": MID,
                    "replay": "observer/replays/" + MID + ".json", "source": source, "comparison": c}]}
        save(folder / "analysis/selected-candidate.json", {"format": "lorcana-argon-full-policy-game-selection/1", "status": "selected", "valid": True,
             "selected_step": 64, "candidate": {"bin_sha256": "candidate"}})
        save(folder / "observer/learning-examples.json", index)
        save(folder / "observer/replays" / (MID + ".json"), clip)
        return folder, index, clip

    def test_empty_sources_never_substitute_old_examples(self):
        with tempfile.TemporaryDirectory() as tmp:
            index = M.moments_index(Path(tmp))
            self.assertEqual(index["moments"], [])
            self.assertEqual(index["status"], "awaiting_examples")

    def test_distinct_guarded_and_unguarded_comparisons_survive_without_hidden_hand(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.fixture(root)
            detail = M.moment_detail(root, MID)
            self.assertEqual(len(detail["comparisons"]), 2)
            self.assertEqual(detail["replay_scope"], "recorded_decision_window")
            self.assertEqual([c["name"] for c in detail["frames"][0]["hand"]], ["Own card"])
            self.assertNotIn("Secret card", str(detail))
            self.assertFalse(detail["gameplay_strength_claim"])

    def test_changed_candidate_and_traversing_paths_are_not_current_examples(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder, index, _ = self.fixture(root)
            index["candidate_bin_sha256"] = "other"
            save(folder / "observer/learning-examples.json", index)
            self.assertEqual(M.moments_index(root)["moments"], [])
            index["candidate_bin_sha256"] = "candidate"
            index["examples"][0]["replay"] = "../../bad.json"
            save(folder / "observer/learning-examples.json", index)
            self.assertEqual(M.moments_index(root)["moments"], [])


if __name__ == "__main__":
    unittest.main()
