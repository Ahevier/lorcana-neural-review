"""Run on Air only: all 18 original tests, plus strict f64 roundtrip tests."""
import copy
import importlib.util
import math
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("chain_summary_v2", HERE / "summarizer_v2.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)
old_spec = importlib.util.spec_from_file_location("original_chain_summary_tests", HERE / "test_summarize_chain.py")
old = importlib.util.module_from_spec(old_spec)
old_spec.loader.exec_module(old)
old.S = S
PairedTests = old.PairedTests
ReportTests = old.ReportTests


class RoundtripTests(unittest.TestCase):
    def test_one_ulp_float_metadata_accepted_and_recorded(self):
        source = old.case()
        source["metadata"] = {"ce": 1.3776822533768753, "root": .9560050964355469}
        row = old.branch(source)
        row["metadata"]["ce"] = math.nextafter(source["metadata"]["ce"], -math.inf)
        row["metadata"]["root"] = math.nextafter(source["metadata"]["root"], -math.inf)
        result = S.derive_contrast(row, "file", "line", source)
        accepted = result["derived_interval"]["source_case_comparison"]["accepted_float_roundtrips"]
        self.assertEqual({change["path"] for change in accepted}, {"source.metadata.ce", "source.metadata.root"})
        self.assertEqual(len(accepted), 2)
        self.assertEqual(result["branches"], row["branches"])
        for change in accepted:
            self.assertLessEqual(change["difference"], change["maximum_allowed_difference"])

    def test_two_or_more_ulps_rejected(self):
        start = 1.25
        for steps in (2, 3, 10):
            changed = start
            for _ in range(steps):
                changed = math.nextafter(changed, math.inf)
            with self.subTest(steps=steps), self.assertRaisesRegex(ValueError, "more than one ULP"):
                S.compare_source_fields({"x": start}, {"x": changed})

    def test_integer_seed_change_rejected(self):
        with self.assertRaises(ValueError):
            S.compare_source_fields({"seed": 96410000000}, {"seed": 96410000001})

    def test_reordered_actions_rejected(self):
        with self.assertRaises(ValueError):
            S.compare_source_fields({"legal": ["Quest(1)", "Quest(2)"]}, {"legal": ["Quest(2)", "Quest(1)"]})

    def test_string_change_rejected(self):
        with self.assertRaises(ValueError):
            S.compare_source_fields({"model": "abc"}, {"model": "abd"})

    def test_float_integer_boolean_types_remain_exact(self):
        for before, after in ((1.0, 1), (1, 1.0), (True, 1), (1, True)):
            with self.subTest(before=before, after=after), self.assertRaisesRegex(ValueError, "type"):
                S.compare_source_fields(before, after)

    def test_nested_keys_and_list_shapes_remain_exact(self):
        for before, after in (({"nested": {"a": 1}}, {"nested": {"a": 1, "b": 2}}),
                              ({"rows": [1, 2]}, {"rows": [1]})):
            with self.subTest(before=before), self.assertRaises(ValueError):
                S.compare_source_fields(before, after)

    def test_nonfinite_floats_never_accepted(self):
        for value in (math.inf, -math.inf, math.nan):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "nonfinite"):
                S.compare_source_fields(value, value)

    def test_no_changes_produces_no_roundtrip_records(self):
        self.assertEqual(S.compare_source_fields({"a": [1.5, 1, True, None]}, {"a": [1.5, 1, True, None]}), [])


if __name__ == "__main__":
    unittest.main()
