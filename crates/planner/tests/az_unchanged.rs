//! The AzNet pilot plays exactly the games it played before CardNet became a pilot (Nov 23, 2026).
//!
//! Each case plays a few whole games with `AzPilot` and digests everything the pilot decides: every move picked, and
//! every recorded decision (ply, mover, legal count, root value, position values, move records, visits), the searches
//! and evaluations counted and the mulligans. The digests were computed on branch planner-cards d01722c, before the
//! search learned to hold a CardNet (crates/planner/src/cardnet_pilot.rs); a changed digest means the AzNet path changed.
//! The cases cover PUCT with root noise, temperature and playout cap randomization, the value mulligan (greedy opponent
//! moves and value-only calls), several re-deals, the Gumbel root, the legacy re-deal with version 5 previews made on the
//! searched copy, and an encoder with the card evidence block (copies that carry the mover's knowledge). The last case
//! is the champion itself (T11-b3-net-008 and its encoder) when the lab's files are on this machine
//! (`AZ_UNCHANGED_CHAMPION`, `AZ_UNCHANGED_ENCODER` override the paths); it is skipped elsewhere.

use std::path::{Path, PathBuf};
use std::sync::Arc;

use lorcana_engine::*;
use lorcana_planner::az::*;
use lorcana_planner::encode::{evidence2_names, evidence_names, Encoder};
use lorcana_planner::net::sha256_hex;
use lorcana_planner::schema::schema_id;
use serde_json::Value;

const CORE_POOL: &str = include_str!("../../../data/core_pool.txt");
const V4_JSON: &str = include_str!("../data/encoder-v4.json");
const V4_BIN: &[u8] = include_bytes!("../data/encoder-v4.bin");
const CHAMPION: &str = "/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/az-loop-v4-20261122/b3/loop/nets/net-008.json";
const CHAMPION_ENCODER: &str = "/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/az-scale-20261120/encoder/encoder.json";

fn core_pool(db: &CardDb) -> Vec<u16> {
    let mut out: Vec<u16> = CORE_POOL
        .lines()
        .map(str::trim)
        .filter(|l| !l.is_empty())
        .filter_map(|name| db.get(name))
        .filter(|&id| db.cards[id as usize].implemented && db.cards[id as usize].inks != 0)
        .collect();
    out.sort_unstable();
    out.dedup();
    out
}

/// Two inks, 60 cards from four copies of each pool card of those inks (as tests/az_redeals.rs).
fn random_deck(db: &CardDb, pool: &[u16], rng: &mut Rng) -> Vec<u16> {
    loop {
        let a = rng.gen_index(6) as u8;
        let mut b = rng.gen_index(5) as u8;
        if b >= a {
            b += 1;
        }
        let colors = (1u8 << a) | (1u8 << b);
        let cards: Vec<u16> = pool.iter().copied().filter(|&c| db.cards[c as usize].inks & !colors == 0).collect();
        if cards.len() < 15 {
            continue;
        }
        let mut copies: Vec<u16> = cards.iter().flat_map(|&c| std::iter::repeat(c).take(4)).collect();
        rng.shuffle(&mut copies);
        copies.truncate(60);
        return copies;
    }
}

/// v4's header with the deck-aware blocks and both evidence blocks (as tests/encode_evidence2.rs).
fn evidence2_encoder() -> Encoder {
    let mut h: Value = serde_json::from_str(V4_JSON).unwrap();
    let card_names: Vec<String> = h["card_names"].as_array().unwrap().iter().map(|v| v.as_str().unwrap().to_string()).collect();
    let mut names: Vec<String> = h["names"].as_array().unwrap().iter().map(|v| v.as_str().unwrap().to_string()).collect();
    for p in ["library_me", "discard_opp"] {
        names.extend(card_names.iter().map(|n| format!("{p}:{n}")));
    }
    names.extend(evidence_names(card_names.len()));
    names.extend(evidence2_names(card_names.len()));
    h["dim"] = Value::from(names.len());
    h["schema_id"] = Value::from(schema_id(names.len(), &names));
    h["names"] = Value::from(names);
    Encoder::from_parts(&h.to_string(), V4_BIN, db()).unwrap()
}

