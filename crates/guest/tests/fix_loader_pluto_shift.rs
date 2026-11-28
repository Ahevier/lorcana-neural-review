//! Unit loader_pluto_shift (known issue D14): the self-check of a position rebuilt from the
//! referee's `decide` message keys a Shift onto an exerted card the same with or without the
//! exerted entry. Rule 8.10.2: "If a shifted character is put on top of an exerted card, the
//! shifted character enters play exerted." Bodyguard's entry ability, "This character may enter
//! play with the exerted state rather than the ready state" (8.3.2), then changes nothing, so the
//! engine lists that Shift once and the referee (engine.py `entry_options`) once per choice: one
//! move. Onto a ready card the choice is the card's state (8.3.2, 8.10.3) and stays two moves.
//!
//! Diagnosis (corpus-r1/c09895, seat 1, turn 12, decisions 24-27, rebuilt with the lab's own
//! planner/loader_check.py functions): the message showed the base, Pluto - Suspicious Sentry,
//! exerted (`"ready": false`: he quested that turn) and the loader kept it so. The loaded position
//! offered Pluto - Determined Defender's Shift onto him once, as the engine does from the start of
//! the game (lockstep's move key carries no entry choice); the referee offered it twice ("Shift …"
//! and "Shift … · enter exerted"), and only the second looked referee-only. No state was dropped.
//!
//! Rules references are to references/rules-2026-10.txt; card text is data/allCards.json.

use std::collections::HashMap;

use lorcana_engine::{Game, How, Move};
use lorcana_guest::Session;
use serde_json::{json, Value};

const FILLER: &str = "Abigail & Amelia - Gossiping Geese"; // 2 ⬡, 2/2, 2 ◊, no text
/// "Shift 5 ⬡ (You may pay 5 ⬡ to play this on top of one of your characters named Pluto.)
/// Bodyguard (This character may enter play exerted. …) GUARD DOG At the start of your turn,
/// remove up to 3 damage from this character." 7 ⬡, 3/8, 2 ◊.
const DEFENDER: &str = "Pluto - Determined Defender";
/// "Support (Whenever this character quests, you may add their ¤ to another chosen character's ¤
/// this turn.)" 5 ⬡, 4/4, 3 ◊: the base in corpus-r1/c09895.
const SENTRY: &str = "Pluto - Suspicious Sentry";

fn session(cards: &[&str]) -> Session {
    let mut deck: Vec<Value> = vec![json!({"name": FILLER, "count": 30})];
    deck.extend(cards.iter().map(|name| json!({"name": name, "count": 2})));
    let mut s = Session::new();
    let reply = s.reply(&json!({"type": "game_start", "game": "loader-test", "you": 0, "first_player": 0,
                                 "decks": [deck.clone(), deck], "cards": {}}));
    assert_eq!(reply["type"], "ready", "{reply}");
    s
}

fn card(uid: u32, name: &str, ready: bool, stats: [i64; 3]) -> Value {
    json!({"uid": uid, "card": name, "ready": ready, "dry": true, "damage": 0, "strength": stats[0],
           "willpower": stats[1], "lore": stats[2], "keywords": {}, "location": null, "under": [],
           "no_quest": false, "no_challenge": false, "boosted": false, "restricted": [], "lasting_effects": [],
           "used_this_turn": []})
}

fn player(seat: u8, ink: u8, hand: Option<Vec<&str>>, board: Vec<Value>) -> Value {
    let size = hand.as_ref().map(|h| h.len()).unwrap_or(3);
    json!({"seat": seat, "lore": 0, "ink": ink, "ready_ink": ink, "ink_drops": 0, "inked_this_turn": 1,
           "hand_size": size, "hand": hand, "deck_size": 30, "public_deck_top": null, "discard": [],
           "board": board})
}

/// A decide for seat 0 on `turn`, its own turn, with this turn's events `history`, offering
/// `actions` (ids numbered in order).
fn decide(turn: u64, mine: Value, theirs: Value, history: Value, actions: Vec<Value>) -> Value {
    let state = json!({"turn": turn, "active": 0, "first_player": 0, "you": 0, "players": [mine, theirs],
                       "bag": [], "pending": [], "choice": null, "singing": null, "global_effects": [],
                       "player_effects": [], "turn_history": history});
    let mut actions = actions;
    for (id, action) in actions.iter_mut().enumerate() {
        action["id"] = json!(id);
    }
    json!({"type": "decide", "game": "loader-test", "decision": 1, "you": 0, "turn": turn, "prompt": "",
           "moves": [], "state": state, "actions": actions})
}

fn load(s: &Session, message: &Value) -> (Game, HashMap<u32, u8>) {
    s.load_position(message).expect("position loads")
}

fn moves(g: &Game) -> Vec<Move> {
    g.legal().as_slice().to_vec()
}

/// Resolve whatever is waiting; "you may" is answered yes (any move but `Decline`).
fn settle(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let ms = moves(g);
        let next = ms.iter().copied().find(|m| *m != Move::Decline).unwrap_or(ms[0]);
        g.apply(next);
    }
    panic!("the position did not settle");
}

