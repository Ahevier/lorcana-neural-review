//! "[A]. If you do, [B]" after an [A] that moved no card, and Aladdin & Genie - Mischievous Pals'
//! "in any order" (known issues A05, A06, A07; A07's lockstep footprint is F02).
//!
//! Rule 6.1.1: "If an ability has an effect that has yet to fully resolve, such as one that didn't
//! happen or resolved with no effect, that ability isn't fully resolved." Rule 6.1.5.1: in "[A].
//! If you do, [B]," "[A] is required as a part of the resolving effect. … If [A] can't be
//! completely performed, the effect can't continue in sequence." Its Example B: "If the player
//! chooses not to do [A] or is unable to do part of [A] for any reason, they don't draw".
//! - Decision 2 (docs/RULES-DECISIONS.md section 6): with no card under Graveyard of Christmas
//!   Future - Lonely Resting Place, "put all cards from under this location into your hand" moves
//!   no card, so [A] didn't happen and "If you do, banish this location" doesn't follow.
//! - Decision 10 (section 14): Aladdin & Genie putting 0 cards on the bottom moves no card, so [A]
//!   wasn't done and "draw that number of cards plus 1" doesn't happen.
//! - The glossary's one exception, "discard" (verb): "If a player is instructed by the text of an
//!   ability or effect to discard their hand, the player can choose to discard a hand that has 0
//!   cards in it." Hercules - Young Rescuer with an empty hand still returns a card.
//! - "on the bottom of your deck in any order" (the card text, 1.2.1; 7.2.3's example: "The player
//!   can freely order and mix the individual stacks of cards around before placing them on the
//!   bottom of the deck"): every order of every set of cards put on the bottom can be reached.
//!
//! Rules references are to references/rules-2026-10.txt.

use lorcana_engine::*;
use serde_json::Value;
use std::collections::BTreeSet;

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

fn legal(g: &Game) -> Vec<Move> {
    g.legal().as_slice().to_vec()
}

/// Apply `m` after checking that it is offered (`Game::apply` doesn't check legality).
fn take(g: &mut Game, m: Move) {
    assert!(legal(g).contains(&m), "{m:?} is offered; legal: {:?}", legal(g));
    g.apply(m);
}

const GRAVEYARD: &str = "Graveyard of Christmas Future - Lonely Resting Place";
const PALS: &str = "Aladdin & Genie - Mischievous Pals";
const PEDRO: &str = "Pedro Madrigal - Family Patriarch";
const MICKEY: &str = "Mickey Mouse - True Friend";
const LANTERN: &str = "Lantern";
const FILLER: &str = "Hen Wen's Visions";

/// Graveyard of Christmas Future in play for player 0 with the top `under` cards of `deck` under
/// it, played to the start of player 0's next turn, where ANOTHER CHANCE asks its "may".
fn graveyard_at_turn_start(deck: &[u16], under: u8) -> Game {
    let db = db();
    let graveyard = card(&db, GRAVEYARD);
    let filler = deck_of(card(&db, FILLER));
    let mut g = Game::from_setup(db.clone(), [deck, &filler], [&[], &[]], 0);
    let slot = g.test_spawn(0, graveyard, false, false).unwrap();
    g.test_put_under(slot, under);
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    assert_eq!(legal(&g), vec![Move::Choose(1), Move::Decline], "ANOTHER CHANCE's \"may\" is asked");
    g
}

/// Graveyard of Christmas Future - Lonely Resting Place, ANOTHER CHANCE: "At the start of your
/// turn, you may put all cards from under this location into your hand. If you do, banish this
/// location." Decision 2 (6.1.1, 6.1.5.1): accepted with no card under it, [A] moves no card, so
/// the location is not banished. With cards under it, they go to the hand and it is banished.
#[test]
fn graveyard_of_christmas_future_with_nothing_under_it_is_not_banished() {
    let db = db();
    let filler = card(&db, FILLER);
    let mut g = graveyard_at_turn_start(&deck_of(filler), 0);
    take(&mut g, Move::Choose(1));
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, GRAVEYARD), "no card moved, so it is not banished: {:?}", names(&p0["board"]));
    assert!(names(&p0["discard"]).is_empty(), "{:?}", names(&p0["discard"]));
    assert_eq!(names(&p0["hand"]), [FILLER.to_string()], "only the draw step's card");

    let (pedro, mickey) = (card(&db, PEDRO), card(&db, MICKEY));
    let mut deck = vec![pedro, mickey];
    deck.extend(deck_of(filler));
    let mut g = graveyard_at_turn_start(&deck, 2);
    take(&mut g, Move::Choose(1));
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(!board_has(&g, 0, GRAVEYARD), "two cards moved, so it is banished");
    assert_eq!(names(&p0["discard"]), [GRAVEYARD.to_string()]);
    let mut hand = names(&p0["hand"]);
    hand.sort();
    assert_eq!(hand, [FILLER.to_string(), MICKEY.to_string(), PEDRO.to_string()], "both cards from under it, and the draw");
}

/// Aladdin & Genie - Mischievous Pals in player 0's hand with `others`, played, its SLEIGHT OF
/// HAND waiting for its "may".
fn pals_played(others: &[&str]) -> Game {
    let db = db();
    let pals = card(&db, PALS);
    let mut hand = vec![pals];
    hand.extend(others.iter().map(|n| card(&db, n)));
    let filler = deck_of(card(&db, FILLER));
    let mut g = Game::from_setup(db.clone(), [&filler, &filler], [&hand, &[]], 0);
    g.test_ink(0, 5);
    play(&mut g, pals);
    assert_eq!(legal(&g), vec![Move::Choose(1), Move::Decline], "SLEIGHT OF HAND's \"may\" is asked");
    g
}

