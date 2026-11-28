//! CardNet's programs end to end (bin cardnet_train, az_selfplay and eval_games with a CardNet, cardnet_reencode,
//! cardnet_loop), small:
//! * self-play with a CardNet writes one record per searched decision of each finished game; the records read back,
//!   hold the real game's observation from the mover's side and the move actually played, give the mover's result, do
//!   not depend on the number of workers, and train (deterministically for a seed);
//! * forced practice with a CardNet marks the assisted moves in the records;
//! * eval_games plays a CardNet against an AzNet from either side and refuses a legacy re-deal for it;
//! * cardnet_reencode turns an AzNet's self-play (plain and forced) into records with its visits, root values and
//!   results, the move played and the assisted moves, with no failed replay; and replays a real stored generation of
//!   the champion line with no failure when the lab's files are on this machine;
//! * cardnet_loop runs 2 generations of 100 games, prunes the records outside its window, resumes after its last
//!   finished generation (a partial self-play and a network saved without its log line are redone) and refuses a
//!   changed setting.

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

use lorcana_engine::{db, Rng};
use lorcana_planner::az::{move_dim, AzConfig, MOVES_V4, NET_FORMAT};
use lorcana_planner::cardnet::model::CardNet;
use lorcana_planner::cardnet::obs::{Observer, N_SCALARS};
use lorcana_planner::cardnet::record::{self, half, ObsRecord, NO_MOVE};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet::{MoveObs, Obs};
use lorcana_planner::encode::Encoder;
use lorcana_planner::record::{self as game_record, ParsedGame};
use lorcana_planner::tasks::read_tasks;
use serde_json::{json, Value};

const ENCODER: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/data/encoder-v4.json");
/// docs/CARDNET.md 1: the frozen card token table's sha256.
const TOKENS_SHA256: &str = "b02f94f2a2f36bbd7d8a738af500c80f2fe3ad0bbdaccf5247c7c8fbd3021ead";
const GEN007: &str = "/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/az-loop-v4-20261122/b3/loop/gen-007";
const CHAMPION_ENCODER: &str = "/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/az-scale-20261120/encoder/encoder.json";

