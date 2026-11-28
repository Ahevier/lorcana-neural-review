//! Unit boost_empty_deck (known issue A27, measured as B14): Boost with an empty deck.
//!
//! Rule 8.4.1: "Boost N ⬡ means 'Once during your turn, you may pay N ⬡ to put the top card of your
//! deck facedown under this card.' A player can choose to resolve this effect any time they could
//! use an activated ability." Paying N ⬡ is a cost (6.1.5: "If [A] instructs a player to pay ⬡, [A] is
//! considered a cost rather than an effect"), payable in full with an empty deck (1.5.3; decision 1,
//! docs/RULES-DECISIONS.md §1). Once it is paid the ability is activated and resolved (4.4.4) as far
//! as it can be (1.2.3): with no top card nothing goes under. That effect didn't happen, so Boost
//! hasn't fully resolved (6.1.1) and its once isn't used up (6.1.13.2: the ability "checks to see if
//! it has fully resolved previously"): it can be paid again that turn while the ink lasts
//! (RULES-DECISIONS §15). Rust offered no Boost while the deck was empty. Rules references are to
//! references/rules-2026-10.txt.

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

/// Play the scripted moves when offered, otherwise the first legal move, until settled.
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

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn names(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

/// The number of cards under the permanent of player `p` whose summary row starts with `prefix`.
fn under_shown(g: &Game, p: usize, prefix: &str) -> usize {
    let board = names(&player(g, p)["board"]);
    let row = board.iter().find(|b| b.starts_with(prefix)).expect("on the board");
    let field = row.split('|').find(|f| f.starts_with("under")).unwrap();
    field["under".len()..].parse().unwrap()
}

fn boost_offered(g: &Game, slot: u8) -> bool {
    g.is_settled() && g.legal().as_slice().contains(&Move::Boost(slot))
}

/// Player 0 on the first turn of a game whose deck is `deck0` (top card first); player 1 has 40 cards.
fn game_with_deck(deck0: &[u16]) -> Game {
    let db = db();
    let filler = card(&db, "Hen Wen's Visions");
    let deck1 = vec![filler; 40];
    let g = Game::from_setup(db, [deck0, &deck1], [&[], &[]], 0);
    assert_eq!(g.to_move(), 0);
    assert!(g.is_settled());
    g
}

/// Gaston - Frightful Bully, Boost 2 ⬡: "Once during your turn, you may pay 2 ⬡ to put the top card
/// of your deck facedown under this character." With 4 ready ink and an empty deck: Boost is
/// offered (its cost can be paid: 1.5.3, 6.1.5); after it 2 ink are left and nothing is under him
/// (4.4.4, 1.2.3); nothing went under, so Boost hasn't fully resolved (6.1.1) and its once isn't used
/// (6.1.13.2): Boost is offered again; after the second, 0 ink and no third (1.5.3).
#[test]
fn gaston_boost_with_an_empty_deck_is_paid_and_leaves_its_once_unused() {
    let mut g = game_with_deck(&[]);
    let gaston = card(&g.db, "Gaston - Frightful Bully");
    g.test_ink(0, 4);
    let s = g.test_spawn(0, gaston, false, false).unwrap();
    assert_eq!(g.deck_len(0), 0);
    assert!(boost_offered(&g, s), "8.4.1, 1.5.3: Boost 2 ⬡ can be paid with an empty deck");
    g.apply(Move::Boost(s));
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 2, "2 ⬡ paid");
    assert_eq!(under_shown(&g, 0, "Gaston - Frightful Bully|"), 0, "1.2.3: no top card, nothing under him");
    assert!(boost_offered(&g, s), "6.1.1, 6.1.13.2: nothing went under, so the once isn't used up");
    g.apply(Move::Boost(s));
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 0, "2 ⬡ paid again");
    assert_eq!(under_shown(&g, 0, "Gaston - Frightful Bully|"), 0);
    assert!(!boost_offered(&g, s), "1.5.3: no ink for a third");
}

/// Donald Duck - Fred Honeywell, SPIRIT OF GIVING: "Whenever you use the Boost ability of a
/// character, you may put the top card of your deck under them facedown." Each paid Boost is a use
/// of the ability (4.4.4), so SPIRIT OF GIVING triggers on each; with an empty deck it has no top card
/// to put under either (1.2.3), and the once of Gaston - Frightful Bully's Boost stays unused (6.1.1,
/// 6.1.13.2).
#[test]
fn fred_honeywell_triggers_on_each_empty_deck_boost_and_puts_nothing_under() {
    let mut g = game_with_deck(&[]);
    let gaston = card(&g.db, "Gaston - Frightful Bully");
    let fred = card(&g.db, "Donald Duck - Fred Honeywell");
    g.test_ink(0, 4);
    let s = g.test_spawn(0, gaston, false, false).unwrap();
    g.test_spawn(0, fred, false, false).unwrap();
    for (use_, ink_left) in [(1, 2), (2, 0)] {
        assert!(boost_offered(&g, s), "use {use_}: Boost is offered");
        g.apply(Move::Boost(s));
        assert!(!g.is_settled(), "use {use_}: SPIRIT OF GIVING triggers");
        drive(&mut g, &[Move::Choose(1)]);
        assert_eq!(g.ink_ready(0), ink_left);
        assert_eq!(under_shown(&g, 0, "Gaston - Frightful Bully|"), 0, "use {use_}: nothing to put under him");
        assert_eq!(under_shown(&g, 0, "Donald Duck - Fred Honeywell|"), 0);
        assert_eq!(g.deck_len(0), 0);
    }
    assert!(!boost_offered(&g, s), "no ink for a third");
}

