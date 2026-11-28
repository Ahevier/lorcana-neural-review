//! The position loader: a position rebuilt from the referee's visible state keeps the turn state
//! that changes legal moves and outcomes (planner/GUEST_PROTOCOL.md, `state`). Each test loads one
//! hand-built `decide` message through `Session::load_position`, as the self-check does.

use std::collections::HashMap;

use lorcana_engine::{Game, How, Move};
use lorcana_guest::Session;
use serde_json::{json, Value};

const FILLER: &str = "Abigail & Amelia - Gossiping Geese"; // 2 ⬡, 2/2, 2 ◊, no text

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

fn board_line(g: &Game, seat: usize, name: &str) -> String {
    g.summary()["players"][seat]["board"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|v| v.as_str())
        .find(|line| line.starts_with(name))
        .unwrap_or_default()
        .to_string()
}

/// Rapunzel - Escaping the Tower: "Once during your turn, you may discard a card to …". The
/// referee's `used_this_turn` must stop a second activation, as Python's `resolved_counts` does.
#[test]
fn used_once_per_turn_ability_is_not_offered_again() {
    let rapunzel = "Rapunzel - Escaping the Tower";
    let s = session(&[rapunzel]);
    let mut me = card(1, rapunzel, true, [2, 3, 1]);
    let fresh = decide(5, player(0, 3, Some(vec![FILLER]), vec![me.clone()]), player(1, 3, None, vec![]), json!({}));
    let (g, map) = load(&s, &fresh);
    let slot = map[&1];
    assert!(moves(&g).iter().any(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot)));

    me["used_this_turn"] = json!([{"kind": "ability", "index": 0, "uses": 1, "text": "THE CALL OF ADVENTURE"}]);
    let used = decide(5, player(0, 3, Some(vec![FILLER]), vec![me]), player(1, 3, None, vec![]), json!({}));
    let (g, map) = load(&s, &used);
    let slot = map[&1];
    assert!(!moves(&g).iter().any(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot)));
}

/// Baloo - Delivery Pilot: "This character can't quest or challenge unless you got an ink drop
/// this turn." Only this turn's `gain_drop` event lets him quest; the batch event alone does not.
#[test]
fn turn_history_drives_this_turn_conditions() {
    let baloo = "Baloo - Delivery Pilot";
    let s = session(&[baloo]);
    let me = || player(0, 3, Some(vec![]), vec![card(1, baloo, true, [2, 4, 2])]);
    let quests = |history: Value| {
        let (g, map) = load(&s, &decide(5, me(), player(1, 3, None, vec![]), json!({"turn_history": history})));
        moves(&g).contains(&Move::Quest(map[&1]))
    };
    assert!(!quests(json!([])));
    assert!(!quests(json!([{"event": "gain_drops", "player": 0}])));
    assert!(!quests(json!([{"event": "gain_drop", "player": 1}])));
    assert!(quests(json!([{"event": "turn_start", "player": 0}, {"event": "gain_drop", "player": 0},
                          {"event": "gain_drops", "player": 0}])));
}

/// A timed "can challenge ready characters this turn" (`permissions: ["challenge_ready"]`) lets
/// the character challenge a ready one; without it only exerted characters can be challenged.
#[test]
fn lasting_permission_lets_a_character_challenge_ready_ones() {
    let s = session(&[]);
    let mut me = card(1, FILLER, true, [2, 2, 2]);
    let them = || player(1, 3, None, vec![card(2, FILLER, true, [2, 2, 2])]);
    let challenges = |g: &Game| moves(g).iter().filter(|m| matches!(m, Move::Challenge { .. })).count();
    let (g, _) = load(&s, &decide(5, player(0, 3, Some(vec![]), vec![me.clone()]), them(), json!({})));
    assert_eq!(challenges(&g), 0);
    me["lasting_effects"] = json!([{"changes": {}, "keywords": {}, "restrictions": [], "permissions": ["challenge_ready"],
                                    "abilities": [], "applied_by": 0, "active_now": true, "from_turn": null,
                                    "until": {"turn": 5, "phase": "end"}}]);
    let (g, _) = load(&s, &decide(5, player(0, 3, Some(vec![]), vec![me]), them(), json!({})));
    assert_eq!(challenges(&g), 1);
}

