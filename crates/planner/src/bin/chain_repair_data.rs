//! Replay the unchanged student trajectories, encode versioned actions, and
//! verify a fixed sample of pairwise teaching proposals in fresh hidden worlds.
//!
//! This is a data producer, never a fitter, game gate, deckbuilder or promoter.
//! `prepare` fixes the sample before any verification search. `verify` is
//! resumable and sharded. `assemble` refuses incomplete verification evidence.
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::fs::File;
use std::io::{BufRead, BufReader, BufWriter, Write};
use std::path::{Path, PathBuf};
use std::time::Instant;

use lorcana_engine::{db, Game, Move, Outcome, Rng};
use lorcana_planner::az::{AzConfig, PilotNet, RootForce, Search};
use lorcana_planner::cardnet::record::{self as cnrecord, ObsRecord, Origin, NO_MOVE};
use lorcana_planner::cardnet::{MoveObs, MOVE_CONTRACT_V6};
use lorcana_planner::cardnet_pilot::{self, CardNetPilot};
use lorcana_planner::cardnet_train::Records;
use lorcana_planner::net::{sha256_file, sha256_hex};
use lorcana_planner::record;
use lorcana_planner::tasks::{mix64, read_tasks};
use serde_json::{json, Value};

const PREPARED: &str = "lorcana-cardnet-repair-prepared/1";
const DATA: &str = "lorcana-cardnet-repair-data/1";
const SUMMARY: &str = "lorcana-cardnet-repair-summary/1";
const VERIFICATION: &str = "lorcana-cardnet-repair-verification/1";
const SAMPLE_SEED: u64 = 96_780_000_000;
const WORLD_SEED: u64 = 96_790_000_000;
const HELD: [&str; 3] = ["Amber/Sapphire", "Amethyst/Emerald", "Ruby/Steel"];

fn fail(s: &str) -> ! { eprintln!("chain_repair_data: {s}"); std::process::exit(2) }
fn need<T, E: std::fmt::Display>(r: Result<T, E>) -> T { r.unwrap_or_else(|e| fail(&e.to_string())) }
fn read_json(p: &Path) -> Value { need(serde_json::from_slice(&need(std::fs::read(p)))) }
fn write_json(p: &Path, v: &Value) { need(std::fs::write(p, need(serde_json::to_vec_pretty(v)))); }
fn emit(w: &mut impl Write, v: &Value) { need(writeln!(w, "{v}")); }
fn hash(p: &Path) -> String { need(sha256_file(p)) }
fn no_eval(p: &Path) {
    let p = need(p.canonicalize());
    if p.ancestors().any(|q| q.join("EVAL_ONLY").exists()) { fail("evaluation-only source refused"); }
}
fn key(v: &Value) -> (u64, u32) {
    (v["game"].as_u64().unwrap_or_else(|| fail("missing game key")),
     v["ply"].as_u64().and_then(|x| u32::try_from(x).ok()).unwrap_or_else(|| fail("missing ply key")))
}
fn lines(p: &Path) -> Vec<Value> {
    BufReader::new(need(File::open(p))).lines().filter_map(|line| {
        let line = need(line); (!line.trim().is_empty()).then(|| need(serde_json::from_str(&line)))
    }).collect()
}
fn probabilities(xs: &[f32]) -> Vec<f64> {
    if xs.is_empty() || xs.iter().any(|x| !x.is_finite()) { fail("invalid raw policy logits"); }
    let m = xs.iter().copied().fold(f32::NEG_INFINITY, f32::max);
    let mut p: Vec<f64> = xs.iter().map(|&x| f64::from(x - m).exp()).collect();
    let z: f64 = p.iter().sum(); for x in &mut p { *x /= z; } p
}
fn maxset(p: &[f64]) -> Vec<usize> {
    let m = p.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    p.iter().enumerate().filter_map(|(i, &x)| (x == m).then_some(i)).collect()
}
fn canonical(r: &ObsRecord) -> ObsRecord { need(cnrecord::decode(&cnrecord::encode(r))) }
fn number(v: &Value, name: &str) -> usize {
    v[name].as_u64().and_then(|x| usize::try_from(x).ok()).unwrap_or_else(|| fail(&format!("invalid {name}")))
}
fn values_f64(v: &Value) -> Vec<f64> {
    v.as_array().unwrap_or_else(|| fail("expected numeric array")).iter().map(|x| x.as_f64().filter(|x| x.is_finite()).unwrap_or_else(|| fail("nonfinite numeric array"))).collect()
}
fn index_list(v: &Value) -> Vec<usize> {
    v.as_array().unwrap_or_else(|| fail("expected index array")).iter().map(|x| x.as_u64().and_then(|x| usize::try_from(x).ok()).unwrap_or_else(|| fail("invalid index"))).collect()
}