fn tmp(name: &str) -> PathBuf {
    let d = Path::new(env!("CARGO_TARGET_TMPDIR")).join(name);
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

fn run(bin: &str, args: &[&dyn AsRef<std::ffi::OsStr>]) -> Output {
    Command::new(bin).args(args.iter().map(|a| a.as_ref())).output().unwrap()
}

fn ok(o: Output) -> Output {
    assert!(o.status.success(), "status {}\nstdout:\n{}\nstderr:\n{}", o.status, String::from_utf8_lossy(&o.stdout), String::from_utf8_lossy(&o.stderr));
    o
}

/// The core pool's implemented cards, by full name.
fn pool() -> Vec<String> {
    let db = db();
    include_str!("../../../data/core_pool.txt")
        .lines()
        .filter_map(|n| db.get(n.trim()))
        .filter(|&c| db.cards[c as usize].implemented && db.cards[c as usize].inks != 0)
        .map(|c| db.cards[c as usize].full_name.clone())
        .collect()
}

/// Two decks of 15 cards x 4 (as tests/eval_games.rs), and their cards.
fn decks_file(dir: &Path, salts: [usize; 2]) -> (PathBuf, [Vec<String>; 2]) {
    let pool = pool();
    let deck = |salt: usize| -> Vec<String> { (0..15).map(|k| pool[(salt * 131 + k * 977) % pool.len()].clone()).collect() };
    let cards = [deck(salts[0]), deck(salts[1])];
    let full = |c: &Vec<String>| -> Vec<String> { c.iter().flat_map(|n| std::iter::repeat(n.clone()).take(4)).collect() };
    let path = dir.join("decks.json");
    let v = json!({"format": "lorcana-fixed-decks/1", "decks": [{"name": "d0", "cards": full(&cards[0])}, {"name": "d1", "cards": full(&cards[1])}]});
    std::fs::write(&path, v.to_string()).unwrap();
    (path, cards)
}

/// fixed_tasks' deals; with `mulligan`, every other task opens with the mulligan decision.
fn tasks(decks: &Path, out: &Path, seed_base: u64, pair_base: u64, deals: u64, mulligan: bool) {
    let raw = out.with_extension("raw.jsonl");
    ok(run(env!("CARGO_BIN_EXE_fixed_tasks"), &[&"--decks", &decks, &"--seed-base", &seed_base.to_string(), &"--pair-base",
                                               &pair_base.to_string(), &"--deals", &deals.to_string(), &"--out", &raw]));
    let text: Vec<String> = std::fs::read_to_string(&raw)
        .unwrap()
        .lines()
        .enumerate()
        .map(|(i, l)| {
            let mut v: Value = serde_json::from_str(l).unwrap();
            if mulligan && i % 4 >= 2 {
                v["opening"] = json!("mulligan");
            }
            v.to_string()
        })
        .collect();
    std::fs::write(out, text.join("\n") + "\n").unwrap();
    std::fs::remove_file(raw).unwrap();
}

fn lines(path: &Path) -> Vec<Value> {
    std::fs::read_to_string(path).unwrap().lines().filter(|l| !l.trim().is_empty()).map(|l| serde_json::from_str(l).unwrap()).collect()
}

/// Every games-NN.jsonl line of a self-play folder, by game id.
fn games(dir: &Path) -> BTreeMap<u64, Value> {
    let mut out = BTreeMap::new();
    for e in std::fs::read_dir(dir).unwrap().flatten() {
        let n = e.file_name().to_string_lossy().to_string();
        if n.starts_with("games-") && n.ends_with(".jsonl") {
            for v in lines(&e.path()) {
                out.insert(v["game"].as_u64().unwrap(), v);
            }
        }
    }
    out
}

/// Every record of a folder's .cnr files, by game id (each game's in file order).
fn records(dir: &Path) -> BTreeMap<u64, Vec<ObsRecord>> {
    let mut files: Vec<PathBuf> =
        std::fs::read_dir(dir).unwrap().flatten().map(|e| e.path()).filter(|p| p.extension().is_some_and(|x| x == "cnr")).collect();
    files.sort();
    let mut out: BTreeMap<u64, Vec<ObsRecord>> = BTreeMap::new();
    for f in files {
        for r in record::read_file(&f).unwrap() {
            out.entry(r.game).or_default().push(r);
        }
    }
    out
}

/// `o` as a record stores it (numbers at half precision).
fn halved(mut o: Obs) -> Obs {
    for x in o.scalars.iter_mut() {
        *x = half(*x);
    }
    for e in o.entities.iter_mut() {
        for x in e.dyn_.iter_mut() {
            *x = half(*x);
        }
    }
    o
}

fn halved_move(mut m: MoveObs) -> MoveObs {
    for x in m.nums.iter_mut() {
        *x = half(*x);
    }
    m
}

/// Replays each game of `games` (deal from its task) and checks its records against the real game: the mover, the
/// number of legal moves, the observation (as a record stores it), and the move played.
fn check_against_replay(dir: &Path, tasks_file: &Path, enc: &Encoder, games: &BTreeMap<u64, Value>, recs: &BTreeMap<u64, Vec<ObsRecord>>,
                        limit: usize) -> usize {
    let db = db();
    let tokens = CardTokens::builtin();
    let observer = Observer::new(enc, &tokens);
    let tasks: BTreeMap<u64, _> = read_tasks(tasks_file, &db).unwrap().into_iter().map(|t| (t.game, t)).collect();
    let mut checked = 0usize;
    for (id, rs) in recs.iter().take(limit) {
        let t = &tasks[id];
        let moves: Vec<u16> = games[id]["moves"].as_array().unwrap().iter().map(|m| m.as_u64().unwrap() as u16).collect();
        let parsed = ParsedGame { seed: t.seed, setup: t.setup.clone(), decks: t.decks.clone(),
                                  deck_names: [0, 1].map(|k| t.decks[k].iter().map(|&c| db.cards[c as usize].full_name.clone()).collect()),
                                  moves: moves.clone(), winner: None, status: String::new(), turns: 0, rows: Vec::new(), schema_id: None,
                                  json: Value::Null };
        let mut at = rs.iter().peekable();
        game_record::replay(db.clone(), &parsed, |ply, before, _, _| {
            while let Some(r) = at.next_if(|r| r.ply as usize == ply) {
                let me = before.to_move();
                assert_eq!(r.mover, me, "{}: game {id} ply {ply}", dir.display());
                let all = observer.moves(before, me, false);
                assert_eq!(usize::from(r.legal), all.len());
                assert_eq!(r.obs, halved(observer.observe(before, me)), "{}: game {id} ply {ply}: the record's observation", dir.display());
                if r.played != NO_MOVE {
                    let k = usize::from(moves[ply]);
                    assert_eq!(r.moves[usize::from(r.played)], halved_move(all[k].2.clone()), "game {id} ply {ply}: the move played");
                }
                checked += 1;
            }
        })
        .unwrap();
        assert!(at.next().is_none(), "game {id}: records after the last move");
    }
    checked
}

/// A random version 4 AzNet for `enc` in `dir` (as tests/az_redeals.rs).
fn random_az_net(dir: &Path, enc: &Encoder, seed: u64) -> PathBuf {
    let (d, md, (h1, h2, p)) = (enc.dim(), move_dim(enc.card_dim(), MOVES_V4), (32usize, 16usize, 8usize));
    let mut r = Rng::new(seed);
    let mut v = |n: usize, scale: f32| -> Vec<f32> { (0..n).map(|_| ((r.next_u64() >> 11) as f32 / (1u64 << 53) as f32 - 0.5) * scale).collect() };
    let arrays: Vec<(&str, Vec<f32>)> = vec![("mean", vec![0.0; d]), ("std", vec![1.0; d]), ("w1", v(h1 * d, 0.2)), ("b1", v(h1, 0.4)),
        ("w2", v(h2 * h1, 0.4)), ("b2", v(h2, 0.4)), ("wv", v(h2, 0.5)), ("bv", v(1, 0.1)), ("ua", v(p * md, 0.6)), ("uh", v(p * h2, 0.5)),
        ("bp", v(p, 0.3)), ("w2p", v(p, 0.8)), ("b2p", v(1, 0.1))];
    let mut blob: Vec<u8> = Vec::new();
    let mut index = serde_json::Map::new();
    let mut off = 0usize;
    for (n, vals) in &arrays {
        index.insert(n.to_string(), json!([off, vals.len()]));
        off += vals.len();
        for x in vals {
            blob.extend_from_slice(&x.to_le_bytes());
        }
    }
    let header = json!({"format": NET_FORMAT, "dim": d, "h1": h1, "h2": h2, "p": p, "card_dim": enc.card_dim(), "move_dim": md,
                        "schema_id": enc.schema_id(), "arrays": index, "bin": "az.bin", "moves": MOVES_V4});
    std::fs::write(dir.join("az.bin"), blob).unwrap();
    let path = dir.join("az.json");
    std::fs::write(&path, header.to_string()).unwrap();
    path
}

/// A links file of `cards`' pairs (each producer -> each other consumer, "played" by its own player), for forced practice.
fn links_file(dir: &Path, cards: &[String]) -> PathBuf {
    let links: Vec<Value> = cards
        .iter()
        .flat_map(|p| cards.iter().filter(move |c| *c != p).map(move |c| json!({"producer": p, "consumer": c, "kind": "operation_event",
                                                                                "event": "played", "watch": "own"})))
        .collect();
    let path = dir.join("links.json");
    std::fs::write(&path, json!({"format": "lorcana-combo-links/1", "links": links}).to_string()).unwrap();
    path
}

fn selfplay(tasks: &Path, out: &Path, net: &Path, workers: usize, extra: &[&str]) -> Output {
    let mut args: Vec<String> = ["--tasks", &tasks.display().to_string(), "--out", &out.display().to_string(), "--net", &net.display().to_string(),
                                 "--encoder", ENCODER, "--workers", &workers.to_string(), "--sims", "12", "--fast-sims", "6", "--full-prob", "0.5",
                                 "--alpha", "1.0", "--mulligan", "value:2,2,2"].iter().map(|s| s.to_string()).collect();
    args.extend(extra.iter().map(|s| s.to_string()));
    Command::new(env!("CARGO_BIN_EXE_az_selfplay")).args(&args).output().unwrap()
}

#[test]
fn cardnet_selfplay_records_read_back_hold_the_game_and_train() {
    let dir = tmp("cardnet_bins_selfplay");
    let (decks, _) = decks_file(&dir, [1, 2]);
    let tasks_file = dir.join("tasks.jsonl");
    tasks(&decks, &tasks_file, 4_100, 8_000, 8, true);
    let net0 = dir.join("net0.json");
    ok(run(env!("CARGO_BIN_EXE_cardnet_train"), &[&"--new", &"--out", &net0, &"--init-seed", &"3"]));
    assert!(CardNet::load(&net0).is_ok());
    let sp = dir.join("sp");
    ok(selfplay(&tasks_file, &sp, &net0, 2, &["--timing"]));
    let run_json: Value = serde_json::from_str(&std::fs::read_to_string(sp.join("run.json")).unwrap()).unwrap();
    assert_eq!(run_json["format"], "lorcana-cardnet-selfplay/1");
    assert_eq!(run_json["net"]["format"], lorcana_planner::cardnet::model::FORMAT);
    assert_eq!(run_json["tokens"]["sha256"], TOKENS_SHA256);
    assert_eq!(run_json["observer"]["scalars"], N_SCALARS);
    assert_eq!(run_json["records"]["format"], record::FORMAT);
    let summary: Value = serde_json::from_str(&std::fs::read_to_string(sp.join("summary.json")).unwrap()).unwrap();
    assert_eq!((summary["games"].as_u64(), summary["errors"].as_u64(), summary["verify_failed"].as_u64()), (Some(16), Some(0), Some(0)));
    assert!(summary["timing"]["per_decision_us"]["total"].as_f64().unwrap() > 0.0, "{summary}");
    assert!(!sp.join("dec-00.bin").exists(), "a CardNet writes no AzNet records");
    let gs = games(&sp);
    let rs = records(&sp);
    assert_eq!(gs.len(), 16);
    let mut n = 0usize;
    for (id, g) in &gs {
        let recorded = g["recorded"].as_bool().unwrap();
        let r = rs.get(id).map_or(&[][..], |v| &v[..]);
        assert_eq!(r.len(), if recorded { g["decisions"].as_u64().unwrap() as usize } else { 0 }, "game {id}");
        assert_eq!(g["assisted"], 0);
        assert!(r.windows(2).all(|w| w[0].ply < w[1].ply), "game {id}: records in ply order");
        for x in r {
            let want = match g["winner"].as_u64() {
                Some(w) if w as u8 == x.mover => 1.0,
                Some(_) => -1.0,
                None => 0.0,
            };
            assert_eq!(x.z, want, "game {id}: z is the mover's result");
            assert!(!x.assisted());
            assert!(x.visits.iter().map(|&v| u32::from(v)).sum::<u32>() > 0);
            assert!(x.played == NO_MOVE && x.legal as usize > 64 || (x.played as usize) < x.moves.len(), "game {id}: played {}", x.played);
            assert_eq!(x.obs.scalars.len(), N_SCALARS);
            n += 1;
        }
    }
    assert!(n > 300, "only {n} records");
    // the records hold the real game: the mover's observation and the move played
    let enc = Encoder::load(ENCODER);
    let checked = check_against_replay(&sp, &tasks_file, &enc, &gs, &rs, 16);
    assert_eq!(checked, n);
    // the games and records don't depend on the number of workers
    let sp3 = dir.join("sp3");
    ok(selfplay(&tasks_file, &sp3, &net0, 3, &[]));
    let (gs3, rs3) = (games(&sp3), records(&sp3));
    for (id, g) in &gs {
        assert_eq!(g["moves"], gs3[id]["moves"], "game {id}: another game with 3 workers");
    }
    assert_eq!(rs, rs3, "other records with 3 workers");
    // they train, deterministically for a seed
    let train = |out: &Path| {
        ok(run(env!("CARGO_BIN_EXE_cardnet_train"), &[&"--init", &net0, &"--data", &sp, &"--out", &out, &"--passes", &"2", &"--batch", &"32",
                                                     &"--threads", &"2", &"--seed", &"5", &"--held-out-every", &"3", &"--generation", &"1"]));
    };
    let (n1, n2) = (dir.join("net1.json"), dir.join("net1b.json"));
    train(&n1);
    train(&n2);
    assert_eq!(std::fs::read(n1.with_extension("bin")).unwrap(), std::fs::read(n2.with_extension("bin")).unwrap(), "training is deterministic");
    let st: Value = serde_json::from_str(&std::fs::read_to_string(n1.with_extension("stats.json")).unwrap()).unwrap();
    let t = &st["training"];
    assert_eq!(t["records"]["decisions"].as_u64().unwrap() as usize, n);
    assert!(t["records"]["held_out"].as_u64().unwrap() > 0 && t["per_pass"].as_array().unwrap().len() == 2);
    for p in t["per_pass"].as_array().unwrap() {
        assert!(p["train"]["value_loss"].as_f64().unwrap().is_finite() && p["held_out"]["policy_loss"].as_f64().unwrap().is_finite());
    }
    let net1 = CardNet::load(&n1).unwrap();
    let net0 = CardNet::load(&net0).unwrap();
    assert_ne!(net1.params, net0.params, "training changed the network");
    let h = lorcana_planner::cardnet::model::read_header(&n1).unwrap();
    assert_eq!((h["generation"].as_u64(), h["tokens_sha256"].as_str()), (Some(1), Some(TOKENS_SHA256)));
    assert!(h["training"]["examples_per_hour"].as_f64().unwrap() > 0.0);
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn cardnet_forced_practice_marks_assisted_moves() {
    let dir = tmp("cardnet_bins_forced");
    let (decks, cards) = decks_file(&dir, [3, 3]);
    let tasks_file = dir.join("tasks.jsonl");
    tasks(&decks, &tasks_file, 4_200, 8_100, 6, false);
    let links = links_file(&dir, &cards[0]);
    let net0 = dir.join("net0.json");
    ok(run(env!("CARGO_BIN_EXE_cardnet_train"), &[&"--new", &"--out", &net0]));
    let sp = dir.join("sp");
    ok(selfplay(&tasks_file, &sp, &net0, 2, &["--combo-links", &links.display().to_string(), "--combo-force", "1.0"]));
    let (gs, rs) = (games(&sp), records(&sp));
    let assisted: usize = rs.values().flatten().filter(|r| r.assisted()).count();
    let said: u64 = gs.values().map(|g| g["assisted"].as_u64().unwrap()).sum();
    assert_eq!(assisted as u64, said, "the game lines count the assisted records");
    assert!(assisted > 0, "forced practice chose no recorded move");
    assert!(gs.values().all(|g| g["combo"]["forced"] == true));
    let summary: Value = serde_json::from_str(&std::fs::read_to_string(sp.join("summary.json")).unwrap()).unwrap();
    assert_eq!(summary["assisted_decisions"].as_u64(), Some(said));
    // an assisted record's move played is among the recorded moves
    assert!(rs.values().flatten().filter(|r| r.assisted()).all(|r| r.played != NO_MOVE || r.legal as usize > 64));
    // --combo-kinds: only games with a deck of those kinds may be forced (fixed_tasks names its decks' kinds "fixed:NAME")
    for (kinds, want) in [("fixed:d0", true), ("package", false)] {
        let spk = dir.join(format!("sp-{}", kinds.replace(':', "-")));
        ok(selfplay(&tasks_file, &spk, &net0, 2, &["--combo-links", &links.display().to_string(), "--combo-force", "1.0", "--combo-kinds", kinds]));
        let gk = games(&spk);
        // a game may be forced (here, every one that may is: force 1) when one of its decks is of a listed kind
        for g in gk.values() {
            let listed = g["deck_kinds"].as_array().unwrap().iter().any(|k| k == kinds);
            assert_eq!(g["combo"]["forced"], json!(listed), "--combo-kinds {kinds}: {}", g["deck_kinds"]);
        }
        assert_eq!(gk.values().any(|g| g["combo"]["forced"] == true), want);
        assert!(gk.values().any(|g| g["combo"]["forced"] == false), "the (d1, d1) deals are not forced");
        let rk = records(&spk);
        assert_eq!(rk.values().flatten().any(|r| r.assisted()), want, "--combo-kinds {kinds}");
        let rj: Value = serde_json::from_str(&std::fs::read_to_string(spk.join("run.json")).unwrap()).unwrap();
        assert_eq!(rj["combo"]["deck_kinds"], json!([kinds]));
    }
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn eval_games_plays_a_cardnet_on_either_side() {
    let dir = tmp("cardnet_bins_eval");
    let (decks, _) = decks_file(&dir, [4, 5]);
    let tasks_file = dir.join("tasks.jsonl");
    tasks(&decks, &tasks_file, 4_300, 8_200, 2, true);
    let net0 = dir.join("net0.json");
    ok(run(env!("CARGO_BIN_EXE_cardnet_train"), &[&"--new", &"--out", &net0]));
    let enc = Encoder::load(ENCODER);
    let az = random_az_net(&dir, &enc, 17);
    for (a, b, card_side) in [(&net0, &az, "a"), (&az, &net0, "b")] {
        let out = dir.join(format!("eval-{card_side}"));
        ok(run(env!("CARGO_BIN_EXE_eval_games"), &[&"--tasks", &tasks_file, &"--out", &out, &"--a", &"az", &"--b", &"az", &"--a-net", a, &"--b-net", b,
                                                  &"--encoder", &ENCODER, &"--workers", &"2", &"--az-sims", &"8", &"--a-sims", &"12",
                                                  &"--a-mulligan", &"value:2,2,2", &"--b-mulligan", &"value:2,2,2"]));
        let s: Value = serde_json::from_str(&std::fs::read_to_string(out.join("summary.json")).unwrap()).unwrap();
        assert_eq!((s["games"].as_u64(), s["errors"].as_u64()), (Some(8), Some(0)), "{s}");
        assert!(s["verify"]["failed"].as_array().unwrap().is_empty());
        let r: Value = serde_json::from_str(&std::fs::read_to_string(out.join("run.json")).unwrap()).unwrap();
        let other = if card_side == "a" { "b" } else { "a" };
        assert_eq!(r["sides"][card_side]["scorer"]["kind"], "cardnet");
        assert_eq!(r["sides"][card_side]["redeal"], "known");
        assert_eq!(r["sides"][card_side]["scorer"]["tokens_sha256"], TOKENS_SHA256);
        assert_eq!(r["sides"][other]["scorer"]["kind"], "az");
        assert_eq!(r["sides"]["a"]["sims"], 12);
    }
    let o = run(env!("CARGO_BIN_EXE_eval_games"), &[&"--tasks", &tasks_file, &"--out", &dir.join("bad"), &"--a", &"az", &"--b", &"random",
                                                   &"--a-net", &net0, &"--encoder", &ENCODER, &"--a-redeal", &"legacy"]);
    assert!(!o.status.success() && String::from_utf8_lossy(&o.stderr).contains("re-deals by knowledge"));
    let _ = std::fs::remove_dir_all(&dir);
}

/// The dec records of an AzNet self-play folder: per game, (ply, mover, z, legal, root value, visits).
fn dec_records(dir: &Path) -> BTreeMap<u64, Vec<(u32, u8, i8, u16, f32, Vec<u16>)>> {
    let mut out: BTreeMap<u64, Vec<_>> = BTreeMap::new();
    let mut nns: Vec<String> = std::fs::read_dir(dir).unwrap().flatten().filter_map(|e| {
        let n = e.file_name().to_string_lossy().to_string();
        Some(n.strip_prefix("dec-")?.strip_suffix(".bin")?.to_string())
    }).collect();
    nns.sort();
    for nn in nns {
        let dec = std::fs::read(dir.join(format!("dec-{nn}.bin"))).unwrap();
        let mov = std::fs::read(dir.join(format!("mov-{nn}.bin"))).unwrap();
        let mut mi = 0usize;
        for r in dec.chunks_exact(32) {
            let n = u16::from_le_bytes([r[14], r[15]]) as usize;
            let visits = (0..n).map(|k| u16::from_le_bytes([mov[mi + k * 56 + 20], mov[mi + k * 56 + 21]])).collect();
            mi += n * 56;
            out.entry(u64::from_le_bytes(r[0..8].try_into().unwrap())).or_default().push((
                u32::from_le_bytes(r[8..12].try_into().unwrap()), r[12], r[13] as i8, u16::from_le_bytes([r[18], r[19]]),
                f32::from_le_bytes(r[20..24].try_into().unwrap()), visits));
        }
    }
    for v in out.values_mut() {
        v.sort_by_key(|d| d.0);
    }
    out
}

#[test]
fn reencoded_azn_selfplay_keeps_its_targets() {
    let dir = tmp("cardnet_bins_reencode");
    let (decks, cards) = decks_file(&dir, [6, 6]);
    let tasks_file = dir.join("tasks.jsonl");
    tasks(&decks, &tasks_file, 4_400, 8_300, 6, true);
    let enc = Encoder::load(ENCODER);
    let az = random_az_net(&dir, &enc, 23);
    let links = links_file(&dir, &cards[0]);
    let (sp, spf) = (dir.join("sp"), dir.join("sp-forced"));
    ok(selfplay(&tasks_file, &sp, &az, 2, &[]));
    ok(selfplay(&tasks_file, &spf, &az, 2, &["--combo-links", &links.display().to_string(), "--combo-force", "1.0"]));
    for (src, forced) in [(&sp, false), (&spf, true)] {
        let out = dir.join(format!("re-{}", src.file_name().unwrap().to_string_lossy()));
        let o = ok(run(env!("CARGO_BIN_EXE_cardnet_reencode"), &[&"--selfplay", src, &"--tasks", &tasks_file, &"--encoder", &ENCODER, &"--out", &out,
                                                                &"--threads", &"2"]));
        let rj: Value = serde_json::from_str(&std::fs::read_to_string(out.join("run.json")).unwrap()).unwrap();
        assert_eq!(rj["failed"], 0, "{}", String::from_utf8_lossy(&o.stdout));
        let (decs, rs, gs) = (dec_records(src), records(&out), games(src));
        assert_eq!(rs.len(), decs.len());
        for (id, ds) in &decs {
            let r = &rs[id];
            assert_eq!(r.len(), ds.len(), "game {id}");
            for (x, d) in r.iter().zip(ds) {
                assert_eq!((x.ply, x.mover, x.z, x.legal, x.root_value), (d.0, d.1, f32::from(d.2), d.3, d.4), "game {id}");
                assert_eq!(x.visits, d.5, "game {id}: the original visits");
                assert!(x.played == NO_MOVE || (x.played as usize) < x.moves.len());
            }
        }
        let assisted = rs.values().flatten().filter(|r| r.assisted()).count();
        assert_eq!(assisted > 0, forced, "assisted records: {assisted}");
        let n = check_against_replay(&out, &tasks_file, &enc, &gs, &rs, 6);
        assert!(n > 50, "{n}");
    }
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn reencode_replays_a_real_generation_with_no_failure() {
    let (g, enc) = (Path::new(GEN007), Path::new(CHAMPION_ENCODER));
    if !g.join("selfplay").join("run.json").exists() || !enc.exists() {
        eprintln!("skipped: the champion line's stored generation is not on this machine ({GEN007})");
        return;
    }
    let out = tmp("cardnet_bins_gen007");
    let o = ok(run(env!("CARGO_BIN_EXE_cardnet_reencode"), &[&"--selfplay", &g.join("selfplay"), &"--tasks", &g.join("tasks.jsonl"),
                                                            &"--encoder", &enc, &"--out", &out.join("re"), &"--threads", &"4"]));
    eprintln!("{}", String::from_utf8_lossy(&o.stdout));
    let rj: Value = serde_json::from_str(&std::fs::read_to_string(out.join("re").join("run.json")).unwrap()).unwrap();
    let summary: Value = serde_json::from_str(&std::fs::read_to_string(g.join("selfplay").join("summary.json")).unwrap()).unwrap();
    assert_eq!(rj["failed"], 0);
    assert_eq!(rj["games"], summary["completed"]);
    assert_eq!(rj["decisions"], summary["decisions_recorded"]);
    // the records read back
    let first = record::read_file(out.join("re").join("obs-00.cnr")).unwrap();
    assert!(!first.is_empty() && first.iter().all(|r| r.obs.scalars.len() == N_SCALARS && r.visits.len() == r.moves.len()));
    let _ = std::fs::remove_dir_all(&out);
}

#[test]
fn the_loop_runs_two_generations_prunes_and_resumes() {
    let dir = tmp("cardnet_bins_loop");
    let (decks, _) = decks_file(&dir, [7, 8]);
    let td = dir.join("tasks");
    for g in 1..=3u64 {
        std::fs::create_dir_all(td.join(format!("gen-{g:03}"))).unwrap();
        tasks(&decks, &td.join(format!("gen-{g:03}")).join("tasks.jsonl"), 5_000 + 100 * g, 9_000 + 100 * g, 50, true);
    }
    let out = dir.join("loop");
    let common = ["--workers", "4", "--sims", "8", "--fast-sims", "4", "--full-prob", "0.5", "--window", "2", "--passes", "1", "--batch", "64",
                  "--threads", "2", "--held-out-every", "4"];
    let mut args: Vec<String> = vec!["--out".into(), out.display().to_string(), "--tasks-dir".into(), td.display().to_string(), "--encoder".into(),
                                     ENCODER.into(), "--new".into(), "--gens".into(), "2".into()];
    args.extend(common.iter().map(|s| s.to_string()));
    ok(Command::new(env!("CARGO_BIN_EXE_cardnet_loop")).args(&args).output().unwrap());
    let gens = lines(&out.join("gens.jsonl"));
    assert_eq!(gens.len(), 2);
    for (k, g) in gens.iter().enumerate() {
        assert_eq!(g["gen"].as_u64(), Some(k as u64 + 1));
        assert_eq!(g["selfplay"]["games"].as_u64(), Some(100));
        assert_eq!(g["selfplay"]["errors"].as_u64(), Some(0));
        assert!(g["selfplay"]["decisions"].as_u64().unwrap() > 100);
        assert!(g["train"]["held_out_end"]["value_loss"].as_f64().unwrap().is_finite());
        assert!(g["selfplay"]["timing_per_decision_us"]["total"].as_f64().unwrap() > 0.0);
        assert!(out.join(format!("nets/net-{:03}.json", k + 1)).exists());
    }
    assert_eq!(gens[1]["train"]["window"], json!([1, 2]));
    assert_eq!(gens[1]["pruned"], json!([1]), "after generation 2 with window 2, generation 1's records are pruned");
    let has_records = |g: u64| std::fs::read_dir(out.join(format!("gen-{g:03}/selfplay"))).unwrap().flatten().any(|e| e.path().extension().is_some_and(|x| x == "cnr"));
    assert!(!has_records(1) && has_records(2));
    assert!(out.join("gen-001/selfplay/games-00.jsonl").exists(), "the games stay");
    let h = lorcana_planner::cardnet::model::read_header(&out.join("nets/net-002.json")).unwrap();
    assert_eq!(h["generation"].as_u64(), Some(2));
    // a changed setting is refused on a resume
    let o = Command::new(env!("CARGO_BIN_EXE_cardnet_loop")).args(["--out", &out.display().to_string(), "--lr", "0.01"]).output().unwrap();
    assert!(!o.status.success());
    // a crash in generation 3: a partial self-play and a network saved without its line are redone
    std::fs::create_dir_all(out.join("gen-003/selfplay")).unwrap();
    std::fs::write(out.join("gen-003/selfplay/games-00.jsonl"), "partial\n").unwrap();
    for ext in ["json", "bin"] {
        std::fs::copy(out.join(format!("nets/net-002.{ext}")), out.join(format!("nets/net-003.{ext}"))).unwrap();
    }
    let o = ok(Command::new(env!("CARGO_BIN_EXE_cardnet_loop")).args(["--out", &out.display().to_string(), "--gens", "3"]).output().unwrap());
    let text = String::from_utf8_lossy(&o.stdout);
    assert!(text.contains("removing the partial self-play") && text.contains("training again"), "{text}");
    let gens = lines(&out.join("gens.jsonl"));
    assert_eq!(gens.len(), 3);
    assert_eq!(gens[2]["selfplay"]["games"].as_u64(), Some(100));
    let h = lorcana_planner::cardnet::model::read_header(&out.join("nets/net-003.json")).unwrap();
    assert_eq!(h["generation"].as_u64(), Some(3), "net-003 is generation 3's training, not the stale copy");
    // nothing left to do
    let o = ok(Command::new(env!("CARGO_BIN_EXE_cardnet_loop")).args(["--out", &out.display().to_string()]).output().unwrap());
    assert!(String::from_utf8_lossy(&o.stdout).contains("3 done"));
    assert_eq!(lines(&out.join("gens.jsonl")).len(), 3);
    let _ = AzConfig::default();
    let _ = std::fs::remove_dir_all(&dir);
}