/// A random network of move features `version` for `enc`, written to `dir` as `name` and loaded.
fn random_net(dir: &Path, name: &str, enc: &Encoder, version: u8, seed: u64) -> AzNet {
    let (d, md, (h1, h2, p)) = (enc.dim(), move_dim(enc.card_dim(), version), (32usize, 16usize, 8usize));
    let mut r = Rng::new(seed);
    let mut v = |n: usize, scale: f32| -> Vec<f32> {
        (0..n).map(|_| ((r.next_u64() >> 11) as f32 / (1u64 << 53) as f32 - 0.5) * scale).collect()
    };
    let mean = v(d, 0.2);
    let std: Vec<f32> = (0..d).map(|i| if i % 11 == 0 { 0.0 } else { 0.5 + (i % 7) as f32 * 0.1 }).collect();
    let arrays: Vec<(&str, Vec<f32>)> = vec![
        ("mean", mean),
        ("std", std),
        ("w1", v(h1 * d, 0.2)),
        ("b1", v(h1, 0.4)),
        ("w2", v(h2 * h1, 0.4)),
        ("b2", v(h2, 0.4)),
        ("wv", v(h2, 0.5)),
        ("bv", v(1, 0.1)),
        ("ua", v(p * md, 0.6)),
        ("uh", v(p * h2, 0.5)),
        ("bp", v(p, 0.3)),
        ("w2p", v(p, 0.8)),
        ("b2p", v(1, 0.1)),
    ];
    let mut blob: Vec<u8> = Vec::new();
    let mut index = serde_json::Map::new();
    let mut off = 0usize;
    for (n, vals) in &arrays {
        index.insert(n.to_string(), serde_json::json!([off, vals.len()]));
        off += vals.len();
        for x in vals {
            blob.extend_from_slice(&x.to_le_bytes());
        }
    }
    let header = serde_json::json!({"format": NET_FORMAT, "dim": d, "h1": h1, "h2": h2, "p": p, "card_dim": enc.card_dim(),
        "move_dim": md, "schema_id": enc.schema_id(), "arrays": index, "bin": format!("{name}.bin"), "moves": version});
    std::fs::create_dir_all(dir).unwrap();
    std::fs::write(dir.join(format!("{name}.bin")), blob).unwrap();
    let path = dir.join(format!("{name}.json"));
    std::fs::write(&path, header.to_string()).unwrap();
    AzNet::load(&path, enc).unwrap()
}

fn tmp(name: &str) -> PathBuf {
    let d = Path::new(env!("CARGO_TARGET_TMPDIR")).join(name);
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

/// Plays `games` games (deal k: random decks from `Rng::new(base + k)`, `Game::begin` seeded `base + k`), both seats an
/// `AzPilot` made by `make(seed)`, at most 400 plies each, and returns the sha256 of everything they decided.
fn digest<'n>(db: &Arc<CardDb>, games: u64, base: u64, opening: Opening, make: &dyn Fn(u64) -> AzPilot<'n>) -> (String, usize, usize) {
    let pool = core_pool(db);
    let mut h: Vec<u8> = Vec::new();
    let (mut plies, mut recorded) = (0usize, 0usize);
    for k in 0..games {
        let seed = base + k;
        let mut rng = Rng::new(seed);
        let (a, b) = (random_deck(db, &pool, &mut rng), random_deck(db, &pool, &mut rng));
        let mut pilots = [make(2 * seed), make(2 * seed + 1)];
        // These are historical policy digests, before the finishing-quest guard.
        // Keep the original hashes; the new guard has separate regression tests.
        for pilot in &mut pilots {
            pilot.immediate_win_guard = false;
        }
        let mut g = Game::begin(db.clone(), &a, &b, seed, opening);
        let mut n = 0u32;
        while g.outcome() == Outcome::Ongoing && n < 400 {
            let legal = g.legal();
            let legal = legal.as_slice().to_vec();
            let me = g.to_move();
            let before = pilots[me as usize].decisions.len();
            let pick = pilots[me as usize].choose(&g, me, &legal);
            assert!(pick < legal.len(), "game {seed}: pick {pick} of {} moves", legal.len());
            if pilots[me as usize].decisions.len() > before {
                pilots[me as usize].decisions.last_mut().unwrap().ply = n;
            }
            h.extend_from_slice(&(pick as u16).to_le_bytes());
            g.apply(legal[pick]);
            n += 1;
        }
        plies += n as usize;
        h.extend_from_slice(&n.to_le_bytes());
        for p in &pilots {
            h.extend_from_slice(&p.evals().to_le_bytes());
            h.extend_from_slice(&p.searches[0].to_le_bytes());
            h.extend_from_slice(&p.searches[1].to_le_bytes());
            h.extend_from_slice(&p.mulligans[0].to_le_bytes());
            h.extend_from_slice(&p.mulligans[1].to_le_bytes());
            for d in &p.decisions {
                recorded += 1;
                h.extend_from_slice(&d.ply.to_le_bytes());
                h.push(d.mover);
                h.extend_from_slice(&d.legal.to_le_bytes());
                h.extend_from_slice(&d.root_value.to_bits().to_le_bytes());
                h.extend_from_slice(&(d.x.len() as u32).to_le_bytes());
                for v in &d.x {
                    h.extend_from_slice(&v.to_bits().to_le_bytes());
                }
                for (c, &v) in d.codes.iter().zip(&d.visits) {
                    h.extend_from_slice(&move_record(c, v, MOVES_V5));
                }
            }
        }
    }
    (sha256_hex(&h), plies, recorded)
}

