"""Read-only observer contracts using synthetic runs, never experiment data."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from observer.reader import list_runs, run_detail


class ObserverReaderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.root = self.base / "project"
        self.runs = self.root / "planner" / "runs"
        self.runs.mkdir(parents=True)

    def write_json(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def make_run(self, name="synthetic-learning", *, completed=False, path=None):
        path = self.runs / name if path is None else path
        path.mkdir(parents=True, exist_ok=True)
        self.write_json(path / "protocol.json", {
            "format": "lorcana-rust-learning-protocol/1",
            "name": "Synthetic fixed-deck learning",
            "created": "2026-11-19T14:09:26-05:00",
            "build": {"engine": {"commit": "a" * 40}},
            "decks": {"list": ["d0"], "deck_search": False},
            "arms": [{"name": "main"}],
            "budget": {"rounds": 2},
        })
        if completed:
            self.write_json(path / "report" / "report.json", {
                "curves": [{
                    "arm": "main", "round": 2, "checkpoint": "main/ckpt-002",
                    "opponent": "start", "games": 4000, "score": 0.549,
                }],
                "training": [],
                "champions": [],
                "verdict": {
                    "verdict": "CONVINCING IMPROVEMENT", "complete": True,
                },
            })
        return path

    def event(self, event_id, *, phase="training", event_type="checkpoint_created"):
        return {
            "schema": "lorcana-discovery-event/1",
            "event_id": event_id,
            "at": "2026-11-19T16:31:56-05:00",
            "type": event_type,
            "phase": phase,
            "data": {"checkpoint": "main/ckpt-002"},
        }

    def test_completed_learning_report_is_not_deck_discovery(self):
        self.make_run(completed=True)

        listing = list_runs(self.root)
        self.assertEqual(len(listing["runs"]), 1)
        summary = listing["runs"][0]
        self.assertEqual(summary["id"], "synthetic-learning")
        self.assertEqual(summary["kind"], "learning")
        self.assertEqual(summary["status"], "completed")
        self.assertFalse(summary["deck_search"])

        detail = run_detail(self.root, "synthetic-learning")
        self.assertEqual(detail["run"]["kind"], "learning")
        self.assertEqual(detail["run"]["status"], "completed")
        self.assertEqual(detail["curves"][0]["score"], 0.549)
        self.assertTrue(detail["capabilities"]["learning_curves"])
        self.assertFalse(detail["capabilities"]["deck_evolution"])

    def test_protocol_without_completion_is_incomplete(self):
        self.make_run()
        detail = run_detail(self.root, "synthetic-learning")
        self.assertEqual(detail["run"]["status"], "incomplete")
        self.assertEqual(detail["curves"], [])

    def test_current_az_format_is_listed_without_a_legacy_protocol(self):
        run = self.runs / 'az-current'
        self.write_json(run / 'loop' / 'loop.json', {'gens': 48, 'games': 8000})
        self.make_run(completed=True)
        with patch('observer.reader.process_snapshot', return_value={
                'available': True, 'verified_at': 'now', 'processes': [{
                    'pid': 1, 'cpu_percent': 0, 'phase': 'coordinator', 'workers': 8,
                    'paths': [str(run / 'loop')]}]}):
            listing = list_runs(self.root)
        self.assertEqual(listing['recommended_run_id'], 'az-current')
        self.assertEqual(listing['runs'][0]['process']['state'], 'running')
        self.assertFalse(listing['runs'][0]['deck_search'])
        detail = run_detail(self.root, 'az-current')
        self.assertEqual(detail['run']['kind'], 'az_learning')
        self.assertEqual(detail['run']['progress']['games_planned'], 384000)

    def make_night(self):
        night = self.runs / 'night-20261122'
        night.mkdir()
        (night / 'README.md').write_text('The night of Nov 21-22; ends before 08:45 Eastern.\n## Block A: the pilot\n## Block B: the deck loop\n')
        (night / 'night.sh').write_text('# Synthetic coordinator for league-az-20261122; never executed.\n')
        (night / 'night.log').write_text('00:15:00 night: waiting for block A (az-v3-20261122)\n')
        pilot = self.runs / 'az-v3-20261122'
        self.write_json(pilot / 'loop' / 'loop.json', {'gens': 8, 'games': 100})
        return night, pilot

    def test_night_campaign_and_child_are_both_available(self):
        _, pilot = self.make_night()
        with patch('observer.reader.process_snapshot', return_value={
                'available': True, 'verified_at': 'now', 'processes': [{
                    'pid': 1, 'cpu_percent': 400, 'phase': 'self_play', 'workers': 8,
                    'paths': [str(pilot / 'loop' / 'gen-000')]}]}):
            listing = list_runs(self.root)
        ids = {row['id'] for row in listing['runs']}
        self.assertEqual(ids, {'night-20261122', 'az-v3-20261122'})
        self.assertEqual(listing['recommended_run_id'], 'night-20261122')
        detail = run_detail(self.root, 'night-20261122')
        self.assertEqual(detail['run']['kind'], 'night')
        self.assertIn('night', detail)
        self.assertEqual(detail['decks'], [])
        # A historical/direct child link must still resolve to its own data.
        child = run_detail(self.root, 'az-v3-20261122')
        self.assertEqual(child['run']['kind'], 'az_learning')
        self.assertEqual(child['run']['id'], 'az-v3-20261122')

    def test_unstarted_night_does_not_hide_newer_live_training(self):
        self.make_night()
        newer = self.runs / 'az-next'
        self.write_json(newer / 'loop' / 'loop.json', {'gens': 8, 'games': 100})
        with patch('observer.reader.process_snapshot', return_value={
                'available': True, 'verified_at': 'now', 'processes': [{
                    'pid': 2, 'cpu_percent': 400, 'phase': 'self_play', 'workers': 8,
                    'paths': [str(newer / 'loop')]}]}):
            listing = list_runs(self.root)
        self.assertEqual(listing['recommended_run_id'], 'az-next')

    def test_partially_written_report_is_a_warning_not_a_crash(self):
        path = self.make_run()
        (path / "report").mkdir()
        (path / "report" / "report.json").write_text(
            '{"curves": [{"arm": "main",', encoding="utf-8",
        )

        detail = run_detail(self.root, "synthetic-learning")
        self.assertEqual(detail["run"]["status"], "incomplete")
        self.assertEqual(detail["curves"], [])
        self.assertTrue(detail["warnings"])
        listing = list_runs(self.root)
        self.assertEqual(len(listing["runs"]), 1)
        self.assertEqual(listing["runs"][0]["kind"], "learning")

    def test_path_traversal_is_rejected(self):
        self.make_run()
        for unsafe in ("..", ".", "../outside", "synthetic-learning/child",
                       "synthetic-learning/../outside", str(self.base / "outside")):
            with self.subTest(run_id=unsafe):
                with self.assertRaises(ValueError):
                    run_detail(self.root, unsafe)

    def test_symlink_outside_runs_is_rejected_and_not_listed(self):
        self.make_run()
        outside = self.make_run(path=self.base / "outside", completed=True)
        (self.runs / "escaped-run").symlink_to(outside, target_is_directory=True)

        with self.assertRaises(ValueError):
            run_detail(self.root, "escaped-run")
        self.assertNotIn("escaped-run", {r["id"] for r in list_runs(self.root)["runs"]})

    def test_event_tail_can_be_truncated_without_losing_valid_phases(self):
        path = self.make_run(completed=True)
        telemetry = path / "observer"
        telemetry.mkdir()
        records = [self.event("train-1"), self.event("heldout-1", phase="held_out")]
        (telemetry / "events.jsonl").write_text(
            "\n".join(json.dumps(event) for event in records)
            + '\n{"schema":"lorcana-discovery-event/1","event_id":',
            encoding="utf-8",
        )

        detail = run_detail(self.root, "synthetic-learning")
        observed = {event["event_id"]: event for event in detail["events"]}
        self.assertEqual(set(observed), {"train-1", "heldout-1"})
        self.assertEqual(observed["train-1"]["phase"], "training")
        self.assertEqual(observed["heldout-1"]["phase"], "held_out")
        self.assertTrue(detail["warnings"])
        self.assertEqual(detail["run"]["status"], "completed")

    def test_held_out_discovery_event_does_not_claim_training_discovery(self):
        path = self.make_run(completed=True)
        telemetry = path / "observer"
        telemetry.mkdir()
        event = self.event("heldout-only", phase="held_out", event_type="interaction_nominated")
        (telemetry / "events.jsonl").write_text(json.dumps(event) + "\n", encoding="utf-8")

        detail = run_detail(self.root, "synthetic-learning")
        self.assertEqual(detail["run"]["kind"], "learning")
        self.assertFalse(detail["run"]["deck_search"])
        self.assertEqual(detail["events"][0]["phase"], "held_out")

    def test_missing_optional_telemetry_has_no_fabricated_discoveries(self):
        self.make_run(completed=True)
        detail = run_detail(self.root, "synthetic-learning")
        self.assertEqual(detail["events"], [])
        self.assertEqual(detail["discoveries"], [])
        self.assertEqual(detail["matchups"], [])
        self.assertEqual(detail["training"], [])
        self.assertEqual(detail["champions"], [])
        for capability in ("events", "deck_evolution", "interaction_hypotheses",
                           "interaction_tests", "rules_verification", "matchups"):
            with self.subTest(capability=capability):
                self.assertFalse(detail["capabilities"][capability])

    def test_issue_name_count_is_not_the_catalog_exclusion_count(self):
        path = self.make_run(completed=True)
        protocol = json.loads((path / "protocol.json").read_text())
        protocol["pool"] = {
            "usable_cards": 95, "excluded_cards": 7,
            "excluded_rule": "Exclude cards named by a known issue.",
            "known_issues": {"commit": "b" * 40},
        }
        self.write_json(path / "protocol.json", protocol)
        self.write_json(path / "pool.json", {
            "catalog_counts": {"eligible_cards": 100, "executable_cards": 100, "excluded_cards": 0},
            "excluded": {"cards": {f"named-card-{i}": ["A49"] for i in range(7)}},
        })

        for summary in (run_detail(self.root, "synthetic-learning")["run"],
                        list_runs(self.root)["runs"][0]):
            scope = summary["scope"]
            self.assertEqual(scope["usable_cards"], 95)
            self.assertEqual(scope["catalog_cards"], 100)
            self.assertEqual(scope["excluded_cards"], 5)
            self.assertEqual(scope["reported_excluded_cards"], 7)
            self.assertEqual(scope["excluded_issue_names"], 7)
            self.assertEqual(scope["excluded_outside_catalog"], 2)

    def test_unavailable_or_inconsistent_catalog_keeps_reported_counter(self):
        path = self.make_run()
        protocol = json.loads((path / "protocol.json").read_text())
        protocol["pool"] = {
            "usable_cards": 95, "excluded_cards": 7,
            "excluded_rule": "Exclude cards named by a known issue.",
            "known_issues": {"commit": "b" * 40},
        }
        self.write_json(path / "protocol.json", protocol)
        for catalog in (None, 90, True):
            with self.subTest(executable_cards=catalog):
                if catalog is not None:
                    self.write_json(path / "pool.json", {
                        "catalog_counts": {"executable_cards": catalog},
                        "excluded": {"cards": {str(i): ["A49"] for i in range(7)}},
                    })
                detail = run_detail(self.root, "synthetic-learning")
                self.assertEqual(detail["run"]["scope"]["excluded_cards"], 7)
                self.assertNotIn("catalog_cards", detail["run"]["scope"])
                self.assertNotIn("excluded_outside_catalog", detail["run"]["scope"])
                self.assertTrue(any("could not be reconciled" in w for w in detail["warnings"]))

    def test_discovery_events_supply_progress_gates_and_deck_caveats(self):
        path = self.make_run(name="synthetic-discovery")
        self.write_json(path / "protocol.json", {
            "format": "lorcana-rust-discovery-protocol/1", "settings": {"generations": 2},
            "decks": {"deck_search": True},
        })
        self.write_json(path / "observer" / "decks.json", {
            "schema": "lorcana-discovery-decks/1", "decks": [{
                "id": "child", "parent_ids": ["parent"], "generation": 2,
                "cards": [{"id": "card:1", "name": "Public card", "count": 4}],
                "score": {"score": .6}, "scores": [{"generation": 1, "score": .5}],
                "censored": False, "operator": "swap", "description": "Recorded mutation",
                "inks": ["Amber"], "legality": {"problems": []}, "open_questions": ["B04"],
            }],
        })
        specs = [
            ("start", "run_started", "training", {"capabilities": {"interaction_nomination": False}}),
            ("g0", "generation_completed", "training", {"generation": 0, "games_completed": 8}),
            ("g1", "generation_completed", "training", {"generation": 1, "games_completed": 12}),
            ("g2", "generation_completed", "training", {"generation": 2, "games_completed": 16}),
            ("checkpoint", "checkpoint_created", "training", {
                "checkpoint_id": "phase-01/main/ckpt-001", "parent_id": "start", "pilot_phase": 1,
                "generation": 1, "round": 1, "training_games": 1000, "champion_after": "start",
                "gate": {"score": .46, "interval": [.42, .5], "accepted": False},
            }),
            ("warning", "warning", "training", {"reason": "The pilot remains unchanged."}),
            ("train-comparison", "deck_comparison_completed", "training", {"deck_a": "child", "deck_b": "parent", "score": .6}),
            ("held-comparison", "deck_comparison_completed", "held_out", {"deck_a": "child", "deck_b": "parent", "score": .55}),
            ("field", "deck_comparison_completed", "held_out", {"candidate_id": "child", "score": .55}),
            ("finish", "run_finished", "training", {
                "status": "completed", "games_total": 36, "generations_completed": 2,
                "pilot_phases_completed": 1, "limitations": ["The pilot remains unchanged.", "Restricted experiment."],
            }),
        ]
        events = [{**self.event(key, phase=phase, event_type=kind), "data": data}
                  for key, kind, phase, data in specs]
        (path / "observer" / "events.jsonl").write_text(
            "\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8")
        detail = run_detail(self.root, path.name)
        progress = detail["run"]["progress"]
        self.assertEqual(detail["run"]["status"], "completed")
        self.assertTrue(detail["run"]["deck_search"])
        self.assertEqual({key: progress[key] for key in (
            "generations_completed", "generations_recorded", "generations_planned", "rounds_completed",
            "deck_comparison_games", "pilot_phases_completed", "candidate_decks")}, {
                "generations_completed": 2, "generations_recorded": 3, "generations_planned": 2,
                "rounds_completed": 1, "deck_comparison_games": 36, "pilot_phases_completed": 1, "candidate_decks": 1,
            })
        self.assertEqual(detail["training"], [{
            "arm": "phase-01/main", "round": 1, "checkpoint": "phase-01/main/ckpt-001", "parent": "start",
            "selfplay_games": 1000, "rows": None, "pilot_phase": 1, "generation": 1,
            "gate_score": .46, "gate_lo": .42, "gate_hi": .5, "gate_accepted": False,
            "champion_after": "start", "phase": "training", "source_event_id": "checkpoint",
        }])
        for key in ("score", "scores", "censored", "operator", "description", "inks", "legality", "open_questions"):
            self.assertIn(key, detail["decks"][0])
        self.assertEqual(detail["decks"][0]["cards"][0]["count"], 4)
        self.assertEqual(len(detail["matchups"]), 1)
        self.assertEqual(detail["matchups"][0]["phase"], "held_out")
        self.assertEqual(detail["matchups"][0]["source_event_id"], "held-comparison")
        self.assertEqual(detail["warnings"].count("The pilot remains unchanged."), 1)
        self.assertIn("Restricted experiment.", detail["warnings"])
        self.assertIn("Interaction nomination is disabled for this run.", detail["warnings"])
        self.assertTrue(detail["capabilities"]["training_metrics"])
        self.assertFalse(detail["capabilities"]["learning_curves"])
        self.assertEqual(detail["curves"], [])
        self.assertEqual(detail["champions"], [])
        self.assertEqual(detail["discoveries"], [])
        self.assertEqual(list_runs(self.root)["runs"][0]["progress"]["generations_completed"], 2)

    def test_discovery_tail_totals_and_malformed_gates_are_safe(self):
        path = self.make_run(name="synthetic-discovery")
        self.write_json(path / "protocol.json", {"format": "lorcana-rust-discovery-protocol/1"})
        specs = [
            ("g0", "generation_completed", {"generation": 0, "games_completed": 8}),
            ("g2", "generation_completed", {"generation": 2, "games_completed": 16}),
            ("bad", "generation_completed", {"generation": True, "games_completed": -1}),
            ("cp", "checkpoint_created", {"checkpoint_id": "main/ckpt-1", "round": True,
                "training_games": -4, "gate": {"score": 10 ** 400, "interval": [False, .5], "accepted": "yes"}}),
        ]
        events = [{**self.event(key, event_type=kind), "data": data} for key, kind, data in specs]
        events.append(events[0])  # A repeated event must not inflate the fallback game sum.
        target = path / "observer" / "events.jsonl"
        target.parent.mkdir()
        target.write_text("\n".join(json.dumps(event) for event in events) + '\n{"partial":', encoding="utf-8")
        detail = run_detail(self.root, path.name)
        self.assertEqual(detail["run"]["status"], "incomplete")
        self.assertEqual(detail["run"]["progress"]["generations_recorded"], 2)
        self.assertEqual(detail["run"]["progress"]["deck_comparison_games"], 24)
        self.assertIsNone(detail["run"]["progress"]["pilot_phases_completed"])
        for key in ("round", "selfplay_games", "gate_score", "gate_lo", "gate_hi", "gate_accepted"):
            self.assertIsNone(detail["training"][0][key])
        self.assertTrue(any("malformed or partial" in value for value in detail["warnings"]))

    def test_final_roundrobin_requires_every_planned_pilot_and_full_counts(self):
        path = self.make_run(name="synthetic-roundrobin")
        self.write_json(path / "protocol.json", {
            "format": "lorcana-rust-roundrobin/1", "pilots": [{"name": "a"}, {"name": "b"}],
            "schedule": {"games_per_pilot": 20},
        })
        report = {"verdict": "ALIKE", "quick_look": False, "not_run": [],
                  "counts": {"a": {"games": 20}, "b": {"games": 20}}, "pilots": {"a": {}, "b": {}}}
        destination = path / "report" / "report.json"
        self.write_json(destination, report)
        detail = run_detail(self.root, path.name)
        self.assertEqual(detail["run"]["status"], "completed")
        self.assertEqual(detail["run"]["progress"]["games_completed"], 40)
        self.assertEqual(list_runs(self.root)["runs"][0]["status"], "completed")
        cases = [dict(report, quick_look=True), dict(report, not_run=["b"]),
                 dict(report, pilots={"a": {}}), dict(report, counts={"a": {"games": 20}, "b": {"games": 19}}),
                 {"verdict": "ALIKE"}]
        for incomplete in cases:
            with self.subTest(report=incomplete):
                self.write_json(destination, incomplete)
                self.assertEqual(run_detail(self.root, path.name)["run"]["status"], "incomplete")

    def test_package_snapshot_preserves_trials_without_old_proposal_events(self):
        path = self.make_run(name="synthetic-package-search")
        self.write_json(path / "protocol.json", {
            "format": "lorcana-rust-discovery-protocol/1", "decks": {"deck_search": True},
        })
        package = {
            "id": "pkg-123", "family": "event-to-payoff", "source": "ontology_hypothesis",
            "status": "assessed", "description": "A structured graph path, not a verified sequence.",
            "cards": [{"id": "card:1", "name": "Source", "count": 3},
                      {"id": "card:2", "name": "Payoff", "count": 3}],
            "chain": [{"from": "effect:1:0", "event": "draw", "to": "effect:2:0"}],
            "evidence": [{"ontology_effect": "effect:2:0", "source_text": "Official card text."}],
            "preconditions": ["A legal target must exist."], "limitations": ["Hypothesis only."],
            "execution": {"available": False, "reason": "No sequence capture in this runner."},
            "attempts": [{"deck_id": "d1", "generation": 2, "pilot_id": "pilot-before",
                          "practice": {"games": 20, "rounds": 1, "completed": True},
                          "before": {"score": .4, "games": 24, "pilot_id": "pilot-before", "opponents": ["o1"]},
                          "after": {"score": .5, "games": 24, "pilot_id": "pilot-after", "opponents": ["o1"]},
                          "retained": True, "reason": "Retained on deck results."}],
        }
        self.write_json(path / "observer" / "packages.json", {
            "schema": "lorcana-combo-packages/1", "packages": [package],
        })
        event = self.event("latest-only", event_type="generation_completed")
        event["data"] = {"generation": 9, "games_completed": 100}
        (path / "observer" / "events.jsonl").write_text(json.dumps(event) + "\n")
        detail = run_detail(self.root, path.name)
        self.assertEqual(detail["packages"], [package])
        self.assertTrue(detail["capabilities"]["combo_packages"])
        self.assertTrue(detail["capabilities"]["combo_trials"])
        self.assertFalse(detail["capabilities"]["combo_sequences"])
        self.assertFalse(detail["capabilities"]["interaction_tests"])
        self.assertFalse(detail["capabilities"]["rules_verification"])
        self.assertEqual(detail["discoveries"], [])

    def test_package_events_keep_evidence_and_phase_without_claiming_execution(self):
        path = self.make_run()
        observer = path / "observer"
        observer.mkdir()
        kinds = ("package_proposed", "package_practice_completed", "package_assessed")
        events = [self.event(str(i), phase="held_out" if i == 2 else "training", event_type=kind)
                  for i, kind in enumerate(kinds)]
        (observer / "events.jsonl").write_text("\n".join(map(json.dumps, events)) + "\n")
        detail = run_detail(self.root, path.name)
        self.assertEqual(detail["packages"], [])
        self.assertEqual(detail["discoveries"], events)
        self.assertFalse(detail["capabilities"]["combo_sequences"])
        self.assertFalse(detail["capabilities"]["training_interaction_tests"])
        self.assertFalse(any("Unknown event" in value for value in detail["warnings"]))

    def test_malformed_package_snapshot_warns_and_missing_snapshot_is_empty(self):
        path = self.make_run()
        self.assertEqual(run_detail(self.root, path.name)["packages"], [])
        destination = path / "observer" / "packages.json"
        cases = [
            {"schema": "unknown", "packages": []},
            {"schema": "lorcana-combo-packages/1", "packages": {}},
            {"schema": "lorcana-combo-packages/1", "packages": [{"id": "one-card", "cards": [{"id": "card:1"}]}]},
            {"schema": "lorcana-combo-packages/1", "packages": [{"id": "bad-count", "cards": [
                {"id": "card:1", "count": True}, {"id": "card:2", "count": 4}]}]},
            {"schema": "lorcana-combo-packages/1", "packages": [{"id": "duplicate", "cards": [
                {"id": "card:1"}, {"id": "card:1"}]}]},
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                self.write_json(destination, raw)
                detail = run_detail(self.root, path.name)
                self.assertEqual(detail["packages"], [])
                self.assertTrue(detail["warnings"])
        destination.write_text('{"schema":"lorcana-combo-packages/1",')
        detail = run_detail(self.root, path.name)
        self.assertEqual(detail["packages"], [])
        self.assertTrue(any("partial observer/packages.json" in w for w in detail["warnings"]))

    def test_continuation_scope_and_additional_generation_counts_are_explicit(self):
        path = self.make_run(name="synthetic-disposable-smoke")
        protocol = {
            "format": "lorcana-rust-discovery-protocol/1", "settings": {"generations": 31},
            "scope": "disposable integration smoke; never import into discovery",
            "purpose": "Check package pipeline wiring only.",
            "continuation": {"base_generation": 30, "additional_generations": 1},
            "capabilities": {"interaction_nomination": False, "package_proposals": True},
        }
        self.write_json(path / "protocol.json", protocol)
        detail = run_detail(self.root, path.name)
        self.assertEqual(detail["run"]["experiment_scope"], protocol["scope"])
        self.assertEqual(detail["run"]["purpose"], protocol["purpose"])
        self.assertEqual(detail["run"]["progress"]["generations_completed"], 30)
        self.assertEqual(detail["run"]["progress"]["additional_generations_completed"], 0)
        self.assertIn("Causal interaction tests are disabled; ontology package proposals are enabled.", detail["warnings"])
        self.assertNotIn("Interaction nomination is disabled for this run.", detail["warnings"])
        generation = self.event("generation", event_type="generation_completed")
        generation["data"] = {"generation": 31, "games_completed": 96}
        target = path / "observer" / "events.jsonl"
        target.parent.mkdir()
        target.write_text(json.dumps(generation) + "\n")
        progress = run_detail(self.root, path.name)["run"]["progress"]
        self.assertEqual(progress["generations_completed"], 31)
        self.assertEqual(progress["base_generation"], 30)
        self.assertEqual(progress["additional_generations_completed"], 1)
        self.assertEqual(progress["additional_generations_planned"], 1)
        finished = self.event("finish", event_type="run_finished")
        finished["data"] = {"status": "completed", "generations_completed": 31,
                            "additional_generations_completed": 1}
        target.write_text(json.dumps(finished) + "\n")  # Full totals survive a missing generation tail.
        detail = run_detail(self.root, path.name)
        self.assertEqual(detail["run"]["progress"]["additional_generations_completed"], 1)
        self.assertEqual(list_runs(self.root)["runs"][0]["experiment_scope"], protocol["scope"])

    def test_old_disabled_interaction_warning_is_unchanged(self):
        path = self.make_run()
        protocol = json.loads((path / "protocol.json").read_text())
        protocol["capabilities"] = {"interaction_nomination": False}
        self.write_json(path / "protocol.json", protocol)
        self.assertIn("Interaction nomination is disabled for this run.", run_detail(self.root, path.name)["warnings"])

    def test_generation_cumulative_games_outrank_a_partial_event_tail(self):
        path = self.make_run(name="synthetic-discovery-tail")
        self.write_json(path / "protocol.json", {"format": "lorcana-rust-discovery-protocol/1"})
        e = self.event("g51", event_type="generation_completed")
        e["data"] = {"generation": 51, "games_completed": 18540, "games_total": 378060}
        destination = path / "observer" / "events.jsonl"
        destination.parent.mkdir()
        destination.write_text(json.dumps(e) + "\n")
        progress = run_detail(self.root, path.name)["run"]["progress"]
        self.assertEqual(progress["deck_comparison_games"], 378060)
        self.assertEqual(progress["deck_comparison_games_source"], "cumulative_training_record")
        self.write_json(path / "training-summary.json", {
            "format": "lorcana-training-continuation-result/1", "phase": "training",
            "generations_completed": 52, "games_total": 396000,
        })
        progress = run_detail(self.root, path.name)["run"]["progress"]
        self.assertEqual(progress["generations_completed"], 52)
        self.assertEqual(progress["deck_comparison_games"], 396000)

    def test_deck_registry_includes_current_population_beyond_first_thousand(self):
        path = self.make_run(name="synthetic-many-decks")
        self.write_json(path / "protocol.json", {"format": "lorcana-rust-discovery-protocol/1"})
        decks = [{"id": f"d{i}", "cards": [{"id": "card:1", "name": "Card", "count": 4}]}
                 for i in range(1201)]
        self.write_json(path / "observer" / "decks.json", {"schema": "lorcana-discovery-decks/1", "decks": decks})
        e = self.event("current", event_type="generation_completed")
        e["data"] = {"generation": 50, "population": ["d1200"]}
        (path / "observer" / "events.jsonl").write_text(json.dumps(e) + "\n")
        detail = run_detail(self.root, path.name)
        self.assertEqual(len(detail["decks"]), 1201)
        self.assertEqual(detail["decks"][-1]["id"], "d1200")
        self.assertEqual(detail["run"]["progress"]["candidate_decks"], 1201)

    def test_queue_snapshot_is_visible_from_existing_and_historical_runs(self):
        current = self.make_run(name="current-training")
        historical = self.make_run(name="historical", completed=True)
        queue = {"schema": "lorcana-run-queue/1", "status": "waiting", "at": "2026-11-20T21:00:00Z",
                 "parent_run": current.name, "target_run": "rust-combo-discovery-next",
                 "message": "Waiting for current training to finish.",
                 "budget": {"hours": 4, "generations": 30, "workers": 8},
                 "parent_deadline_unix": 1795212684, "supervisor_pid": 1234,
                 "target_available": False, "active_run": current.name}
        destination = self.root / "output" / "experiments" / "combo-next" / "QUEUE.json"
        self.write_json(destination, queue)
        for path in (current, historical):
            with self.subTest(run=path.name):
                self.assertEqual(run_detail(self.root, path.name)["handoff"], queue)
        queue.update(status="running", target_available=True, child_pid=4321,
                     active_run=queue["target_run"], message="Combo discovery started.")
        self.write_json(destination, queue)
        self.assertEqual(run_detail(self.root, historical.name)["handoff"], queue)

    def test_queue_snapshot_is_bounded_malformed_safe_and_path_confined(self):
        path = self.make_run()
        destination = self.root / "output" / "experiments" / "combo-next" / "QUEUE.json"
        self.assertIsNone(run_detail(self.root, path.name)["handoff"])
        for value in ({"schema": "unknown"}, {"schema": "lorcana-run-queue/1", "status": {}},
                      {"schema": "lorcana-run-queue/1", "status": "running", "at": "now",
                       "parent_run": "../outside", "target_run": "target", "message": "unsafe",
                       "target_available": True}):
            self.write_json(destination, value)
            detail = run_detail(self.root, path.name)
            self.assertIsNone(detail["handoff"])
            self.assertTrue(any("malformed combo run queue" in warning for warning in detail["warnings"]))
        destination.write_text('{"partial":')
        self.assertIsNone(run_detail(self.root, path.name)["handoff"])
        destination.write_text(' ' * (64 * 1024 + 1))
        detail = run_detail(self.root, path.name)
        self.assertIsNone(detail["handoff"])
        self.assertTrue(any("oversized" in warning for warning in detail["warnings"]))
        outside = self.base / "external-queue.json"
        self.write_json(outside, {"schema": "lorcana-run-queue/1"})
        destination.unlink()
        destination.symlink_to(outside)
        detail = run_detail(self.root, path.name)
        self.assertIsNone(detail["handoff"])
        self.assertTrue(any("unsafe path" in warning for warning in detail["warnings"]))

    def test_pair_coverage_keeps_allocations_and_actual_games_separate_for_all_pairs(self):
        path = self.make_run()
        inks = ("Amber", "Amethyst", "Emerald", "Ruby", "Sapphire", "Steel")
        rows = []
        for i, a in enumerate(inks):
            for b in inks[i + 1:]:
                rows.append({"inks": [a, b], "protected_decks": 2, "proposed_decks": 0,
                             "practice_games": 0, "completed_practice_games": 0,
                             "comparison_games": 0, "generations_assessed": 0,
                             "package_trials": 0, "latest_score": None, "interval": None})
        rows[0].update(proposed_decks=4, practice_games=200, completed_practice_games=160,
                       comparison_games=48, generations_assessed=1, package_trials=2,
                       latest_score=.6, interval=[.4, .75])
        self.write_json(path / "observer" / "pair-coverage.json", {
            "schema": "lorcana-pair-coverage/1", "rows": rows, "generation": 1,
            "updated": "2026-11-20T22:15:00Z",
        })
        detail = run_detail(self.root, path.name)
        coverage = detail["pair_coverage"]
        self.assertTrue(detail["capabilities"]["ink_pair_coverage"])
        self.assertEqual(len(coverage["rows"]), 15)
        self.assertTrue(all(row["recorded"] for row in coverage["rows"]))
        self.assertEqual(coverage["rows"][0]["practice_games"], 200)
        self.assertEqual(coverage["rows"][0]["completed_practice_games"], 160)
        self.assertEqual(coverage["rows"][0]["comparison_games"], 48)
        self.assertEqual(coverage["rows"][-1]["comparison_games"], 0)
        self.assertIsNone(coverage["rows"][-1]["latest_score"])

    def test_pair_coverage_missing_or_bad_rows_do_not_fabricate_zero_games(self):
        path = self.make_run()
        self.assertIsNone(run_detail(self.root, path.name)["pair_coverage"])
        destination = path / "observer" / "pair-coverage.json"
        self.write_json(destination, {"schema": "lorcana-pair-coverage/1", "rows": [
            {"inks": ["Amber", "Ruby"], "protected_decks": 2, "practice_games": True,
             "completed_practice_games": -1, "comparison_games": 0, "latest_score": 2,
             "interval": [.8, .2]},
            {"inks": ["Amber", "Amber"], "comparison_games": 100},
            {"inks": ["Amber", "Silver"], "comparison_games": 100},
        ]})
        detail = run_detail(self.root, path.name)
        self.assertEqual(len(detail["pair_coverage"]["rows"]), 15)
        by_pair = {tuple(row["inks"]): row for row in detail["pair_coverage"]["rows"]}
        recorded = by_pair[("Amber", "Ruby")]
        self.assertEqual(recorded["comparison_games"], 0)
        for key in ("practice_games", "completed_practice_games", "latest_score", "interval"):
            self.assertIsNone(recorded[key])
        unknown = by_pair[("Sapphire", "Steel")]
        self.assertFalse(unknown["recorded"])
        self.assertIsNone(unknown["protected_decks"])
        self.assertIsNone(unknown["comparison_games"])
        self.assertTrue(any("invalid ink pair" in warning for warning in detail["warnings"]))
        self.write_json(destination, {"schema": "unknown", "rows": []})
        self.assertIsNone(run_detail(self.root, path.name)["pair_coverage"])


if __name__ == "__main__":
    unittest.main()
