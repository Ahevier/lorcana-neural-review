//! Unit port-A37 (issue A37): Anna - Soothing Sister, UNUSUAL TRANSFORMATION ("If a card left a
//! player's discard this turn, this character gains Shift 0 ⬡."). The gained Shift is card text
//! (1.2.1) that applies while she is played from the hand (6.1.12); it applies while its
//! condition is true and not while it is false (6.1.16.2); a Shift is paid instead of the ink
//! cost, onto a character you have in play with the same name (8.10.1).
//! Rules references are to references/rules-2026-10.txt; card text is the cards' current text
//! (1.1.5).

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

fn names(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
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

fn board_has(g: &Game, p: usize, prefix: &str) -> bool {
    names(&player(g, p)["board"]).iter().any(|b| b.starts_with(prefix))
}

/// The Shift moves offered now (any hand card, any base).
fn shifts(g: &Game) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Play { how: How::Shift { .. }, .. })).collect()
}

/// Anna - Soothing Sister, UNUSUAL TRANSFORMATION: "If a card left a player's discard this turn,
/// this character gains Shift 0 ⬡." (rules 1.2.1, 6.1.16.2, 8.10.1; engine.py `shift_rule`). Her
/// `shift_option` static (lab.rs `push_static`, kind 15) was never read: no Shift at all (A37).
/// Hand-in-the-Box - Sid's Toy, SPRING-LOADED ("You may put a Toy character card from your
/// discard on the bottom of your deck to play this character for free.") makes a card leave the
/// discard. The branch's test (audit-rule-kinds eae736f), its doc quoting the current text.
#[test]
fn anna_soothing_sister_gains_shift_0_after_a_card_left_a_discard() {
    let db = db();
    let anna = card(&db, "Anna - Soothing Sister");
    let other = card(&db, "Anna - Braving the Storm");
    let toy = card(&db, "Hand-in-the-Box - Sid's Toy");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[anna, toy], &[]], 0);
    let base = g.test_spawn(0, other, false, false).unwrap();
    g.test_discard(0, toy);
    assert!(shifts(&g).is_empty(), "no card has left a discard this turn");
    // Hand-in-the-Box - Sid's Toy, SPRING-LOADED: a Toy card leaves the discard for the bottom of
    // the deck.
    let spring = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::PlayRule { zone: 0, index: 1, .. }))
        .expect("Hand-in-the-Box plays for free");
    g.apply(spring);
    settle(&mut g);
    assert_eq!(g.test_discard_len(0), 0, "the Toy left the discard");
    let s = shifts(&g);
    assert_eq!(s, vec![Move::Play { hand: 0, how: How::Shift { onto: base, exerted: false } }], "Shift 0 onto the Anna");
    g.apply(s[0]);
    settle(&mut g);
    assert!(board_has(&g, 0, "Anna - Soothing Sister|R|dry|dmg0|at:-|under1"), "{:?}", player(&g, 0)["board"]);
    assert_eq!(player(&g, 0)["ready_ink"], 0, "for 0");
}

/// Anna - Soothing Sister, UNUSUAL TRANSFORMATION: "If a card left a player's discard this turn,
/// this character gains Shift 0 ⬡." Rule 6.1.16.2: for "If [Condition], [Effect]", "while the
/// checked condition is true, the effect applies. While the checked condition is false, the
/// effect doesn't apply." So she has no Shift before any card left a discard this turn, and a card
/// that left one on an earlier turn doesn't count. "A player's discard" is any player's: a card
/// leaving the opponent's discard counts. Shift 0 is paid instead of her ink cost (8.10.1).
/// Anna - Little Sister, UNEXPECTED DISCOVERY ("When you play this character, you may put a card
/// from chosen player's discard on the bottom of their deck.") is the Anna she shifts onto and
/// the card that empties player 1's discard. On main the declined case and the next turn pass (no
/// Shift is ever offered); the accepted case fails.
#[test]
fn anna_soothing_sister_has_no_shift_until_a_card_left_a_discard_this_turn() {
    let db = db();
    let soothing = card(&db, "Anna - Soothing Sister");
    let little = card(&db, "Anna - Little Sister");
    let visions = card(&db, "Hen Wen's Visions");
    let deck = deck_of(visions);
    // Player 0 has 7 ink and plays Anna - Little Sister (2 ⬡) with Anna - Soothing Sister (5 ⬡)
    // in hand. Player 1's discard holds one card; player 0's is empty.
    let start = |accept: bool| -> (Game, u8) {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[soothing, little], &[]], 0);
        g.test_ink(0, 7);
        g.test_discard(1, visions);
        assert!(shifts(&g).is_empty(), "no Anna in play yet, and no card has left a discard");
        play(&mut g, little);
        // UNEXPECTED DISCOVERY: yes, chosen player 1, the card in their discard; or no.
        let script = if accept { vec![Move::Choose(1), Move::Choose(1), Move::Choose(0)] } else { vec![Move::Decline] };
        drive(&mut g, &script);
        let base = slot_of(&g, little);
        (g, base)
    };

    // Declined: an Anna is in play, but no card has left a discard this turn.
    let (g, _) = start(false);
    assert_eq!(g.test_discard_len(1), 1, "declined: player 1's card stays in their discard");
    assert!(shifts(&g).is_empty(), "no card has left a discard this turn: no Shift (6.1.16.2)");

    // Accepted: the card leaves player 1's discard ("a player's discard"), so she gains Shift 0.
    let (mut g, base) = start(true);
    assert_eq!(g.test_discard_len(1), 0, "the card left player 1's discard");
    let s = shifts(&g);
    assert_eq!(
        s,
        vec![Move::Play { hand: 0, how: How::Shift { onto: base, exerted: false } }],
        "a card left the opponent's discard this turn: Shift 0 onto Anna - Little Sister"
    );
    g.apply(s[0]);
    settle(&mut g);
    assert!(board_has(&g, 0, "Anna - Soothing Sister|R|new|dmg0|at:-|under1"), "{:?}", player(&g, 0)["board"]);
    assert_eq!(player(&g, 0)["ready_ink"], 5, "Shift 0 is paid instead of her 5 ⬡ (8.10.1)");

    // The card left the discard on player 0's previous turn, not this one: no Shift on their next
    // turn.
    let (mut g, _) = start(true);
    assert_eq!(shifts(&g).len(), 1, "this turn she has Shift 0");
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 0);
    assert_eq!(g.hand_card(0, 0), soothing, "she is still in hand");
    assert!(shifts(&g).is_empty(), "no card has left a discard this turn: no Shift (6.1.16.2)");
}
