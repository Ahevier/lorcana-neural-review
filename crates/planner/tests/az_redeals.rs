//! `AzPilot::redeals` (Nov 23, 2026): with K > 1 re-deals per decision, each re-deal is searched by its own tree with
//! `sims` / K simulations and the root visits are summed. Checked over random-play games on random Core decks: every
//! recorded decision's visits land on the real moves and add up to the budget less one root expansion per tree,
//! picks are legal, the pilot is
//! repeatable from its seed, and `Redeal::Oracle` (the diagnostic that searches the real game) plays whole games.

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

/// Two inks, 60 cards from four copies of each pool card of those inks (as tests/az_redeal_known.rs).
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

/// A random version 4 network (tests/az_eval_exact.rs's layout), written to `dir` and loaded.
fn random_net(dir: &std::path::Path, enc: &Encoder, seed: u64) -> AzNet {
    let (d, md, (h1, h2, p)) = (enc.dim(), move_dim(enc.card_dim(), MOVES_V4), (32usize, 16usize, 8usize));
    let mut r = Rng::new(seed);
    let mut v = |n: usize, scale: f32| -> Vec<f32> {
        (0..n).map(|_| ((r.next_u64() >> 11) as f32 / (1u64 << 53) as f32 - 0.5) * scale).collect()
    };
    let arrays: Vec<(&str, Vec<f32>)> = vec![
        ("mean", vec![0.0; d]),
        ("std", vec![1.0; d]),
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
        "move_dim": md, "schema_id": enc.schema_id(), "arrays": index, "bin": "net.bin", "moves": MOVES_V4});
    std::fs::create_dir_all(dir).unwrap();
    std::fs::write(dir.join("net.bin"), blob).unwrap();
    let path = dir.join("net.json");
    std::fs::write(&path, header.to_string()).unwrap();
    AzNet::load(&path, enc).unwrap()
}

/// One game between two pilots built by `make`; the moves played and, per recorded decision, its visit total and
/// whether every legal move was recorded (`MAX_RECORDED_MOVES` keeps only the most visited).
fn play<'n, F>(db: &Arc<CardDb>, a: &[u16], b: &[u16], seed: u64, make: &F) -> (Vec<Move>, Vec<(u32, bool)>)
where
    F: Fn(u64) -> AzPilot<'n>,
{
    let mut pilots = [make(2 * seed), make(2 * seed + 1)];
    let mut g = Game::begin(db.clone(), a, b, seed, Opening::Keep);
    let (mut moves, mut totals) = (Vec::new(), Vec::new());
    for _ in 0..300 {
        if g.outcome() != Outcome::Ongoing {
            break;
        }
        let legal = g.legal();
        let legal = legal.as_slice().to_vec();
        let me = g.to_move();
        let before = pilots[me as usize].decisions.len();
        let pick = pilots[me as usize].choose(&g, me, &legal);
        assert!(pick < legal.len(), "game {seed}: pick {pick} of {} moves", legal.len());
        if let Some(d) = pilots[me as usize].decisions.get(before) {
            totals.push((d.visits.iter().map(|&n| u32::from(n)).sum(), d.visits.len() == usize::from(d.legal)));
        }
        moves.push(legal[pick]);
        g.apply(legal[pick]);
    }
    (moves, totals)
}

#[test]
fn several_redeals_spend_the_whole_budget_on_the_real_moves() {
    let db: Arc<CardDb> = db();
    let pool = core_pool(&db);
    let enc = Encoder::v4();
    let dir = std::env::temp_dir().join(format!("az_redeals_{}", std::process::id()));
    let net = random_net(&dir, &enc, 5);
    let cfg = AzConfig { sims: 30, ..AzConfig::default() };
    let (mut recorded, mut games) = (0usize, 0usize);
    for k in 0..12u64 {
        let mut rng = Rng::new(51_000 + k);
        let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
        // 30 simulations over 4 re-deals: 8, 8, 7, 7, each tree spending its first on expanding its root, so 26 visits
        let make = |seed: u64| {
            let mut p = AzPilot::new(&net, &enc, cfg, seed);
            p.record = true;
            p.redeals = 4;
            p
        };
        let (moves, totals) = play(&db, &a, &b, 51_000 + k, &make);
        assert!(!moves.is_empty());
        for &(t, all) in &totals {
            if all {
                assert_eq!(t, 26, "game {k}: a recorded decision's visits add up to {t}, not 30 - 4 = 26");
            } else {
                assert!(t <= 26, "game {k}: {t} visits recorded, more than 26");
            }
        }
        recorded += totals.len();
        // repeatable from the seed
        let (again, _) = play(&db, &a, &b, 51_000 + k, &make);
        assert_eq!(moves, again, "game {k}: the same seeds played a different game");
        games += 1;
    }
    assert!(recorded > 100, "only {recorded} decisions recorded in {games} games");
    std::fs::remove_dir_all(&dir).ok();
}

#[test]
fn the_oracle_plays_whole_games_and_one_redeal_is_unchanged_by_the_new_field() {
    let db: Arc<CardDb> = db();
    let pool = core_pool(&db);
    let enc = Encoder::v4();
    let dir = std::env::temp_dir().join(format!("az_redeals_oracle_{}", std::process::id()));
    let net = random_net(&dir, &enc, 6);
    let cfg = AzConfig { sims: 16, ..AzConfig::default() };
    for k in 0..6u64 {
        let mut rng = Rng::new(52_000 + k);
        let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
        let oracle = |seed: u64| {
            let mut p = AzPilot::new(&net, &enc, cfg, seed);
            p.redeal = Redeal::Oracle;
            p
        };
        let (moves, _) = play(&db, &a, &b, 52_000 + k, &oracle);
        assert!(!moves.is_empty());
        // `redeals` 1 set explicitly is the default pilot
        let one = |seed: u64| {
            let mut p = AzPilot::new(&net, &enc, cfg, seed);
            p.redeals = 1;
            p
        };
        let default = |seed: u64| AzPilot::new(&net, &enc, cfg, seed);
        assert_eq!(play(&db, &a, &b, 52_000 + k, &one).0, play(&db, &a, &b, 52_000 + k, &default).0, "game {k}");
    }
    assert_eq!(Redeal::parse("oracle"), Ok(Redeal::Oracle));
    assert_eq!(Redeal::Oracle.name(), "oracle");
    std::fs::remove_dir_all(&dir).ok();
}
