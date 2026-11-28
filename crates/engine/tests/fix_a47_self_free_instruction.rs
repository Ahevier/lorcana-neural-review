//! Unit a47_self_free_instruction (known issue A47, found in passing): a card's own "play this for
//! free" rule is offered when a play instruction lets the card be played paying costs.
//!
//! Cards (rule 1.2.1; their current text, 1.1.5, in data/allCards.json):
//! - Hand-in-the-Box - Sid's Toy, SPRING-LOADED: "You may put a Toy character card from your
//!   discard on the bottom of your deck to play this character for free." (play rule 12)
//! - Pudge - Controls the Weather, GOOD FRIEND: "If you have a character named Lilo in play, you can
//!   play this character for free." Club Door, WELCOME BACK, SIR: "If you have a character named Fat
//!   Cat in play, you may play this card for free." Buzz's Arm, MISSING PIECE: "If a character named
//!   Buzz Lightyear was banished this turn, you may play this item for free." (play rule 2)
//! - Kristoff's Lute, MOMENT OF INSPIRATION: "⟳, 2 ⬡ — Reveal the top card of your deck. You may play
//!   it as if it were in your hand. Otherwise, put it in your discard."
//! - Dash Parr - Super Fast, FOLLOW ME!: "Whenever this character quests, you may reveal the top card
//!   of your deck. If you do, you may play it. Otherwise, put it into your discard. (You pay all
//!   costs.)"
//! - Rapunzel & Flynn Rider - Unlikely Pair, FRESH START: "During your turn, whenever you discard a
//!   character card, you may play that character from your discard. (You pay all costs.)"
//!
//! Rules references are to references/rules-2026-10.txt. None of these instructions says "for free".
//! The card is announced and revealed from its current zone (4.3.2.1), then its player "announces how
//! they intend to play the card, whether for its ink cost or an alternate cost. If multiple alternate
//! costs could apply, the player chooses one and ignores the others." (4.3.2.2; 1.5.5: "A player
//! chooses to pay an alternate cost during the process of playing a card."). "An ability or effect
//! that allows a player to play a card 'for free' is an alternate cost" (1.5.5.3): SPRING-LOADED, GOOD
//! FRIEND, WELCOME BACK, SIR and MISSING PIECE are the card's own (1.2.1). "(You pay all costs.)" is reminder text,
//! "only a memory aid" (1.1.7); only an instruction to play a card "for free" makes the player ignore
//! all costs and refuse every other alternate cost (6.1.7). A cost must be paid in full (1.5.3), "as
//! instructed by the card text" (4.3.2.4): SPRING-LOADED needs a Toy character card in the discard,
//! and its player chooses which one.
//!
//! Rust: lab_reveal.rs `pr_options` lists the card's paid plays (`legal_plays` on a copy with the card
//! in hand) and its FOOLS! Shifts, never its own `self_free` / `self_free_cost` play rules, and
//! `pr_execute` acts on a `cost` only for FOOLS! (play rule 13). So the instruction offered only the
//! decline (top of the deck) or nothing (FRESH START). Python offers them (play_rules.py
//! `_instruction_choices` -> `_card_self_free_options`; test_play_rules.py
//! `test_paid_top_retains_conditional_self_free_option`). The permission path was fixed by N2. Now
//! `pr_options` appends them after every other option (`cost` 0x80 | k for a plain rule, the paying
//! discard card's index for SPRING-LOADED), and `pr_execute` pays the cost card and plays the card for
//! free.
//!
//! Current behaviour, not a rules result (open question OQ-11, r10/open-questions.md): played from
//! the discard (FRESH START), Hand-in-the-Box's own card isn't offered as the Toy character card that
//! pays its SPRING-LOADED, as through a permission (fix_self_free_under_permission.rs). The top-of-deck
//! cases don't meet the question (the card being played isn't in the discard). The assertions that
//! depend on it say so.
//!
//! The tests don't pin how the ways are encoded (one option per Toy character card, or the card
//! chosen next): with one Toy character card in the discard both give one option; with two, every way
//! to finish is compared (`ends`).

