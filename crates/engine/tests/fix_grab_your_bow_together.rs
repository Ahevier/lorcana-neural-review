//! Unit grab_your_bow_together (known issue A41; F04 is its lockstep footprint): the characters one
//! effect banishes leave play together, and each one's "whenever ... is banished" ability sees the
//! others. Rules references are to references/rules-2026-10.txt; the cards' current text governs
//! (1.1.5).
//!
//! - 7.4.3: "Whenever 1 or more cards would leave play, they first check whether any abilities would
//!   trigger from them and/or others leaving play with them. The triggered abilities 'see' the other
//!   cards leaving the Play zone along with the source card of the triggered ability." Its example:
//!   Lyle Tiberius Rourke - Cunning Mercenary, banished by Be Prepared, triggers once for each
//!   character banished along with him.
//! - 6.7.2.3: the player performs the effect's instructions "in full and in the order written".
//!   "Banish up to 2 chosen characters" is one instruction, performed on both chosen characters at
//!   once.
//!
//! Grab Your Bow: "Banish up to 2 chosen characters with 2 ¤ or less." `lab_choose` ran the inner
//! banish once per chosen slot, in ascending slot order, so a listener on the lower slot had left
//! play before the higher slot was banished and never saw it. Each listener test runs in both slot
//! orders: the one with the listener at the lower slot failed before the fix, the other passed by the
//! accident of the order.

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// Resolve pending choices: each scripted move when it is offered, in order; otherwise the first
/// legal move. Every scripted move must have been used.
fn drive(g: &mut Game, script: &[Move]) {
    let mut k = 0;
    for _ in 0..96 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        if k < script.len() && moves.contains(&script[k]) {
            g.apply(script[k]);
            k += 1;
        } else {
            g.apply(moves[0]);
        }
    }
    assert!(g.is_settled(), "did not settle");
    assert_eq!(k, script.len(), "a scripted choice was never offered");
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

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn deck_len(g: &Game, p: usize) -> usize {
    player(g, p)["deck"].as_array().unwrap().len()
}

/// Cast Grab Your Bow (paid) and choose `chosen`, in ascending slot order (the canonical order of
/// `required_group_choices`); fewer than two finish the choice with `Decline`.
fn cast_bow(g: &mut Game, bow: u16, chosen: &[u8]) {
    let mut slots = chosen.to_vec();
    slots.sort();
    let mut script: Vec<Move> = slots.iter().map(|s| Move::Choose(*s as u16)).collect();
    if slots.len() < 2 {
        script.push(Move::Decline);
    }
    play(g, bow);
    drive(g, &script);
}

/// Cruella De Vil - Style Icon, OUT OF SEASON: "Once during your turn, whenever a character with cost
/// 2 or less is banished, put the top card of your deck into your inkwell facedown and exerted."
/// Grab Your Bow, cast on her player's turn, chooses Cruella (2 ¤) and an opposing Woody - Waiting
/// for a Friend (cost 1; 1 ¤ under INSULTING REMARK). They leave play together (7.4.3, 6.7.2.3), so
/// OUT OF SEASON sees Woody leave and puts 1 card into her player's inkwell, exerted. Cruella costs 3:
/// her own banishment doesn't trigger it. With Cruella at the lower slot she was banished first and
/// alone, and the inkwell stayed at 5 (corpus-r2/c00190).
#[test]
fn cruella_out_of_season_sees_the_character_banished_with_her() {
    let db = db();
    let bow = card(&db, "Grab Your Bow");
    let cruella = card(&db, "Cruella De Vil - Style Icon");
    let woody = card(&db, "Woody - Waiting for a Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for cruella_first in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[bow], &[]], 0);
        g.test_ink(0, 5);
        let (c, w) = if cruella_first {
            let c = g.test_spawn(0, cruella, false, false).unwrap();
            (c, g.test_spawn(1, woody, false, false).unwrap())
        } else {
            let w = g.test_spawn(1, woody, false, false).unwrap();
            (g.test_spawn(0, cruella, false, false).unwrap(), w)
        };
        assert_eq!(c < w, cruella_first);
        let deck_before = deck_len(&g, 0);
        cast_bow(&mut g, bow, &[c, w]);
        assert!(!g.test_in_play(c) && !g.test_in_play(w), "both banished (cruella_first {cruella_first})");
        let p0 = player(&g, 0);
        assert_eq!(p0["ink"], 6, "OUT OF SEASON saw Woody banished with Cruella, 7.4.3 (cruella_first {cruella_first})");
        assert_eq!(p0["ready_ink"], 0, "the ink card is exerted (cruella_first {cruella_first})");
        assert_eq!(deck_len(&g, 0), deck_before - 1, "the top card of her deck (cruella_first {cruella_first})");
    }
}

