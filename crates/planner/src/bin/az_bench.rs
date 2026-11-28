//! Speed and exactness benchmark for `az::AzNet::eval` (Nov 22, 2026: the planner-speed work).
//!
//! ```text
//! az_bench corpus --tasks TASKS.jsonl --net NET.json --encoder ENC.json --out CORPUS.jsonl [--games G] [--sims S]
//!                 [--every K]
//! az_bench time --corpus CORPUS.jsonl --net NET.json --encoder ENC.json [--reps R] [--trunk]
//! ```
//!
//! `corpus` plays the first G tasks (default 20) with the network on both sides, as eval_games plays an `az` side
//! (`--az-sims` S, default 64; the network's re-deal; `--a-mulligan value`; pilot seeds as eval_games makes them, side
//! A in seat 0), and writes every K-th searched decision (default 1) as one JSON line: `x`, the searched position's
//! nonzero inputs as [index, value] pairs, and `codes`, its moves' codes for the network's move-feature version (the
//! inputs of the search's root evaluation, `az::Decision`). It prints the network calls per game.
//!
//! `time` loads the corpus and, on one thread, evaluates every position `--reps` times (default 20), reporting the
//! median and fastest pass in microseconds per call. `--trunk` evaluates without move codes (the value and the
//! policy's hidden layer only). It also prints `digest`: the sha256 of every value's and logit's bits, in corpus order,
//! so two builds can be checked for identical outputs.
//!
//! Only the crate's public interface is used, so the same file builds against older commits for A/B timing.
use std::io::{BufRead, Write};
use std::path::PathBuf;
use std::time::Instant;

use lorcana_engine::{db, Outcome};
use lorcana_planner::az::{AzConfig, AzNet, AzPilot, MoveCode, MulliganMode, PermCode, Scratch, EXTRAS5, MOVES_V2, MOVES_V3, MOVES_V4,
                          MOVES_V5};
use lorcana_planner::encode::Encoder;
use lorcana_planner::net::sha256_hex;
use lorcana_planner::tasks::{self, read_tasks};
use serde_json::{json, Value};

fn fail(msg: &str) -> ! {
    eprintln!("az_bench: {msg}");
    std::process::exit(2)
}

fn perm_json(p: &PermCode) -> [i32; 11] {
    [i32::from(p.flags), i32::from(p.strength), i32::from(p.willpower), i32::from(p.damage), i32::from(p.lore),
     i32::from(p.under), i32::from(p.kw), i32::from(p.challenger), i32::from(p.resist), i32::from(p.singer),
     i32::from(p.status)]
}

/// A code's fields as integers (az_probe's order: version 1, then 2, 3, 4 and 5's fields).
fn code_json(c: &MoveCode, version: u8) -> Vec<i32> {
    let mut v = vec![i32::from(c.kind), i32::from(c.flag), i32::from(c.extra), i32::from(c.src), i32::from(c.dst)];
    if version >= MOVES_V2 {
        v.extend([i32::from(c.ctx), i32::from(c.pick), i32::from(c.about), i32::from(c.aux), i32::from(c.damage),
                  i32::from(c.willpower), i32::from(c.tflags), i32::from(c.nval), i32::from(c.zone)]);
    }
    if version >= MOVES_V3 {
        v.extend([i32::from(c.fight), i32::from(c.to_def), i32::from(c.to_atk)]);
    }
    if version >= MOVES_V4 {
        v.extend(perm_json(&c.actor));
        v.extend(perm_json(&c.target));
        v.extend([i32::from(c.exposed), i32::from(c.exposed_free)]);
    }
    if version >= MOVES_V5 {
        v.extend(c.preview.iter().map(|&x| i32::from(x)));
    }
    v
}

fn perm_from(v: &[i64]) -> PermCode {
    PermCode { flags: v[0] as u8, strength: v[1] as i8, willpower: v[2] as i8, damage: v[3] as u8, lore: v[4] as i8,
               under: v[5] as u8, kw: v[6] as u8, challenger: v[7] as i8, resist: v[8] as i8, singer: v[9] as i8,
               status: v[10] as u16 }
}

