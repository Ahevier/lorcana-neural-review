import json
from pathlib import Path
import tempfile
import unittest

from observer.discovery_examples import RUN, moments_index, moment_detail, morning_report, matchups


class DiscoveryExamplesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.run = self.root / "planner/runs" / RUN
        (self.run / "observer/replays").mkdir(parents=True)
        self.mid = "dt26-" + "a" * 20

    def tearDown(self):
        self.tmp.cleanup()

    def publish(self, source_run=RUN):
        raw = {"format": "lorcana-concept-replay/1", "id": self.mid, "title": "Actual sequence",
               "source": {"run": source_run, "lane": "pro", "played_checkpoint": "Pro accepted g10"},
               "frames": [{"player": 0, "hand": [{"name": "Visible", "player": 0}, {"name": "PRIVATE", "player": 1}],
                           "players": [{"player": 1, "hand": ["PRIVATE"], "hand_count": 1}], "opponent_hand": ["PRIVATE"]}],
               "actions": [], "focus_ply": 0}
        (self.run / "observer/replays" / (self.mid + ".json")).write_text(json.dumps(raw))

    def test_empty_run_never_substitutes_historical_examples(self):
        self.assertEqual(moments_index(self.root)["moments"], [])

    def test_private_hands_redacted_and_archived_replay_available(self):
        self.publish()
        data = moment_detail(self.root, self.mid)
        self.assertNotIn("PRIVATE", json.dumps(data))
        self.assertEqual(data["source"]["played_checkpoint"], "Pro accepted g10")

    def test_bad_ids_and_wrong_experiment_rejected(self):
        with self.assertRaises(ValueError):
            moment_detail(self.root, "dt26-../../secrets")
        self.publish("another-run")
        with self.assertRaises(FileNotFoundError):
            moment_detail(self.root, self.mid)

    def test_symlink_report_is_not_served(self):
        outside = self.root / "outside.md"
        outside.write_text("private")
        (self.run / "REPORT.md").symlink_to(outside)
        with self.assertRaises(FileNotFoundError):
            morning_report(self.root)

    def test_matchups_preserve_development_and_final_purposes(self):
        rows = [{"deck_a": "candidate", "deck_b": "opponent", "phase": phase,
                 "paired_deal_scores": {"raw-audit-only": 1}}
                for phase in ("training", "held_out", "unspecified")]
        (self.run / "observer/matchups.json").write_text(json.dumps({
            "schema": "lorcana-discovery-matchups/1", "rows": rows}))
        self.assertEqual([r["phase"] for r in matchups(self.root)], ["training", "held_out"])
        self.assertNotIn("paired_deal_scores", matchups(self.root)[0])


if __name__ == "__main__":
    unittest.main()
