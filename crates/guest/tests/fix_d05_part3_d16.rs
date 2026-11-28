//! Unit d05_part3_d16 (known issue D05, part (3), site 6, decided as option (c)): the guest loader
//! refuses a `decide` message whose `turn_history` can't be marked exactly, with an error naming the
//! limit, and the self-check reports the skip; a position whose history can be marked still loads.
//!
//! The referee's history rows name a stack by uid and a card by name, with no card instance. A card
//! is played into a stack that already exists only by Shift (4.3.3.1, 8.10.1), and a Shift card
//! covers the card that wrote the stack's earlier rows (5.1.1.5). The loader infers a Shift from a
//! stack's 'played' rows: a 'played' row after an earlier 'played' row of the same stack. When the
//! stack's first 'played' row this turn comes after other rows of it (the stack was in play before
//! the turn), that row is a Shift the inference can't see, so which card of the stack wrote which
//! row can't be told: refused (guest import stays paused; a card-instance field in the loader's
//! history rows, option (a), would be the way to resume it).
//!
//! Rules references are to references/rules-2026-10.txt; card text is data/allCards.json.

use lorcana_guest::Session;
use serde_json::{json, Value};

const FILLER: &str = "Abigail & Amelia - Gossiping Geese"; // 2 ⬡, 2/2, 2 ◊, no text
/// "LIGHTING THE WAY Whenever this character quests, if you played another character this turn,
/// you may draw a card." 3 ⬡.
const TRAVELER: &str = "Mickey Mouse - Experienced Traveler";
/// "Shift 5 ⬡ (You may pay 5 ⬡ to play this on top of one of your characters named Mickey Mouse.)
/// Evasive …" 3 ⬡.
const PRINCE: &str = "Mickey Mouse - Brave Little Prince";

fn session() -> Session {
    let deck = vec![json!({"name": FILLER, "count": 30}), json!({"name": TRAVELER, "count": 2}), json!({"name": PRINCE, "count": 2})];
    let mut s = Session::new();
    let reply = s.reply(&json!({"type": "game_start", "game": "loader-test", "you": 0, "first_player": 0,
                                 "decks": [deck.clone(), deck], "cards": {}}));
    assert_eq!(reply["type"], "ready", "{reply}");
    s
}

/// Mickey Mouse - Brave Little Prince (uid 1) on top of Mickey Mouse - Experienced Traveler, exerted.
fn stack() -> Value {
    json!({"uid": 1, "card": PRINCE, "ready": false, "dry": true, "damage": 0, "strength": 3, "willpower": 3,
           "lore": 2, "keywords": {"Evasive": 1}, "location": null,
           "under": [{"card": TRAVELER, "faceup": true}],
           "no_quest": false, "no_challenge": false, "boosted": false, "restricted": [], "lasting_effects": [],
           "used_this_turn": []})
}

fn player(seat: u8, board: Vec<Value>) -> Value {
    json!({"seat": seat, "lore": 2, "ink": 8, "ready_ink": 3, "ink_drops": 0, "inked_this_turn": 1,
           "hand_size": 1, "hand": if seat == 0 { json!([FILLER]) } else { Value::Null }, "deck_size": 30,
           "public_deck_top": null, "discard": [], "board": board})
}

/// A decide for seat 0 on its own turn 5 with this turn's events `history`, offering to end the turn.
fn decide(history: Value) -> Value {
    let state = json!({"turn": 5, "active": 0, "first_player": 0, "you": 0,
                       "players": [player(0, vec![stack()]), player(1, vec![])],
                       "bag": [], "pending": [], "choice": null, "singing": null, "global_effects": [],
                       "player_effects": [], "turn_history": history});
    json!({"type": "decide", "game": "loader-test", "decision": 7, "you": 0, "turn": 5, "prompt": "",
           "moves": [], "state": state, "actions": [{"id": 0, "kind": "end"}]})
}

fn row(event: &str, card: &str) -> Value {
    json!({"event": event, "player": 0, "uid": 1, "card": card})
}

/// The Traveler (in play since an earlier turn) quested, then Brave Little Prince was shifted onto
/// him: the stack's first 'played' row comes after its quest rows, so the rows can't be told apart.
/// The position is refused with an error naming the limit, and the self-check reports the skip.
#[test]
fn d05_site6_a_shift_hidden_from_played_rows_is_refused() {
    let s = session();
    let message = decide(json!([{"event": "turn_start", "player": 0}, row("exerted", TRAVELER), row("quested", TRAVELER),
                                row("played", PRINCE)]));
    let err = s.load_position(&message).err().expect("the position is refused");
    assert!(err.contains("known issue D05 site 6"), "{err}");
    assert!(err.contains("row 1 ('exerted' of Mickey Mouse - Experienced Traveler)"), "{err}");
    assert!(err.contains("row 3, the 'played' row of Mickey Mouse - Brave Little Prince"), "{err}");
    assert!(err.contains("card-instance field"), "{err}");
    let mut checking = Session::new();
    checking.copy_from(&s);
    checking.set_self_check(true);
    let reply = checking.reply(&message);
    assert_eq!(reply["type"], "choose", "the guest still answers: {reply}");
    assert_eq!((checking.checked_count(), checking.skipped_count()), (0, 1), "the decision is skipped, and counted");
}

/// Control: the same stack whose history the 'played' rows mark. The Traveler was played this turn
/// and quested, then the Prince was shifted onto him: the Prince's play follows an earlier 'played'
/// row of the stack, a Shift (4.3.3.1). And a stack with no Shift this turn. Both load.
#[test]
fn control_a_history_the_played_rows_mark_still_loads() {
    let s = session();
    let marked = decide(json!([row("played", TRAVELER), row("exerted", TRAVELER), row("quested", TRAVELER), row("played", PRINCE)]));
    assert!(s.load_position(&marked).is_ok(), "{:?}", s.load_position(&marked).err());
    let unshifted = decide(json!([row("exerted", PRINCE), row("quested", PRINCE)]));
    assert!(s.load_position(&unshifted).is_ok(), "{:?}", s.load_position(&unshifted).err());
    let first_row = decide(json!([row("played", PRINCE), row("exerted", PRINCE)]));
    assert!(s.load_position(&first_row).is_ok(), "a Shift that is the stack's first row hides no earlier row: {:?}", s.load_position(&first_row).err());
}