use lorcana_engine::*;
use serde_json::Value;
use std::sync::Arc;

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

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

fn board_has(g: &Game, p: usize, prefix: &str) -> bool {
    names(&player(g, p)["board"]).iter().any(|b| b.starts_with(prefix))
}

fn legal(g: &Game) -> Vec<Move> {
    g.legal().as_slice().to_vec()
}

/// Apply `m` once it is checked to be legal.
fn step(g: &mut Game, m: Move) {
    let moves = legal(g);
    assert!(moves.contains(&m), "{m:?} isn't legal here: {moves:?}");
    g.apply(m);
}

/// Player 0's discard, sorted.
fn discard(g: &Game) -> Vec<String> {
    let mut d = names(&player(g, 0)["discard"]);
    d.sort();
    d
}

fn sorted(mut v: Vec<&str>) -> Vec<String> {
    v.sort();
    v.into_iter().map(String::from).collect()
}

/// The bottom card of player 0's deck (the summary lists the deck top first).
fn deck_bottom(g: &Game) -> String {
    names(&player(g, 0)["deck"]).last().cloned().unwrap_or_default()
}

/// Every way to finish from here, each move taken from `legal()`.
fn ends(g: &Game) -> Vec<Game> {
    let mut out = Vec::new();
    let mut open = vec![g.clone()];
    while let Some(h) = open.pop() {
        if h.is_settled() {
            out.push(h);
            continue;
        }
        assert!(open.len() + out.len() < 256, "too many ways");
        for m in h.legal().as_slice() {
            let mut n = h.clone();
            n.apply(*m);
            open.push(n);
        }
    }
    out
}

/// One end in words: whether `card` is in play, player 0's ready ink, the bottom card of the deck.
fn end_of(g: &Game, card: &str) -> String {
    let p0 = player(g, 0);
    let played = if board_has(g, 0, &format!("{card}|")) { "played" } else { "not played" };
    format!("{played}, {} ready ink, {} at the bottom", p0["ready_ink"], deck_bottom(g))
}

/// The distinct ends, sorted.
fn end_set(g: &Game, card: &str) -> Vec<String> {
    let mut v: Vec<String> = ends(g).iter().map(|h| end_of(h, card)).collect();
    v.sort();
    v.dedup();
    v
}

/// The deck: `top` on top of 40 actions (Hen Wen's Visions).
fn deck_with_top(top: u16, action: u16) -> Vec<u16> {
    let mut deck = vec![top];
    deck.extend(deck_of(action));
    deck
}

/// Kristoff's Lute (`lute` true: in play, ready, with 2 ink for its 2 ⬡ plus `extra_ink`) or Dash Parr
/// - Super Fast (in play, dry, with `extra_ink`) reveals the top card of player 0's deck; the game
/// waits on the play instruction's choice.
fn reveal_top(g: &mut Game, lute: bool, extra_ink: u8) {
    let db = db();
    if lute {
        g.test_ink(0, 2 + extra_ink);
        let l = g.test_spawn(0, card(&db, "Kristoff's Lute"), false, false).unwrap();
        let act = legal(g).into_iter().find(|m| matches!(m, Move::Activate { slot, .. } if *slot == l)).expect("the Lute");
        step(g, act);
    } else {
        if extra_ink > 0 {
            g.test_ink(0, extra_ink);
        }
        let d = g.test_spawn(0, card(&db, "Dash Parr - Super Fast"), false, false).unwrap();
        step(g, Move::Quest(d));
        // FOLLOW ME!: reveal (yes).
        step(g, Move::Choose(1));
    }
}

fn which(lute: bool) -> &'static str {
    if lute {
        "Kristoff's Lute"
    } else {
        "Dash Parr - Super Fast"
    }
}

