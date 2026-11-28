#!/usr/bin/env python3
"""Evaluation-only learning-chain report; no training or checkpoint selection.

The paired interval routines are copied from the completed repair's
reporting/paired_interval.py, with the NEW predeclared family fixed at 72
contrasts and 128 pairs each. The old file and every native result stay intact.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
from datetime import datetime, timezone

MAX_CONTRASTS = 72
PLANNED_PAIRS = 128
FAMILY_ALPHA = .05
METHOD = "clopper_pearson_paired_discordance_familywise"
SCOPES = ("stored_half", "full_half", "full_live")
COHORTS = ("teacher_correction", "regression_control")
ROUNDTRIP_RULE = "Finite float-to-float metadata may differ by at most max(ulp(before), ulp(after)) from serde_json parse/reserialization; integer, boolean, string, type, key set, list shape and order remain exact. Native outcomes are never modified."


def digest_bytes(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(path):
    return digest_bytes(Path(path).read_bytes())


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


# Same exact conservative paired-discordance construction as the earlier
# report. All 72 contrasts retain a share of alpha, including absent contrasts.
def binomial_cdf(k, n, probability):
    if not 0 <= probability <= 1 or n < 0:
        raise ValueError("Invalid binomial parameters")
    if k < 0:
        return 0.0
    if k >= n or probability == 0:
        return 1.0
    if probability == 1:
        return 0.0
    lp, lq = math.log(probability), math.log1p(-probability)
    ln = math.lgamma(n + 1)
    terms = [ln - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq for i in range(k + 1)]
    largest = max(terms)
    return min(1.0, max(0.0, math.exp(largest) * math.fsum(math.exp(x - largest) for x in terms)))


def _cdf_root(k, n, target):
    lo, hi = 0.0, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if binomial_cdf(k, n, mid) > target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


@lru_cache(maxsize=4096)
def clopper_pearson(successes, trials, alpha):
    if type(successes) is not int or type(trials) is not int or not 0 <= successes <= trials or not 0 < alpha < 1:
        raise ValueError("Invalid Clopper-Pearson arguments")
    if trials == 0:
        return (0.0, 1.0)
    tail = alpha / 2
    lo = 0.0 if successes == 0 else _cdf_root(successes - 1, trials, 1 - tail)
    hi = 1.0 if successes == trials else _cdf_root(successes, trials, tail)
    return lo, hi


def paired_interval(positive, negative, pairs, alpha_case=FAMILY_ALPHA / MAX_CONTRASTS):
    if (any(type(x) is not int for x in (positive, negative, pairs)) or pairs < 1
            or positive < 0 or negative < 0 or positive + negative > pairs or not 0 < alpha_case < 1):
        raise ValueError("Invalid paired counts")
    discordant = positive + negative
    r = clopper_pearson(discordant, pairs, alpha_case / 2)
    p = clopper_pearson(positive, discordant, alpha_case / 2)
    corners = [x * (2 * y - 1) for x in r for y in p]
    return {"interval": [min(corners), max(corners)], "discordance_interval": list(r),
            "positive_given_discordance_interval": list(p), "positive": positive, "negative": negative,
            "ties": pairs - discordant, "pairs": pairs, "alpha_case": alpha_case,
            "component_interval_alpha": alpha_case / 2, "component_tail_alpha": alpha_case / 4}


def canonical_comparison(row):
    comparison = row.get("comparison")
    if comparison == "student_regression_control":
        return "student"
    if comparison in ("teacher", "student"):
        return comparison
    raise ValueError("Unknown comparison: " + str(comparison))


def identity(row):
    if type(row.get("game")) is not int or type(row.get("ply")) is not int:
        raise ValueError("Missing integer game/ply identity")
    return row["game"], row["ply"]


def compare_source_fields(before, after, path="source", accepted=None):
    """Strict structural comparison with one explicit IEEE754 roundtrip rule."""
    if accepted is None:
        accepted = []
    if type(before) is not type(after):
        raise ValueError("Frozen case field differs (type): " + path)
    if isinstance(before, dict):
        if before.keys() != after.keys():
            raise ValueError("Frozen case field differs (keys): " + path)
        for key in before:
            compare_source_fields(before[key], after[key], path + "." + str(key), accepted)
    elif isinstance(before, list):
        if len(before) != len(after):
            raise ValueError("Frozen case field differs (list length): " + path)
        for index, (a, b) in enumerate(zip(before, after)):
            compare_source_fields(a, b, path + "[" + str(index) + "]", accepted)
    elif type(before) is float:
        if not math.isfinite(before) or not math.isfinite(after):
            raise ValueError("Frozen case field differs (nonfinite float): " + path)
        if before != after:
            difference = abs(after - before)
            allowed = max(math.ulp(before), math.ulp(after))
            if difference > allowed:
                raise ValueError("Frozen case field differs (more than one ULP): " + path)
            accepted.append({"path": path, "before": before, "after": after,
                             "difference": difference, "maximum_allowed_difference": allowed,
                             "rule": "finite_float_to_float_one_ulp"})
    elif before != after:
        raise ValueError("Frozen case field differs: " + path)
    return accepted


def validate_branch(row, expected_case=None):
    if row.get("format") != "lorcana-learning-chain-branch/1":
        raise ValueError("Unexpected branch format")
    key = identity(row)
    comparison = canonical_comparison(row)
    if row.get("cohort") not in COHORTS or row.get("split") not in ("training", "heldout"):
        raise ValueError("Missing cohort or source split")
    if row.get("selected_for_continuations") is not True:
        raise ValueError("Unselected branch case")
    if row.get("teacher_max_identity_ambiguous") is not False:
        raise ValueError("Unresolved teacher identity cannot support this contrast")
    accepted_roundtrips = []
    if expected_case is not None:
        if identity(expected_case) != key:
            raise ValueError("Branch not in frozen trace case set")
        for field, value in expected_case.items():
            if field != "format":
                if field not in row:
                    raise ValueError("Frozen case field differs (missing): " + field)
                compare_source_fields(value, row[field], "source." + field, accepted_roundtrips)
        for model in ("baseline", "candidate"):
            if row.get(model, {}).get("shallow_pick") != expected_case.get(model, {}).get("shallow_pick"):
                raise ValueError("Frozen deployed choice differs: " + model)
    branch = row.get("branches")
    if not isinstance(branch, dict):
        raise ValueError("Missing continuation data")
    if (branch.get("valid") is not True or branch.get("paired") is not True
            or branch.get("errors_or_unfinished") != 0 or branch.get("paired_deals") != PLANNED_PAIRS
            or branch.get("games_each") != PLANNED_PAIRS):
        raise ValueError("Every one of 128 paired continuations must finish without errors")
    values = branch.get("results")
    if not isinstance(values, list) or len(values) != PLANNED_PAIRS:
        raise ValueError("Missing paired outcome rows")
    baseline = row.get("baseline", {}).get("shallow_pick")
    alternative = row.get("teacher_selected_index") if comparison == "teacher" else row.get("candidate", {}).get("shallow_pick")
    if (type(baseline) is not int or type(alternative) is not int
            or branch.get("baseline_index") != baseline or branch.get("candidate_index") != alternative):
        raise ValueError("Forced branch does not match frozen action identity")
    baseline_sha = row.get("baseline_bin_sha256")
    for field in ("continuation_checkpoint_sha", "continuation_value_checkpoint_sha", "continuation_opening_checkpoint_sha"):
        if not isinstance(baseline_sha, str) or branch.get(field) != baseline_sha:
            raise ValueError("Continuation actor, critic and opening must be frozen G8")
    if (branch.get("continuation_sims") != 64 or branch.get("continuation_cpuct") != .75
            or branch.get("guard") is not True or branch.get("winning_turn_nodes") != 1024
            or branch.get("winning_turn_depth") != 32):
        raise ValueError("Continuation differs from guarded deployment settings")
    if branch.get("method") != "hoeffding_paired_familywise":
        raise ValueError("Original native Hoeffding interval must remain present")
    raw_interval = branch.get("interval95")
    if (not isinstance(raw_interval, list) or len(raw_interval) != 2
            or any(not finite(v) for v in raw_interval) or not -1 <= raw_interval[0] <= raw_interval[1] <= 1):
        raise ValueError("Invalid original interval")
    seeds, differences, baseline_results, candidate_results = set(), [], [], []
    for pair in values:
        if not isinstance(pair, dict) or type(pair.get("seed")) is not int or pair["seed"] in seeds:
            raise ValueError("Paired seeds must be unique integers")
        seeds.add(pair["seed"])
        a, b = pair.get("baseline_result"), pair.get("candidate_result")
        if not finite(a) or not finite(b) or a not in (0, .5, 1) or b not in (0, .5, 1):
            raise ValueError("Invalid or unfinished paired outcome")
        baseline_results.append(a)
        candidate_results.append(b)
        differences.append(b - a)
    estimate = math.fsum(differences) / PLANNED_PAIRS
    for field, calculated in (("difference", estimate), ("baseline_score", math.fsum(baseline_results) / PLANNED_PAIRS),
                              ("candidate_score", math.fsum(candidate_results) / PLANNED_PAIRS)):
        if not finite(branch.get(field)) or abs(branch[field] - calculated) > 1e-10:
            raise ValueError("Declared " + field + " does not match outcome rows")
    if alternative == baseline and any(differences):
        raise ValueError("Identical forced actions produced different paired outcomes")
    return differences, baseline == alternative, accepted_roundtrips


def derive_contrast(row, source_file_sha, source_line_sha, expected_case=None):
    """Return a new object; preserve every native number and error in the input."""
    differences, equivalent, accepted_roundtrips = validate_branch(row, expected_case)
    raw = row["branches"]
    estimate = math.fsum(differences) / PLANNED_PAIRS
    alpha = FAMILY_ALPHA / MAX_CONTRASTS
    details = {"format": "lorcana-chain-paired-interval/1", "max_contrasts": MAX_CONTRASTS,
               "family_alpha": FAMILY_ALPHA, "alpha_per_comparison": alpha,
               "planned_pairs": PLANNED_PAIRS, "raw_outcomes_unchanged": True,
               "source_file_sha256": source_file_sha, "source_line_sha256": source_line_sha,
               "script_sha256": digest(__file__), "equivalent_actions": equivalent,
               "estimate": estimate, "raw_interval95": list(raw["interval95"]),
               "raw_method": raw["method"], "strategy_or_training_selection": False}
    details["source_case_comparison"] = {"rule": ROUNDTRIP_RULE,
                                          "accepted_float_roundtrips": accepted_roundtrips,
                                          "accepted_float_roundtrip_count": len(accepted_roundtrips)}
    if all(value in (-1, 0, 1) for value in differences):
        exact = paired_interval(sum(x == 1 for x in differences), sum(x == -1 for x in differences), PLANNED_PAIRS, alpha)
        details.update(method=METHOD, interval95=exact["interval"], status="binary_exact", counts=exact)
    else:
        # Recompute with the FULL 72-contrast family. A smaller native job's
        # nominal family size cannot shrink the predeclared experiment family.
        radius = math.sqrt(2 * math.log(2 / alpha) / PLANNED_PAIRS)
        details.update(method="hoeffding_paired_familywise", status="half_point_hoeffding_fallback",
                       interval95=[max(-1, estimate - radius), min(1, estimate + radius)],
                       reason="At least one half-point difference; full 72-contrast Hoeffding interval used")
    lo, hi = details["interval95"]
    details["conclusion"] = ("equivalent_actions" if equivalent else "positive" if lo > 0 else
                             "negative" if hi < 0 else "unresolved")
    return {**row, "derived_interval": details}


def guard_state(row, model):
    proof = row.get(model, {}).get("guard_override")
    if proof is None:
        return "ordinary_search"
    if (not isinstance(proof, dict) or type(proof.get("original_pick")) is not int
            or type(proof.get("selected_pick")) is not int):
        return "unknown_guard_record"
    return "actual_guard_override" if proof["original_pick"] != proof["selected_pick"] else "guard_confirmed_same_choice"


def read_jsonl(path):
    raw = Path(path).read_bytes()
    file_sha = digest_bytes(raw)
    for number, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            continue
        try:
            yield json.loads(line), {"file": str(path), "line": number, "file_sha256": file_sha,
                                     "line_sha256": digest_bytes(line)}, None
        except (ValueError, TypeError) as exc:
            yield None, {"file": str(path), "line": number, "file_sha256": file_sha,
                          "line_sha256": digest_bytes(line)}, str(exc)


def fitting_metrics(audit):
    result = {}
    for split in ("training", "heldout"):
        result[split] = {}
        for scope in SCOPES:
            baseline = audit.get("metrics", {}).get(split + "/" + scope + "/baseline")
            candidate = audit.get("metrics", {}).get(split + "/" + scope + "/candidate")
            if not isinstance(baseline, dict) or not isinstance(candidate, dict):
                raise ValueError("Missing " + split + "/" + scope + " metrics")
            if type(baseline.get("records")) is not int or baseline["records"] <= 0 or baseline["records"] != candidate.get("records"):
                raise ValueError("Baseline and student metric denominators differ")
            delta = {}
            for metric in ("mean_ce", "mean_teacher_max_mass", "mean_tie_correct_agreement"):
                if not finite(baseline.get(metric)) or not finite(candidate.get(metric)):
                    raise ValueError("Missing or nonfinite fitting metric")
                if any(block[metric] < 0 or (metric != "mean_ce" and block[metric] > 1) for block in (baseline, candidate)):
                    raise ValueError("Fitting metric outside its valid range")
                delta[metric] = candidate[metric] - baseline[metric]
            result[split][scope] = {"baseline": baseline, "candidate": candidate,
                                    "candidate_minus_baseline": delta}
    for scope in SCOPES:
        if sum(result[split][scope]["baseline"]["records"] for split in result) != audit.get("records"):
            raise ValueError("Fitting metric counts do not cover every audited record")
    return result


def safe_metric(case, model, field):
    value = case.get("full_live", {}).get(model, {}).get(field)
    return value if finite(value) else None


def case_learning(case):
    teacher = case.get("teacher_max_legal_indices", [])
    before = case.get("baseline", {}).get("shallow_pick")
    after = case.get("candidate", {}).get("shallow_pick")
    baseline_mass = safe_metric(case, "baseline", "teacher_max_mass")
    student_mass = safe_metric(case, "candidate", "teacher_max_mass")
    raw_student = case.get("candidate", {}).get("raw_top_indices", [])
    return {"game": case.get("game"), "ply": case.get("ply"), "split": case.get("split"),
            "cohort": case.get("cohort"), "ink_pair": case.get("ink_pair"),
            "baseline_label": case.get("baseline", {}).get("shallow_label"),
            "student_label": case.get("candidate", {}).get("shallow_label"),
            "teacher_label": case.get("teacher_selected_label"),
            "baseline_guard": guard_state(case, "baseline"), "student_guard": guard_state(case, "candidate"),
            "baseline_in_teacher_max": before in teacher, "student_in_teacher_max": after in teacher,
            "student_raw_tie_fraction_in_teacher_max": (sum(i in teacher for i in raw_student) / len(raw_student)) if raw_student else None,
            "baseline_teacher_max_mass": baseline_mass, "student_teacher_max_mass": student_mass,
            "teacher_max_mass_change": student_mass - baseline_mass if student_mass is not None and baseline_mass is not None else None,
            "changed_deployed_move": before != after}


def build_report(trace, branch_directories):
    trace = Path(trace)
    errors, source_files = [], {}
    summary_path = trace / "summary.json"
    if not summary_path.is_file():
        raise ValueError("Completed frozen trace summary is required")
    native = json.loads(summary_path.read_text())
    source_files[str(summary_path)] = digest(summary_path)
    if native.get("format") != "lorcana-learning-chain-trace/1" or native.get("complete") is not True:
        raise ValueError("Trace is not complete")
    audit = native.get("audit", {})
    if (audit.get("complete") is not True or audit.get("all_cnr_exactly_joined") is not True
            or any(audit.get(field) != 0 for field in ("canonical_observation_mismatches", "missing_move_features", "played_mapping_errors", "outcome_sign_errors"))):
        errors.append({"stage": "audit", "error": "Native identity audit did not pass"})
    try:
        fit = fitting_metrics(audit)
    except ValueError as exc:
        fit = None
        errors.append({"stage": "metrics", "error": str(exc)})
    case_path = trace / "cases.jsonl"
    if digest(case_path) != native.get("casefile_sha256"):
        raise ValueError("Frozen casefile hash differs from trace summary")
    cases = {}
    for case, provenance, error in read_jsonl(case_path):
        if error:
            raise ValueError("Malformed frozen casefile: " + error)
        key = identity(case)
        if key in cases:
            raise ValueError("Frozen cases repeat a source position")
        cases[key] = case
    if len(cases) != native.get("selected_cases") or len(cases) > 36:
        raise ValueError("Case count differs from predeclared trace selection")
    source_files[str(case_path)] = digest(case_path)
    trace_path = trace / "trace.jsonl"
    source_files[str(trace_path)] = digest(trace_path)
    guard_counts = defaultdict(Counter)
    source_guard, candidate_counts = Counter(), Counter()
    trace_rows = 0
    for row, provenance, error in read_jsonl(trace_path):
        if error:
            errors.append({"stage": "trace", **provenance, "error": error})
            continue
        trace_rows += 1
        split = row.get("split", "unknown")
        disagreement = row.get("teacher_vs_deployed_disagreement") is True
        candidate_counts[split] += 1
        source_guard[row.get("source_guard_label", {}).get("status", "missing")] += 1
        for model in ("baseline", "candidate"):
            guard_counts[split + "/" + model][guard_state(row, model)] += 1
        guard_counts["baseline_teacher_disagreements" if disagreement else "baseline_teacher_agreements"][guard_state(row, "baseline")] += 1
    if trace_rows != native.get("searched_candidates"):
        errors.append({"stage": "trace", "error": "Candidate trace count differs from native summary"})
    derived, contrast_map, seen_contrasts = [], {}, set()
    for folder in branch_directories:
        folder = Path(folder)
        path = folder / "probe.jsonl" if folder.is_dir() else folder
        if not path.is_file():
            errors.append({"stage": "branches", "file": str(path), "error": "Missing branch probe"})
            continue
        source_files[str(path)] = digest(path)
        marker = path.parent / "FAILED_CONTINUATION.json"
        if marker.exists():
            errors.append({"stage": "branches", "file": str(marker), "error": "Native continuation failure", "details": json.loads(marker.read_text())})
            source_files[str(marker)] = digest(marker)
        for row, provenance, error in read_jsonl(path):
            if error:
                errors.append({"stage": "branches", **provenance, "error": error})
                derived.append({"valid": False, "error": error, "provenance": provenance, "raw_case": row})
                continue
            try:
                key = identity(row)
                if key not in cases:
                    raise ValueError("Continuation case is not in the frozen trace set")
                comparison = canonical_comparison(row)
                contrast_key = (*key, comparison)
                if contrast_key in seen_contrasts:
                    contrast_map.pop(contrast_key, None)
                    raise ValueError("Duplicate contrast; never silently keep its best result")
                seen_contrasts.add(contrast_key)
                result = derive_contrast(row, provenance["file_sha256"], provenance["line_sha256"], cases[key])
                contrast_map[contrast_key] = result
                derived.append(result)
            except (ValueError, TypeError, KeyError) as exc:
                errors.append({"stage": "branches", **provenance, "error": str(exc)})
                derived.append({"valid": False, "error": str(exc), "provenance": provenance, "raw_case": row})
    if len(derived) > MAX_CONTRASTS:
        errors.append({"stage": "branches", "error": "More contrasts than the fixed family cap"})
    expected = {(*key, comparison) for key in cases for comparison in ("teacher", "student")}
    missing = sorted(expected - set(contrast_map))
    cohorts = {}
    for cohort in COHORTS:
        cohort_cases = [case for case in cases.values() if case.get("cohort") == cohort]
        by_split = {}
        for split in ("training", "heldout"):
            subset = [case for case in cohort_cases if case.get("split") == split]
            comparisons = {}
            for comparison in ("teacher", "student"):
                rows = [contrast_map[(*identity(case), comparison)] for case in subset if (*identity(case), comparison) in contrast_map]
                effects = [row["derived_interval"]["estimate"] for row in rows]
                comparisons[comparison] = {"valid_contrasts": len(rows), "planned_case_count": len(subset),
                    "conclusions": dict(Counter(row["derived_interval"]["conclusion"] for row in rows)),
                    "positive_point_estimates": sum(x > 0 for x in effects), "zero_point_estimates": sum(x == 0 for x in effects),
                    "negative_point_estimates": sum(x < 0 for x in effects),
                    "mean_effect_descriptive_only": math.fsum(effects) / len(effects) if effects else None}
            by_split[split] = {"cases": len(subset), "comparisons": comparisons}
        cohorts[cohort] = {"cases": len(cohort_cases), "primary_comparison": "teacher" if cohort == "teacher_correction" else "student", "by_source_split": by_split}
    moments = []
    for key, case in sorted(cases.items()):
        moment = case_learning(case)
        moment["contrasts"] = {comparison: contrast_map[(*key, comparison)]["derived_interval"]
                                for comparison in ("teacher", "student") if (*key, comparison) in contrast_map}
        moments.append(moment)
    complete = not errors and not missing
    report = {"format": "lorcana-learning-chain-report/1", "status": "complete" if complete else "incomplete_or_invalid",
              "evaluation_only": True, "deck_mutations": False, "deck_search": False,
              "promotion": False, "automatic_long_run": False, "training_data_written": False,
              "family": {"max_contrasts": MAX_CONTRASTS, "planned_pairs_per_contrast": PLANNED_PAIRS, "family_alpha": FAMILY_ALPHA,
                         "alpha_per_contrast": FAMILY_ALPHA / MAX_CONTRASTS, "single_final_inferential_look": True},
              "audit": {field: audit.get(field) for field in ("records", "games", "all_cnr_exactly_joined", "canonical_observation_mismatches",
                         "missing_move_features", "played_mapping_errors", "outcome_sign_errors", "ambiguous_record_count", "truncated_record_count",
                         "certified_guard_records", "ordinary_or_unknown_guard_records", "ink_pairs")},
              "source_provenance": audit.get("provenance"), "fitting_metrics": fit,
              "selection": {field: native.get(field) for field in ("searched_candidates", "selected_cases", "selected_teacher_corrections", "selected_regression_controls",
                            "teacher_deployed_disagreements", "disagreements_with_unresolved_teacher_alias", "shortfalls_per_pair", "cases_per_pair", "controls_per_pair")},
              "source_split_candidate_counts": dict(candidate_counts), "historical_guard_labels_in_candidates": dict(source_guard),
              "deployed_guard_counts": {key: dict(value) for key, value in guard_counts.items()},
              "cohorts": cohorts, "valid_contrasts": len(contrast_map), "expected_contrasts": len(expected),
              "missing_contrasts": [{"game": g, "ply": p, "comparison": c} for g, p, c in missing],
              "errors": errors, "moments": moments, "input_sha256": source_files, "script_sha256": digest(__file__),
              "serialization_provenance": {"rule": ROUNDTRIP_RULE,
                  "accepted_float_roundtrip_count": sum(len(row.get("derived_interval", {}).get("source_case_comparison", {}).get("accepted_float_roundtrips", [])) for row in derived),
                  "accepted_float_roundtrips": [{"game": row.get("game"), "ply": row.get("ply"), "comparison": row.get("comparison"), **change}
                      for row in derived for change in row.get("derived_interval", {}).get("source_case_comparison", {}).get("accepted_float_roundtrips", [])],
                  "native_outcomes_unchanged": True, "reason": "serde_json finite f64 parse/reserialization changes up to one ULP in copied source metadata"},
              "interpretation": ["All outcomes, zero effects, regressions and failed cases are retained; case choice preceded continuation outcomes.",
                  "Lower CE, higher teacher probability or a changed choice alone do not establish stronger gameplay.",
                  "Positive and negative conclusions require a simultaneous interval excluding zero; other cases remain unresolved.",
                  "Continuation results measure forced choices followed by frozen G8, not optimal-play value or general tournament strength.",
                  "Training/heldout here is the original game-pair hash split, not the three withheld final ink-pair benchmark.",
                  "No branch outcomes or heldout positions are exported as training records; no automatic repair or promotion is authorized."]}
    return report, derived


def dashboard(report):
    """Small stable adapter contract; raw analysis stays in the full report."""
    def metric(label, value, unit, scope):
        return {"label": label, "value": value, "unit": unit, "scope": scope}
    teacher_rows, deployment_rows = [], []
    positive = negative = unresolved = 0
    for split in ("training", "heldout"):
        correction = report["cohorts"]["teacher_correction"]["by_source_split"][split]
        for comparison, block in correction["comparisons"].items():
            destination = teacher_rows if comparison == "teacher" else deployment_rows
            destination.append(metric("Valid paired contrasts", block["valid_contrasts"], "contrasts", split + "/teacher_correction/" + comparison))
            destination.append(metric("Positive simultaneous interval", block["conclusions"].get("positive", 0), "contrasts", split + "/teacher_correction/" + comparison))
            destination.append(metric("Negative simultaneous interval", block["conclusions"].get("negative", 0), "contrasts", split + "/teacher_correction/" + comparison))
            if comparison == "teacher":
                positive += block["conclusions"].get("positive", 0)
                negative += block["conclusions"].get("negative", 0)
                unresolved += block["conclusions"].get("unresolved", 0)
        regression = report["cohorts"]["regression_control"]["by_source_split"][split]["comparisons"]["student"]
        deployment_rows.append(metric("Regression controls with negative simultaneous interval", regression["conclusions"].get("negative", 0), "contrasts", split + "/regression_control/student"))
    fit_rows = []
    if report["fitting_metrics"]:
        for split in ("training", "heldout"):
            for scope in SCOPES:
                block = report["fitting_metrics"][split][scope]
                delta = block["candidate_minus_baseline"]
                fit_rows.extend([metric("Audited decisions", block["baseline"]["records"], "decisions", split + "/" + scope),
                                 metric("Cross-entropy change", delta["mean_ce"], "CE", split + "/" + scope),
                                 metric("Teacher-max probability change", 100 * delta["mean_teacher_max_mass"], "percentage_points", split + "/" + scope),
                                 metric("Tie-fair agreement change", 100 * delta["mean_tie_correct_agreement"], "percentage_points", split + "/" + scope)])
    status = report["status"]
    return {"format": "lorcana-learning-chain-report/1", "updated_at": datetime.now(timezone.utc).isoformat(),
            "status": status, "evaluation_only": True, "promotion": False, "deck_mutations": False,
            "valid_contrasts": report["valid_contrasts"], "expected_contrasts": report["expected_contrasts"],
            "errors": report["errors"], "missing_contrasts": report["missing_contrasts"],
            "links": {
                "teacher_correction_quality": {"status": status, "summary": f"Original teacher alternatives: {positive} positive, {negative} negative and {unresolved} unresolved simultaneous intervals on correction cases. All use frozen G8 continuations.", "metrics": teacher_rows},
                "exact_network_fit": {"status": "complete" if report["fitting_metrics"] is not None else "incomplete_or_invalid", "summary": "Exact saved half-precision targets and reconstructed full-action tensors, separately on training and pair-heldout records. Better target fit alone is not better gameplay.", "metrics": fit_rows},
                "deployed_search": {"status": status, "summary": "Student-versus-G8 interventions retain regressions and unchanged actions. Guard overrides are distinguished from ordinary search; a changed move alone earns no improvement claim.", "metrics": deployment_rows}},
            "cases": report["moments"], "deployed_guard_counts": report["deployed_guard_counts"],
            "audit": report["audit"], "family": report["family"], "script_sha256": report["script_sha256"]}


def percentage(value):
    return "n/a" if value is None else f"{100 * value:+.2f} pp"


def markdown(report):
    lines = ["# Air learning-chain diagnosis", "", "Status: **" + report["status"] + "**. Evaluation only; G8 remains accepted and deck mutations remain off.", "",
             f"Audited {report['audit'].get('records')} saved decisions from {report['audit'].get('games')} games. "
             f"Valid contrasts: {report['valid_contrasts']}/{report['expected_contrasts']}; "
             f"the simultaneous family stays fixed at {MAX_CONTRASTS}, with {PLANNED_PAIRS} paired continuations each.", ""]
    if report["fitting_metrics"]:
        lines.extend(["## Exact teacher-target fitting", "", "Candidate minus G8; lower CE is better target fit. Probability and agreement changes are percentage points. These are not win-rate gains.", "",
                      "| Source split | Tensor/action scope | Decisions | CE change | Teacher-max probability change | Tie-fair agreement change |",
                      "|---|---|---:|---:|---:|---:|"])
        for split in ("training", "heldout"):
            for scope in SCOPES:
                row = report["fitting_metrics"][split][scope]
                delta = row["candidate_minus_baseline"]
                lines.append(f"| {split} | {scope} | {row['baseline']['records']} | {delta['mean_ce']:+.6f} | {percentage(delta['mean_teacher_max_mass'])} | {percentage(delta['mean_tie_correct_agreement'])} |")
    lines.extend(["", "## Paired gameplay interventions", "", "Teacher corrections and regression controls are separate. Descriptive means are not pooled inferential claims.", "",
                  "| Cohort | Source split | Forced alternative | Valid/planned | Positive interval | Negative interval | Unresolved | Same action | Mean effect |",
                  "|---|---|---|---:|---:|---:|---:|---:|---:|"])
    for cohort, block in report["cohorts"].items():
        for split, rows in block["by_source_split"].items():
            for comparison, row in rows["comparisons"].items():
                counts = row["conclusions"]
                lines.append(f"| {cohort} | {split} | {comparison} | {row['valid_contrasts']}/{row['planned_case_count']} | {counts.get('positive',0)} | {counts.get('negative',0)} | {counts.get('unresolved',0)} | {counts.get('equivalent_actions',0)} | {percentage(row['mean_effect_descriptive_only'])} |")
    lines.extend(["", "## Guard and search", "", "A guard record counts as an actual override only when its original and selected indices differ. A certified win already chosen by search is reported separately.", "",
                  "```json", json.dumps(report["deployed_guard_counts"], indent=2, sort_keys=True), "```", "", "## Every selected position", "",
                  "| Game/ply | Cohort / source split | G8 choice | Student choice | Forced teacher effect | Forced student effect |", "|---|---|---|---|---|---|"])
    def effect(row):
        if not row:
            return "missing / invalid"
        lo, hi = row["interval95"]
        return f"{percentage(row['estimate'])} [{100*lo:+.2f}, {100*hi:+.2f}] · {row['conclusion']}"
    def label(value):
        return str(value or "n/a").replace("|", "\\|").replace("\n", " ")
    for moment in report["moments"]:
        lines.append(f"| {moment['game']}/{moment['ply']} | {moment['cohort']} / {moment['split']} | {label(moment['baseline_label'])} | {label(moment['student_label'])} | {effect(moment['contrasts'].get('teacher'))} | {effect(moment['contrasts'].get('student'))} |")
    lines.extend(["", "## Serialization provenance", "", ROUNDTRIP_RULE,
                  "Accepted metadata roundtrips: " + str(report.get("serialization_provenance", {}).get("accepted_float_roundtrip_count", 0)) + ". Every accepted path and before/after value is in summary.json and contrasts.jsonl.",
                  "", "## Errors and coverage gaps", "", "```json", json.dumps({"errors": report["errors"], "missing_contrasts": report["missing_contrasts"], "per_pair_shortfalls": report["selection"].get("shortfalls_per_pair")}, indent=2), "```", "", "## Interpretation", ""])
    lines.extend("- " + sentence for sentence in report["interpretation"])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--branches", type=Path, action="append", default=[])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--dashboard-dir", type=Path, help="Optional directory for atomic chain-summary.json publication")
    args = parser.parse_args()
    if args.out.exists():
        raise ValueError("Report must be a new directory; never overwrite evidence")
    report, derived = build_report(args.trace, args.branches)
    args.out.mkdir(parents=True)
    (args.out / "EVAL_ONLY").write_text("Reporting and intervention evidence only; not training data.\n")
    (args.out / "summary.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    (args.out / "REPORT.md").write_text(markdown(report))
    (args.out / "contrasts.jsonl").write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in derived))
    compact = dashboard(report)
    (args.out / "chain-summary.json").write_text(json.dumps(compact, indent=2, sort_keys=True) + "\n")
    if args.dashboard_dir:
        args.dashboard_dir.mkdir(parents=True, exist_ok=True)
        destination = args.dashboard_dir / "chain-summary.json"
        temporary = args.dashboard_dir / "chain-summary.json.tmp"
        temporary.write_text(json.dumps(compact, indent=2, sort_keys=True) + "\n")
        temporary.replace(destination)
    print(json.dumps({"status": report["status"], "valid_contrasts": report["valid_contrasts"],
                      "expected_contrasts": report["expected_contrasts"], "errors": len(report["errors"]), "out": str(args.out)}))
    return 0 if report["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
