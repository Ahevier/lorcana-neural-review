//! Move features version 2 (az.rs `MoveCode` v2, `move_codes`, `extras2`, `AzNet` with `"moves": 2`):
//! - version 1 codes are what they always were, and version 2 codes keep every version 1 field;
//! - a Duo Shift's code names its second base, a challenge's code the defender's damage, willpower and exerted state;
//! - a version 1 network and the same network widened to version 2 (the new `Ua` columns zero) give bit-identical
//!   values and logits.

use std::sync::Arc;

use lorcana_engine::*;
use lorcana_planner::az::*;
use lorcana_planner::encode::Encoder;

const CORE_POOL: &str = include_str!("../../../data/core_pool.txt");

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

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

/// Two inks, 60 cards from four copies of each pool card of those inks (as tests/search_hidden.rs).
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

/// Every decision with two or more moves of `games` random-play games on random Core decks.
fn decisions(games: u64, seed: u64) -> Vec<Game> {
    let db = db();
    let pool = core_pool(&db);
    let mut out = Vec::new();
    for k in 0..games {
        let mut rng = Rng::new(seed + k);
        let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
        let mut g = Game::begin(db.clone(), &a, &b, seed + k, Opening::Keep);
        for _ in 0..400 {
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            let legal = g.legal();
            if legal.len > 1 {
                out.push(g.clone());
            }
            let m = legal.as_slice()[rng.gen_index(legal.len)];
            g.apply(m);
        }
    }
    out
}

#[test]
fn version_1_codes_are_unchanged_and_version_2_keeps_them() {
    let enc = Encoder::v4();
    let (mut v1, mut v2) = (Vec::new(), Vec::new());
    let (d1, d2) = (move_dim(enc.card_dim(), MOVES_V1), move_dim(enc.card_dim(), MOVES_V2));
    let (mut f1, mut f2) = (vec![0f32; d1], vec![0f32; d2]);
    let mut choices = 0usize;
    for g in decisions(12, 0x5eed_0002) {
        let me = g.to_move();
        let legal = g.legal();
        let legal = legal.as_slice();
        move_codes(&g, me, &enc, legal, MOVES_V1, &mut v1);
        move_codes(&g, me, &enc, legal, MOVES_V2, &mut v2);
        let ctx = g.choice_context();
        choices += usize::from(ctx != 0);
        for (i, &m) in legal.iter().enumerate() {
            assert_eq!(v1[i], move_code(&g, me, &enc, m), "{m:?}");
            assert_eq!((v1[i].ctx, v1[i].pick, v1[i].about, v1[i].aux, v1[i].tflags), (0, -1, -1, -1, 0), "version 1 leaves v2 empty");
            let c = v2[i];
            assert_eq!((c.kind, c.flag, c.extra, c.src, c.dst), (v1[i].kind, v1[i].flag, v1[i].extra, v1[i].src, v1[i].dst), "{m:?}");
            assert_eq!(c.ctx, ctx);
            assert_eq!(c, move_code_v2(&g, me, &enc, m), "one move at a time: {m:?}");
            move_features(&v1[i], &enc, MOVES_V1, &mut f1);
            move_features(&c, &enc, MOVES_V2, &mut f2);
            assert_eq!(f2[..d1], f1[..], "version 2 appends to version 1's columns: {m:?}");
        }
    }
    assert!(choices > 20, "only {choices} Choose/Decline decisions");
}

/// Player 0 in their main phase with `hand` and `ink`.
fn main_phase(db: &Arc<CardDb>, hand: &[u16], ink: u8) -> Game {
    let filler = card(db, "Tiana - Diligent Waitress");
    let deck = vec![filler; 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [hand, &[]], 0);
    g.test_ink(0, ink);
    g
}