/// A timed +1 ◊ and Challenger +2 already counted in the shown values are not counted twice, and
/// the timed Challenger deals its damage: 2 + 2 = 4 to a 2/5 defender.
#[test]
fn timed_stats_and_challenger_load_once() {
    let s = session(&["Abuelita - Loving Grandmother"]);
    let mut me = card(1, FILLER, true, [2, 2, 3]);
    me["keywords"] = json!({"Challenger": 2});
    me["lasting_effects"] = json!([{"changes": {"lore": 1}, "keywords": {"Challenger": 2}, "restrictions": [],
                                    "permissions": [], "abilities": [], "applied_by": 0, "active_now": true,
                                    "from_turn": null, "until": {"turn": 6, "phase": "start"}}]);
    let mut target = card(2, "Abuelita - Loving Grandmother", false, [3, 3, 2]);
    target["willpower"] = json!(5);
    let msg = decide(5, player(0, 3, Some(vec![]), vec![me]), player(1, 3, None, vec![target]), json!({}));
    let (mut g, map) = load(&s, &msg);
    assert!(board_line(&g, 0, FILLER).ends_with("s2w2l3"), "{}", board_line(&g, 0, FILLER));
    assert!(board_line(&g, 1, "Abuelita").ends_with("s3w5l2"), "{}", board_line(&g, 1, "Abuelita"));
    g.apply(Move::Challenge { attacker: map[&1], defender: map[&2] });
    while !g.is_settled() {
        let next = moves(&g)[0];
        g.apply(next);
    }
    assert!(board_line(&g, 1, "Abuelita").contains("|dmg4|"), "{}", board_line(&g, 1, "Abuelita"));
}

/// This turn's +2 ¤ (Python `modifiers`) ends with the turn; a timed +1 ¤ "until the start of
/// your next turn" outlasts it.
#[test]
fn this_turn_change_ends_with_the_turn_and_timed_one_lasts() {
    let s = session(&[]);
    let mut me = card(1, FILLER, true, [5, 2, 2]);
    me["modifiers"] = json!({"strength": 2});
    me["lasting_effects"] = json!([{"changes": {"strength": 1}, "keywords": {}, "restrictions": [], "permissions": [],
                                    "abilities": [], "applied_by": 0, "active_now": true, "from_turn": null,
                                    "until": {"turn": 7, "phase": "start"}}]);
    let msg = decide(5, player(0, 3, Some(vec![]), vec![me]), player(1, 3, None, vec![]), json!({}));
    let (mut g, _) = load(&s, &msg);
    assert!(board_line(&g, 0, FILLER).ends_with("s5w2l2"), "{}", board_line(&g, 0, FILLER));
    g.apply(Move::EndTurn);
    while !g.is_settled() {
        let next = moves(&g)[0];
        g.apply(next);
    }
    assert_eq!(g.summary()["turn"], 6);
    assert!(board_line(&g, 0, FILLER).ends_with("s3w2l2"), "{}", board_line(&g, 0, FILLER));
}

/// A player-level "can't play …" row (`player_effects`, applied_rules.py `rule_play_forbidden`)
/// keeps the other player from playing the cards its filter takes.
#[test]
fn play_forbidden_row_blocks_the_matching_cards() {
    let action = "Card Advantage";
    let s = session(&[action]);
    let plays = |extra: Value| {
        let msg = decide(5, player(0, 5, Some(vec![action, FILLER]), vec![]), player(1, 3, None, vec![]), extra);
        let (g, _) = load(&s, &msg);
        let names: Vec<String> = moves(&g)
            .iter()
            .filter_map(|m| match m {
                Move::Play { hand, how: How::Cast { .. } } => Some(g.db.cards[g.hand_card(0, *hand) as usize].full_name.clone()),
                _ => None,
            })
            .collect();
        names
    };
    assert!(plays(json!({})).iter().any(|n| n == action));
    let forbid = json!({"player_effects": [{"kind": "play_forbidden", "player": 1, "applied_by": 1,
                                            "until": {"turn": 6, "phase": "start"}, "filter": {"type": "Action"},
                                            "minimum_cost": 0, "cards": [action]}]});
    let blocked = plays(forbid);
    assert!(!blocked.iter().any(|n| n == action), "{blocked:?}");
    assert!(blocked.iter().any(|n| n == FILLER));
}

