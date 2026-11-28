//! Unit port-A45 (KNOWN-ISSUES A45): "all cards in your inkwell are exerted" is true with an empty
//! inkwell. Rules references are to references/rules-2026-10.txt; the decision and its rules are
//! docs/RULES-DECISIONS.md section 13 (decision 9).
//!
//! The rules: a card in an inkwell can only be ready, exerted and facedown (5.1.2.4); a ready card
//! is upright, an exerted card sideways (5.1.1.1, 5.1.1.2). A conditional effect checks "whether
//! that condition is true or false with regard to the game state" (6.1.15), so the condition is
//! the game state "no card in your inkwell is ready", which an empty inkwell meets, as the rules'
//! own "all" conditions hold when there is nothing to check (4.5.3, 3.2.3.2, 4.6.5, 4.6.7, 4.7.5).
//! Ink drop counters pay ink costs (1.13.1.2) but aren't cards (1.13.2), so they are not cards in
//! the inkwell. A "while" ability applies while its condition is true (6.1.13.5); a triggered
//! ability's "if" is checked as it resolves (6.2.4).

use lorcana_engine::*;
use serde_json::Value;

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

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

fn play(g: &mut Game, card: u16) {
    let me = g.to_move();
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Cast { exerted: false } } if g.hand_card(me, *hand) == card))
        .expect("the card is playable");
    g.apply(m);
}

/// RULES-DECISIONS section 13: "all cards in your inkwell are exerted" holds when no card in the
/// inkwell is ready (6.1.15, 5.1.2.4, 5.1.1.1, 5.1.1.2), so an empty inkwell meets it, as the
/// rules' own "all" conditions do when there is nothing to check (4.5.3, 3.2.3.2, 4.6.5, 4.6.7,
/// 4.7.5). Rust required at least one ink card. Randall Boggs - Envious Coworker (AFTER-HOURS
/// PROJECT: "While all cards in your inkwell are exerted, this character gets +2 ◊", 6.1.13.5),
/// Randall Boggs - Scary Smart (DEVIOUS PLAN: "At the end of your turn, if all cards in your
/// inkwell are exerted, gain 1 lore", 6.2.4), Sulley - Protective Monster (RILED UP: "While all
/// cards in your inkwell are exerted, this character gains Rush") and Mr. Big - Distribution
/// Magnate (ICE OUT: "At the end of your turn, if all cards in your inkwell are exerted, chosen
/// opposing character can't challenge until the start of your next turn"). A ready ink card makes
/// each false.
#[test]
fn cc1_all_cards_in_an_empty_inkwell_are_exerted() {
    let db = db();
    let envious = card(&db, "Randall Boggs - Envious Coworker");
    let scary = card(&db, "Randall Boggs - Scary Smart");
    let sulley = card(&db, "Sulley - Protective Monster");
    let big = card(&db, "Mr. Big - Distribution Magnate");
    let foe = card(&db, "Abuelita - Loving Grandmother");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for ready_ink in [0u8, 1] {
        let all_exerted = ready_ink == 0;

        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, ready_ink);
        let r = g.test_spawn(0, envious, false, false).unwrap();
        g.apply(Move::Quest(r));
        settle(&mut g);
        assert_eq!(player(&g, 0)["lore"], if all_exerted { 2 } else { 0 }, "Envious Coworker, {ready_ink} ready ink");

        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, ready_ink);
        g.test_spawn(0, scary, false, false).unwrap();
        g.apply(Move::EndTurn);
        settle(&mut g);
        assert_eq!(player(&g, 0)["lore"], if all_exerted { 1 } else { 0 }, "Scary Smart, {ready_ink} ready ink");

        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, ready_ink);
        let s = g.test_spawn(0, sulley, false, true).unwrap();
        let x = g.test_spawn(1, foe, true, false).unwrap();
        let rush = Move::Challenge { attacker: s, defender: x };
        assert_eq!(g.legal().as_slice().contains(&rush), all_exerted, "Sulley's Rush, {ready_ink} ready ink");

        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, ready_ink);
        g.test_spawn(0, big, false, false).unwrap();
        let mine = g.test_spawn(0, foe, true, false).unwrap();
        let theirs = g.test_spawn(1, foe, false, false).unwrap();
        g.apply(Move::EndTurn);
        settle(&mut g);
        assert_eq!(g.to_move(), 1);
        let challenge = Move::Challenge { attacker: theirs, defender: mine };
        assert_eq!(g.legal().as_slice().contains(&challenge), !all_exerted, "Mr. Big's ICE OUT, {ready_ink} ready ink");
    }
}