#[test]
fn a_duo_shift_code_names_its_second_base() {
    let db = db();
    let enc = Encoder::v4();
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let minnie = card(&db, "Minnie Mouse - Spinning Skater");
    let mut g = main_phase(&db, &[duo], 7);
    let a = g.test_spawn(0, mickey, false, false).unwrap();
    let b = g.test_spawn(0, minnie, false, false).unwrap();
    assert!(a < b, "Mickey is How::Duo's a, Minnie its b");
    g.test_damage(a, 1);
    let m = g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Play { how: How::Duo { .. }, .. })).expect("Duo Shift");
    let c = move_code_v2(&g, 0, &enc, m);
    let row = |x: u16| enc.card_row(x).map_or(-1, |r| r as i16);
    assert_eq!((c.kind, c.src, c.dst, c.aux), (6, row(duo), row(mickey), row(minnie)));
    assert_eq!((c.damage, c.willpower, c.tflags), (1, db.cards[mickey as usize].willpower as u8, TF_MINE));
    assert_eq!((c.ctx, c.pick, c.about, c.nval, c.zone), (0, -1, -1, 0, 0));
    // Version 1 never saw the second base.
    let v1 = move_code(&g, 0, &enc, m);
    assert_eq!((v1.dst, v1.aux), (row(mickey), -1));
}

#[test]
fn a_challenge_code_has_the_defenders_state() {
    let db = db();
    let enc = Encoder::v4();
    let aurora = card(&db, "Aurora - Regal Princess");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let mut g = main_phase(&db, &[], 0);
    let attacker = g.test_spawn(0, aurora, false, false).unwrap();
    let defender = g.test_spawn(1, olaf, true, false).unwrap();
    g.test_damage(defender, 2);
    let m = Move::Challenge { attacker, defender };
    assert!(g.legal().as_slice().contains(&m));
    let c = move_code_v2(&g, 0, &enc, m);
    assert_eq!((c.kind, c.damage, c.willpower), (11, 2, db.cards[olaf as usize].willpower as u8));
    assert_eq!(c.tflags, TF_EXERTED | TF_THEIRS);
    let e = extras2(&c);
    assert_eq!((e[2], e[3], e[5], e[6], e[7]), (1.0, 1.0, 0.2, 0.3, 0.1));
}

// ---- exact Rust/Python parity on synthetic codes

/// The digests planner/test_az.py `test_synthetic_codes_match_rust_exactly` checks too: sha256 of the little-endian
/// float32 bytes of `move_features(.., MOVES_V2)` for `parity_codes(1024, rows)` (Rust's v4 encoder table), per block
/// of 128 codes, and of their `extras2` rows.
const SYNTHETIC_FEATURES: [&str; 8] = [
    "ac0abef70accd2e4c2aebee808506f6ff50032205f2bc0a1c463f04cb60a2f27",
    "9c845bf843aec3272aa41f16887c82e86c4721fd2d1bbf387d730f45080c5f68",
    "666ce7f1fb1d077d919d7c03883fb80b8fee300f38a1768a85b90b9b1e1aed93",
    "d77890a9cce79cf052f0cd8101231d2dbe513ff5735d0fd3bb5141b4e426caf0",
    "f40e12e7aa8eb504635729e7294aa91eea2ea48a7021386849fbd1108b49e83d",
    "bcfec5fe8900bc754e14fe74896c028871f9f2d0524c3a9166f55171e248a1e6",
    "fac178c3a50a8e4b2592604b8b323cbeaa2e0fdc0f51c13792977b5692eccb53",
    "917e2faecf4f2db3a67a80eb854984a397786e196ca466f0be7d1947b71c727f",
];
const SYNTHETIC_EXTRAS2: &str = "1829216496422460798328157d9ccd7713bbd3eed8a7d7d58e06b317d4eed973";

