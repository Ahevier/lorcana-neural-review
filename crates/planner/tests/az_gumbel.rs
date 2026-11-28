//! `AzConfig::gumbel_m` (Nov 23, 2026): the Gumbel AlphaZero root (az.rs `Search::run_gumbel`). Checked: the
//! considered-visit schedule is mctx's; over random-play games on random Core decks every pick is legal, the root's
//! visits add up to the budget less the root's expansion, the recorded improved policy sums to about 60,000, games
//! repeat from their seeds without noise, and self-play noise changes the games.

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
fn the_schedule_is_sequential_halving() {
    let s = considered_visits(16, 64);
    let mut want: Vec<u32> = vec![0; 16];
    for v in [1u32, 2] {
        want.extend(std::iter::repeat(v).take(8));
    }
    for v in [3u32, 4, 5, 6] {
        want.extend(std::iter::repeat(v).take(4));
    }
    for v in 7u32..15 {
        want.extend([v, v]);
    }
    assert_eq!(s, want);
    assert_eq!(considered_visits(1, 5), vec![0, 1, 2, 3, 4]);
    assert_eq!(considered_visits(4, 3), vec![0, 0, 0]);
    let t = considered_visits(5, 63);
    assert_eq!(t.len(), 63);
    assert_eq!(&t[..5], &[0, 0, 0, 0, 0]);
}

#[test]
fn the_gumbel_root_plays_legal_games_and_records_its_policy() {
    let db: Arc<CardDb> = db();
    let pool = core_pool(&db);
    let enc = Encoder::v4();
    let dir = std::env::temp_dir().join(format!("az_gumbel_{}", std::process::id()));
    let net = random_net(&dir, &enc, 7);
    let cfg = AzConfig { sims: 24, gumbel_m: 8, ..AzConfig::default() };
    let mut recorded = 0usize;
    for k in 0..10u64 {
        let mut rng = Rng::new(53_000 + k);
        let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
        let make = |seed: u64| {
            let mut p = AzPilot::new(&net, &enc, cfg, seed);
            p.record = true;
            p
        };
        let (moves, totals) = play(&db, &a, &b, 53_000 + k, &make);
        assert!(!moves.is_empty());
        for &(t, all) in &totals {
            if all {
                assert!((59_900..=60_100).contains(&t), "game {k}: recorded policy sums to {t}");
            }
        }
        recorded += totals.len();
        assert_eq!(play(&db, &a, &b, 53_000 + k, &make).0, moves, "game {k}: not repeatable without noise");
        let noisy = |seed: u64| {
            let mut p = AzPilot::new(&net, &enc, cfg, seed);
            p.noise = true;
            p
        };
        let (n1, _) = play(&db, &a, &b, 53_000 + k, &noisy);
        assert!(!n1.is_empty());
    }
    assert!(recorded > 50, "only {recorded} decisions recorded");
    std::fs::remove_dir_all(&dir).ok();
}

#[test]
fn the_gumbel_root_spends_the_budget_at_the_root() {
    let db: Arc<CardDb> = db();
    let pool = core_pool(&db);
    let enc = Encoder::v4();
    let dir = std::env::temp_dir().join(format!("az_gumbel_budget_{}", std::process::id()));
    let net = random_net(&dir, &enc, 8);
    let cfg = AzConfig { sims: 40, gumbel_m: 16, ..AzConfig::default() };
    let mut search = Search::new(&net, &enc, cfg, 99);
    let (mut checked, mut rrng) = (0usize, Rng::new(4));
    for k in 0..6u64 {
        let mut rng = Rng::new(54_000 + k);
        let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
        let mut g = Game::begin(db.clone(), &a, &b, 54_000 + k, Opening::Keep);
        for _ in 0..120 {
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            let legal = g.legal();
            let legal = legal.as_slice().to_vec();
            if legal.len() > 1 && !legal.iter().all(|m| matches!(m, Move::Mulligan(_))) {
                let res = search.run_gumbel(&g, 40, None);
                let total: u32 = res.visits.iter().map(|(_, n)| *n).sum();
                assert_eq!(total, 39, "game {k}: root visits {total}, expected 40 - 1");
                let p: f32 = res.improved.iter().map(|(_, x)| *x).sum();
                assert!((p - 1.0).abs() < 1e-4, "game {k}: improved policy sums to {p}");
                assert!(res.pick.map_or(false, |m| legal.contains(&m)), "game {k}: pick not legal");
                checked += 1;
            }
            let m = legal[rrng.gen_index(legal.len())];
            g.apply(m);
        }
    }
    assert!(checked > 100, "only {checked} searches checked");
    std::fs::remove_dir_all(&dir).ok();
}