/// Scrooge's Counting House - Ebenezer's Office, a location with Boost 2 ⬡ ("Once during your turn,
/// you may pay 2 ⬡ to put the top card of your deck facedown under this location."). With 5 ink and
/// an empty deck: two uses, each paying 2 ⬡ and putting nothing under (8.4.1, 1.2.3, 6.1.1,
/// 6.1.13.2), then none with 1 ink left (1.5.3). GOOD BUSINESS ("+1 ⛉ and +1 ◊ for each card under
/// it") gains nothing.
#[test]
fn counting_house_boosts_twice_with_an_empty_deck_and_five_ink() {
    let mut g = game_with_deck(&[]);
    let house = card(&g.db, "Scrooge's Counting House - Ebenezer's Office");
    g.test_ink(0, 5);
    let h = g.test_spawn(0, house, false, false).unwrap();
    for ink_left in [3, 1] {
        assert!(boost_offered(&g, h), "Boost with {} ink", ink_left + 2);
        g.apply(Move::Boost(h));
        settle(&mut g);
        assert_eq!(g.ink_ready(0), ink_left);
        assert_eq!(under_shown(&g, 0, "Scrooge's Counting House - Ebenezer's Office|"), 0);
    }
    assert!(!boost_offered(&g, h), "1 ink can't pay Boost 2 ⬡");
}

/// Willie the Giant - Ghost of Christmas Present, Boost 3 ⬡ and THE FOOD OF GENEROSITY: "This character
/// can't quest or challenge unless you put a card under him this turn." With 6 ink and an empty deck
/// he is boosted twice (8.4.1, 6.1.1, 6.1.13.2), but no card was put under him (1.2.3), so he still
/// can't quest. Control: with a 1-card deck the Boost puts it under him and he can.
#[test]
fn willie_boosted_with_an_empty_deck_still_cant_quest() {
    let mut g = game_with_deck(&[]);
    let willie = card(&g.db, "Willie the Giant - Ghost of Christmas Present");
    g.test_ink(0, 6);
    let w = g.test_spawn(0, willie, false, false).unwrap();
    assert!(!g.legal().as_slice().contains(&Move::Quest(w)), "nothing under him yet");
    for ink_left in [3, 0] {
        assert!(boost_offered(&g, w), "Boost with {} ink", ink_left + 3);
        g.apply(Move::Boost(w));
        settle(&mut g);
        assert_eq!(g.ink_ready(0), ink_left);
        assert_eq!(under_shown(&g, 0, "Willie the Giant - Ghost of Christmas Present|"), 0);
        assert!(!g.legal().as_slice().contains(&Move::Quest(w)), "THE FOOD OF GENEROSITY: no card was put under him");
    }
    let filler = card(&g.db, "Hen Wen's Visions");
    let mut g = game_with_deck(&[filler]);
    g.test_ink(0, 3);
    let w = g.test_spawn(0, willie, false, false).unwrap();
    g.apply(Move::Boost(w));
    settle(&mut g);
    assert_eq!(under_shown(&g, 0, "Willie the Giant - Ghost of Christmas Present|"), 1);
    assert!(g.legal().as_slice().contains(&Move::Quest(w)), "a card was put under him this turn");
}

/// Control: Gaston - Frightful Bully with a 1-card deck and 4 ink. Boost puts the card under him
/// (8.4.1); the ability fully resolved, so its once is used (6.1.13.2) and Boost isn't offered again
/// that turn though 2 ink are left; with the deck now empty it still isn't.
#[test]
fn gaston_boost_that_puts_a_card_under_uses_its_once() {
    let db = db();
    let filler = card(&db, "Hen Wen's Visions");
    let mut g = game_with_deck(&[filler]);
    let gaston = card(&g.db, "Gaston - Frightful Bully");
    g.test_ink(0, 4);
    let s = g.test_spawn(0, gaston, false, false).unwrap();
    assert_eq!(g.deck_len(0), 1);
    assert!(boost_offered(&g, s));
    g.apply(Move::Boost(s));
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 2);
    assert_eq!(g.deck_len(0), 0);
    assert_eq!(under_shown(&g, 0, "Gaston - Frightful Bully|"), 1, "the top card went under");
    assert!(!boost_offered(&g, s), "6.1.13.2: fully resolved, once per turn");
}
