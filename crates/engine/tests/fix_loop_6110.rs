//! Unit loop_6110 (rule 6.1.10, loops): a loop of free moves stops after one pass.
//!
//! Found on 2026-11-21 in an evaluation game of the AlphaZero-style planner
//! (planner/runs/az-scale-20261120/cont, game 15920000498): an exerted Tuk Tuk - Lively Partner moved
//! between two copies of Carl's House - Flying High (move cost 0) 2,918 times in one turn, until the
//! game's ply limit. In that run's 608,000 self-play games, 68 ended the same way, all with free moves
//! between two locations: Carl's House, Ring of Stones - Place of Legends ("Your exerted characters
//! can move here for free") and Pizza Planet - Spaceport ("Your Toy characters can move here for
//! free").
//!
//! Each move is legal on its own. Turn actions "can be taken any number of times by the active
//! player" (4.1.1), and a move costs its total move cost (4.7.3.3), here 0. But rule 6.1.10 governs
//! loops, and its own example is this one: Map of Treasure Planet making moves between two locations
//! free. "The player who maintains the loop proposes a specific number of iterations. The game is
//! considered to proceed immediately through those iterations without the player performing each one.
//! Then the game continues, and a new action must be taken."
//!
//! So a free move that was already made this turn from the same position isn't offered (game.rs
//! `free_moves`, `free_move_refused`, `loop_parts`): made again, it would begin the second pass of a
//! loop that has already gone around once, and the same move from the same position is not a new
//! action. A move that changes the position is no repeat: a once-per-turn move trigger the first
//! time (Ring of Stones' PART THE VEIL), or any other action in between. "Moved" and "chosen"
//! history rows, which no Core program reads once the move is over, aren't part of the position
//! (Goofy - Set for Adventure's FAMILY VACATION writes "chosen" rows even when it does nothing).
//! Refusing moves that merely close a loop's first pass would also refuse moves 6.1.10 allows (the
//! review's three-character walk): limiting pointless wandering is the players' strategy, not a rule.
//!
//! In Core a move is free in three ways only: a location whose move cost is 0 (Carl's House), and
//! the two `move_payment` statics, Ring of Stones' and Pizza Planet's. No move trigger fires on every
//! move to those locations. The one trigger that does fire on every move, Graveyard of Christmas
//! Future - Lonely Resting Place's NEW ARRIVAL, is on a location whose move cost is 1 (Map of Treasure
//! Planet, 6.1.10's example, has no Core program).
//!
//! Rules references are to references/rules-2026-10.txt. The decision is docs/RULES-DECISIONS.md
//! section 27.

use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// Resolve pending choices by always taking the first legal move.
fn settle(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    panic!("did not settle");
}

/// Player 0's first turn. Player 0's deck is `deck0` (top card first); player 1 has 40 cards.
fn new_game(db: &std::sync::Arc<CardDb>, deck0: &[u16]) -> Game {
    let deck1 = vec![card(db, "Hen Wen's Visions"); 40];
    let g = Game::from_setup(db.clone(), [deck0, &deck1], [&[], &[]], 0);
    assert_eq!(g.to_move(), 0);
    assert!(g.is_settled());
    g
}

fn filler_deck(db: &CardDb) -> Vec<u16> {
    vec![card(db, "Hen Wen's Visions"); 40]
}

/// The locations the character in `x` is offered a move to now.
fn moves_of(g: &Game, x: u8) -> Vec<u8> {
    g.legal()
        .as_slice()
        .iter()
        .filter_map(|m| match *m {
            Move::Relocate { character, location } if character == x => Some(location),
            _ => None,
        })
        .collect()
}

/// Moves the character in `x` to the location in `loc`, which must be offered, and settles.
fn go(g: &mut Game, x: u8, loc: u8) {
    assert!(moves_of(g, x).contains(&loc), "the move of {x} to {loc} is offered");
    g.apply(Move::Relocate { character: x, location: loc });
    settle(g);
    assert_eq!(g.test_at(x), loc, "moved to {loc}");
}

