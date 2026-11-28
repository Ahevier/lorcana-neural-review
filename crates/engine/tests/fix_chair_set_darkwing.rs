//! Unit chair_set_darkwing (known issue A26). Darkwing's Chair Set, SUDDEN SPIN: "⟳, Banish this
//! item — Remove up to 2 damage from chosen character. If a character named Darkwing Duck is
//! chosen, remove up to 4 damage instead." The card text governs (1.2.1). "Instead" makes it a
//! replacement effect (6.5.1.1), checked on the chosen character as the effect resolves (6.5.3):
//! with a Darkwing Duck chosen, any amount from 0 to 4 may be removed ("'Up to' includes 0 as a
//! legal choice", 6.1.3), never more than the damage there. A name is the name line, never the
//! version (5.2.6), and a character with an ampersand also has each singular name (5.2.6.1):
//! Darkwing Duck & Launchpad - St. Canard's Finest is a character named Darkwing Duck. The
//! compiled heal carries the 4 as `name_amount`, which the Rust engine didn't read, so a Darkwing
//! Duck was offered at most 2 (the Python engine's `healing_maximum` reads it). Rules references
//! are to references/rules-2026-10.txt.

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

/// Player 0's turn with Darkwing's Chair Set in play and `character` there with `damage`, beside
/// an undamaged opposing character (so the target is a real choice). Returns the game, the Chair
/// Set's slot and the character's slot.
fn chair_set_and(character: &str, damage: u8) -> (Game, u8, u8) {
    let db = db();
    let chair = card(&db, "Darkwing's Chair Set");
    let who = card(&db, character);
    let other = card(&db, "Prince Charming - Searching for Answers");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let c = g.test_spawn(0, chair, false, false).unwrap();
    let t = g.test_spawn(0, who, false, false).unwrap();
    g.test_spawn(1, other, false, false).unwrap();
    g.test_damage(t, damage);
    (g, c, t)
}

/// Uses SUDDEN SPIN, chooses `target`, and returns the moves of the decision that follows: the
/// amount to remove. The game is left at that decision.
fn sudden_spin_on(g: &mut Game, chair: u8, target: u8) -> Vec<Move> {
    let spin = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Activate { slot, .. } if *slot == chair))
        .expect("SUDDEN SPIN can be used");
    g.apply(spin);
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.contains(&Move::Choose(target as u16)), "the character is chosen first: {moves:?}");
    g.apply(Move::Choose(target as u16));
    g.legal().as_slice().to_vec()
}

/// The moves "remove 0", "remove 1", …, "remove `n`".
fn up_to(n: u16) -> Vec<Move> {
    (0..=n).map(Move::Choose).collect()
}

/// Darkwing Duck - Darkwarrior is a character named Darkwing Duck (5.2.6: the name line, not the
/// version), so with him chosen the replacement applies (6.5.1.1): any amount from 0 to 4 (6.1.3),
/// and taking 4 removes all 4 of his damage. The Rust engine offered 0 to 2.
#[test]
fn chair_set_removes_up_to_4_from_darkwing_duck_darkwarrior() {
    let (mut g, chair, darkwing) = chair_set_and("Darkwing Duck - Darkwarrior", 4);
    let amounts = sudden_spin_on(&mut g, chair, darkwing);
    assert_eq!(amounts, up_to(4), "a Darkwing Duck is chosen: up to 4 instead of up to 2");
    g.apply(Move::Choose(4));
    settle(&mut g);
    assert_eq!(g.test_damage_of(darkwing), 0, "all 4 damage removed");
    assert!(!g.test_in_play(chair), "the Chair Set was banished to pay for it");
}

/// Darkwing Duck & Launchpad - St. Canard's Finest has an ampersand between two names, so he is
/// also a character named Darkwing Duck (5.2.6.1: "the specified name must exactly match one of the
/// names on the card"; 5.2.6.2): up to 4 (6.5.1.1, 6.1.3). The Rust engine offered 0 to 2.
#[test]
fn chair_set_removes_up_to_4_from_darkwing_duck_and_launchpad() {
    let (mut g, chair, duo) = chair_set_and("Darkwing Duck & Launchpad - St. Canard's Finest", 4);
    let amounts = sudden_spin_on(&mut g, chair, duo);
    assert_eq!(amounts, up_to(4), "Darkwing Duck is one of his names: up to 4");
    g.apply(Move::Choose(3));
    settle(&mut g);
    assert_eq!(g.test_damage_of(duo), 1, "3 of his 4 damage removed");
}

/// Controls (they pass before and after the fix). A character not named Darkwing Duck (Prince
/// Charming - Searching for Answers) keeps the printed "up to 2" (1.2.1): 0 to 2 with 4 damage. A
/// Darkwing Duck with 1 damage (Darkwing Duck - Crime Fighter) is offered 0 to 1: the damage
/// counters there are all that can be removed (1.9.2.3).
#[test]
fn chair_set_keeps_up_to_2_for_other_names_and_never_exceeds_the_damage() {
    let (mut g, chair, prince) = chair_set_and("Prince Charming - Searching for Answers", 4);
    let amounts = sudden_spin_on(&mut g, chair, prince);
    assert_eq!(amounts, up_to(2), "not a Darkwing Duck: up to 2");
    g.apply(Move::Choose(2));
    settle(&mut g);
    assert_eq!(g.test_damage_of(prince), 2, "2 of 4 removed");

    let (mut g, chair, darkwing) = chair_set_and("Darkwing Duck - Crime Fighter", 1);
    let amounts = sudden_spin_on(&mut g, chair, darkwing);
    assert_eq!(amounts, up_to(1), "only 1 damage to remove");
}
