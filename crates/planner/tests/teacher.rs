//! The teacher and its practice records (crates/planner/src/teacher.rs; docs/CARDNET.md 9.2, 9.5.1 and 9.7):
//! * the search's opt-in minimum (`Search::run_forced`): every forced move gets its root visits, a low prior can't hide
//!   it, and with no forced move the search is exactly the default search (`run_sims`), for an AzNet and a CardNet;
//! * a value-only practice record (origin 3) trains its value alone: no policy gradient, the value gradient of the
//!   same position as a policy example;
//! * practice at a share of 0 trains bit for bit as without practice; a positive share draws its examples;
//! * bin cardnet_practice writes practice records (origins 2 and 3; never a held-out pair or a pair holding an excluded
//!   card) with its positions and summary, checks a sample against playouts, and bin cardnet_train and bin cardnet_loop
//!   train on them;
//! * bin cardnet_practice's combination source (`--combos`, on the real cards of tests/data/combos/sample-*.json plus a
//!   Don Karnage combination and a Prince Phillip - Vanquisher of Foes one): train combinations only, the split's
//!   holdouts (here the Vanquisher) never in a position and their pairs reported, no other card left out (Karnage is an
//!   ordinary card), tallies per kind, property and combination that add up, the source and its sha256 stated,
//!   verification per property, the balance network required;
//! * a held-back property's records are all written value-only, every other record unchanged;
//! * bin cardnet_loop's practice refresh: on a resume new practice folders and share replace the old ones from the next
//!   generation trained, which trains on the new records, and loop.json and gens.jsonl keep the history.

use std::path::{Path, PathBuf};
use std::process::{Command, Output};

use lorcana_engine::{db, Game, Move, Rng};
use lorcana_planner::az::{move_dim, AzConfig, AzNet, PilotNet, RootForce, Search, MOVES_V4, NET_FORMAT};
use lorcana_planner::cardnet::model::{CardNet, CardNetConfig, Layout};
use lorcana_planner::cardnet::obs::N_SCALARS;
use lorcana_planner::cardnet::record::{self, ObsRecord, Origin, NO_MOVE};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_pilot::CardNetPilot;
use lorcana_planner::cardnet_train::{self, as_trained, Fit, Practice, Records, TrainSettings};
use lorcana_planner::encode::Encoder;
use lorcana_planner::net::sha256_file;
use lorcana_planner::scenarios::{self, legal, Catalog, Family, Scenario};
use lorcana_planner::teacher::{self, Label, TeacherConfig};
use serde_json::{json, Value};

const ENCODER: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/data/encoder-v4.json");
const SEED: u64 = 20_261_124;

