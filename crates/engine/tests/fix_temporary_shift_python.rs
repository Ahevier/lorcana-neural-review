//! Unit temporary_shift_python (known issue A40): a Temporary Shift return belongs to that play of the
//! card. Rule 8.10.8.5: Temporary Shift means "... If you do, put this card on top of another
//! character you have in play with the same name. At the end of your turn, if this card is in play,
//! remove all damage from it and return only that card to your hand." Rule 7.1.6: "If a card enters
//! any other zone from play, all gained effects, damage, and other gained characteristics are
//! removed, and that card becomes a new card." Rule 6.1.11.1: once the card referenced by "that" has
//! changed zones, the part of the effect checking for it "fails and resolves with no effect". So a
//! Temporary card that left play that turn and was played again other than by Temporary Shift stays
//! in play at the end of the turn; only a new Temporary Shift play returns it, once.
//!
//! The fix is Python's (shift_rules.py `resolve_temporary_return`, rules_tests/
//! test_temporary_shift_python.py). Rust already follows the rule: the stack's slot is vacated when
//! it leaves play, and its `temp_shift` mark goes with it. These tests are guards, passing before
//! and after: they keep the rule pinned in Rust while unit temporary_shift_returns (A39) replaces
//! the per-slot mark with one return per Temporary card. Rules references are to
//! references/rules-2026-10.txt.

use lorcana_engine::*;
use serde_json::Value;

const FIERCE: &str = "Grandma Wu - Fierce Red Panda"; // cost 7, Temporary Shift 4
const WISE: &str = "Grandma Wu - Wise Grandmother"; // cost 3
const RELOCATION: &str = "Super Relocation Program"; // cost 4: "Return chosen character of yours to your hand."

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

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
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

/// Shift `card` from the hand onto the character in `onto` (Temporary Shift included).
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

/// Player 0's characters as (top card, number of cards under it).
fn board(g: &Game) -> Vec<(String, u32)> {
    names(&player(g, 0)["board"])
        .iter()
        .map(|entry| {
            let name = entry.split('|').next().unwrap().to_string();
            let under = entry.split('|').find_map(|part| part.strip_prefix("under")).expect("under count").parse().unwrap();
            (name, under)
        })
        .collect()
}

fn hand(g: &Game) -> Vec<String> {
    names(&player(g, 0)["hand"])
}

fn sorted(cards: &[&str]) -> Vec<String> {
    let mut v: Vec<String> = cards.iter().map(|c| c.to_string()).collect();
    v.sort();
    v
}

/// Grandma Wu - Fierce Red Panda Temporary-shifted onto Grandma Wu - Wise Grandmother, then Super
/// Relocation Program returns the stack to hand (8.10.7) and she is played again for her ink cost
/// 7. She is a new card (7.1.6): the first play's return finds no card in play (6.1.11.1,
/// 8.10.8.5), so at the end of the turn she stays in play.
#[test]
fn fierce_red_panda_replayed_for_her_ink_cost_stays_in_play() {
    let db = db();
    let (fierce, wise, relocation) = (card(&db, FIERCE), card(&db, WISE), card(&db, RELOCATION));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[fierce, relocation], &[]], 0);
    g.test_ink(0, 4 + 4 + 7);
    let w = g.test_spawn(0, wise, false, false).unwrap();
    shift_onto(&mut g, fierce, w);
    settle(&mut g);
    assert_eq!(board(&g), vec![(FIERCE.to_string(), 1)]);
    play(&mut g, relocation);
    settle(&mut g);
    assert_eq!((board(&g), hand(&g)), (vec![], sorted(&[FIERCE, WISE])), "the whole stack went back to the hand");
    play(&mut g, fierce);
    settle(&mut g);
    assert_eq!(board(&g), vec![(FIERCE.to_string(), 0)]);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 1);
    assert_eq!(board(&g), vec![(FIERCE.to_string(), 0)], "the replayed Fierce Red Panda is a new card: no return");
    assert_eq!(hand(&g), sorted(&[WISE]));
}

/// The same, but after Super Relocation Program she is Temporary-shifted again onto a replayed Wise
/// Grandmother. Only the new play's return finds her (8.10.8.5, 7.1.6, 6.1.11.1): she returns once
/// and Wise Grandmother stays in play.
#[test]
fn fierce_red_panda_temporary_shifted_again_returns_once() {
    let db = db();
    let (fierce, wise, relocation) = (card(&db, FIERCE), card(&db, WISE), card(&db, RELOCATION));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[fierce, relocation], &[]], 0);
    g.test_ink(0, 4 + 4 + 3 + 4);
    let w = g.test_spawn(0, wise, false, false).unwrap();
    shift_onto(&mut g, fierce, w);
    settle(&mut g);
    play(&mut g, relocation);
    settle(&mut g);
    assert_eq!((board(&g), hand(&g)), (vec![], sorted(&[FIERCE, WISE])));
    play(&mut g, wise);
    settle(&mut g);
    let again = slot_of(&g, wise);
    shift_onto(&mut g, fierce, again);
    settle(&mut g);
    assert_eq!(board(&g), vec![(FIERCE.to_string(), 1)]);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 1);
    assert_eq!(board(&g), vec![(WISE.to_string(), 0)]);
    assert_eq!(hand(&g), sorted(&[FIERCE]), "returned once, by the new play's return");
}
