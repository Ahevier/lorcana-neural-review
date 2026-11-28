//! Unit raksha_free_move (KNOWN-ISSUES A28, measured as B15): Raksha - Fearless Mother's discount
//! on a move that already costs 0 takes nothing off, so it doesn't use up ON PATROL. Rules
//! references are to references/rules-2026-10.txt; the decision is docs/RULES-DECISIONS.md
//! section 16.
//!
//! The rules: "A cost can't be changed; however, the total amount paid can be affected. [...]
//! payment modifiers [...] affect only the amount paid" (1.5.4), and "The total move cost is the
//! chosen location's move cost or alternate cost plus any payment modifiers" (4.7.3.3). ON PATROL
//! ("Once during your turn, you may pay 1 ⬡ less to move this character to a location") is such a
//! payment modifier. On a move whose total is already 0 it lowers nothing: it would resolve with no
//! effect, so the ability isn't fully resolved (6.1.1) and its once is still open (6.1.13.2: it
//! "checks to see if it has fully resolved previously"). A move that is free by an alternate cost
//! never reaches the payment modifiers at all (4.7.3.2: the player "ignores all other costs").
//!
//! Rust (lab_exec.rs `move_payments`) used to offer the free move twice at `Pending::MoveDiscount`,
//! the second time with the discount, which spent ON PATROL, so a later move that turn cost 1 ⬡
//! more. The discount is now offered only when it lowers the amount paid.

use lorcana_engine::*;

/// The `Pending::MoveDiscount` answer that uses the discount: `Choose(k)` spends `k & 0xff` ink
/// drops and uses the discount when `k & MOVE_DISC` (game.rs `Pending::MoveDiscount`, lab_exec.rs
/// `MOVE_DISC`).
const MOVE_DISC: u16 = 1 << 8;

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

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// Raksha - Fearless Mother with 1 ready ink moves to a location whose move costs 0, then on to
/// Agrabah - Marketplace (move cost 1) the same turn. `exerted`: Raksha starts exerted.
fn free_move_then_agrabah(free: &str, exerted: bool) {
    let db = db();
    let raksha = card(&db, "Raksha - Fearless Mother");
    let free_place = card(&db, free);
    let agrabah = card(&db, "Agrabah - Marketplace");
    assert_eq!(db.cards[agrabah as usize].move_cost, 1);
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 1);
    let r = g.test_spawn(0, raksha, exerted, false).unwrap();
    let f = g.test_spawn(0, free_place, false, false).unwrap();
    let a = g.test_spawn(0, agrabah, false, false).unwrap();
    g.apply(Move::Relocate { character: r, location: f });
    assert_eq!(
        g.legal().as_slice(),
        &[Move::Choose(0)],
        "{free}: the move costs 0 with ON PATROL or without, so it is offered once, with no discount to take"
    );
    g.apply(Move::Choose(0));
    settle(&mut g);
    assert_eq!(g.test_at(r), f, "{free}: moved");
    assert_eq!(g.ink_ready(0), 1, "{free}: for 0 ⬡");
    // ON PATROL is still open: the move to Agrabah - Marketplace is 1 ⬡, or 0 with the discount.
    g.apply(Move::Relocate { character: r, location: a });
    assert_eq!(
        g.legal().as_slice(),
        &[Move::Choose(0), Move::Choose(MOVE_DISC)],
        "{free}: ON PATROL is still open after the free move"
    );
    g.apply(Move::Choose(MOVE_DISC));
    settle(&mut g);
    assert_eq!(g.test_at(r), a, "{free}: moved on");
    assert_eq!(g.ink_ready(0), 1, "{free}: ON PATROL took the 1 ⬡ off");
}

/// Raksha - Fearless Mother, ON PATROL, on a move to Carl's House - Flying High (printed move cost
/// 0): the discount lowers nothing (1.5.4, 4.7.3.3), so it isn't offered and ON PATROL stays open
/// for the next move that turn (6.1.1, 6.1.13.2; RULES-DECISIONS section 16). The same for a move
/// that is free by its alternate cost, Ring of Stones - Place of Legends' "Your exerted characters
/// can move here for free" (4.7.3.2: the player "ignores all other costs").
#[test]
fn raksha_on_patrol_is_not_spent_on_a_move_that_already_costs_0() {
    free_move_then_agrabah("Carl's House - Flying High", false);
    free_move_then_agrabah("Ring of Stones - Place of Legends", true);
}

/// Control: Raksha - Fearless Mother, ON PATROL, on a move to Beast's Castle - Overrun by the Vine
/// (move cost 2): the discount lowers the amount paid from 2 to 1 (1.5.4, 4.7.3.3), so it is
/// offered, and taking it fully resolves ON PATROL, which is then spent for the turn (6.1.13.2):
/// the move on to Agrabah - Marketplace costs its full 1 ⬡.
#[test]
fn raksha_on_patrol_is_offered_and_spent_on_a_move_it_lowers() {
    let db = db();
    let raksha = card(&db, "Raksha - Fearless Mother");
    let castle = card(&db, "Beast's Castle - Overrun by the Vine");
    let agrabah = card(&db, "Agrabah - Marketplace");
    assert_eq!(db.cards[castle as usize].move_cost, 2);
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 2);
    let r = g.test_spawn(0, raksha, false, false).unwrap();
    let c = g.test_spawn(0, castle, false, false).unwrap();
    let a = g.test_spawn(0, agrabah, false, false).unwrap();
    g.apply(Move::Relocate { character: r, location: c });
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(MOVE_DISC)], "2 ⬡, or 1 with ON PATROL");
    g.apply(Move::Choose(MOVE_DISC));
    settle(&mut g);
    assert_eq!(g.test_at(r), c);
    assert_eq!(g.ink_ready(0), 1, "paid 2 - 1");
    g.apply(Move::Relocate { character: r, location: a });
    settle(&mut g);
    assert_eq!(g.test_at(r), a);
    assert_eq!(g.ink_ready(0), 0, "ON PATROL is spent for this turn: the full 1 ⬡");
}