/// Checks a case's digest against its pin, printing it (to pin a new case); a mismatch is added to `bad`.
fn check(bad: &mut Vec<String>, name: &str, got: (String, usize, usize), want: &str) {
    eprintln!("{name}: {} ({} plies, {} recorded decisions)", got.0, got.1, got.2);
    assert!(got.1 > 100, "{name}: only {} plies", got.1);
    if got.0 != want {
        bad.push(format!("{name}: {} (pinned {want})", got.0));
    }
}

#[test]
fn the_az_pilot_plays_the_pinned_games() {
    let db: Arc<CardDb> = db();
    let dir = tmp("az_unchanged");
    let enc = Encoder::v4();
    let net = random_net(&dir, "v4", &enc, MOVES_V4, 11);
    let net5 = random_net(&dir, "v5", &enc, MOVES_V5, 12);
    let mut bad = Vec::new();

    // PUCT, nothing else: the match pilot.
    let cfg = AzConfig { sims: 24, dirichlet_eps: 0.0, ..AzConfig::default() };
    check(&mut bad, "plain", digest(&db, 6, 61_000, Opening::Keep, &|s| AzPilot::new(&net, &enc, cfg, s)), PIN_PLAIN);

    // Self-play: root noise, temperature, playout cap randomization, recording.
    let cfg = AzConfig { sims: 32, dirichlet_alpha: 1.0, ..AzConfig::default() };
    check(&mut bad, "selfplay", digest(&db, 6, 62_000, Opening::Keep, &|s| {
        let mut p = AzPilot::new(&net, &enc, cfg, s);
        (p.noise, p.temp_moves, p.record, p.fast_sims, p.full_prob) = (true, 15, true, 8, 0.5);
        p
    }), PIN_SELFPLAY);

    // The value mulligan (greedy opponent moves, value-only calls).
    let cfg = AzConfig { sims: 16, ..AzConfig::default() };
    check(&mut bad, "mulligan", digest(&db, 4, 63_000, Opening::Mulligan, &|s| {
        let mut p = AzPilot::new(&net, &enc, cfg, s);
        p.record = true;
        p.noise = true;
        p.mulligan = MulliganMode::Value { screen: 2, finalists: 2, samples: 3 };
        p
    }), PIN_MULLIGAN);

    // Several re-deals per decision.
    let cfg = AzConfig { sims: 30, ..AzConfig::default() };
    check(&mut bad, "redeals", digest(&db, 4, 64_000, Opening::Keep, &|s| {
        let mut p = AzPilot::new(&net, &enc, cfg, s);
        p.record = true;
        p.redeals = 3;
        p
    }), PIN_REDEALS);

    // The Gumbel root, with its noise.
    let cfg = AzConfig { sims: 16, gumbel_m: 4, ..AzConfig::default() };
    check(&mut bad, "gumbel", digest(&db, 4, 65_000, Opening::Keep, &|s| {
        let mut p = AzPilot::new(&net, &enc, cfg, s);
        p.record = true;
        p.noise = true;
        p
    }), PIN_GUMBEL);

    // The legacy re-deal with version 5 previews (made on the searched copy).
    let cfg = AzConfig { sims: 16, ..AzConfig::default() };
    check(&mut bad, "legacy-v5", digest(&db, 4, 66_000, Opening::Keep, &|s| {
        let mut p = AzPilot::new(&net5, &enc, cfg, s);
        p.record = true;
        p.redeal = Redeal::Legacy { keep_looked_at: false };
        p
    }), PIN_LEGACY_V5);

    // The card evidence block: copies that carry the mover's knowledge.
    let enc2 = evidence2_encoder();
    let net2 = random_net(&dir, "ev2", &enc2, MOVES_V4, 13);
    let cfg = AzConfig { sims: 16, ..AzConfig::default() };
    check(&mut bad, "evidence2", digest(&db, 4, 67_000, Opening::Mulligan, &|s| {
        let mut p = AzPilot::new(&net2, &enc2, cfg, s);
        p.record = true;
        p.mulligan = MulliganMode::Value { screen: 2, finalists: 2, samples: 2 };
        p
    }), PIN_EVIDENCE2);
    let _ = std::fs::remove_dir_all(&dir);
    assert!(bad.is_empty(), "the AzNet pilot played other games than before: {bad:#?}");
}

