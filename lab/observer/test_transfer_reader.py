"""Synthetic observer artifacts only. No games, searches or training run."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from observer.moments import moment_detail, moments_index
from observer.transfer_reader import RUN, concept_detail, concepts_index, morning_report, remote_process, transfer_detail


class TransferReaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / "planner/runs" / RUN
        self.folder.mkdir(parents=True)
        self.mid = "mt26-" + "1" * 20
        self.index = {"format": "lorcana-concept-examples/1", "updated_at": "2026-11-26T04:00:00Z", "examples": [
            {"id": self.mid, "title": "A resource setup", "concept": "ramp", "status": "observed_sequence",
             "summary": "Ink increased before a later play.", "replay": f"observer/replays/{self.mid}.json",
             "source": {"lane": "pro", "generation": 1, "game": 22, "replay_verified": True}}]}
        self.replay = {"format": "lorcana-concept-replay/1", "id": self.mid,
                       "focus_ply": 3, "effect_ply": 4, "setup_ply": 1,
                       "source": {"run": RUN, "played_checkpoint": "A005 initial checkpoint",
                                  "compared_checkpoint": "Pro generation 1", "played_weights_sha256": "actual-weights-hash"},
                       "frames": [{"id": "p3", "player": 0, "turn": 4, "ply": 3, "active": 0,
                                   "lore": [2, 3], "ink": [{"total": 5, "ready": 2}, {"total": 4, "ready": 1}],
                                   "board": [{"name": "Visible character", "player": 0, "damage": 1}],
                                   "hand": [{"name": "Visible hand card", "player": 0}],
                                   "players": [{"player": 0, "hand_count": 2}, {"player": 1, "hand_count": 3}]}],
                       "actions": [{"ply": 3, "label": "Use the resource ability", "before_frame": "p3", "after_frame": "p4"}],
                       "comparison": {"available": True, "simulations": 64, "changed": True,
                                      "repeat_stable": False, "source_recorded_action": "Use the resource ability",
                                      "repeat": {"baseline": {"action": "Quest"}, "candidate": {"action": "Quest"}},
                                      "baseline": {"checkpoint": "A005", "action": "Quest", "top_moves": [{"action": "Quest", "visits": 22, "share": .4}]},
                                      "candidate": {"checkpoint": "pro/1", "action": "Play a character"}},
                       "limitations": ["Changed choice does not prove better play."]}

    def write(self, relative, value):
        p = self.folder / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value))
        return p

    def publish(self):
        self.write("observer/concepts.json", self.index)
        self.write(f"observer/replays/{self.mid}.json", self.replay)

    def test_current_run_has_no_historical_fallback(self):
        old = self.root / "planner/runs/cardnet-fresh-20261123"
        old.mkdir(parents=True)
        result = moments_index(self.root, RUN)
        self.assertEqual(result["moments"], [])
        self.assertEqual(result["status"], "awaiting_examples")
        self.assertTrue(any("no historical" in n for n in result["notes"]))

    def test_current_replay_routes_with_real_actions_and_comparison(self):
        self.publish()
        index = moments_index(self.root, RUN)
        self.assertEqual(index["moments"][0]["source_run"], RUN)
        self.assertEqual(index["moments"][0]["status"], "observed_sequence")
        d = moment_detail(self.root, self.mid)
        self.assertEqual(d["kind"], "game_replay")
        self.assertEqual(d["actions"][0]["ply"], 3)
        self.assertEqual(d["frames"][0]["hand"][0]["name"], "Visible hand card")
        self.assertTrue(d["comparison"]["changed"])
        self.assertEqual(d["comparison"]["simulations"], 64)
        self.assertEqual(d["focus_ply"], 3)
        self.assertEqual(d["source"]["played_checkpoint"], "A005 initial checkpoint")
        self.assertEqual(d["source"]["compared_checkpoint"], "Pro generation 1")
        self.assertFalse(d["comparison"]["repeat_stable"])
        self.assertEqual(d["comparison"]["repeat"]["candidate"]["action"], "Quest")
        self.assertTrue(any("does not establish" in n for n in d["limitations"]))

    def test_published_replay_remains_available_after_rotating_out_of_index(self):
        self.publish()
        self.write("observer/concepts.json", {"format": "lorcana-concept-examples/1", "examples": []})
        d = concept_detail(self.root, self.mid)
        self.assertTrue(d["archived"])
        self.assertEqual(d["source"]["run"], RUN)
        self.replay["source"]["run"] = "some-other-run"
        self.write(f"observer/replays/{self.mid}.json", self.replay)
        with self.assertRaises(FileNotFoundError):
            concept_detail(self.root, self.mid)

    def test_hidden_state_and_opponent_hand_never_survive_presentation(self):
        f = self.replay["frames"][0]
        f["players"][1].update(hand=["SECRET OPPONENT"], deck=["SECRET ORDER"])
        f["hidden_state"] = "SECRET STATE"
        f["hand"].append({"name": "SECRET OPPONENT IN HAND", "player": 1})
        self.replay["comparison"]["baseline"]["hidden_state"] = "SECRET SEARCH"
        self.replay["secret"] = "SECRET TOP LEVEL"
        self.publish()
        self.assertNotIn("SECRET", json.dumps(concept_detail(self.root, self.mid)))

    def test_unsafe_replay_paths_and_malformed_ids_are_rejected(self):
        self.index["examples"][0]["replay"] = "../outside.json"
        self.publish()
        self.assertEqual(concepts_index(self.root)["moments"], [])
        for bad in ("mt26-../secret", "mt26-" + "1" * 20 + "/secret", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                concept_detail(self.root, bad)

    def test_symlinked_artifacts_do_not_get_read(self):
        self.publish()
        p = self.folder / f"observer/replays/{self.mid}.json"
        p.unlink()
        outside = self.root / "outside.json"
        outside.write_text(json.dumps(self.replay))
        p.symlink_to(outside)
        with self.assertRaises(FileNotFoundError):
            concept_detail(self.root, self.mid)

    def test_partial_and_oversized_payloads_stay_unavailable(self):
        p = self.folder / "observer/concepts.json"
        p.parent.mkdir(parents=True)
        p.write_text('{"format":')
        self.assertEqual(concepts_index(self.root)["moments"], [])
        self.publish()
        self.replay["frames"] *= 2049
        self.write(f"observer/replays/{self.mid}.json", self.replay)
        with self.assertRaises(ValueError):
            concept_detail(self.root, self.mid)

    def test_stale_remote_snapshot_is_unknown_even_with_live_saved_flag(self):
        now = datetime.now(timezone.utc).timestamp()
        self.write("air/remote-observation.json", {"observed_epoch": now - 120, "owned_child_alive": True})
        self.assertEqual(remote_process(self.folder, now)["state"], "unknown")
        self.write("air/remote-observation.json", {"observed_epoch": now, "owned_child_alive": True})
        self.assertEqual(remote_process(self.folder, now)["state"], "running")
        self.write("air/remote-observation.json", {"observed_epoch": now, "owned_child_alive": False})
        self.assertEqual(remote_process(self.folder, now)["state"], "not_running")

    def test_lane_losses_progress_and_final_scope_are_distinct(self):
        self.write("protocol.json", {"deadline": "2026-11-26T09:30:00-05:00"})
        self.write("data/summary.json", {"groups": {"train": {"decks": 1900, "families": 985,
                                                               "by_pair": {"Amber/Ruby": 86}},
                                                   "heldout": {"by_pair": {"Ruby/Steel": 23}}}})
        self.write("pro/status.json", {"stage": "training_gen_002", "completed_generations": 1,
                                       "adaptive": {"branch": "original", "lr": .0001}})
        row = {"gen": 1, "selfplay": {"games": 3840, "decisions": 406625}, "train": {
            "held_out_start": {"policy_loss": 1.39, "value_loss": .68},
            "held_out_end": {"policy_loss": 1.38, "value_loss": .62}}}
        p = self.folder / "pro/gens.jsonl"
        p.write_text(json.dumps(row) + "\n")
        p = self.folder / "pro/loop/gen-002/selfplay.log"
        p.parent.mkdir(parents=True)
        p.write_text("  768/3840 games  [5833 games/hour]\n")
        d = transfer_detail(self.root, self.folder, {"available": False, "verified_at": None, "processes": []})
        pro = d["lanes"][0]
        self.assertEqual(pro["progress"]["current_games_completed"], 768)
        self.assertEqual(pro["progress"]["decisions_total"], 406625)
        self.assertEqual(pro["losses"][0]["value_loss_after"], .62)
        self.assertFalse(d["final"]["deckbuilding"])
        self.assertEqual(d["final"]["candidate_on_withheld_games"], 3000)

    def test_report_endpoint_only_reads_known_current_report(self):
        p = self.folder / "MORNING_REPORT.md"
        p.write_text("# Actual run report\n")
        self.assertEqual(morning_report(self.root, RUN), p.read_bytes())
        with self.assertRaises(ValueError):
            morning_report(self.root, "../outside")


if __name__ == "__main__":
    unittest.main()
