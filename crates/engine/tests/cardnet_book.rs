//! CardNet's bookkeeping (game/planner_cardnet.rs `CardnetBook`, approved by Alex, Nov 23, 2026): the previous turn's
//! history counts, the mulligans, and the order of the resolving ability's picks with the decision each answered. No
//! rule reads it: games play identically with it and with it cleared after every move (same legal moves, summaries,
//! fingerprints, results, hidden cards and RNG), and it holds what it says. The knowledge record (knowledge.rs) is no
//! rule either: games play identically with it on and off, facedown-card facts included.

mod knowledge_common;

use knowledge_common::*;
use lorcana_engine::*;

/// Random Core games, both opening kinds, played twice with the same moves: one as it is, one with the bookkeeping
/// cleared after every move. At every step the two offer the same moves and have the same summary, fingerprint and
/// result.
#[test]
fn games_play_identically_without_the_bookkeeping() {
    let db = db();
    let pool = core_ids(&db);
    let (mut steps, mut with_last, mut with_mulligan, mut with_picks) = (0usize, 0usize, 0usize, 0usize);
    for k in 0..160u64 {
        let mut rng = Rng::new(51_000 + k);
        let (a, b) = (random_deck(&pool, &mut rng), random_deck(&pool, &mut rng));
        let opening = if k % 2 == 0 { Opening::Keep } else { Opening::Mulligan };
        let mut g = Game::begin(db.clone(), &a, &b, 51_000 + k, opening);
        let mut bare = g.clone();
        bare.test_clear_cardnet_book();
        for step in 0..500 {
            assert_eq!(g.legal().as_slice(), bare.legal().as_slice(), "game {k} step {step}: the moves differ");
            assert_eq!(g.summary(), bare.summary(), "game {k} step {step}: the summaries differ");
            assert_eq!(g.fingerprint(), bare.fingerprint(), "game {k} step {step}: the fingerprints differ");
            assert_eq!(g.test_hidden_key(), bare.test_hidden_key(), "game {k} step {step}: the hidden cards or the RNG differ");
            assert_eq!(g.outcome(), bare.outcome());
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            let mut last = [[0u16; CARDNET_HIST_KINDS]; 2];
            g.cardnet_last_history(0, &mut last);
            with_last += usize::from(last.iter().flatten().any(|&n| n > 0));
            with_mulligan += usize::from(g.cardnet_mulligans() != [0, 0]);
            let mut picks = 0usize;
            g.cardnet_picked(0, |_| picks += 1);
            with_picks += usize::from(picks > 1);
            let Some(m) = random_move(&g, &mut rng) else { break };
            g.apply(m);
            bare.apply(m);
            bare.test_clear_cardnet_book();
            steps += 1;
        }
    }
    eprintln!("{steps} steps, {with_last} with last turn's counts, {with_mulligan} after a mulligan, {with_picks} with two or more picks \
               in order");
    assert!(steps > 15_000 && with_last > 10_000 && with_mulligan > 1_000 && with_picks > 10,
            "coverage: {steps} steps, {with_last}, {with_mulligan}, {with_picks}");
}

/// The knowledge record is bookkeeping no rule reads (docs/KNOWLEDGE.md), facts on facedown cards under permanents and in
/// a Play zone out of play included (unit cardnet_complete): random games, decks from the whole Core pool and from the
/// facedown pool, played twice with the same moves, once with tracking on and once off, offer the same moves and have
/// the same summary, fingerprint, hidden cards, RNG and result at every step.
#[test]
fn games_play_identically_with_knowledge_tracking_on_or_off() {
    let db = db();
    let core = core_ids(&db);
    let facedown = facedown_pool(&db);
    let (mut steps, mut under_facts) = (0usize, 0usize);
    for k in 0..160u64 {
        let pool = if k % 2 == 0 { &core } else { &facedown };
        let mut rng = Rng::new(54_000 + k);
        let (a, b) = (random_deck(pool, &mut rng), random_deck(pool, &mut rng));
        let opening = if k % 4 < 2 { Opening::Keep } else { Opening::Mulligan };
        let mut g = Game::begin(db.clone(), &a, &b, 54_000 + k, opening);
        let mut off = g.clone();
        off.set_know_tracking(false);
        assert!(g.know_tracking() && !off.know_tracking());
        for step in 0..600 {
            assert_eq!(g.legal().as_slice(), off.legal().as_slice(), "game {k} step {step}: the moves differ");
            assert_eq!(g.summary(), off.summary(), "game {k} step {step}: the summaries differ");
            assert_eq!(g.fingerprint(), off.fingerprint(), "game {k} step {step}: the fingerprints differ");
            assert_eq!(g.test_hidden_key(), off.test_hidden_key(), "game {k} step {step}: the hidden cards or the RNG differ");
            assert_eq!(g.outcome(), off.outcome());
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            under_facts += (0..2u8).map(|v| g.know_under_facts(v, 0).len() + g.know_under_facts(v, 1).len()).sum::<usize>();
            let Some(m) = random_move(&g, &mut rng) else { break };
            g.apply(m);
            off.apply(m);
            steps += 1;
        }
        assert_eq!(g.know_audit(), 0, "game {k}: the record holds only true facts");
    }
    eprintln!("{steps} steps; {under_facts} facts on facedown cards under permanents seen along the way");
    assert!(steps > 20_000 && under_facts > 100, "coverage: {steps} steps, {under_facts} facedown facts");
}