/// The decoded game's loop: an exerted Tuk Tuk - Lively Partner between two copies of Carl's House
/// - Flying High (move cost 0). The first pass is played out: to the first house, to the second, and
/// back. Back at the first house the position is the one after the first move, so moving to the
/// second house again would begin the second pass. It isn't offered (6.1.10: "a new action must be
/// taken"). Ending the turn still is.
#[test]
fn free_moves_between_two_carls_houses_stop_after_one_pass() {
    let db = db();
    let tuk = card(&db, "Tuk Tuk - Lively Partner");
    let house = card(&db, "Carl's House - Flying High");
    assert_eq!(db.cards[house as usize].move_cost, 0);
    let mut g = new_game(&db, &filler_deck(&db));
    let x = g.test_spawn(0, tuk, true, false).unwrap();
    let h1 = g.test_spawn(0, house, false, false).unwrap();
    let h2 = g.test_spawn(0, house, false, false).unwrap();
    assert_eq!(g.test_move_cost(0, x, h1), 0);
    go(&mut g, x, h1);
    go(&mut g, x, h2);
    // From the second house the move back is new: the first move to the first house was made from
    // off any location.
    go(&mut g, x, h1);
    assert_eq!(moves_of(&g, x), Vec::<u8>::new(), "the move to the second house would begin the second pass");
    assert!(g.legal().as_slice().contains(&Move::EndTurn), "a new action can be taken");
    assert_eq!(g.ink_ready(0), 0, "no ink was ever needed");
}

/// The review's walk: three characters at the first of two houses. Six moves each reach a placement
/// not seen before, and every free move is still offered after them (none was made from this
/// position), so (A at the first house, B at the second, C at the first), never visited, is reached.
#[test]
fn moves_that_only_close_a_first_pass_are_offered() {
    let db = db();
    let house = card(&db, "Carl's House - Flying High");
    let mut g = new_game(&db, &filler_deck(&db));
    let [a, b, c] = ["Tuk Tuk - Lively Partner", "Rex - Protective Dinosaur", "Agnarr - King of Arendelle"].map(|n| g.test_spawn(0, card(&db, n), false, false).unwrap());
    let h1 = g.test_spawn(0, house, false, false).unwrap();
    let h2 = g.test_spawn(0, house, false, false).unwrap();
    for x in [a, b, c] {
        go(&mut g, x, h1);
    }
    for (x, loc) in [(c, h2), (b, h2), (a, h2), (c, h1), (b, h1), (c, h2)] {
        go(&mut g, x, loc);
    }
    assert_eq!((moves_of(&g, a), moves_of(&g, b), moves_of(&g, c)), (vec![h1], vec![h2], vec![h1]));
    go(&mut g, a, h1);
    go(&mut g, c, h1);
    go(&mut g, b, h2);
    assert_eq!((g.test_at(a), g.test_at(b), g.test_at(c)), (h1, h2, h1));
}

/// Every turn's free moves end: each move from each position is made at most once. Three characters
/// and two houses have 27 placements (off any location, or at either house) and at most 6 free moves
/// from each, so a random walk stops within 162 moves.
#[test]
fn free_moves_in_a_turn_end() {
    let db = db();
    let house = card(&db, "Carl's House - Flying High");
    let names = ["Tuk Tuk - Lively Partner", "Rex - Protective Dinosaur", "Agnarr - King of Arendelle"];
    let mut longest = 0;
    for seed in 0..20u64 {
        let mut g = new_game(&db, &filler_deck(&db));
        let chars: Vec<u8> = names.iter().map(|n| g.test_spawn(0, card(&db, n), false, false).unwrap()).collect();
        for _ in 0..2 {
            g.test_spawn(0, house, false, false).unwrap();
        }
        let mut rng = Rng::new(seed);
        let mut n = 0;
        loop {
            let frees: Vec<Move> = g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Relocate { character, .. } if chars.contains(character))).collect();
            if frees.is_empty() {
                break;
            }
            g.apply(frees[rng.gen_index(frees.len())]);
            settle(&mut g);
            n += 1;
            assert!(n <= 162, "seed {seed}: {n} free moves");
        }
        longest = longest.max(n);
    }
    println!("longest random walk of free moves (3 characters, 2 houses): {longest}");
}

