#!/usr/bin/env python3
"""Bounded frozen-G8 on-policy collection or explicit three-child aggregation.

No policy update, new hypothesis, deck mutation, game launch on import, or
checkpoint promotion. Tests are embedded so this single source can be pinned:
invoke --self-test on the Air. A collection batch requires the independently
confirmed teacher; the earlier 384-game diagnostic remains a non-pass.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import time

LAB = Path("/Users/alexhevier/Downloads/brain/lorcana-lab")
ROOT = LAB / "planner/runs/air-learning-chain-20261127"
OLD = LAB / "planner/runs/meta-learning-repair-20261127"
BINARY = ROOT / "bin/az_onpolicy_teacher-v1"
G8 = OLD / "assets/g8/net-008.json"
ENCODER = OLD / "assets/encoder.json"
DATA = ROOT / "outputs/onpolicy-data-001"
EVIDENCE = ROOT / "outputs/onpolicy-collection-check-001"
CHECKS_MARKER = ROOT / "outputs/onpolicy-wrapper-checks-001/result.json"
TOTAL_GAMES = 288
BATCH_GAMES = 96
SEED_FIRST = 96_640_000_000
CN_FORMAT = "lorcana-cardnet-records/5"
WITHHELD = {"Amber/Sapphire", "Amethyst/Emerald", "Ruby/Steel"}
SUM_FIELDS = ("games", "expected_games", "completed", "verified_games", "verify_failed", "errors", "unfinished", "missing_games",
              "decisions", "excluded_singlelegal", "excluded_value_mulligan", "student_teacher_disagreements", "student_guard_overrides", "teacher_guard_overrides")
NATIVE_RUN = "lorcana-cardnet-onpolicy-teacher-data/1"
NATIVE_SUMMARY = "lorcana-cardnet-onpolicy-teacher-summary/1"


def load(path):
    return json.loads(Path(path).read_text())


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_new(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")


def rows(path):
    with Path(path).open() as stream:
        return [json.loads(line) for line in stream if line.strip()]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def validate_wrapper_checks(marker, required_paths):
    require(marker.get("format") == "lorcana-onpolicy-wrapper-checks/1" and marker.get("complete") is True,
            "Wrapper/native checks did not complete successfully")
    files, checks = marker.get("files"), marker.get("checks")
    require(isinstance(files, dict) and bool(files) and isinstance(checks, list) and bool(checks),
            "Wrapper-check marker lacks frozen files or completed checks")
    require(all(isinstance(check, dict) and isinstance(check.get("name"), str) and bool(check["name"])
                and type(check.get("returncode")) is int and check["returncode"] == 0 for check in checks),
            "At least one required wrapper/native check failed")
    canonical_files = set()
    for name, expected in files.items():
        path = Path(name)
        require(path.is_absolute() and path.is_file() and isinstance(expected, str) and sha(path) == expected,
                "Checked wrapper/native input changed: " + name)
        canonical_files.add(path.resolve())
    require({Path(path).resolve() for path in required_paths} <= canonical_files,
            "Checks must pin the current data wrapper and native collector")
    return {"complete": True, "files": files, "checks": checks}


def check_wrapper_prerequisites():
    result = validate_wrapper_checks(load(CHECKS_MARKER), [Path(__file__).resolve(), BINARY])
    return {"marker": str(CHECKS_MARKER), "marker_sha256": sha(CHECKS_MARKER), **result}


def teacher_permission(previous, confirmation):
    require(previous.get("format") == "lorcana-G8-depth-teacher-diagnostic/1"
            and previous.get("valid") is True and previous.get("games") == 384,
            "The preserved original 384-game diagnostic is required")
    require(finite(previous.get("score")) and finite(previous.get("lower")), "Original diagnostic lacks finite results")
    require(not (previous["score"] >= .52 and previous["lower"] > .5),
            "Original diagnostic no longer matches its preserved non-pass")
    require(confirmation.get("format") == "lorcana-G8-depth-teacher-confirmation/1"
            and confirmation.get("valid") is True and confirmation.get("games") == 1152
            and confirmation.get("expected_games") == 1152 and confirmation.get("clusters") == 288
            and confirmation.get("cluster_sizes") == [4] and confirmation.get("invalid_rows") == 0,
            "Independent confirmation must complete all 1152 games and four cells per deal")
    require(finite(confirmation.get("score")) and finite(confirmation.get("lower"))
            and .52 <= confirmation["score"] <= 1 and .5 < confirmation["lower"] <= 1,
            "Independent teacher confirmation does not pass its ordinary paired95 criterion")
    require(confirmation.get("qualifies_for_collection") is True
            and confirmation.get("previous_diagnostic_games") == 384
            and confirmation.get("previous_diagnostic_not_pooled") is True,
            "Confirmation must independently qualify; earlier diagnostic cannot be pooled")
    summary = confirmation.get("summary", {})
    require(summary.get("games") == 1152 and summary.get("errors") == 0 and summary.get("unfinished") == 0
            and summary.get("verify", {}).get("checked") == 1152 and summary.get("verify", {}).get("failed") == [],
            "Independent teacher confirmation contains missing games, engine or replay failures")
    return {"format": "lorcana-onpolicy-teacher-prerequisite/1", "previous_games": 384,
            "previous_score": previous["score"], "previous_ordinary95_lower": previous["lower"],
            "previous_result": "did_not_pass", "confirmation_games": 1152,
            "confirmation_score": confirmation["score"], "confirmation_ordinary95_lower": confirmation["lower"],
            "independent_confirmation_passed": True, "results_pooled": False,
            "student_promoted": False, "automatic_long_run": False}


def check_teacher_prerequisites():
    # Missing or inconclusive confirmation fails before any output/game starts.
    previous_path = ROOT / "outputs/teacher-depth-check-001/score.json"
    confirmation_path = ROOT / "outputs/teacher-depth-confirmation-check-001/score.json"
    result = teacher_permission(load(previous_path), load(confirmation_path))
    evidence = ROOT / "outputs/teacher-depth-confirmation-check-001"
    command = load(evidence / "command.json")
    require(command.get("games") == 1152 and command.get("deal_clusters") == 288,
            "Confirmation command does not match the frozen independent sample")
    inputs = command.get("inputs")
    require(isinstance(inputs, dict) and inputs, "Missing confirmation frozen-input manifest")
    required = {str(ROOT / "TEACHER_CONFIRMATION.md"), str(ROOT / "ONPOLICY_REPAIR.md"),
                str(G8), str(G8.with_suffix(".bin")), str(ENCODER), str(ENCODER.with_suffix(".bin"))}
    require(required <= set(inputs), "Confirmation manifest lacks required protocol/model identities")
    for name, expected in inputs.items():
        require(sha(name) == expected, "Confirmation frozen input changed: " + name)
    tasks = ROOT / "teacher-depth-confirmation/tasks.jsonl"
    confirmation = load(confirmation_path)
    require(confirmation.get("task_sha256") == sha(tasks), "Confirmation task fingerprint differs")
    native_dir = ROOT / "outputs/teacher-depth-confirmation-001"
    native = load(native_dir / "run.json")
    native_summary = load(native_dir / "summary.json")
    require(native.get("games") == 1152 and native.get("verify") is True
            and native.get("tasks_sha256") == sha(tasks), "Native confirmation run identity differs")
    require(native_summary == confirmation.get("summary"), "Confirmation score/native summary differ")
    az = native.get("settings", {}).get("az", {})
    require(az.get("sims") == 64 and az.get("cpuct") == .75 and az.get("fpu") == 0.20000000298023224
            and az.get("noise") is False and az.get("immediate_win_guard") == {
                "enabled": True, "version": "certified-winning-turn/2", "max_nodes": 1024, "max_depth": 32},
            "Confirmation search/guard settings differ")
    expected_scorer = {"net_sha256": sha(G8), "bin_sha256": sha(G8.with_suffix(".bin")), "encoder_sha256": sha(ENCODER)}
    for side, sims in (("a", 1024), ("b", 64)):
        value = native.get("sides", {}).get(side, {})
        require(value.get("sims") == sims and value.get("kind") == "az" and value.get("redeal") == "known"
                and value.get("redeals") == 1 and value.get("gumbel") == 0 and value.get("mulligan") == "value:4,4,32",
                "Confirmation teacher/student settings differ")
        for key in ("scorer", "value_scorer", "mulligan_scorer"):
            require(all(value.get(key, {}).get(k) == v for k, v in expected_scorer.items()),
                    "Confirmation scorer model differs")
    result["inputs"] = {str(path): sha(path) for path in [previous_path, confirmation_path, evidence / "command.json",
                         native_dir / "run.json", native_dir / "summary.json", ROOT / "TEACHER_CONFIRMATION.md", ROOT / "ONPOLICY_REPAIR.md"]}
    result["confirmation_input_manifest"] = inputs
    return result


def validate_task_partition(full, batches, bank):
    allowed = {deck["name"]: (deck["ink_pair"], deck["cards"]) for deck in bank["decks"]}
    pairs = {value[0] for value in allowed.values()}
    require(len(pairs) == 12 and not pairs & WITHHELD, "Source bank must contain exactly twelve permitted training pairs")
    require(len(full) == TOTAL_GAMES and len(batches) == 3 and all(len(batch) == BATCH_GAMES for batch in batches),
            "Expected three exact96-task partitions of the288-game schedule")
    require([task for batch in batches for task in batch] == full, "Batch schedules changed original task/deck/setup order or content")
    seen, pair_counts, starts = set(), Counter(), {}
    for task in full:
        game, pair, start = task.get("game"), task.get("pair"), task.get("start")
        require(type(game) is int and type(pair) is int and type(start) is int and start in (0, 1)
                and game == 2 * pair + start and task.get("seed") == pair,
                "Game IDs, paired seeds and starts must retain exact frozen identity")
        require(game not in seen, "Duplicate training game ID")
        seen.add(game)
        starts.setdefault(pair, set()).add(start)
        require(SEED_FIRST <= pair < SEED_FIRST + 144, "Training game escaped declared seed block")
        deal = task.get("deal", {})
        require(deal.get("role") == "training", "Only newly generated training tasks may be collected")
        require(task.get("opening") == "mulligan" and task.get("setup", {}).get("starting") == start,
                "Frozen opening/setup starting player changed")
        for side in (0, 1):
            name = deal["decks"][side]
            require(name in allowed and allowed[name] == (deal["ink_pairs"][side], task["decks"][side]),
                    "A task mutated or substituted a provided source deck")
            require(len(task["decks"][side]) == 60, "Only unchanged60-card provided decks are authorized")
            pair_counts[deal["ink_pairs"][side]] += 1
    require(set(starts) == set(range(SEED_FIRST, SEED_FIRST + 144)) and all(value == {0, 1} for value in starts.values()),
            "Every frozen deal needs both exact starting-player cells")
    require(set(pair_counts) == pairs and set(pair_counts.values()) == {48}, "All twelve training pairs must retain equal exposure")
    return {task["game"]: task for task in full}


def frozen_tasks():
    bank = OLD / "data/bank-train.json"
    original_manifest = load(OLD / "input-manifest.json")
    matches = [row for row in original_manifest.get("files", []) if row.get("file") == "data/bank-train.json"]
    require(len(matches) == 1 and sha(bank) == matches[0]["sha256"], "Provided training bank differs from its frozen original")
    task_dir = ROOT / "onpolicy-training"
    full = rows(task_dir / "tasks.jsonl")
    batches = [rows(task_dir / f"batch-{n:03}.jsonl") for n in range(1, 4)]
    lookup = validate_task_partition(full, batches, load(bank))
    manifest = load(task_dir / "manifest.json")
    require(manifest.get("sha256") == sha(task_dir / "tasks.jsonl") and manifest.get("role") == "training"
            and manifest.get("tasks") == TOTAL_GAMES and manifest.get("deck_mutations") is False,
            "On-policy task manifest differs from frozen training schedule")
    return full, batches, lookup


def expected_command(batch):
    return [str(BINARY), "--tasks", str(ROOT / f"onpolicy-training/batch-{batch:03}.jsonl"),
            "--net", str(G8), "--encoder", str(ENCODER), "--out", str(DATA / f"batch-{batch:03}"),
            "--workers", "4", "--max-plies", "3000"]


def check_role(value, sims):
    require(isinstance(value, dict) and value.get("sims") == sims and value.get("cpuct") == .75
            and value.get("fpu") == 0.20000000298023224 and value.get("redeal") == "known"
            and value.get("hidden_worlds") == 1 and value.get("noise") is False and value.get("temperature_moves") == 0
            and value.get("fast_sims") == 0 and value.get("full_prob") == 1.0 and value.get("mulligan") == "value:4,4,32"
            and value.get("critic") == "same frozen G8 checkpoint" and value.get("opening") == "same frozen G8 checkpoint"
            and value.get("guard") == {"enabled": True, "version": "certified-winning-turn/2", "max_nodes": 1024, "max_depth": 32},
            "Native role configuration differs from frozen behavior64/teacher1024")


def check_counts(summary, expected):
    require(summary.get("valid") is True, "Native collection is not valid")
    for key in ("games", "expected_games", "completed", "verified_games"):
        require(type(summary.get(key)) is int and summary[key] == expected, "Incomplete native count: " + key)
    for key in ("verify_failed", "errors", "unfinished", "missing_games"):
        require(type(summary.get(key)) is int and summary[key] == 0, "Native error or missing count: " + key)
    for key in SUM_FIELDS:
        require(type(summary.get(key)) is int and summary[key] >= 0, "Missing/noninteger native counter: " + key)


class Cursor:
    def __init__(self, data):
        self.data, self.position = data, 0

    def take(self, count):
        require(count >= 0 and self.position + count <= len(self.data), "Truncated CNR payload")
        value = self.data[self.position:self.position + count]
        self.position += count
        return value

    def u8(self):
        return self.take(1)[0]

    def u16(self):
        return struct.unpack("<H", self.take(2))[0]

    def sparse(self, limit=None):
        last = -1
        for _ in range(self.u16()):
            index = self.u16()
            value = struct.unpack("<e", self.take(2))[0]
            require(index > last and (limit is None or index < limit) and math.isfinite(value), "Invalid CNR sparse entry")
            last = index


def inspect_payload(payload):
    c = Cursor(payload)
    game, ply, mover, legal, root_value, z, played, origin = struct.unpack("<QIBHffHB", c.take(26))
    require(mover in (0, 1) and legal > 1 and 0 <= played < legal and origin == 0
            and math.isfinite(root_value) and z in (-1, 0, 1), "Invalid on-policy CNR identity/outcome/action header")
    c.sparse(c.u16())
    for _ in range(c.u16()):
        c.take(5)  # card, mine, location
        c.take(2 * c.u16())
        c.sparse()
    for _ in range(5):  # native format5 N_ZONES
        c.take(3 * c.u16())
    c.take(7 * c.u16())  # known cards
    c.take(11 * c.u16())  # pending abilities
    resolving = c.u8()
    require(resolving in (0, 1), "Invalid CNR resolving marker")
    if resolving:
        c.take(11)
    c.take(6 * c.u16())  # ordered/role-aware picks
    moves = c.u16()
    require(moves == legal, "CNR action list was capped or lost a legal action")
    visits = 0
    for _ in range(moves):
        c.take(15)  # kind,5 card slots,actor,target
        visits += c.u16()
        c.sparse(c.u16())
    require(visits > 0 and c.position == len(payload), "CNR has no positive teacher target or contains trailing data")
    return {"game": game, "ply": ply, "mover": mover, "legal": legal, "played_row": played,
            "root_value_teacher_estimate": root_value, "z_actual_student_outcome": z}


def inspect_cnr(path, game_rows, seen_records):
    count = 0
    file_hash = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while True:
            prefix = stream.read(4)
            if not prefix:
                break
            require(len(prefix) == 4, "Truncated CNR length prefix")
            size = struct.unpack("<I", prefix)[0]
            require(26 <= size <= 64 * 1024 * 1024, "Invalid CNR payload size")
            payload = stream.read(size)
            require(len(payload) == size, "Truncated CNR payload bytes")
            file_hash.update(prefix)
            file_hash.update(payload)
            row = inspect_payload(payload)
            key = row["game"], row["ply"]
            require(key not in seen_records and row["game"] in game_rows, "Duplicate or unexpected CNR game/ply")
            source = game_rows[row["game"]]
            decisions = source["onpolicy_teacher"]["per_ply"]
            require(row["ply"] < len(decisions), "CNR ply outside actual behavior trajectory")
            decision = decisions[row["ply"]]
            require(decision.get("recorded") is True and decision.get("searched_policy_eligible") is True
                    and row["mover"] == decision.get("mover") and row["legal"] == decision.get("legal"),
                    "CNR identity differs from eligible actual student pre-action state")
            winner = source.get("winner")
            expected_z = 0 if winner is None else 1 if winner == row["mover"] else -1
            require(row["z_actual_student_outcome"] == expected_z, "CNR z is not actual student-game outcome")
            seen_records.add(key)
            count += 1
    return {"path": str(Path(path).resolve()), "records": count, "sha256": file_hash.hexdigest()}


def validate_game(game, task, behavior, teacher, checkpoint):
    for key in ("game", "pair", "seed", "start", "decks", "deck_kinds", "opening"):
        require(game.get(key) == task.get(key), "Actual behavior game changed frozen task field: " + key)
    for key, value in task.get("setup", {}).items():
        require(game.get("setup", {}).get(key) == value, "Actual game changed frozen setup field: " + key)
    require(game.get("status") in ("completed", "draw") and game.get("verified") is True and game.get("recorded") is True,
            "Actual student game is incomplete or unverified")
    moves, owner = game.get("moves"), game.get("onpolicy_teacher", {})
    require(isinstance(moves, list) and len(moves) == game.get("plies") and len(moves) <= 3000,
            "Invalid actual student trajectory length")
    require(owner.get("version") == 1 and owner.get("student") == behavior and owner.get("teacher") == teacher
            and owner.get("checkpoint_bin_sha256") == checkpoint.get("bin_sha256")
            and owner.get("labels_are_full_legal") is True and owner.get("played_is_actual_student") is True
            and owner.get("teacher_never_advances_game") is True, "Trajectory owner/teacher/full-action provenance differs")
    per_ply = owner.get("per_ply")
    require(isinstance(per_ply, list) and len(per_ply) == len(moves), "Missing actual pre-action decisions")
    eligible = set()
    counters = Counter()
    for ply, decision in enumerate(per_ply):
        require(decision.get("ply") == ply and decision.get("student_move") == moves[ply]
                and type(moves[ply]) is int and 0 <= moves[ply] < decision.get("legal", 0),
                "Actual game advances a different action than the stored student choice")
        if decision.get("searched_policy_eligible") is True:
            require(decision.get("recorded") is True and decision.get("exclusion") is None and decision.get("legal", 0) > 1,
                    "Eligible teacher label missing or improperly excluded")
            eligible.add((game["game"], ply))
            counters["eligible_records"] += 1
            counters["deployed_student_teacher_disagreements"] += decision.get("student_move") != decision.get("teacher_move")
        else:
            require(decision.get("recorded") is False and decision.get("exclusion") in
                    ("value_mulligan_no_policy_record", "single_legal_action_no_policy_record"),
                    "Unexplained missing policy label")
        counters["excluded_singlelegal"] += decision.get("legal", 0) <= 1
        counters["excluded_value_mulligan"] += decision.get("exclusion") == "value_mulligan_no_policy_record"
        for role, field in (("student", "student_guard_overrides"), ("teacher", "teacher_guard_overrides")):
            proof = decision.get(role + "_guard")
            if proof is not None:
                require(isinstance(proof, dict) and type(proof.get("original_pick")) is int and type(proof.get("selected_pick")) is int,
                        "Malformed guard proof")
                counters[field] += proof["original_pick"] != proof["selected_pick"]
    require(game.get("decisions") == len(eligible), "Game policy count differs from eligible pre-action positions")
    for key in ("eligible_records", "excluded_singlelegal", "excluded_value_mulligan", "deployed_student_teacher_disagreements",
                "student_guard_overrides", "teacher_guard_overrides"):
        require(owner.get(key) == counters[key], "Game counter differs from actual per-ply evidence: " + key)
    return eligible


def validate_child(directory, tasks, command, expected_checkpoint=None):
    directory = Path(directory)
    run, summary = load(directory / "run.json"), load(directory / "summary.json")
    require(run.get("format") == NATIVE_RUN and summary.get("format") == NATIVE_SUMMARY, "Unexpected native collection format")
    require(run.get("training_data") is True and run.get("policy_updates") == 0 and run.get("deck_mutations") is False
            and run.get("deck_search") is False and run.get("automatic_long_run") is False and run.get("verify") is True
            and run.get("max_plies") == 3000 and run.get("workers") == 4 and run.get("cnr_format") == CN_FORMAT,
            "Native run escaped frozen bounded data-only scope")
    require(run.get("command") == command and run.get("games") == len(tasks), "Native command or task count changed")
    task_path = Path(command[command.index("--tasks") + 1])
    require(run.get("tasks") == str(task_path) and run.get("tasks_sha256") == sha(task_path), "Native task fingerprint differs")
    check_counts(summary, len(tasks))
    check_role(run.get("behavior"), 64)
    check_role(run.get("teacher"), 1024)
    checkpoint = run.get("checkpoint", {})
    require(checkpoint.get("net") == str(G8) and checkpoint.get("header_sha256") == sha(G8)
            and checkpoint.get("bin_sha256") == sha(G8.with_suffix(".bin")) and checkpoint.get("encoder") == str(ENCODER)
            and checkpoint.get("encoder_sha256") == sha(ENCODER), "Native collection checkpoint differs from frozen G8")
    if expected_checkpoint is not None:
        require(checkpoint == expected_checkpoint, "Child checkpoint/encoder/schema identity differs")
    for key in ("checkpoint", "behavior", "teacher"):
        require(summary.get(key) == run.get(key), "Native summary/run configuration differs: " + key)
    expected_games = {task["game"]: task for task in tasks}
    game_rows, eligible = {}, set()
    game_files = sorted(directory.glob("games-*.jsonl"))
    require(len(game_files) == 4, "Expected four native game shards")
    game_fingerprints = []
    for path in game_files:
        for game in rows(path):
            game_id = game.get("game")
            require(game_id in expected_games and game_id not in game_rows, "Duplicate or unexpected actual student game")
            eligible.update(validate_game(game, expected_games[game_id], run["behavior"], run["teacher"], checkpoint))
            game_rows[game_id] = game
        game_fingerprints.append({"path": str(path.resolve()), "sha256": sha(path)})
    require(set(game_rows) == set(expected_games), "Missing completed actual student games")
    paths = sorted(directory.glob("obs-*.cnr"))
    require(len(paths) == 4, "Expected four full-action native CNR shards")
    seen_records = set()
    actual_files = [inspect_cnr(path, game_rows, seen_records) for path in paths]
    declared = summary.get("record_files")
    require(isinstance(declared, list) and len(declared) == 4, "Native summary omits CNR shard identities")
    require({item["path"]: item for item in declared} == {item["path"]: item for item in actual_files},
            "Native CNR hash/count/path declaration differs from complete files")
    require(seen_records == eligible and sum(item["records"] for item in actual_files) == summary.get("decisions"),
            "CNR file union differs from every eligible actual pre-action state")
    mapping = {"excluded_singlelegal": "excluded_singlelegal", "excluded_value_mulligan": "excluded_value_mulligan",
               "student_teacher_disagreements": "deployed_student_teacher_disagreements",
               "student_guard_overrides": "student_guard_overrides", "teacher_guard_overrides": "teacher_guard_overrides"}
    for output, field in mapping.items():
        require(summary.get(output) == sum(row["onpolicy_teacher"][field] for row in game_rows.values()), "Native summary counter differs: " + output)
    return {"run": run, "summary": summary, "record_files": actual_files, "game_ids": set(game_rows),
            "validation": {"format": "lorcana-onpolicy-child-validation/1", "directory": str(directory.resolve()),
                           "run_sha256": sha(directory / "run.json"), "summary_sha256": sha(directory / "summary.json"),
                           "command": command, "games": len(game_rows), "records": len(seen_records), "game_files": game_fingerprints,
                           "record_files": actual_files, "all_expected_game_ids_exact": True,
                           "all_eligible_game_ply_records_exact": True, "all_cnr_actions_retained": True,
                           "z_from_actual_student_outcome": True, "no_policy_updates": True}}


def input_fingerprints():
    paths = [Path(__file__).resolve(), ROOT / "ONPOLICY_REPAIR.md", ROOT / "TEACHER_CONFIRMATION.md", BINARY,
             G8, G8.with_suffix(".bin"), ENCODER, ENCODER.with_suffix(".bin"), OLD / "data/bank-train.json",
             OLD / "input-manifest.json", ROOT / "onpolicy-training/manifest.json", ROOT / "onpolicy-training/tasks.jsonl", CHECKS_MARKER]
    paths += [ROOT / f"onpolicy-training/batch-{batch:03}.jsonl" for batch in range(1, 4)]
    return {str(path): sha(path) for path in paths}


def collect(batch):
    wrapper_checks = check_wrapper_prerequisites()
    prerequisite = check_teacher_prerequisites()
    full, batches, _ = frozen_tasks()
    before = input_fingerprints()
    command = expected_command(batch)
    evidence = EVIDENCE / f"batch-{batch:03}"
    evidence.mkdir(parents=True, exist_ok=False)
    write_new(evidence / "command.json", {"argv": command, "inputs": before, "teacher_prerequisite": prerequisite,
              "wrapper_checks": wrapper_checks, "training_data": True, "policy_updates": 0, "deck_mutations": False, "deck_search": False,
              "max_seconds": 1720, "started_epoch": time.time()})
    print(json.dumps({"event": "onpolicy_data_started", "batch": batch, "games": BATCH_GAMES}), flush=True)
    with (evidence / "native.log").open("xb") as stream:
        subprocess.run(command, cwd=LAB, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                       timeout=1720, check=True)
    require(input_fingerprints() == before, "Frozen on-policy collection input changed during native job")
    result = validate_child(DATA / f"batch-{batch:03}", batches[batch - 1], command)
    write_new(evidence / "validation.json", {**result["validation"], "teacher_prerequisite": prerequisite,
              "finished_epoch": time.time(), "frozen_inputs_unchanged": True})
    print(json.dumps({"event": "onpolicy_data_verified", "batch": batch, "games": BATCH_GAMES,
                      "records": result["summary"]["decisions"], "policy_updates": 0}), flush=True)


def aggregate():
    wrapper_checks = check_wrapper_prerequisites()
    prerequisite = check_teacher_prerequisites()
    full, batches, lookup = frozen_tasks()
    require(not (DATA / "run.json").exists() and not (DATA / "summary.json").exists(), "Aggregate evidence already exists")
    children, all_files, all_ids, child_provenance = [], [], set(), []
    checkpoint = None
    for batch in range(1, 4):
        child = validate_child(DATA / f"batch-{batch:03}", batches[batch - 1], expected_command(batch), checkpoint)
        checkpoint = child["run"]["checkpoint"]
        require(not all_ids & child["game_ids"], "Collection batches overlap actual game IDs")
        all_ids.update(child["game_ids"])
        all_files.extend(child["record_files"])
        children.append(child)
        child_provenance.append({key: child["validation"][key] for key in ("directory", "run_sha256", "summary_sha256", "command")})
    require(all_ids == set(lookup) and len(all_ids) == TOTAL_GAMES, "Aggregate is not the exact288-game frozen task union")
    require(len({item["path"] for item in all_files}) == 12, "CNR file union overlaps or omits a child shard")
    first = children[0]["run"]
    for child in children:
        for key in ("checkpoint", "behavior", "teacher", "cnr_format", "engine", "records", "scope"):
            require(child["run"].get(key) == first.get(key), "Aggregate child configuration differs: " + key)
    metadata = {"format": "lorcana-onpolicy-source-aggregation/1", "children": child_provenance,
                "native_invocations": 3, "not_a_single_native_invocation": True,
                "record_files_referenced_in_child_directories": True, "records_copied": False,
                "all_actual_game_ids_disjoint": True, "exact_frozen_task_union": True,
                "input_sha256": input_fingerprints(), "teacher_prerequisite": prerequisite, "wrapper_checks": wrapper_checks}
    run = dict(first)
    run.update(format="lorcana-cardnet-onpolicy-teacher-data-aggregate/1", tasks=str(ROOT / "onpolicy-training/tasks.jsonl"),
               tasks_sha256=sha(ROOT / "onpolicy-training/tasks.jsonl"), games=TOTAL_GAMES,
               command=list(sys.argv), aggregation=metadata)
    summary = {key: sum(child["summary"][key] for child in children) for key in SUM_FIELDS}
    summary.update(format="lorcana-cardnet-onpolicy-teacher-summary-aggregate/1", valid=True,
                   checkpoint=first["checkpoint"], behavior=first["behavior"], teacher=first["teacher"],
                   record_files=all_files, run="run.json", aggregation=metadata,
                   seconds=sum(child["summary"]["seconds"] for child in children),
                   seconds_definition="sum of the three independent native collection wall times; not one invocation",
                   training_data=True, policy_updates=0, deck_mutations=False, deck_search=False)
    check_counts(summary, TOTAL_GAMES)
    require(summary["decisions"] == sum(item["records"] for item in all_files), "Aggregate record count differs from CNR union")
    # Write only metadata; raw student trajectories and CNR remain under children.
    write_new(DATA / "run.json", run)
    write_new(DATA / "summary.json", summary)
    write_new(EVIDENCE / "aggregation-validation.json", {"aggregation": metadata, "aggregate_run_sha256": sha(DATA / "run.json"),
              "aggregate_summary_sha256": sha(DATA / "summary.json"), "games": TOTAL_GAMES,
              "records": summary["decisions"], "valid": True, "policy_updates": 0})
    print(json.dumps({"event": "onpolicy_data_aggregate_verified", "directory": str(DATA), "games": TOTAL_GAMES,
                      "records": summary["decisions"], "children": 3, "policy_updates": 0}), flush=True)


def self_test():
    import copy
    import io
    import tempfile
    import unittest

    def confirmation():
        return {"format": "lorcana-G8-depth-teacher-confirmation/1", "valid": True, "games": 1152,
                "expected_games": 1152, "clusters": 288, "cluster_sizes": [4], "invalid_rows": 0,
                "score": .55, "lower": .51, "qualifies_for_collection": True,
                "previous_diagnostic_games": 384, "previous_diagnostic_not_pooled": True,
                "summary": {"games": 1152, "errors": 0, "unfinished": 0, "verify": {"checked": 1152, "failed": []}}}

    previous = {"format": "lorcana-G8-depth-teacher-diagnostic/1", "valid": True, "games": 384,
                "score": .541667, "lower": .497728}

    def payload(legal=2, played=1, z=1.0, origin=0, moves=None):
        moves = legal if moves is None else moves
        data = bytearray(struct.pack("<QIBHffHB", 12, 4, 0, legal, .25, z, played, origin))
        data.extend(struct.pack("<HHH", 0, 0, 0))  # scalar length,sparse count,entities
        data.extend(struct.pack("<HHHHHHH", 0, 0, 0, 0, 0, 0, 0))  #5zones,known,pending
        data.extend(struct.pack("<BHH", 0, 0, moves))  #resolving,picks,moves
        for index in range(moves):
            data.extend(bytes(15))
            data.extend(struct.pack("<HHH", 10 if index == 0 else 0, 0, 0))  #visits,num count,sparse count
        return bytes(data)

    class TeacherTests(unittest.TestCase):
        def test_independent_pass_retains_previous_nonpass(self):
            result = teacher_permission(previous, confirmation())
            self.assertEqual(result["previous_result"], "did_not_pass")
            self.assertFalse(result["results_pooled"])

        def test_point_estimate_or_one_sided_lower_does_not_rescue_confirmation(self):
            value = confirmation()
            value["lower"] = .499
            value["promotion_lower"] = .51
            with self.assertRaises(ValueError):
                teacher_permission(previous, value)
            value = confirmation()
            value["score"] = .5199
            with self.assertRaises(ValueError):
                teacher_permission(previous, value)

        def test_missing_cells_errors_and_pooling_rejected(self):
            for key, value in (("games", 384), ("cluster_sizes", [2]), ("valid", False),
                               ("previous_diagnostic_not_pooled", False), ("qualifies_for_collection", False)):
                changed = confirmation()
                changed[key] = value
                with self.subTest(key=key), self.assertRaises(ValueError):
                    teacher_permission(previous, changed)
            changed = confirmation()
            changed["summary"]["verify"]["failed"] = [1]
            with self.assertRaises(ValueError):
                teacher_permission(previous, changed)

        def test_no_reclassification_of_original_diagnostic(self):
            changed = dict(previous, lower=.51)
            with self.assertRaises(ValueError):
                teacher_permission(changed, confirmation())

    class RecordTests(unittest.TestCase):
        def test_full_actions_and_actual_outcome_header(self):
            result = inspect_payload(payload(legal=146, played=145))
            self.assertEqual(result["legal"], 146)
            self.assertEqual(result["played_row"], 145)
            self.assertEqual(result["z_actual_student_outcome"], 1)

        def test_capped_or_missing_played_action_rejected(self):
            for data in (payload(legal=146, moves=64), payload(played=65535), payload(origin=2)):
                with self.assertRaises(ValueError):
                    inspect_payload(data)

        def test_truncated_payload_and_trailing_bytes_rejected(self):
            for data in (payload()[:-1], payload() + b"x"):
                with self.assertRaises(ValueError):
                    inspect_payload(data)

        def test_file_count_hash_union_and_z_check(self):
            source = {12: {"winner": 0, "onpolicy_teacher": {"per_ply": [{}, {}, {}, {},
                     {"recorded": True, "searched_policy_eligible": True, "mover": 0, "legal": 2}]}}}
            data = payload()
            framed = struct.pack("<I", len(data)) + data
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "obs.cnr"
                path.write_bytes(framed)
                seen = set()
                result = inspect_cnr(path, source, seen)
                self.assertEqual(result["records"], 1)
                self.assertEqual(result["sha256"], hashlib.sha256(framed).hexdigest())
                self.assertEqual(seen, {(12, 4)})
                with self.assertRaises(ValueError):
                    inspect_cnr(path, source, seen)
                source[12]["winner"] = 1
                with self.assertRaises(ValueError):
                    inspect_cnr(path, source, set())

        def test_truncated_length_prefix_rejected(self):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "obs.cnr"
                path.write_bytes(b"\x01\x02")
                with self.assertRaises(ValueError):
                    inspect_cnr(path, {}, set())

    class CounterTests(unittest.TestCase):
        def test_complete_counts_required(self):
            summary = {key: 0 for key in SUM_FIELDS}
            summary.update(valid=True, games=96, expected_games=96, completed=96, verified_games=96)
            check_counts(summary, 96)
            for key in ("errors", "unfinished", "missing_games", "verify_failed"):
                changed = dict(summary, **{key: 1})
                with self.subTest(key=key), self.assertRaises(ValueError):
                    check_counts(changed, 96)

    class WrapperCheckTests(unittest.TestCase):
        def fixture(self, directory):
            paths = [Path(directory) / "wrapper.py", Path(directory) / "collector"]
            for path in paths:
                path.write_text("checked fixture\n")
            return paths, {"format": "lorcana-onpolicy-wrapper-checks/1", "complete": True,
                           "files": {str(path): sha(path) for path in paths},
                           "checks": [{"name": "unit-validation", "returncode": 0}]}

        def test_complete_marker_and_every_current_hash_required(self):
            with tempfile.TemporaryDirectory() as directory:
                paths, marker = self.fixture(directory)
                validate_wrapper_checks(marker, paths)
                paths[0].write_text("changed after validation\n")
                with self.assertRaises(ValueError):
                    validate_wrapper_checks(marker, paths)

        def test_failed_missing_or_unpinned_checks_reject(self):
            with tempfile.TemporaryDirectory() as directory:
                paths, marker = self.fixture(directory)
                for update in ({"complete": False}, {"checks": []},
                               {"checks": [{"name": "failed", "returncode": 1}]},
                               {"files": {str(paths[0]): sha(paths[0])}}):
                    changed = copy.deepcopy(marker)
                    changed.update(update)
                    with self.subTest(update=update), self.assertRaises(ValueError):
                        validate_wrapper_checks(changed, paths)

    class TaskTests(unittest.TestCase):
        def fixture(self):
            colors = ("Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel")
            pairs = [a + "/" + b for i, a in enumerate(colors) for b in colors[i + 1:] if a + "/" + b not in WITHHELD]
            bank = {"decks": [{"name": pair, "ink_pair": pair, "cards": ["Fixture " + pair] * 60} for pair in pairs]}
            cards = {row["name"]: row["cards"] for row in bank["decks"]}
            full = []
            for n in range(144):
                pair = SEED_FIRST + n
                names = [pairs[n % 12], pairs[(n + 1) % 12]]
                for start in (0, 1):
                    full.append({"game": 2 * pair + start, "pair": pair, "seed": pair, "start": start,
                                 "opening": "mulligan", "setup": {"starting": start},
                                 "decks": [cards[name] for name in names],
                                 "deal": {"role": "training", "decks": names, "ink_pairs": names}})
            return full, [copy.deepcopy(full[i:i + 96]) for i in range(0, 288, 96)], bank

        def test_exact_frozen_partitions_cover_all_games_and_pairs(self):
            full, batches, bank = self.fixture()
            self.assertEqual(len(validate_task_partition(full, batches, bank)), 288)

        def test_changed_partition_setup_or_source_card_rejected(self):
            full, batches, bank = self.fixture()
            batches[0][0]["setup"]["starting"] = 1
            with self.assertRaises(ValueError):
                validate_task_partition(full, batches, bank)
            full, batches, bank = self.fixture()
            full[0]["decks"] = copy.deepcopy(full[0]["decks"])
            full[0]["decks"][0][0] = "Substituted card"
            batches = [copy.deepcopy(full[i:i + 96]) for i in range(0, 288, 96)]
            with self.assertRaises(ValueError):
                validate_task_partition(full, batches, bank)

        def test_evaluation_tasks_and_duplicate_game_ids_rejected(self):
            for change in (lambda full: full[0]["deal"].update(role="promotion_gate"),
                           lambda full: full.__setitem__(1, copy.deepcopy(full[0]))):
                full, batches, bank = self.fixture()
                change(full)
                batches = [copy.deepcopy(full[i:i + 96]) for i in range(0, 288, 96)]
                with self.assertRaises(ValueError):
                    validate_task_partition(full, batches, bank)

    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(cls)
                               for cls in (TeacherTests, RecordTests, CounterTests, WrapperCheckTests, TaskTests))
    return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--batch", type=int, choices=(1, 2, 3))
    modes.add_argument("--aggregate", action="store_true")
    modes.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    if args.aggregate:
        aggregate()
    else:
        collect(args.batch)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
