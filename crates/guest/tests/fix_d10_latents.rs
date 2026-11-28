//! Unit d10_latents (known issue D10, its latent loader items): a position rebuilt from the referee's
//! `decide` message (`Session::load_position`, as the self-check does) either holds what the referee's
//! state says, as the rules make it, or is refused with an error naming what this loader can't hold.
//! No Core card reaches the refused paths (Python makes none of those rows), so where a test needs a
//! card text no Core card has, it edits that card's program in a copy of the catalog and says so.
//! Rules references are to references/rules-2026-10.txt; card texts are the current ones in
//! data/allCards.json (rule 1.1.5); the messages carry the fields planner/guest_match.py sends.
//!
//! 1. A floating triggered ability whose card has left play (the referee's `floating` row with
//!    `source` null): it exists on its own (6.2.7.1) and loads with no source when it never refers to
//!    that card, as every Core one; one that does would read that card's last known characteristics
//!    (6.7.7), which the protocol doesn't carry, so the position is refused.
//! 2. When a lasting row starts (`from_phase`): the engine starts a waiting row in the Ready step's
//!    readying (3.2.1.1) only when it ends with that step, any other after it (3.2.1.2); a row whose
//!    `from_phase` says another moment is refused.
//! 3. An ink allowance (4.2.3.1) loads only when it ends with this turn, as the engine keeps it.
//! 4. Rule 8.1.2 for a loaded Singer runs once every card's stats and Singer are loaded.
//! 5. A `decide` that offers no actions is counted as skipped by the self-check.

use std::collections::HashMap;
use std::io::Write;
use std::process::{Command, Stdio};
use std::sync::Arc;

use lorcana_engine::{CardDb, Game, How, Move};
use lorcana_guest::Session;
use serde_json::{json, Value};

const FILLER: &str = "Abigail & Amelia - Gossiping Geese"; // 2 ⬡, 2/2, 2 ◊, Sapphire, no text, inkable
const YAMA: &str = "Yama - Notorious Criminal"; // 4/4/2; KEEP 'EM COMING
const WEIGHTS: &str = "Medallion Weights";
const WILLOW: &str = "Wisdom of the Willow";
const OLYMPUS: &str = "Next Stop, Olympus";
const MICKEY: &str = "Mickey Mouse - Amber Champion"; // cost 4, 2/5/1; FRIENDLY CHORUS
const ELISA: &str = "Elisa Maza - Intrepid Investigator"; // SPECIAL DETAIL
const LET_IT_GO: &str = "Let It Go"; // a cost-5 song

fn session_on(db: Arc<CardDb>, cards: &[&str]) -> Session {
    let mut deck: Vec<Value> = vec![json!({"name": FILLER, "count": 30})];
    deck.extend(cards.iter().map(|name| json!({"name": name, "count": 2})));
    let mut s = Session::with_db(db);
    let reply = s.reply(&json!({"type": "game_start", "game": "loader-test", "you": 0, "first_player": 0,
                                 "decks": [deck.clone(), deck], "cards": {}}));
    assert_eq!(reply["type"], "ready", "{reply}");
    s
}

fn session(cards: &[&str]) -> Session {
    session_on(lorcana_engine::db(), cards)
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
    s.load_position(message).unwrap_or_else(|error| panic!("the position loads: {error}"))
}

