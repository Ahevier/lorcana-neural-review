//! The Rust trainer (crate::az_train, bin az_train) with move features version 5 (the effect preview): version 5
//! records (80 bytes, az.rs `move_record`) written as bin az_selfplay writes them read back with their previews, the
//! trainer's forward pass computes the search's network (AzNet::eval) on them, and bin az_train initialises a version 5
//! network and trains it on them, and trains a version 4 network on the same records (the control arm: it never reads
//! the preview).
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::Arc;

use lorcana_engine::*;
use lorcana_planner::az::*;
use lorcana_planner::az_train::{self, load_net, Batch, Data};
use lorcana_planner::encode::Encoder;
use lorcana_planner::pycompat::f16_to_f32;

const CORE_POOL: &str = include_str!("../../../data/core_pool.txt");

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

/// A network file of random weights (tests/az_eval_exact.rs's layout and values) for move features `version`.
fn write_net(dir: &Path, name: &str, enc: &Encoder, version: u8, (h1, h2, p): (usize, usize, usize), seed: u64) -> PathBuf {
    let (d, md) = (enc.dim(), move_dim(enc.card_dim(), version));
    let mut r = Rng::new(seed);
    let mut v = |n: usize, scale: f32| -> Vec<f32> {
        (0..n).map(|_| ((r.next_u64() >> 11) as f32 / (1u64 << 53) as f32 - 0.5) * scale).collect()
    };
    let arrays: Vec<(&str, Vec<f32>)> = vec![
        ("mean", v(d, 0.2)),
        ("std", (0..d).map(|i| if i % 11 == 0 { 0.0 } else { 0.5 + (i % 7) as f32 * 0.1 }).collect()),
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
    path
}

/// `games` games of a version 5 pilot (16 simulations, recording), on random Core decks: every recorded decision.
fn recorded_decisions(net: &AzNet, enc: &Encoder, games: u64) -> Vec<(u64, i8, Decision)> {
    let db: Arc<CardDb> = db();
    let pool = core_pool(&db);
    let cfg = AzConfig { sims: 16, ..AzConfig::default() };
    let mut out = Vec::new();
    for k in 0..games {
        let mut rng = Rng::new(54_000 + k);
        let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
        let mut pilots = [0u64, 1].map(|s| {
            let mut p = AzPilot::new(net, enc, cfg, 700 + 2 * k + s);
            p.record = true;
            p
        });
        let mut g = Game::begin(db.clone(), &a, &b, 54_000 + k, Opening::Keep);
        let mut ply = 0u32;
        while g.outcome() == Outcome::Ongoing && ply < 400 {
            let legal = g.legal();
            let legal = legal.as_slice().to_vec();
            let me = g.to_move();
            let p = &mut pilots[me as usize];
            let before = p.decisions.len();
            let i = p.choose(&g, me, &legal);
            if p.decisions.len() > before {
                p.decisions.last_mut().unwrap().ply = ply;
            }
            g.apply(legal[i]);
            ply += 1;
        }
        let winner = match g.outcome() {
            Outcome::Win(w) => Some(w),
            _ => None,
        };
        let [p0, p1] = pilots;
        for d in p0.decisions.into_iter().chain(p1.decisions) {
            let z = match winner {
                Some(w) if w == d.mover => 1,
                Some(_) => -1,
                None => 0,
            };
            out.push((k, z, d));
        }
    }
    out
}

/// The decisions written as bin az_selfplay writes one worker's shard (`dec-00.bin`, `pos-00.bin`, `mov-00.bin`) with
/// a run.json naming the record version.
fn write_records(dir: &Path, decisions: &[(u64, i8, Decision)], version: u8) {
    std::fs::create_dir_all(dir).unwrap();
    std::fs::write(dir.join("run.json"), serde_json::json!({"moves": version}).to_string()).unwrap();
    let mut dec = std::fs::File::create(dir.join("dec-00.bin")).unwrap();
    let mut pos = std::fs::File::create(dir.join("pos-00.bin")).unwrap();
    let mut mov = std::fs::File::create(dir.join("mov-00.bin")).unwrap();
    for (game, z, d) in decisions {
        let nz: Vec<(u16, u16)> = d.x.iter().enumerate().filter(|(_, v)| **v != 0.0).map(|(i, v)| (i as u16, f16_bits(*v))).collect();
        let mut rec = [0u8; 32];
        rec[0..8].copy_from_slice(&game.to_le_bytes());
        rec[8..12].copy_from_slice(&d.ply.to_le_bytes());
        rec[12] = d.mover;
        rec[13] = *z as u8;
        rec[14..16].copy_from_slice(&(d.codes.len() as u16).to_le_bytes());
        rec[16..18].copy_from_slice(&(nz.len() as u16).to_le_bytes());
        rec[18..20].copy_from_slice(&d.legal.to_le_bytes());
        rec[20..24].copy_from_slice(&d.root_value.to_le_bytes());
        let total: u32 = d.visits.iter().map(|&v| u32::from(v)).sum();
        rec[24..28].copy_from_slice(&total.to_le_bytes());
        dec.write_all(&rec).unwrap();
        for (i, h) in nz {
            pos.write_all(&i.to_le_bytes()).unwrap();
            pos.write_all(&h.to_le_bytes()).unwrap();
        }
        for (c, &n) in d.codes.iter().zip(&d.visits) {
            mov.write_all(&move_record(c, n, version)).unwrap();
        }
    }
}

#[test]
fn version_5_records_train_in_rust() {
    let enc = Encoder::v4();
    let dir = std::env::temp_dir().join(format!("az_train_v5_{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let net5 = write_net(&dir, "net5", &enc, MOVES_V5, (24, 16, 12), 0x75);
    let net4 = write_net(&dir, "net4", &enc, MOVES_V4, (24, 16, 12), 0x74);
    let az5 = AzNet::load(&net5, &enc).unwrap();
    let decisions = recorded_decisions(&az5, &enc, 3);
    assert!(decisions.len() > 50, "{} decisions", decisions.len());
    let records = dir.join("records");
    write_records(&records, &decisions, MOVES_V5);

    // read back: version 5, every code with its preview
    let d = Data::load(&[records.clone()], enc.dim(), false).unwrap();
    assert_eq!(d.versions.iter().map(|v| v.1).collect::<Vec<_>>(), [MOVES_V5]);
    let written: Vec<MoveCode> = decisions.iter().flat_map(|(_, _, d)| d.codes.iter().copied()).collect();
    assert_eq!(d.codes, written);
    assert!(written.iter().filter(|c| c.preview != [0; EXTRAS5]).count() * 2 > written.len(), "most moves have a preview");

    // the trainer's forward pass is the search's network on them
    let nf = load_net(&net5).unwrap();
    assert_eq!(nf.moves, MOVES_V5);
    let all: Vec<usize> = (0..d.len()).filter(|&k| d.nmoves[k] > 0).collect();
    let mut bt = Batch::<f32>::default();
    let mut feat = vec![0f32; move_dim(enc.card_dim(), MOVES_V5)];
    for &k in &all {
        let p0 = d.pos_start[k];
        let x: Vec<(u32, f32)> = (p0..p0 + d.nnz[k] as usize).map(|j| (u32::from(d.pos_i[j]), f16_to_f32(d.pos_v[j]))).collect();
        let moves: Vec<Vec<(u32, f32)>> = d.codes[d.mov_start[k]..d.mov_start[k] + usize::from(d.nmoves[k])]
            .iter()
            .map(|c| {
                move_features(c, &enc, MOVES_V5, &mut feat);
                feat.iter().enumerate().filter(|(_, v)| **v != 0.0).map(|(i, v)| (i as u32, *v)).collect()
            })
            .collect();
        let pi = vec![1.0 / moves.len() as f32; moves.len()];
        bt.push(&x, &moves, &pi, 0.0);
    }
    let (values, logits) = az_train::forward(&nf.net, &bt);
    let (mut s, mut lg) = (Scratch::default(), Vec::new());
    let mut at = 0;
    for (b, &k) in all.iter().enumerate() {
        let mut x = vec![0f32; enc.dim()];
        let p0 = d.pos_start[k];
        for j in p0..p0 + d.nnz[k] as usize {
            x[usize::from(d.pos_i[j])] = f16_to_f32(d.pos_v[j]);
        }
        let codes = &d.codes[d.mov_start[k]..d.mov_start[k] + usize::from(d.nmoves[k])];
        let v = az5.eval(&x, codes, &mut s, &mut lg);
        assert!((v - values[b]).abs() < 1e-5, "decision {k}: value {v} against {}", values[b]);
        for (t, l) in lg.iter().enumerate() {
            assert!((l - logits[at + t]).abs() < 1e-4 * l.abs().max(1.0), "decision {k} move {t}: {l} against {}", logits[at + t]);
        }
        at += lg.len();
    }
    assert_eq!(at, logits.len());

    // bin az_train: init a version 5 network; train it, and a version 4 network, on the version 5 records
    let bin = env!("CARGO_BIN_EXE_az_train");
    let encoder = Path::new(env!("CARGO_MANIFEST_DIR")).join("data/encoder-v4.json");
    let s = |p: &Path| p.to_str().unwrap().to_string();
    let run = |args: &[String]| std::process::Command::new(bin).args(args).output().expect("az_train runs");
    let out = run(&["init", "--encoder", &s(&encoder), "--out", &s(&dir.join("init5.json")), "--h1", "6", "--h2", "5", "--p", "4",
                    "--seed", "1", "--moves", "5"].map(String::from));
    assert!(out.status.success(), "{}", String::from_utf8_lossy(&out.stderr));
    assert_eq!(AzNet::load(&dir.join("init5.json"), &enc).unwrap().moves(), MOVES_V5);
    for (init, want) in [(&net5, MOVES_V5), (&net4, MOVES_V4)] {
        let out_net = dir.join(format!("trained{want}.json"));
        let out = run(&["train", "--data", &s(&records), "--init", &s(init), "--encoder", &s(&encoder), "--out", &s(&out_net), "--steps", "3",
                        "--batch", "8", "--seed", "2"].map(String::from));
        assert!(out.status.success(), "version {want}: {}", String::from_utf8_lossy(&out.stderr));
        let trained = AzNet::load(&out_net, &enc).unwrap();
        assert_eq!(trained.moves(), want);
        let h = load_net(&out_net).unwrap().header;
        assert_eq!(h["training"]["moves"], u64::from(want));
        assert_eq!(h["training"]["records"][crate_key(&records)], u64::from(MOVES_V5));
    }
    std::fs::remove_dir_all(&dir).ok();
}

/// The key a training record's `records` gives a folder (Python's str(Path)).
fn crate_key(p: &Path) -> String {
    lorcana_planner::pycompat::py_path_str(&p.to_string_lossy())
}