fn code_from(v: &[i64], version: u8) -> MoveCode {
    let mut c = MoveCode::NONE;
    c.kind = v[0] as u8;
    c.flag = v[1] as u8;
    c.extra = v[2] as u8;
    c.src = v[3] as i16;
    c.dst = v[4] as i16;
    if version >= MOVES_V2 {
        c.ctx = v[5] as u8;
        c.pick = v[6] as i16;
        c.about = v[7] as i16;
        c.aux = v[8] as i16;
        c.damage = v[9] as u8;
        c.willpower = v[10] as u8;
        c.tflags = v[11] as u8;
        c.nval = v[12] as u8;
        c.zone = v[13] as u8;
    }
    if version >= MOVES_V3 {
        c.fight = v[14] as u8;
        c.to_def = v[15] as u8;
        c.to_atk = v[16] as u8;
    }
    if version >= MOVES_V4 {
        c.actor = perm_from(&v[17..28]);
        c.target = perm_from(&v[28..39]);
        c.exposed = v[39] as u8;
        c.exposed_free = v[40] as u8;
    }
    if version >= MOVES_V5 {
        for k in 0..EXTRAS5 {
            c.preview[k] = v[41 + k] as i8;
        }
    }
    c
}

struct Args {
    mode: String,
    tasks: PathBuf,
    net: PathBuf,
    encoder: PathBuf,
    out: PathBuf,
    corpus: PathBuf,
    games: usize,
    sims: usize,
    every: usize,
    reps: usize,
    trunk: bool,
}

fn parse() -> Args {
    let mut it = std::env::args().skip(1);
    let mode = it.next().unwrap_or_else(|| fail("az_bench corpus|time ..."));
    let mut a = Args { mode, tasks: PathBuf::new(), net: PathBuf::new(), encoder: PathBuf::new(), out: PathBuf::new(),
                       corpus: PathBuf::new(), games: 20, sims: 64, every: 1, reps: 20, trunk: false };
    while let Some(k) = it.next() {
        let mut val = || it.next().unwrap_or_else(|| fail(&format!("{k} needs a value")));
        match k.as_str() {
            "--tasks" => a.tasks = PathBuf::from(val()),
            "--net" => a.net = PathBuf::from(val()),
            "--encoder" => a.encoder = PathBuf::from(val()),
            "--out" => a.out = PathBuf::from(val()),
            "--corpus" => a.corpus = PathBuf::from(val()),
            "--games" => a.games = val().parse().unwrap_or_else(|_| fail("--games: not a number")),
            "--sims" => a.sims = val().parse().unwrap_or_else(|_| fail("--sims: not a number")),
            "--every" => a.every = val().parse::<usize>().unwrap_or_else(|_| fail("--every: not a number")).max(1),
            "--reps" => a.reps = val().parse::<usize>().unwrap_or_else(|_| fail("--reps: not a number")).max(1),
            "--trunk" => a.trunk = true,
            other => fail(&format!("unknown argument {other}")),
        }
    }
    a
}

/// eval_games' pilot seed for side `side` of a deal seeded `seed`.
fn pilot_seed(seed: u64, side: usize) -> u64 {
    tasks::mix64((1u64 << 63) | (seed.wrapping_mul(2) & !(1u64 << 63)) | side as u64)
}

fn corpus(a: &Args) {
    let enc = Encoder::try_load(&a.encoder).unwrap_or_else(|e| fail(&e));
    let net = AzNet::load(&a.net, &enc).unwrap_or_else(|e| fail(&e));
    let db = db();
    let tasks = read_tasks(&a.tasks, &db).unwrap_or_else(|e| fail(&e));
    let version = net.moves();
    let mut w = std::io::BufWriter::new(std::fs::File::create(&a.out).unwrap_or_else(|e| fail(&e.to_string())));
    let cfg = AzConfig { sims: a.sims, cpuct: 1.5, fpu: 0.2, ..AzConfig::default() };
    let (mut games, mut evals, mut decisions, mut written, mut seen, mut plies) = (0usize, 0u64, 0usize, 0usize, 0usize, 0usize);
    let started = Instant::now();
    for t in tasks.iter().take(a.games) {
        let mut g = t.setup.deal(db.clone(), &t.decks, t.seed);
        let mut pilots = [0usize, 1].map(|side| {
            let mut p = AzPilot::new(&net, &enc, cfg, pilot_seed(t.seed, side));
            p.mulligan = MulliganMode::VALUE;
            p.record = true;
            p
        });
        let mut n = 0usize;
        while g.outcome() == Outcome::Ongoing && n < 3000 {
            let legal = g.legal();
            let legal = legal.as_slice();
            let me = g.to_move();
            let i = pilots[me as usize].choose(&g, me, legal);
            g.apply(legal[i]);
            n += 1;
        }
        plies += n;
        for p in &pilots {
            evals += p.evals();
            for d in &p.decisions {
                decisions += 1;
                if seen % a.every == 0 {
                    let x: Vec<(usize, f32)> = d.x.iter().enumerate().filter(|(_, v)| **v != 0.0).map(|(i, v)| (i, *v)).collect();
                    let codes: Vec<Vec<i32>> = d.codes.iter().map(|c| code_json(c, version)).collect();
                    writeln!(w, "{}", json!({"moves": version, "x": x, "codes": codes})).unwrap_or_else(|e| fail(&e.to_string()));
                    written += 1;
                }
                seen += 1;
            }
        }
        games += 1;
    }
    let secs = started.elapsed().as_secs_f64();
    println!("az_bench corpus: {games} games, {plies} plies, {decisions} searched decisions ({written} written), {evals} network \
              calls ({:.0} a game), {secs:.1} s (recording on)", evals as f64 / games.max(1) as f64);
}