#[test]
fn the_champion_plays_the_pinned_games() {
    let net_path = std::env::var("AZ_UNCHANGED_CHAMPION").unwrap_or_else(|_| CHAMPION.to_string());
    let enc_path = std::env::var("AZ_UNCHANGED_ENCODER").unwrap_or_else(|_| CHAMPION_ENCODER.to_string());
    if !Path::new(&net_path).exists() || !Path::new(&enc_path).exists() {
        eprintln!("skipped: the champion's files are not on this machine ({net_path}, {enc_path})");
        return;
    }
    let db: Arc<CardDb> = db();
    let enc = Encoder::load(&enc_path);
    let net = AzNet::load(Path::new(&net_path), &enc).unwrap();
    // The fixed phase's self-play settings at a small budget, with the value mulligan.
    let cfg = AzConfig { sims: 48, dirichlet_alpha: 1.0, ..AzConfig::default() };
    let mut bad = Vec::new();
    check(&mut bad, "champion", digest(&db, 8, 68_000, Opening::Mulligan, &|s| {
        let mut p = AzPilot::new(&net, &enc, cfg, s);
        (p.noise, p.temp_moves, p.record, p.fast_sims, p.full_prob) = (true, 15, true, 12, 0.25);
        p.mulligan = MulliganMode::Value { screen: 2, finalists: 2, samples: 4 };
        p
    }), PIN_CHAMPION);
    assert!(bad.is_empty(), "the champion played other games than before: {bad:#?}");
}

/// The first 16 tasks of the champion line's generation 7 (b3/loop/gen-007/tasks.jsonl), a fixed task set.
const GEN007_TASKS: &str = "/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/az-loop-v4-20261122/b3/loop/gen-007/tasks.jsonl";