fn tmp(name: &str) -> PathBuf {
    let d = Path::new(env!("CARGO_TARGET_TMPDIR")).join(name);
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

fn ok(o: Output) -> Output {
    assert!(o.status.success(), "status {}\nstdout:\n{}\nstderr:\n{}", o.status, String::from_utf8_lossy(&o.stdout), String::from_utf8_lossy(&o.stderr));
    o
}

fn run(bin: &str, args: &[&dyn AsRef<std::ffi::OsStr>]) -> Output {
    Command::new(bin).args(args.iter().map(|a| a.as_ref())).output().unwrap()
}

/// A random version 4 AzNet for `enc`, written to `dir` (as tests/cardnet_bins.rs), and its path.
fn random_az_net(dir: &Path, enc: &Encoder, seed: u64) -> PathBuf {
    let (d, md, (h1, h2, p)) = (enc.dim(), move_dim(enc.card_dim(), MOVES_V4), (32usize, 16usize, 8usize));
    let mut r = Rng::new(seed);
    let mut v = |n: usize, scale: f32| -> Vec<f32> { (0..n).map(|_| ((r.next_u64() >> 11) as f32 / (1u64 << 53) as f32 - 0.5) * scale).collect() };
    let arrays: Vec<(&str, Vec<f32>)> = vec![("mean", vec![0.0; d]), ("std", vec![1.0; d]), ("w1", v(h1 * d, 0.2)), ("b1", v(h1, 0.4)),
        ("w2", v(h2 * h1, 0.4)), ("b2", v(h2, 0.4)), ("wv", v(h2, 0.5)), ("bv", v(1, 0.1)), ("ua", v(p * md, 2.0)), ("uh", v(p * h2, 0.5)),
        ("bp", v(p, 0.3)), ("w2p", v(p, 3.0)), ("b2p", v(1, 0.1))];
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

/// A fresh CardNet of the design's sizes (version 4's move numbers) for the built-in card token table.
fn fresh_cardnet(seed: u64) -> CardNet {
    let tokens = CardTokens::builtin();
    CardNet::init(CardNetConfig::new(N_SCALARS, tokens.vocabulary.len(), false, seed), &tokens).unwrap()
}

/// A few scenario pairs of three families.
fn some_scenarios(max: usize) -> Vec<Scenario> {
    let cat = Catalog::new(db(), &CardTokens::builtin());
    scenarios::generate(&cat, &[Family::State, Family::Counted, Family::Copy], max, SEED).0
}

/// Every candidate of a pair's side (the legal moves of X and Y) plus the legal move with the network's lowest prior.
fn candidates_with_lowest(g: &Game, sc: &Scenario, search: &mut Search) -> Vec<Move> {
    let ok = legal(g);
    let mut c: Vec<Move> = sc.x.iter().chain(&sc.y).filter(|m| ok.contains(m)).copied().collect();
    // the lowest-prior move: a one-simulation search expands the root and reports the priors
    let res = search.run_forced(g, 1, &RootForce::default());
    let low = res.moves.iter().min_by(|a, b| a.prior.partial_cmp(&b.prior).unwrap()).unwrap();
    if !c.contains(&low.mv) {
        c.push(low.mv);
    }
    c
}

#[test]
fn forced_visits_are_honoured() {
    let dir = tmp("teacher_forced");
    let enc = Encoder::load(ENCODER);
    let net = AzNet::load(&random_az_net(&dir, &enc, 5), &enc).unwrap();
    let tokens = CardTokens::builtin();
    let cnet = fresh_cardnet(9);
    let cp = CardNetPilot::new(&cnet, &enc, &tokens, Value::Null).unwrap();
    let cfg = AzConfig { sims: 300, dirichlet_eps: 0.0, ..AzConfig::default() };
    let (mut checked, mut forced_some, mut low_prior) = (0usize, 0usize, 1f32);
    for sc in some_scenarios(3) {
        for side in 0..2 {
            let g = sc.side(side);
            for (k, pnet) in [PilotNet::Az(&net), PilotNet::Card(&cp)].into_iter().enumerate() {
                let root = teacher::search_root(pnet, &enc, g, sc.me, &mut Rng::new(31 + k as u64));
                let mut probe = Search::with_net(pnet, &enc, cfg, 1);
                let cands = candidates_with_lowest(&root, &sc, &mut probe);
                let force = RootForce { moves: cands.clone(), min_visits: 40 };
                let mut s = Search::with_net(pnet, &enc, cfg, 77);
                let res = s.run_forced(&root, 300, &force);
                assert_eq!(res.root_n, 300, "{}: one root visit a simulation", sc.id);
                assert_eq!(res.moves.iter().map(|m| m.n).sum::<u32>(), 299, "{}: the first simulation expands the root", sc.id);
                for m in &res.moves {
                    if cands.contains(&m.mv) {
                        assert!(m.n >= 40, "{}: a forced move got {} visits", sc.id, m.n);
                        assert!(m.forced <= 40 && m.forced <= m.n);
                        forced_some += usize::from(m.forced > 0);
                        low_prior = low_prior.min(m.prior);
                    } else {
                        assert_eq!(m.forced, 0, "only forced moves count forced visits");
                    }
                }
                checked += 1;
            }
        }
    }
    assert!(checked >= 12, "{checked} positions");
    assert!(forced_some > 0, "the minimum overrode PUCT somewhere");
    assert!(low_prior < 0.05, "a low-prior move was among the forced ones (lowest prior {low_prior})");
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn the_default_search_is_unchanged() {
    // With no forced move (or a minimum of 0) the forced search is exactly run_sims without root noise: the same root
    // visits per move and the same value, bit for bit, for both networks. (tests/az_unchanged.rs pins the AzNet pilot's
    // whole games; run_sims itself is not touched.)
    let dir = tmp("teacher_default");
    let enc = Encoder::load(ENCODER);
    let net = AzNet::load(&random_az_net(&dir, &enc, 6), &enc).unwrap();
    let tokens = CardTokens::builtin();
    let cnet = fresh_cardnet(10);
    let cp = CardNetPilot::new(&cnet, &enc, &tokens, Value::Null).unwrap();
    let mut n = 0usize;
    for sc in some_scenarios(2) {
        for side in 0..2 {
            let g = sc.side(side);
            let ok = legal(g);
            for (k, pnet) in [PilotNet::Az(&net), PilotNet::Card(&cp)].into_iter().enumerate() {
                for seed in [3u64, 4] {
                    let cfg = AzConfig { sims: 96, cpuct: if k == 0 { 1.5 } else { 0.75 }, dirichlet_eps: 0.0, ..AzConfig::default() };
                    let root = teacher::search_root(pnet, &enc, g, sc.me, &mut Rng::new(seed));
                    let mut a = Search::with_net(pnet, &enc, cfg, seed);
                    let plain = a.run_sims(&root, None, 96);
                    for force in [RootForce::default(), RootForce { moves: ok.clone(), min_visits: 0 }] {
                        let mut b = Search::with_net(pnet, &enc, cfg, seed);
                        let forced = b.run_forced(&root, 96, &force);
                        let visits: Vec<(Move, u32)> = forced.moves.iter().map(|m| (m.mv, m.n)).collect();
                        assert_eq!(visits, plain.visits, "{}: other root visits", sc.id);
                        assert_eq!(forced.value.to_bits(), plain.value.to_bits(), "{}: another root value", sc.id);
                        assert!(forced.moves.iter().all(|m| m.forced == 0));
                        assert_eq!(a.evals, b.evals);
                    }
                    n += 1;
                }
            }
        }
    }
    assert!(n >= 16, "{n}");
    let _ = std::fs::remove_dir_all(&dir);
}

/// Practice records taught by `cp` (a few searches of a few simulations) at a few scenario sides.
fn practice_records(cp: &CardNetPilot, enc: &Encoder, n_max: usize) -> Vec<ObsRecord> {
    let tc = TeacherConfig { sims: 40, seeds: 2, min_visits: 6, ..TeacherConfig::default() };
    let mut out = Vec::new();
    for sc in some_scenarios(n_max) {
        for side in 0..2 {
            let t = teacher::teach_side(&sc, side, PilotNet::Card(cp), cp.encoder(), &tc);
            out.push(teacher::practice_record(&t, sc.side(side), &cp.observer, cp.preview, teacher::record_game(&sc, side)));
        }
    }
    let _ = enc;
    out
}

fn write_records(path: &Path, rs: &[ObsRecord]) {
    let mut f = std::io::BufWriter::new(std::fs::File::create(path).unwrap());
    for r in rs {
        record::write(&mut f, r).unwrap();
    }
}

/// `rs` as self-play records: origin 0, a result of +1 or -1, `copies` times with distinct game ids.
fn as_selfplay(rs: &[ObsRecord], copies: u64) -> Vec<ObsRecord> {
    let mut out = Vec::new();
    for c in 0..copies {
        for (k, r) in rs.iter().enumerate() {
            let game = c * 1000 + k as u64;
            out.push(ObsRecord { origin: Origin::SelfPlay, game, z: if (game / 2) % 2 == 0 { 1.0 } else { -1.0 }, ..r.clone() });
        }
    }
    out
}

#[test]
fn a_value_only_record_trains_its_value_alone() {
    let enc = Encoder::load(ENCODER);
    let tokens = CardTokens::builtin();
    let teacher_net = fresh_cardnet(11);
    let cp = CardNetPilot::new(&teacher_net, &enc, &tokens, Value::Null).unwrap();
    let rs = practice_records(&cp, &enc, 1);
    let r = rs.iter().find(|r| r.moves.len() >= 2).expect("a record with two moves").clone();
    // a fresh network's policy output weights are 0 (so are their upstream gradients): perturb every parameter
    let mut net = fresh_cardnet(12);
    let mut rng = Rng::new(3);
    for x in net.params.iter_mut() {
        *x += ((rng.next_u64() >> 11) as f32 / (1u64 << 53) as f32 - 0.5) * 0.05;
    }
    let layout = Layout::new(&net.cfg, &net.reader);
    let policy_only = ["um", "uh", "bp", "wp"].map(|n| layout.range(Layout::index(n).unwrap()));
    let value_head = ["wv", "bv"].map(|n| layout.range(Layout::index(n).unwrap()));
    let as_policy = ObsRecord { origin: Origin::Practice, ..r.clone() };
    let as_value = ObsRecord { origin: Origin::PracticeValueOnly, ..r.clone() };
    let tv = as_trained(as_value.clone());
    assert_eq!((tv.moves.len(), tv.visits.clone()), (1, vec![1]), "a value-only record keeps one move with one visit");
    assert_eq!(as_trained(as_policy.clone()), as_policy, "a policy example is read as it is");
    for q_weight in [0.0, 0.5] {
        let (sv, gv) = net.loss_and_grads(&tokens, &[&tv], q_weight, 1.0);
        let tp = as_trained(as_policy.clone());
        let (sp, gp) = net.loss_and_grads(&tokens, &[&tp], q_weight, 1.0);
        for r in &policy_only {
            assert!(gv[r.clone()].iter().all(|&x| x == 0.0), "a value-only example moves no policy parameter");
            assert!(gp[r.clone()].iter().any(|&x| x != 0.0), "a policy example does");
        }
        for r in &value_head {
            let (a, b): (Vec<u32>, Vec<u32>) = (gv[r.clone()].iter().map(|x| x.to_bits()).collect(), gp[r.clone()].iter().map(|x| x.to_bits()).collect());
            assert_eq!(a, b, "the value head's gradient is the same position's");
        }
        assert_eq!(sv.value_loss.to_bits(), sp.value_loss.to_bits());
        assert_eq!(sv.policy_loss, 0.0);
        assert!(sp.policy_loss > 0.0);
        // its visits don't matter at all
        let mut other = as_value.clone();
        other.visits.reverse();
        other.visits[0] = other.visits[0].wrapping_add(7);
        let to = as_trained(other);
        let (_, go) = net.loss_and_grads(&tokens, &[&to], q_weight, 1.0);
        assert!(gv.iter().zip(&go).all(|(a, b)| a.to_bits() == b.to_bits()), "a value-only example ignores its policy target");
    }
}

#[test]
fn practice_share_zero_is_bit_identical_and_a_share_draws() {
    let dir = tmp("teacher_share");
    let enc = Encoder::load(ENCODER);
    let tokens = CardTokens::builtin();
    let teacher_net = fresh_cardnet(13);
    let cp = CardNetPilot::new(&teacher_net, &enc, &tokens, Value::Null).unwrap();
    let prs = practice_records(&cp, &enc, 3);
    assert!(prs.iter().all(|r| r.origin.is_practice() && r.played == NO_MOVE && r.z == r.root_value));
    let (pdir, ddir) = (dir.join("practice"), dir.join("selfplay"));
    std::fs::create_dir_all(&pdir).unwrap();
    std::fs::create_dir_all(&ddir).unwrap();
    write_records(&pdir.join("practice-x.cnr"), &prs);
    write_records(&ddir.join("obs-00.cnr"), &as_selfplay(&prs, 4));
    let net0 = fresh_cardnet(14);
    let fit = Fit { cfg: &net0.cfg, tokens: &tokens };
    let data = Records::load(&[ddir.clone()], Some(&fit), 2).unwrap();
    let practice = Records::load(&[pdir.clone()], Some(&fit), 2).unwrap();
    assert_eq!(practice.len(), prs.len());
    let s = TrainSettings { allow_legacy_effects:true, passes: 1.0, batch: 16, threads: 2, seed: 7, held_out_every: 4, ..TrainSettings::default() };
    let quiet = &mut |_: &str| {};
    let mut a = net0.clone();
    let ra = cardnet_train::train(&mut a, &tokens, &data, &s, quiet).unwrap();
    let mut b = net0.clone();
    let rb = cardnet_train::train_mixed(&mut b, &tokens, &data, Some(&Practice { data: &practice, share: 0.0 }), &s, quiet).unwrap();
    assert!(a.params.iter().zip(&b.params).all(|(x, y)| x.to_bits() == y.to_bits()), "a share of 0 trains bit for bit as before");
    assert_eq!(ra["steps"], rb["steps"]);
    assert_eq!(rb["practice"]["drawn"].as_u64(), Some(0));
    assert!(ra.get("practice").is_none());
    let mut c = net0.clone();
    let rc = cardnet_train::train_mixed(&mut c, &tokens, &data, Some(&Practice { data: &practice, share: 0.25 }), &s, quiet).unwrap();
    assert_ne!(a.params, c.params, "a positive share trains on practice");
    let p = &rc["practice"];
    assert_eq!(p["per_batch"].as_u64(), Some(4));
    assert_eq!(rc["steps"], ra["steps"], "the step count is unchanged");
    assert_eq!(p["drawn"].as_u64(), Some(4 * ra["steps"].as_u64().unwrap()));
    assert!(p["drawn_value_only"].as_u64().unwrap() <= p["drawn"].as_u64().unwrap());
    assert!(p["held_out_end"].is_object());
    // reproducible
    let mut c2 = net0.clone();
    cardnet_train::train_mixed(&mut c2, &tokens, &data, Some(&Practice { data: &practice, share: 0.25 }), &s, quiet).unwrap();
    assert_eq!(c.params, c2.params);
    // practice records never enter the self-play pool, and self-play records are not practice
    let mut d = net0.clone();
    assert!(cardnet_train::train(&mut d, &tokens, &practice, &s, quiet).is_err());
    assert!(cardnet_train::train_mixed(&mut d, &tokens, &data, Some(&Practice { data: &data, share: 0.25 }), &s, quiet).is_err());
    assert!(cardnet_train::train_mixed(&mut d, &tokens, &data, Some(&Practice { data: &practice, share: 1.0 }), &s, quiet).is_err());
    let _ = std::fs::remove_dir_all(&dir);
}

fn lines(path: &Path) -> Vec<Value> {
    std::fs::read_to_string(path).unwrap().lines().filter(|l| !l.trim().is_empty()).map(|l| serde_json::from_str(l).unwrap()).collect()
}

fn read_dir_records(dir: &Path) -> Vec<ObsRecord> {
    let mut files: Vec<PathBuf> =
        std::fs::read_dir(dir).unwrap().flatten().map(|e| e.path()).filter(|p| p.extension().is_some_and(|x| x == "cnr")).collect();
    files.sort();
    files.iter().flat_map(|f| record::read_file(f).unwrap()).collect()
}

fn practice_run(net: &Path, az: &Path, out: &Path, extra: &[&str]) -> Output {
    let mut args: Vec<String> = ["--net", &net.display().to_string(), "--encoder", ENCODER, "--out", &out.display().to_string(), "--families",
                                 "state,counted,shift", "--sims", "24", "--seeds", "2", "--min-visits", "4", "--max-per-family", "3",
                                 "--threads", "2", "--verify", "1", "--verify-net", &az.display().to_string(), "--verify-playouts", "2",
                                 "--verify-sims", "4", "--verify-max-plies", "40"]
        .iter()
        .map(|s| s.to_string())
        .collect();
    args.extend(extra.iter().map(|s| s.to_string()));
    Command::new(env!("CARGO_BIN_EXE_cardnet_practice")).args(&args).output().unwrap()
}

#[test]
fn the_practice_program_writes_checks_and_trains() {
    let dir = tmp("teacher_bins");
    let enc = Encoder::load(ENCODER);
    let az = random_az_net(&dir, &enc, 8);
    let net0 = dir.join("net0.json");
    ok(run(env!("CARGO_BIN_EXE_cardnet_train"), &[&"--new", &"--out", &net0, &"--init-seed", &"3"]));
    let p = dir.join("practice");
    ok(practice_run(&net0, &az, &p, &[]));
    let summary: Value = serde_json::from_str(&std::fs::read_to_string(p.join("summary.json")).unwrap()).unwrap();
    let positions = lines(&p.join("positions.jsonl"));
    let recs = read_dir_records(&p);
    // every practice position has its record; the held-out line has none
    let written: Vec<&Value> = positions.iter().filter(|x| !x["held_out"].as_bool().unwrap()).collect();
    let held: Vec<&Value> = positions.iter().filter(|x| x["held_out"].as_bool().unwrap()).collect();
    assert_eq!(recs.len(), written.len());
    assert!(!held.is_empty(), "the held-out meta line is taught for the report");
    assert!(held.iter().all(|x| x["record"].is_null()));
    assert!(held.iter().all(|x| x["id"].as_str().unwrap().starts_with("held_out/")));
    let games: std::collections::BTreeSet<u64> = recs.iter().map(|r| r.game).collect();
    for x in &written {
        assert!(games.contains(&x["record"]["game"].as_u64().unwrap()));
        let origin = x["record"]["origin"].as_u64().unwrap();
        let want = if x["label"] == "reliable" && !x["record"]["held_back"].as_bool().unwrap() { 2 } else { 3 };
        assert_eq!(origin, want, "{}: label {} written as origin {origin}", x["id"], x["label"]);
    }
    for r in &recs {
        assert!(r.origin.is_practice());
        assert_eq!((r.played, r.ply), (NO_MOVE, 0));
        assert_eq!(r.z, r.root_value, "z is the teacher's value");
        assert!(r.visits.iter().map(|&v| u32::from(v)).sum::<u32>() > 0 && r.moves.len() <= 64);
    }
    // the summary adds up
    let o = &summary["overall"];
    let n = o["positions"].as_u64().unwrap();
    assert_eq!(n as usize, written.len());
    assert_eq!(labels_add_up(o), n, "every final label is counted");
    let fam_total: u64 = summary["families"].as_object().unwrap().values().map(|f| f["positions"].as_u64().unwrap()).sum();
    assert_eq!(fam_total, n);
    // the holdouts are --exclude-cards's alone: without it no card is left out (no blanket Karnage/Phillip rule)
    assert_eq!(summary["exclusions"]["cards"], json!([]));
    assert!(summary["exclusions"]["pairs_left_out"].as_object().unwrap().is_empty());
    assert!(summary["teacher"]["positions_per_minute"].as_f64().unwrap() > 0.0);
    assert_eq!(summary["records"]["format"], record::FORMAT);
    // the check ran on a sample a family
    let v = lines(&p.join("verify.jsonl"));
    assert!(!v.is_empty());
    for (f, t) in summary["verify"]["families"].as_object().unwrap() {
        assert!(t["sampled"].as_u64().unwrap() <= 1, "{f}");
    }
    for x in &v {
        assert_eq!(x["results"].as_array().unwrap().iter().map(|c| c["results"].as_array().unwrap().len()).collect::<Vec<_>>().iter().all(|&k| k == 2), true);
        assert!(x["label"] != "one_sided");
    }
    // the same run again gives the same records (a fixed seed)
    let p2 = dir.join("practice2");
    ok(practice_run(&net0, &az, &p2, &[]));
    assert_eq!(read_dir_records(&p2), recs, "the teaching is reproducible");
    // an excluded card takes its pairs out of practice
    let named = written[0]["id"].as_str().unwrap().to_string();
    let card = named.rsplit('/').next().unwrap().to_string();
    let ex = dir.join("exclude.json");
    std::fs::write(&ex, json!({"format": "lorcana-combo-split/1", "excluded_cards": [card]}).to_string()).unwrap();
    let p3 = dir.join("practice3");
    ok(practice_run(&net0, &az, &p3, &["--exclude-cards", &ex.display().to_string()]));
    let s3: Value = serde_json::from_str(&std::fs::read_to_string(p3.join("summary.json")).unwrap()).unwrap();
    let left_out: Vec<String> =
        s3["exclusions"]["pairs_left_out"].as_object().unwrap().values().flat_map(|v| v.as_array().unwrap().iter().map(|x| x["id"].as_str().unwrap().to_string())).collect();
    assert!(left_out.contains(&named), "{named} is left out once {card} is excluded");
    let why: Vec<Value> = s3["exclusions"]["pairs_left_out"].as_object().unwrap().values().flat_map(|v| v.as_array().unwrap().clone()).collect();
    let mine = why.iter().find(|x| x["id"] == named.as_str()).unwrap();
    assert!(mine["cards"].as_array().unwrap().iter().any(|c| c.as_str().unwrap().starts_with(&format!("{card}: "))), "{mine}");
    assert!(lines(&p3.join("positions.jsonl")).iter().all(|x| x["id"] != named.as_str()));
    // a non-empty folder is refused
    assert!(!practice_run(&net0, &az, &p, &[]).status.success());

    // cardnet_train: a share of 0 trains bit for bit as without practice, a positive share mixes
    let sp = dir.join("selfplay");
    std::fs::create_dir_all(&sp).unwrap();
    write_records(&sp.join("obs-00.cnr"), &as_selfplay(&recs, 3));
    let train = |out: &Path, extra: &[&str]| {
        let mut args: Vec<String> = ["--init", &net0.display().to_string(), "--data", &sp.display().to_string(), "--out", &out.display().to_string(),
                                     "--passes", "1", "--batch", "16", "--threads", "2", "--seed", "5", "--held-out-every", "4"]
            .iter()
            .map(|s| s.to_string())
            .collect();
        args.extend(extra.iter().map(|s| s.to_string()));
        ok(Command::new(env!("CARGO_BIN_EXE_cardnet_train")).args(&args).output().unwrap());
    };
    let (n1, n2, n3) = (dir.join("n1.json"), dir.join("n2.json"), dir.join("n3.json"));
    train(&n1, &[]);
    train(&n2, &["--practice", &p.display().to_string(), "--practice-share", "0"]);
    train(&n3, &["--practice", &p.display().to_string(), "--practice-share", "0.25"]);
    let bin = |n: &Path| std::fs::read(n.with_extension("bin")).unwrap();
    assert_eq!(bin(&n1), bin(&n2), "--practice-share 0 trains bit for bit as without practice");
    assert_ne!(bin(&n1), bin(&n3));
    let st: Value = serde_json::from_str(&std::fs::read_to_string(n3.with_extension("stats.json")).unwrap()).unwrap();
    assert_eq!(st["training"]["practice"]["per_batch"].as_u64(), Some(4));
    assert!(st["training"]["practice"]["drawn"].as_u64().unwrap() > 0);
    assert!(!Command::new(env!("CARGO_BIN_EXE_cardnet_train"))
        .args(["--init", &net0.display().to_string(), "--data", &sp.display().to_string(), "--out", &dir.join("n4.json").display().to_string(),
               "--practice-share", "0.25"])
        .output()
        .unwrap()
        .status
        .success(), "a share without practice records is refused");
    let _ = Label::ALL;
    let _ = std::fs::remove_dir_all(&dir);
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

/// The combination source's test inputs (written to `dir`): mechanisms.json and split.json with the five real train
/// combinations of tests/data/combos/sample-*.json, a train combination whose writer is Don Karnage - Debonair Pirate
/// (Jetsam - Opportunistic Eel reads the damage), and one whose only reader is Prince Phillip - Vanquisher of Foes,
/// listed in `excluded_cards` as the real split lists it (`holdout` false: not listed, an ordinary card).
fn combo_inputs(dir: &Path) -> (PathBuf, PathBuf) {
    combo_inputs_with(dir, true)
}

fn combo_inputs_with(dir: &Path, holdout: bool) -> (PathBuf, PathBuf) {
    let mut m: Value = serde_json::from_str(SAMPLE_MECHANISMS).unwrap();
    let cards = m["cards"].as_array_mut().unwrap();
    let damage = |quant: &str| json!({"prop": "damaged", "side": "opponent", "type": "Character", "quant": quant, "verb": "damage"});
    cards.push(json!({"label": KARNAGE, "abilities": [{"index": 0, "use": "cast", "writes": [damage("every")], "reads": []}]}));
    cards.push(json!({"label": "Jetsam - Opportunistic Eel", "abilities": [{"index": 0, "use": "cast", "writes": [damage("chosen")],
        "reads": [{"prop": "damaged", "side": "opponent", "type": "Character", "quant": "chosen", "verb": "damage", "via": "selector"}]}]}));
    cards.push(json!({"label": VANQUISHER, "abilities": [{"index": 0, "use": "cast",
        "writes": [{"prop": "banished", "side": "opponent", "type": "Character", "quant": "every", "verb": "banish"}],
        "reads": [{"prop": "damaged", "side": "opponent", "type": "Character", "quant": "every", "verb": "banish", "via": "selector"}]}]}));
    let mut s: Value = serde_json::from_str(SAMPLE_SPLIT).unwrap();
    for (key, reader, read) in [(KARNAGE_COMBO, "Jetsam - Opportunistic Eel", json!({"verb": "damage", "quant": "chosen", "via": "selector"})),
                                (VANQUISHER_COMBO, VANQUISHER, json!({"verb": "banish", "quant": "every", "via": "selector"}))] {
        s["combinations"][key] = json!({"key": key, "writer": {"verb": "damage", "quant": "every"}, "prop": "damaged", "side": "opponent",
            "reader": read, "timing": key.rsplit('@').next().unwrap(), "writers": [{"card": KARNAGE, "abilities": [0]}],
            "readers": [{"card": reader, "abilities": [0]}], "pairs": "all"});
        s["sets"]["train"].as_array_mut().unwrap().push(json!(key));
    }
    assert!(s["excluded_cards"].as_array().unwrap().is_empty() && s.get("rules").is_none());
    if holdout {
        s["excluded_cards"] = json!([VANQUISHER]);
    }
    let (mp, sp) = (dir.join(format!("mechanisms-{holdout}.json")), dir.join(format!("split-{holdout}.json")));
    std::fs::write(&mp, m.to_string()).unwrap();
    std::fs::write(&sp, s.to_string()).unwrap();
    (mp, sp)
}

const SAMPLE_MECHANISMS: &str = include_str!("data/combos/sample-mechanisms.json");
const SAMPLE_SPLIT: &str = include_str!("data/combos/sample-split.json");
const KARNAGE: &str = "Don Karnage - Debonair Pirate";
const VANQUISHER: &str = "Prince Phillip - Vanquisher of Foes";
const KARNAGE_COMBO: &str = "damage.every>damaged:opponent>damage.chosen.selector@next";
const VANQUISHER_COMBO: &str = "damage.every>damaged:opponent>banish.every.selector@now";

/// bin cardnet_practice on the combination source, one attempt of every kind per combination, small searches.
fn combo_run(net: &Path, az: &Path, out: &Path, inputs: &(PathBuf, PathBuf), extra: &[&str]) -> Output {
    let mut args: Vec<String> = ["--net", &net.display().to_string(), "--encoder", ENCODER, "--out", &out.display().to_string(), "--combos",
                                 &inputs.0.display().to_string(), "--split", &inputs.1.display().to_string(), "--balance-net", &az.display().to_string(),
                                 "--per-kind", "1", "--sims", "32", "--seeds", "2", "--min-visits", "4", "--threads", "2"]
        .iter()
        .map(|s| s.to_string())
        .collect();
    args.extend(extra.iter().map(|s| s.to_string()));
    Command::new(env!("CARGO_BIN_EXE_cardnet_practice")).args(&args).output().unwrap()
}

fn json_file(path: &Path) -> Value {
    serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
}

/// A summary tally's labels add up to its positions.
fn labels_add_up(t: &Value) -> u64 {
    let n = t["positions"].as_u64().unwrap();
    let sum: u64 = t["labels"].as_object().unwrap().values().map(|v| v.as_u64().unwrap()).sum();
    assert_eq!(sum, n, "{t}");
    assert_eq!(t["labels"].as_object().unwrap().len(), Label::ALL.len());
    n
}

#[test]
fn the_practice_program_builds_combination_practice() {
    let dir = tmp("teacher_combos");
    let enc = Encoder::load(ENCODER);
    let az = random_az_net(&dir, &enc, 11);
    let net0 = dir.join("net0.json");
    ok(run(env!("CARGO_BIN_EXE_cardnet_train"), &[&"--new", &"--out", &net0, &"--init-seed", &"5"]));
    let inputs = combo_inputs(&dir);
    let p = dir.join("practice");
    let verify = ["--verify", "1", "--verify-net", &az.display().to_string(), "--verify-playouts", "2", "--verify-sims", "4", "--verify-max-plies", "40"];
    ok(combo_run(&net0, &az, &p, &inputs, &verify));
    let summary = json_file(&p.join("summary.json"));
    let positions = lines(&p.join("positions.jsonl"));
    let recs = read_dir_records(&p);
    // every position is a side of a train combination's pair and has its record, in its property's file
    assert!(positions.len() >= 20, "{}", positions.len());
    assert_eq!(recs.len(), positions.len());
    let held: Vec<String> = summary["records"]["held_back"].as_array().unwrap().iter().map(|g| g.as_str().unwrap().to_string()).collect();
    for x in &positions {
        assert_eq!(x["held_out"], false);
        assert_eq!(x["combo"]["set"], "train", "{}", x["id"]);
        assert_eq!(x["property"], x["combo"]["prop"]);
        assert_eq!(x["kind"], x["recipe"]);
        let prop = x["property"].as_str().unwrap();
        // the records of a kind and a property in their own file (docs/CARDNET.md 9.11)
        let file = format!("practice-{}-{prop}.cnr", x["kind"].as_str().unwrap());
        assert_eq!(x["record"]["file"].as_str(), Some(file.as_str()));
        let in_file: Vec<u64> = record::read_file(&p.join(&file)).unwrap().iter().map(|r| r.game).collect();
        assert!(in_file.contains(&x["record"]["game"].as_u64().unwrap()), "{}: not in {file}", x["id"]);
        assert_eq!(x["label_source"], "search", "the default kinds are labelled by the search");
        let want = if x["label"] == "reliable" && !held.iter().any(|h| h == prop) { 2 } else { 3 };
        assert_eq!(x["record"]["origin"].as_u64(), Some(want), "{}", x["id"]);
        assert!(x["lore"]["mover"].is_i64() && x["lore"]["opponent"].is_i64(), "balanced with the champion: {}", x["lore"]);
    }
    for r in &recs {
        assert!(r.origin.is_practice());
        assert_eq!((r.played, r.ply, r.z), (NO_MOVE, 0, r.root_value));
    }
    // the source, with the files' sha256
    let src = &summary["source"];
    assert_eq!(src["kind"], "combos");
    assert_eq!(src["mechanisms"]["sha256"].as_str(), Some(sha256_file(&inputs.0).unwrap().as_str()));
    assert_eq!(src["split"]["sha256"].as_str(), Some(sha256_file(&inputs.1).unwrap().as_str()));
    assert_eq!((src["per_kind"].as_u64(), src["seed"].as_u64(), src["set"].as_str()), (Some(1), Some(SEED), Some("train")));
    assert_eq!(src["kinds"], json!(["help", "prepare", "waste", "lethal"]));
    // the tallies add up: per kind, per property, per property and kind, per combination
    let n = labels_add_up(&summary["overall"]);
    assert_eq!(n as usize, positions.len());
    for key in ["kinds", "properties", "property_kinds"] {
        let t = summary[key].as_object().unwrap();
        assert_eq!(t.values().map(labels_add_up).sum::<u64>(), n, "{key}");
    }
    assert!(summary["kinds"].as_object().unwrap().keys().all(|k| ["help", "prepare", "waste", "lethal"].contains(&k.as_str())));
    let top = summary["combinations"]["top"].as_array().unwrap();
    assert!(top.len() <= 30 && top.windows(2).all(|w| w[0]["positions"].as_u64() >= w[1]["positions"].as_u64()));
    assert_eq!(top.iter().map(labels_add_up).sum::<u64>(), n, "fewer than 30 combinations: the top lists them all");
    let table = json_file(&p.join("combinations.json"));
    let table = table["combinations"].as_object().unwrap();
    assert_eq!(table.len(), 7, "every attempted combination");
    for (k, c) in table {
        assert_eq!(c["generation"]["attempted"].as_u64(), Some(4), "{k}: one attempt of each kind");
    }
    // the split's holdout (the Vanquisher): its pairs never built, reported per card; never in a position
    let ex = &summary["exclusions"];
    assert_eq!(ex["split_excluded_cards"], json!([VANQUISHER]));
    let cards: Vec<&str> = ex["cards"].as_array().unwrap().iter().map(|c| c.as_str().unwrap()).collect();
    assert!(cards.contains(&VANQUISHER));
    assert!(!cards.iter().any(|c| c.starts_with("Don Karnage") || *c == "Prince Phillip - Warden of the Woods"), "only the listed holdouts: {cards:?}");
    assert_eq!(ex["holdouts_in_train_combinations"], json!({VANQUISHER: {"combinations": 1, "pairs": 1}}));
    assert_eq!((ex["holdout_pairs_never_built"].as_u64(), ex["combinations_every_pair_held_out"].clone()), (Some(1), json!([VANQUISHER_COMBO])));
    assert_eq!(ex["pairs_left_out"], json!([]));
    assert_eq!(table[VANQUISHER_COMBO]["generation"]["excluded"].as_u64(), Some(4));
    assert_eq!(table[VANQUISHER_COMBO]["kept"].as_u64(), Some(0));
    for x in &positions {
        assert!(x["combo"]["reader_card"] != VANQUISHER && x["combo"]["writer_card"] != VANQUISHER);
        assert!(!x.to_string().contains(VANQUISHER), "{}", x["id"]);
    }
    // Don Karnage is an ordinary card: his pairs are built and kept
    assert!(positions.iter().any(|x| x["combo"]["writer_card"] == KARNAGE && x["kind"] == "prepare"), "Karnage's prepare pair is practice");
    assert!(positions.iter().filter(|x| x["combo"]["key"] == KARNAGE_COMBO).count() >= 4);
    // verification: at most one position per property, only the properties taught
    let props = summary["properties"].as_object().unwrap();
    let checked = summary["verify"]["properties"].as_object().unwrap();
    assert!(!checked.is_empty());
    for (prop, t) in checked {
        assert!(props.contains_key(prop) && t["sampled"].as_u64().unwrap() <= 1, "{prop}");
    }
    assert!(lines(&p.join("verify.jsonl")).iter().all(|v| v["property"].is_string() && v["label"] != "one_sided"));
    // the balance network is required (an AzNet), the sources don't mix, --combos needs --split
    let refused = |out: &str, args: &[&str], why: &str| {
        let o = combo_run(&net0, &az, &dir.join(out), &inputs, args);
        assert!(!o.status.success(), "{args:?} accepted");
        let err = String::from_utf8_lossy(&o.stderr).to_string();
        assert!(err.contains(why), "{args:?}: {err}");
    };
    let bare = |args: &[&str]| -> Output {
        let mut a: Vec<String> = vec!["--net".into(), net0.display().to_string(), "--encoder".into(), ENCODER.into(), "--out".into(),
                                      dir.join("bare").display().to_string()];
        a.extend(args.iter().map(|s| s.to_string()));
        Command::new(env!("CARGO_BIN_EXE_cardnet_practice")).args(&a).output().unwrap()
    };
    let (m, s) = (inputs.0.display().to_string(), inputs.1.display().to_string());
    let o = bare(&["--combos", &m, "--split", &s]);
    assert!(!o.status.success() && String::from_utf8_lossy(&o.stderr).contains("--balance-net"));
    refused("r1", &["--families", "state"], "--families");
    let ex_file = dir.join("exclude.json");
    std::fs::write(&ex_file, json!({"excluded_cards": [KARNAGE]}).to_string()).unwrap();
    refused("r3", &["--exclude-cards", &ex_file.display().to_string()], "excluded_cards");
    refused("r2", &["--balance-net", &net0.display().to_string()], "CardNet");
    assert!(!bare(&["--combos", &m, "--balance-net", &az.display().to_string()]).status.success(), "--combos needs --split");
    assert!(!bare(&["--split", &s]).status.success(), "--split needs --combos");
    // the split's list is the rule: a split that doesn't list the Vanquisher holds nothing back
    let unlisted = combo_inputs_with(&dir, false);
    let pu = dir.join("practice-unlisted");
    ok(combo_run(&net0, &az, &pu, &unlisted, &[]));
    let su = json_file(&pu.join("summary.json"));
    assert_eq!((su["exclusions"]["holdout_pairs_never_built"].as_u64(), su["exclusions"]["holdouts_in_train_combinations"].clone()), (Some(0), json!({})));
    let tu = json_file(&pu.join("combinations.json"));
    assert_eq!(tu["combinations"][VANQUISHER_COMBO]["generation"]["excluded"].as_u64(), Some(0));
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn held_back_properties_are_written_value_only() {
    let dir = tmp("teacher_combos_held_back");
    let enc = Encoder::load(ENCODER);
    let az = random_az_net(&dir, &enc, 12);
    let net0 = dir.join("net0.json");
    ok(run(env!("CARGO_BIN_EXE_cardnet_train"), &[&"--new", &"--out", &net0, &"--init-seed", &"6"]));
    let inputs = combo_inputs(&dir);
    let (p1, p2) = (dir.join("practice1"), dir.join("practice2"));
    ok(combo_run(&net0, &az, &p1, &inputs, &[]));
    let s1 = json_file(&p1.join("summary.json"));
    assert_eq!(s1["records"]["held_back"], json!([]));
    // a property with policy examples, held back
    let origins = s1["records"]["origins"].as_object().unwrap();
    let prop = origins.iter().filter(|(_, o)| o["practice"].as_u64().unwrap() > 0).map(|(p, _)| p.clone()).next().expect("a property with reliable labels");
    ok(combo_run(&net0, &az, &p2, &inputs, &["--hold-back", &prop]));
    let s2 = json_file(&p2.join("summary.json"));
    assert_eq!(s2["records"]["held_back"], json!([prop]));
    assert_eq!((s2["records"]["held_back_requested"].clone(), s2["records"]["held_back_flagged"].clone()), (json!([prop]), json!([])));
    assert_eq!(s2["records"]["origins"][&prop]["practice"].as_u64(), Some(0));
    // the held-back property's records (its files: practice-<kind>-<property>.cnr, docs/CARDNET.md 9.11): every one
    // value-only, otherwise the same records; every other file unchanged
    let files: Vec<String> = s1["records"]["files"].as_array().unwrap().iter().map(|f| f.as_str().unwrap().to_string()).collect();
    let mine: Vec<&String> = files.iter().filter(|f| f.ends_with(&format!("-{prop}.cnr"))).collect();
    assert!(!mine.is_empty());
    let read = |d: &Path| -> Vec<ObsRecord> { mine.iter().flat_map(|f| record::read_file(&d.join(f)).unwrap()).collect() };
    let (r1, r2) = (read(&p1), read(&p2));
    assert_eq!(r1.len(), r2.len());
    assert!(r1.iter().any(|r| r.origin == Origin::Practice));
    for (a, b) in r1.iter().zip(&r2) {
        assert_eq!(b.origin, Origin::PracticeValueOnly);
        assert_eq!(*b, ObsRecord { origin: Origin::PracticeValueOnly, ..a.clone() });
    }
    assert!(files.len() >= 2);
    for f in files.iter().filter(|f| !mine.contains(f)) {
        assert_eq!(std::fs::read(p1.join(f)).unwrap(), std::fs::read(p2.join(f)).unwrap(), "{f}");
    }
    // the positions say so; the teacher's labels are kept as they were
    let (l1, l2) = (lines(&p1.join("positions.jsonl")), lines(&p2.join("positions.jsonl")));
    for (a, b) in l1.iter().zip(&l2) {
        assert_eq!((&a["id"], &a["label"]), (&b["id"], &b["label"]));
        let mine = b["property"] == prop.as_str();
        assert_eq!(b["record"]["held_back"].as_bool(), Some(mine));
        if mine {
            assert_eq!(b["record"]["origin"].as_u64(), Some(3));
        } else {
            assert_eq!(a["record"], b["record"]);
        }
    }
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn the_loop_passes_practice_through_and_refreshes_it() {
    let dir = tmp("teacher_loop");
    let enc = Encoder::load(ENCODER);
    let az = random_az_net(&dir, &enc, 9);
    let net0 = dir.join("net0.json");
    ok(run(env!("CARGO_BIN_EXE_cardnet_train"), &[&"--new", &"--out", &net0, &"--init-seed", &"4"]));
    // the families' practice for the first generation, combination practice for the refresh
    let p = dir.join("practice");
    ok(practice_run(&net0, &az, &p, &[]));
    let p2 = dir.join("practice-combos");
    ok(combo_run(&net0, &az, &p2, &combo_inputs(&dir), &[]));
    let n2 = read_dir_records(&p2).len();
    // two generations of tasks (two decks of 15 cards x 4, as tests/cardnet_bins.rs)
    let pool = pool();
    let deck = |salt: usize| -> Vec<String> { (0..15).flat_map(|k| std::iter::repeat(pool[(salt * 131 + k * 977) % pool.len()].clone()).take(4)).collect() };
    let decks = dir.join("decks.json");
    std::fs::write(&decks, json!({"format": "lorcana-fixed-decks/1", "decks": [{"name": "d0", "cards": deck(5)}, {"name": "d1", "cards": deck(6)}]})
        .to_string()).unwrap();
    let td = dir.join("tasks");
    for (g, base) in [(1, 6100), (2, 6200)] {
        std::fs::create_dir_all(td.join(format!("gen-00{g}"))).unwrap();
        ok(run(env!("CARGO_BIN_EXE_fixed_tasks"), &[&"--decks", &decks, &"--seed-base", &base.to_string(), &"--pair-base", &(9900 + g).to_string(),
                                                   &"--deals", &"6", &"--out", &td.join(format!("gen-00{g}/tasks.jsonl"))]));
    }
    let out = dir.join("loop");
    let looped = |args: &[&str]| -> Output {
        let mut a: Vec<String> = vec!["--out".into(), out.display().to_string()];
        a.extend(args.iter().map(|s| s.to_string()));
        Command::new(env!("CARGO_BIN_EXE_cardnet_loop")).args(&a).output().unwrap()
    };
    ok(looped(&["--tasks-dir", &td.display().to_string(), "--encoder", ENCODER, "--init", &net0.display().to_string(), "--gens", "1", "--workers", "2",
                "--sims", "8", "--fast-sims", "4", "--full-prob", "0.5", "--passes", "1", "--batch", "16", "--threads", "2", "--held-out-every", "4",
                "--practice-dir", &p.display().to_string(), "--practice-share", "0.25"]));
    let canon = |d: &Path| std::fs::canonicalize(d).unwrap().display().to_string();
    let gens = lines(&out.join("gens.jsonl"));
    assert_eq!(gens.len(), 1);
    let pr = &gens[0]["train"]["practice"];
    assert_eq!((pr["share"].as_f64(), pr["dirs"].clone()), (Some(0.25), json!([canon(&p)])));
    assert!(pr["drawn"].as_u64().unwrap() > 0, "{pr}");
    // the families' files carry no kind (docs/CARDNET.md 9.11): one object, every draw
    assert_eq!(pr["by_kind"].as_object().unwrap().keys().cloned().collect::<Vec<_>>(), vec!["unsplit".to_string()]);
    assert_eq!(pr["by_kind"]["unsplit"]["drawn"], pr["drawn"]);
    let lj = json_file(&out.join("loop.json"));
    assert_eq!(lj["settings"]["practice_share"].as_f64(), Some(0.25));
    assert_eq!(lj["settings"]["practice_dirs"].as_array().unwrap().len(), 1);
    assert!(lj.get("practice_history").is_none() && lj.get("resumed").is_none(), "a loop never refreshed writes loop.json as before");
    // other settings still can't change on a resume, and a refresh is checked like a new loop's settings
    let before = std::fs::read(out.join("loop.json")).unwrap();
    let empty = dir.join("empty");
    std::fs::create_dir_all(&empty).unwrap();
    for bad in [vec!["--lr", "0.001"], vec!["--practice-share", "1.5"], vec!["--practice-dir", &empty.display().to_string()]] {
        assert!(!looped(&bad).status.success(), "{bad:?} accepted on a resume");
    }
    assert_eq!(std::fs::read(out.join("loop.json")).unwrap(), before, "a refused resume leaves loop.json alone");
    // the refresh: the combination practice replaces the families' from generation 2 on, at another share
    ok(looped(&["--gens", "2", "--practice-dir", &p2.display().to_string(), "--practice-share", "0.5"]));
    let gens = lines(&out.join("gens.jsonl"));
    assert_eq!(gens.len(), 2);
    assert_eq!(gens[0]["train"]["practice"]["dirs"], json!([canon(&p)]), "generation 1's line keeps what it trained with");
    let pr = &gens[1]["train"]["practice"];
    assert_eq!((pr["share"].as_f64(), pr["dirs"].clone()), (Some(0.5), json!([canon(&p2)])));
    assert_eq!(pr["records"].as_u64(), Some(n2 as u64), "generation 2 read the new records");
    assert!(pr["drawn"].as_u64().unwrap() > 0, "{pr}");
    let t2 = json_file(&out.join("gen-002/train.json"));
    let files: Vec<&str> = t2["training"]["practice"]["files"].as_array().unwrap().iter().map(|f| f["file"].as_str().unwrap()).collect();
    assert!(!files.is_empty() && files.iter().all(|f| f.starts_with(&canon(&p2))), "{files:?}");
    // per kind: the combination practice's files name their kinds; the draws add up, in train.json and in gens.jsonl
    let kinds = pr["by_kind"].as_object().unwrap();
    assert!(!kinds.is_empty() && kinds.keys().all(|k| ["help", "prepare", "waste", "lethal"].contains(&k.as_str())), "{kinds:?}");
    assert_eq!(kinds.values().map(|v| v["drawn"].as_u64().unwrap()).sum::<u64>(), pr["drawn"].as_u64().unwrap());
    assert_eq!(t2["training"]["practice"]["by_file"].as_array().unwrap().len(), files.len());
    for (k, v) in kinds {
        assert_eq!(v["top1_reliable_end"], t2["training"]["practice"]["by_kind"][k]["top1_reliable_end"], "{k}");
    }
    // loop.json: the current settings and the history
    let lj = json_file(&out.join("loop.json"));
    assert_eq!((lj["settings"]["practice_share"].as_f64(), lj["settings"]["practice_dirs"].clone()), (Some(0.5), json!([canon(&p2)])));
    let h = lj["practice_history"].as_array().unwrap();
    assert_eq!(h.len(), 2);
    assert_eq!((h[0]["from_gen"].as_u64(), h[0]["dirs"].clone(), h[0]["share"].as_f64()), (Some(1), json!([canon(&p)]), Some(0.25)));
    assert_eq!((h[1]["from_gen"].as_u64(), h[1]["dirs"].clone(), h[1]["share"].as_f64()), (Some(2), json!([canon(&p2)]), Some(0.5)));
    let hf = h[1]["files"].as_array().unwrap();
    assert_eq!(hf.len(), std::fs::read_dir(&p2).unwrap().flatten().filter(|e| e.path().extension().is_some_and(|x| x == "cnr")).count());
    for f in hf {
        assert_eq!(f["sha256"].as_str(), Some(sha256_file(f["file"].as_str().unwrap()).unwrap().as_str()));
    }
    let resumed = lj["resumed"].as_array().unwrap();
    assert_eq!(resumed.last().unwrap()["practice"]["from_gen"].as_u64(), Some(2));
    let _ = std::fs::remove_dir_all(&dir);
}

const CURRICULUM_MECHANISMS: &str = include_str!("data/combos/curriculum-mechanisms.json");
const CURRICULUM_SPLIT: &str = include_str!("data/combos/curriculum-split.json");

/// The curriculum's kinds through bin cardnet_practice (docs/CARDNET.md 9.11): `--label auto` labels keep and dig by
/// playouts with the continuation pilot (named on every label) and help by the search; records go to
/// practice-<kind>-<property>.cnr; `--label playout` labels every kind by playouts; `--no-split` builds from every
/// combination mechanisms.json links.
#[test]
fn the_practice_program_labels_the_curriculum_kinds_by_playouts() {
    let dir = tmp("teacher_curriculum");
    let enc = Encoder::load(ENCODER);
    let az = random_az_net(&dir, &enc, 13);
    let net0 = dir.join("net0.json");
    ok(run(env!("CARGO_BIN_EXE_cardnet_train"), &[&"--new", &"--out", &net0, &"--init-seed", &"7"]));
    let (mp, sp) = (dir.join("mechanisms.json"), dir.join("split.json"));
    std::fs::write(&mp, CURRICULUM_MECHANISMS).unwrap();
    std::fs::write(&sp, CURRICULUM_SPLIT).unwrap();
    let inputs = (mp.clone(), sp.clone());
    let playout = ["--playouts", "2", "--playout-sims", "2", "--playout-max-plies", "30", "--continuation", &net0.display().to_string()];
    let p = dir.join("practice");
    let mut args: Vec<&str> = vec!["--kinds", "keep,dig,help", "--per-kind", "2"];
    args.extend(playout);
    ok(combo_run(&net0, &az, &p, &inputs, &args));
    let summary = json_file(&p.join("summary.json"));
    let positions = lines(&p.join("positions.jsonl"));
    let net_sha = sha256_file(&net0).unwrap();
    let mut seen = std::collections::BTreeSet::new();
    for x in &positions {
        let kind = x["kind"].as_str().unwrap();
        seen.insert(kind.to_string());
        let file = format!("practice-{kind}-{}.cnr", x["property"].as_str().unwrap());
        assert_eq!(x["record"]["file"].as_str(), Some(file.as_str()));
        assert!(p.join(&file).exists());
        if kind == "help" {
            assert_eq!(x["label_source"], "search");
            assert!(x.get("continuation").is_none());
        } else {
            assert_eq!(x["label_source"], "playout", "{}", x["id"]);
            assert_eq!(x["continuation"]["sha256"].as_str(), Some(net_sha.as_str()), "the continuation pilot on every playout label");
            assert_eq!(x["playout"]["playouts"].as_u64(), Some(2));
            for c in x["candidates"].as_array().unwrap() {
                assert_eq!(c["q"].as_array().unwrap().len(), 2);
            }
        }
    }
    assert!(seen.contains("keep") && seen.contains("help"), "{seen:?}");
    for (k, v) in summary["kinds"].as_object().unwrap() {
        labels_add_up(v);
        let l = &v["labelling"];
        if k == "help" {
            assert_eq!(l["label_source"], "search");
        } else {
            assert_eq!(l["label_source"], "playout");
            assert_eq!(l["continuation"]["sha256"].as_str(), Some(net_sha.as_str()));
            assert_eq!(l["playouts_per_candidate"].as_u64(), Some(2));
            assert!(l["reliable_stable_from"]["labels"].as_u64() <= v["reliable"].as_u64());
        }
    }
    assert_eq!(summary["teacher"]["label"], "auto");
    assert_eq!(summary["teacher"]["playout"]["continuation"]["sha256"].as_str(), Some(net_sha.as_str()));
    for (f, o) in summary["records"]["origins_by_file"].as_object().unwrap() {
        assert!(f.starts_with(&format!("practice-{}-", o["kind"].as_str().unwrap())), "{f}");
    }
    // --max-playout-pairs: a count cap on the playout-labelled pairs, the first in generation order; the search-labelled
    // pairs are untouched, and an uncapped run records no cap
    assert!(summary["playout_cap"].is_null());
    let ids_of = |v: &[serde_json::Value], src: &str| -> Vec<String> {
        let mut seen = Vec::new();
        for x in v.iter().filter(|x| x["label_source"] == src) {
            let id = x["id"].as_str().unwrap().to_string();
            if !seen.contains(&id) {
                seen.push(id);
            }
        }
        seen
    };
    let full_playout = ids_of(&positions, "playout");
    assert!(!full_playout.is_empty(), "the fixture has playout-labelled pairs");
    let pc = dir.join("practice-capped");
    let mut args: Vec<&str> = vec!["--kinds", "keep,dig,help", "--per-kind", "2", "--max-playout-pairs", "1"];
    args.extend(playout);
    ok(combo_run(&net0, &az, &pc, &inputs, &args));
    let capped = lines(&pc.join("positions.jsonl"));
    let cap = &json_file(&pc.join("summary.json"))["playout_cap"];
    assert_eq!(cap["cap"].as_u64(), Some(1));
    assert_eq!(cap["taught"].as_u64(), Some(1));
    assert_eq!(cap["left_out"].as_u64(), Some(full_playout.len() as u64 - 1));
    assert_eq!(ids_of(&capped, "playout"), vec![full_playout[0].clone()], "the first playout pair in generation order");
    assert_eq!(ids_of(&capped, "search"), ids_of(&positions, "search"), "the cap leaves search-labelled pairs alone");
    // --label playout labels every kind by playouts; --no-split builds from every combination (no train set needed)
    let p2 = dir.join("practice-all");
    let mut args: Vec<&str> = vec!["--kinds", "help", "--per-kind", "1", "--label", "playout"];
    args.extend(playout);
    ok(combo_run(&net0, &az, &p2, &inputs, &args));
    assert!(lines(&p2.join("positions.jsonl")).iter().all(|x| x["label_source"] == "playout"));
    let bare = |out: &str, extra: &[&str]| -> Output {
        let mut a: Vec<String> = vec!["--net".into(), net0.display().to_string(), "--encoder".into(), ENCODER.into(), "--out".into(),
                                      dir.join(out).display().to_string(), "--combos".into(), mp.display().to_string(), "--balance-net".into(),
                                      az.display().to_string(), "--kinds".into(), "keep".into(), "--per-kind".into(), "1".into(), "--threads".into(), "2".into()];
        a.extend(playout.iter().map(|s| s.to_string()));
        a.extend(extra.iter().map(|s| s.to_string()));
        Command::new(env!("CARGO_BIN_EXE_cardnet_practice")).args(&a).output().unwrap()
    };
    ok(bare("practice-nosplit", &["--no-split"]));
    let s3 = json_file(&dir.join("practice-nosplit/summary.json"));
    assert_eq!(s3["source"]["set"], "all");
    assert!(s3["source"]["split"]["file"].is_null());
    assert!(s3["source"]["combinations_attempted"].as_u64().unwrap() >= 3, "every link of mechanisms.json");
    assert!(!bare("r1", &[]).status.success(), "--combos needs --split or --no-split");
    assert!(!bare("r2", &["--no-split", "--split", &sp.display().to_string()]).status.success());
    assert!(!bare("r3", &["--no-split", "--label", "neither"]).status.success());
    let _ = std::fs::remove_dir_all(&dir);
}
