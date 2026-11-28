"""Synthetic read-only meta-league contract fixtures; no training imports or games."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from observer.meta_reader import meta_detail


class MetaReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "lab"
        self.folder = self.root / "planner/runs/synthetic-meta"
        self.folder.mkdir(parents=True)
        self.protocol = {"format": "lorcana-meta-league-protocol/1", "name": "Synthetic meta",
                         "created": "2026-11-21T01:00:00Z", "scope": "prototype",
                         "purpose": "Synthetic read-only fixture", "judge": {"name": "v4"},
                         "settings": {"max_generations": 20},
                         "pool": {"usable_cards": 1226, "excluded_cards": 1}, "limitations": ["Fixed judge only."]}
        self.state = {"finished": True, "status": "budget stopped", "generation_next": 3,
                      "games_total": 100, "active": ["d1", "d2"], "deck_ids": ["d1", "d2", "d0"],
                      "mix": {"d1": 0.6, "d2": 0.4}, "exploitability": 0.001,
                      "generations": [
                          {"generation": 0, "games_total": 40, "games": 40, "active": 2, "support": 2, "mix_by_pair": {"Amber/Ruby": 1.0}},
                          {"generation": 2, "games_total": 100, "games": 60, "active": 2, "support": 2,
                           "mix_by_pair": {"Amber/Ruby": 0.6, "Emerald/Ruby": 0.4},
                           "allocation": {"Amber/Ruby": 1}, "pair_promise": {"Amber/Ruby": 0.52}}],
                      "pair_children": {"Amber/Ruby": 3, "Emerald/Ruby": 2},
                      "meter": [{"generation": 2, "edge": 0.03, "interval": [0.45, 0.61]}],
                      "probes": [{"probe": 1, "deck": "d1", "pair": "Amber/Ruby", "gain": {"gain": 0.1}}]}
        self.deck_rows = [{"id": "d1", "generation": 1, "counts": {"card:1": 4, "card:2": 56},
                           "inks": ["Amber", "Ruby"], "score": {"score": 0.51, "generation": 1},
                           "scores": [{"score": 0.51, "generation": 1}], "package_id": "p1"},
                          {"id": "d2", "generation": 2, "counts": {"card:2": 60}, "inks": ["Emerald", "Ruby"]},
                          {"id": "d0", "generation": 0, "counts": {"card:1": 60}, "inks": ["Amber", "Ruby"]},
                          {"id": "uncommitted", "generation": 3, "counts": {"card:1": 60}}]
        self.matches = {"d1\td2": {"deal1": [3, 4], "deal2": [1, 4]},
                        "d0\td1": {"deal3": [1, 4]}}
        self.write("protocol.json", self.protocol)
        self.write("state.json", self.state)
        self.write("decks-state.json", {"decks": self.deck_rows})
        self.write("matches.json", self.matches)
        self.write("observer/decks.json", {"decks": [{"id": "d1", "cards": [{"id": "card:1", "name": "Fixture One"}]}]})

    def write(self, name, value):
        p = self.folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value))

    def detail(self):
        return meta_detail(self.root, self.folder)

    def test_completed_fixed_judge_run_and_no_held_out_curves(self):
        d = self.detail()
        self.assertEqual(d["run"]["kind"], "meta_league")
        self.assertEqual(d["run"]["status"], "completed")
        self.assertEqual(d["run"]["stop_reason"], "budget stopped")
        self.assertEqual(d["run"]["progress"]["games_completed"], 100)
        self.assertEqual(d["run"]["progress"]["generations_completed"], 2)
        self.assertTrue(d["run"]["deck_search"])
        self.assertEqual(d["curves"], [])
        self.assertFalse(d["capabilities"]["learning_curves"])
        self.assertTrue(all(x["phase"] == "training" for x in d["training"]))

    def test_committed_exact_decks_and_mixture_are_preserved(self):
        d = self.detail()
        decks = {r["id"]: r for r in d["decks"]}
        self.assertEqual(set(decks), {"d0", "d1", "d2"})
        self.assertEqual(sum(c["count"] for c in decks["d1"]["cards"]), 60)
        self.assertEqual(decks["d1"]["cards"][0]["name"], "Fixture One")
        self.assertEqual(decks["d1"]["equilibrium_weight"], 0.6)
        self.assertTrue(decks["d1"]["active"])
        self.assertFalse(decks["d0"]["active"])
        # Recorded old-generation score is separate from current read-only aggregation.
        self.assertEqual(decks["d1"]["score"], {"score": 0.51, "generation": 1})
        self.assertAlmostEqual(decks["d1"]["current_meta_score"]["score"], 0.5)
        self.assertIsNone(decks["d1"]["current_meta_score"]["interval"])

    def test_matches_aggregate_deals_without_inventing_errors_or_intervals(self):
        rows = self.detail()["matchups"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["wins"], 4)
        self.assertEqual(rows[0]["losses"], 4)
        self.assertEqual(rows[0]["games"], 8)
        self.assertEqual(rows[0]["deals"], 2)
        self.assertIsNone(rows[0]["errors"])
        self.assertIsNone(rows[0]["interval"])

    def test_all_fifteen_pairs_and_incident_game_accounting(self):
        coverage = self.detail()["pair_coverage"]["rows"]
        self.assertEqual(len(coverage), 15)
        rows = {"/".join(r["inks"]): r for r in coverage}
        self.assertEqual(rows["Amber/Ruby"]["proposed_decks"], 3)
        self.assertEqual(rows["Amber/Ruby"]["comparison_games"], 12)
        self.assertEqual(rows["Emerald/Ruby"]["comparison_games"], 8)
        self.assertIsNone(rows["Amber/Ruby"]["completed_practice_games"])
        self.assertFalse(rows["Sapphire/Steel"]["recorded"])

    def test_partial_event_tail_ignored_and_non_training_phase_not_relabelled(self):
        path = self.folder / "observer/events.jsonl"
        base = {"schema": "lorcana-discovery-event/1", "event_id": "e1", "at": "2026-11-21T01:00:00Z", "type": "generation_completed", "phase": "training", "data": {"generation": 2}}
        path.write_text(json.dumps(base) + "\n" + json.dumps({**base, "event_id": "heldout", "phase": "held_out"}) + '\n{"partial":')
        d = self.detail()
        self.assertEqual([e["event_id"] for e in d["events"]], ["e1"])
        self.assertTrue(any("non-training" in x for x in d["warnings"]))

    def test_digest_mismatch_does_not_combine_uncommitted_snapshots(self):
        self.state["digests"] = {"decks-state.json": "0" * 64, "matches.json": "1" * 64}
        self.write("state.json", self.state)
        d = self.detail()
        self.assertEqual(d["decks"], [])
        self.assertEqual(d["matchups"], [])
        self.assertTrue(any("uncommitted" in x for x in d["warnings"]))

    def test_confined_paths_and_symlink_files(self):
        outside = self.root.parent / "outside"
        outside.mkdir()
        with self.assertRaises(ValueError):
            meta_detail(self.root, outside)
        link = self.root / "planner/runs/linked"
        link.symlink_to(self.folder, target_is_directory=True)
        with self.assertRaises(ValueError):
            meta_detail(self.root, link)
        (self.folder / "matches.json").unlink()
        external = outside / "matches.json"
        external.write_text(json.dumps(self.matches))
        (self.folder / "matches.json").symlink_to(external)
        d = self.detail()
        self.assertEqual(d["matchups"], [])
        self.assertTrue(any("unsafe meta path" in x for x in d["warnings"]))

    def test_missing_state_does_not_infer_completion_from_mtime(self):
        (self.folder / "state.json").unlink()
        d = self.detail()
        self.assertEqual(d["run"]["status"], "incomplete")
        self.assertIsNone(d["run"]["progress"]["games_completed"])

    def test_az_judge_identity_search_and_deck_ancestry_are_preserved(self):
        self.protocol['judge'] = {'name': 'v3-net-008', 'kind': 'az',
            'why': 'Recorded pilot-block champion', 'net': '/never/read/net-008.json',
            'encoder': {'file': '/never/read/encoder.json', 'sha256': 'fixture'},
            'redeal': 'known', 'opening': 'mulligan', 'mulligan': 'value',
            'search': {'sims': 64, 'cpuct': 1.5, 'fpu': .2}}
        self.deck_rows[0].update(parent_ids=['d0'], origin={'run': 'old-league', 'id': 'old-d1'},
                                 pilot_id='v3-net-008')
        self.write('protocol.json', self.protocol)
        self.write('decks-state.json', {'decks': self.deck_rows})
        d = self.detail()
        self.assertEqual(d['meta']['judge']['kind'], 'az')
        self.assertEqual(d['meta']['judge']['id'], 'v3-net-008')
        self.assertEqual(d['meta']['judge']['search']['sims'], 64)
        self.assertEqual(d['meta']['judge']['redeal'], 'known')
        self.assertTrue(all(row['pilot_id'] == 'v3-net-008' for row in d['matchups']))
        self.assertTrue(all(row['pilot_id'] == 'v3-net-008' for row in d['training']))
        deck = next(row for row in d['decks'] if row['id'] == 'd1')
        self.assertEqual(deck['parent_ids'], ['d0'])
        self.assertEqual(deck['origin'], {'run': 'old-league', 'id': 'old-d1'})
        self.assertEqual(deck['pilot_id'], 'v3-net-008')


if __name__ == "__main__":
    unittest.main()
