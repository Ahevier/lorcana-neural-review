//! `AzNet::eval` (layers that read only their nonzero inputs, outputs summed a block at a time; Nov 22, 2026) gives
//! exactly what `AzNet::eval_reference` gives (the dense dot products every earlier build ran): the same value and
//! logits, bit for bit. Checked for networks of each move-feature version, with layer widths that fill whole blocks,
//! leave a remainder, or are smaller than a block, on positions from random-play games with their real move codes,
//! on synthetic codes that switch every move feature on (`parity_codes`), and on synthetic inputs with negative zeros,
//! ones and wide magnitudes.

use std::sync::Arc;

use lorcana_engine::*;
use lorcana_planner::az::*;
use lorcana_planner::encode::Encoder;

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

/// Two inks, 60 cards from four copies of each pool card of those inks (as tests/az_moves_v2.rs).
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
fn decisions(db: &Arc<CardDb>, games: u64, seed: u64) -> Vec<Game> {
    let pool = core_pool(db);
    let mut out = Vec::new();
    for k in 0..games {
        let mut rng = Rng::new(seed + k);
        let (a, b) = (random_deck(db, &pool, &mut rng), random_deck(db, &pool, &mut rng));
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

/// A network file of random weights (the az_net.py layout) for move features `version` and widths `h1`, `h2`, `p`.
fn write_net(dir: &std::path::Path, name: &str, enc: &Encoder, version: u8, (h1, h2, p): (usize, usize, usize), seed: u64)
             -> std::path::PathBuf {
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
    let mut header = serde_json::json!({"format": NET_FORMAT, "dim": d, "h1": h1, "h2": h2, "p": p, "card_dim": enc.card_dim(),
        "move_dim": md, "schema_id": enc.schema_id(), "arrays": index, "bin": format!("{name}.bin")});
    if version >= MOVES_V2 {
        header["moves"] = serde_json::json!(version);
    }
    std::fs::write(dir.join(format!("{name}.bin")), blob).unwrap();
    let path = dir.join(format!("{name}.json"));
    std::fs::write(&path, header.to_string()).unwrap();
    path
}

/// Both evaluations of `x` and `codes`, compared bit for bit; the number of logits compared.
fn same(net: &AzNet, x: &[f32], codes: &[MoveCode], what: &str) -> usize {
    let (mut s, mut r) = (Scratch::default(), Scratch::default());
    let (mut l, mut lr) = (Vec::new(), Vec::new());
    // twice with the same scratch, so a reused work space is checked too
    for _ in 0..2 {
        let v = net.eval(x, codes, &mut s, &mut l);
        let vr = net.eval_reference(x, codes, &mut r, &mut lr);
        assert_eq!(v.to_bits(), vr.to_bits(), "{what}: value {v} vs the reference's {vr}");
        assert_eq!(l.len(), codes.len());
        assert_eq!(lr.len(), codes.len());
        for (i, (a, b)) in l.iter().zip(&lr).enumerate() {
            assert_eq!(a.to_bits(), b.to_bits(), "{what}: logit {i} is {a}, the reference's {b}");
        }
    }
    codes.len()
}

#[test]
fn eval_gives_the_reference_s_values_and_logits_bit_for_bit() {
    let enc = Encoder::v4();
    let db = db();
    let games = decisions(&db, 4, 0x5eed_e7a1);
    assert!(games.len() > 300, "{} decisions", games.len());
    let dir = std::env::temp_dir().join(format!("az-eval-exact-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    // Widths: smaller than a block, whole blocks, whole blocks plus a remainder, and the champion's.
    let shapes = [(MOVES_V1, (24, 16, 8)), (MOVES_V2, (64, 128, 64)), (MOVES_V3, (130, 70, 66)), (MOVES_V4, (256, 128, 64)),
                  (MOVES_V5, (96, 48, 40))];
    let synthetic = parity_codes(1024, enc.card_rows());
    let mut x = vec![0f32; enc.dim()];
    let mut codes: Vec<MoveCode> = Vec::new();
    for (k, &(version, shape)) in shapes.iter().enumerate() {
        let path = write_net(&dir, &format!("net{k}"), &enc, version, shape, 0xace0 + k as u64);
        let net = AzNet::load(&path, &enc).expect("the test network loads");
        assert_eq!(net.moves(), version);
        let (mut positions, mut logits) = (0usize, 0usize);
        for (i, g) in games.iter().enumerate() {
            let me = g.to_move();
            let legal = g.legal();
            enc.position(g, me, &mut x);
            move_codes(g, me, &enc, legal.as_slice(), version, &mut codes);
            logits += same(&net, &x, &codes, &format!("version {version} {shape:?}, decision {i}"));
            // the value alone (Search::value_of)
            same(&net, &x, &[], &format!("version {version} {shape:?}, decision {i} without moves"));
            positions += 1;
        }
        // Every move feature switched on, at a few positions.
        for (i, g) in games.iter().step_by(97).enumerate() {
            enc.position(g, g.to_move(), &mut x);
            logits += same(&net, &x, &synthetic, &format!("version {version} {shape:?}, synthetic codes {i}"));
        }
        // Inputs no encoder writes: negative zeros (zero inputs, as before), ones, tiny and huge magnitudes.
        let mut r = Rng::new(0x51de + k as u64);
        for i in 0..64 {
            for v in x.iter_mut() {
                *v = match r.gen_index(12) {
                    0 => -0.0,
                    1 => 1.0,
                    2 => (r.gen_index(1000) as f32 - 500.0) * 1e-6,
                    3 => (r.gen_index(1000) as f32 - 500.0) * 1e3,
                    4 | 5 => (r.gen_index(1000) as f32 - 500.0) / 250.0,
                    _ => 0.0,
                };
            }
            logits += same(&net, &x, &synthetic[..64], &format!("version {version} {shape:?}, synthetic input {i}"));
        }
        assert!(positions == games.len() && logits > 2000, "{positions} positions, {logits} logits");
    }
    std::fs::remove_dir_all(&dir).ok();
}

/// `AzNet::eval_cached` answers exactly as `eval` does: on repeated inputs (from the cache), on inputs that differ
/// in one code field or one input value (not from it), and when one cache is used with another network (whose
/// outputs it must not return).
#[test]
fn eval_cached_gives_eval_s_outputs() {
    let enc = Encoder::v4();
    let db = db();
    let games = decisions(&db, 2, 0x5eed_cace);
    let dir = std::env::temp_dir().join(format!("az-eval-cached-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let a = AzNet::load(&write_net(&dir, "a", &enc, MOVES_V4, (64, 32, 16), 1), &enc).unwrap();
    let b = AzNet::load(&write_net(&dir, "b", &enc, MOVES_V4, (64, 32, 16), 2), &enc).unwrap();
    std::fs::remove_dir_all(&dir).ok();
    let (mut s, mut sc) = (Scratch::default(), Scratch::default());
    let (mut l, mut lc) = (Vec::new(), Vec::new());
    let mut cache = EvalCache::default();
    let mut x = vec![0f32; enc.dim()];
    let mut codes: Vec<MoveCode> = Vec::new();
    let check = |net: &AzNet, x: &[f32], codes: &[MoveCode], cache: &mut EvalCache, s: &mut Scratch, sc: &mut Scratch,
                 l: &mut Vec<f32>, lc: &mut Vec<f32>| {
        let v = net.eval(x, codes, s, l);
        let vc = net.eval_cached(x, codes, sc, cache, lc);
        assert_eq!(v.to_bits(), vc.to_bits());
        assert_eq!(l.iter().map(|f| f.to_bits()).collect::<Vec<_>>(), lc.iter().map(|f| f.to_bits()).collect::<Vec<_>>());
    };
    for (i, g) in games.iter().enumerate() {
        let me = g.to_move();
        let legal = g.legal();
        enc.position(g, me, &mut x);
        move_codes(g, me, &enc, legal.as_slice(), MOVES_V4, &mut codes);
        // new, repeated, without moves, with a code changed, with an input changed, then on the other network
        check(&a, &x, &codes, &mut cache, &mut s, &mut sc, &mut l, &mut lc);
        check(&a, &x, &codes, &mut cache, &mut s, &mut sc, &mut l, &mut lc);
        check(&a, &x, &[], &mut cache, &mut s, &mut sc, &mut l, &mut lc);
        let mut changed = codes.clone();
        changed[i % codes.len()].tflags ^= TF_MINE;
        check(&a, &x, &changed, &mut cache, &mut s, &mut sc, &mut l, &mut lc);
        let k = (i * 37) % x.len();
        x[k] = if x[k] == 0.0 { 0.5 } else { -x[k] };
        check(&a, &x, &codes, &mut cache, &mut s, &mut sc, &mut l, &mut lc);
        check(&b, &x, &codes, &mut cache, &mut s, &mut sc, &mut l, &mut lc);
        check(&a, &x, &codes, &mut cache, &mut s, &mut sc, &mut l, &mut lc);
        if i % 50 == 49 {
            cache.clear();
        }
    }
    assert!(games.len() > 100 && cache.hits >= games.len() as u64, "{} decisions, {} hits of {} calls", games.len(), cache.hits,
            cache.calls);
}
