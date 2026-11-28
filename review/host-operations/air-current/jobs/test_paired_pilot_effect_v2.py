"""Synthetic checks only; source prepared for execution on Air."""
import copy
import json
import math
from pathlib import Path
import tempfile
import unittest
import paired_pilot_effect_v2 as S


def tasks(pair=7):
    result = []
    for start in (0, 1):
        result.append({"format":"lorcana-rust-selfplay-tasks/1","pair":pair,"start":start,"game":2*pair+start,"seed":pair,
            "opening":"mulligan","decks":[["A"],["B"]],"deck_kinds":["deck-A","deck-B"],
            "setup":{"decks_top_first":[["A"],["B"]],"hands":[["H1"],["H2"]],"starting":start,"rng_seed":99},
            "deal":{"role":"promotion_gate","ink_pairs":["Amber/Ruby","Emerald/Steel"]}})
    return result


def header():
    return {"engine":{"commit":"same"},"sides":{"a":{"name":"candidate"},"b":{"name":"G8"}},
        "settings":{"az":{"sims":64}}}


def game(t, a_seat, run, winner=0):
    setup = dict(t["setup"], kind="dealt", opening="mulligan", deck_ids_top_first=[[1],[2]],hand_ids=[[3],[4]])
    return {"format":"lorcana-rust-eval/1","game":t["game"]*2+a_seat,"task_game":t["game"],"pair":t["pair"],"start":t["start"],"seed":t["seed"],"a_seat":a_seat,
        "seats":["a","b"] if a_seat==0 else ["b","a"],"pilot_seeds":S.pilot_seeds(t["seed"]),
        "engine":copy.deepcopy(run["engine"]),"settings":copy.deepcopy(run["settings"]),"sides":copy.deepcopy(run["sides"]),"forbid":None,"verified":True,
        "decks":t["decks"],"deck_ids":[[1],[2]],"deck_kinds":t["deck_kinds"],"setup":setup,"opening":"mulligan","starting_player":t["setup"]["starting"],
        "status":"completed","outcome":"win","winner":winner,"winner_side":"a" if winner==a_seat else "b"}


def cells(ts, run):
    result = {}
    for t in ts:
        for seat in (0,1):
            row=game(t,seat,run)
            key,score=S.validate_game(row,t,run)
            result[key]=(score,row)
    return result


class EffectTests(unittest.TestCase):
    def test_unequal_cluster_sizes_use_cell_weights_and_ratio_se(self):
        rows=[{"pair":1,"candidate_score":1.,"control_score":0.} for _ in range(2)]
        rows += [{"pair":2,"candidate_score":0.,"control_score":0.} for _ in range(4)]
        r=S.cluster_effect(rows)
        self.assertAlmostEqual(r["pilot_effect"],1/3)
        self.assertAlmostEqual(r["standard_error"],4/9)
        self.assertEqual(r["cluster_sizes"],{2:1,4:1})

    def test_strong_deck_raw_score_does_not_become_pilot_gain(self):
        ts=tasks();run=header();c=cells(ts,run)
        r=S.compare(c,copy.deepcopy(c),{t["game"]:t for t in ts},family=2)
        self.assertEqual(r["overall"]["pilot_effect"],0.)
        self.assertEqual(r["by_candidate_own_ink_pair"]["Amber/Ruby"]["candidate_score"],1.)
        self.assertEqual(r["by_candidate_own_ink_pair"]["Emerald/Steel"]["candidate_score"],0.)
        self.assertTrue(all(x["pilot_effect"]==0. for x in r["by_candidate_own_ink_pair"].values()))

    def test_same_cell_identity_must_match_even_if_scores_identical(self):
        ts=tasks();run=header();c=cells(ts,run);control=copy.deepcopy(c)
        next(iter(control.values()))[1]["deck_ids"]=[[9],[2]]
        with self.assertRaisesRegex(ValueError,"matched candidate/control identity"):
            S.compare(c,control,{t["game"]:t for t in ts},family=2)

    def test_no_single_cluster_confidence_claim(self):
        r=S.cluster_effect([{"pair":1,"candidate_score":1.,"control_score":0.}])
        self.assertIsNone(r["standard_error"])
        self.assertIsNone(r["interval95"])


