"""Small pure decoding/reporting checks; execute on the Air, no ML or games."""
import importlib.util
from pathlib import Path
import struct
import unittest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("learning_example_export", HERE / "collect_learning_examples.py")
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def minimal_payload():
    p = bytearray(struct.pack("<QIBHffHB", 12, 7, 0, 1, .25, 1., 0, 0))
    p += struct.pack("<HHH", 235, 0, 0)  # scalar width, empty sparse scalars, no entities
    p += struct.pack("<HHHHH", 0, 0, 0, 0, 0)  # empty five zones
    p += struct.pack("<HHBH", 0, 0, 0, 0)  # known, pending, resolving, picked
    p += struct.pack("<HB5HHHHH", 1, 16, *([65535] * 5), 65535, 65535, 1, 188)
    p += struct.pack("<H", 0)  # empty sparse move numbers
    return bytes(p)


def probe(game, kind, unguarded, guarded, score=0):
    return {"game": game, "ply": 7, "case_seed": 123 + game, "kind": kind,
            "record_payload_sha256": "record" + str(game), "source_cnr_payload_sha256": "old" + str(game),
            "unguarded_legal_index": unguarded, "selected_legal_index": guarded,
            "acceptable_legal_indices": [1, 2], "score": score}


class LearningExamples(unittest.TestCase):
    def test_only_the_actual_full_policy_game_selected_archive_is_used(self):
        identity = {"bin_sha256": "selected"}
        metrics = {"score": .56, "games": 384}
        candidate = {"step": 128, "identity": identity, "metrics": metrics,
                     "games": {"identity": identity}, "eligibility": {"eligible": True}}
        selected = {"format": M.SELECTION_FORMAT, "complete": True, "valid": True, "status": "selected",
                    "decision_before_fresh_gate": True, "selected_step": 128, "selected_metrics": metrics,
                    "candidate": identity, "candidates": [candidate]}
        self.assertEqual(M.selection_model(selected), candidate)
        selected["format"] = "lorcana-argon-repair-development-selection/1"
        with self.assertRaises(ValueError):
            M.selection_model(selected)

    def test_no_candidate_or_nonselected_game_archive_cannot_publish_examples(self):
        for selected in ({"format": M.SELECTION_FORMAT, "complete": True, "valid": True, "status": "no_candidate"},
                         {"format": M.SELECTION_FORMAT, "complete": True, "valid": True, "status": "selected",
                          "decision_before_fresh_gate": True, "selected_step": 64, "candidates": []}):
            with self.assertRaises(ValueError):
                M.selection_model(selected)

    def test_documented_cnr_layout_decodes_exact_header_and_move_width(self):
        r = M.decode_record(minimal_payload())
        self.assertEqual((r["game"], r["ply"], r["mover"], r["played"]), (12, 7, 0, 0))
        self.assertEqual(len(r["scalars"]), 235)
        self.assertEqual(r["root_value"], .25)
        self.assertEqual(r["moves"][0]["kind"], 16)
        self.assertEqual(len(r["moves"][0]["nums"]), 188)

    def test_truncated_or_trailing_binary_data_fails(self):
        for p in (minimal_payload()[:-1], minimal_payload() + b"extra"):
            with self.assertRaises(ValueError):
                M.decode_record(p)

    def test_guard_already_correct_is_only_unassisted_recognition_evidence(self):
        b = probe(12, "proof", 0, 1)
        a = probe(12, "proof", 2, 2)
        self.assertEqual(M.classify(b, b, a), "unguarded_finish_improved_guard_already_correct")
        self.assertTrue(M.proof_hit(b, True))
        self.assertTrue(M.proof_hit(a, True))
        self.assertFalse(M.proof_hit(b, False))

    def test_pair_outside_choices_do_not_become_proven_bad_moves(self):
        b = probe(12, "verified_teacher", 0, 0, score=0)
        a = probe(12, "verified_teacher", 1, 1, score=1)
        self.assertEqual(M.classify(b, b, a), "guarded_pair_preference_now_selected_previous_choice_untested")
        b["score"] = -1
        self.assertEqual(M.classify(b, b, a), "guarded_verified_pair_preference_improved")

    def test_selected_illustrations_include_regression_and_are_order_independent(self):
        b = {k: probe(k, "proof" if k == 12 else "verified_teacher", 0, 1 if k == 12 else 0,
                      -1 if k == 14 else 1) for k in (12, 14, 16)}
        a = {12: probe(12, "proof", 1, 1), 14: probe(14, "verified_teacher", 1, 1, 1),
             16: probe(16, "verified_teacher", 0, 0, -1)}
        before = {(k, 7): v for k, v in b.items()}
        after = {(k, 7): v for k, v in a.items()}
        chosen, counts = M.select_examples(before, before, after)
        self.assertEqual(len(chosen), 3)
        self.assertIn("guarded_verified_pair_preference_regressed", [kind for _, kind in chosen])
        reversed_after = dict(reversed(list(after.items())))
        self.assertEqual(M.select_examples(before, before, reversed_after), (chosen, counts))
        limited, _ = M.select_examples(before, before, after, limit=2)
        self.assertIn("guarded_verified_pair_preference_regressed", [kind for _, kind in limited])

    def test_only_legitimate_mover_hand_is_published(self):
        r = M.decode_record(minimal_payload())
        r["mover"] = 1
        r["scalars"][0], r["scalars"][1] = .95, .5
        r["zones"] = [[0], [], [], [1], [1]]
        table = [{"id": "card:1", "label": "Visible card"}, {"id": "card:2", "label": "Unseen card"}]
        f = M.board_frame(r, table)
        self.assertEqual(f["lore"], [10, 19])
        self.assertEqual([c["name"] for c in f["hand"]], ["Visible card"])
        self.assertNotIn("Unseen card", str(f))
        self.assertEqual(f["hand"][0]["player"], 1)


if __name__ == "__main__":
    unittest.main()
