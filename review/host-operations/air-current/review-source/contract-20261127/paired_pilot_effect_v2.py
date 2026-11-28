#!/usr/bin/env python3
"""Evaluation-only matched G8 control: remove fixed-deck advantage cell by cell.

Every production input must contain all 4,032 native games on identical tasks.
Own-color routes are exploratory; choosing any route requires a NEW independent gate.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import statistics

MASK = (1 << 64) - 1
# Exact serde_json representation of native Rust f32(0.2), confirmed on both real headers.
NATIVE_FPU = 0.20000000298023224
NATIVE_VALUE_MULLIGAN = "value:4,4,32"
SEED_RULE = "side A: mix64(2^63 + 2 * seed), side B: mix64(2^63 + 2 * seed + 1)"
WITHHELD = {"Amber/Sapphire", "Amethyst/Emerald", "Ruby/Steel"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def load(p):
    return json.loads(Path(p).read_text())


def digest(p):
    h = hashlib.sha256()
    with Path(p).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical_digest(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def jsonl(p):
    with Path(p).open() as f:
        return [json.loads(s) for s in f if s.strip()]


def mix64(x):
    z = (x + 0x9E3779B97F4A7C15) & MASK
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
    return z ^ (z >> 31)


def pilot_seeds(seed):
    base = (1 << 63) | ((seed * 2) & ((1 << 63) - 1))
    return {"a": mix64(base), "b": mix64(base | 1)}


def cluster_effect(rows, z=1.959963984540054):
    """Cell-weighted mean, cluster-robust ratio SE (2/4 cells per own-color deal)."""
    require(bool(rows), "empty effect cohort")
    groups = defaultdict(list)
    for row in rows:
        d = row["candidate_score"] - row["control_score"]
        require(math.isfinite(d) and -1 <= d <= 1, "invalid paired outcome difference")
        groups[row["pair"]].append(d)
    n, g = len(rows), len(groups)
    effect = sum(sum(v) for v in groups.values()) / n
    se = (math.sqrt(g / (g - 1) * sum((sum(v) - effect * len(v)) ** 2 for v in groups.values())) / n
          if g > 1 else None)
    interval = [max(-1.0, effect - z * se), min(1.0, effect + z * se)] if se is not None else None
    return {"cells": n, "deal_clusters": g, "cluster_sizes": dict(sorted(Counter(map(len, groups.values())).items())),
            "candidate_score": sum(r["candidate_score"] for r in rows) / n,
            "matched_g8_control_score": sum(r["control_score"] for r in rows) / n,
            "pilot_effect": effect, "standard_error": se, "interval95": interval,
            "normal_z": z, "uncertainty": "Cell-weighted paired differences; CR1 sandwich SE by original deal, including unequal 2/4-cell clusters. Normal approximation."}


def validate_tasks(tasks, expected_games=4032, require_twelve=True):
    require(len(tasks) * 2 == expected_games, "task count does not imply complete expected games")
    out, paired, colors = {}, defaultdict(list), set()
    for t in tasks:
        require(t.get("format") == "lorcana-rust-selfplay-tasks/1", "unexpected task format")
        pair, start, game, seed = (t.get(k) for k in ("pair", "start", "game", "seed"))
        require(all(type(x) is int for x in (pair, start, game, seed)) and start in (0, 1), "bad integer task identity")
        require(game == pair * 2 + start and game not in out, "duplicate/inconsistent task game")
        require(t.get("deal", {}).get("role") == "promotion_gate", "tasks are not reserved gate deals")
        inks = t.get("deal", {}).get("ink_pairs")
        require(isinstance(inks, list) and len(inks) == 2 and all(isinstance(x, str) for x in inks), "missing own-deck ink pairs")
        colors.update(inks)
        require(t.get("setup", {}).get("starting") in (0, 1), "missing dealt starting player")
        require(t.get("opening", "keep") in ("keep", "mulligan"), "invalid opening")
        require(len(t.get("decks", [])) == 2 and len(t.get("deck_kinds", [])) == 2, "missing decks/kinds")
        out[game] = t
        paired[pair].append(t)
    for pair, ts in paired.items():
        require(len(ts) == 2 and {t["start"] for t in ts} == {0, 1}, "deal lacks both start labels")
        require({t["setup"]["starting"] for t in ts} == {0, 1}, "deal lacks both starting seats")
        a, b = sorted(ts, key=lambda t: t["start"])
        sa, sb = dict(a["setup"]), dict(b["setup"])
        sa.pop("starting"); sb.pop("starting")
        require(sa == sb and all(a.get(k) == b.get(k) for k in ("seed", "decks", "deck_kinds", "opening", "deal")), "paired starts changed deal/deck metadata")
    if require_twelve:
        require(len(colors) == 12 and not colors & WITHHELD, "expected only the twelve training pairs")
    return out, colors


def model_identity(path, encoder):
    path, encoder = Path(path).resolve(), Path(encoder).resolve()
    h = load(path)
    binary = h.get("bin")
    require(isinstance(binary, str) and Path(binary).name == binary, "invalid model sidecar path")
    b = path.with_name(binary)
    require(h.get("bin_sha256") == digest(b), "model sidecar hash differs from header")
    return {"net_file": str(path), "net_sha256": digest(path), "bin_sha256": digest(b),
            "encoder_file": str(encoder), "encoder_sha256": digest(encoder), "graph_sha256": h.get("graph_sha256"),
            "config": h.get("config")}


def validate_side(side, policy, baseline, label):
    require(side.get("kind") == "az" and side.get("mulligan") == NATIVE_VALUE_MULLIGAN and side.get("redeal") == "known", label + ": incorrect pilot/opening/redeal")
    require(side.get("redeals") == 1 and side.get("gumbel") == 0 and side.get("sims") is None, label + ": per-side search override")
    scorer = side.get("scorer", {})
    require(scorer.get("kind") == "cardnet", label + ": not CardNet")
    for key in ("net_file", "net_sha256", "bin_sha256", "encoder_file", "encoder_sha256", "graph_sha256", "config"):
        require(scorer.get(key) == policy[key], label + ": policy identity differs: " + key)
    for name in ("value_scorer", "mulligan_scorer"):
        d = side.get(name, {})
        for key in ("net_file", "net_sha256", "bin_sha256", "encoder_sha256"):
            require(d.get(key) == baseline[key], label + ": G8 delegate differs: " + name + "/" + key)
    require(side["value_scorer"].get("extra_hidden_information") is False and side["value_scorer"].get("graph_sha256") == baseline["graph_sha256"], label + ": critic visibility/graph differs")


def validate_run(run, task_sha, expected_games, policy, baseline, binary):
    require(run.get("format") == "lorcana-rust-eval-run/1" and run.get("eval_only") is True, "not a native evaluation header")
    require(run.get("tasks_sha256") == task_sha and run.get("games") == expected_games and run.get("verify") is True, "runtime tasks/count/verification mismatch")
    require(run.get("tasks_with_forbid") == 0 and run.get("identical_search_settings") is True, "forbidden action or asymmetric search")
    require(run.get("pilot_seeds") == SEED_RULE, "RNG seed scheme differs")
    require(Path(run.get("command", [""])[0]).resolve() == Path(binary).resolve(), "runtime binary path differs")
    az = run.get("settings", {}).get("az", {})
    require(all(az.get(k) == v for k, v in {"sims":64,"cpuct":.75,"fpu":NATIVE_FPU,"noise":False,"move":"most visited"}.items()), "search config differs")
    require(az.get("immediate_win_guard") == {"enabled":True,"version":"certified-winning-turn/2","max_nodes":1024,"max_depth":32}, "guard config differs")
    require(run.get("settings", {}).get("max_plies") == 3000, "ply budget differs")
    validate_side(run.get("sides", {}).get("a", {}), policy, baseline, "side A")
    validate_side(run.get("sides", {}).get("b", {}), baseline, baseline, "side B")


def validate_game(row, task, run):
    require(row.get("format") == "lorcana-rust-eval/1", "unexpected native game format")
    pair, start, a_seat = row.get("pair"), row.get("start"), row.get("a_seat")
    require(type(a_seat) is int and a_seat in (0, 1), "invalid A seat")
    require(row.get("task_game") == task["game"] and pair == task["pair"] and start == task["start"] and row.get("seed") == task["seed"], "game/task identity mismatch")
    require(row.get("game") == task["game"] * 2 + a_seat, "native match ID mismatch")
    require(row.get("engine") == run.get("engine") and row.get("sides") == run.get("sides") and row.get("settings") == run.get("settings"), "per-game engine/model/config differs from header")
    require(row.get("forbid") is None and row.get("verified") is True, "unverified or modified-action game")
    require(row.get("pilot_seeds") == pilot_seeds(task["seed"]), "per-game RNG seeds differ")
    require(row.get("seats") == (["a", "b"] if a_seat == 0 else ["b", "a"]), "seat-role mapping mismatch")
    require(row.get("decks") == task["decks"] and row.get("deck_kinds") == task["deck_kinds"], "provided deck identity changed")
    opening, setup = task.get("opening", "keep"), task["setup"]
    require(row.get("opening") == opening and row.get("starting_player") == setup["starting"], "opening/starting player changed")
    rs = row.get("setup", {})
    require(rs.get("kind") == "dealt" and rs.get("opening") == opening, "dealt setup kind/opening differs")
    for key in ("decks_top_first", "hands", "starting"):
        require(rs.get(key) == setup[key], "exact initial setup differs: " + key)
    require(rs.get("rng_seed") == setup.get("rng_seed", task["seed"]), "engine RNG seed changed")
    if row.get("status") == "draw":
        require(row.get("outcome") == "draw" and row.get("winner") is None and row.get("winner_side") is None, "inconsistent draw")
        score = .5
    else:
        require(row.get("status") == "completed" and row.get("outcome") == "win" and row.get("winner") in (0, 1), "error/unfinished/inconsistent result")
        require(row.get("winner_side") == ("a" if row["winner"] == a_seat else "b"), "winner side inconsistent with seat")
        score = float(row["winner_side"] == "a")
    return (pair, start, a_seat), score


def read_eval(folder, tasks, run, expected_games=4032):
    folder = Path(folder)
    require((folder / "EVAL_ONLY").is_file(), "native evaluation marker missing")
    cells, game_ids = {}, set()
    for path in sorted(folder.glob("eval-*.jsonl")):
        for row in jsonl(path):
            t = tasks.get(row.get("task_game"))
            require(t is not None, "unknown task game")
            key, score = validate_game(row, t, run)
            require(key not in cells and row["game"] not in game_ids, "duplicate result cell/match ID")
            cells[key] = (score, row)
            game_ids.add(row["game"])
    expected = {(t["pair"], t["start"], seat) for t in tasks.values() for seat in (0, 1)}
    require(set(cells) == expected and len(cells) == expected_games, "missing/extra evaluation cells")
    summary = load(folder / "summary.json")
    wins = Counter(row[1]["winner_side"] for row in cells.values())
    require(summary.get("games") == expected_games and summary.get("errors") == 0 and summary.get("unfinished") == 0, "invalid native summary counts")
    require(summary.get("verify", {}).get("checked") == expected_games and summary.get("verify", {}).get("failed") == [], "summary verification incomplete")
    require(summary.get("wins") == {"a":wins["a"],"b":wins["b"]} and summary.get("draws") == wins[None], "summary outcomes do not match game records")
    require(summary.get("engine") == run.get("engine"), "summary engine differs")
    return cells


def compare(candidate, control, tasks, family=12):
    require(set(candidate) == set(control), "candidate/control cells differ")
    joined = []
    invariant = ("game", "task_game", "pair", "start", "seed", "a_seat", "seats", "pilot_seeds", "decks", "deck_ids", "deck_kinds", "setup", "opening", "starting_player", "engine", "settings", "forbid")
    by_task = {(t["pair"], t["start"]):t for t in tasks.values()}
    for key in sorted(candidate):
        a, ar = candidate[key]
        b, br = control[key]
        require(all(ar.get(k) == br.get(k) for k in invariant), "matched candidate/control identity changed")
        t = by_task[key[:2]]
        joined.append({"pair":key[0],"start":key[1],"a_seat":key[2],"game":ar["game"],"ink_pair":t["deal"]["ink_pairs"][key[2]],"candidate_score":a,"control_score":b,"pilot_effect":a-b})
    by_ink = defaultdict(list)
    for row in joined:
        by_ink[row["ink_pair"]].append(row)
    require(len(by_ink) <= family, "family bound smaller than exported color routes")
    z_family = statistics.NormalDist().inv_cdf(1 - .05 / (2 * family))
    routes = {}
    for color, rows in sorted(by_ink.items()):
        r = cluster_effect(rows)
        r["familywise_interval95"] = cluster_effect(rows, z_family)["interval95"]
        r["familywise_z"] = z_family
        r["exploratory"] = True
        routes[color] = r
    return {"overall":cluster_effect(joined),"by_candidate_own_ink_pair":routes,"matched_cells":joined}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("candidate-eval","control-eval","tasks","candidate-net","baseline-net","encoder","eval-binary","out"):
        p.add_argument("--"+name, required=True, type=Path)
    a = p.parse_args()
    require(not a.out.exists(), "refuse to overwrite analysis")
    tasks, colors = validate_tasks(jsonl(a.tasks))
    baseline, candidate = model_identity(a.baseline_net,a.encoder), model_identity(a.candidate_net,a.encoder)
    cr, br = load(a.candidate_eval/"run.json"), load(a.control_eval/"run.json")
    validate_run(cr,digest(a.tasks),4032,candidate,baseline,a.eval_binary)
    validate_run(br,digest(a.tasks),4032,baseline,baseline,a.eval_binary)
    require(cr["settings"] == br["settings"] and cr["engine"] == br["engine"], "candidate/control runtime config/source identity differs")
    require({k:v for k,v in cr["sides"]["b"].items() if k != "name"} == {k:v for k,v in br["sides"]["b"].items() if k != "name"}, "B role changed between candidate/control")
    results = compare(read_eval(a.candidate_eval,tasks,cr),read_eval(a.control_eval,tasks,br),tasks)
    require(set(results["by_candidate_own_ink_pair"]) == colors, "a declared own-color route has no results")
    provenance = {"tasks":str(a.tasks),"tasks_sha256":digest(a.tasks),"models":{"candidate":candidate,"baseline":baseline},
        "runtime_binary":str(a.eval_binary),"runtime_binary_current_sha256":digest(a.eval_binary),"engine_identity":cr["engine"],"runtime_settings_sha256":canonical_digest(cr["settings"]),
        "analysis_source_sha256":digest(Path(__file__)),"previous_analysis_source_sha256":digest(Path(__file__).with_name("paired_pilot_effect.py")),
        "schema_adjustments":["Require exact native Rust f32(0.2) serialization 0.20000000298023224.","Require native default value-mulligan expansion value:4,4,32."],
        "candidate_run_sha256":digest(a.candidate_eval/"run.json"),"control_run_sha256":digest(a.control_eval/"run.json"),
        "record_files":{str(f):digest(f) for folder in (a.candidate_eval,a.control_eval) for f in sorted(folder.glob("eval-*.jsonl"))}}
    report = {"format":"lorcana-matched-control-pilot-effect/1","valid":True,"expected_games_each":4032,"evaluation_only":True,"promotion":False,
        "method":"Per matching deal/start/A-seat cell, candidate A score minus G8-control A score; cluster by original deal. Removes observed fixed-deck/start/role advantage for these matched cells.",
        "interpretation":["Global candidate win rate remains the primary head-to-head result; per-color raw win rates mix pilot and deck strength.","Own-color effects are exploratory, including their ordinary and twelve-route Bonferroni normal intervals.","A positive route estimate is not a proven specialist or a promotion rule. Any routing hypothesis requires a separately pinned fresh independent gate.","These outcomes and EVAL_ONLY records must never become training data.","Matching removes the measured control advantage on these deals; it does not establish performance on every matchup or tournament population.","Binary hash records the executable currently at the native command path; the native header itself records built engine identity, not a launch-time executable hash."],
        "provenance":provenance,**results}
    a.out.mkdir(parents=True)
    (a.out/"EVAL_ONLY").write_text("Matched-control evaluation analysis; never use as neural training data or promotion evidence. Exploratory routing hypotheses require a fresh independent gate.\n")
    (a.out/"report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    lines=["Matched-control pilot effects (exploratory)","",f"Overall raw candidate A score: {report['overall']['candidate_score']:.2%}",f"Matched G8 control A score: {report['overall']['matched_g8_control_score']:.2%}",f"Overall paired pilot effect: {report['overall']['pilot_effect']:+.2%}","","| Candidate's own colors | Candidate raw | G8 control raw | Paired effect | 95% interval | Cells | Deals |","|---|---:|---:|---:|---|---:|---:|"]
    for color,r in report["by_candidate_own_ink_pair"].items():
        interval = (f"[{r['interval95'][0]:+.2%}, {r['interval95'][1]:+.2%}]"
                    if r["interval95"] is not None else "insufficient independent deals")
        lines.append(f"| {color} | {r['candidate_score']:.2%} | {r['matched_g8_control_score']:.2%} | {r['pilot_effect']:+.2%} | {interval} | {r['cells']} | {r['deal_clusters']} |")
    lines += ["","All color results are exploratory. The JSON also includes simultaneous twelve-route intervals. Routing requires a fresh independent gate."]
    (a.out/"REPORT.md").write_text("\n".join(lines)+"\n")
    print(json.dumps({"valid":True,"overall":report["overall"],"routes":len(report["by_candidate_own_ink_pair"]),"promotion":False}))


if __name__ == "__main__":
    main()
