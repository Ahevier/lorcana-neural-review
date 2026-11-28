//! The V4 scorer end to end (encoder + network), once the real encoder is in this crate.
//!
//! Ignored by default: on branch planner-v4-net crate::encode is a placeholder. After the
//! merge, run
//!   PLANNER_ENCODER=<the encoder's data file> cargo test --offline -p lorcana-planner \
//!       --profile planner --test net_scorer -- --ignored --nocapture
//! It plays random-move games and checks that a finished game scores +WIN_VALUE for the
//! winner and -WIN_VALUE for the loser, that every other position scores exactly
//! `Net::logit` of the encoder's features (finite), and times `value()` (encode + network).

use std::path::Path;
use std::time::Instant;

use lorcana_engine::{db, CardDb, Game, Opening, Outcome, Rng};
use lorcana_planner::scorer::V4;
use lorcana_planner::{Scorer, WIN_VALUE};

fn deck(db: &CardDb, salt: usize) -> Vec<u16> {
    let pool: Vec<u16> = include_str!("../../../data/core_pool.txt")
        .lines()
        .filter_map(|n| db.get(n.trim()))
        .filter(|&c| db.cards[c as usize].implemented)
        .collect();
    (0..15).flat_map(|k| std::iter::repeat(pool[(salt * 131 + k * 977) % pool.len()]).take(4)).collect()
}

#[test]
#[ignore = "needs the real encoder: PLANNER_ENCODER=<file>"]
fn v4_scores_finished_games_and_positions() {
    let encoder = std::env::var("PLANNER_ENCODER").expect("set PLANNER_ENCODER to the encoder's data file");
    let net = Path::new(env!("CARGO_MANIFEST_DIR")).join("data/v4-net");
    let v4 = V4::load(&encoder, &net);
    let dim = v4.net().inputs();
    let db = db();
    let (mut scored, mut finished, mut took) = (0usize, 0usize, 0u128);
    let mut x = vec![0.0f32; dim];
    for i in 0..8u64 {
        let mut g = Game::begin(db.clone(), &deck(&db, i as usize), &deck(&db, i as usize + 5), 4242 + i, Opening::Keep);
        let mut rng = Rng::new(31 + i);
        while g.outcome() == Outcome::Ongoing && scored < 1_000_000 {
            for me in 0..2u8 {
                let t = Instant::now();
                let v = v4.value(&g, me);
                took += t.elapsed().as_nanos();
                v4.features(&g, me, &mut x);
                assert_eq!(v.to_bits(), v4.net().logit(&x).to_bits());
                assert!(v.is_finite() && v.abs() < WIN_VALUE);
                scored += 1;
            }
            let legal = g.legal();
            g.apply(legal.as_slice()[rng.gen_index(legal.len)]);
        }
        if let Outcome::Win(w) = g.outcome() {
            assert_eq!(v4.value(&g, w), WIN_VALUE);
            assert_eq!(v4.value(&g, 1 - w), -WIN_VALUE);
            finished += 1;
        }
    }
    assert!(finished > 0);
    println!("{scored} positions scored, {:.0} ns per value() (encode + network); {finished} games finished", took as f64 / scored as f64);
}
