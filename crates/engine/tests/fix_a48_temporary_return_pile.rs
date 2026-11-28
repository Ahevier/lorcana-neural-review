//! Unit a48_temporary_return_pile (known issue A48): a Temporary card that returns to its player's
//! hand from the top of a stack whose first pile card is facedown takes only itself; the pile stays
//! in the Play zone. Rule 8.10.8.5: "At the end of your turn, if this card is in play, remove all
//! damage from it and return only that card to your hand." Only that card changes zones: the cards
//! under it stay in the Play zone (5.1.1.5: "A card that's under another card and in the Play zone
//! isn't considered to be in play"), each faceup or facedown as it was (5.1.1.9, 5.1.1.10). With a
//! facedown card first, none of them is in play afterwards: "A facedown card is never considered to
//! be in play" (5.1.1.10), and a card with a card on top of it is under that card (5.1.1.5, 5.1.1.8).
//! None of them entered another zone, so none of them is a new card (7.1.6), and none of them is
//! lost: "A card can exist in only one zone at a time" (7.1.5).
//!
//! Rust's `resolve_temp_shift` (game.rs) made the first pile card the top card when it was faceup,
//! and otherwise emptied the slot (`vacate`) with the pile still in it, so the pile's cards were in
//! no zone at all and `Game::audit` counted them missing. The Python engine keeps them facedown in
//! the Play zone (shift_rules.py `resolve_temporary_return`: `s.limbo` entries with zone "play").
//! Rust now keeps them in their owner's Play zone, outside any permanent (`Player::play_rest`, read
//! here with `Game::test_play_rest`), in pile order with their faces.
//!
//! In Core the first card under a Temporary card is the character it was shifted onto (8.10.1: the
//! Shift puts the card "on top of another character"), and every Core effect that puts a card under
//! a character puts it last, so a facedown card comes first only after the faceup cards above it
//! leave the pile: Visiting Christmas Past ("Put any number of cards from under your characters and
//! locations into your inkwell facedown and exerted"; the card text supersedes 5.1.1.5's "can't
//! choose", 1.2.1) can take the character a Temporary card was shifted onto and leave a facedown
//! card, for example one Scrooge McDuck - Reformed Ebenezer's SPREADING JOY put there.
//! Rules references are to references/rules-2026-10.txt; card text is the cards' current text
//! (1.1.5).

use lorcana_engine::*;
use serde_json::Value;

const OBEDIENT: &str = "Meilin Lee - Superficially Obedient"; // cost 2, Red Panda
const POPULAR: &str = "Meilin Lee - Popular Red Panda"; // Temporary Shift 3
const SCROOGE: &str = "Scrooge McDuck - Reformed Ebenezer"; // cost 6, SPREADING JOY
const PAST: &str = "Visiting Christmas Past"; // cost 3 action
const VISIONS: &str = "Hen Wen's Visions"; // every card of both decks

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

/// Player 0's characters as (top card, number of cards under it), sorted.
fn board(g: &Game) -> Vec<(String, u32)> {
    let mut v: Vec<(String, u32)> = names(&player(g, 0)["board"])
        .iter()
        .map(|entry| {
            let name = entry.split('|').next().unwrap().to_string();
            let under = entry.split('|').find_map(|part| part.strip_prefix("under")).expect("under count").parse().unwrap();
            (name, under)
        })
        .collect();
    v.sort();
    v
}

fn stacks(cards: &[(&str, u32)]) -> Vec<(String, u32)> {
    let mut v: Vec<(String, u32)> = cards.iter().map(|(c, n)| (c.to_string(), *n)).collect();
    v.sort();
    v
}

fn zone(g: &Game, name: &str) -> Vec<String> {
    let mut v = names(&player(g, 0)[name]);
    v.sort();
    v
}

