//! Unit loader_lasting_state (known issue D10, parts 1-4): a position rebuilt from the referee's
//! `decide` message (`Session::load_position`, as the self-check does) keeps the lasting state the
//! referee had: triggered abilities a character gained for a time, a pending "next character you
//! play this turn" row, this turn's play permissions and extra ink, floating triggered abilities,
//! and a "during their next turn" grant that hasn't started yet. Rules references are to
//! references/rules-2026-10.txt; the messages carry the fields planner/guest_match.py sends
//! (`source_ability`, `floating`).

use std::collections::HashMap;

use lorcana_engine::{Game, How, Move, KW_BODYGUARD, KW_RECKLESS, MAX_SLOTS};
use lorcana_guest::Session;
use serde_json::{json, Value};

const FILLER: &str = "Abigail & Amelia - Gossiping Geese"; // 2 ⬡, 2/2, 2 ◊, no text, inkable
const TOD: &str = "Tod - All Alone"; // 1 ⬡ character, no text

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

/// A decide for seat 0 on `turn`, its own turn, with `extra` merged into `state`.
fn decide(turn: u64, mine: Value, theirs: Value, extra: Value) -> Value {
    let mut state = json!({"turn": turn, "active": 0, "first_player": 0, "you": 0, "players": [mine, theirs],
                           "bag": [], "pending": [], "choice": null, "singing": null, "global_effects": []});
    if let (Some(state), Some(extra)) = (state.as_object_mut(), extra.as_object()) {
        for (k, v) in extra {
            state.insert(k.clone(), v.clone());
        }
    }
    json!({"type": "decide", "game": "loader-test", "decision": 1, "you": 0, "turn": turn, "prompt": "",
           "moves": [], "state": state, "actions": [{"id": 0, "kind": "end"}]})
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

fn grant_row(card: &str, index: u64, turn: u64) -> Value {
    json!({"changes": {"strength": 2}, "keywords": {}, "restrictions": [], "permissions": [], "abilities": [""],
           "applied_by": 0, "active_now": true, "from_turn": null, "until": {"turn": turn, "phase": "end"},
           "source_ability": {"card": card, "index": index}})
}

/// Mulan - Martial Arts Master, WAY OF THE HERO: "chosen character gets +2 ¤ and gains 'Whenever
/// this character challenges another character, draw a card' this turn." Rule 6.1.13.4: the gained
/// triggered ability is the character's own for the turn, so it triggers when the loaded character
/// challenges; each instance triggers on its own (two Mulans: two cards).
#[test]
fn mulan_granted_ability_draws_when_the_character_challenges() {
    let s = session(&["Mulan - Martial Arts Master"]);
    let drawn = |rows: Value| {
        let mut me = card(1, FILLER, true, [4, 2, 2]);
        me["lasting_effects"] = rows;
        let them = player(1, 3, None, vec![card(2, FILLER, false, [2, 2, 2])]);
        let (mut g, map) = load(&s, &decide(5, player(0, 3, Some(vec![]), vec![me]), them, json!({})));
        let before = g.hand_len(0);
        g.apply(Move::Challenge { attacker: map[&1], defender: map[&2] });
        settle(&mut g);
        g.hand_len(0) - before
    };
    assert_eq!(drawn(json!([grant_row("Mulan - Martial Arts Master", 0, 5)])), 1);
    let mut twice = grant_row("Mulan - Martial Arts Master", 0, 5);
    twice["changes"] = json!({});
    assert_eq!(drawn(json!([grant_row("Mulan - Martial Arts Master", 0, 5), twice])), 2);
}

/// Powhatan's Staff, STEP FORWARD: "The next character you play this turn enters play exerted and
/// gains Bodyguard until the start of your next turn." Rule 6.7.9: the pending row applies as the
/// next character is played, so the character played from the loaded position enters exerted with
/// Bodyguard.
#[test]
fn powhatans_staff_next_character_enters_exerted_with_bodyguard() {
    let staff = "Powhatan's Staff";
    let s = session(&[staff]);
    let row = json!({"kind": "next_entry", "player": 0, "applied_by": 0, "until": {"turn": 5, "phase": "end"},
                     "filter": {"type": "Character"}, "exerted": true, "keywords": {"Bodyguard": 1},
                     "grant_duration": "next_start", "source_ability": {"card": staff, "index": 0}});
    let me = player(0, 3, Some(vec![FILLER]), vec![card(3, staff, false, [0, 0, 0])]);
    let (mut g, map) = load(&s, &decide(5, me, player(1, 3, None, vec![]), json!({"player_effects": [row]})));
    let play = moves(&g)
        .into_iter()
        .find(|m| matches!(m, Move::Play { hand: 0, how: How::Cast { .. } }))
        .expect("the character can be played");
    g.apply(play);
    settle(&mut g);
    let known: Vec<u8> = map.values().copied().collect();
    let slot = (0..MAX_SLOTS as u8)
        .find(|s| !known.contains(s) && g.test_card_at(*s).is_some())
        .expect("the played character is in play");
    assert!(g.test_exerted(slot), "the next character enters play exerted");
    assert_ne!(g.test_keywords(slot) & KW_BODYGUARD, 0, "and gains Bodyguard");
}

/// Remember Me: "For the rest of this turn, you may play characters from your discard. If you do,
/// they enter play exerted and you can't play characters with the same name as characters you
/// played this way this turn." The loaded permission offers the play from the discard; a name
/// already played this way (`used_names`) is not offered again. The Black Cauldron, RISE AND JOIN
/// ME!: "This turn, you may play characters from under this item."
#[test]
fn this_turns_play_permissions_offer_their_plays() {
    let s = session(&["Remember Me", "The Black Cauldron", TOD]);
    let from_discard = |used: Value| {
        let mut me = player(0, 9, Some(vec![]), vec![]);
        me["discard"] = json!([TOD]);
        let row = json!({"kind": "play_permission", "player": 0, "applied_by": 0, "until": {"turn": 5, "phase": "end"},
                         "zone": "discard", "filter": {"type": "Character"}, "forced_exerted": true, "name_lock": true,
                         "used_names": used, "source": null,
                         "source_ability": {"card": "Remember Me", "index": 0}});
        let (g, _) = load(&s, &decide(5, me, player(1, 3, None, vec![]), json!({"player_effects": [row]})));
        moves(&g).iter().any(|m| matches!(m, Move::PlayRule { zone: 1, .. }))
    };
    assert!(from_discard(json!([])), "Remember Me's permission offers Tod from the discard");
    assert!(!from_discard(json!(["Tod"])), "a name played this way this turn can't be played again");

    let mut cauldron = card(3, "The Black Cauldron", false, [0, 0, 0]);
    cauldron["under"] = json!([{"faceup": true, "card": TOD}]);
    let row = json!({"kind": "play_permission", "player": 0, "applied_by": 0, "until": {"turn": 5, "phase": "end"},
                     "zone": "under", "filter": {"type": "Character"}, "forced_exerted": false, "name_lock": false,
                     "used_names": [], "source": 3, "source_ability": {"card": "The Black Cauldron", "index": 1}});
    let me = player(0, 9, Some(vec![]), vec![cauldron]);
    let (g, _) = load(&s, &decide(5, me, player(1, 3, None, vec![]), json!({"player_effects": [row]})));
    assert!(moves(&g).iter().any(|m| matches!(m, Move::PlayRule { zone: 2, .. })), "Tod is offered from under the item");
}

/// Medallion Weights, DISCIPLINE AND STRENGTH: "Chosen character gets +2 ¤ this turn. Whenever they
/// challenge another character this turn, you may draw a card." Rule 6.2.7.1: the floating
/// triggered ability exists outside the bag until the turn ends, about the chosen character only:
/// it may draw when that character challenges, not when another one does.
#[test]
fn medallion_weights_float_draws_only_for_its_character() {
    let weights = "Medallion Weights";
    let s = session(&[weights]);
    let float = json!({"controller": 0, "source": 5, "source_ability": {"card": weights, "index": 0}, "bound": 1,
                       "once": false, "until": {"turn": 5, "phase": "end"}});
    let me = player(0, 3, Some(vec![]), vec![card(1, FILLER, true, [2, 2, 2]), card(3, FILLER, true, [2, 2, 2]),
                                             card(5, weights, false, [0, 0, 0])]);
    let them = player(1, 3, None, vec![card(2, FILLER, false, [2, 2, 2]), card(4, FILLER, false, [2, 2, 2])]);
    let (mut g, map) = load(&s, &decide(5, me, them, json!({"floating": [float]})));
    g.apply(Move::Challenge { attacker: map[&3], defender: map[&2] });
    settle(&mut g);
    assert_eq!(g.hand_len(0), 0, "another character's challenge draws nothing");
    g.apply(Move::Challenge { attacker: map[&1], defender: map[&4] });
    settle(&mut g);
    assert_eq!(g.hand_len(0), 1, "the chosen character's challenge may draw a card");
}

/// John Silver - Alien Pirate, PICK YOUR FIGHTS: "chosen opposing character gains Reckless during
/// their next turn." Rule 6.1.13.1: a "during" effect applies only in that period, so the loaded
/// grant (`from_turn` 6, not active yet) gives nothing in the granting turn and Reckless in the
/// target's turn.
#[test]
fn john_silver_reckless_waits_for_the_targets_turn() {
    let s = session(&["John Silver - Alien Pirate"]);
    let mut target = card(2, FILLER, true, [2, 2, 2]);
    target["lasting_effects"] = json!([{"changes": {}, "keywords": {"Reckless": 1}, "restrictions": [], "permissions": [],
                                        "abilities": [], "applied_by": 0, "active_now": false, "from_turn": 6,
                                        "until": {"turn": 6, "phase": "end"}}]);
    let me = player(0, 3, Some(vec![]), vec![card(1, "John Silver - Alien Pirate", true, [5, 5, 2])]);
    let (mut g, map) = load(&s, &decide(5, me, player(1, 3, None, vec![target]), json!({})));
    let slot = map[&2];
    assert_eq!(g.test_keywords(slot) & KW_RECKLESS, 0, "not in the granting turn");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.summary()["turn"], 6);
    assert_ne!(g.test_keywords(slot) & KW_RECKLESS, 0, "Reckless in the target's turn");
}

/// "This turn, you may ink an additional card" (`ink_allowance`; rule 4.2.3.1: an effect allowing
/// additional cards into the inkwell adjusts 4.2.3's once-per-turn limit while it applies). No Core
/// card makes one, but the referee may send it: with one card inked, a second may be inked.
#[test]
fn an_ink_allowance_lets_a_second_card_be_inked() {
    let s = session(&[]);
    let inks = |rows: Value| {
        let me = player(0, 3, Some(vec![FILLER]), vec![]);
        let (g, _) = load(&s, &decide(5, me, player(1, 3, None, vec![]), json!({"player_effects": rows})));
        moves(&g).contains(&Move::Ink(0))
    };
    assert!(!inks(json!([])), "one card a turn");
    assert!(inks(json!([{"kind": "ink_allowance", "player": 0, "applied_by": 0, "until": {"turn": 5, "phase": "end"},
                         "additional": 1}])));
}