#[derive(Clone)]
struct Opts {
    stage: String, source: PathBuf, prepared: PathBuf, out: PathBuf,
    net: PathBuf, actor_init: PathBuf, encoder: PathBuf, verification: Vec<PathBuf>,
    max_positions: usize, sample_seed: u64, world_seed: u64, worlds: usize,
    sims: usize, min_visits: u32, shard_index: usize, shards: usize, workers: usize,
    budget_seconds: u64, resume: bool,
}
fn opts() -> Opts {
    let mut o = Opts { stage: String::new(), source: PathBuf::new(), prepared: PathBuf::new(), out: PathBuf::new(),
        net: PathBuf::new(), actor_init: PathBuf::new(), encoder: PathBuf::new(), verification: Vec::new(),
        max_positions: 1024, sample_seed: SAMPLE_SEED, world_seed: WORLD_SEED, worlds: 4,
        sims: 256, min_visits: 64, shard_index: 0, shards: 1, workers: 4, budget_seconds: 1500, resume: false };
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        let mut v = || args.next().unwrap_or_else(|| fail("missing flag value"));
        match a.as_str() {
            "--stage" => o.stage = v(), "--source" => o.source = v().into(), "--prepared" => o.prepared = v().into(),
            "--out" => o.out = v().into(), "--net" => o.net = v().into(), "--actor-init" => o.actor_init = v().into(),
            "--encoder" => o.encoder = v().into(), "--verification" => o.verification.push(v().into()),
            "--max-positions" => o.max_positions = need(v().parse()), "--sample-seed" => o.sample_seed = need(v().parse()),
            "--world-seed" => o.world_seed = need(v().parse()), "--worlds" => o.worlds = need(v().parse()),
            "--sims" => o.sims = need(v().parse()), "--min-visits" => o.min_visits = need(v().parse()),
            "--shard-index" => o.shard_index = need(v().parse()), "--shards" => o.shards = need(v().parse()),
            "--workers" => o.workers = need(v().parse()),
            "--budget-seconds" => o.budget_seconds = need(v().parse()), "--resume" => o.resume = true,
            "--help" => { println!("chain_repair_data --stage prepare --source COMPLETE_ONPOLICY_AGGREGATE --net ORIGINAL_G8.json --actor-init MIGRATED_V6.json --encoder ENC.json --out NEWDIR [--max-positions 1024 --sample-seed 96780000000]\nchain_repair_data --stage verify --prepared PREPARED_DIR --out SHARD_DIR [--shard-index 0 --shards 1 --worlds 4 --sims 256 --min-visits 64 --world-seed 96790000000 --workers 4 --budget-seconds 1500 --resume]\nchain_repair_data --stage assemble --prepared PREPARED_DIR --verification SHARD_DIR [--verification OTHER_SHARD ...] --out NEWDIR\nAll source trajectories/decks stay unchanged; no fitting, game gate, deck mutation or promotion. Fresh-world evidence is pairwise heuristic, not optimality proof. Resume never changes a pinned sample or recipe. Workers are 1 or 4 scoped world workers; worlds are collected in original index order."); std::process::exit(0) },
            _ => fail(&format!("unknown flag {a}")),
        }
    }
    if !["prepare", "verify", "assemble"].contains(&o.stage.as_str()) || o.out.as_os_str().is_empty() { fail("--stage and --out required; see --help"); }
    if o.stage == "prepare" && [o.source.as_os_str(), o.net.as_os_str(), o.actor_init.as_os_str(), o.encoder.as_os_str()].iter().any(|x| x.is_empty()) { fail("prepare requires source, net, actor-init and encoder"); }
    if o.stage != "prepare" && o.prepared.as_os_str().is_empty() { fail("verify/assemble requires --prepared"); }
    if o.max_positions == 0 || o.worlds < 2 || o.shards == 0 || o.shard_index >= o.shards || ![1,4].contains(&o.workers) || o.sims < 2 * o.min_visits as usize + 1 || o.budget_seconds == 0 || o.budget_seconds > 1720 { fail("invalid bounded sampling/search/shard/worker budget"); }
    o
}

fn checkpoint(net: &Path, encoder: &Path) -> Value {
    no_eval(net); no_eval(encoder);
    let net = need(net.canonicalize()); let encoder = need(encoder.canonicalize());
    let h = lorcana_planner::cardnet::model::read_header(&net).unwrap_or_else(|e| fail(&e));
    let bin = h["bin"].as_str().unwrap_or_else(|| fail("model has no bin sidecar"));
    if Path::new(bin).file_name().and_then(|x| x.to_str()) != Some(bin) { fail("model binary must be a local filename"); }
    let bp = net.with_file_name(bin); no_eval(&bp);
    json!({"path":net,"net":net,"header_sha256":hash(&net),"bin_sha256":hash(&bp),"encoder":encoder,"encoder_sha256":hash(&encoder)})
}
fn game_files(source: &Path, run: &Value) -> Vec<PathBuf> {
    let mut dirs = Vec::new();
    if let Some(children) = run["aggregation"]["children"].as_array() {
        for c in children {
            let p = PathBuf::from(c["directory"].as_str().unwrap_or_else(|| fail("child missing directory")));
            no_eval(&p);
            if hash(&p.join("run.json")) != c["run_sha256"] || hash(&p.join("summary.json")) != c["summary_sha256"] { fail("child source metadata changed"); }
            dirs.push(p);
        }
    } else { dirs.push(source.to_path_buf()); }
    let mut files = Vec::new();
    for dir in dirs {
        let mut xs: Vec<_> = need(std::fs::read_dir(&dir)).map(|e| need(e).path()).filter(|p| p.file_name().and_then(|n| n.to_str()).is_some_and(|s| s.starts_with("games-") && s.ends_with(".jsonl"))).collect();
        xs.sort(); files.extend(xs);
    }
    if files.is_empty() { fail("no source game files"); }
    files
}
fn source_contract(source: &Path, original: &Value) -> (Value, Vec<PathBuf>, Vec<PathBuf>, PathBuf) {
    no_eval(source); let run = read_json(&source.join("run.json")); let summary = read_json(&source.join("summary.json"));
    if ![Some("lorcana-cardnet-onpolicy-teacher-data/1"),Some("lorcana-cardnet-onpolicy-teacher-data-aggregate/1")].contains(&run["format"].as_str()) || run["cnr_format"] != cnrecord::FORMAT || run["training_data"] != true || run["policy_updates"] != 0 || run["deck_mutations"] != false || run["deck_search"] != false || run["verify"] != true || summary["valid"] != true { fail("source is not complete verified immutable training collection"); }
    if run["checkpoint"]["bin_sha256"] != original["bin_sha256"] || run["checkpoint"]["encoder_sha256"] != original["encoder_sha256"] { fail("source checkpoint differs from supplied originalG8"); }
    let games = number(&run, "games");
    if games == 0 || ["games", "expected_games", "completed", "verified_games"].iter().any(|k| summary[*k].as_u64() != Some(games as u64)) || ["errors", "unfinished", "missing_games", "verify_failed"].iter().any(|k| summary[*k].as_u64() != Some(0)) { fail("incomplete source game verification"); }
    let mut cnrs = Vec::new();
    for v in summary["record_files"].as_array().unwrap_or_else(|| fail("source CNR manifest missing")) {
        let p = PathBuf::from(v["path"].as_str().unwrap_or_else(|| fail("CNR path missing"))); no_eval(&p);
        if hash(&p) != v["sha256"] { fail("source CNR hash changed"); } cnrs.push(p);
    }
    let tasks = PathBuf::from(run["tasks"].as_str().unwrap_or_else(|| fail("source immutable tasks missing"))); no_eval(&tasks);
    if hash(&tasks) != run["tasks_sha256"] { fail("source tasks changed"); }
    let games_files = game_files(source, &run);
    let provenance = json!({"directory":need(source.canonicalize()),"run_sha256":hash(&source.join("run.json")),"summary_sha256":hash(&source.join("summary.json")),
        "games":games,"records":summary["decisions"],"checkpoint":run["checkpoint"],"tasks":tasks,"tasks_sha256":hash(&tasks),
        "record_files":summary["record_files"],"game_files":games_files.iter().map(|p|json!({"path":p,"sha256":hash(p)})).collect::<Vec<_>>()});
    (provenance, cnrs, games_files, tasks)
}

