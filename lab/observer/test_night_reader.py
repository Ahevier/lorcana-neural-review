"""Night dashboard contracts using only small, synthetic output fixtures."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from observer.night_reader import discover, is_night_run, read_night


UNKNOWN = {"available": False, "verified_at": None, "processes": []}


class NightReaderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.base = self.root / "planner" / "runs"
        self.night = self.base / "night-20261122"
        self.night.mkdir(parents=True)
        (self.night / "README.md").write_text(
            "## Block A: pilot loop\n## Block B: deck loop\nEvery block stops before 08:45.\n")
        (self.night / "night.sh").write_text("# Block A then league-az-20261122\n")
        (self.night / "night.log").write_text("00:08:40 night: waiting for block A (az-v3-20261122)\n")

    def write_json(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))

    def pilot(self, generations=3):
        folder = self.base / "az-v3-20261122"
        self.write_json(folder / "loop/loop.json", {
            "gens": 8, "games": 8000, "init": str(folder / "start/net-024.json"),
        })
        (folder / "loop/gens.jsonl").write_text("\n".join(json.dumps({
            "gen": i, "next": str(folder / f"loop/nets/net-{i + 1:03d}.json"),
            "selfplay": {"games": 8000, "completed": 8000, "errors": 0},
            "training": {"seconds": 6, "validation_end": {"value_loss": 0.5}},
        }) for i in range(generations)) + "\n")
        (folder / "loop/run.log").write_text("00:38:43 gen 002 done\n")
        return folder

    def league(self, *, replicate=False, finished=False):
        folder = self.base / ("league-az-20261122-rep" if replicate else "league-az-20261122")
        self.write_json(folder / "protocol.json", {
            "format": "lorcana-meta-league-protocol/1", "name": folder.name,
            "judge": {"name": "v3-net-008"}, "settings": {}, "pool": {},
        })
        self.write_json(folder / "state.json", {
            "active": ["new"], "mix": {"new": 1.0}, "games_total": 1200,
            "generations": [{"generation": 1, "games": 1200, "support": 1}],
            "finished": finished, "status": "plateau" if finished else "in progress",
        })
        self.write_json(folder / "decks-state.json", {"decks": [
            {"id": "old", "parent_ids": [], "counts": {"card:1": 4}},
            {"id": "new", "parent_ids": ["old"], "counts": {"card:2": 4}},
        ]})
        return folder

    def test_live_training_has_candidate_but_does_not_promote_it(self):
        pilot = self.pilot()
        snapshot = {"available": True, "verified_at": "2026-11-22T05:45:00+00:00", "processes": [
            {"pid": 7, "phase": "self_play", "cpu_percent": 780,
             "workers": 8, "paths": [str(pilot / "loop/gen-003")]},
        ]}
        detail = read_night(self.root, self.night.name, snapshot)
        night = detail["night"]
        self.assertEqual(detail["run"]["activity"]["state"], "running")
        self.assertEqual(night["active_stage"], "A")
        self.assertEqual(night["confirmed_champion"]["name"], "net-024")
        self.assertEqual(night["confirmed_champion"]["confirmation"], "starting")
        self.assertEqual(night["latest_candidate"]["name"], "v3-net-003")
        self.assertFalse(night["latest_candidate"]["confirmed"])
        self.assertEqual(night["stages"][1]["status"], "queued")
        self.assertEqual(detail["decks"], [])
        self.assertEqual(detail["discoveries"], [])
        self.assertFalse(detail["capabilities"]["deck_evolution"])

    def test_explicit_champion_remains_distinct_from_later_candidate(self):
        pilot = self.pilot(8)
        self.write_json(pilot / "champion.json", {
            "name": "net-024", "net": str(pilot / "start/net-024.json"),
            "stopped_because": "progress test NOT DISTINGUISHABLE",
        })
        detail = read_night(self.root, self.night.name, UNKNOWN)
        self.assertEqual(detail["night"]["confirmed_champion"]["name"], "net-024")
        self.assertEqual(detail["night"]["latest_candidate"]["name"], "v3-net-008")
        self.assertFalse(detail["night"]["latest_candidate"]["confirmed"])
        self.assertEqual(detail["night"]["confirmed_champion"]["confirmation"], "starting")
        self.assertEqual(detail["night"]["stages"][0]["status"], "incomplete")
        self.assertTrue(detail["night"]["stop_reasons"])
        with (self.night / "night.log").open("a") as log:
            log.write("01:30:00 block A done: judge net-024\n")
        self.assertEqual(read_night(self.root, self.night.name, UNKNOWN)["night"]["stages"][0]["status"], "completed")

    def test_league_preserves_full_deck_lineage_and_training_scope(self):
        self.pilot()
        league = self.league()
        detail = read_night(self.root, self.night.name, UNKNOWN)
        self.assertEqual(detail["decks"][0]["id"], "new")
        indexed = {deck["id"]: deck for deck in detail["decks"]}
        self.assertEqual(indexed["new"]["parent_ids"], ["old"])
        self.assertEqual(indexed["new"]["cards"][0]["count"], 4)
        self.assertIn("old", indexed)
        self.assertEqual(indexed["new"]["source_run_id"], league.name)
        self.assertEqual(indexed["new"]["phase"], "training")
        self.assertEqual(detail["meta"]["mix"][0]["weight"], 1.0)
        self.assertEqual(detail["discoveries"], [])

    def test_replicate_is_conditional_until_coordinator_records_it(self):
        self.pilot()
        self.league(finished=True)
        detail = read_night(self.root, self.night.name, UNKNOWN)
        self.assertIsNone(detail["night"]["stages"][2]["run_id"])
        replicate = self.league(replicate=True)
        with (self.night / "night.log").open("a") as log:
            log.write("04:00:00 block C: a replicate league with another seed (285 min left)\n")
        detail = read_night(self.root, self.night.name, UNKNOWN)
        self.assertEqual(detail["night"]["stages"][2]["option_kind"], "replicate_league")
        self.assertEqual(detail["decks"][0]["source_run_id"], replicate.name)

    def test_completed_campaign_and_skipped_clock_branch_need_records(self):
        self.pilot()
        self.league(finished=True)
        (self.night / "night.log").write_text(
            "08:20:00 block C: not started (25 min left before 08:45)\n08:20:01 night: done\n")
        detail = read_night(self.root, self.night.name, UNKNOWN)
        self.assertEqual(detail["run"]["status"], "completed")
        self.assertEqual(detail["night"]["stages"][2]["status"], "skipped")
        self.assertIn("25 min", detail["night"]["stages"][2]["stop_reason"])
        self.assertTrue(any(f["kind"] == "limit" for f in detail["night"]["learning_evidence"]))

    def test_partial_champion_is_a_warning_and_never_a_promotion(self):
        pilot = self.pilot()
        (pilot / "champion.json").write_text('{"name": "v3-net-008",')
        detail = read_night(self.root, self.night.name, UNKNOWN)
        self.assertEqual(detail["run"]["status"], "incomplete")
        self.assertEqual(detail["night"]["confirmed_champion"]["confirmation"], "starting")
        self.assertTrue(any("partial" in w for w in detail["warnings"]))

    def test_child_activity_updates_campaign_timestamp_without_claiming_liveness(self):
        pilot = self.pilot()
        for f in self.night.iterdir():
            os.utime(f, (1000, 1000))
        os.utime(pilot / "loop/run.log", (2000, 2000))
        detail = read_night(self.root, self.night.name, UNKNOWN)
        self.assertGreater(detail["run"]["updated_at"], "1970-01-01T00:33:19+00:00")
        self.assertEqual(detail["run"]["activity"]["state"], "unknown")

    def test_missing_children_do_not_invent_champion_or_decks(self):
        detail = read_night(self.root, self.night.name, UNKNOWN)
        self.assertIsNone(detail["night"]["confirmed_champion"])
        self.assertIsNone(detail["night"]["latest_candidate"])
        self.assertEqual(detail["decks"], [])
        self.assertEqual(detail["run"]["status"], "incomplete")
        self.assertEqual(len(discover(self.root, UNKNOWN)), 1)

    def test_failed_third_challenge_keeps_starting_champion_and_measured_scope(self):
        pilot = self.pilot(24)
        self.write_json(pilot / "champion.json", {
            "name": "net-024", "net": str(pilot / "start/net-024.json"),
            "stopped_because": "the most segments",
        })
        self.write_json(self.night / "seg3-champion.json", {
            "name": "net-024", "net": str(pilot / "start/net-024.json"), "verdict": "WEAKER",
        })
        self.write_json(self.night / "P3-v3-net-024__vs__net-024.result.json", {
            "match": "P3-v3-net-024__vs__net-024", "point": [0.45],
            "interval95": [[0.43, 0.47]], "finished_games": 8000, "verdict": "WEAKER",
        })
        with (self.night / "night.log").open("a") as log:
            log.write("07:00:00 block C: pilot segment 3 (105 min left)\n")
        detail = read_night(self.root, self.night.name, UNKNOWN)
        self.assertEqual(detail["night"]["confirmed_champion"]["confirmation"], "starting")
        test = detail["night"]["progress_tests"][-1]
        self.assertEqual(test["generation"], 24)
        self.assertEqual(test["score"], 0.45)
        self.assertEqual(test["interval"], [0.43, 0.47])
        self.assertEqual(test["phase"], "training_gate")
        self.assertTrue(test["selection_used"])

    def test_recorded_coordinator_failure_is_not_successful_stage_completion(self):
        self.pilot()
        self.league()
        (self.night / "night.log").write_text(
            "01:30:00 block A stopped without champion.json\n"
            "01:30:01 block A done: judge net-024 (fallback)\n"
            "04:00:00 league league-az-20261122 ended (exit 1)\n"
            "04:00:01 block C: pilot segment 3 (285 min left)\n"
            "04:01:00 block C: seg3.sh failed\n04:01:01 night: done\n")
        detail = read_night(self.root, self.night.name, UNKNOWN)
        self.assertEqual(detail["run"]["status"], "completed")
        self.assertEqual([s["status"] for s in detail["night"]["stages"]], ["failed", "failed", "failed"])
        self.assertEqual(len(detail["night"]["stop_reasons"]), 3)

    def test_unsafe_campaign_and_child_symlinks_are_not_followed(self):
        for name in ("../night-20261122", "/night-20261122", "night-20261122/child", "night-20260230"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    read_night(self.root, name, UNKNOWN)
        outside = self.root / "outside"
        outside.mkdir()
        self.write_json(outside / "champion.json", {"name": "ESCAPED", "net": "secret"})
        (self.base / "az-v3-20261122").symlink_to(outside, target_is_directory=True)
        detail = read_night(self.root, self.night.name, UNKNOWN)
        self.assertIsNone(detail["night"]["confirmed_champion"])
        self.assertTrue(any("unsafe" in w for w in detail["warnings"]))
        linked = self.base / "night-20261123"
        linked.symlink_to(self.night, target_is_directory=True)
        self.assertFalse(is_night_run(linked))


if __name__ == "__main__":
    unittest.main()