/// Rapunzel & Flynn Rider - Unlikely Pair quests with `discarded` in hand, `in_play` in play, `pile` in
/// the discard and `ink` ready ink; CLEVER SWAP ("you may draw a card, then choose and discard a
/// card") draws and discards `discarded`, and FRESH START is accepted for it. The game waits on how to
/// play it, or is settled when there is no way.
fn fresh_start(db: &Arc<CardDb>, discarded: u16, in_play: &[u16], pile: &[u16], ink: u8) -> Game {
    let pair = card(db, "Rapunzel & Flynn Rider - Unlikely Pair");
    let deck = deck_of(card(db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[discarded], &[]], 0);
    g.test_ink(0, ink);
    let r = g.test_spawn(0, pair, false, false).unwrap();
    for k in in_play {
        g.test_spawn(0, *k, false, false).unwrap();
    }
    for k in pile {
        g.test_discard(0, *k);
    }
    step(&mut g, Move::Quest(r));
    // CLEVER SWAP: draw (yes), then discard `discarded` (hand index 0, before the card drawn).
    step(&mut g, Move::Choose(1));
    assert_eq!(g.hand_card(0, 0), discarded);
    step(&mut g, Move::Choose(0));
    // FRESH START for it: yes.
    step(&mut g, Move::Choose(1));
    g
}

/// Kristoff's Lute (its 2 ⬡ spent, no ink left) or Dash Parr - Super Fast's FOLLOW ME! (no ink)
/// reveals Hand-in-the-Box - Sid's Toy, with Mickey Mouse - True Friend (not a Toy), Rex - Protective
/// Dinosaur (a Toy character card) and an action in the discard. Its ink cost (2 ⬡) can't be paid;
/// SPRING-LOADED can (1.5.3), so it is offered beside the decline (4.3.2.1, 4.3.2.2, 1.5.5, 1.5.5.3,
/// 1.2.1; 6.1.7 doesn't apply: no "for free"), and it works: Rex goes to the bottom of the deck and
/// Hand-in-the-Box enters play for free; Mickey and the action stay in the discard. Rust offered only
/// the decline, and Hand-in-the-Box went to the discard.
#[test]
fn a47_lute_and_dash_parr_offer_spring_loaded_from_the_top_of_the_deck() {
    let db = db();
    let jack = card(&db, "Hand-in-the-Box - Sid's Toy");
    let rex = card(&db, "Rex - Protective Dinosaur");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let action = card(&db, "Hen Wen's Visions");
    for lute in [true, false] {
        let w = which(lute);
        let deck0 = deck_with_top(jack, action);
        let deck1 = deck_of(action);
        let mut g = Game::from_setup(db.clone(), [&deck0, &deck1], [&[], &[]], 0);
        for k in [mickey, rex, action] {
            g.test_discard(0, k);
        }
        reveal_top(&mut g, lute, 0);
        assert_eq!(player(&g, 0)["ready_ink"], 0, "{w}: no ink left");
        assert_eq!(
            legal(&g),
            vec![Move::Decline, Move::Choose(0)],
            "{w}: decline, or SPRING-LOADED paid with Rex, the one Toy character card in the discard (1.5.5.3, 4.3.2.2)"
        );
        step(&mut g, Move::Choose(0));
        settle(&mut g);
        let p0 = player(&g, 0);
        assert!(board_has(&g, 0, "Hand-in-the-Box - Sid's Toy|R|new|dmg0"), "{w}: played from the top of the deck: {:?}", p0["board"]);
        assert_eq!(p0["ready_ink"], 0, "{w}: for free");
        assert_eq!(deck_bottom(&g), "Rex - Protective Dinosaur", "{w}: Rex on the bottom of the deck");
        assert_eq!(names(&p0["deck"])[0], "Hen Wen's Visions", "{w}: Hand-in-the-Box left the top of the deck");
        assert_eq!(names(&p0["deck"]).len(), 41, "{w}: the 40 actions and Rex");
        assert_eq!(discard(&g), sorted(vec!["Hen Wen's Visions", "Mickey Mouse - True Friend"]), "{w}: Rex left the discard, nothing else moved");
    }
}