/// The picks' bookkeeping (gap 1 of the outside review): at every decision of random games every pick of the resolving
/// ability is in the bookkeeping, listed in the order made (0, 1, ...), each with the decision bucket it answered. By
/// hand, Mim's Malice ("Move up to 3 damage from chosen character to chosen opposing character"): the origin is picked
/// first, in a `target_other` decision, then the destination, in a `target_harm` one; moving from Pepita to Meeko and
/// from Meeko to Pepita reach the same amount decision with the same two characters picked, told apart by order and role.
#[test]
fn picks_are_listed_in_order_with_their_roles() {
    use lorcana_engine::choice::{CTX_AMOUNT, CTX_TARGET_HARM, CTX_TARGET_OTHER};
    let db = db();
    let (malice, meeko, pepita) = (card(&db, "Mim's Malice"), card(&db, "Meeko - Lucky Raccoon"), card(&db, "Pepita - Sweet Kitty"));
    let fill = card(&db, "Big Nose - Lovesick Poet");
    let deck = vec![fill; 30];
    let at_amount = |from_pepita: bool| -> Vec<CardnetPick> {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[malice], &[]], 0);
        g.test_main(0);
        g.test_ink(0, 2);
        let m = g.test_spawn(1, meeko, false, false).unwrap();
        let p = g.test_spawn(1, pepita, false, false).unwrap();
        g.test_damage(m, 2);
        g.test_damage(p, 2);
        let cast = *g.legal().as_slice().iter().find(|x| matches!(x, Move::Play { .. })).expect("Mim's Malice can be played");
        g.apply(cast);
        let (from, to) = if from_pepita { (p, m) } else { (m, p) };
        assert_eq!(g.choice_context(), CTX_TARGET_OTHER, "the origin");
        g.apply(Move::Choose(from as u16));
        assert_eq!(g.choice_context(), CTX_TARGET_HARM, "the destination");
        g.apply(Move::Choose(to as u16));
        assert_eq!(g.choice_context(), CTX_AMOUNT, "how much");
        let mut picks = Vec::new();
        g.cardnet_picked(0, |x| picks.push(x));
        assert_eq!(picks.iter().map(|x| x.slot).collect::<Vec<_>>(), vec![Some(from), Some(to)]);
        picks
    };
    let (a, b) = (at_amount(true), at_amount(false));
    assert_eq!(a.iter().map(|x| (x.order, x.role, x.card)).collect::<Vec<_>>(),
               vec![(0, CTX_TARGET_OTHER, pepita), (1, CTX_TARGET_HARM, meeko)], "from Pepita to Meeko");
    assert_eq!(b.iter().map(|x| (x.order, x.role, x.card)).collect::<Vec<_>>(),
               vec![(0, CTX_TARGET_OTHER, meeko), (1, CTX_TARGET_HARM, pepita)], "from Meeko to Pepita");
    let set = |v: &[CardnetPick]| {
        let mut s: Vec<u16> = v.iter().map(|x| x.card).collect();
        s.sort_unstable();
        s
    };
    assert_eq!(set(&a), set(&b), "the same characters picked: as a set the two decisions look alike");

    // Random games.
    let pool = core_ids(&db);
    let (mut decisions, mut several) = (0usize, 0usize);
    for k in 0..300u64 {
        let mut rng = Rng::new(55_000 + k);
        let (x, y) = (random_deck(&pool, &mut rng), random_deck(&pool, &mut rng));
        let mut g = Game::begin(db.clone(), &x, &y, 55_000 + k, Opening::Keep);
        for step in 0..400 {
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            assert_eq!(g.test_cardnet_unlogged_picks(), 0, "game {k} step {step}: a pick the bookkeeping missed");
            let mut picks = Vec::new();
            g.cardnet_picked(0, |x| picks.push(x));
            for (i, x) in picks.iter().enumerate() {
                assert_eq!(usize::from(x.order), i, "game {k} step {step}: listed in order");
                assert!(usize::from(x.role) < lorcana_engine::choice::CHOICE_CONTEXTS);
                if let Some(s) = x.slot {
                    assert_eq!(g.card_in(s), Some(x.card));
                }
            }
            decisions += usize::from(!picks.is_empty());
            several += usize::from(picks.len() > 1);
            let Some(m) = random_move(&g, &mut rng) else { break };
            g.apply(m);
        }
    }
    eprintln!("{decisions} decisions with picks, {several} with two or more");
    assert!(decisions > 150 && several > 10, "coverage: {decisions} with picks, {several} with several");
}

