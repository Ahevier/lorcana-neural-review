"""Small synthetic CardNet metadata fixtures; no games or training imports."""
import json
from pathlib import Path
import tempfile
import unittest

from observer.cardnet_reader import cardnet_detail, is_cardnet_run


UNKNOWN = {"available": False, "verified_at": None, "processes": []}
STOP = "13:07:01 T39a: waiter stopped before any game: the split and the deck pool are being corrected"


class CardNetReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / "planner/runs/cardnet-boot-20261124"
        self.folder.mkdir(parents=True)
        (self.folder / "README.md").write_text("# T39a\n--gens 12\n96,000 in all\n")

    def write(self, relative, value, base=None):
        p = (base or self.folder) / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value))
        return p

    def read(self, snapshot=UNKNOWN):
        return cardnet_detail(self.root, self.folder, [], snapshot)

    def test_only_intended_cardnet_folders_are_recognised(self):
        self.assertTrue(is_cardnet_run(self.folder))
        for name in ("cardnet-heldout-diag-20261124", "cardnet-discovery-20261124", "az-test"):
            p = self.folder.parent / name
            p.mkdir()
            (p / "README.md").write_text("arbitrary")
            self.assertFalse(is_cardnet_run(p))

    def test_stopped_before_start_is_not_a_live_or_waiting_run(self):
        (self.folder / "chain.log").write_text(STOP)
        d = self.read()
        self.assertEqual(d["run"]["status"], "paused")
        self.assertEqual(d["cardnet"]["stage"], "preparing")
        self.assertEqual(d["cardnet"]["bootstrap"]["completed_games"], 0)
        self.assertIsNone(d["cardnet"]["bootstrap"]["errors"])
        self.assertEqual(d["run"]["process"]["state"], "unknown")
        self.assertFalse(d["capabilities"]["deck_evolution"])
        self.assertEqual(d["decks"], [])

    def test_live_process_overrides_an_old_stopped_message(self):
        (self.folder / "chain.log").write_text(STOP)
        snapshot = {"available": True, "verified_at": "now", "processes": [
            {"pid": 9, "cpu_percent": 100, "phase": "self_play", "workers": 2,
             "paths": [str(self.folder / "selfplay/gen-001")]}]}
        d = self.read(snapshot)
        self.assertEqual(d["run"]["process"]["state"], "running")
        self.assertEqual(d["cardnet"]["stage"], "bootstrap")
        self.assertNotEqual(d["run"]["status"], "paused")

    def test_completed_summaries_supply_progress_without_invented_learning(self):
        for n in (1, 2):
            self.write(f"selfplay/gen-{n:03d}/summary.json", {"completed": 8000, "errors": 0})
        d = self.read()
        boot = d["cardnet"]["bootstrap"]
        self.assertEqual(boot["completed_games"], 16000)
        self.assertEqual(boot["planned_games"], 96000)
        self.assertEqual(boot["generations_done"], 2)
        self.assertEqual(boot["generations_planned"], 12)
        self.assertEqual(boot["errors"], 0)
        self.assertEqual(d["cardnet"]["comparison"]["results"], [])
        self.assertIn("do not evolve decks", d["cardnet"]["explanation"])
        self.assertEqual(len(d["cardnet"]["comparison"]["arms"]), 4)

    def test_partial_summary_remains_unrecorded(self):
        p = self.folder / "selfplay/gen-001/summary.json"
        p.parent.mkdir(parents=True)
        p.write_text('{"completed": 8000,')
        d = self.read()
        self.assertEqual(d["cardnet"]["bootstrap"]["completed_games"], 0)
        self.assertTrue(any("partial" in w for w in d["warnings"]))
        self.assertNotEqual(d["run"]["status"], "completed")

    def test_recorded_completion_does_not_start_comparison_or_deck_search(self):
        self.write("result.json", {"status": "completed", "games": 96000, "errors": 0})
        d = self.read()
        self.assertEqual(d["run"]["status"], "completed")
        self.assertEqual(d["cardnet"]["stages"][1]["status"], "completed")
        self.assertEqual(d["cardnet"]["comparison"]["status"], "not_started")
        self.assertEqual(d["cardnet"]["stages"][-1]["status"], "not_started")

    def test_holdouts_are_temporary_metadata_not_engine_bugs(self):
        self.write("split.json", {"counts": {"combinations": 1789, "validation": 8, "final": 7},
                                  "excluded_cards": ["Card A", "Card B"]})
        self.write("worktrees/py-mechanisms/planner/cardnet_mech/mechanisms.json",
                   {"coverage": {"cards": 1227, "share": .9975}}, self.root)
        d = self.read()
        c = d["cardnet"]["coverage"]
        self.assertEqual(c["temporary_holdout_count"], 2)
        self.assertEqual(c["final_combinations"], 7)
        self.assertEqual(c["catalog_cards"], 1227)
        self.assertEqual(c["abilities_with_fact_fraction"], .9975)
        self.assertNotIn("excluded_cards", d["run"]["scope"])
        self.assertTrue(any("not complete" in n for n in d["cardnet"]["notes"]))

    def test_symlinked_metadata_is_confined_and_final_positions_are_not_read(self):
        outside = self.root.parent / (self.root.name + "-outside.json")
        outside.write_text('{"state":"complete","games":999999}')
        self.addCleanup(outside.unlink)
        (self.folder / "result.json").symlink_to(outside)
        (self.folder / "final-positions.json").write_text('{"secret": "do not read"}')
        d = self.read()
        self.assertNotEqual(d["run"]["status"], "completed")
        self.assertNotIn("secret", json.dumps(d))

    def test_run_must_be_a_direct_child_and_not_a_symlink(self):
        p = self.folder / "cardnet-boot-nested"
        p.mkdir()
        (p / "README.md").write_text("nested")
        with self.assertRaises(ValueError):
            cardnet_detail(self.root, p, [], UNKNOWN)
        link = self.folder.parent / "cardnet-boot-link"
        link.symlink_to(self.folder, target_is_directory=True)
        self.assertFalse(is_cardnet_run(link))

    def test_previous_positive_strength_is_not_new_reader_adoption(self):
        self.write("planner/runs/cardnet-fresh-20261123/result.json", {
            "state": "complete", "decision": "NOT ADOPTED",
            "vs_champion_random_equal_sims": {"point": .569, "interval95": [.56, .578], "finished_games": 8000}}, self.root)
        d = self.read()
        prior = d["cardnet"]["prior_results"][0]
        self.assertEqual(prior["win_rate"], .569)
        self.assertIn("NOT ADOPTED", prior["note"])
        self.assertIn("not a result for the new reader", prior["note"])
        self.assertEqual(d["champions"], [])

    def test_comparison_requires_explicit_public_results_and_keeps_phase(self):
        folder = self.folder.parent / "cardnet-compare-20261124"
        folder.mkdir()
        (folder / "README.md").write_text("# Four-arm comparison")
        self.write("observer/comparison.json", {"format": "lorcana-cardnet-comparison/1", "status": "running", "results": [
            {"arm": "parts-practice", "generation": 4, "score": .57, "interval": [.54, .60], "games": 1000,
             "phase": "development", "metric": "win_rate", "source": "results/g4.json"},
            {"arm": "parts", "generation": 4, "score": 9, "games": 1000, "phase": "development"},
        ]}, folder)
        d = cardnet_detail(self.root, folder, [], UNKNOWN)
        rows = d["cardnet"]["comparison"]["results"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["phase"], "development")
        self.assertEqual(rows[0]["score"], .57)
        self.assertEqual(rows[0]["interval"], [.54, .60])
        self.assertFalse(d["run"]["deck_search"])

    def test_completed_comparison_updates_stage_and_saved_activity_without_starting_discovery(self):
        import os
        folder = self.folder.parent / "cardnet-compare-complete"
        folder.mkdir()
        readme = folder / "README.md"
        readme.write_text("# Four-arm comparison")
        os.utime(readme, (1000, 1000))
        result = self.write("observer/comparison.json", {
            "format": "lorcana-cardnet-comparison/1", "status": "completed", "results": []}, folder)
        os.utime(result, (2000, 2000))
        d = cardnet_detail(self.root, folder, [], UNKNOWN)
        self.assertEqual(d["run"]["status"], "completed")
        self.assertEqual(d["cardnet"]["stages"][2]["status"], "completed")
        self.assertEqual(d["cardnet"]["stages"][3]["status"], "not_started")
        self.assertEqual(d["run"]["updated_at"], "1970-01-01T00:33:20+00:00")
        self.assertEqual(d["run"]["process"]["state"], "unknown")


if __name__ == "__main__":
    unittest.main()