/// Kristoff's Lute reveals Hand-in-the-Box - Sid's Toy with 2 ink left after the Lute, Woody - Waiting
/// for a Friend and Rex - Protective Dinosaur (Toy character cards), Mickey Mouse - True Friend (not a
/// Toy) and an action in the discard. The player chooses how to pay (4.3.2.2, 1.5.5): its ink cost
/// (2 ⬡), or SPRING-LOADED with either Toy character card ("a Toy character card", paid as the card
/// says, 4.3.2.4), or declines. Every way to finish: declined (the card goes to the discard, 2 ink
/// left); paid (0 ink left); for free with Woody or with Rex at the bottom of the deck (2 ink left);
/// never Mickey or the action at the bottom. Rust offered the decline and the ink cost only.
#[test]
fn a47_lute_offers_spring_loaded_beside_the_ink_cost_paid_by_either_toy() {
    let db = db();
    let jack = card(&db, "Hand-in-the-Box - Sid's Toy");
    let rex = card(&db, "Rex - Protective Dinosaur");
    let woody = card(&db, "Woody - Waiting for a Friend");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let action = card(&db, "Hen Wen's Visions");
    let deck0 = deck_with_top(jack, action);
    let deck1 = deck_of(action);
    let mut g = Game::from_setup(db.clone(), [&deck0, &deck1], [&[], &[]], 0);
    for k in [woody, mickey, rex, action] {
        g.test_discard(0, k);
    }
    reveal_top(&mut g, true, 2);
    assert_eq!(player(&g, 0)["ready_ink"], 2);
    let got = end_set(&g, "Hand-in-the-Box - Sid's Toy");
    let want: Vec<String> = {
        let mut v = vec![
            "not played, 2 ready ink, Hen Wen's Visions at the bottom".to_string(),
            "played, 0 ready ink, Hen Wen's Visions at the bottom".to_string(),
            "played, 2 ready ink, Rex - Protective Dinosaur at the bottom".to_string(),
            "played, 2 ready ink, Woody - Waiting for a Friend at the bottom".to_string(),
        ];
        v.sort();
        v
    };
    assert_eq!(got, want, "decline, the ink cost, or SPRING-LOADED with Woody or with Rex (and nothing else)");
    for h in ends(&g) {
        if end_of(&h, "Hand-in-the-Box - Sid's Toy").starts_with("played, 2") {
            let d = discard(&h);
            assert_eq!(d.len(), 3, "one Toy character card left the discard: {d:?}");
            assert!(d.contains(&"Mickey Mouse - True Friend".to_string()) && d.contains(&"Hen Wen's Visions".to_string()), "{d:?}");
        }
    }
}