fn time(a: &Args) {
    let enc = Encoder::try_load(&a.encoder).unwrap_or_else(|e| fail(&e));
    let net = AzNet::load(&a.net, &enc).unwrap_or_else(|e| fail(&e));
    let version = net.moves();
    let file = std::fs::File::open(&a.corpus).unwrap_or_else(|e| fail(&format!("{}: {e}", a.corpus.display())));
    let mut items: Vec<(Vec<f32>, Vec<MoveCode>)> = Vec::new();
    for line in std::io::BufReader::new(file).lines() {
        let line = line.unwrap_or_else(|e| fail(&e.to_string()));
        let d: Value = serde_json::from_str(&line).unwrap_or_else(|e| fail(&e.to_string()));
        if d["moves"].as_u64() != Some(u64::from(version)) {
            fail(&format!("the corpus was made for move features {}, the network reads {version}", d["moves"]));
        }
        let mut x = vec![0f32; enc.dim()];
        for p in d["x"].as_array().unwrap_or_else(|| fail("x")) {
            x[p[0].as_u64().unwrap_or_else(|| fail("x index")) as usize] = p[1].as_f64().unwrap_or_else(|| fail("x value")) as f32;
        }
        let codes = d["codes"]
            .as_array()
            .unwrap_or_else(|| fail("codes"))
            .iter()
            .map(|c| {
                let v: Vec<i64> = c.as_array().unwrap_or_else(|| fail("code")).iter().map(|f| f.as_i64().unwrap_or(0)).collect();
                code_from(&v, version)
            })
            .collect();
        items.push((x, codes));
    }
    if items.is_empty() {
        fail("empty corpus");
    }
    let none: Vec<MoveCode> = Vec::new();
    let (mut s, mut logits) = (Scratch::default(), Vec::new());
    // One pass for the digest (and to warm the caches).
    let mut bytes: Vec<u8> = Vec::new();
    let mut moves = 0usize;
    for (x, codes) in &items {
        let codes = if a.trunk { &none } else { codes };
        let v = net.eval(x, codes, &mut s, &mut logits);
        bytes.extend_from_slice(&v.to_bits().to_le_bytes());
        for l in &logits {
            bytes.extend_from_slice(&l.to_bits().to_le_bytes());
        }
        moves += codes.len();
    }
    let digest = sha256_hex(&bytes);
    let mut passes = Vec::with_capacity(a.reps);
    let mut sink = 0f32;
    for _ in 0..a.reps {
        let t = Instant::now();
        for (x, codes) in &items {
            let codes = if a.trunk { &none } else { codes };
            sink += net.eval(x, codes, &mut s, &mut logits);
            sink += logits.first().copied().unwrap_or(0.0);
        }
        passes.push(t.elapsed().as_secs_f64() * 1e6 / items.len() as f64);
    }
    passes.sort_by(|p, q| p.total_cmp(q));
    let median = passes[passes.len() / 2];
    println!("{}", json!({"net": a.net.display().to_string(), "moves": version, "positions": items.len(),
                         "moves_per_position": moves as f64 / items.len() as f64, "trunk_only": a.trunk, "reps": a.reps,
                         "us_per_call_median": median, "us_per_call_min": passes[0], "digest": digest,
                         "sink": sink.is_finite()}));
}

fn main() {
    let a = parse();
    match a.mode.as_str() {
        "corpus" => corpus(&a),
        "time" => time(&a),
        other => fail(&format!("mode {other}: corpus or time")),
    }
}