/// The referee counts every player's turn; the engine's "first turn" discounts count rounds. On
/// turn 2 the second player is on its first turn: Angel - Siren Singer's underdog discount holds.
#[test]
fn second_players_first_turn_is_round_one() {
    let angel = "Angel - Siren Singer";
    let mut msg = decide(2, player(0, 3, Some(vec![angel]), vec![]), player(1, 3, None, vec![]), json!({}));
    msg["state"]["active"] = json!(0);
    msg["state"]["first_player"] = json!(1);
    let mut s2 = Session::new();
    let deck = json!([{"name": FILLER, "count": 30}, {"name": angel, "count": 2}]);
    s2.reply(&json!({"type": "game_start", "game": "loader-test", "you": 0, "first_player": 1, "decks": [deck.clone(), deck], "cards": {}}));
    let (g, _) = s2.load_position(&msg).expect("loads");
    let cost = g.db.cards[g.db.get(angel).unwrap() as usize].cost;
    // Ready ink one short of the printed cost: only the discount makes the play legal.
    let mut short = msg.clone();
    short["state"]["players"][0]["ready_ink"] = json!(cost - 1);
    short["state"]["players"][0]["ink"] = json!(cost - 1);
    let (g, _) = s2.load_position(&short).expect("loads");
    assert!(moves(&g).iter().any(|m| matches!(m, Move::Play { how: How::Cast { .. }, .. })), "no discounted play");
}

/// "Can't ready at the start of their next turn" (Python `target_next_ready`): the referee row
/// lasts until that ready step, and the character stays exerted through it.
#[test]
fn cant_ready_until_the_ready_step_holds_through_it() {
    let s = session(&[]);
    let mut theirs = card(2, FILLER, false, [2, 2, 2]);
    theirs["restricted"] = json!([]);
    theirs["lasting_effects"] = json!([{"changes": {}, "keywords": {}, "restrictions": ["ready"], "permissions": [],
                                        "abilities": [], "applied_by": 0, "active_now": false, "from_turn": 6,
                                        "from_phase": "ready", "until": {"turn": 6, "phase": "ready"}}]);
    let msg = decide(5, player(0, 3, Some(vec![]), vec![]), player(1, 3, None, vec![theirs]), json!({}));
    let (mut g, _) = load(&s, &msg);
    g.apply(Move::EndTurn);
    while !g.is_settled() {
        let next = moves(&g)[0];
        g.apply(next);
    }
    assert_eq!(g.summary()["turn"], 6);
    assert!(board_line(&g, 1, FILLER).contains("|X|"), "{}", board_line(&g, 1, FILLER));
}

/// A board card shown with its printed stats.
fn printed(s: &Session, uid: u32, name: &str) -> Value {
    let def = &s.db().cards[s.db().get(name).expect("card in the catalog") as usize];
    card(uid, name, true, [def.strength as i64, def.willpower as i64, def.lore as i64])
}