fn alignment(stored: &[MoveObs], live: &[MoveObs], played_row: u16, actual: usize) -> Result<(), String> {
    if stored.len() != live.len() || usize::from(played_row) >= stored.len() || actual >= live.len() { return Err("incomplete or invalid action set".into()); }
    for m in stored {
        if stored.iter().filter(|x| *x == m).count() != live.iter().filter(|x| *x == m).count() { return Err("stored/live feature multiset differs".into()); }
    }
    if stored[usize::from(played_row)] != live[actual] { return Err("played feature does not match actual trajectory action".into()); }
    Ok(())
}
fn proof_indices(d: &Value, n: usize) -> Result<Vec<usize>, String> {
    let mut out = BTreeSet::new();
    for name in ["student_guard", "teacher_guard"] {
        let p = &d[name];
        if p.is_null() { continue; }
        let a = p["winning_indices"].as_array().ok_or("proof has no winning set")?;
        if a.is_empty() { return Err("empty certificate set".into()); }
        for v in a { let i = v.as_u64().and_then(|x| usize::try_from(x).ok()).ok_or("invalid certificate index")?; if i >= n { return Err("certificate index outside legal moves".into()); } out.insert(i); }
        let selected = p["selected_pick"].as_u64().ok_or("certificate lacks selected pick")? as usize;
        if !a.iter().any(|x| x.as_u64() == Some(selected as u64)) { return Err("selected proof action is not certified".into()); }
    }
    Ok(out.into_iter().collect())
}
fn certify_recorded(g: &Game, me: u8, legal: &[Move], d: &Value) -> Result<Vec<usize>, String> {
    let recorded = proof_indices(d, legal.len())?;
    if recorded.is_empty() { return Ok(recorded); }
    let mut actual = lorcana_planner::immediate_win::certified_winning_quests(g, me, legal);
    if actual.is_empty() {
        actual = lorcana_planner::winning_turn::winning_turn(g, me, legal, lorcana_planner::winning_turn::WinningTurnConfig { max_nodes: 1024, max_depth: 32 }).winning_indices;
    }
    if !recorded.iter().all(|i| actual.contains(i)) { return Err("recorded winning action failed deterministic recertification".into()); }
    actual.sort_unstable(); actual.dedup(); Ok(actual)
}
fn rank(seed: u64, game: u64, ply: u32) -> u64 { mix64(seed ^ game.wrapping_mul(0x94d0_49bb_1331_11eb) ^ u64::from(ply).wrapping_mul(0x9e37_79b9_7f4a_7c15)) }
fn candidate_pair(student: usize, teacher: usize, raw: &[f64]) -> Option<(usize, &'static str)> {
    if student != teacher { return Some((student, "searched_disagreement")); }
    let tops = maxset(raw);
    if !tops.contains(&teacher) { return Some((tops[0], "search_consensus_raw_disagrees")); }
    raw.iter().enumerate().filter(|(i, _)| *i != teacher).max_by(|a, b| a.1.total_cmp(b.1).then_with(|| b.0.cmp(&a.0))).map(|(i, _)| (i, "agreement_control"))
}
fn select_candidates(candidates: Vec<Value>, limit: usize) -> Vec<Value> {
    let mut buckets: BTreeMap<(String, String), Vec<Value>> = BTreeMap::new();
    for v in candidates { buckets.entry((v["ink_pair"].as_str().unwrap().into(), v["stratum"].as_str().unwrap().into())).or_default().push(v); }
    for xs in buckets.values_mut() { xs.sort_by_key(|v| (v["rank"].as_u64().unwrap(), key(v))); xs.reverse(); }
    let mut out = Vec::new();
    loop {
        let before = out.len();
        for xs in buckets.values_mut() { if out.len() >= limit { break; } if let Some(v) = xs.pop() { out.push(v); } }
        if out.len() == before || out.len() >= limit { break; }
    }
    out.sort_by_key(|v| (v["rank"].as_u64().unwrap(), key(v)));
    for (i, v) in out.iter_mut().enumerate() { v["ordinal"] = json!(i); }
    out
}