class IdentityTests(unittest.TestCase):
    def test_game_seed_setup_and_role_mutations_rejected(self):
        t=tasks()[0];run=header();original=game(t,0,run)
        mutations=[lambda r:r.update(game=123),lambda r:r.update(seed=t["seed"]+1),
            lambda r:r["pilot_seeds"].update(a=1),lambda r:r["setup"].update(rng_seed=3),
            lambda r:r.update(seats=["b","a"]),lambda r:r.update(winner_side="b"),
            lambda r:r["settings"]["az"].update(sims=1024)]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                r=copy.deepcopy(original);mutate(r)
                with self.assertRaises(ValueError):S.validate_game(r,t,run)

    def test_pair_task_cards_and_initial_hands_cannot_drift(self):
        ts=tasks();S.validate_tasks(ts,4,False)
        ts[1]["setup"]["hands"]=[["different"],["H2"]]
        with self.assertRaisesRegex(ValueError,"changed deal"):
            S.validate_tasks(ts,4,False)

    def test_complete_native_cells_required_and_duplicate_rejected(self):
        ts=tasks();run=header();mapping={t["game"]:t for t in ts}
        rows=[game(t,s,run) for t in ts for s in (0,1)]
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/"EVAL_ONLY").write_text("eval")
            summary={"games":4,"errors":0,"unfinished":0,"verify":{"checked":4,"failed":[]},"wins":{"a":2,"b":2},"draws":0,"engine":run["engine"]}
            (p/"summary.json").write_text(json.dumps(summary))
            def write(rs):(p/"eval-00.jsonl").write_text("\n".join(json.dumps(x) for x in rs)+"\n")
            write(rows);self.assertEqual(len(S.read_eval(p,mapping,run,4)),4)
            write(rows[:-1])
            with self.assertRaisesRegex(ValueError,"missing/extra"):S.read_eval(p,mapping,run,4)
            write(rows+[rows[0]])
            with self.assertRaisesRegex(ValueError,"duplicate"):S.read_eval(p,mapping,run,4)

    def test_runtime_guard_or_model_drift_rejected(self):
        policy={"net_file":"/candidate.json","net_sha256":"c","bin_sha256":"cb","encoder_file":"/encoder.json","encoder_sha256":"e","graph_sha256":"g","config":{}}
        baseline=dict(policy,net_file="/G8.json",net_sha256="b",bin_sha256="bb")
        def side(model):
            d={k:baseline[k] for k in ("net_file","net_sha256","bin_sha256","encoder_sha256")}
            return {"kind":"az","mulligan":S.NATIVE_VALUE_MULLIGAN,"redeal":"known","redeals":1,"gumbel":0,"sims":None,"scorer":dict(model,kind="cardnet"),
                "value_scorer":dict(d,extra_hidden_information=False,graph_sha256="g"),"mulligan_scorer":d}
        run={"format":"lorcana-rust-eval-run/1","eval_only":True,"tasks_sha256":"t","games":4032,"verify":True,"tasks_with_forbid":0,"identical_search_settings":True,
            "pilot_seeds":S.SEED_RULE,"command":["/binary"],"sides":{"a":side(policy),"b":side(baseline)},
            "settings":{"max_plies":3000,"az":{"sims":64,"cpuct":.75,"fpu":S.NATIVE_FPU,"noise":False,"move":"most visited",
                "immediate_win_guard":{"enabled":True,"version":"certified-winning-turn/2","max_nodes":1024,"max_depth":32}}}}
        S.validate_run(run,"t",4032,policy,baseline,Path("/binary"))
        bad=copy.deepcopy(run);bad["settings"]["az"]["immediate_win_guard"]["enabled"]=False
        with self.assertRaisesRegex(ValueError,"guard"):S.validate_run(bad,"t",4032,policy,baseline,Path("/binary"))
        bad=copy.deepcopy(run);bad["sides"]["a"]["scorer"]["bin_sha256"]="other"
        with self.assertRaisesRegex(ValueError,"policy identity"):S.validate_run(bad,"t",4032,policy,baseline,Path("/binary"))


class ActualNativeSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample=json.loads((Path(__file__).resolve().parent.parent/"analysis/native-schema-sample.json").read_text())

    def test_real_candidate_and_control_runtime_headers(self):
        keys=("net_file","net_sha256","bin_sha256","encoder_file","encoder_sha256","graph_sha256","config")
        for label in ("candidate","control"):
            with self.subTest(label=label):
                run=self.sample[label]["run"]
                policy={k:run["sides"]["a"]["scorer"][k] for k in keys}
                baseline={k:run["sides"]["b"]["scorer"][k] for k in keys}
                S.validate_run(run,run["tasks_sha256"],4032,policy,baseline,Path(run["command"][0]))
                bad=copy.deepcopy(run);bad["sides"]["a"]["mulligan"]="value:8,4,32"
                with self.assertRaisesRegex(ValueError,"opening/redeal"):
                    S.validate_run(bad,run["tasks_sha256"],4032,policy,baseline,Path(run["command"][0]))

    def test_real_records_consistent_with_runtime_and_dealt_setup(self):
        for label in ("candidate","control"):
            with self.subTest(label=label):
                run=self.sample[label]["run"];row=self.sample[label]["record"]
                task={k:row[k] for k in ("pair","start","seed","opening","decks","deck_kinds")}
                task["game"]=row["task_game"]
                task["setup"]={k:row["setup"][k] for k in ("decks_top_first","hands","starting","rng_seed")}
                key,_=S.validate_game(row,task,run)
                self.assertEqual(key,(row["pair"],row["start"],row["a_seat"]))


if __name__ == "__main__":
    unittest.main()
