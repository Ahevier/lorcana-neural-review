//! `Encoder::position` runs at every search node, so it must not allocate. This test binary counts
//! every allocation (its own global allocator) while encoding positions from random games: before,
//! after and inside choices, with every kind of card the lab catalog runs. It holds one test that
//! runs by default, so that nothing else allocates while it counts.
//!
//! The encoder's own code allocates nothing. The engine's rule functions it reads can: `lab_count`
//! (crates/engine/src/lab_exec.rs) builds `vec![...]` of the seats to count on every count quantity,
//! which a static with "for each …" or "if you have N or more …" evaluates whenever its card's stats
//! or keywords are read (by the engine's own move generation as well). Changing that is an engine
//! change outside the planner's files, so the default test checks that `position` allocates exactly
//! what those engine reads allocate; the ignored one requires zero.

use std::alloc::{GlobalAlloc, Layout, System};
use std::sync::atomic::{AtomicUsize, Ordering};

use lorcana_engine::*;
use lorcana_planner::encode::Encoder;

struct Counting;

static ALLOCATIONS: AtomicUsize = AtomicUsize::new(0);

unsafe impl GlobalAlloc for Counting {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        ALLOCATIONS.fetch_add(1, Ordering::Relaxed);
        System.alloc(layout)
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        System.dealloc(ptr, layout)
    }

    unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 {
        ALLOCATIONS.fetch_add(1, Ordering::Relaxed);
        System.alloc_zeroed(layout)
    }

    unsafe fn realloc(&self, ptr: *mut u8, layout: Layout, new_size: usize) -> *mut u8 {
        ALLOCATIONS.fetch_add(1, Ordering::Relaxed);
        System.realloc(ptr, layout, new_size)
    }
}

#[global_allocator]
static GLOBAL: Counting = Counting;

fn count(f: impl FnOnce()) -> usize {
    let before = ALLOCATIONS.load(Ordering::Relaxed);
    f();
    ALLOCATIONS.load(Ordering::Relaxed) - before
}

/// Positions from random games of random 60-card piles of the catalog's cards (the engine doesn't
/// check deck rules here), every position after every move.
fn positions() -> Vec<Game> {
    let db = db();
    let lab: Vec<u16> = (0..db.cards.len() as u16).filter(|&i| db.cards[i as usize].lab_ix != u16::MAX).collect();
    let mut out: Vec<Game> = Vec::new();
    let mut rng = Rng::new(20261118);
    for game in 0..24u64 {
        let deck = |rng: &mut Rng| (0..60).map(|_| lab[rng.gen_index(lab.len())]).collect::<Vec<u16>>();
        let (a, b) = (deck(&mut rng), deck(&mut rng));
        let mut g = Game::begin(db.clone(), &a, &b, 1000 + game, Opening::Keep);
        for _ in 0..400 {
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            let moves = g.legal();
            if moves.as_slice().is_empty() {
                break;
            }
            let m = moves.as_slice()[rng.gen_index(moves.as_slice().len())];
            g.apply(m);
            out.push(g.clone());
        }
    }
    assert!(out.len() > 2000, "{} positions", out.len());
    out
}

/// The engine reads `position` makes that can allocate: each character's stats and keywords, and
/// each location's ◊ (card types as our catalog gives them: the card vector's type entries).
fn engine_reads(enc: &Encoder, g: &Game) {
    for seat in 0..2u8 {
        let mut slots = [0u8; MAX_SLOTS];
        let n = g.encode_board(seat, &mut slots);
        for &s in &slots[..n] {
            let v = enc.card_entry(g.encode_perm(s).0).map(|e| e.3).unwrap_or(&[]);
            if v.get(6) == Some(&1.0) {
                std::hint::black_box(g.encode_character(s));
            } else if v.get(9) == Some(&1.0) {
                std::hint::black_box(g.encode_lore(s));
            }
        }
    }
}

#[test]
fn position_allocates_only_what_the_engine_s_rule_reads_allocate() {
    let enc = Encoder::v4();
    let games = positions();
    let mut out = vec![0f32; enc.dim()];
    // Warm up anything lazily initialised (thread-locals of the engine, the card database).
    enc.position(&games[0], 0, &mut out);
    engine_reads(&enc, &games[0]);
    let (mut encoder, mut engine) = (0usize, 0usize);
    for g in &games {
        encoder += count(|| {
            enc.position(g, 0, &mut out);
            enc.position(g, 1, &mut out);
        });
        // `position` reads each side's board once per seat.
        engine += count(|| {
            engine_reads(&enc, g);
            engine_reads(&enc, g);
        });
    }
    println!("{} positions: {encoder} allocations in position, {engine} in the engine reads it makes", games.len() * 2);
    assert_eq!(encoder, engine, "position allocates beyond the engine's own rule reads");
}

#[test]
#[ignore = "lab_count (crates/engine/src/lab_exec.rs) still allocates a vec! of seats per count quantity"]
fn position_allocates_nothing() {
    let enc = Encoder::v4();
    let games = positions();
    let mut out = vec![0f32; enc.dim()];
    enc.position(&games[0], 0, &mut out);
    let n = count(|| {
        for g in &games {
            enc.position(g, 0, &mut out);
            enc.position(g, 1, &mut out);
        }
    });
    assert_eq!(n, 0, "allocations while encoding {} positions", games.len() * 2);
}