fn prepare(o: &Opts) {
    if o.out.exists() { fail("prepare output exists"); } need(std::fs::create_dir_all(&o.out));
    let original = checkpoint(&o.net, &o.encoder); let actor_identity = checkpoint(&o.actor_init, &o.encoder);
    let cp = need(cardnet_pilot::load_static(&o.net, &o.encoder)); let actor = need(cardnet_pilot::load_static(&o.actor_init, &o.encoder));
    if cp.moves_version() != 4 || actor.moves_version() != 6 || cp.graph_sha256 != actor.graph_sha256 { fail("require originalV4 G8 and migratedV6 actor with identical card graph"); }
    let (source, cnrs, game_paths, tasks_path) = source_contract(&o.source, &original);
    let db = db(); let tasks = need(read_tasks(&tasks_path, &db));
    let raw_tasks = lines(&tasks_path); if raw_tasks.len() != tasks.len() { fail("task count mismatch"); }
    let mut task_map = BTreeMap::new(); let mut ink_pairs = BTreeSet::new();
    for (t, raw) in tasks.into_iter().zip(raw_tasks) {
        if t.game != t.pair.saturating_mul(2).saturating_add(u64::from(t.start)) || t.start > 1 || raw["deal"]["role"] != "training" { fail("invalid original task grouping/role"); }
        for (s, d) in t.decks.iter().enumerate() {
            let ink = d.iter().fold(0u8, |a, &c| a | db.cards[c as usize].inks); let name = lorcana_engine::ink_name(ink);
            if d.len() != 60 || ink.count_ones() > 2 || HELD.contains(&name.as_str()) || raw["deal"]["ink_pairs"][s].as_str() != Some(name.as_str()) { fail("task contains held-out pair or changed/invalid source deck"); } ink_pairs.insert(name);
        }
        if task_map.insert(t.game, (t, raw)).is_some() { fail("duplicate task game"); }
    }
    if ink_pairs.len() != 12 { fail("source does not span exactly twelve permitted pairs"); }
    let data = need(Records::load(&cnrs, None, 1));
    if data.len() as u64 != source["records"].as_u64().unwrap_or(u64::MAX) { fail("source CNR count differs"); }
    let mut record_map = HashMap::new();
    for i in 0..data.len() { let r = data.get(i); if r.origin != Origin::SelfPlay || r.played == NO_MOVE || r.moves.len() != usize::from(r.legal) || record_map.insert((r.game, r.ply), i).is_some() { fail("source CNR is assisted, incomplete, duplicated or lacks actual played action"); } }
    let mut records = BufWriter::new(need(File::create(o.out.join("obs.cnr"))));
    let mut labels = BufWriter::new(need(File::create(o.out.join("base-labels.jsonl"))));
    let mut candidates = Vec::new(); let mut seen = BTreeSet::new(); let mut games = BTreeSet::new(); let mut counts: BTreeMap<String, usize> = BTreeMap::new();
    for path in &game_paths {
        no_eval(path);
        for (line_number, v) in lines(path).into_iter().enumerate() {
            let id = v["game"].as_u64().unwrap_or_else(|| fail("game without identity"));
            if !games.insert(id) { fail("duplicate replay game"); }
            let (task, raw_task) = task_map.get(&id).unwrap_or_else(|| fail("replay game lacks immutable task"));
            if v["pair"] != json!(task.pair) || v["start"] != json!(task.start) || v["seed"] != json!(task.seed) || v["verified"] != true || v["recorded"] != true || ![Some("completed"), Some("draw")].contains(&v["status"].as_str()) { fail("replay/task mismatch or incomplete source game"); }
            let parsed = need(record::parse_line(&v.to_string()));
            if parsed.decks != task.decks || parsed.setup != task.setup || parsed.moves.len() != number(&v, "plies") { fail("recorded decks/setup/ply count differs from immutable task"); }
            let mut g = parsed.setup.deal(db.clone(), &parsed.decks, parsed.seed);
            let per_ply: BTreeMap<usize, &Value> = v["onpolicy_teacher"]["per_ply"].as_array().unwrap_or_else(|| fail("missing original student/teacher decision metadata")).iter().map(|d| (number(d, "ply"), d)).collect();
            if per_ply.len() != parsed.moves.len() { fail("incomplete or duplicated per-ply evidence"); }
            for (ply, &actual) in parsed.moves.iter().enumerate() {
                let store = g.legal(); let legal = store.as_slice(); let actual = usize::from(actual);
                let mv = *legal.get(actual).unwrap_or_else(|| fail("source replay action no longer legal"));
                let d = per_ply.get(&ply).unwrap_or_else(|| fail("source per-ply evidence missing"));
                if number(d, "student_move") != actual || number(d, "mover") != usize::from(g.to_move()) || number(d, "legal") != legal.len() { fail("source deployed action/decision identity mismatch"); }
                if let Some(&old_i) = record_map.get(&(id, ply as u32)) {
                    let old = data.get(old_i); let me = g.to_move();
                    if !seen.insert((id, ply as u32)) || old.mover != me || old.legal as usize != legal.len() || d["recorded"] != true { fail("CNR/replay identity mismatch"); }
                    let expected_z = match parsed.winner { Some(w) if w == me => 1.0, Some(_) => -1.0, None => 0.0 };
                    if old.z != expected_z { fail("source CNR outcome sign mismatch"); }
                    let order: Vec<usize> = (0..legal.len()).collect(); let zeros = vec![0u32; legal.len()];
                    let mut before = cp.decision(&g, me, legal, &order, &zeros, old.root_value); before.ply = ply as u32; before.set_played(actual, false);
                    let before = canonical(&before.into_record(id, expected_z));
                    if before.obs != old.obs { fail(&format!("source observation mismatch game{id} ply{ply}")); }
                    need(alignment(&old.moves, &before.moves, old.played, actual));
                    let (_, raw) = cp.eval.evaluate(&before.obs, &before.moves); let raw = probabilities(&raw);
                    let mut new = actor.decision(&g, me, legal, &order, &vec![1u32; legal.len()], old.root_value); new.ply = ply as u32; new.set_played(actual, false);
                    let new = canonical(&new.into_record(id, expected_z));
                    if new.obs != old.obs || new.played as usize != actual { fail("V6 changed observation/played trajectory identity"); }
                    let (_, initial_raw) = actor.eval.evaluate(&new.obs, &new.moves); let initial_raw = probabilities(&initial_raw);
                    if rank(o.sample_seed ^ 0x8844_ee77, id, ply as u32) % 64 == 0 {
                        let copy = g.redeal_known_tracked(me, &mut Rng::new(rank(o.sample_seed ^ 0x5555, id, ply as u32)));
                        let mut shifted = actor.decision(&copy, me, legal, &order, &vec![1u32; legal.len()], old.root_value); shifted.ply = ply as u32; shifted.set_played(actual, false);
                        let shifted = canonical(&shifted.into_record(id, expected_z));
                        if shifted.obs != new.obs || shifted.moves != new.moves { fail("V6 moves/observation depend on unobserved hidden arrangement"); } *counts.entry("hidden_invariance_checks".into()).or_default() += 1;
                    }
                    let wins = need(certify_recorded(&g, me, legal, d));
                    let kind = if wins.is_empty() { "anchor" } else { "proof" };
                    let teacher = number(d, "teacher_move"); if teacher >= legal.len() { fail("source teacher outside legal list"); }
                    let original_pick = d["student_guard"]["original_pick"].as_u64().map(|x| x as usize);
                    let pair = raw_task["deal"]["ink_pairs"][usize::from(me)].as_str().unwrap();
                    let label = json!({"format":"lorcana-cardnet-semantic-label/1","game":id,"ply":ply,"mover":me,"ink_pair":pair,"validation":mix64(id/2)%5==0,
                        "record_payload_sha256":sha256_hex(&cnrecord::encode(&new)),"kind":kind,"acceptable_rows":wins,"legal_index":order,
                        "original_g8_probs":raw,"initial_actor_probs":initial_raw,
                        "student_original_legal_index":original_pick,"actual_played_legal_index":actual,"teacher_legal_index":teacher,"winning_legal_indices":wins,
                        "verification":{"status":if wins.is_empty(){"not_selected_or_not_yet_verified"}else{"deterministically_recertified_win_set"}},
                        "source_cnr_payload_sha256":sha256_hex(&cnrecord::encode(&old)),"source_game_file":path,"source_line":line_number+1,
                        "source_student_guard":d["student_guard"],"source_teacher_guard":d["teacher_guard"]});
                    need(cnrecord::write(&mut records, &new)); emit(&mut labels, &label); *counts.entry(kind.into()).or_default() += 1;
                    if wins.is_empty() {
                        let student = original_pick.unwrap_or(actual);
                        if student >= legal.len() { fail("unguarded student action outside legal list"); }
                        if let Some((alternative, stratum)) = candidate_pair(student, teacher, &raw) {
                            if new.moves[teacher] == new.moves[alternative] { *counts.entry("candidate_pair_feature_alias".into()).or_default() += 1; }
                            else { candidates.push(json!({"game":id,"ply":ply,"mover":me,"ink_pair":pair,"validation":mix64(id/2)%5==0,
                                "rank":rank(o.sample_seed,id,ply as u32),"stratum":stratum,"teacher_legal_index":teacher,"alternative_legal_index":alternative,
                                "legal":legal.len(),"record_payload_sha256":label["record_payload_sha256"],"initial_actor_probs":initial_raw,
                                "source_game_file":path,"source_line":line_number+1})); }
                        }
                    }
                } else if d["recorded"] == true { fail("recorded per-ply state missing source CNR"); }
                g.apply(mv);
            }
            let expected = match parsed.winner { Some(w) => Outcome::Win(w), None => Outcome::Draw };
            if g.outcome() != expected || g.summary()["turn"].as_u64() != Some(parsed.turns) { fail("full source replay outcome/turn mismatch"); }
            if games.len() % 24 == 0 { need(records.flush()); need(labels.flush()); eprintln!("chain_repair_data prepare: {} games, {} records", games.len(), seen.len()); }
        }
    }
    need(records.flush()); need(labels.flush());
    if seen.len() != data.len() || games.len() != task_map.len() || games.len() as u64 != source["games"].as_u64().unwrap_or(0) { fail("not all source games/CNRs were exactly replayed"); }
    let pool_count = candidates.len(); let candidates = select_candidates(candidates, o.max_positions);
    let candidate_path = o.out.join("candidates.jsonl"); let mut w = BufWriter::new(need(File::create(&candidate_path)));
    let mut candidate_counts: BTreeMap<String, usize> = BTreeMap::new();
    for v in &candidates { emit(&mut w, v); *candidate_counts.entry(format!("{}/{}/{}",v["ink_pair"].as_str().unwrap(),v["stratum"].as_str().unwrap(),if v["validation"]==true{"validation"}else{"training"})).or_default()+=1; } need(w.flush());
    let record_path = need(o.out.join("obs.cnr").canonicalize()); let labels_path = need(o.out.join("base-labels.jsonl").canonicalize());
    let run = json!({"format":PREPARED,"complete":true,"training_data":false,"policy_updates":0,"deck_mutations":false,"deck_search":false,"automatic_long_run":false,"promotion":false,"verify":true,
        "checkpoint":original,"actor_initialization":actor_identity,"source_original":source,"tasks":tasks_path,"tasks_sha256":hash(&tasks_path),
        "cnr_format":cnrecord::FORMAT,"move_contract":MOVE_CONTRACT_V6,"move_version":6,"records":seen.len(),"games":games.len(),
        "record_files":[{"path":record_path,"sha256":hash(&record_path),"records":seen.len()}],"labels_file":{"path":labels_path,"sha256":hash(&labels_path),"records":seen.len()},
        "candidates_file":{"path":need(candidate_path.canonicalize()),"sha256":hash(&candidate_path),"records":candidates.len()},
        "sample":{"seed":o.sample_seed,"max_positions":o.max_positions,"pool":pool_count,"selection":"round-robin across ink-pair and stratum buckets, each ordered by fixed seeded game/ply hash; selected before verification outcomes","counts":candidate_counts},
        "split_rule":"validation iff mix64(game / 2) % 5 == 0; original paired starts remain together",
        "carrier_visits":"Every legal action has one placeholder visit. Fitting MUST use authoritative labels manifest, never these carrier visits.",
        "preservation_reference":"migratedV6 initialization; originalG8 probabilities are diagnostics only","counts":counts,"engine":record::engine_identity(),"command":std::env::args().collect::<Vec<_>>()});
    write_json(&o.out.join("run.json"), &run); write_json(&o.out.join("summary.json"), &json!({"format":PREPARED,"complete":true,"valid":true,"games":games.len(),"records":seen.len(),"candidates":candidates.len(),"counts":counts,"errors":0,"unfinished":0,"verify_failed":0}));
    println!("{}",json!({"stage":"prepared","games":games.len(),"records":seen.len(),"candidates":candidates.len(),"counts":counts}));
}

