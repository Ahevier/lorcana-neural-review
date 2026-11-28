//! Mamá Imelda - No-Nonsense Ancestor, LET ME THROUGH: "When you play this character, put 3 cards
//! from your discard on the bottom of your deck in any order or banish her." (known issue A08.)
//!
//! Rule 6.1.5.2: "If the effect is '[A] or [B],' the player is required to choose [A] or [B] as part
//! of the resolving effect. If [A] can't be chosen, then [B] has to be chosen, and vice versa."
//! Decision 4 (docs/RULES-DECISIONS.md section 8): a mode can't be chosen only when it can't be done
//! at all. A mode that can be done in part can be chosen and is done as far as possible (1.2.3,
//! 6.1.2): with 1 or 2 cards in the discard [A] puts those cards on the bottom of the deck in the
//! order her player chooses (the card text's "in any order", 7.2.3) and she stays in play. With no
//! card in the discard [A] can't be done at all, so [B] has to be chosen. Rules references are to
//! references/rules-2026-10.txt.

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn names(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

fn count_of(v: &Value, name: &str) -> usize {
    names(v).iter().filter(|n| n.as_str() == name).count()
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

/// The bottom `n` cards of player 0's deck, top to bottom.
fn deck_bottom(g: &Game, n: usize) -> Vec<String> {
    let deck = names(&player(g, 0)["deck"]);
    deck[deck.len() - n..].to_vec()
}

const IMELDA: &str = "Mamá Imelda - No-Nonsense Ancestor";
const PEDRO: &str = "Pedro Madrigal - Family Patriarch";
const THOMAS: &str = "Thomas O'Malley - Savvy Vagabond";

/// Mamá Imelda in hand with 4 ready ink, `discard` in her player's discard (in that order), and her
/// LET ME THROUGH waiting for its mode: [A] is `Choose(0)`, [B] (banish her) `Choose(1)`.
fn played_with(discard: &[&str]) -> Game {
    let db = db();
    let imelda = card(&db, IMELDA);
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[imelda], &[]], 0);
    g.test_ink(0, 4);
    for name in discard {
        g.test_discard(0, card(&db, name));
    }
    play(&mut g, imelda);
    assert!(!g.is_settled(), "LET ME THROUGH asks for its mode");
    g
}

/// 6.1.5.2 and decision 4: with no card in her player's discard, [A] ("put 3 cards from your discard
/// on the bottom of your deck") can't be done at all, so it can't be chosen: [B] has to be, and she
/// is banished. Both modes used to be offered.
#[test]
fn mama_imelda_with_an_empty_discard_can_only_be_banished() {
    let mut g = played_with(&[]);
    assert_eq!(legal(&g), vec![Move::Choose(1)], "only [B], banish her, can be chosen");
    let before = g.deck_len(0);
    take(&mut g, Move::Choose(1));
    assert!(g.is_settled());
    assert!(!board_has(&g, 0, IMELDA), "she is banished");
    assert_eq!(names(&player(&g, 0)["discard"]), vec![IMELDA.to_string()]);
    assert_eq!(g.deck_len(0), before, "no card goes to the deck");
}

/// Decision 4 with 1.2.3 and 6.1.2: with 1 card in the discard [A] can be done in part, so it can
/// be chosen; that card goes on the bottom of the deck and she stays in play. She used to be
/// banished whichever mode was chosen (`zt_fallback`).
#[test]
fn mama_imelda_with_one_discard_card_puts_it_on_the_bottom_and_stays() {
    let mut g = played_with(&[PEDRO]);
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1)], "[A] can be done in part: both modes are open");
    let before = g.deck_len(0);
    take(&mut g, Move::Choose(0));
    assert_eq!(legal(&g), vec![Move::Choose(0)], "the one card in the discard is put");
    take(&mut g, Move::Choose(0));
    assert!(g.is_settled());
    assert!(board_has(&g, 0, IMELDA), "she stays in play");
    assert_eq!(g.test_discard_len(0), 0, "the discard's one card left it");
    assert_eq!(g.deck_len(0), before + 1);
    assert_eq!(deck_bottom(&g, 1), vec![PEDRO.to_string()], "on the bottom of her player's deck");
    // [B] is still hers to choose: she is banished and the card stays.
    let mut g = played_with(&[PEDRO]);
    take(&mut g, Move::Choose(1));
    assert!(g.is_settled());
    assert!(!board_has(&g, 0, IMELDA), "[B] banishes her");
    assert_eq!(count_of(&player(&g, 0)["discard"], PEDRO), 1, "and the card stays in the discard");
    assert_eq!(count_of(&player(&g, 0)["discard"], IMELDA), 1);
}