/// The loader refuses the message, with an error naming each of `names`.
fn refused(s: &Session, message: &Value, names: &[&str]) -> String {
    let error = match s.load_position(message) {
        Ok(_) => panic!("the position loaded; it must be refused, naming {names:?}"),
        Err(error) => error,
    };
    for name in names {
        assert!(error.contains(name), "the refusal names {name:?}: {error}");
    }
    error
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

fn float(source: Value, ability: &str, bound: Value, once: bool) -> Value {
    json!({"controller": 0, "source": source, "source_ability": {"card": ability, "index": 0}, "bound": bound,
           "once": once, "until": {"turn": 5, "phase": "end"}})
}

fn lasting(changes: Value, from_turn: Value, from_phase: Option<&str>, until: Value) -> Value {
    let mut row = json!({"changes": changes, "keywords": {}, "restrictions": [], "permissions": [], "abilities": [],
                         "applied_by": 0, "active_now": from_turn.is_null(), "from_turn": from_turn, "until": until});
    if let Some(phase) = from_phase {
        row["from_phase"] = json!(phase);
    }
    row
}

fn index_of(db: &CardDb, name: &str) -> u16 {
    db.get(name).unwrap_or_else(|| panic!("no card {name}"))
}

// ---- 1. A floating triggered ability whose card has left play ----

/// Census: the Core catalog's floating triggered abilities are those of these four cards (every
/// `spawn_trigger` program; Mystical Inkcaster's end-of-turn banish is a delayed one its play rule
/// makes), and each loads with no source card (`float_loads_without_source`): Wisdom of the Willow
/// and Next Stop, Olympus are actions, never in play, and Medallion Weights' "you may draw a card"
/// and Yama - Notorious Criminal's "get 1 ink drop" never refer to their card. A new card with a
/// floating ability makes this test name it.
#[test]
fn core_floating_abilities_load_without_their_card() {
    let db = lorcana_engine::db();
    let floats = db.lab.reveals.iter().filter(|r| r.spawn_eff != 0 && !r.pr_rush_end_banish).count();
    assert_eq!(floats, 4, "the Core catalog's floating abilities");
    let (g, _) = load(&session(&[]), &decide(5, player(0, 3, Some(vec![]), vec![]), player(1, 3, None, vec![]), json!({})));
    for name in [WEIGHTS, OLYMPUS, WILLOW, YAMA] {
        assert!(g.float_loads_without_source(index_of(&db, name), 0), "{name} loads without its card");
    }
}

/// Yama - Notorious Criminal, KEEP 'EM COMING: "Whenever one of your characters challenges another
/// character this turn, get 1 ink drop." Yama has left play (the referee's `source` is null) and the
/// floating ability still exists (6.2.7.1): a challenge still gets the ink drop. Medallion Weights,
/// DISCIPLINE AND STRENGTH ("Whenever they challenge another character this turn, you may draw a
/// card"), with the item gone: the chosen character's challenge still may draw. Neither refers to the
/// card that left (7.1.6), so neither needs it. Pins: both already loaded this way.
#[test]
fn a_core_floating_ability_whose_card_left_play_still_triggers() {
    let s = session(&[YAMA, WEIGHTS]);
    let board = || {
        let me = player(0, 3, Some(vec![]), vec![card(1, FILLER, true, [2, 2, 2])]);
        let them = player(1, 3, None, vec![card(2, FILLER, false, [2, 2, 2])]);
        (me, them)
    };
    let (me, them) = board();
    let (mut g, map) = load(&s, &decide(5, me, them, json!({"floating": [float(Value::Null, YAMA, Value::Null, false)]})));
    let drops = g.ink_drops(0);
    g.apply(Move::Challenge { attacker: map[&1], defender: map[&2] });
    settle(&mut g);
    assert_eq!(g.ink_drops(0), drops + 1, "Yama's floating ability gets the ink drop without Yama");

    let (me, them) = board();
    let (mut g, map) = load(&s, &decide(5, me, them, json!({"floating": [float(Value::Null, WEIGHTS, json!(1), false)]})));
    g.apply(Move::Challenge { attacker: map[&1], defender: map[&2] });
    settle(&mut g);
    assert_eq!(g.hand_len(0), 1, "the Weights' floating ability may draw without the item");
}

/// Yama - Notorious Criminal's program edited (no Core card has this text) to "Whenever one of your
/// characters challenges another character this turn, get ink drops equal to this character's ¤":
/// the floating ability now reads Yama's strength. With Yama in play (`source` his uid) it reads his
/// 4 ¤. Once Yama has left play it would read his last known ¤ (6.7.7), which the referee's row
/// doesn't carry (`source` null), and this engine keeps it only for a card it saw leave
/// (`Trail::snap`): loaded with no source it would get 0 drops, silently. The position is refused,
/// naming the ability and the rule.
#[test]
fn a_floating_ability_that_reads_its_departed_card_is_refused() {
    let mut copy = (*lorcana_engine::db()).clone();
    let yama = index_of(&copy, YAMA);
    let first = copy.lab.cards[copy.cards[yama as usize].lab_ix as usize].effects as usize;
    let ability = copy.lab.effects[first];
    let spawn = (ability.ops..ability.ops + ability.nops)
        .map(|i| copy.lab.ops[i as usize])
        .find(|op| format!("{:?}", op.kind) == "SpawnTrigger")
        .expect("KEEP 'EM COMING creates a floating ability");
    let floating = copy.lab.reveals[spawn.ext as usize].spawn_eff as usize;
    let at = copy.lab.effects[floating].ops as usize;
    assert_eq!(format!("{:?}", copy.lab.ops[at].kind), "GainDrops", "get 1 ink drop");
    let strength = copy
        .lab
        .qtys
        .iter()
        .position(|q| format!("{q:?}") == "SourceStat(1)")
        .expect("a Core quantity reads its card's ¤ (Wreck-It Ralph - Raging Wrecker)");
    copy.lab.ops[at].qty = strength as u16;
    let db = Arc::new(copy);
    let s = session_on(db.clone(), &[YAMA]);
    let board = |with_yama: bool| {
        let mut mine = vec![card(1, FILLER, true, [2, 2, 2])];
        if with_yama {
            mine.push(card(7, YAMA, false, [4, 4, 2]));
        }
        (player(0, 3, Some(vec![]), mine), player(1, 3, None, vec![card(2, FILLER, false, [2, 2, 2])]))
    };

    let (me, them) = board(true);
    let (mut g, map) = load(&s, &decide(5, me, them, json!({"floating": [float(json!(7), YAMA, Value::Null, false)]})));
    assert!(!g.float_loads_without_source(yama, 0), "the edited ability reads its card");
    g.apply(Move::Challenge { attacker: map[&1], defender: map[&2] });
    settle(&mut g);
    assert_eq!(g.ink_drops(0), 4, "Yama in play: drops equal to his 4 ¤");

    let (me, them) = board(false);
    refused(
        &s,
        &decide(5, me, them, json!({"floating": [float(Value::Null, YAMA, Value::Null, false)]})),
        &["floating ability", YAMA, "6.7.7", "last known characteristics"],
    );
}

// ---- 2. When a lasting row starts ----

/// "Can't ready at the start of their next turn" (Python `target_next_ready`): `from_phase` "ready",
/// in force only during that turn's Ready step, which ends it (`until` that turn's "ready"). The
/// engine starts such a row in the readying (3.2.1.1) and ends it with the step (3.2.1.3), so it
/// loads (crates/guest/tests/loader.rs `cant_ready_until_the_ready_step_holds_through_it` plays it
/// through), and so does a "during their next turn" row with no `from_phase` (John Silver - Alien
/// Pirate). Pins.
#[test]
fn the_rows_python_makes_still_load() {
    let s = session(&[]);
    for row in [
        lasting(json!({}), json!(6), Some("ready"), json!({"turn": 6, "phase": "ready"})),
        lasting(json!({}), json!(6), None, json!({"turn": 6, "phase": "end"})),
        lasting(json!({"strength": 1}), Value::Null, None, json!({"turn": 5, "phase": "end"})),
    ] {
        let mut target = card(2, FILLER, false, [2, 2, 2]);
        target["lasting_effects"] = json!([row]);
        load(&s, &decide(5, player(0, 3, Some(vec![]), vec![]), player(1, 3, None, vec![target]), json!({})));
    }
}

/// A lasting row whose `from_phase` says it starts at another moment than the engine would start it:
/// in force only during the Ready step of turn 6 but lasting to that turn's end (the engine has no row
/// in force only during part of its duration: it would apply it from after the readying, 3.2.1.2, to
/// the end); waiting for turn 6 with no `from_phase` but ending at its Ready step (the engine would
/// start it in the readying, 3.2.1.1, as a `from_phase` "ready" row, where the referee starts it after
/// the readying, 3.2.1.2); an unknown `from_phase`; and a damage barrier waiting for a later turn (a
/// loaded barrier applies at once). Each is refused, naming it. No Core card makes one: `from_phase`
/// used to be ignored.
#[test]
fn a_row_that_starts_at_another_moment_is_refused() {
    let s = session(&[]);
    let with_row = |row: Value| {
        let mut target = card(2, FILLER, false, [2, 2, 2]);
        target["lasting_effects"] = json!([row]);
        decide(5, player(0, 3, Some(vec![]), vec![]), player(1, 3, None, vec![target]), json!({}))
    };
    let ready_but_longer = lasting(json!({}), json!(6), Some("ready"), json!({"turn": 6, "phase": "end"}));
    refused(&s, &with_row(ready_but_longer), &[FILLER, "uid 2", "only during the Ready step of turn 6", "3.2.1.1"]);
    let waits_but_ends_at_ready = lasting(json!({}), json!(6), None, json!({"turn": 7, "phase": "ready"}));
    refused(&s, &with_row(waits_but_ends_at_ready), &["waits for turn 6 with no `from_phase`", "3.2.1.2", "readying"]);
    let unknown = lasting(json!({}), json!(6), Some("main"), json!({"turn": 6, "phase": "end"}));
    refused(&s, &with_row(unknown), &["unknown phase", "\"main\""]);
    let mut barrier = lasting(json!({}), json!(6), None, json!({"turn": 7, "phase": "start"}));
    barrier["damage_barrier"] = json!(true);
    refused(&s, &with_row(barrier), &["damage barrier that starts later", "at once"]);
}

// ---- 3. An ink allowance's `until` ----

/// "This turn, you may ink an additional card" (`ink_allowance`; rule 4.2.3.1): the engine keeps extra
/// ink for this turn only (`Trail::ink_extra`, cleared at the end of the turn). A row ending with turn
/// 5's end, at turn 5, loads and lets a second card be inked (a pin); one lasting to turn 7, one ending
/// at the start of the turn, and one lasting while a card stays in play are refused, naming the row:
/// the allowance used to load whatever its `until`. No Core card makes an ink allowance.
#[test]
fn an_ink_allowance_loads_only_for_this_turn() {
    let s = session(&[]);
    let with_row = |until: Value| {
        let me = player(0, 3, Some(vec![FILLER]), vec![card(1, FILLER, true, [2, 2, 2])]);
        let row = json!({"kind": "ink_allowance", "player": 0, "applied_by": 0, "until": until, "additional": 1});
        decide(5, me, player(1, 3, None, vec![]), json!({"player_effects": [row]}))
    };
    let (g, _) = load(&s, &with_row(json!({"turn": 5, "phase": "end"})));
    assert!(moves(&g).contains(&Move::Ink(0)), "this turn's allowance: a second card may be inked");
    for until in [json!({"turn": 7, "phase": "end"}), json!({"turn": 5, "phase": "start"}), json!({"while_in_play": 1})] {
        refused(&s, &with_row(until.clone()), &["ink allowance", "4.2.3.1", "this turn only", &until.to_string()]);
    }
}

// ---- 4. Rule 8.1.2 for a loaded Singer, once every card is loaded ----

/// Mickey Mouse - Amber Champion's FRIENDLY CHORUS edited (no Core card has this text) to "While you
/// have 2 or more other characters in play with 5 ¤ or more, this character gains Singer 3": Elisa
/// Maza - Intrepid Investigator's SPECIAL DETAIL condition, and Singer 3 for 8. The referee shows
/// Mickey with Singer 5 granted this turn and two other characters of his player with 5 ¤, each
/// under a "-2 ¤ this turn" row. Singer doesn't stack (8.1.2), and which of the two grants is the
/// longer duration is open question B04 / OQ-3: this test pins the engines' current reading (A),
/// provisional, under which the "while" static is the longer one, so the Singer 5 "this turn"
/// ceases to exist and Mickey (cost 4) can't sing Let It Go (cost 5), whichever order the referee
/// lists the cards in. What it tests, 8.1.2 decided only after every card is loaded, doesn't depend
/// on that reading; the reading only makes the order visible here. Mickey's 8.1.2 used to run before
/// the cards after him had their stats loaded, while each one's strength still counted its row twice
/// (3 ¤ instead of 5), so with Mickey listed first the condition was false and the Singer 5 stayed.
/// Control: with the two at 4 ¤ the condition is false and the Singer 5 applies.
#[test]
fn a_loaded_singer_is_settled_once_every_card_is_loaded() {
    let mut copy = (*lorcana_engine::db()).clone();
    let statics_of = |db: &CardDb, name: &str| {
        let lab = db.lab.cards[db.cards[index_of(db, name) as usize].lab_ix as usize];
        (lab.statics as usize..lab.statics as usize + lab.n_statics as usize).collect::<Vec<_>>()
    };
    let chorus = statics_of(&copy, MICKEY)
        .into_iter()
        .find(|&i| copy.lab.statics[i].kw_n == 8)
        .expect("FRIENDLY CHORUS: Singer 8");
    let detail = statics_of(&copy, ELISA)[0];
    assert!(copy.lab.statics[detail].cond != 0 && copy.lab.statics[detail].d_lore == 2, "SPECIAL DETAIL");
    let condition = copy.lab.statics[detail].cond;
    copy.lab.statics[chorus].cond = condition;
    copy.lab.statics[chorus].kw_n = 3;
    let s = session_on(Arc::new(copy), &[MICKEY, LET_IT_GO]);
    let sings = |others_strength: i64, mickey_first: bool| {
        let mut mickey = card(1, MICKEY, true, [2, 5, 1]);
        mickey["keywords"] = json!({"Singer": 5});
        let mut others: Vec<Value> = (2..4)
            .map(|uid| {
                let mut c = card(uid, FILLER, true, [others_strength, 2, 2]);
                c["lasting_effects"] =
                    json!([lasting(json!({"strength": -2}), Value::Null, None, json!({"turn": 5, "phase": "end"}))]);
                c
            })
            .collect();
        let board = if mickey_first {
            std::iter::once(mickey).chain(others).collect()
        } else {
            others.push(mickey);
            others
        };
        let (g, map) = load(&s, &decide(5, player(0, 3, Some(vec![LET_IT_GO]), board), player(1, 3, None, vec![]), json!({})));
        let mickey = map[&1];
        moves(&g).iter().any(|m| matches!(m, Move::Play { hand: 0, how: How::Sing { a, .. } } if *a == mickey))
    };
    assert!(!sings(5, true), "Mickey listed first: the Singer 5 ceased to exist (8.1.2, B04 reading (A))");
    assert!(!sings(5, false), "Mickey listed last: the same");
    assert!(sings(4, true), "control: two at 4 ¤, no Singer 3, and the loaded Singer 5 sings Let It Go");
}

// ---- 5. A decide that offers no actions ----

/// With the self-check on, every decision is compared or reported as skipped (`skipped_count`): a
/// `decide` whose `actions` list is empty has nothing to compare, so it is skipped and counted; it
/// used to be neither. The reply is unchanged. With the self-check off nothing is counted.
#[test]
fn a_decide_with_no_actions_is_counted_as_skipped() {
    let empty = {
        let mut m = decide(5, player(0, 3, Some(vec![]), vec![]), player(1, 3, None, vec![]), json!({}));
        m["actions"] = json!([]);
        m
    };
    let mut s = session(&[]);
    s.set_self_check(true);
    let reply = s.reply(&empty);
    assert_eq!((reply["type"].as_str(), reply["action"].as_i64()), (Some("choose"), Some(0)), "{reply}");
    assert_eq!((s.checked_count(), s.skipped_count()), (0, 1), "skipped, and counted");
    let settled = decide(5, player(0, 3, Some(vec![]), vec![]), player(1, 3, None, vec![]), json!({}));
    s.reply(&settled);
    assert_eq!((s.checked_count(), s.skipped_count(), s.mismatch_count()), (1, 1, 0));

    let mut off = session(&[]);
    off.reply(&empty);
    assert_eq!((off.checked_count(), off.skipped_count()), (0, 0), "self-check off: nothing counted");
}

/// The `lorcana-guest` binary with LORCANA_SELF_CHECK=1, as planner/loader_check.py runs it: a
/// `self-check skipped: decision N: <reason>` line (the line loader_check.py collects) for the
/// `decide` with no actions and for a position this loader refuses (an ink allowance lasting to a
/// later turn), and none for the settled position it compares.
#[test]
fn the_guest_binary_reports_each_of_them() {
    let deck = json!([{"name": FILLER, "count": 30}]);
    let mut empty = decide(5, player(0, 3, Some(vec![]), vec![]), player(1, 3, None, vec![]), json!({}));
    empty["actions"] = json!([]);
    let row = json!({"kind": "ink_allowance", "player": 0, "applied_by": 0, "until": {"turn": 7, "phase": "end"},
                     "additional": 1});
    let mut later = decide(5, player(0, 3, Some(vec![]), vec![]), player(1, 3, None, vec![]), json!({"player_effects": [row]}));
    later["decision"] = json!(2);
    let mut settled = decide(5, player(0, 3, Some(vec![]), vec![]), player(1, 3, None, vec![]), json!({}));
    settled["decision"] = json!(3);
    let messages = [
        json!({"type": "hello", "protocol": "lorcana-guest/1", "referee": "lorcana-lab", "decision_timeout_seconds": 30}),
        json!({"type": "game_start", "game": "loader-test", "you": 0, "first_player": 0, "decks": [deck.clone(), deck],
               "cards": {}}),
        empty,
        later,
        settled,
        json!({"type": "bye"}),
    ];
    let input: String = messages.iter().map(|m| format!("{m}\n")).collect();
    let mut child = Command::new(env!("CARGO_BIN_EXE_lorcana-guest"))
        .env("LORCANA_SELF_CHECK", "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("start lorcana-guest");
    let mut stdin = child.stdin.take().unwrap();
    let writer = std::thread::spawn(move || stdin.write_all(input.as_bytes()));
    let output = child.wait_with_output().expect("lorcana-guest output");
    writer.join().unwrap().expect("write the messages");
    assert!(output.status.success(), "{output:?}");
    let replies = String::from_utf8_lossy(&output.stdout).lines().filter(|l| !l.trim().is_empty()).count();
    assert_eq!(replies, messages.len(), "one reply per message");
    let stderr = String::from_utf8_lossy(&output.stderr);
    let skipped: Vec<&str> = stderr.lines().filter(|line| line.starts_with("self-check skipped")).collect();
    assert_eq!(skipped.len(), 2, "{stderr}");
    assert!(skipped[0].starts_with("self-check skipped: decision 1: ") && skipped[0].contains("no actions"), "{stderr}");
    assert!(skipped[1].starts_with("self-check skipped: decision 2: ") && skipped[1].contains("ink allowance"), "{stderr}");
    assert!(!stderr.lines().any(|l| l.starts_with('{')), "the settled position has no mismatch: {stderr}");
}