/// OUT OF SEASON's "once" (6.1.13.2: "The ability checks to see if it has fully resolved previously.
/// If it has, it resolves with no effect"): with Cruella De Vil - Style Icon staying in play while
/// Grab Your Bow banishes two cost-1 characters together, it triggers for each and still puts only
/// one card into the inkwell.
#[test]
fn cruella_out_of_season_once_with_two_banished_together() {
    let db = db();
    let bow = card(&db, "Grab Your Bow");
    let cruella = card(&db, "Cruella De Vil - Style Icon");
    let woody = card(&db, "Woody - Waiting for a Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[bow], &[]], 0);
    g.test_ink(0, 5);
    let c = g.test_spawn(0, cruella, false, false).unwrap();
    let a = g.test_spawn(0, woody, false, false).unwrap();
    let b = g.test_spawn(1, woody, false, false).unwrap();
    let deck_before = deck_len(&g, 0);
    cast_bow(&mut g, bow, &[a, b]);
    assert!(g.test_in_play(c) && !g.test_in_play(a) && !g.test_in_play(b));
    assert_eq!(player(&g, 0)["ink"], 6, "once: one ink card");
    assert_eq!(deck_len(&g, 0), deck_before - 1);
}

/// Babyhead - Leader of Sid's Toys, REPLACEMENT PARTS: "During your turn, whenever one of your other
/// characters is banished, draw a card." Startle ("Chosen character gets -3 ¤ this turn") cuts his
/// 3 ¤ to 0 (TIGHTEN THE BOLTS, which Startle's 1 ⬡ triggers, gives the opposing character its +2 ¤),
/// so Grab Your Bow can choose him with his player's Woody - Waiting for a Friend. They leave play
/// together (7.4.3, 6.7.2.3): REPLACEMENT PARTS sees Woody leave and draws 1 card. With Babyhead at
/// the lower slot he was banished first and alone, and drew nothing.
#[test]
fn babyhead_replacement_parts_draws_for_the_character_banished_with_him() {
    let db = db();
    let bow = card(&db, "Grab Your Bow");
    let startle = card(&db, "Startle");
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let woody = card(&db, "Woody - Waiting for a Friend");
    let filler = card(&db, "Dr. Sara Bellum - Head of Research");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for babyhead_first in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[startle, bow], &[]], 0);
        g.test_ink(0, 6);
        let (h, w) = if babyhead_first {
            let h = g.test_spawn(0, babyhead, false, false).unwrap();
            (h, g.test_spawn(0, woody, false, false).unwrap())
        } else {
            let w = g.test_spawn(0, woody, false, false).unwrap();
            (g.test_spawn(0, babyhead, false, false).unwrap(), w)
        };
        let foe = g.test_spawn(1, filler, false, false).unwrap();
        assert_eq!(h < w, babyhead_first);
        play(&mut g, startle);
        drive(&mut g, &[Move::Choose(h as u16), Move::Choose(foe as u16)]);
        assert_eq!(g.test_strength(h), 0, "Startle: 3 - 3 (babyhead_first {babyhead_first})");
        assert_eq!(g.hand_len(0), 1, "Grab Your Bow is left (babyhead_first {babyhead_first})");
        let deck_before = deck_len(&g, 0);
        cast_bow(&mut g, bow, &[h, w]);
        assert!(!g.test_in_play(h) && !g.test_in_play(w), "both banished (babyhead_first {babyhead_first})");
        assert_eq!(g.hand_len(0), 1, "REPLACEMENT PARTS saw Woody banished with Babyhead, 7.4.3 (babyhead_first {babyhead_first})");
        assert_eq!(deck_len(&g, 0), deck_before - 1, "one card drawn (babyhead_first {babyhead_first})");
    }
}

/// Control: Grab Your Bow choosing two characters with no banish listener banishes both; choosing one
/// banishes it; choosing none ("up to", 6.1.3) banishes nothing. Cruella De Vil - Style Icon, not
/// chosen, is on the opposing side: OUT OF SEASON is for her player's turn only.
#[test]
fn grab_your_bow_without_listeners_banishes_what_it_chose() {
    let db = db();
    let bow = card(&db, "Grab Your Bow");
    let cruella = card(&db, "Cruella De Vil - Style Icon");
    let woody = card(&db, "Woody - Waiting for a Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for chosen in [2usize, 1, 0] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[bow], &[]], 0);
        g.test_ink(0, 5);
        let a = g.test_spawn(0, woody, false, false).unwrap();
        let b = g.test_spawn(1, woody, false, false).unwrap();
        let c = g.test_spawn(1, cruella, false, false).unwrap();
        let woodies = [a, b];
        cast_bow(&mut g, bow, &woodies[..chosen]);
        for (k, s) in woodies.iter().enumerate() {
            assert_eq!(g.test_in_play(*s), k >= chosen, "chosen {chosen}: Woody {k}");
        }
        assert!(g.test_in_play(c), "Cruella was not chosen");
        assert_eq!(player(&g, 1)["ink"], 0, "OUT OF SEASON: not her player's turn");
        let discarded = g.test_discard_len(0) + g.test_discard_len(1);
        assert_eq!(discarded as usize, chosen + 1, "the chosen Woodies and Grab Your Bow (chosen {chosen})");
    }
}