#[test]
fn synthetic_codes_cover_every_flag_bucket_and_zone_and_match_the_python_digests() {
    let enc = Encoder::v4();
    let codes = parity_codes(1024, enc.card_rows());
    // Coverage: every tflags value, bucket and zone; Choose numbers 0-3+ both parities; non-zero numbers; empty and
    // filled card blocks; damage above and below willpower.
    let all = |f: &dyn Fn(&MoveCode) -> usize, n: usize| (0..n).all(|v| codes.iter().any(|c| f(c) == v));
    assert!(all(&|c| usize::from(c.tflags), 256));
    assert!(all(&|c| usize::from(c.ctx), CTX));
    assert!(all(&|c| usize::from(c.zone), 8));
    assert!(all(&|c| usize::from(c.kind), KINDS));
    assert!(all(&|c| if c.kind == 17 { usize::from(c.nval.min(3)) } else { 9 }, 4));
    assert!(codes.iter().any(|c| c.damage > c.willpower) && codes.iter().any(|c| c.damage < c.willpower && c.damage > 0));
    for r in [|c: &MoveCode| c.src, |c: &MoveCode| c.dst, |c: &MoveCode| c.pick, |c: &MoveCode| c.about, |c: &MoveCode| c.aux] {
        assert!(codes.iter().any(|c| r(c) < 0) && codes.iter().any(|c| r(c) >= 0));
    }
    let md = move_dim(enc.card_dim(), MOVES_V2);
    let mut f = vec![0f32; md];
    let mut blocks = Vec::new();
    let mut e2 = Vec::new();
    for chunk in codes.chunks(128) {
        let mut bytes = Vec::with_capacity(chunk.len() * md * 4);
        for c in chunk {
            move_features(c, &enc, MOVES_V2, &mut f);
            let x = extras2(c);
            assert_eq!(f[md - EXTRAS2..], x[..], "extras2 is the tail of the features");
            bytes.extend(f.iter().flat_map(|v| v.to_le_bytes()));
            e2.extend(x.iter().flat_map(|v| v.to_le_bytes()));
        }
        blocks.push(lorcana_planner::net::sha256_hex(&bytes));
    }
    for (k, (got, want)) in blocks.iter().zip(SYNTHETIC_FEATURES).enumerate() {
        assert_eq!(got, want, "features of codes {}..{}", 128 * k, 128 * (k + 1));
    }
    assert_eq!(lorcana_planner::net::sha256_hex(&e2), SYNTHETIC_EXTRAS2, "extras2");
}

// ---- a widened network

