//! `az::Redeal::Known`: a version 2 network re-deals with `Game::redeal_known` and records the searched copy. That is
//! only right if the copy shows the mover exactly what the real game shows them: the same legal moves (so every real
//! move can be visited) and the same move codes (so the recorded codes are the ones the search used, and the ones the
//! real game would give). Checked over random-play games on random Core decks, at every decision with two or more
//! moves, including the looks and reveals where the legacy re-deal shows re-dealt cards (the moves_v2 review's
//! finding).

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

#[test]
fn the_known_redeal_shows_the_mover_the_real_moves_and_codes() {
    let db: Arc<CardDb> = db();
    let pool = core_pool(&db);
    let enc = Encoder::v4();
    let (mut decisions, mut choices, mut looks) = (0usize, 0usize, 0usize);
    for k in 0..300u64 {
        let mut rng = Rng::new(9_100 + k);
        let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
        let opening = if k % 2 == 0 { Opening::Keep } else { Opening::Mulligan };
        let mut g = Game::begin(db.clone(), &a, &b, 9_100 + k, opening);
        assert!(g.know_tracking(), "a game records knowledge");
        let mut rrng = Rng::new(77 + k);
        for _ in 0..400 {
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            let legal = g.legal();
            let legal = legal.as_slice();
            if legal.len() > 1 {
                decisions += 1;
                let me = g.to_move();
                let root = g.redeal_known(me, &mut rrng);
                assert_eq!(root.know_errors(), 0, "game {k}: the re-deal found stale knowledge");
                assert!(!root.know_tracking(), "a re-dealt copy doesn't track");
                assert_eq!(root.to_move(), me);
                if root.legal().as_slice() != legal {
                    let deck = |x: &Game, p: usize| -> Vec<String> {
                        x.summary()["players"][p]["deck"].as_array().unwrap().iter().rev().take(8).map(|v| v.as_str().unwrap().to_string()).collect()
                    };
                    eprintln!("ctx {} me {} pending {:?}", g.choice_context(), me, g.summary()["pending"]);
                    for p in 0..2usize {
                        eprintln!("real deck {p} top8 {:?}", deck(&g, p));
                        eprintln!("copy deck {p} top8 {:?}", deck(&root, p));
                        let facts: Vec<Option<u16>> = (0..8u8).map(|i| g.know_deck_fact(me, p as u8, i)).collect();
                        eprintln!("me facts on deck {p}: {facts:?}");
                    }
                    for m in legal { eprintln!("real {m:?} -> {:?}", g.choice_target(me, *m)); }
                    for m in root.legal().as_slice() { eprintln!("copy {m:?} -> {:?}", root.choice_target(me, *m)); }
                }
                assert_eq!(root.legal().as_slice(), legal, "game {k}: the copy offers other moves");
                for version in [MOVES_V1, MOVES_V2] {
                    let (mut real, mut seen) = (Vec::new(), Vec::new());
                    move_codes(&g, me, &enc, legal, version, &mut real);
                    move_codes(&root, me, &enc, legal, version, &mut seen);
                    assert_eq!(real, seen, "game {k}: move codes version {version} differ in the copy");
                }
                let ctx = g.choice_context();
                if ctx != 0 {
                    choices += 1;
                }
                // deck_take, deck_order, ink_pick: the looks the legacy re-deal shows re-dealt cards at
                if (23..=25).contains(&ctx) {
                    looks += 1;
                }
            }
            g.apply(legal[rng.gen_index(legal.len())]);
        }
        assert_eq!(g.know_audit(), 0, "game {k}: knowledge went stale");
    }
    assert!(decisions > 10_000 && choices > 500 && looks > 20, "coverage: {decisions} decisions, {choices} choices, {looks} looks");
}