/// Raksha - Fearless Mother: "Once during your turn, you may pay 1 less to move this character to
/// a location." A move discount already used this turn (`used_this_turn` kind `move_discount`,
/// Python's `move:` key, counted by static_rules.py `consume_move_discounts`) is spent, so with 1
/// ink Beast's Castle - Overrun by the Vine (move cost 2) is out of reach.
#[test]
fn used_move_discount_is_spent_for_the_turn() {
    let raksha = "Raksha - Fearless Mother";
    let castle = "Beast's Castle - Overrun by the Vine";
    let s = session(&[raksha, castle]);
    assert_eq!(s.db().cards[s.db().get(castle).unwrap() as usize].move_cost, 2);
    let moves_there = |me: Value| {
        let board = vec![me, printed(&s, 2, castle)];
        let (g, map) = load(&s, &decide(5, player(0, 1, Some(vec![]), board), player(1, 3, None, vec![]), json!({})));
        moves(&g).contains(&Move::Relocate { character: map[&1], location: map[&2] })
    };
    let mut me = printed(&s, 1, raksha);
    assert!(moves_there(me.clone()), "1 ink pays 2 - 1");
    me["used_this_turn"] = json!([{"kind": "move_discount", "index": 0, "uses": 1, "text": "ON PATROL"}]);
    assert!(!moves_there(me), "the discount is spent for this turn");
}

/// Merlin's Wand: "… You pay 1 less for the next card you play with that name this turn." Its
/// `payment_modifier` row has the filter `{"names": [name]}` (cost_patterns.py
/// `start_cost_pattern`), which no card filter of the catalog matches for Ariel among these decks
/// (the other Princesses are Heroes of the same costs and stories): the loader takes the row as
/// that printed name, so every Ariel costs 1 less and no other card does.
#[test]
fn named_discount_row_loads_as_its_name() {
    let ariels = ["Ariel - Adventurous Collector", "Ariel - Curious Traveler", "Ariel - Determined Mermaid"];
    let others = ["Aurora - Delightful Musician", "Belle - Untrained Mystic", "Aurora - Regal Princess", "Beast - Fierce Defender"];
    let mut decklist: Vec<&str> = ariels.to_vec();
    decklist.extend(others);
    let s = session(&decklist);
    let row = json!({"player_effects": [{"kind": "payment_modifier", "player": 0, "applied_by": 0,
                                         "until": {"turn": 5, "phase": "end"}, "amount": 1,
                                         "filter": {"names": ["Ariel"]}, "shift_only": false, "cards": ariels}]});
    // With one ink less than its printed cost, a card is cast only when the discount takes it.
    let cast_short = |name: &str, extra: Value| {
        let cost = s.db().cards[s.db().get(name).unwrap() as usize].cost;
        let (g, _) = load(&s, &decide(5, player(0, cost - 1, Some(vec![name]), vec![]), player(1, 3, None, vec![]), extra));
        moves(&g).iter().any(|m| matches!(m, Move::Play { how: How::Cast { .. }, .. }))
    };
    for name in ariels.iter().chain(others.iter()) {
        assert!(!cast_short(name, json!({})), "{name} without the row");
    }
    for name in ariels {
        assert!(cast_short(name, row.clone()), "{name} is named Ariel");
    }
    for name in others {
        assert!(!cast_short(name, row.clone()), "{name} is not");
    }
}