/// Decision 4 with 1.2.3, and the card text's "in any order" (1.2.1; 7.2.3): with 2 cards in the
/// discard [A] puts both on the bottom of the deck in the order her player chooses, and she stays.
/// [B] banishes her and leaves both cards in the discard. With 3 cards nothing changes.
#[test]
fn mama_imelda_with_two_discard_cards_puts_both_on_the_bottom_in_the_chosen_order() {
    // Discard positions: Pedro 0, Thomas 1. The card put first ends up above the card put last.
    for (picks, bottom) in [([0u16, 1u16], [PEDRO, THOMAS]), ([1, 0], [THOMAS, PEDRO])] {
        let mut g = played_with(&[PEDRO, THOMAS]);
        assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1)], "[A] can be done in part: both modes are open");
        let before = g.deck_len(0);
        take(&mut g, Move::Choose(0));
        for pick in picks {
            take(&mut g, Move::Choose(pick));
        }
        assert!(g.is_settled(), "two picks put both cards");
        assert!(board_has(&g, 0, IMELDA), "she stays in play");
        assert_eq!(g.test_discard_len(0), 0);
        assert_eq!(g.deck_len(0), before + 2);
        assert_eq!(deck_bottom(&g, 2), bottom.map(|s| s.to_string()).to_vec(), "in the order chosen ({picks:?})");
    }
    let mut g = played_with(&[PEDRO, THOMAS]);
    take(&mut g, Move::Choose(1));
    assert!(g.is_settled());
    assert!(!board_has(&g, 0, IMELDA), "[B] banishes her");
    let discard = player(&g, 0)["discard"].clone();
    assert_eq!((count_of(&discard, PEDRO), count_of(&discard, THOMAS), count_of(&discard, IMELDA)), (1, 1, 1));
    // With 3 cards nothing changes: [A] puts all three on the bottom and she stays.
    let mut g = played_with(&[PEDRO, THOMAS, PEDRO]);
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1)]);
    let before = g.deck_len(0);
    take(&mut g, Move::Choose(0));
    for pick in [2u16, 1, 0] {
        take(&mut g, Move::Choose(pick));
    }
    assert!(g.is_settled());
    assert!(board_has(&g, 0, IMELDA), "she stays in play");
    assert_eq!(g.test_discard_len(0), 0);
    assert_eq!(g.deck_len(0), before + 3);
    assert_eq!(deck_bottom(&g, 3), vec![PEDRO.to_string(), THOMAS.to_string(), PEDRO.to_string()]);
}

/// 6.1.5.2's "and vice versa": once Mamá Imelda has left play before LET ME THROUGH resolves, "banish
/// her" can't be done at all (glossary "banish": put from play into the discard; 7.1.6, she is a new
/// card in the discard), so [B] can't be chosen and [A] has to be. Constructed case: Coconut Basket's
/// "Whenever you play a character" puts a second ability of hers in the bag, and she is banished
/// while both wait. [A] then puts the discard's cards, her own card among them, on the bottom.
#[test]
fn mama_imelda_gone_before_let_me_through_resolves_has_to_take_a() {
    let db = db();
    let imelda = card(&db, IMELDA);
    let basket = card(&db, "Coconut Basket");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[imelda], &[]], 0);
    g.test_ink(0, 4);
    g.test_spawn(0, basket, false, false).unwrap();
    g.test_discard(0, card(&db, PEDRO));
    play(&mut g, imelda);
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1)], "two abilities wait in the bag");
    g.test_banish(slot_of(&g, imelda));
    let before = g.deck_len(0);
    // Whichever resolves first, Coconut Basket's has no character to choose and asks nothing.
    take(&mut g, Move::Choose(0));
    assert_eq!(legal(&g), vec![Move::Choose(0)], "[B] can't be chosen: [A] has to be");
    take(&mut g, Move::Choose(0));
    while !g.is_settled() {
        let m = legal(&g)[0];
        g.apply(m);
    }
    assert_eq!(g.test_discard_len(0), 0, "both discard cards were put on the bottom");
    assert_eq!(g.deck_len(0), before + 2);
    let bottom = deck_bottom(&g, 2);
    assert!(bottom.contains(&IMELDA.to_string()) && bottom.contains(&PEDRO.to_string()), "{bottom:?}");
}
