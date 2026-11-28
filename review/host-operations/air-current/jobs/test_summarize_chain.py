"""Air-only unit fixtures for the frozen learning-chain report; no real games."""
import copy
import importlib.util
import json
import math
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("chain_summary", Path(__file__).with_name("summarize_chain.py"))
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)


def case(game=100, cohort="teacher_correction", split="training"):
    baseline = 0
    teacher = 1 if cohort == "teacher_correction" else 0
    return {"format": "lorcana-learning-chain-case/1", "game": game, "ply": 8, "mover": 0,
            "cohort": cohort, "split": split, "ink_pair": "Amber/Ruby", "selected_for_continuations": True,
            "teacher_max_identity_ambiguous": False, "cnr_payload_sha256": "c" * 64,
            "baseline_bin_sha256": "a" * 64, "candidate_bin_sha256": "b" * 64,
            "teacher_selected_index": teacher, "teacher_selected_label": "Teacher action", "teacher_max_legal_indices": [teacher],
            "baseline": {"shallow_pick": baseline, "shallow_label": "G8 action", "guard_override": None, "raw_top_indices": [0]},
            "candidate": {"shallow_pick": 1, "shallow_label": "Student action", "guard_override": None, "raw_top_indices": [1]},
            "full_live": {"baseline": {"teacher_max_mass": .3}, "candidate": {"teacher_max_mass": .7}}}


def branch(source=None, comparison="teacher", outcomes=None):
    source = case() if source is None else source
    row = copy.deepcopy(source)
    row.update(format="lorcana-learning-chain-branch/1", comparison=comparison)
    other = row["teacher_selected_index"] if comparison == "teacher" else row["candidate"]["shallow_pick"]
    if outcomes is None:
        outcomes = [(0, 0)] * 128 if other == row["baseline"]["shallow_pick"] else [(0, 1)] * 128
    rows = [{"seed": i + 1, "baseline_result": a, "candidate_result": b} for i, (a, b) in enumerate(outcomes)]
    row["branches"] = {"paired": True, "valid": True, "games_each": 128, "paired_deals": 128,
                       "errors_or_unfinished": 0, "baseline_score": sum(a for a, _ in outcomes) / len(outcomes),
                       "candidate_score": sum(b for _, b in outcomes) / len(outcomes),
                       "difference": sum(b - a for a, b in outcomes) / len(outcomes),
                       "baseline_index": row["baseline"]["shallow_pick"], "candidate_index": other,
                       "results": rows, "continuation_checkpoint_sha": "a" * 64,
                       "continuation_value_checkpoint_sha": "a" * 64, "continuation_opening_checkpoint_sha": "a" * 64,
                       "continuation_sims": 64, "continuation_cpuct": .75, "guard": True,
                       "winning_turn_nodes": 1024, "winning_turn_depth": 32,
                       "interval95": [-1, 1], "method": "hoeffding_paired_familywise"}
    return row