/// Randall Boggs - Scary Smart, DEVIOUS PLAN: "At the end of your turn, if all cards in your
/// inkwell are exerted, gain 1 lore." Minnie Mouse - Urban Visionary's ALL BY DESIGN ("At the end
/// of your turn, if this character is exerted, you may look at the cards in your inkwell and then
/// you may return one to your hand. If you do either, exert all cards in your inkwell.") resolves
/// first and returns the only ink card. DEVIOUS PLAN checks its "if" as it resolves (6.2.4): the
/// inkwell is empty, no card in it is ready, so the condition is true (RULES-DECISIONS section 13:
/// 6.1.15, 5.1.2.4, 5.1.1.1, 5.1.1.2) and Randall gains 1 lore.
#[test]
fn scary_smart_devious_plan_gains_lore_after_minnie_empties_the_inkwell() {
    let db = db();
    let minnie = card(&db, "Minnie Mouse - Urban Visionary");
    let scary = card(&db, "Randall Boggs - Scary Smart");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 1);
    g.test_spawn(0, minnie, true, false).unwrap();
    g.test_spawn(0, scary, false, false).unwrap();
    let hand = g.hand_len(0);
    g.apply(Move::EndTurn);
    // The bag holds ALL BY DESIGN and DEVIOUS PLAN; player 0 resolves ALL BY DESIGN first, looks
    // at the inkwell and returns its one card.
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "two abilities in the bag");
    g.apply(Move::Choose(0));
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "ALL BY DESIGN: look or not");
    g.apply(Move::Choose(1));
    assert_eq!(g.legal().as_slice(), &[Move::Decline, Move::Choose(0)], "ALL BY DESIGN: return one ink card or not");
    g.apply(Move::Choose(0));
    settle(&mut g);
    let p0 = player(&g, 0);
    assert_eq!(p0["ink"], 0, "the inkwell is empty");
    assert_eq!(g.hand_len(0), hand + 1, "the ink card went to the hand");
    assert_eq!(p0["lore"], 1, "DEVIOUS PLAN: an empty inkwell has no ready card");
}

/// Mr. Big - Distribution Magnate, ICE OUT: "At the end of your turn, if all cards in your inkwell
/// are exerted, chosen opposing character can't challenge until the start of your next turn." Mr.
/// Big is paid for with 2 ink drops, which pay ink costs (1.13.1.2) but aren't cards (1.13.2), so
/// the inkwell stays empty. At the end of the turn the "if" is checked as ICE OUT resolves (6.2.4):
/// no card in the inkwell is ready (RULES-DECISIONS section 13: 6.1.15, 5.1.2.4, 5.1.1.1,
/// 5.1.1.2), so the opposing character can't challenge during its player's turn.
#[test]
fn mr_big_ice_out_resolves_with_an_empty_inkwell() {
    let db = db();
    let big = card(&db, "Mr. Big - Distribution Magnate");
    let foe = card(&db, "Abuelita - Loving Grandmother");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[big], &[]], 0);
    g.test_drops(0, 2);
    let mine = g.test_spawn(0, foe, true, false).unwrap();
    let theirs = g.test_spawn(1, foe, false, false).unwrap();
    play(&mut g, big);
    settle(&mut g);
    let p0 = player(&g, 0);
    assert_eq!((p0["ink"].as_u64(), p0["drops"].as_u64()), (Some(0), Some(0)), "paid with the drops; no ink card");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 1);
    let challenge = Move::Challenge { attacker: theirs, defender: mine };
    assert!(!g.legal().as_slice().contains(&challenge), "ICE OUT: the chosen opposing character can't challenge");
}

/// Sulley - Protective Monster, RILED UP: "While all cards in your inkwell are exerted, this
/// character gains Rush. (They can challenge the turn they're played.)" Sulley is paid for with 3
/// ink drops, which pay ink costs (1.13.1.2) but aren't cards (1.13.2), so the inkwell stays empty
/// (FEARSOME GLARE, "you may exert all cards in your inkwell", has nothing to exert). No card in
/// the inkwell is ready (RULES-DECISIONS section 13: 6.1.15, 5.1.2.4, 5.1.1.1, 5.1.1.2), so RILED
/// UP applies (6.1.13.5) and Sulley can challenge the turn he is played.
#[test]
fn sulley_has_rush_the_turn_he_is_played_with_an_empty_inkwell() {
    let db = db();
    let sulley = card(&db, "Sulley - Protective Monster");
    let foe = card(&db, "Abuelita - Loving Grandmother");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sulley], &[]], 0);
    g.test_drops(0, 3);
    let x = g.test_spawn(1, foe, true, false).unwrap();
    play(&mut g, sulley);
    settle(&mut g);
    let s = slot_of(&g, sulley);
    assert!(g.test_drying(s), "played this turn");
    let p0 = player(&g, 0);
    assert_eq!((p0["ink"].as_u64(), p0["drops"].as_u64()), (Some(0), Some(0)), "paid with the drops; no ink card");
    let rush = Move::Challenge { attacker: s, defender: x };
    assert!(g.legal().as_slice().contains(&rush), "RILED UP: Sulley has Rush");
}
