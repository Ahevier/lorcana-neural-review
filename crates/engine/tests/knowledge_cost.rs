//! Unit knowledge_v1 (docs/KNOWLEDGE.md), test 7: what tracking costs. Ignored by default; run it in
//! release mode, where the numbers mean something:
//!
//!   cargo test --release --offline --test knowledge_cost -- --ignored --nocapture
//!
//! The same random Core games (moves recorded once) are replayed with tracking on and off, timing
//! `apply` alone; tracking changes no move, so the replays must end in the same positions. Then
//! `redeal_known` is timed at positions sampled from those games, beside a plain clone and
//! `determinize` (view.rs) for scale.

mod knowledge_common;

use knowledge_common::*;
use lorcana_engine::*;
use std::time::{Duration, Instant};

struct Recorded {
    decks: [Vec<u16>; 2],
    seed: u64,
    opening: Opening,
    moves: Vec<Move>,
}

fn record(n: usize) -> Vec<Recorded> {
    let db = db();
    let pool = core_ids(&db);
    (0..n as u64)
        .map(|i| {
            let mut rng = Rng::new(0xc0_57 + i);
            let decks = [random_deck(&pool, &mut rng), random_deck(&pool, &mut rng)];
            let opening = if i % 2 == 0 { Opening::Mulligan } else { Opening::Keep };
            let seed = 90_000 + i;
            let mut g = Game::begin(db.clone(), &decks[0], &decks[1], seed, opening);
            let mut moves = Vec::new();
            while g.outcome() == Outcome::Ongoing && moves.len() < 3000 {
                let Some(m) = random_move(&g, &mut rng) else { break };
                g.apply(m);
                moves.push(m);
            }
            Recorded { decks, seed, opening, moves }
        })
        .collect()
}

/// Replay every game, timing `apply` only. Returns the time and each game's final fingerprint.
fn replay(games: &[Recorded], on: bool) -> (Duration, Vec<u64>) {
    let db = db();
    let mut total = Duration::ZERO;
    let mut prints = Vec::with_capacity(games.len());
    for r in games {
        let mut g = Game::begin(db.clone(), &r.decks[0], &r.decks[1], r.seed, r.opening);
        if !on {
            g.set_know_tracking(false);
        }
        let start = Instant::now();
        for &m in &r.moves {
            g.apply(m);
        }
        total += start.elapsed();
        prints.push(g.fingerprint());
    }
    (total, prints)
}

#[test]
#[ignore]
fn tracking_cost() {
    let games = record(std::env::var("KNOW_GAMES").ok().and_then(|v| v.parse().ok()).unwrap_or(2000));
    let applies: usize = games.iter().map(|r| r.moves.len()).sum();
    // Warm up, then alternate on and off five times and keep the fastest of each.
    replay(&games, true);
    let mut best = [Duration::MAX; 2];
    let mut prints: [Vec<u64>; 2] = [Vec::new(), Vec::new()];
    for _ in 0..5 {
        for (k, on) in [(0, false), (1, true)] {
            let (t, p) = replay(&games, on);
            best[k] = best[k].min(t);
            prints[k] = p;
        }
    }
    assert_eq!(prints[0], prints[1], "tracking changed a game");
    let per = |d: Duration| d.as_nanos() as f64 / applies as f64;
    println!(
        "apply over {} games, {applies} moves: off {:.1} ns/move ({:.3} s), on {:.1} ns/move ({:.3} s), overhead {:+.1}%",
        games.len(),
        per(best[0]),
        best[0].as_secs_f64(),
        per(best[1]),
        best[1].as_secs_f64(),
        (best[1].as_secs_f64() / best[0].as_secs_f64() - 1.0) * 100.0
    );

    // Re-deal timing at sampled positions (every 25th move of every game, both viewers).
    let db = db();
    let mut positions: Vec<Game> = Vec::new();
    for r in &games {
        let mut g = Game::begin(db.clone(), &r.decks[0], &r.decks[1], r.seed, r.opening);
        for (k, &m) in r.moves.iter().enumerate() {
            g.apply(m);
            if k % 25 == 24 {
                positions.push(g.clone());
            }
        }
    }
    let mut rng = Rng::new(5);
    let mut time = |f: &mut dyn FnMut(&Game, u8, &mut Rng) -> Game| -> f64 {
        let start = Instant::now();
        let mut sink = 0u64;
        for g in &positions {
            for v in 0..2u8 {
                let d = f(g, v, &mut rng);
                sink = sink.wrapping_add(d.turn() as u64);
            }
        }
        assert!(sink > 0);
        start.elapsed().as_nanos() as f64 / (positions.len() * 2) as f64 / 1000.0
    };
    let clone = time(&mut |g, _, _| g.clone());
    let det = time(&mut |g, v, rng| g.determinize(v, rng));
    let redeal = time(&mut |g, v, rng| g.redeal_known(v, rng));
    println!(
        "per copy over {} positions x 2 viewers: clone {clone:.2} us, determinize {det:.2} us, redeal_known {redeal:.2} us",
        positions.len()
    );
}
