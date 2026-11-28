//! Unit ready_step_order (OQ-6; RULES-CHECK B36; known issue B07). The Ready step readies the
//! active player's cards first, and only then do effects that apply "during your turn" start
//! applying, while a restriction that already applies ("can't ready at the start of their next
//! turn") holds while the cards ready.
//!
//! The numbered procedure of the Ready step, references/rules-2026-10.txt:
//! 3.2.1.1 "The active player readies all their cards in play and in their inkwell."
//! 3.2.1.2 "Effects that apply 'during your turn' start applying."
//! 3.2.1.3 "Effects that end at 'the start of your turn' or at 'the start of your next turn' end."
//! 3.2.1.4 "Triggered abilities that happen 'at the start of your turn' or that occur at any time
//! during the Ready step are added to the bag but don't yet resolve."
//! The glossary's "Ready step" lists the same activities without setting another order. This order is
//! rules-derived from the numbered procedure (OQ-6, answer A), not a publisher ruling.
//!
//! Rust started the referee's rows waiting for a turn (a guest position's "during their next turn"
//! rows) before the readying, and its "during your turn" conditions held from the turn change, so
//! both applied while the cards readied. No Core card makes a "during your turn" effect that stops
//! readying (Core's "during their next turn" effects restrict challenging or give Reckless or
//! Adventurous), so those tests build the effect with the engine's helpers; Marshmallow - Cranky
//! Climber's capped readying makes the order visible with Core cards alone.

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

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// End the turn and let the next one start.
fn pass_turn(g: &mut Game) {
    g.apply(Move::EndTurn);
    settle(g);
}

fn quests(g: &Game, slot: u8) -> bool {
    g.legal().as_slice().contains(&Move::Quest(slot))
}

/// A character with no text.
fn geese(db: &CardDb) -> u16 {
    card(db, "Abigail & Amelia - Gossiping Geese")
}

/// 3.2.1.1 before 3.2.1.2. A row that applies "during their next turn" (a guest position's Python
/// `target_next_turn` row: it waits for the target's next turn and lasts until that turn ends) and
/// that would stop readying starts only after the readying: Abigail & Amelia - Gossiping Geese, exerted,
/// readies in her player's Ready step, and the row is in force for the rest of that turn (it also
/// forbids questing). Rust started the row before the readying, so she stayed exerted.
#[test]
fn a_during_their_next_turn_row_starts_after_the_readying() {
    let db = db();
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_main(0);
    let s = g.test_spawn(0, geese(&db), true, false).unwrap();
    // Player turn 1 now; player 0's next turn is player turn 3.
    g.add_referee_row(RefereeEffect {
        slot: Some(s),
        restrict: RESTRICT_READY | RESTRICT_QUEST,
        active: false,
        from_turn: 3,
        until_turn: 3,
        until_phase: UNTIL_END,
        ..RefereeEffect::default()
    });
    pass_turn(&mut g);
    assert!(g.test_exerted(s), "the row waits for her player's turn");
    pass_turn(&mut g);
    assert_eq!(g.active(), 0);
    assert!(!g.test_exerted(s), "she readied before the row started applying (3.2.1.1, then 3.2.1.2)");
    assert!(!quests(&g, s), "the row applies for the rest of that turn");
    pass_turn(&mut g);
    pass_turn(&mut g);
    assert!(quests(&g, s), "it ended with that turn");
}