/// Kristoff's Lute (no ink left) or Dash Parr - Super Fast's FOLLOW ME! (no ink) reveals a card whose
/// own play-for-free rule has its condition met, with nothing in the discard: Pudge - Controls the
/// Weather with Lilo - Snow Artist in play (GOOD FRIEND), Club Door with Fat Cat - Criminal
/// Businessman in play (WELCOME BACK, SIR). Its ink cost can't be paid; its rule is an alternate cost
/// the player may announce (1.5.5.3, 4.3.2.2, 1.2.1): offered beside the decline, and the card enters
/// play for free. Rust offered only the decline.
#[test]
fn a47_lute_and_dash_parr_offer_good_friend_and_welcome_back_sir_from_the_top_of_the_deck() {
    let db = db();
    let action = card(&db, "Hen Wen's Visions");
    for (top, needed) in [
        ("Pudge - Controls the Weather", "Lilo - Snow Artist"),
        ("Club Door", "Fat Cat - Criminal Businessman"),
    ] {
        for lute in [true, false] {
            let w = which(lute);
            let deck0 = deck_with_top(card(&db, top), action);
            let deck1 = deck_of(action);
            let mut g = Game::from_setup(db.clone(), [&deck0, &deck1], [&[], &[]], 0);
            g.test_spawn(0, card(&db, needed), false, false).unwrap();
            reveal_top(&mut g, lute, 0);
            assert_eq!(player(&g, 0)["ready_ink"], 0, "{w}: no ink left");
            assert_eq!(legal(&g), vec![Move::Decline, Move::Choose(0)], "{w} reveals {top} with {needed} in play: decline, or its own free rule");
            step(&mut g, Move::Choose(0));
            settle(&mut g);
            let p0 = player(&g, 0);
            assert!(board_has(&g, 0, &format!("{top}|")), "{w}: {top} played: {:?}", p0["board"]);
            assert_eq!(p0["ready_ink"], 0, "{w}: for free");
            assert!(discard(&g).is_empty(), "{w}: {top} wasn't put into the discard: {:?}", p0["discard"]);
            assert_eq!(names(&p0["deck"]), vec!["Hen Wen's Visions".to_string(); 40], "{w}: it left the top of the deck, nothing else moved");
        }
    }
}

/// Kristoff's Lute (no ink left) or Dash Parr - Super Fast's FOLLOW ME! (no ink) reveals Buzz's Arm,
/// whose MISSING PIECE reads "If a character named Buzz Lightyear was banished this turn, you may play
/// this item for free." After Mickey Mouse - True Friend challenged and banished Buzz Lightyear -
/// Space Ranger this turn, the condition holds: its own free rule is an alternate cost the player may
/// announce (1.5.5.3, 4.3.2.2, 1.2.1), offered beside the decline, and Buzz's Arm enters play for
/// free. With no Buzz Lightyear banished it can't be used, and its 2 ⬡ can't be paid (1.5.3): only the
/// decline, and the item goes to the discard. Rust offered only the decline either way.
#[test]
fn a47_lute_and_dash_parr_offer_missing_piece_once_a_buzz_lightyear_was_banished() {
    let db = db();
    let arm = card(&db, "Buzz's Arm");
    let buzz = card(&db, "Buzz Lightyear - Space Ranger");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let action = card(&db, "Hen Wen's Visions");
    for banished in [true, false] {
        for lute in [true, false] {
            let w = which(lute);
            let deck0 = deck_with_top(arm, action);
            let deck1 = deck_of(action);
            let mut g = Game::from_setup(db.clone(), [&deck0, &deck1], [&[], &[]], 0);
            if banished {
                let m = g.test_spawn(0, mickey, false, false).unwrap();
                let b = g.test_spawn(1, buzz, true, false).unwrap();
                step(&mut g, Move::Challenge { attacker: m, defender: b });
                settle(&mut g);
                assert!(!board_has(&g, 1, "Buzz Lightyear - Space Ranger|"), "{w}: Buzz Lightyear was banished: {:?}", player(&g, 1)["board"]);
            }
            reveal_top(&mut g, lute, 0);
            assert_eq!(player(&g, 0)["ready_ink"], 0, "{w}: no ink left");
            if !banished {
                assert_eq!(legal(&g), vec![Move::Decline], "{w}: no Buzz Lightyear banished this turn, MISSING PIECE can't be used");
                step(&mut g, Move::Decline);
                settle(&mut g);
                assert!(discard(&g).contains(&"Buzz's Arm".to_string()), "{w}: Buzz's Arm went to the discard");
                continue;
            }
            assert_eq!(legal(&g), vec![Move::Decline, Move::Choose(0)], "{w} reveals Buzz's Arm, a Buzz Lightyear banished: decline, or MISSING PIECE");
            step(&mut g, Move::Choose(0));
            settle(&mut g);
            let p0 = player(&g, 0);
            assert!(board_has(&g, 0, "Buzz's Arm|"), "{w}: Buzz's Arm played: {:?}", p0["board"]);
            assert_eq!(p0["ready_ink"], 0, "{w}: for free");
            assert!(!discard(&g).contains(&"Buzz's Arm".to_string()), "{w}: Buzz's Arm wasn't put into the discard: {:?}", p0["discard"]);
            assert_eq!(names(&p0["deck"]), vec!["Hen Wen's Visions".to_string(); 40], "{w}: it left the top of the deck, nothing else moved");
        }
    }
}

