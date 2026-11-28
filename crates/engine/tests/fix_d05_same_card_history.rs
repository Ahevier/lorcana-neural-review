//! Unit d05_same_card_history (issue D05, the case slot_reuse_history_and_floats left: two copies of
//! one card in one stack). "Another" refers to any card the ability doesn't originate from (rule
//! 6.1.6). Shift puts the Shift card "on top of another character you have in play with the same
//! name" (8.10.1), so the card under it is a different card from the Shift card even when both are
//! copies of the same card, and a play of that card earlier this turn is a play of another
//! character. The Shift card's own play is never "another" character's. Rules references are to
//! references/rules-2026-10.txt; card texts are the current ones in data/allCards.json (1.1.5).

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// Resolve pending choices by always taking the first legal move ("yes" to every "may").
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

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

fn board(g: &Game, p: usize) -> Vec<String> {
    let v: Value = g.summary()["players"][p]["board"].clone();
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

/// Cast `card` from the hand for its ink cost (the move must be legal).
fn play(g: &mut Game, card: u16) {
    let me = g.to_move();
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Cast { exerted: false } } if g.hand_card(me, *hand) == card))
        .expect("the card is playable for its ink cost");
    g.apply(m);
}

/// Shift `card` from the hand onto the character in `onto` (the move must be legal).
fn shift_onto(g: &mut Game, card: u16, onto: u8) {
    let me = g.to_move();
    let shift = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|mv| matches!(mv, Move::Play { hand, how: How::Shift { onto: o, .. } } if *o == onto && g.hand_card(me, *hand) == card))
        .expect("the card can shift onto that character");
    g.apply(shift);
}

/// Answer the pending decisions with the first legal move (it accepts a "may") until `m` is a
/// legal move. False when the game settles without ever offering `m`.
fn offered(g: &mut Game, m: Move) -> bool {
    for _ in 0..64 {
        if g.is_settled() {
            return false;
        }
        let moves = g.legal().as_slice().to_vec();
        if moves.contains(&m) {
            return true;
        }
        g.apply(moves[0]);
    }
    panic!("did not settle");
}

/// Judy Hopps - Always Vigilant, GOT YOU NOW: "When you play this character, if you played another
/// character this turn, you may banish chosen character with 5 ¤ or more." The first copy is cast
/// this turn (it is "played" once its cost is paid, 4.3.3); a second copy is then shifted onto it
/// (Shift 2: "put this card on top of another character you have in play with the same name",
/// 8.10.1). The first copy is a card GOT YOU NOW doesn't originate from (6.1.6), so the second
/// copy's GOT YOU NOW finds another character played this turn and may banish Willie the Giant -
/// Ghost of Christmas Present (7 ¤).
///
/// Was: the history rows matched the source by place, entry into play (a Shift keeps the base's)
/// and card id, and both copies have the same card id, so the first copy's play was left out with
/// the second copy's own, and GOT YOU NOW did nothing.
#[test]
fn d05_judy_always_vigilant_shifted_onto_a_copy_played_this_turn_counts_that_copy() {
    let db = db();
    let judy = card(&db, "Judy Hopps - Always Vigilant");
    let willie = card(&db, "Willie the Giant - Ghost of Christmas Present");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[judy, judy], &[]], 0);
    g.test_ink(0, 6); // 4 to cast the first copy, 2 for the second copy's Shift
    let big = g.test_spawn(1, willie, false, false).unwrap();

    // The first copy: no other character was played this turn, so its GOT YOU NOW does nothing.
    play(&mut g, judy);
    settle(&mut g);
    assert!(g.test_in_play(big), "the first copy's own play is not another character's (6.1.6)");
    let s = slot_of(&g, judy);

    // The second copy shifts onto the first (8.10.1).
    shift_onto(&mut g, judy, s);
    assert!(
        offered(&mut g, Move::Choose(big as u16)),
        "GOT YOU NOW (Judy Hopps - Always Vigilant): the copy under her was played this turn and is \
         another character (6.1.6, 8.10.1, 4.3.3), so she may banish Willie the Giant (7 ¤)"
    );
    g.apply(Move::Choose(big as u16));
    settle(&mut g);
    assert!(!g.test_in_play(big), "GOT YOU NOW banished Willie the Giant");
    assert_eq!(slot_of(&g, judy), s, "the second copy is on top of the first");
    assert!(
        board(&g, 0).iter().any(|b| b.starts_with("Judy Hopps - Always Vigilant|") && b.contains("|under1|")),
        "one card (the first copy) is under the second: {:?}",
        board(&g, 0)
    );
}

/// Control for the fix: the same Shift onto a Judy Hopps - Always Vigilant that was already in play
/// and was not played this turn. The only character played this turn is the Shift card itself, and
/// its own play is never "another" character's (6.1.6): GOT YOU NOW does nothing. (Passes on main;
/// it guards against a fix that counts every row of the stack.)
#[test]
fn d05_judy_always_vigilant_shifted_onto_a_copy_not_played_this_turn_does_nothing() {
    let db = db();
    let judy = card(&db, "Judy Hopps - Always Vigilant");
    let willie = card(&db, "Willie the Giant - Ghost of Christmas Present");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[judy], &[]], 0);
    g.test_ink(0, 2); // Shift 2
    let base = g.test_spawn(0, judy, false, false).unwrap();
    let big = g.test_spawn(1, willie, false, false).unwrap();

    shift_onto(&mut g, judy, base);
    assert!(
        !offered(&mut g, Move::Choose(big as u16)),
        "GOT YOU NOW (Judy Hopps - Always Vigilant): no character other than the Shift card was played \
         this turn (6.1.6), so it offers no banish"
    );
    settle(&mut g);
    assert!(g.test_in_play(big), "GOT YOU NOW did nothing: Willie the Giant is still in play");
    assert_eq!(slot_of(&g, judy), base, "the Shift card is on top of the copy that was in play");
}