fn checked_prepared(path: &Path) -> Value {
    no_eval(path); let run = read_json(&path.join("run.json"));
    if run["format"] != PREPARED || run["complete"] != true || run["move_contract"] != MOVE_CONTRACT_V6 || run["move_version"] != 6 || run["training_data"] != false { fail("invalid prepared-data contract"); }
    for f in run["record_files"].as_array().unwrap_or_else(|| fail("prepared record manifest missing")).iter().chain([&run["labels_file"],&run["candidates_file"]]) {
        let p=Path::new(f["path"].as_str().unwrap_or_else(||fail("prepared manifest path missing"))); no_eval(p); if hash(p)!=f["sha256"]{fail("prepared input changed");}
    }
    for f in run["source_original"]["game_files"].as_array().unwrap_or_else(||fail("source game manifest missing")) { let p=Path::new(f["path"].as_str().unwrap_or_else(||fail("game path missing")));no_eval(p);if hash(p)!=f["sha256"]{fail("original replay game changed");} }
    for name in ["checkpoint", "actor_initialization"] {
        let identity=&run[name];let current=checkpoint(Path::new(identity["path"].as_str().unwrap_or_else(||fail("checkpoint path missing"))),Path::new(identity["encoder"].as_str().unwrap_or_else(||fail("checkpoint encoder missing"))));
        if current!=*identity{fail("prepared model/encoder identity changed");}
    }
    run
}
fn world_seed(seed: u64, game: u64, ply: u32, world: usize, domain: u64) -> u64 {
    mix64(seed ^ domain ^ game.wrapping_mul(0x94d0_49bb_1331_11eb) ^ u64::from(ply).wrapping_mul(0x9e37_79b9_7f4a_7c15) ^ (world as u64 + 1).wrapping_mul(0xd1b5_4a32_d192_ed03))
}
fn gap_stats(d: &[f64]) -> (f64, f64, Option<bool>) {
    if d.len() < 2 || d.iter().any(|x| !x.is_finite()) { return (0.0, f64::INFINITY, None); }
    let mean=d.iter().sum::<f64>()/d.len() as f64;
    let se=(d.iter().map(|x|(x-mean).powi(2)).sum::<f64>()/(d.len()-1)as f64/d.len()as f64).sqrt();
    let consistent=d.iter().all(|x|*x>0.0)||d.iter().all(|x|*x<0.0);
    let direction=(consistent&&mean.abs()>=0.05&&mean.abs()>2.0*se).then_some(mean>0.0);(mean,se,direction)
}
fn pair_target(baseline: &[f64], winner: usize, loser: usize) -> Result<Vec<f64>, String> {
    if winner==loser||winner>=baseline.len()||loser>=baseline.len()||baseline.iter().any(|x|!x.is_finite()||*x<0.0)||(baseline.iter().sum::<f64>()-1.0).abs()>1e-6{return Err("invalid pair-mass target".into());}
    let mut target=baseline.to_vec();target[winner]+=target[loser];target[loser]=0.0;Ok(target)
}
fn ordered_worlds<T: Send, F: Fn(usize)->T+Sync>(worlds:usize,workers:usize,f:F)->Vec<T>{
    // The existing helper uses scoped threads and sorts completed results by
    // world index. Worker scheduling cannot reorder floating-point reduction.
    lorcana_planner::teacher::parallel(worlds,workers,f)
}
fn verify_one(o:&Opts,cp:&CardNetPilot,g:&Game,c:&Value)->Value {
    let (game,ply)=key(c);let store=g.legal();let legal=store.as_slice();let me=g.to_move();
    if legal.len()!=number(c,"legal")||usize::from(me)!=number(c,"mover"){fail("verification position identity mismatch");}
    let a=number(c,"teacher_legal_index");let b=number(c,"alternative_legal_index");if a==b||a>=legal.len()||b>=legal.len(){fail("invalid compared action pair");}
    let worlds=ordered_worlds(o.worlds,o.workers,|world|{
        let ws=world_seed(o.world_seed,game,ply,world,0x71a2_5ef0_1000_0000);
        let os=world_seed(o.world_seed,game,ply,world,0xb635_8881_2000_0000);
        let root=g.redeal_known_tracked(me,&mut Rng::new(ws));let l=root.legal();if ![legal[a],legal[b]].iter().all(|m|l.as_slice().contains(m)){fail("fresh knowledge world changed compared root legality");}
        let cfg=AzConfig{sims:o.sims,cpuct:0.75,fpu:0.2,dirichlet_alpha:1.0,dirichlet_eps:0.0,..AzConfig::default()};
        let mut search=Search::with_net(PilotNet::Card(cp),cp.encoder(),cfg,os);need(search.set_value_card_net(Some(cp)));
        let r=search.run_forced(&root,o.sims,&RootForce{moves:vec![legal[a],legal[b]],min_visits:o.min_visits});
        let sa=r.moves.iter().find(|s|s.mv==legal[a]).unwrap_or_else(||fail("forced teacher action absent"));let sb=r.moves.iter().find(|s|s.mv==legal[b]).unwrap_or_else(||fail("forced comparison action absent"));
        if sa.n<o.min_visits||sb.n<o.min_visits{fail("declared forced exploration minimum was not reached");}
        let qa=f64::from(sa.q().unwrap());let qb=f64::from(sb.q().unwrap());
        json!({"world":world,"world_seed":ws,"order_seed":os,"root_sims":r.root_n,"teacher":{"legal_index":a,"visits":sa.n,"forced":sa.forced,"q":qa},"alternative":{"legal_index":b,"visits":sb.n,"forced":sb.forced,"q":qb},"gap":qa-qb})
    });
    let diffs:Vec<f64>=worlds.iter().map(|w|w["gap"].as_f64().unwrap()).collect();
    let(mean,se,direction)=gap_stats(&diffs);let baseline=values_f64(&c["initial_actor_probs"]);
    let (winner,loser)=if direction==Some(true){(a,b)}else{(b,a)};
    let target=direction.map(|_|need(pair_target(&baseline,winner,loser)));
    json!({"format":VERIFICATION,"valid":true,"criterion_version":"fresh-paired-q/1","world_count":o.worlds,"sims_per_world":o.sims,"min_visits_per_compared_action":o.min_visits,
        "game":game,"ply":ply,"ordinal":c["ordinal"],"ink_pair":c["ink_pair"],"validation":c["validation"],"stratum":c["stratum"],"record_payload_sha256":c["record_payload_sha256"],
        "reliable":direction.is_some(),"kind":if direction.is_some(){"verified_teacher"}else{"anchor"},"direction_reversed":direction==Some(false),
        "target_kind":"pair_mass_reallocation","compared_rows":[winner,loser],"original_compared_rows":[a,b],"acceptable_rows":if direction.is_some(){vec![winner]}else{Vec::new()},"target":target,
        "preferred_row":direction.map(|_|winner),"nonpreferred_row":direction.map(|_|loser),"mean_gap_teacher_minus_alternative":mean,"standard_error_world_gaps":se,"worlds":worlds,
        "criterion":"all fresh world Q gaps strictly share direction; abs(mean)>=.05 and abs(mean)>2*SE; paired forced64 root visits per compared action; label heuristic, not inferential confidence or global-optimality proof",
        "target_scope":"Only the compared pair mass of the migratedV6 baseline is reassigned. Every other action retains its baseline mass. Neither candidate is asserted globally best.",
        "trigger_world":"Original triggering estimate is not reused. All evidence is from fresh independent world/order domains fixed before outcomes; identical hidden deals can occur by chance."})
}
fn verify(o:&Opts) {
    let started=Instant::now();let run=checked_prepared(&o.prepared);
    let cp=need(cardnet_pilot::load_static(Path::new(run["checkpoint"]["path"].as_str().unwrap()),Path::new(run["checkpoint"]["encoder"].as_str().unwrap())));
    let plan=json!({"format":VERIFICATION,"prepared":need(o.prepared.canonicalize()),"prepared_run_sha256":hash(&o.prepared.join("run.json")),"checkpoint":run["checkpoint"],"actor_initialization":run["actor_initialization"],"candidates_file":run["candidates_file"],
        "shard_index":o.shard_index,"shards":o.shards,"worlds":o.worlds,"world_workers":o.workers,"sims_per_world":o.sims,"min_visits_per_compared_action":o.min_visits,"world_seed":o.world_seed,
        "criterion":"strict all-world sign, abs(mean)>=.05, abs(mean)>2*SE; pairwise heuristic only","target_kind":"pair_mass_reallocation","policy_updates":0,"deck_mutations":false,"deck_search":false,"promotion":false});
    if o.out.exists(){if !o.resume||read_json(&o.out.join("PLAN.json"))!=plan{fail("resume requires an identical pinned verification plan");}}
    else{need(std::fs::create_dir_all(&o.out));write_json(&o.out.join("PLAN.json"),&plan);}
    let result_path=o.out.join("results.jsonl");let mut done=BTreeSet::new();let mut reliable=0usize;let mut verdict_counts:BTreeMap<String,usize>=BTreeMap::new();
    let count_key=|v:&Value|format!("{}/{}/{}",v["ink_pair"].as_str().unwrap(),v["stratum"].as_str().unwrap(),if v["reliable"]!=true{"unsure"}else if v["direction_reversed"]==true{"reliable_reverse"}else{"reliable_forward"});
    if result_path.exists(){for v in lines(&result_path){if v["format"]!=VERIFICATION||v["valid"]!=true||!done.insert(key(&v)){fail("invalid/duplicated prior verification result");}reliable+=usize::from(v["reliable"]==true);*verdict_counts.entry(count_key(&v)).or_default()+=1;}}
    let all=lines(Path::new(run["candidates_file"]["path"].as_str().unwrap()));let assigned:Vec<_>=all.into_iter().filter(|c|number(c,"ordinal")%o.shards==o.shard_index).collect();
    let assigned_keys:BTreeSet<_>=assigned.iter().map(key).collect();if !done.is_subset(&assigned_keys){fail("resume contains positions outside its frozen shard");}
    let todo:BTreeMap<_,_>=assigned.iter().filter(|c|!done.contains(&key(c))).map(|c|(key(c),c.clone())).collect();
    let mut writer=BufWriter::new(need(std::fs::OpenOptions::new().create(true).append(true).open(&result_path)));
    let mut exhausted=false;let db=db();
    'files:for f in run["source_original"]["game_files"].as_array().unwrap(){
        for v in lines(Path::new(f["path"].as_str().unwrap())){
            let id=v["game"].as_u64().unwrap();if !todo.keys().any(|(g,_)|*g==id){continue;}
            let p=need(record::parse_line(&v.to_string()));let mut g=p.setup.deal(db.clone(),&p.decks,p.seed);
            for(ply,&actual)in p.moves.iter().enumerate(){
                if let Some(c)=todo.get(&(id,ply as u32)){
                    if started.elapsed().as_secs()>=o.budget_seconds{exhausted=true;break 'files;}
                    let v=verify_one(o,cp,&g,c);reliable+=usize::from(v["reliable"]==true);*verdict_counts.entry(count_key(&v)).or_default()+=1;emit(&mut writer,&v);need(writer.flush());done.insert((id,ply as u32));
                    eprintln!("chain_repair_data verify shard{}/{}: {}/{} positions, {reliable} reliable",o.shard_index,o.shards,done.len(),assigned.len());
                }
                let legal=g.legal();let mv=*legal.as_slice().get(usize::from(actual)).unwrap_or_else(||fail("verification replay index outside legal moves"));g.apply(mv);
            }
        }
    }
    need(writer.flush());let complete=done.len()==assigned.len();
    if !complete&&!exhausted{fail("not every frozen candidate was found in source replay");}
    let result=json!({"format":VERIFICATION,"complete":complete,"valid":true,"budget_exhausted":exhausted,"positions":done.len(),"expected_positions":assigned.len(),"remaining":assigned.len()-done.len(),"reliable":reliable,"verdict_counts":verdict_counts,"seconds":started.elapsed().as_secs_f64(),"plan_sha256":hash(&o.out.join("PLAN.json")),"results":{"path":need(result_path.canonicalize()),"sha256":hash(&result_path)},"errors":0,"policy_updates":0,"deck_mutations":false,"deck_search":false,"promotion":false});
    write_json(&o.out.join("summary.json"),&result);println!("{result}");
}