/// FRESH START plays Hand-in-the-Box - Sid's Toy from the discard paying costs, with no ink and Rex -
/// Protective Dinosaur (a Toy character card) and an action in the discard: SPRING-LOADED is offered
/// (1.2.1, 4.3.2.1, 4.3.2.2, 1.5.5.3; 6.1.7 doesn't apply), and it works: Rex goes to the bottom of
/// the deck and Hand-in-the-Box enters play for free. Rust ended FRESH START with no choice. Every way
/// to finish is this one: Hand-in-the-Box's own card doesn't pay for itself (current behaviour, OQ-11,
/// not a rules result).
#[test]
fn a47_fresh_start_offers_spring_loaded_from_the_discard() {
    let db = db();
    let jack = card(&db, "Hand-in-the-Box - Sid's Toy");
    let rex = card(&db, "Rex - Protective Dinosaur");
    let action = card(&db, "Hen Wen's Visions");
    let g = fresh_start(&db, jack, &[], &[rex, action], 0);
    assert!(!g.is_settled(), "FRESH START offers SPRING-LOADED for Hand-in-the-Box: nothing was offered");
    assert_eq!(legal(&g), vec![Move::Choose(0)], "FRESH START's one way to play it: SPRING-LOADED paid with Rex");
    assert_eq!(
        end_set(&g, "Hand-in-the-Box - Sid's Toy"),
        vec!["played, 0 ready ink, Rex - Protective Dinosaur at the bottom".to_string()],
        "SPRING-LOADED paid with Rex, the only way (current behaviour, OQ-11: its own card doesn't pay)"
    );
    let mut g = g;
    step(&mut g, Move::Choose(0));
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Hand-in-the-Box - Sid's Toy|R|new|dmg0"), "played from the discard: {:?}", p0["board"]);
    assert_eq!(p0["ready_ink"], 0, "for free");
    assert_eq!(deck_bottom(&g), "Rex - Protective Dinosaur");
    assert_eq!(discard(&g), vec!["Hen Wen's Visions".to_string()], "Hand-in-the-Box and Rex left the discard");
}

/// FRESH START plays Pudge - Controls the Weather from the discard paying costs, with Lilo - Snow
/// Artist in play and no ink: GOOD FRIEND is offered (1.2.1, 4.3.2.2, 1.5.5.3) and Pudge enters play
/// for free. Rust ended FRESH START with no choice.
#[test]
fn a47_fresh_start_offers_good_friend_from_the_discard() {
    let db = db();
    let pudge = card(&db, "Pudge - Controls the Weather");
    let lilo = card(&db, "Lilo - Snow Artist");
    let mut g = fresh_start(&db, pudge, &[lilo], &[], 0);
    assert!(!g.is_settled(), "FRESH START offers GOOD FRIEND for Pudge: nothing was offered");
    assert_eq!(legal(&g), vec![Move::Choose(0)], "FRESH START's one way to play Pudge: GOOD FRIEND");
    step(&mut g, Move::Choose(0));
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Pudge - Controls the Weather|R|new|dmg0"), "played from the discard: {:?}", p0["board"]);
    assert_eq!(p0["ready_ink"], 0, "for free");
    assert!(discard(&g).is_empty(), "Pudge left the discard: {:?}", p0["discard"]);
}