/// Aladdin & Genie - Mischievous Pals, SLEIGHT OF HAND: "When you play this character, you may
/// put any number of cards from your hand on the bottom of your deck in any order. If you do, draw
/// that number of cards plus 1." Decision 10 (6.1.1, 6.1.5.1 and its Example B): accepting and
/// putting 0 cards on the bottom isn't doing [A], so nothing is drawn, as when the "may" is
/// declined (6.1.4). Putting 2 draws 3.
#[test]
fn aladdin_and_genie_putting_no_card_on_the_bottom_draws_nothing() {
    let mut g = pals_played(&[PEDRO, MICKEY]);
    let deck = g.deck_len(0);
    take(&mut g, Move::Choose(1));
    take(&mut g, Move::Decline);
    assert!(g.is_settled());
    assert_eq!((g.hand_len(0), g.deck_len(0)), (2, deck), "0 cards put on the bottom: no draw");

    let mut g = pals_played(&[PEDRO, MICKEY]);
    take(&mut g, Move::Choose(1));
    take(&mut g, Move::Choose(0));
    take(&mut g, Move::Choose(0));
    take(&mut g, Move::Decline);
    assert!(g.is_settled());
    assert_eq!((g.hand_len(0), g.deck_len(0)), (3, deck + 2 - 3), "2 put on the bottom, 3 drawn");

    let mut g = pals_played(&[PEDRO, MICKEY]);
    take(&mut g, Move::Decline);
    assert!(g.is_settled());
    assert_eq!((g.hand_len(0), g.deck_len(0)), (2, deck), "declined: no draw");
}

/// Every end of SLEIGHT OF HAND reachable from `g`: the cards that aren't the filler, in deck
/// order (the cards put on the bottom, top to bottom), with the hand and deck sizes after it.
fn bottom_orders(g: &Game, out: &mut Vec<(Vec<String>, u8, u8)>) {
    if g.is_settled() {
        let deck = names(&player(g, 0)["deck"]);
        let bottom: Vec<String> = deck.into_iter().filter(|n| n != FILLER).collect();
        out.push((bottom, g.hand_len(0), g.deck_len(0)));
        return;
    }
    for m in legal(g) {
        let mut next = g.clone();
        next.apply(m);
        bottom_orders(&next, out);
    }
}

/// Aladdin & Genie - Mischievous Pals puts the chosen cards "on the bottom of your deck in any
/// order" (1.2.1; 7.2.3's example: the player "can freely order and mix" the cards "before placing
/// them on the bottom of the deck"). With three different cards in hand, all 16 sequences can be
/// reached: none, each of the 3 cards, the 6 ordered pairs and the 6 orders of all three. Each
/// draws that number plus 1, and none after 0 (decision 10). Rust offered the bottom picks only in
/// hand order from the last card put, so 8 sequences.
#[test]
fn aladdin_and_genie_puts_the_cards_on_the_bottom_in_any_order() {
    let mut g = pals_played(&[PEDRO, MICKEY, LANTERN]);
    let deck = g.deck_len(0);
    take(&mut g, Move::Choose(1));
    let mut ends = Vec::new();
    bottom_orders(&g, &mut ends);
    let cards = [PEDRO, MICKEY, LANTERN].map(String::from);
    let mut want: BTreeSet<Vec<String>> = BTreeSet::new();
    want.insert(Vec::new());
    for a in &cards {
        want.insert(vec![a.clone()]);
        for b in cards.iter().filter(|b| *b != a) {
            want.insert(vec![a.clone(), b.clone()]);
            for c in cards.iter().filter(|c| *c != a && *c != b) {
                want.insert(vec![a.clone(), b.clone(), c.clone()]);
            }
        }
    }
    assert_eq!(want.len(), 16);
    let got: BTreeSet<Vec<String>> = ends.iter().map(|(bottom, _, _)| bottom.clone()).collect();
    assert_eq!(got, want, "every order of every set of cards");
    assert_eq!(ends.len(), 16, "each sequence once");
    for (bottom, hand, deck_after) in &ends {
        let k = bottom.len() as u8;
        if k == 0 {
            assert_eq!((*hand, *deck_after), (3, deck), "none put on the bottom: no draw");
        } else {
            assert_eq!((*hand, *deck_after), (3 - k + k + 1, deck + k - (k + 1)), "{bottom:?}: draws {} cards", k + 1);
        }
    }
}

/// Control (passes before and after): Hercules - Young Rescuer, HEROIC SACRIFICE: "When you play
/// this character, you may discard your hand. If you do, return a card from your discard to your
/// hand." The glossary ("discard", verb) lets a player told to discard their hand discard a hand
/// that has 0 cards in it, so with an empty hand [A] is done and the card returns.
#[test]
fn hercules_with_an_empty_hand_still_returns_a_card() {
    let db = db();
    let hercules = card(&db, "Hercules - Young Rescuer");
    let lantern = card(&db, LANTERN);
    let filler = deck_of(card(&db, FILLER));
    let mut g = Game::from_setup(db.clone(), [&filler, &filler], [&[hercules], &[]], 0);
    g.test_ink(0, 2);
    g.test_discard(0, lantern);
    play(&mut g, hercules);
    assert_eq!(g.hand_len(0), 0);
    take(&mut g, Move::Choose(1));
    settle(&mut g);
    let p0 = player(&g, 0);
    assert_eq!(names(&p0["hand"]), [LANTERN.to_string()], "the empty hand was discarded, so the card returns");
    assert!(names(&p0["discard"]).is_empty());
}
