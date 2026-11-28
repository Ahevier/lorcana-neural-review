//! Parity probe for az.rs: plays games with uniformly random moves and, at decisions with two or more moves, writes
//! what the network sees and says, so planner/az_net.py can be checked against the Rust network.
//!
//! ```text
//! az_probe --tasks TASKS.jsonl --encoder ENC.json --out PROBE.jsonl [--net NET.json | --moves V] [--games G]
//!          [--every K] [--features] [--choices]
//! ```
//!
//! One JSON line per probed decision: `game`, `ply`, `mover`, `moves` (the move-feature version), `x` (the
//! position's nonzero values as [index, value] pairs, f32), `codes` (az::MoveCode per legal move, in Game::legal
//! order: [kind, flag, extra, src, dst] for version 1, then for version 2 also [ctx, pick, about, aux, damage,
//! willpower, tflags, nval, zone], for version 3 [fight, to_def, to_atk], for version 4 the actor's and the target's
//! PermCode fields and [exposed, exposed_free], for version 5 the 22 preview fields: planner/az_net.py CODE_FIELDS and
//! PREVIEW_FIELDS), and with `--net` `value` (az::AzNet::eval's value) and `logits` (one per code). Version 5's
//! previews are made on the game played here (random moves, every card real): a parity probe, not a player.
//! With `--features`, `features`: each code's full feature vector (az::move_features) as its nonzero [index, value]
//! pairs, and `features_sha256`: the sha256 of each vector's little-endian f32 bytes, for exact parity checks.
//!
//! The version is the network's (`--net`), else `--moves` (default 1). Every `--every`-th decision with two or more
//! moves is written; with `--choices`, only decisions answered with Move::Choose / Move::Decline count.
use std::io::Write;
use std::path::PathBuf;

use lorcana_engine::{db, Outcome, Rng};
use lorcana_planner::az::{move_codes, move_dim, move_features, AzNet, MoveCode, PermCode, Scratch, MOVES_V1, MOVES_V2, MOVES_V3, MOVES_V4,
                          MOVES_V5};
use lorcana_planner::encode::Encoder;
use lorcana_planner::net::sha256_hex;
use lorcana_planner::tasks::read_tasks;
use serde_json::json;

fn fail(msg: &str) -> ! {
    eprintln!("az_probe: {msg}");
    std::process::exit(2)
}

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
        // planner/az_net.py CODE_FIELDS: the actor's PermCode fields, the target's, exposed, exposed_free.
        let perm = |p: &PermCode| {
            [i32::from(p.flags), i32::from(p.strength), i32::from(p.willpower), i32::from(p.damage), i32::from(p.lore),
             i32::from(p.under), i32::from(p.kw), i32::from(p.challenger), i32::from(p.resist), i32::from(p.singer),
             i32::from(p.status)]
        };
        v.extend(perm(&c.actor));
        v.extend(perm(&c.target));
        v.extend([i32::from(c.exposed), i32::from(c.exposed_free)]);
    }
    if version >= MOVES_V5 {
        // planner/az_net.py PREVIEW_FIELDS: the effect preview, lorcana_engine::PREVIEW_NAMES order.
        v.extend(c.preview.iter().map(|&x| i32::from(x)));
    }
    v
}