/// Goofy - Set for Adventure's FAMILY VACATION ("Once during your turn, whenever this character
/// moves to a location, you may move one of your other characters to that location for free. If you
/// do, draw a card.") with the other character already at that location: the move doesn't happen
/// (4.7.2), nothing is drawn and the once isn't used (6.1.1, 6.1.13.2), but the choice is still
/// written down ("chosen" rows, which nothing reads afterwards). The review found that this kept the
/// first version's loop going without end, every pass a new position.
#[test]
fn goofys_family_vacation_doesnt_keep_the_loop_going() {
    let db = db();
    let goofy = card(&db, "Goofy - Set for Adventure");
    let tuk = card(&db, "Tuk Tuk - Lively Partner");
    let house = card(&db, "Carl's House - Flying High");
    let mut g = new_game(&db, &filler_deck(&db));
    let gf = g.test_spawn(0, goofy, false, false).unwrap();
    let o = g.test_spawn(0, tuk, false, false).unwrap();
    let h1 = g.test_spawn(0, house, false, false).unwrap();
    let h2 = g.test_spawn(0, house, false, false).unwrap();
    let decline = |g: &mut Game, x: u8, loc: u8| {
        g.apply(Move::Relocate { character: x, location: loc });
        while !g.is_settled() {
            let m = if g.legal().as_slice().contains(&Move::Decline) { Move::Decline } else { g.legal().as_slice()[0] };
            g.apply(m);
        }
    };
    decline(&mut g, gf, h1);
    decline(&mut g, o, h2);
    let hand = g.hand_len(0);
    for pass in 0..3 {
        if !moves_of(&g, gf).contains(&h2) {
            assert!(pass >= 1, "the first pass is played");
            break;
        }
        // To the second house; FAMILY VACATION accepted, choosing Tuk Tuk, who is already there.
        g.apply(Move::Relocate { character: gf, location: h2 });
        g.apply(Move::Choose(1));
        g.apply(Move::Choose(o as u16));
        assert!(g.is_settled());
        assert_eq!((g.test_at(gf), g.test_at(o), g.hand_len(0)), (h2, h2, hand), "nothing happened");
        // Back, declining it.
        assert!(moves_of(&g, gf).contains(&h1));
        decline(&mut g, gf, h1);
        assert!(pass < 2, "the loop went on");
    }
    assert!(!moves_of(&g, gf).contains(&h2));
}

/// A new action ends the loop (6.1.10: "Then the game continues"): once the position changes, here
/// by putting a card into the inkwell, the free move is offered again. The next pass stops the same
/// way.
#[test]
fn a_new_action_offers_the_free_move_again() {
    let db = db();
    let tuk = card(&db, "Tuk Tuk - Lively Partner");
    let house = card(&db, "Carl's House - Flying High");
    let filler = card(&db, "Hen Wen's Visions");
    assert!(db.cards[filler as usize].inkable);
    let mut g = new_game(&db, &filler_deck(&db));
    g.test_hand(0, filler);
    let x = g.test_spawn(0, tuk, false, false).unwrap();
    let h1 = g.test_spawn(0, house, false, false).unwrap();
    let h2 = g.test_spawn(0, house, false, false).unwrap();
    go(&mut g, x, h1);
    go(&mut g, x, h2);
    go(&mut g, x, h1);
    assert_eq!(moves_of(&g, x), Vec::<u8>::new());
    g.apply(Move::Ink(0));
    settle(&mut g);
    assert_eq!(moves_of(&g, x), vec![h2], "a new position: the move is offered again");
    go(&mut g, x, h2);
    go(&mut g, x, h1);
    assert_eq!(moves_of(&g, x), Vec::<u8>::new(), "the next pass stops the same way");
}