/// Rapunzel - Ready for Adventure's damage barrier ("until the start of your next turn, the next
/// time they would be dealt damage they take no damage instead") comes as a `lasting_effects` row
/// with `damage_barrier`, and Lilo - Bundled Up's prevention used this turn ("the first time this
/// character would take damage") as `used_this_turn` kind `damage_prevention` (planner/guest_match.py
/// `_lasting`, `_used`). Both are the card's own state: with both left her player chooses which
/// replaces the challenge damage (rule 6.5.7); with her prevention used the barrier replaces it;
/// with neither she takes it and is banished. The loader used to drop both.
#[test]
fn damage_barrier_and_used_prevention_load() {
    let lilo = "Lilo - Bundled Up";
    let s = session(&[lilo]);
    let barrier = json!([{"changes": {}, "keywords": {}, "restrictions": [], "permissions": [], "abilities": [],
                          "applied_by": 1, "active_now": true, "from_turn": 4,
                          "until": {"turn": 6, "phase": "start"}, "damage_barrier": true}]);
    let used = json!([{"kind": "damage_prevention", "index": 0, "uses": 1, "text": "EXTRA LAYERS"}]);
    let challenge = |effects: Value, used: Value| {
        let mut target = card(2, lilo, false, [1, 2, 2]);
        target["lasting_effects"] = effects;
        target["used_this_turn"] = used;
        let mine = player(0, 3, Some(vec![]), vec![card(1, FILLER, true, [2, 2, 2])]);
        let (mut g, map) = load(&s, &decide(5, mine, player(1, 3, None, vec![target]), json!({})));
        g.apply(Move::Challenge { attacker: map[&1], defender: map[&2] });
        g
    };
    let both = challenge(barrier.clone(), json!([]));
    assert_eq!(both.to_move(), 1, "Lilo's player chooses");
    assert_eq!(moves(&both), vec![Move::Choose(0), Move::Choose(1)]);
    let barrier_only = challenge(barrier, used.clone());
    assert!(barrier_only.is_settled());
    assert!(board_line(&barrier_only, 1, lilo).contains("|dmg0|"), "{}", board_line(&barrier_only, 1, lilo));
    let neither = challenge(json!([]), used);
    assert!(neither.is_settled());
    assert_eq!(board_line(&neither, 1, lilo), "", "banished");
}

/// A lasting "… gains the Detective classification until the start of your next turn" row
/// (Detective's Badge; durations.py `add_timed` keeps `classifications`) loads as that
/// classification, which the card didn't have.
#[test]
fn lasting_classification_row_gives_the_classification() {
    let s = session(&[]);
    let mut me = card(1, FILLER, true, [2, 2, 2]);
    let (g, map) = load(&s, &decide(5, player(0, 3, Some(vec![]), vec![me.clone()]), player(1, 3, None, vec![]), json!({})));
    assert!(!g.test_has_class(map[&1], "Detective"), "not printed");
    me["lasting_effects"] = json!([{"changes": {}, "keywords": {}, "restrictions": [], "permissions": [],
                                    "abilities": [], "classifications": ["Detective"], "applied_by": 0,
                                    "active_now": true, "from_turn": null, "until": {"turn": 7, "phase": "start"}}]);
    let (g, map) = load(&s, &decide(5, player(0, 3, Some(vec![]), vec![me]), player(1, 3, None, vec![]), json!({})));
    assert!(g.test_has_class(map[&1], "Detective"), "given by the lasting row");
}

/// Ancestral Guitar's "Chosen character gains Singer and counts as having +2 cost to sing songs this
/// turn", as the referee lists it (`keywords: {Singer: 0}`, `singing_bonus: 2`; guest_match.py
/// `_lasting`): the filler (cost 2) counts as cost 4 to sing (8.11.3), so it may sing a cost-4
/// song. The loader used to drop the bonus.
#[test]
fn lasting_singing_bonus_counts_when_singing() {
    let song = "Lost in the Woods"; // cost 4
    let s = session(&[song]);
    let mut me = card(1, FILLER, true, [2, 2, 2]);
    let sings = |g: &Game| moves(g).iter().any(|m| matches!(m, Move::Play { how: How::Sing { .. }, .. }));
    let (g, _) = load(&s, &decide(5, player(0, 0, Some(vec![song]), vec![me.clone()]), player(1, 3, None, vec![]), json!({})));
    assert!(!sings(&g), "cost 2 can't sing a cost-4 song");
    me["keywords"] = json!({"Singer": 0});
    me["lasting_effects"] = json!([{"changes": {}, "keywords": {"Singer": 0}, "restrictions": [], "permissions": [],
                                    "abilities": [], "applied_by": 0, "active_now": true, "from_turn": null,
                                    "until": {"turn": 5, "phase": "end"}, "singing_bonus": 2}]);
    let (g, _) = load(&s, &decide(5, player(0, 0, Some(vec![song]), vec![me]), player(1, 3, None, vec![]), json!({})));
    assert!(sings(&g), "cost 2 + 2 sings it");
}