/// A network file (az.rs `NetHeader` and its .bin) with random weights for `enc`, reading move features `moves`.
/// With `widen_of`, every array is that network's and `ua` gets version 2's columns as zeros.
struct Arrays {
    names: Vec<(&'static str, Vec<f32>)>,
}

fn random_net(enc: &Encoder, seed: u64) -> Arrays {
    let (d, h1, h2, p) = (enc.dim(), 24usize, 16usize, 8usize);
    let md = move_dim(enc.card_dim(), MOVES_V1);
    let mut r = Rng::new(seed);
    let mut v = |n: usize, scale: f32| -> Vec<f32> { (0..n).map(|_| ((r.next_u64() >> 11) as f32 / (1u64 << 53) as f32 - 0.5) * scale).collect() };
    Arrays {
        names: vec![
            ("mean", v(d, 0.2)),
            ("std", (0..d).map(|i| 0.5 + (i % 7) as f32 * 0.1).collect()),
            ("w1", v(h1 * d, 0.2)),
            ("b1", v(h1, 0.2)),
            ("w2", v(h2 * h1, 0.4)),
            ("b2", v(h2, 0.2)),
            ("wv", v(h2, 0.5)),
            ("bv", v(1, 0.1)),
            ("ua", v(p * md, 0.6)),
            ("uh", v(p * h2, 0.5)),
            ("bp", v(p, 0.3)),
            ("w2p", v(p, 0.8)),
            ("b2p", v(1, 0.1)),
        ],
    }
}

fn widened(a: &Arrays, enc: &Encoder) -> Arrays {
    let (md1, md2) = (move_dim(enc.card_dim(), MOVES_V1), move_dim(enc.card_dim(), MOVES_V2));
    let names = a
        .names
        .iter()
        .map(|(n, v)| {
            if *n != "ua" {
                return (*n, v.clone());
            }
            let p = v.len() / md1;
            let mut w = vec![0f32; p * md2];
            for k in 0..p {
                w[k * md2..k * md2 + md1].copy_from_slice(&v[k * md1..(k + 1) * md1]);
            }
            (*n, w)
        })
        .collect();
    Arrays { names }
}

fn write_net(dir: &std::path::Path, name: &str, enc: &Encoder, a: &Arrays, moves: u8) -> std::path::PathBuf {
    let mut blob: Vec<u8> = Vec::new();
    let mut arrays = serde_json::Map::new();
    let mut off = 0usize;
    for (n, v) in &a.names {
        arrays.insert(n.to_string(), serde_json::json!([off, v.len()]));
        off += v.len();
        for x in v {
            blob.extend_from_slice(&x.to_le_bytes());
        }
    }
    let get = |n: &str| a.names.iter().find(|(k, _)| *k == n).map(|(_, v)| v.len()).unwrap();
    let (h1, h2, p) = (get("b1"), get("b2"), get("bp"));
    let mut header = serde_json::json!({"format": NET_FORMAT, "dim": enc.dim(), "h1": h1, "h2": h2, "p": p,
        "card_dim": enc.card_dim(), "move_dim": move_dim(enc.card_dim(), moves), "schema_id": enc.schema_id(),
        "arrays": arrays, "bin": format!("{name}.bin")});
    if moves >= MOVES_V2 {
        header["moves"] = serde_json::json!(moves);
    }
    std::fs::write(dir.join(format!("{name}.bin")), blob).unwrap();
    let path = dir.join(format!("{name}.json"));
    std::fs::write(&path, header.to_string()).unwrap();
    path
}

#[test]
fn a_widened_network_gives_bit_identical_values_and_logits() {
    let enc = Encoder::v4();
    let dir = std::env::temp_dir().join(format!("az-moves-v2-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let a = random_net(&enc, 7);
    let n1 = AzNet::load(&write_net(&dir, "v1", &enc, &a, MOVES_V1), &enc).expect("v1 net");
    let n2 = AzNet::load(&write_net(&dir, "v2", &enc, &widened(&a, &enc), MOVES_V2), &enc).expect("v2 net");
    // A version 2 header with a version 1 width is refused.
    assert!(AzNet::load(&write_net(&dir, "bad", &enc, &a, MOVES_V2), &enc).is_err());
    std::fs::remove_dir_all(&dir).ok();
    assert_eq!((n1.moves(), n2.moves()), (MOVES_V1, MOVES_V2));
    let (mut s1, mut s2) = (Scratch::default(), Scratch::default());
    let (mut l1, mut l2) = (Vec::new(), Vec::new());
    let (mut c1, mut c2) = (Vec::new(), Vec::new());
    let mut x = vec![0f32; enc.dim()];
    let mut checked = 0usize;
    let mut with_v2 = 0usize;
    for g in decisions(6, 0x5eed_0003) {
        let me = g.to_move();
        let legal = g.legal();
        enc.position(&g, me, &mut x);
        move_codes(&g, me, &enc, legal.as_slice(), MOVES_V1, &mut c1);
        move_codes(&g, me, &enc, legal.as_slice(), MOVES_V2, &mut c2);
        let v1 = n1.eval(&x, &c1, &mut s1, &mut l1);
        let v2 = n2.eval(&x, &c2, &mut s2, &mut l2);
        assert_eq!(v1.to_bits(), v2.to_bits());
        assert_eq!(l1.len(), l2.len());
        for (p, q) in l1.iter().zip(&l2) {
            assert_eq!(p.to_bits(), q.to_bits(), "logits {l1:?} vs {l2:?}");
        }
        checked += 1;
        with_v2 += c2.iter().filter(|c| c.ctx != 0 || c.aux >= 0 || c.pick >= 0 || c.willpower > 0).count();
    }
    assert!(checked > 200 && with_v2 > 100, "{checked} decisions, {with_v2} moves with version 2 fields");
}