fn assemble(o:&Opts){
    if o.out.exists(){fail("assemble output exists");}let run=checked_prepared(&o.prepared);let candidates=lines(Path::new(run["candidates_file"]["path"].as_str().unwrap()));
    let candidate_map:BTreeMap<_,_>=candidates.iter().map(|v|(key(v),v)).collect();let mut verified=BTreeMap::new();let mut inputs=Vec::new();let mut common_recipe=None;
    for p in &o.verification{
        no_eval(p);let s=read_json(&p.join("summary.json"));let plan=read_json(&p.join("PLAN.json"));
        if s["format"]!=VERIFICATION||s["complete"]!=true||s["valid"]!=true||s["errors"]!=0||s["plan_sha256"]!=hash(&p.join("PLAN.json"))||plan["prepared_run_sha256"]!=hash(&o.prepared.join("run.json")){fail("verification shard incomplete or wrong prepared source");}
        let rp=Path::new(s["results"]["path"].as_str().unwrap());no_eval(rp);if hash(rp)!=s["results"]["sha256"]{fail("verification results changed");}
        let mut recipe=plan.clone();recipe.as_object_mut().unwrap().remove("shard_index");if common_recipe.as_ref().is_some_and(|x|x!=&recipe){fail("verification shards use different label recipes");}common_recipe=Some(recipe);
        let results=lines(rp);if results.len()!=number(&s,"positions")||number(&s,"positions")!=number(&s,"expected_positions"){fail("verification shard count differs from summary");}
        for v in results{let k=key(&v);let c=candidate_map.get(&k).unwrap_or_else(||fail("verification outside frozen sample"));if v["format"]!=VERIFICATION||v["valid"]!=true||v["record_payload_sha256"]!=c["record_payload_sha256"]||v["ordinal"]!=c["ordinal"]||number(c,"ordinal")%number(&plan,"shards")!=number(&plan,"shard_index")||verified.insert(k,v).is_some(){fail("invalid/duplicated shard position");}}
        inputs.push(json!({"directory":need(p.canonicalize()),"plan_sha256":hash(&p.join("PLAN.json")),"summary_sha256":hash(&p.join("summary.json")),"results_sha256":hash(rp)}));
    }
    if verified.len()!=candidate_map.len(){fail("all selected candidates must have verification results before assembling training data");}
    need(std::fs::create_dir_all(&o.out));
    let obs=o.out.join("obs.cnr");
    let source_obs=Path::new(run["record_files"][0]["path"].as_str().unwrap());need(std::fs::copy(source_obs,&obs));let obs=need(obs.canonicalize());
    let label_path=o.out.join("labels.jsonl");let mut writer=BufWriter::new(need(File::create(&label_path)));let mut counts:BTreeMap<String,usize>=BTreeMap::new();let base=lines(Path::new(run["labels_file"]["path"].as_str().unwrap()));
    for mut label in base{
        if let Some(v)=verified.get(&key(&label)){
            if label["kind"]!="anchor"||label["record_payload_sha256"]!=v["record_payload_sha256"]{fail("verification overlaps proof or mismatches CNR record");}
            label["verification"]=v.clone();
            if v["reliable"]==true{label["kind"]=json!("verified_teacher");label["acceptable_rows"]=v["acceptable_rows"].clone();label["compared_rows"]=v["compared_rows"].clone();label["target_kind"]=v["target_kind"].clone();label["target"]=v["target"].clone();}
        }
        *counts.entry(format!("{}/{}",if label["validation"]==true{"validation"}else{"training"},label["kind"].as_str().unwrap())).or_default()+=1;emit(&mut writer,&label);
    }
    need(writer.flush());let label_path=need(label_path.canonicalize());let records=number(&run,"records");
    let files=json!([{"path":obs,"records":records,"sha256":hash(&obs)}]);let labels=json!({"path":label_path,"records":records,"sha256":hash(&label_path)});
    let mut final_run=run.clone();final_run["format"]=json!(DATA);final_run["training_data"]=json!(true);final_run["record_files"]=files.clone();final_run["labels_file"]=labels.clone();
    final_run["verification_inputs"]=json!(inputs);final_run["verification_recipe"]=common_recipe.unwrap_or(Value::Null);final_run["counts"]=json!(counts);final_run["prepared"]=json!({"directory":need(o.prepared.canonicalize()),"run_sha256":hash(&o.prepared.join("run.json"))});
    write_json(&o.out.join("run.json"),&final_run);
    let games=number(&run,"games");let summary=json!({"format":SUMMARY,"complete":true,"valid":true,"training_data":true,"games":games,"expected_games":games,"completed":games,"verified_games":games,"decisions":records,"records":records,"record_files":files,"labels_file":labels,"checkpoint":run["checkpoint"],"actor_initialization":run["actor_initialization"],"move_contract":MOVE_CONTRACT_V6,"cnr_format":cnrecord::FORMAT,"counts":counts,"errors":0,"unfinished":0,"missing_games":0,"verify_failed":0,"policy_updates":0,"deck_mutations":false,"deck_search":false,"promotion":false});
    write_json(&o.out.join("summary.json"),&summary);println!("{summary}");
}
fn main(){let o=opts();match o.stage.as_str(){"prepare"=>prepare(&o),"verify"=>verify(&o),"assemble"=>assemble(&o),_=>unreachable!()}}