class PairedTests(unittest.TestCase):
    def test_positive_negative_and_zero_all_retained(self):
        for outcomes, expected in (([(0, 1)] * 128, "positive"), ([(1, 0)] * 128, "negative"),
                                   ([(0, 0)] * 128, "unresolved")):
            with self.subTest(expected=expected):
                row = branch(outcomes=outcomes)
                result = S.derive_contrast(row, "file", "line")
                self.assertEqual(result["derived_interval"]["conclusion"], expected)
                self.assertEqual(result["derived_interval"]["max_contrasts"], 72)
                self.assertEqual(result["derived_interval"]["alpha_per_comparison"], .05 / 72)
                self.assertEqual(result["branches"], row["branches"])

    def test_equivalent_action_preserved_without_fabricated_gain(self):
        source = case(cohort="regression_control")
        result = S.derive_contrast(branch(source, "teacher"), "f", "l")
        self.assertEqual(result["derived_interval"]["conclusion"], "equivalent_actions")
        self.assertEqual(result["derived_interval"]["estimate"], 0)

    def test_equivalent_actions_with_different_outcomes_invalid(self):
        row = branch(case(cohort="regression_control"), "teacher", [(0, 1)] * 128)
        with self.assertRaisesRegex(ValueError, "Identical forced actions"):
            S.derive_contrast(row, "f", "l")

    def test_half_point_fallback_recomputes_full_family(self):
        row = branch(outcomes=[(0, .5)] * 128)
        result = S.derive_contrast(row, "f", "l")["derived_interval"]
        radius = math.sqrt(2 * math.log(2 / (.05 / 72)) / 128)
        self.assertEqual(result["status"], "half_point_hoeffding_fallback")
        self.assertAlmostEqual(result["interval95"][0], .5 - radius)
        self.assertEqual(row["branches"]["interval95"], [-1, 1])

    def test_duplicate_seed_rejected(self):
        row = branch()
        row["branches"]["results"][-1]["seed"] = 1
        with self.assertRaisesRegex(ValueError, "unique"):
            S.derive_contrast(row, "f", "l")

    def test_partial_and_failed_pairs_not_losses(self):
        for edit in (lambda b: b["results"].pop(), lambda b: b.update(errors_or_unfinished=1),
                     lambda b: b.update(valid=False), lambda b: b["results"][0].update(candidate_result=None)):
            row = branch()
            edit(row["branches"])
            with self.assertRaises(ValueError):
                S.derive_contrast(row, "f", "l")

    def test_wrong_summary_or_continuation_identity_rejected(self):
        for field, value in (("difference", -.2), ("baseline_score", .4), ("candidate_score", .1),
                             ("continuation_checkpoint_sha", "other"), ("guard", False), ("continuation_sims", 1024)):
            with self.subTest(field=field):
                row = branch()
                row["branches"][field] = value
                with self.assertRaises(ValueError):
                    S.derive_contrast(row, "f", "l")

    def test_frozen_case_mismatch_rejected(self):
        source = case()
        row = branch(source)
        row["candidate"]["shallow_pick"] = 0
        with self.assertRaisesRegex(ValueError, "Frozen case"):
            S.derive_contrast(row, "f", "l", source)

    def test_exact_interval_symmetric_and_all_ties_nonzero_width(self):
        a = S.paired_interval(70, 10, 128)["interval"]
        b = S.paired_interval(10, 70, 128)["interval"]
        self.assertAlmostEqual(a[0], -b[1])
        self.assertAlmostEqual(a[1], -b[0])
        zero = S.paired_interval(0, 0, 128)["interval"]
        self.assertLess(zero[0], 0)
        self.assertGreater(zero[1], 0)

    def test_guard_presence_is_not_an_override(self):
        row = case()
        self.assertEqual(S.guard_state(row, "baseline"), "ordinary_search")
        row["baseline"]["guard_override"] = {"original_pick": 0, "selected_pick": 0}
        self.assertEqual(S.guard_state(row, "baseline"), "guard_confirmed_same_choice")
        row["baseline"]["guard_override"]["selected_pick"] = 1
        self.assertEqual(S.guard_state(row, "baseline"), "actual_guard_override")
        row["baseline"]["guard_override"] = {}
        self.assertEqual(S.guard_state(row, "baseline"), "unknown_guard_record")


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.trace = self.root / "trace"
        self.branches = self.root / "branches"
        self.trace.mkdir()
        self.branches.mkdir()
        self.cases = [case(), case(102, "regression_control", "heldout")]
        self.rows = [branch(self.cases[0], "teacher"), branch(self.cases[0], "student"),
                     branch(self.cases[1], "teacher"), branch(self.cases[1], "student", [(1, 0)] * 128)]
        self.write(self.trace / "cases.jsonl", self.cases)
        traces = copy.deepcopy(self.cases)
        traces[0].update(teacher_vs_deployed_disagreement=True,
                         source_guard_label={"status": "ordinary_search_original_binary_has_no_guard"})
        traces[1].update(teacher_vs_deployed_disagreement=False,
                         source_guard_label={"status": "ordinary_search_original_binary_has_no_guard"})
        traces[0]["baseline"]["guard_override"] = {"original_pick": 1, "selected_pick": 0}
        self.write(self.trace / "trace.jsonl", traces)
        self.write(self.branches / "probe.jsonl", self.rows)
        metrics = {}
        for split in ("training", "heldout"):
            for scope in S.SCOPES:
                for model in ("baseline", "candidate"):
                    metrics[split + "/" + scope + "/" + model] = {
                        "records": 2, "mean_ce": 1.2 if model == "baseline" else 1.1,
                        "mean_teacher_max_mass": .3 if model == "baseline" else .4,
                        "mean_tie_correct_agreement": .5 if model == "baseline" else .4}
        self.native = {"format": "lorcana-learning-chain-trace/1", "complete": True,
                       "selected_cases": 2, "selected_teacher_corrections": 1, "selected_regression_controls": 1,
                       "searched_candidates": 2, "casefile_sha256": S.digest(self.trace / "cases.jsonl"),
                       "audit": {"complete": True, "all_cnr_exactly_joined": True,
                                 "canonical_observation_mismatches": 0, "missing_move_features": 0,
                                 "played_mapping_errors": 0, "outcome_sign_errors": 0,
                                 "records": 4, "games": 2, "metrics": metrics}}
        self.save_native()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, path, rows):
        path.write_text("".join(json.dumps(row) + "\n" for row in rows))

    def save_native(self):
        (self.trace / "summary.json").write_text(json.dumps(self.native))

    def test_full_report_keeps_correction_and_regression_separate(self):
        report, derived = S.build_report(self.trace, [self.branches])
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["valid_contrasts"], 4)
        correction = report["cohorts"]["teacher_correction"]["by_source_split"]["training"]["comparisons"]["teacher"]
        regression = report["cohorts"]["regression_control"]["by_source_split"]["heldout"]["comparisons"]["student"]
        self.assertEqual(correction["conclusions"], {"positive": 1})
        self.assertEqual(regression["conclusions"], {"negative": 1})
        self.assertEqual(report["deployed_guard_counts"]["baseline_teacher_disagreements"], {"actual_guard_override": 1})
        self.assertEqual(len(derived), 4)
        self.assertFalse(report["promotion"])
        self.assertIn("G8 remains accepted", S.markdown(report))

    def test_fit_records_and_all_three_scopes_separate(self):
        report, _ = S.build_report(self.trace, [self.branches])
        self.assertEqual(set(report["fitting_metrics"]), {"training", "heldout"})
        self.assertEqual(set(report["fitting_metrics"]["heldout"]), set(S.SCOPES))
        delta = report["fitting_metrics"]["heldout"]["stored_half"]["candidate_minus_baseline"]
        self.assertLess(delta["mean_ce"], 0)
        self.assertLess(delta["mean_tie_correct_agreement"], 0)

    def test_missing_contrast_stays_missing_without_reweighting_family(self):
        self.write(self.branches / "probe.jsonl", self.rows[:-1])
        report, _ = S.build_report(self.trace, [self.branches])
        self.assertEqual(report["status"], "incomplete_or_invalid")
        self.assertEqual(report["missing_contrasts"], [{"game": 102, "ply": 8, "comparison": "student"}])
        self.assertEqual(report["family"]["max_contrasts"], 72)

    def test_duplicate_contrast_invalidates_it_instead_of_choosing_one(self):
        self.write(self.branches / "probe.jsonl", self.rows + [self.rows[0]])
        report, derived = S.build_report(self.trace, [self.branches])
        self.assertEqual(report["status"], "incomplete_or_invalid")
        self.assertEqual(report["valid_contrasts"], 3)
        self.assertEqual(len(derived), 5)
        self.assertTrue(any("Duplicate contrast" in e["error"] for e in report["errors"]))

    def test_invalid_continuation_remains_visible_and_not_scored(self):
        self.rows[0]["branches"]["results"].pop()
        self.write(self.branches / "probe.jsonl", self.rows)
        report, derived = S.build_report(self.trace, [self.branches])
        self.assertEqual(report["valid_contrasts"], 3)
        self.assertEqual(report["status"], "incomplete_or_invalid")
        self.assertFalse(derived[0]["valid"])
        self.assertEqual(len(derived[0]["raw_case"]["branches"]["results"]), 127)

    def test_casefile_hash_mismatch_fails_closed(self):
        with (self.trace / "cases.jsonl").open("a") as stream:
            stream.write("\n")
        with self.assertRaisesRegex(ValueError, "hash differs"):
            S.build_report(self.trace, [self.branches])

    def test_bad_metrics_reported_without_hiding_branch_results(self):
        self.native["audit"]["metrics"]["heldout/full_live/candidate"]["records"] = 3
        self.save_native()
        report, derived = S.build_report(self.trace, [self.branches])
        self.assertIsNone(report["fitting_metrics"])
        self.assertEqual(report["status"], "incomplete_or_invalid")
        self.assertEqual(len(derived), 4)

    def test_dashboard_contract_exposes_real_cases(self):
        report, _ = S.build_report(self.trace, [self.branches])
        compact = S.dashboard(report)
        self.assertEqual(compact["format"], "lorcana-learning-chain-report/1")
        self.assertEqual(set(compact["links"]), {"teacher_correction_quality", "exact_network_fit", "deployed_search"})
        self.assertEqual(len(compact["cases"]), 2)
        for link in compact["links"].values():
            self.assertEqual(set(link), {"status", "summary", "metrics"})
            for row in link["metrics"]:
                self.assertEqual(set(row), {"label", "value", "unit", "scope"})
        self.assertFalse(compact["promotion"])


if __name__ == "__main__":
    unittest.main()