/// The self-check of one decision: (decisions compared, differences between the engine's moves
/// and the referee's actions).
fn self_check(s: &Session, message: &Value) -> (u32, u32) {
    let mut checking = Session::new();
    checking.copy_from(s);
    checking.set_self_check(true);
    checking.reply(message);
    (checking.checked_count(), checking.mismatch_count())
}

/// The referee's Shift of hand card `index` onto `base` with entry choice `exerted`, paid with
/// 5 ready ink (engine.py `_legal_actions`: one row per payment and `entry_options` choice).
fn shift(index: u8, base: u32, exerted: bool) -> Value {
    json!({"kind": "shift", "card": DEFENDER, "index": index, "source": base, "exerted": exerted,
           "payment": {"ready_ink": 5, "ink_drops": 0}})
}

/// The Shifts the loaded position offers onto `slot`, as their entry choices.
fn shift_entries(g: &Game, slot: u8) -> Vec<bool> {
    moves(g)
        .into_iter()
        .filter_map(|m| match m {
            Move::Play { how: How::Shift { onto, exerted }, .. } if onto == slot => Some(exerted),
            _ => None,
        })
        .collect()
}

/// This turn's events as corpus-r1/c09895 had them at decision 24: the base exerted to quest.
fn quested(uid: u32) -> Value {
    json!([{"event": "turn_start", "player": 0}, {"event": "draw", "player": 0},
           {"event": "exerted", "player": 0, "uid": uid, "card": SENTRY},
           {"event": "quested", "player": 0, "uid": uid, "card": SENTRY}])
}

/// Pluto - Determined Defender's Shift onto a Pluto that quested this turn (corpus-r1/c09895,
/// seat 1, turn 12, decisions 24-27). Rule 8.10.2: the shifted Pluto enters play exerted onto the
/// exerted base, so Bodyguard's "may enter play with the exerted state rather than the ready
/// state" (8.3.2) leaves one move: the loaded position offers it once and the shifted Pluto is
/// exerted, and the referee's two rows ("Shift …", "Shift … · enter exerted") are that move. The
/// self-check reported the second as referee-only (D14).
#[test]
fn pluto_shift_onto_an_exerted_pluto_is_one_move_with_either_entry() {
    let s = session(&[DEFENDER, SENTRY]);
    let me = player(0, 5, Some(vec![DEFENDER]), vec![card(1, SENTRY, false, [4, 4, 3])]);
    let offered = vec![shift(0, 1, false), shift(0, 1, true), json!({"kind": "end"})];
    let message = decide(12, me, player(1, 3, None, vec![]), quested(1), offered);
    let (mut g, map) = load(&s, &message);
    let base = map[&1];
    assert!(g.test_exerted(base), "the loaded base is exerted, as the message shows it");
    assert_eq!(shift_entries(&g, base), vec![false], "one Shift onto the exerted Pluto");
    g.apply(Move::Play { hand: 0, how: How::Shift { onto: base, exerted: false } });
    settle(&mut g);
    let on_top = g.test_card_at(base).map(|c| g.db.cards[c as usize].full_name.clone());
    assert_eq!(on_top.as_deref(), Some(DEFENDER), "Pluto - Determined Defender is on top");
    assert!(g.test_exerted(base), "and entered play exerted (8.10.2)");
    assert_eq!(self_check(&s, &message), (1, 0), "the referee's two entry choices are the engine's one Shift (8.10.2, 8.3.2)");
}

/// Onto a Pluto who hasn't quested the entry is a choice (8.3.2) that decides Pluto's state: ready,
/// or exerted "even if the card it was on top of is ready" (8.10.3). The loaded position offers
/// both, and the self-check still tells them apart: a referee listing only the ready entry leaves
/// the engine's exerted one engine-only.
#[test]
fn pluto_shift_onto_a_ready_pluto_keeps_the_bodyguard_choice() {
    let s = session(&[DEFENDER, SENTRY]);
    let me = player(0, 5, Some(vec![DEFENDER]), vec![card(1, SENTRY, true, [4, 4, 3])]);
    let quest = json!({"kind": "quest", "source": 1});
    let both = vec![shift(0, 1, false), shift(0, 1, true), quest.clone(), json!({"kind": "end"})];
    let message = decide(12, me.clone(), player(1, 3, None, vec![]), json!([]), both);
    let (g, map) = load(&s, &message);
    let base = map[&1];
    let mut entries = shift_entries(&g, base);
    entries.sort();
    assert_eq!(entries, vec![false, true], "both entries onto the ready Pluto (8.3.2)");
    for exerted in [false, true] {
        let mut after = g.clone();
        after.apply(Move::Play { hand: 0, how: How::Shift { onto: base, exerted } });
        settle(&mut after);
        assert_eq!(after.test_exerted(base), exerted, "the entry chosen is Pluto's state (8.3.2, 8.10.3)");
    }
    assert_eq!(self_check(&s, &message), (1, 0));
    let ready_only = vec![shift(0, 1, false), quest, json!({"kind": "end"})];
    let message = decide(12, me, player(1, 3, None, vec![]), json!([]), ready_only);
    assert_eq!(self_check(&s, &message), (1, 1), "onto a ready Pluto the exerted entry is its own move");
}