/// The limit is this turn's (6.1.10 is about the loop being made now): on the player's next turn
/// the same free move is offered again.
#[test]
fn the_next_turn_offers_the_free_move_again() {
    let db = db();
    let tuk = card(&db, "Tuk Tuk - Lively Partner");
    let house = card(&db, "Carl's House - Flying High");
    let mut g = new_game(&db, &filler_deck(&db));
    let x = g.test_spawn(0, tuk, false, false).unwrap();
    let h1 = g.test_spawn(0, house, false, false).unwrap();
    let h2 = g.test_spawn(0, house, false, false).unwrap();
    go(&mut g, x, h1);
    go(&mut g, x, h2);
    go(&mut g, x, h1);
    assert_eq!(moves_of(&g, x), Vec::<u8>::new());
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 1);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 0);
    assert_eq!(moves_of(&g, x), vec![h2], "a new turn");
}

/// Ring of Stones - Place of Legends: "Your exerted characters can move here for free. PART THE
/// VEIL Once during your turn, whenever a character moves here, gain 1 lore." With two copies the
/// first moves gain lore, so they don't repeat a position. The first pass after both are used up
/// does, and the loop stops there with 2 lore gained.
#[test]
fn ring_of_stones_loop_stops_once_its_lore_is_used_up() {
    let db = db();
    let tuk = card(&db, "Tuk Tuk - Lively Partner");
    let ring = card(&db, "Ring of Stones - Place of Legends");
    let mut g = new_game(&db, &filler_deck(&db));
    let x = g.test_spawn(0, tuk, true, false).unwrap();
    let r1 = g.test_spawn(0, ring, false, false).unwrap();
    let r2 = g.test_spawn(0, ring, false, false).unwrap();
    assert_eq!(g.test_move_cost(0, x, r1), 0, "free for an exerted character");
    go(&mut g, x, r1);
    assert_eq!(g.lore(0), 1);
    go(&mut g, x, r2);
    assert_eq!(g.lore(0), 2);
    // Both PART THE VEILs are used: from here the positions repeat.
    go(&mut g, x, r1);
    go(&mut g, x, r2);
    assert_eq!(moves_of(&g, x), Vec::<u8>::new(), "the next move would begin a second pass");
    assert_eq!(g.lore(0), 2);
}

/// Pizza Planet - Spaceport: "Your Toy characters can move here for free." A Toy between two copies
/// stops after one pass.
#[test]
fn pizza_planet_loop_stops_after_one_pass() {
    let db = db();
    let rex = card(&db, "Rex - Protective Dinosaur");
    let pizza = card(&db, "Pizza Planet - Spaceport");
    let mut g = new_game(&db, &filler_deck(&db));
    let x = g.test_spawn(0, rex, false, false).unwrap();
    let p1 = g.test_spawn(0, pizza, false, false).unwrap();
    let p2 = g.test_spawn(0, pizza, false, false).unwrap();
    assert_eq!(g.test_move_cost(0, x, p1), 0, "free for a Toy");
    go(&mut g, x, p1);
    go(&mut g, x, p2);
    go(&mut g, x, p1);
    assert_eq!(moves_of(&g, x), Vec::<u8>::new());
}

/// Control: moves that cost ink are never limited. Each one pays, so no position repeats. Between
/// two copies of Agrabah - Marketplace (move cost 1) with 4 ready ink, every move is offered while
/// the ink lasts.
#[test]
fn paid_moves_are_not_limited() {
    let db = db();
    let tuk = card(&db, "Tuk Tuk - Lively Partner");
    let agrabah = card(&db, "Agrabah - Marketplace");
    let mut g = new_game(&db, &filler_deck(&db));
    g.test_ink(0, 4);
    let x = g.test_spawn(0, tuk, false, false).unwrap();
    let a1 = g.test_spawn(0, agrabah, false, false).unwrap();
    let a2 = g.test_spawn(0, agrabah, false, false).unwrap();
    for (k, loc) in [a1, a2, a1, a2].into_iter().enumerate() {
        go(&mut g, x, loc);
        assert_eq!(g.ink_ready(0), 3 - k as u8);
    }
    assert_eq!(moves_of(&g, x), Vec::<u8>::new(), "out of ink");
}