/// The previous turn's counts are the counts the turn ended with: at every turn change, at least what its last
/// decision showed (the end of turn may add events), and exactly that whenever nothing happened after it.
#[test]
fn last_turns_counts_are_the_ended_turns() {
    let db = db();
    let pool = core_ids(&db);
    let (mut changes, mut exact) = (0usize, 0usize);
    for k in 0..80u64 {
        let mut rng = Rng::new(52_000 + k);
        let (a, b) = (random_deck(&pool, &mut rng), random_deck(&pool, &mut rng));
        let mut g = Game::begin(db.clone(), &a, &b, 52_000 + k, Opening::Keep);
        for _ in 0..500 {
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            let (turn, active) = (g.encode_turn(), g.active());
            let mut before = [[0u16; CARDNET_HIST_KINDS]; 2];
            g.cardnet_history(active, &mut before);
            let Some(m) = random_move(&g, &mut rng) else { break };
            g.apply(m);
            if g.encode_turn() == turn || g.outcome() != Outcome::Ongoing {
                continue;
            }
            changes += 1;
            assert_eq!(g.encode_turn(), turn + 1, "game {k}: one turn at a time");
            let mut last = [[0u16; CARDNET_HIST_KINDS]; 2];
            g.cardnet_last_history(active, &mut last);
            for side in 0..2 {
                for kind in 0..CARDNET_HIST_KINDS {
                    assert!(last[side][kind] >= before[side][kind], "game {k} turn {turn}: {} fell", CARDNET_HIST_NAMES[kind]);
                }
            }
            exact += usize::from(last == before);
            // The new turn starts with its own history: the ended turn's rows are gone from it.
            let mut now = [[0u16; CARDNET_HIST_KINDS]; 2];
            g.cardnet_history(active, &mut now);
            assert!(now[0][CARDNET_HIST_NAMES.iter().position(|n| *n == "quested").unwrap()] == 0, "game {k}: a quest carried over");
        }
    }
    eprintln!("{changes} turn changes, {exact} exactly as the last decision showed");
    assert!(changes > 2_000 && exact * 2 > changes, "coverage: {changes} changes, {exact} exact");
}

/// Each seat's mulligan: the cards it put back (2.2.2.1).
#[test]
fn mulligans_count_the_cards_put_back() {
    let db = db();
    let pool = core_ids(&db);
    let mut rng = Rng::new(53_000);
    let (a, b) = (random_deck(&pool, &mut rng), random_deck(&pool, &mut rng));
    for (m0, m1) in [(0u8, 0u8), (0b101, 0), (0, 0b1111), (0b1111111, 0b1)] {
        let mut g = Game::begin(db.clone(), &a, &b, 53_000, Opening::Mulligan);
        let first = g.to_move();
        assert_eq!(g.cardnet_mulligans(), [0, 0]);
        g.apply(Move::Mulligan(m0));
        g.apply(Move::Mulligan(m1));
        let mut want = [0u8; 2];
        want[first as usize] = m0.count_ones() as u8;
        want[1 - first as usize] = m1.count_ones() as u8;
        assert_eq!(g.cardnet_mulligans(), want, "masks {m0:b} {m1:b}");
        // Kept for the whole game.
        for _ in 0..40 {
            let Some(m) = random_move(&g, &mut rng) else { break };
            g.apply(m);
        }
        assert_eq!(g.cardnet_mulligans(), want);
    }
}