/// The champion through the programs themselves, on a fixed task set (the first 16 tasks of the champion line's
/// generation 7): bin az_selfplay (one worker, 64/16 simulations, full-prob 0.5, the value mulligan) writes the same
/// records and games, and bin eval_games (champion against champion, 32/48 simulations, cpuct 0.75) plays the same
/// games, as the programs built from d01722c did (the pins are the sha256 of their outputs: dec, pos and mov
/// concatenated; [game, moves] and [game, moves, winner] lists).
#[test]
fn the_champion_plays_the_same_games_through_the_programs() {
    let net = std::env::var("AZ_UNCHANGED_CHAMPION").unwrap_or_else(|_| CHAMPION.to_string());
    let enc = std::env::var("AZ_UNCHANGED_ENCODER").unwrap_or_else(|_| CHAMPION_ENCODER.to_string());
    if ![&net, &enc, &GEN007_TASKS.to_string()].iter().all(|p| Path::new(p.as_str()).exists()) {
        eprintln!("skipped: the champion's files or its generation 7 tasks are not on this machine");
        return;
    }
    let dir = tmp("az_unchanged_programs");
    let text = std::fs::read_to_string(GEN007_TASKS).unwrap();
    let tasks = dir.join("tasks16.jsonl");
    std::fs::write(&tasks, text.lines().take(16).collect::<Vec<_>>().join("\n") + "\n").unwrap();
    let sp = dir.join("selfplay");
    let o = std::process::Command::new(env!("CARGO_BIN_EXE_az_selfplay"))
        .args(["--tasks", &tasks.display().to_string(), "--out", &sp.display().to_string(), "--net", &net, "--encoder", &enc, "--workers", "1",
               "--sims", "64", "--fast-sims", "16", "--full-prob", "0.5", "--cpuct", "1.5", "--fpu", "0.2", "--alpha", "1.0", "--eps", "0.25",
               "--temp-moves", "15", "--mulligan", "value", "--no-immediate-win-guard"])
        .output()
        .unwrap();
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    let mut records = Vec::new();
    for f in ["dec-00.bin", "pos-00.bin", "mov-00.bin"] {
        records.extend(std::fs::read(sp.join(f)).unwrap());
    }
    let lines = |p: &Path| -> Vec<Value> { std::fs::read_to_string(p).unwrap().lines().map(|l| serde_json::from_str(l).unwrap()).collect() };
    let mut moves: Vec<(u64, Value)> = lines(&sp.join("games-00.jsonl")).into_iter().map(|v| (v["game"].as_u64().unwrap(), v["moves"].clone())).collect();
    moves.sort_by_key(|m| m.0);
    let ev = dir.join("eval");
    let o = std::process::Command::new(env!("CARGO_BIN_EXE_eval_games"))
        .args(["--tasks", &tasks.display().to_string(), "--out", &ev.display().to_string(), "--a", "az", "--b", "az", "--a-net", &net, "--b-net", &net,
               "--encoder", &enc, "--workers", "1", "--az-sims", "32", "--a-sims", "48", "--az-cpuct", "0.75", "--a-mulligan", "value",
               "--b-mulligan", "value", "--no-immediate-win-guard"])
        .output()
        .unwrap();
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    let mut eval: Vec<(u64, Value, Value)> =
        lines(&ev.join("eval-00.jsonl")).into_iter().map(|v| (v["game"].as_u64().unwrap(), v["moves"].clone(), v["winner"].clone())).collect();
    eval.sort_by_key(|m| m.0);
    let got = (sha256_hex(&records), sha256_hex(serde_json::to_string(&moves).unwrap().as_bytes()),
               sha256_hex(serde_json::to_string(&eval).unwrap().as_bytes()));
    eprintln!("az_selfplay records {}, moves {}; eval_games moves {}", got.0, got.1, got.2);
    assert_eq!(got.0, "b2194d5cf4a18bdd21f21ad42325f90adc7bd55370665686fc92523456c1361c", "az_selfplay wrote other records than before");
    assert_eq!(got.1, "4e3ad0df3bb2f5c61c2ff65584e9c5a34886647b3feb97d1815e4d12cfe20926", "az_selfplay played other games than before");
    assert_eq!(got.2, "dfd51f4ce22929e64ba55690a6623bcbda64dcf05bac79b4ab32b7c5872c9436", "eval_games played other games than before");
    let _ = std::fs::remove_dir_all(&dir);
}

const PIN_PLAIN: &str = "6f2e64e80d59f22f79e434dc645bed1752de6f2aebaa94350ccc0d18ee6cc0ae";
const PIN_SELFPLAY: &str = "1aa623689e2c1435409ea7635d474a736cb8659da782050f3a881c74faf44c47";
const PIN_MULLIGAN: &str = "b6fd4f57f72ff4b54178a117ae93e7f6147ab38cc8949cf73f0a11da157f36b2";
const PIN_REDEALS: &str = "b73c7ea2095e0b1abf9691b5e1ddc34ed45e0b4472180bb4fc3e70602b035351";
// Re-pinned Nov 24, 2026 after merging cardnet-complete (8ab2cea, b1418e9): the knowledge record now keeps facedown
// cards a player saw, and Game::redeal_known keeps them in place instead of re-dealing them. Checked before
// re-pinning: of 200 champion self-play games on gen-007's first 200 tasks, 14 differ from the pre-merge build and every
// one of them first differs after a card was put under a permanent (combo_trace); the other 186 are identical. The
// configurations without knowledge-dependent re-deals (plain, self-play, mulligan, re-deals, legacy-v5) are unchanged.
const PIN_GUMBEL: &str = "9e23b453f0ad72ee5cc17808d905238e5ead7e3d81d8c163c4986ed5138121e6";
const PIN_LEGACY_V5: &str = "7682e14607037fdc025e363b35df798542be3aca25a21b0314d95675235a9514";
const PIN_EVIDENCE2: &str = "faf7ac9d4919ab6067467c3c233e2204d094f3584bc3e3a5869be70929f41a95";
const PIN_CHAMPION: &str = "7147ec330ae2feb6609d357961208db12653e4bdcab5c0d745146fca28833ac2";