#[cfg(test)]
mod tests{
    use super::*;
    #[test]fn proofs_union_all_certified_wins_not_one_teacher_pick(){let d=json!({"student_guard":{"selected_pick":2,"winning_indices":[1,2]},"teacher_guard":{"selected_pick":1,"winning_indices":[1,2]}});assert_eq!(proof_indices(&d,4).unwrap(),vec![1,2]);}
    #[test]fn malformed_proof_fails_closed(){assert!(proof_indices(&json!({"student_guard":{"selected_pick":0,"winning_indices":[9]}}),3).is_err());assert!(proof_indices(&json!({"student_guard":{"selected_pick":0,"winning_indices":[1]}}),3).is_err());}
    #[test]fn source_consensus_can_still_teach_raw_policy(){assert_eq!(candidate_pair(0,0,&[0.4,0.6]),Some((1,"search_consensus_raw_disagrees")));assert_eq!(candidate_pair(1,0,&[0.6,0.4]),Some((1,"searched_disagreement")));}
    #[test]fn pair_target_preserves_every_uncompared_mass(){let p=[0.1,0.2,0.3,0.4];let t=pair_target(&p,0,2).unwrap();assert!((t[0]-0.4).abs()<1e-12);assert_eq!(t[2],0.0);assert_eq!(t[1],p[1]);assert_eq!(t[3],p[3]);assert!((t.iter().sum::<f64>()-1.0).abs()<1e-12);}
    #[test]fn pair_target_is_not_a_global_best_claim(){let t=pair_target(&[0.1,0.1,0.8],0,1).unwrap();assert_eq!(maxset(&t),vec![2]);assert!((t[0]-0.2).abs()<1e-12);}
    #[test]fn only_consistent_material_fresh_world_gaps_are_reliable(){assert_eq!(gap_stats(&[0.1,0.11,0.12,0.13]).2,Some(true));assert_eq!(gap_stats(&[-0.1,-0.11,-0.12,-0.13]).2,Some(false));assert_eq!(gap_stats(&[0.1,0.1,0.1,-0.01]).2,None);assert_eq!(gap_stats(&[0.01,0.01,0.01,0.01]).2,None);assert_eq!(gap_stats(&[0.1]).2,None);}
    #[test]fn world_and_order_domains_are_separate_and_repeatable(){let mut seen=BTreeSet::new();for w in 0..4{assert!(seen.insert(world_seed(WORLD_SEED,12,7,w,1)));assert!(seen.insert(world_seed(WORLD_SEED,12,7,w,2)));}assert_eq!(world_seed(WORLD_SEED,12,7,0,1),world_seed(WORLD_SEED,12,7,0,1));}
    #[test]fn serial_and_scoped_world_workers_preserve_seed_and_reduction_order(){
        let evidence=|w|{let a=world_seed(WORLD_SEED,12,7,w,1);let b=world_seed(WORLD_SEED,12,7,w,2);(w,a,b,f64::from((a%1000)as u32)/1000.0)};
        let serial=ordered_worlds(4,1,evidence);let parallel=ordered_worlds(4,4,evidence);assert_eq!(serial,parallel);
        let a:Vec<f64>=serial.iter().map(|x|x.3).collect();let b:Vec<f64>=parallel.iter().map(|x|x.3).collect();assert_eq!(gap_stats(&a),gap_stats(&b));
    }
    #[test]fn hash_sampling_balances_pairs_and_strata_without_reading_outcomes(){let mut xs=Vec::new();for pair in["A/B","C/D"]{for stratum in["consensus","disagreement"]{for n in 0..5{xs.push(json!({"game":n,"ply":0,"ink_pair":pair,"stratum":stratum,"rank":n}));}}}let a=select_candidates(xs.clone(),8);let b=select_candidates(xs.into_iter().rev().collect(),8);assert_eq!(a,b);let mut c=BTreeMap::new();for v in a{*c.entry((v["ink_pair"].as_str().unwrap().to_string(),v["stratum"].as_str().unwrap().to_string())).or_insert(0)+=1;}assert!(c.values().all(|n|*n==2));}
    #[test]fn alignment_handles_aliases_without_arbitrary_first_match(){use lorcana_planner::cardnet::{NO_CARD,NO_ENTITY,MOVE_CARDS};let m=|x|MoveObs{kind:1,cards:[NO_CARD;MOVE_CARDS],actor:NO_ENTITY,target:NO_ENTITY,nums:vec![x]};assert!(alignment(&[m(1.),m(1.),m(2.)],&[m(2.),m(1.),m(1.)],0,2).is_ok());assert!(alignment(&[m(1.),m(1.),m(2.)],&[m(2.),m(1.),m(1.)],0,0).is_err());assert!(alignment(&[m(1.),m(1.),m(2.)],&[m(2.),m(1.),m(2.)],0,1).is_err());}
}