fn main() {
    let (mut tasks, mut net_path, mut enc, mut out) = (PathBuf::new(), None::<PathBuf>, PathBuf::new(), PathBuf::new());
    let (mut games, mut every, mut version) = (2usize, 1usize, None::<u8>);
    let (mut features, mut choices) = (false, false);
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        let mut val = || args.next().unwrap_or_else(|| fail(&format!("{a} needs a value")));
        match a.as_str() {
            "--tasks" => tasks = PathBuf::from(val()),
            "--net" => net_path = Some(PathBuf::from(val())),
            "--encoder" => enc = PathBuf::from(val()),
            "--out" => out = PathBuf::from(val()),
            "--games" => games = val().parse().unwrap_or_else(|_| fail("--games: not a number")),
            "--every" => every = val().parse().unwrap_or_else(|_| fail("--every: not a number")),
            "--moves" => version = Some(val().parse().unwrap_or_else(|_| fail("--moves: not a number"))),
            "--features" => features = true,
            "--choices" => choices = true,
            other => fail(&format!("unknown argument {other}")),
        }
    }
    let enc = Encoder::try_load(&enc).unwrap_or_else(|e| fail(&e));
    let net = net_path.as_ref().map(|p| AzNet::load(p, &enc).unwrap_or_else(|e| fail(&e)));
    let version = match (&net, version) {
        (Some(n), Some(v)) if v != n.moves() => fail(&format!("--moves {v}, but the network reads version {}", n.moves())),
        (Some(n), _) => n.moves(),
        (None, v) => v.unwrap_or(MOVES_V1),
    };
    if !(MOVES_V1..=MOVES_V5).contains(&version) {
        fail(&format!("--moves {version}: 1 to 5"));
    }
    let every = every.max(1);
    let db = db();
    let tasks = read_tasks(&tasks, &db).unwrap_or_else(|e| fail(&e));
    let mut w = std::io::BufWriter::new(std::fs::File::create(&out).unwrap_or_else(|e| fail(&e.to_string())));
    let (mut x, mut s, mut logits) = (vec![0f32; enc.dim()], Scratch::default(), Vec::new());
    let mut feats = vec![0f32; move_dim(enc.card_dim(), version)];
    let mut codes: Vec<MoveCode> = Vec::new();
    let mut written = 0usize;
    let mut seen = 0usize;
    for t in tasks.iter().take(games) {
        let mut g = t.setup.deal(db.clone(), &t.decks, t.seed);
        let mut rng = Rng::new(t.seed ^ 0x5eed);
        let mut ply = 0usize;
        while g.outcome() == Outcome::Ongoing && ply < 3000 {
            let legal = g.legal();
            let legal = legal.as_slice();
            let me = g.to_move();
            if legal.len() > 1 && (!choices || g.choice_context() != 0) {
                if seen % every == 0 {
                    x.fill(f32::NAN);
                    enc.position(&g, me, &mut x);
                    if x.iter().any(|v| v.is_nan()) {
                        fail("Encoder::position left values unwritten");
                    }
                    move_codes(&g, me, &enc, legal, version, &mut codes);
                    let nz: Vec<(usize, f32)> = x.iter().enumerate().filter(|(_, v)| **v != 0.0).map(|(i, v)| (i, *v)).collect();
                    let mut line = json!({"game": t.game, "ply": ply, "mover": me, "moves": version, "x": nz,
                                          "codes": codes.iter().map(|c| code_json(c, version)).collect::<Vec<_>>()});
                    if let Some(net) = &net {
                        let v = net.eval(&x, &codes, &mut s, &mut logits);
                        line["value"] = json!(v);
                        line["logits"] = json!(logits);
                    }
                    if features {
                        let mut sparse = Vec::with_capacity(codes.len());
                        let mut hashes = Vec::with_capacity(codes.len());
                        for c in &codes {
                            move_features(c, &enc, version, &mut feats);
                            sparse.push(feats.iter().enumerate().filter(|(_, v)| **v != 0.0).map(|(i, v)| json!([i, v])).collect::<Vec<_>>());
                            let bytes: Vec<u8> = feats.iter().flat_map(|v| v.to_le_bytes()).collect();
                            hashes.push(sha256_hex(&bytes));
                        }
                        line["features"] = json!(sparse);
                        line["features_sha256"] = json!(hashes);
                    }
                    writeln!(w, "{line}").unwrap_or_else(|e| fail(&e.to_string()));
                    written += 1;
                }
                seen += 1;
            }
            let k = rng.gen_index(legal.len());
            g.apply(legal[k]);
            ply += 1;
        }
    }
    println!("az_probe: {written} decisions (move features version {version}) written to {}", out.display());
}