/// A restriction that already applies holds while the cards ready (3.2.1.1). Peter Pan - Playful
/// Prankster's STAY RIGHT THERE ("chosen opposing character can't ready at the start of their next
/// turn"), as a guest position loads it (Python `target_next_ready`: a row from the target's next turn
/// until that Ready step, `UNTIL_READY`): the exerted character stays exerted in that Ready step, and
/// the row ends with the step, so her next Ready step readies her. Rust already did this; the test
/// guards it against the change above (crates/guest/tests/loader.rs has the loader's version).
#[test]
fn a_cant_ready_at_the_start_of_their_next_turn_row_holds_through_the_readying() {
    let db = db();
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_main(0);
    let s = g.test_spawn(0, geese(&db), true, false).unwrap();
    g.add_referee_row(RefereeEffect {
        slot: Some(s),
        restrict: RESTRICT_READY,
        active: false,
        from_turn: 3,
        until_turn: 3,
        until_phase: UNTIL_READY,
        ..RefereeEffect::default()
    });
    pass_turn(&mut g);
    pass_turn(&mut g);
    assert_eq!(g.active(), 0);
    assert!(g.test_exerted(s), "it can't ready at the start of her next turn");
    pass_turn(&mut g);
    pass_turn(&mut g);
    assert!(!g.test_exerted(s), "the row ended with that Ready step");
}

/// Marshmallow - Cranky Climber, ICY BLAST: "Whenever this character quests, each opponent can't
/// ready more than 1 of their characters at the start of their next turn." Choosing which character
/// readies is part of the readying (3.2.1.1), so a "during their next turn" row that would stop
/// readying hasn't started yet (3.2.1.2): the character it names is offered with the other one, and
/// once chosen it readies; then the row applies (no quest). Rust left it out of the choice.
#[test]
fn a_capped_readying_offers_a_character_whose_next_turn_row_has_not_started() {
    let db = db();
    let marshmallow = card(&db, "Marshmallow - Cranky Climber");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let m = g.test_spawn(0, marshmallow, false, false).unwrap();
    let a = g.test_spawn(1, geese(&db), true, false).unwrap();
    let b = g.test_spawn(1, geese(&db), true, false).unwrap();
    // Player turn 1; player 1's next turn is player turn 2.
    g.add_referee_row(RefereeEffect {
        slot: Some(a),
        restrict: RESTRICT_READY | RESTRICT_QUEST,
        active: false,
        from_turn: 2,
        until_turn: 2,
        until_phase: UNTIL_END,
        ..RefereeEffect::default()
    });
    g.apply(Move::Quest(m));
    settle(&mut g);
    g.apply(Move::EndTurn);
    assert_eq!(g.to_move(), 1, "the opponent chooses");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(a as u16), Move::Choose(b as u16)], "both may ready");
    g.apply(Move::Choose(a as u16));
    settle(&mut g);
    assert!(!g.test_exerted(a), "the chosen one readies");
    assert!(g.test_exerted(b), "only one readies");
    assert!(!quests(&g, a), "then the row applies");
}

/// Robin Hood - Unrivaled Archer, GOOD SHOT: "During your turn, this character gains Evasive." It
/// is an effect that applies "during your turn", so it starts applying after the readying (3.2.1.2):
/// while Marshmallow - Cranky Climber's capped readying waits for its player's choice (3.2.1.1)
/// Robin Hood doesn't have Evasive yet, and once the readying is done he has it (rule 6.1.13.1:
/// it's his player's turn). Rust's "during your turn" held from the turn change.
#[test]
fn during_your_turn_statics_start_after_the_readying() {
    let db = db();
    let marshmallow = card(&db, "Marshmallow - Cranky Climber");
    let robin = card(&db, "Robin Hood - Unrivaled Archer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let m = g.test_spawn(0, marshmallow, false, false).unwrap();
    let r = g.test_spawn(1, robin, true, false).unwrap();
    let other = g.test_spawn(1, geese(&db), true, false).unwrap();
    assert!(!g.test_evasive(r), "not his player's turn");
    g.apply(Move::Quest(m));
    settle(&mut g);
    g.apply(Move::EndTurn);
    assert_eq!(g.to_move(), 1, "his player chooses which character readies");
    assert_eq!(g.active(), 1);
    assert!(!g.test_evasive(r), "the readying isn't done, so GOOD SHOT doesn't apply yet (3.2.1.1, then 3.2.1.2)");
    g.apply(Move::Choose(other as u16));
    settle(&mut g);
    assert!(g.test_exerted(r), "only the chosen one readied");
    assert!(g.test_evasive(r), "after the readying, during his player's turn");
}
