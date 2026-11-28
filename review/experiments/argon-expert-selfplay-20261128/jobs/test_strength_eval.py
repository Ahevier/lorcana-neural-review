"""Bounded-operation contract tests. Run on the Air; never launches native jobs."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import math
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def import_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


OP = import_file("argon_operation_under_test", HERE / "strength_eval.py")
S = import_file("argon_native_validation_under_test", OP.CHAIN / "jobs/paired_pilot_effect_v2.py")


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True) + "\n")


def write_rows(path, values):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(v, sort_keys=True) + "\n" for v in values))


class GateRule(unittest.TestCase):
    def test_score_and_confidence_bound_are_both_required(self):
        self.assertTrue(OP.strength_passes(4032, .52, math.nextafter(.5, 1)))
        self.assertFalse(OP.strength_passes(4032, math.nextafter(.52, 0), .51))
        self.assertFalse(OP.strength_passes(4032, .60, .5))
        self.assertFalse(OP.strength_passes(4031, .60, .55))
        self.assertFalse(OP.strength_passes(4032, math.nan, .51))
        self.assertFalse(OP.strength_passes(4032, .55, math.nan))

    def test_confirmation_is_a_separate_qualifying_gate_and_same_runtime(self):
        prior = {"format": "lorcana-argon-repair-fresh-strength/1", "campaign":"argon-expert-selfplay-20261128","complete":True,"phase": "gate", "valid": True,
                 "passed": True, "games": 4032, "score": .53, "one_sided95_lower": .51,
                 "candidate": {"id": "candidate"}, "baseline": {"id": "G8"},
                 "runtime_sha256": "runtime", "critic_mode":"candidate:self", "errors": 0, "unfinished": 0,
                 "missing": 0, "replay_failures": 0,"knowledge_failures":0}
        OP.validate_confirmation(prior, {"id": "candidate"}, {"id": "G8"}, "runtime")
        for key, value in (("phase", "confirmation"), ("passed", False), ("valid", False),
                           ("games", 4028), ("score", .519), ("one_sided95_lower", .5),
                           ("candidate", {"id": "other"}), ("baseline", {"id": "other"}),
                           ("runtime_sha256", "different"),("critic_mode","originalG8"), ("errors", 1), ("unfinished", 1),
                           ("missing", 1), ("replay_failures", 1),("knowledge_failures",1),("campaign","old"),("complete",False)):
            with self.subTest(key=key):
                bad = dict(prior, **{key: value})
                with self.assertRaises(RuntimeError):
                    OP.validate_confirmation(bad, {"id": "candidate"}, {"id": "G8"}, "runtime")


def task_fixture(pair, start, cards, names, inks):
    return {"format": "lorcana-rust-selfplay-tasks/1", "pair": pair, "start": start,
            "game": pair * 2 + start, "seed": pair, "opening": "mulligan",
            "decks": copy.deepcopy(cards), "deck_kinds": list(names),
            "setup": {"decks_top_first": [d[7:] for d in cards], "hands": [d[:7] for d in cards],
                      "starting": start, "rng_seed": pair + 123},
            "deal": {"role": "promotion_gate", "decks": list(names), "ink_pairs": list(inks)}}


class OperationFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="argon-operation-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.r = self.root / "run"
        self.old = self.root / "old"
        self.candidate = self.root / "candidate.json"
        self.g8 = self.root / "g8.json"
        self.encoder = self.root / "encoder.json"
        self.encoder.write_text("{}\n")
        for p, text in ((self.candidate, b"candidate fixture"), (self.g8, b"G8 fixture")):
            p.with_suffix(".bin").write_bytes(text)
            write_json(p, {"format": "lorcana-cardnet/3", "bin": p.with_suffix(".bin").name,
                           "bin_sha256": hashlib.sha256(text).hexdigest(), "graph_sha256": "graph",
                           "config": {"n_move": 188 if p == self.candidate else 135}})
        binary = self.r / "bin/eval_games"
        binary.parent.mkdir(parents=True)
        binary.write_bytes(b"never-executed native fixture")
        self.patches = [patch.object(OP, "R", self.r), patch.object(OP, "OLD", self.old),
                        patch.object(OP,"BIN",binary),patch.object(OP,"RUNTIME_SHA",OP.sha(binary)),
                        patch.object(OP,"G8_SHA",OP.sha(self.g8.with_suffix(".bin"))),
                        patch.object(OP,"frozen_engine",return_value={"test":"fixture"}),
                        patch.object(OP,"source_artifacts",return_value=[]),patch.object(OP,"SHARDS",2),
                        patch.object(OP,"read_selected",side_effect=lambda path:OP.load(path)),
                        patch.object(OP,"validate_knowledge_audit",side_effect=self.audit_fixture),
                        patch.object(OP, "G8", self.g8), patch.object(OP, "ENC", self.encoder),
                        patch.object(OP, "PHASES", {"gate": (1000, "fixture-gate", 12),
                                                    "confirmation": (2000, "fixture-confirmation", 12)})]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        colors = ["Amber/Amethyst", "Amber/Emerald", "Amber/Ruby", "Amber/Steel",
                  "Amethyst/Ruby", "Amethyst/Sapphire", "Amethyst/Steel", "Emerald/Ruby",
                  "Emerald/Sapphire", "Emerald/Steel", "Ruby/Sapphire", "Sapphire/Steel"]
        self.bank = [{"name": f"source-{i}", "ink_pair": color,
                      "cards": [f"{color}-card-{j}" for j in range(15) for _ in range(4)]}
                     for i, color in enumerate(colors)]
        write_json(self.old / "data/bank-train.json", {"format": "lorcana-fixed-decks/1", "decks": self.bank})
        self.tasks = []
        for i in range(12):
            a, b = self.bank[i], self.bank[(i + 1) % 12]
            for start in (0, 1):
                self.tasks.append(task_fixture(1000 + i, start, [a["cards"], b["cards"]],
                                               [a["name"], b["name"]], [a["ink_pair"], b["ink_pair"]]))
        self.full_tasks_path = self.r / "tasks/gate/all.jsonl"
        write_rows(self.full_tasks_path, self.tasks)
        self.full_manifest_path = self.full_tasks_path.with_name("manifest.json")
        self.manifest = {"sha256": OP.sha(self.full_tasks_path), "role": "promotion_gate",
                         "seed_range": [1000, 1011], "sample_seed": "fixture-gate",
                         "evaluation_games": 48, "deck_mutations": False}
        write_json(self.full_manifest_path, self.manifest)
        self.policy = S.model_identity(self.candidate, self.encoder)
        self.base = S.model_identity(self.g8, self.encoder)
        self.selected_path=self.r/"analysis/selected-candidate.json"
        item={"path":str(self.full_tasks_path),"sha256":OP.sha(self.full_tasks_path)}
        self.selected={"format":"lorcana-argon-expert-game-selection/1","complete":True,"valid":True,
                       "status":"selected","decision_before_fresh_gate":True,"candidate":self.policy,"selected_passes":4,"promotion":False,
                       **{name:dict(item) for name in ("case_file","case_manifest","development_tasks","development_manifest","selection_source","selection_protocol")}}
        self.binding_path=self.r/"inputs/core-runtime-binding.json";write_json(self.binding_path,{"fixture":"immutable core binding"})
        self.core_doc=self.r/"CORE_BINDING.md";self.core_doc.write_text('immutable pre-fit binding addendum fixture\n')
        self.fit_command=self.r/"commands/fit.json";write_json(self.fit_command,{'input_hashes':{str(self.core_doc):OP.sha(self.core_doc),str(self.binding_path):OP.sha(self.binding_path)}})
        self.selected['fit']={'command':{'path':str(self.fit_command),'sha256':OP.sha(self.fit_command)}}
        self.selected.update(runtime_contract={"critic":"candidate:self","mulligan":"originalG8","sims":64},
                             actual_engine_identities={"games":{"test":"fixture"}},
                             core_runtime_binding={"path":str(self.binding_path),"sha256":OP.sha(self.binding_path)},
                             parent_lineage={"fixture":True})
        write_json(self.selected_path,self.selected)

    def audit_fixture(self,audit,task,native,expected):
        audit=Path(audit);path=audit/'result.json'
        if not path.is_file():raise ValueError('missing required knowledge audit')
        return {'knowledge_validation':{'complete':True,'knowledge_failures':0,'replay_failures':0,
                'audits':[{'path':str(path),'sha256':OP.sha(path)}]},
                'auditor_runtime':{'binary':{'path':'fixture-only','sha256':'fixture'},'engine':{'auditor':'fixture'}},'evidence':[]}

    def rewrite_full_manifest(self):
        self.manifest["sha256"] = OP.sha(self.full_tasks_path)
        write_json(self.full_manifest_path, self.manifest)

    def test_full_task_byte_mutation_is_rejected(self):
        self.assertEqual(OP.phase_tasks("gate"), self.tasks)
        self.full_tasks_path.write_text(self.full_tasks_path.read_text() + "\n")
        with self.assertRaisesRegex(RuntimeError, "full task plan changed"):
            OP.phase_tasks("gate")

    def test_source_deck_mutation_is_rejected_even_with_updated_file_hash(self):
        changed = copy.deepcopy(self.tasks)
        changed[0]["decks"][0][0] = "a replacement card"
        write_rows(self.full_tasks_path, changed)
        self.rewrite_full_manifest()
        with self.assertRaisesRegex(RuntimeError, "supplied source deck"):
            OP.phase_tasks("gate")

    def native_run(self, task_path, task_count):
        def side(identity):
            return {"kind": "az", "mulligan": S.NATIVE_VALUE_MULLIGAN, "redeal": "known",
                    "redeals": 1, "gumbel": 0, "sims": None, "scorer": {"kind": "cardnet", **identity},
                    "value_scorer": {"kind":"cardnet",**identity, "extra_hidden_information": False},
                    "mulligan_scorer": {"kind":"cardnet",**self.base}}
        return {"format": "lorcana-rust-eval-run/1", "eval_only": True,
                "tasks_sha256": OP.sha(task_path), "games": task_count * 2, "verify": True,
                "tasks_with_forbid": 0, "identical_search_settings": True, "pilot_seeds": S.SEED_RULE,
                "command": list(map(str,OP.eval_command(task_path,task_path.parent/"native",self.candidate))), "workers":4,
                "settings": {"max_plies": 3000, "az": {"sims": 64, "cpuct": .75,
                    "fpu": S.NATIVE_FPU, "noise": False, "move": "most visited",
                    "immediate_win_guard": {"enabled": True, "version": "certified-winning-turn/2",
                        "max_nodes": 1024, "max_depth": 32}}},
                "sides": {"a": side(self.policy), "b": side(self.base)}, "engine": {"test": "fixture"}}

    def game_row(self, task, run, a_seat, winner):
        status = "draw" if winner is None else "completed"
        setup = task["setup"]
        return {"format": "lorcana-rust-eval/1", "pair": task["pair"], "start": task["start"],
                "a_seat": a_seat, "task_game": task["game"], "seed": task["seed"],
                "game": task["game"] * 2 + a_seat, "engine": run["engine"],
                "sides": run["sides"], "settings": run["settings"], "forbid": None, "verified": True,
                "pilot_seeds": S.pilot_seeds(task["seed"]), "seats": ["a", "b"] if a_seat == 0 else ["b", "a"],
                "decks": task["decks"], "deck_kinds": task["deck_kinds"], "opening": task["opening"],
                "starting_player": setup["starting"], "setup": {"kind": "dealt", "opening": task["opening"],
                    "decks_top_first": setup["decks_top_first"], "hands": setup["hands"],
                    "starting": setup["starting"], "rng_seed": setup["rng_seed"]},
                "status": status, "outcome": "draw" if winner is None else "win", "winner": winner,
                "winner_side": None if winner is None else ("a" if winner == a_seat else "b")}

    def test_native_draw_and_both_physical_seats_are_scored_correctly(self):
        task = self.tasks[0]
        run = self.native_run(self.full_tasks_path, len(self.tasks))
        for a_seat in (0, 1):
            key, score = S.validate_game(self.game_row(task, run, a_seat, None), task, run)
            self.assertEqual(key, (task["pair"], task["start"], a_seat))
            self.assertEqual(score, .5)
            self.assertEqual(S.validate_game(self.game_row(task, run, a_seat, a_seat), task, run)[1], 1)
            self.assertEqual(S.validate_game(self.game_row(task, run, a_seat, 1 - a_seat), task, run)[1], 0)
        bad = self.game_row(task, run, 1, 1)
        bad["winner_side"] = "b"
        with self.assertRaisesRegex(ValueError, "winner side"):
            S.validate_game(bad, task, run)

    def make_shards(self):
        self.cells = {}
        for i in range(2):
            folder = self.r / "outputs" / f"gate-{i:02d}"
            chosen = [t for t in self.tasks if (t["pair"] - 1000) % 2 == i]
            task_path = folder / "tasks.jsonl"
            write_rows(task_path, chosen)
            native = folder / "native"
            run = self.native_run(task_path, len(chosen))
            write_json(native / "run.json", run)
            write_json(folder/"knowledge-audit/result.json",{"fixture":"native replay I/O tested separately"})
            audit=self.audit_fixture(folder/"knowledge-audit",task_path,native,len(chosen)*2)
            write_json(folder / "result.json", {"complete": True, "phase": "gate", "shard": i, "shards": 2,
                        "candidate": self.policy, "baseline": self.base, "runtime_sha256": OP.sha(self.r / "bin/eval_games"),
                        "critic_mode":"candidate:self","knowledge_validation":audit["knowledge_validation"],"auditor_runtime":audit["auditor_runtime"],"tasks_sha256": OP.sha(task_path), "selection_sha256":OP.sha(self.selected_path), "native": str(native)})
            write_json(folder/"games-command.json",{"argv":run["command"],"native_inherits_supervisor_group":True,
                        "process_group":123,"wrapper_pid":123,"service_id":"fixture-service","job_id":"fixture-job"})
            # Only native file I/O is replaced. Actual task/run validation,
            # operation coverage, cluster statistics and gates remain exercised.
            self.cells[str(native)] = {(t["pair"], t["start"], seat): (.5, {}) for t in chosen for seat in (0, 1)}

    def score(self):
        result = self.root / "score-result"
        result.mkdir(exist_ok=True)
        proxy = SimpleNamespace(**{name: getattr(S, name) for name in
            ("model_identity", "validate_tasks", "validate_run")})
        proxy.read_eval = lambda folder, tasks, run, expected: self.cells[str(folder)]
        with patch.object(OP, "module", return_value=proxy):
            OP.score(None, result, SimpleNamespace(phase="gate", candidate=str(self.candidate), shards=2))
        return OP.load(result / "result.json")

    def test_complete_four_cell_draws_are_not_a_pass_or_a_win(self):
        self.make_shards()
        result = self.score()
        self.assertEqual(result["games"], 48)
        self.assertEqual(result["deal_clusters"], 12)
        self.assertEqual(result["score"], .5)
        self.assertEqual(result["standard_error"], 0)
        self.assertFalse(result["passed"])

    def test_uncertainty_uses_deal_clusters_rather_than_individual_cells(self):
        self.make_shards()
        for cells in self.cells.values():
            for key in cells:
                cells[key] = (float(key[0] % 2 == 0), {})
        result = self.score()
        self.assertEqual(result["score"], .5)
        # Six deals are all wins and six are all losses. Four correlated
        # cells per deal must not pretend to be 48 independent games.
        expected = math.sqrt(3 / 11) / math.sqrt(12)
        self.assertAlmostEqual(result["standard_error"], expected, places=14)

    def test_changed_saved_shard_task_hash_is_rejected(self):
        self.make_shards()
        path = self.r / "outputs/gate-00/tasks.jsonl"
        path.write_text(path.read_text() + "\n")
        with self.assertRaisesRegex(RuntimeError, "task identity changed"):
            self.score()

    def test_shard_cannot_change_full_schedule_contents_under_same_game_ids(self):
        self.make_shards()
        folder = self.r / "outputs/gate-00"
        ts = OP.rows(folder / "tasks.jsonl")
        ts[0]["setup"]["hands"][0].reverse()
        write_rows(folder / "tasks.jsonl", ts)
        meta = OP.load(folder / "result.json")
        meta["tasks_sha256"] = OP.sha(folder / "tasks.jsonl")
        write_json(folder / "result.json", meta)
        with self.assertRaisesRegex(RuntimeError, "full task contents"):
            self.score()

    def test_missing_and_overlapping_cells_are_rejected(self):
        self.make_shards()
        native = str(self.r / "outputs/gate-00/native")
        removed_key, removed = self.cells[native].popitem()
        with self.assertRaisesRegex(RuntimeError, "missing full evaluation cells"):
            self.score()
        self.cells[native][removed_key] = removed
        other = str(self.r / "outputs/gate-01/native")
        self.cells[other][removed_key] = removed
        with self.assertRaisesRegex(RuntimeError, "overlapping evaluation cells"):
            self.score()

    def test_changed_runtime_or_candidate_identity_is_rejected(self):
        self.make_shards()
        path = self.r / "outputs/gate-00/result.json"
        original = OP.load(path)
        for field, value in (("runtime_sha256", "different"), ("candidate", {"wrong": True})):
            with self.subTest(field=field):
                write_json(path, dict(original, **{field: value}))
                with self.assertRaisesRegex(RuntimeError, "changed evaluation shard"):
                    self.score()
        write_json(path, original)

    def test_gate_requires_valid_game_selected_candidate(self):
        policy,selection_hash=OP.selected_identity(self.candidate,S)
        self.assertEqual(policy,self.policy);self.assertEqual(selection_hash,OP.sha(self.selected_path))
        for key,value in (("format","old-selection"),("status","no_candidate"),("complete",False),
                          ("valid",False),("candidate",self.base),("decision_before_fresh_gate",False)):
            with self.subTest(key=key):
                write_json(self.selected_path,dict(self.selected,**{key:value}))
                with self.assertRaisesRegex(RuntimeError,"game-selected.*candidate"):
                    OP.selected_identity(self.candidate,S)
        write_json(self.selected_path,self.selected)

    def test_selection_parent_mutation_blocks_gate(self):
        self.full_tasks_path.write_text(self.full_tasks_path.read_text()+"\n")
        with self.assertRaisesRegex(RuntimeError,"selection lineage artifact changed"):
            OP.selected_identity(self.candidate,S)

    def test_frozen_native_command_and_supervisor_provenance_are_checked(self):
        self.make_shards();folder=self.r/"outputs/gate-00";provenance=OP.load(folder/"games-command.json")
        provenance["native_inherits_supervisor_group"]=False;write_json(folder/"games-command.json",provenance)
        with self.assertRaisesRegex(RuntimeError,"supervised command provenance"):
            self.score()

    def test_independent_seed_blocks_are_fixed_and_disjoint(self):
        # Fixture PHASES is intentionally tiny; production constants remain in source.
        text=Path(OP.__file__).read_text()
        self.assertIn("98_250_000_000",text);self.assertIn("98_260_000_000",text)
        self.assertIn("argon-expert-selfplay:gate-001",text);self.assertIn("argon-expert-selfplay:confirmation-001",text)


    def test_candidate_is_its_own_critic_but_openers_stay_G8(self):
        argv=list(map(str,OP.eval_command(self.full_tasks_path,self.r/'native',self.candidate)))
        self.assertEqual(argv[argv.index('--a-value-net')+1],str(self.candidate))
        self.assertEqual(argv[argv.index('--a-mulligan-net')+1],str(self.g8))
    def test_frozen_G8_critic_cannot_silently_discard_the_new_value_head(self):
        self.make_shards();path=self.r/'outputs/gate-00/native/run.json';run=OP.load(path)
        run['sides']['a']['value_scorer']={'kind':'cardnet',**self.base,'extra_hidden_information':False};write_json(path,run)
        with self.assertRaisesRegex(ValueError,'side A SELF.*delegate identity differs'):
            self.score()
    def test_changed_core_binding_blocks_gate_without_running_probes(self):
        self.binding_path.write_text('changed core binding\n')
        with self.assertRaisesRegex(RuntimeError,'source-core binding changed'):
            OP.selected_identity(self.candidate,S)


    def test_selected_pass_count_must_be_a_predeclared_independent_fit(self):
        for value in (0,2,8,16):
            write_json(self.selected_path,dict(self.selected,selected_passes=value))
            with self.assertRaisesRegex(RuntimeError,'generic-fit candidate'):
                OP.selected_identity(self.candidate,S)

    def test_missing_replay_knowledge_audit_blocks_a_whole_strength_score(self):
        self.make_shards();(self.r/'outputs/gate-00/knowledge-audit/result.json').unlink()
        with self.assertRaisesRegex(ValueError,'required knowledge audit'):self.score()

    def test_saved_audit_identity_must_remain_the_exact_same_artifact(self):
        self.make_shards();path=self.r/'outputs/gate-00/knowledge-audit/result.json'
        path.write_text('changed replay audit\n')
        with self.assertRaisesRegex(RuntimeError,'replay-knowledge audit identity changed'):self.score()

    def test_native_wrapper_uses_existing_budget_group_and_explicit_deadline(self):
        text=Path(OP.__file__).read_text()
        self.assertIn('BudgetJob(a.out,a.max_seconds',text)
        self.assertIn("p.add_argument('--max-seconds',type=int,required=True)",text)
        self.assertNotIn('RepairJob(a.out,1720)',text)



if __name__ == "__main__":
    unittest.main()