/// Raksha - Fearless Mother's move goes through `Pending::MoveDiscount` (her ON PATROL), and the
/// free move is answered with `Choose(0)` there. That path is limited the same way.
#[test]
fn a_free_move_through_the_discount_question_is_limited_too() {
    let db = db();
    let raksha = card(&db, "Raksha - Fearless Mother");
    let house = card(&db, "Carl's House - Flying High");
    let mut g = new_game(&db, &filler_deck(&db));
    g.test_ink(0, 1);
    let x = g.test_spawn(0, raksha, false, false).unwrap();
    let h1 = g.test_spawn(0, house, false, false).unwrap();
    let h2 = g.test_spawn(0, house, false, false).unwrap();
    for loc in [h1, h2, h1] {
        assert!(moves_of(&g, x).contains(&loc));
        g.apply(Move::Relocate { character: x, location: loc });
        assert_eq!(g.legal().as_slice(), &[Move::Choose(0)], "no discount to take on a move that costs 0");
        g.apply(Move::Choose(0));
        settle(&mut g);
        assert_eq!(g.test_at(x), loc);
    }
    assert_eq!(moves_of(&g, x), Vec::<u8>::new());
    assert_eq!(g.ink_ready(0), 1);
}

/// A search copy re-deals the cards no player may look at (view.rs `determinize`: a viewer's deck and
/// inkwell; the opponent's hand, deck and inkwell). A copy must offer the moves the game offers, or a
/// search picks a move the game no longer has, so the position a free move is noted with counts
/// hidden cards only by number (`loop_parts`).
#[test]
fn a_redealt_copy_offers_the_same_moves() {
    let db = db();
    let tuk = card(&db, "Tuk Tuk - Lively Partner");
    let house = card(&db, "Carl's House - Flying High");
    let mut deck = Vec::new();
    for name in ["Hen Wen's Visions", "Tuk Tuk - Lively Partner", "Agrabah - Marketplace", "Rex - Protective Dinosaur"] {
        deck.extend(std::iter::repeat(card(&db, name)).take(10));
    }
    let hand: Vec<u16> = deck[..2].iter().copied().chain(deck[12..14].iter().copied()).collect();
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &hand], 0);
    assert!(g.is_settled());
    g.apply(Move::Ink(0));
    settle(&mut g);
    let x = g.test_spawn(0, tuk, false, false).unwrap();
    let h1 = g.test_spawn(0, house, false, false).unwrap();
    let h2 = g.test_spawn(0, house, false, false).unwrap();
    go(&mut g, x, h1);
    go(&mut g, x, h2);
    go(&mut g, x, h1);
    assert_eq!(moves_of(&g, x), Vec::<u8>::new());
    let mut rng = Rng::new(11);
    let mut redealt = 0;
    for viewer in [0u8, 1] {
        for _ in 0..10 {
            let c = g.determinize(viewer, &mut rng);
            if c.fingerprint() != g.fingerprint() {
                redealt += 1;
            }
            // From the opponent's view (viewer 1) the mover's own hand is re-dealt too, so what it
            // can play differs; the moves to locations may not.
            let relocations = |x: &Game| -> Vec<Move> { x.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Relocate { .. })).collect() };
            assert_eq!(relocations(&c), relocations(&g), "viewer {viewer}: a re-dealt copy offers the same moves to locations");
            if viewer == 0 {
                assert_eq!(c.legal().as_slice(), g.legal().as_slice(), "the mover's own view: the same moves");
            }
        }
    }
    assert!(redealt > 0, "the copies re-dealt hidden cards");
}