/// Controls, unchanged by the fix (they pass before and after it).
/// - Not payable (1.5.3: "If a card's cost can't be paid in its entirety, then the card can't be
///   played."): Kristoff's Lute (no ink left) reveals Hand-in-the-Box - Sid's Toy with only Mickey
///   Mouse - True Friend (not a Toy) and an action in the discard, or Pudge - Controls the Weather
///   with no character named Lilo in play: only the decline; declined, the card goes to the discard.
/// - FRESH START for Hand-in-the-Box with no other Toy character card in the discard and no ink:
///   nothing is offered. Current behaviour (open question OQ-11, not a rules result): its own card,
///   in the discard, isn't counted.
/// - A "for free" instruction (6.1.7: "the player ignores all costs and can't choose to play that card
///   by paying any other alternate cost"): Lilo - Rock Star, I'LL COUNT YOU IN ("Whenever this
///   character quests, you may play a character with cost 2 or less from your discard for free.")
///   with Pudge, Hand-in-the-Box and Babyhead - Leader of Sid's Toys (a Toy character card, cost 4)
///   in the discard. Lilo - Rock Star is named Lilo, so GOOD FRIEND's condition holds, and Babyhead
///   could pay SPRING-LOADED; still each card is played one way only, the instruction's, and every
///   way to finish leaves Babyhead in the discard and the deck as it was.
#[test]
fn a47_controls_not_payable_or_a_for_free_instruction_offer_nothing_more() {
    let db = db();
    let jack = card(&db, "Hand-in-the-Box - Sid's Toy");
    let pudge = card(&db, "Pudge - Controls the Weather");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let rock = card(&db, "Lilo - Rock Star");
    let action = card(&db, "Hen Wen's Visions");

    for (top, name) in [(jack, "Hand-in-the-Box - Sid's Toy"), (pudge, "Pudge - Controls the Weather")] {
        let deck0 = deck_with_top(top, action);
        let deck1 = deck_of(action);
        let mut g = Game::from_setup(db.clone(), [&deck0, &deck1], [&[], &[]], 0);
        g.test_spawn(0, mickey, false, false).unwrap();
        for k in [mickey, action] {
            g.test_discard(0, k);
        }
        reveal_top(&mut g, true, 0);
        assert_eq!(legal(&g), vec![Move::Decline], "{name}: its free rule can't be used, its ink cost can't be paid");
        step(&mut g, Move::Decline);
        settle(&mut g);
        assert!(discard(&g).contains(&name.to_string()), "{name} went to the discard");
        assert_eq!(names(&player(&g, 0)["deck"]), vec!["Hen Wen's Visions".to_string(); 40]);
    }

    let g = fresh_start(&db, jack, &[], &[mickey, action], 0);
    assert!(g.is_settled(), "current behaviour (OQ-11): no other Toy character card, nothing to play it with: {:?}", legal(&g));
    assert!(discard(&g).contains(&"Hand-in-the-Box - Sid's Toy".to_string()));

    let deck = deck_of(action);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let l = g.test_spawn(0, rock, false, false).unwrap();
    for k in [pudge, jack, babyhead] {
        g.test_discard(0, k);
    }
    step(&mut g, Move::Quest(l));
    let all = ends(&g);
    let with = |name: &str| all.iter().filter(|h| board_has(h, 0, &format!("{name}|"))).count();
    assert_eq!(with("Pudge - Controls the Weather"), 1, "Pudge is played one way only, for free (no GOOD FRIEND beside it)");
    assert_eq!(with("Hand-in-the-Box - Sid's Toy"), 1, "Hand-in-the-Box is played one way only, for free (no SPRING-LOADED beside it)");
    for h in &all {
        let p0 = player(h, 0);
        assert!(discard(h).contains(&"Babyhead - Leader of Sid's Toys".to_string()), "Babyhead stays: {p0:?}");
        assert_eq!(names(&p0["deck"]), vec!["Hen Wen's Visions".to_string(); 40], "nothing put on the bottom: {p0:?}");
        assert_eq!(p0["ready_ink"], 0);
    }
}
