"""Synthetic saved diagnostics only: no engine, search or training runs."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from observer.moments import moments_index, moment_detail, PREFIX, _load


class MomentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source_id = "held_out/karnage_phillip/help"
        state = {"active": 0, "turn": 9, "players": [
            {"board": ["Visible source|R|dry|dmg0|at:-|under1|s3w4l2"],
             "hand": ["Visible payoff"], "lore": 2, "ready_ink": 6, "inkwell": 6, "deck": 34},
            {"board": ["Visible target|X|dry|dmg1|at:-|under0|s2w3l1"],
             "hand": 4, "lore": 6, "ready_ink": 5, "inkwell": 5, "deck": 35}]}
        other = copy.deepcopy(state)
        other["players"][1]["board"] = ["Visible target|R|wet|dmg0|at:-|under0|s2w3l1"]
        self.scenario = {"id": self.source_id, "family": "state", "held_out": True, "me": 0,
                         "reference": {"keep": True}, "fact": "Target damaged in A, undamaged in B",
                         "expect": "The payoff is preferred more in A", "seen_a": json.dumps(state),
                         "seen_b": json.dumps(other), "cards": [{"card": "Visible payoff", "role": "payoff"}],
                         "x": {"A": ["play payoff"], "B": ["play payoff"]},
                         "y": {"A": ["play alternative"], "B": ["play alternative"]}}
        self.result = {"id": self.source_id, "expected_direction": True,
                       "A": {"px": .79, "py": .21, "in_x": 1, "in_y": 0, "value": .4,
                             "chosen": ["play payoff"] * 8},
                       "B": {"px": .04, "py": .94, "in_x": 0, "in_y": 1, "value": -.3,
                             "chosen": ["play alternative"] * 8}}
        self.write("boot", "scenarios.jsonl", [self.scenario])
        self.write("boot", "results-cardnet-64.jsonl", [self.result])
        self.write("g16", "scenarios.jsonl", [self.scenario])
        self.write("g16", "results-cardnet-64.jsonl", [self.result])

    def write(self, checkpoint, name, values):
        p = self.root / PREFIX / ("suite-" + checkpoint) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(json.dumps(v) for v in values) + "\n")
        return p

    def item(self):
        return moments_index(self.root)["moments"][0]

    def detail(self):
        return moment_detail(self.root, self.item()["id"])

    def test_index_preserves_historical_reporting_identity(self):
        listing = moments_index(self.root, "cardnet-boot-20261124")
        self.assertEqual(len(listing["moments"]), 1)
        item = listing["moments"][0]
        self.assertEqual(item["kind"], "paired_positions")
        self.assertEqual(item["source_run"], "cardnet-fresh-20261123")
        self.assertEqual(item["phase"], "reported_only")
        self.assertEqual(item["available_steps"], 2)
        self.assertEqual(item["checkpoint_names"], ["CardNet bootstrap", "CardNet generation 16"])
        self.assertTrue(any("do not measure the new reader" in n for n in listing["notes"]))

    def test_frames_are_alternative_positions_with_actual_visible_changes(self):
        d = self.detail()
        self.assertEqual(d["actions"], [])
        a, b = d["frames"]
        self.assertEqual(a["turn"], 9)
        self.assertEqual(a["lore"], [2, 6])
        self.assertEqual(a["ink"][0], {"total": 6, "ready": 6})
        target = a["board"][1]
        self.assertEqual(target["damage"], 1)
        self.assertTrue(target["exerted"])
        self.assertFalse(target["drying"])
        self.assertEqual(target["strength"], 2)
        self.assertEqual(b["board"][1]["damage"], 0)
        self.assertTrue(b["board"][1]["drying"])
        self.assertIn("not a recorded sequence", d["limitations"][0])

    def test_search_shares_are_not_fabricated_priors_or_visit_counts(self):
        r = self.detail()["comparisons"][0]
        self.assertEqual(r["search_share_x"], .79)
        self.assertEqual(r["choice_rate_x"], 1)
        self.assertEqual(r["action"], "play payoff")
        self.assertEqual(r["search_samples"], 8)
        self.assertEqual(r["score"], .4)
        self.assertIsNone(r["prior"])
        self.assertIsNone(r["visits"])
        self.assertIn("not the raw network prior", r["note"])

    def test_hidden_opponent_hand_and_deck_identities_never_reach_output(self):
        row = copy.deepcopy(self.scenario)
        for side in ("a", "b"):
            p = json.loads(row["seen_" + side])
            p["players"][1]["hand"] = ["SECRET OPPONENT CARD"] * 4
            p["players"][1]["deck"] = ["SECRET DECK ORDER"]
            p["hidden_state"] = "ANOTHER SECRET"
            row["seen_" + side] = json.dumps(p)
        self.write("g16", "scenarios.jsonl", [row])
        d = self.detail()
        text = json.dumps(d)
        self.assertNotIn("SECRET", text)
        self.assertEqual(d["frames"][0]["opponent_hand_count"], 4)
        self.assertEqual(d["frames"][0]["hand"][0]["name"], "Visible payoff")

    def test_a_regenerated_different_position_is_not_compared_as_the_same_one(self):
        row = copy.deepcopy(self.scenario)
        p = json.loads(row["seen_a"])
        p["players"][0]["lore"] = 19
        row["seen_a"] = json.dumps(p)
        self.write("boot", "scenarios.jsonl", [row])
        d = self.detail()
        self.assertEqual({r["checkpoint"] for r in d["comparisons"]}, {"CardNet generation 16"})

    def test_rejected_or_unpublished_final_scenarios_are_not_admitted(self):
        rejected = copy.deepcopy(self.scenario)
        rejected.update(id="state/help/Rejected", held_out=False, reference={"keep": False})
        self.write("g16", "scenarios.jsonl", [self.scenario, rejected])
        self.write("final", "scenarios.jsonl", [{"id": "SECRET FINAL", "held_out": True}])
        self.assertEqual(len(moments_index(self.root)["moments"]), 1)
        self.assertNotIn("SECRET FINAL", json.dumps(self.detail()))

    def test_unsafe_ids_are_rejected_and_unknown_valid_id_is_missing(self):
        for bad in ("../secret", "t36-" + "f" * 20 + "/secret", "/etc/passwd", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                moment_detail(self.root, bad)
        with self.assertRaises(FileNotFoundError):
            moment_detail(self.root, "t36-" + "f" * 20)
        with self.assertRaises(ValueError):
            moments_index(self.root, "../secret")

    def test_symlinked_sources_are_ignored(self):
        p = self.root / PREFIX / "suite-g16/results-cardnet-64.jsonl"
        p.unlink()
        outside = self.root.parent / (self.root.name + "-outside")
        outside.write_text(json.dumps(self.result))
        self.addCleanup(outside.unlink)
        p.symlink_to(outside)
        d = self.detail()
        self.assertEqual({r["checkpoint"] for r in d["comparisons"]}, {"CardNet bootstrap"})

    def test_partial_json_does_not_break_complete_saved_cases(self):
        p = self.write("g16", "scenarios.jsonl", [self.scenario])
        with p.open("a") as f:
            f.write('{"id": "partial"')
        self.assertEqual(len(moments_index(self.root)["moments"]), 1)

    def test_source_reference_tracks_available_canonical_positions(self):
        p = self.root / PREFIX / "suite-g16/scenarios.jsonl"
        p.unlink()
        d = self.detail()
        self.assertIn("suite-boot/scenarios.jsonl", d["sources"][0]["path"])


if __name__ == "__main__":
    unittest.main()