/// Meilin Lee - Popular Red Panda (Temporary Shift 3: "play this on top of one of your characters
/// named Meilin Lee") is Temporary-shifted onto Meilin Lee - Superficially Obedient. Scrooge McDuck -
/// Reformed Ebenezer's SPREADING JOY ("you may put a card from the top of your deck facedown under
/// each of your other characters") puts a facedown card under her, last in the pile. Visiting
/// Christmas Past puts Superficially Obedient into the inkwell: the facedown card is now the first
/// card under Popular Red Panda. At the end of the turn her return sends only her to the hand
/// (8.10.8.5): the facedown card stays in player 0's Play zone, facedown and not in play (5.1.1.5,
/// 5.1.1.8, 5.1.1.10), and no card is lost (7.1.5). Rust emptied the slot with the card in it.
#[test]
fn popular_red_panda_returns_alone_and_the_facedown_card_under_her_stays_in_the_play_zone() {
    let db = db();
    let (obedient, popular, scrooge, past, visions) =
        (card(&db, OBEDIENT), card(&db, POPULAR), card(&db, SCROOGE), card(&db, PAST), card(&db, VISIONS));
    let deck = deck_of(visions);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[popular, scrooge, past], &[]], 0);
    g.test_ink(0, 3 + 6 + 3);
    let o = g.test_spawn(0, obedient, false, false).unwrap();
    shift_onto(&mut g, popular, o);
    settle(&mut g);
    assert_eq!(board(&g), stacks(&[(POPULAR, 1)]));
    let deck_before = g.deck_len(0);
    play(&mut g, scrooge);
    assert_eq!(g.legal().as_slice(), &[Move::Choose(1), Move::Decline], "SPREADING JOY is optional");
    g.apply(Move::Choose(1));
    settle(&mut g);
    assert_eq!(board(&g), stacks(&[(POPULAR, 2), (SCROOGE, 0)]), "a facedown card went under Popular Red Panda, last");
    assert_eq!(g.deck_len(0), deck_before - 1);
    play(&mut g, past);
    // The cards under Popular Red Panda are offered in pile order, then finish: Superficially
    // Obedient first, then the facedown card. Take Superficially Obedient only.
    let picks: Vec<Move> = g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Choose(_))).collect();
    assert_eq!(picks.len(), 2, "each card under Popular Red Panda can be picked: {:?}", g.legal().as_slice());
    g.apply(picks[0]);
    assert!(g.legal().as_slice().contains(&Move::Decline));
    g.apply(Move::Decline);
    settle(&mut g);
    assert!(zone(&g, "inkwell").iter().any(|c| c == OBEDIENT), "Superficially Obedient is in the inkwell");
    assert_eq!(board(&g), stacks(&[(POPULAR, 1), (SCROOGE, 0)]), "only the facedown card is under Popular Red Panda");
    assert_eq!(g.audit(), Ok(()));
    assert!(g.test_play_rest(0).is_empty());
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 1, "player 0's turn ended");
    assert_eq!(zone(&g, "hand"), vec![POPULAR.to_string()], "only Popular Red Panda returns to the hand (8.10.8.5)");
    assert_eq!(
        board(&g),
        stacks(&[(SCROOGE, 0)]),
        "no card of her pile is in play: the facedown card isn't (5.1.1.8, 5.1.1.10)"
    );
    assert_eq!(g.test_card_at(o), None);
    assert_eq!(g.deck_len(0), deck_before - 1, "the facedown card didn't go back to the deck");
    assert_eq!(zone(&g, "discard"), vec![PAST.to_string()], "nor to the discard");
    assert_eq!(
        g.audit(),
        Ok(()),
        "the facedown card is still in player 0's Play zone: every card is in exactly one zone (7.1.5, 8.10.8.5)"
    );
    assert_eq!(
        g.test_play_rest(0),
        vec![(visions, true)],
        "the card SPREADING JOY put there stays in the Play zone, facedown (5.1.1.5, 5.1.1.10)"
    );
    assert!(g.test_play_rest(1).is_empty());
    // It stays there through the next turns: nothing puts it back in play or moves it.
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 0, "player 1's turn ended");
    assert_eq!(board(&g), stacks(&[(SCROOGE, 0)]));
    assert_eq!(g.test_play_rest(0), vec![(visions, true)]);
    assert_eq!(g.audit(), Ok(()));
}

/// The control: Superficially Obedient stays under Popular Red Panda, with a facedown card under
/// both (as SPREADING JOY or a Boost puts one, last in the pile). At the end of the turn Popular Red
/// Panda returns alone (8.10.8.5) and Superficially Obedient, the first card of the pile and faceup,
/// is the top card again, in play with the facedown card still under her (5.1.1.6, 5.1.1.8).
#[test]
fn control_a_faceup_first_card_is_the_top_card_again() {
    let db = db();
    let (obedient, popular, visions) = (card(&db, OBEDIENT), card(&db, POPULAR), card(&db, VISIONS));
    let deck = deck_of(visions);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[popular], &[]], 0);
    g.test_ink(0, 3);
    let o = g.test_spawn(0, obedient, false, false).unwrap();
    g.test_put_under(o, 1);
    shift_onto(&mut g, popular, o);
    settle(&mut g);
    assert_eq!(board(&g), stacks(&[(POPULAR, 2)]));
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 1, "player 0's turn ended");
    assert_eq!(zone(&g, "hand"), vec![POPULAR.to_string()]);
    assert_eq!(board(&g), stacks(&[(OBEDIENT, 1)]), "Superficially Obedient is on top again, the facedown card under her");
    assert_eq!(g.test_card_at(o), Some(obedient));
    assert!(g.test_play_rest(0).is_empty(), "the facedown card stays under her, not loose in the Play zone");
    assert_eq!(g.audit(), Ok(()));
}
