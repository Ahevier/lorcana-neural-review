//! Known issue C08, the guest adapter's part (ported from audit-rule-kinds eae736f and 8a4b0ad):
//! the self-check and the referee's payment quotes treat Python's `shift_variant` as the Shift it
//! is (rule 8.10.8: "These variant keywords are Shift abilities"), and a Shift onto two characters
//! is keyed by both of its bases: the same move in either stack order (8.10.8.3: "Stack the two
//! cards under the Duo Shift card in any order"), a different move from a Shift onto one of them
//! (8.10.8.4: Combo Shift "represents two separate Shift abilities") and from a Shift onto another
//! pair. Each test loads a hand-built `decide` message the way the self-check does (crates/guest
//! `Session`), so no guest match is run.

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

/// `card` with its printed keyword, as the referee lists it (`{"Evasive": 1}`).
fn keyworded(mut card: Value, keyword: &str) -> Value {
    card["keywords"][keyword] = json!(1);
    card
}

fn player(seat: u8, ink: u8, hand: Option<Vec<&str>>, board: Vec<Value>) -> Value {
    let size = hand.as_ref().map(|h| h.len()).unwrap_or(3);
    json!({"seat": seat, "lore": 0, "ink": ink, "ready_ink": ink, "ink_drops": 0, "inked_this_turn": 1,
           "hand_size": size, "hand": hand, "deck_size": 30, "public_deck_top": null, "discard": [],
           "board": board})
}

/// A decide for seat 0 on `turn`, its own turn, offering `actions` (ids numbered in order).
fn decide(turn: u64, mine: Value, theirs: Value, actions: Vec<Value>) -> Value {
    let state = json!({"turn": turn, "active": 0, "first_player": 0, "you": 0, "players": [mine, theirs],
                       "bag": [], "pending": [], "choice": null, "singing": null, "global_effects": []});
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

/// The self-check of one decision: (decisions compared, differences between the engine's moves
/// and the referee's actions).
fn self_check(s: &Session, message: &Value) -> (u32, u32) {
    let mut checking = Session::new();
    checking.copy_from(s);
    checking.set_self_check(true);
    checking.reply(message);
    (checking.checked_count(), checking.mismatch_count())
}

fn play_filler() -> Value {
    json!({"kind": "play", "card": FILLER, "index": 0, "exerted": false, "payment": {"ready_ink": 2, "ink_drops": 0}})
}

/// The referee's `shift_variant` action for hand card `index` onto `bases` (shift_rules.py
/// `variant_shift_targets`: `source` is the first base, and a Shift onto two characters also lists
/// both, in its stack order, as `sources`).
fn variant_shift(name: &str, index: u8, bases: &[u32], payment: Value) -> Value {
    let mut action = json!({"kind": "shift_variant", "card": name, "index": index, "source": bases[0],
                            "exerted": false, "mode": 0, "payment": payment});
    if bases.len() > 1 {
        action["sources"] = json!(bases);
    }
    action
}

fn shifts_onto_one(g: &Game) -> usize {
    moves(g).iter().filter(|m| matches!(m, Move::Play { how: How::Shift { .. }, .. })).count()
}

fn shifts_onto_two(g: &Game) -> usize {
    moves(g).iter().filter(|m| matches!(m, Move::Play { how: How::Duo { .. }, .. })).count()
}

/// Sun Yee - Red Panda Spirit, "Temporary Red Panda Shift 2 ⬡ (You may pay 2 ⬡ to play this on top
/// of one of your Red Panda characters. …)": a [Classification] Shift and a Temporary Shift in one
/// ability (rules 8.10.8.1, 8.10.8.5, 8.10.9). The referee lists it as `shift_variant`, the engine
/// as a Shift; the self-check dropped that kind, so the engine's legal Shift onto a Red Panda looked
/// engine-only (the CHECKPOINT loader check, corpus-1/c09908 turn 14: Sun Yee onto Meilin Lee -
/// Losing Control). With no Red Panda in play neither side offers it.
#[test]
fn sun_yee_variant_shift_matches_the_referees_shift_variant() {
    let sun_yee = "Sun Yee - Red Panda Spirit";
    let meilin = "Meilin Lee - Losing Control"; // 3 ⬡, 2/3, 1 ◊, Red Panda
    let s = session(&[sun_yee, meilin]);
    let check = |board: Vec<Value>, actions: Vec<Value>| -> (u32, u32, Vec<Move>) {
        let message = decide(5, player(0, 4, Some(vec![FILLER, sun_yee]), board), player(1, 3, None, vec![]), actions);
        let (g, _) = load(&s, &message);
        let shifts = moves(&g).into_iter().filter(|m| matches!(m, Move::Play { how: How::Shift { .. }, .. })).collect();
        let (checked, mismatches) = self_check(&s, &message);
        (checked, mismatches, shifts)
    };
    let red_panda = vec![card(1, meilin, true, [2, 3, 1])];
    let offered = vec![
        json!({"kind": "shift_variant", "card": sun_yee, "index": 1, "source": 1, "exerted": false, "mode": 0,
               "payment": {"ready_ink": 2, "ink_drops": 0}}),
        play_filler(),
        json!({"kind": "quest", "source": 1}),
        json!({"kind": "end"}),
    ];
    let (checked, mismatches, shifts) = check(red_panda, offered);
    assert_eq!(shifts.len(), 1, "onto the Red Panda, for 2: {shifts:?}");
    assert_eq!((checked, mismatches), (1, 0), "the referee's shift_variant is the engine's Shift (8.10.8)");
    let no_panda = vec![card(1, FILLER, true, [2, 2, 2])];
    let offered = vec![play_filler(), json!({"kind": "quest", "source": 1}), json!({"kind": "end"})];
    let (checked, mismatches, shifts) = check(no_panda, offered);
    assert!(shifts.is_empty(), "no Red Panda character: no Shift (8.10.8.1)");
    assert_eq!((checked, mismatches), (1, 0));
}

/// Mickey Mouse & Minnie Mouse - Adventuring Duo, "Duo Shift 0 ⬡ (You may pay 0 ⬡ to play this on
/// top of two of your characters, one named Mickey Mouse and one named Minnie Mouse.)": "Stack the
/// two cards under the Duo Shift card in any order" (rule 8.10.8.3), so the referee lists the Duo
/// Shift once per stack order (`shift_variant` with `sources` [a, b] and [b, a]; shift_rules.py
/// `variant_shift_bases`) and the engine once (`How::Duo`, its bases in slot order). The self-check
/// keys both by the two bases, lower uid first. Here the lower uid (3) is the base the loader puts
/// in the higher slot, so keying by the referee's first `source` or by the engine's first slot would
/// show a difference; either stack order alone, or both, match the engine's one move.
#[test]
fn duo_shift_matches_the_referees_shift_variant_in_either_stack_order() {
    let duo = "Mickey Mouse & Minnie Mouse - Adventuring Duo";
    let mickey = "Mickey Mouse - True Friend"; // 3 ⬡, 3/3, 2 ◊, no text
    let minnie = "Minnie Mouse - Spinning Skater"; // 2 ⬡, 3/3, 1 ◊, no text
    let s = session(&[duo, mickey, minnie]);
    let board = || vec![card(7, mickey, true, [3, 3, 2]), card(3, minnie, true, [3, 3, 1])];
    let check = |shifts: Vec<Value>| -> (u32, u32, Vec<Move>) {
        let mut actions = vec![play_filler()];
        actions.extend(shifts);
        actions.extend([json!({"kind": "quest", "source": 7}), json!({"kind": "quest", "source": 3}), json!({"kind": "end"})]);
        let message = decide(5, player(0, 4, Some(vec![FILLER, duo]), board()), player(1, 3, None, vec![]), actions);
        let (g, map) = load(&s, &message);
        assert!(map[&7] < map[&3], "the lower uid is in the higher slot: {map:?}");
        let duos = moves(&g).into_iter().filter(|m| matches!(m, Move::Play { how: How::Duo { .. }, .. })).collect();
        let (checked, mismatches) = self_check(&s, &message);
        (checked, mismatches, duos)
    };
    let order = |sources: [u32; 2]| {
        json!({"kind": "shift_variant", "card": duo, "index": 1, "source": sources[0], "sources": sources,
               "exerted": false, "mode": 0, "payment": {"ready_ink": 0, "ink_drops": 0}})
    };
    let (checked, mismatches, duos) = check(vec![order([7, 3]), order([3, 7])]);
    assert_eq!(duos.len(), 1, "one Duo Shift onto the two bases: {duos:?}");
    assert_eq!((checked, mismatches), (1, 0), "both stack orders are the engine's one move (8.10.8.3)");
    for (sources, label) in [([7, 3], "the stack order [7, 3] alone"), ([3, 7], "the stack order [3, 7] alone")] {
        let (checked, mismatches, _) = check(vec![order(sources)]);
        assert_eq!((checked, mismatches), (1, 0), "{label}");
    }
}

/// Dash Parr & Violet Parr - Super Siblings, "Combo Shift 6 ⬡ (You may pay 6 ⬡ to play this on top
/// of one of your characters named Dash Parr, one named Violet Parr, or one of each.)": "Combo Shift
/// represents two separate Shift abilities on the same card: Shift and Duo Shift" (rule 8.10.8.4),
/// one putting the card "on top of a character you have in play that shares one of the names on
/// this card", the other "on top of two characters". So the Shift onto Dash Parr - Dodgeball Dynamo
/// alone and the Shift onto him and Violet Parr - At Wits' End are different moves, though Dash
/// (uid 3) is the lower uid of the pair. The self-check keys a Shift onto two characters by both
/// bases: when the referee lists only the two one-base Shifts, the engine's Shift onto both is
/// engine-only; listed as well, in either stack order, it matches.
#[test]
fn super_siblings_combo_shift_onto_both_is_not_the_shift_onto_one() {
    let siblings = "Dash Parr & Violet Parr - Super Siblings"; // 8 ⬡, Combo Shift 6
    let dash = "Dash Parr - Dodgeball Dynamo"; // 1 ⬡, 1/1, 1 ◊, Evasive
    let violet = "Violet Parr - At Wits' End"; // 1 ⬡, 2/1, 1 ◊, Alert
    let s = session(&[siblings, dash, violet]);
    let six = || json!({"ready_ink": 6, "ink_drops": 0});
    let check = |pairs: &[[u32; 2]]| -> (u32, u32, usize, usize) {
        let mut actions = vec![
            variant_shift(siblings, 1, &[7], six()),
            variant_shift(siblings, 1, &[3], six()),
        ];
        actions.extend(pairs.iter().map(|pair| variant_shift(siblings, 1, pair, six())));
        actions.extend([
            play_filler(),
            json!({"kind": "quest", "source": 7}),
            json!({"kind": "quest", "source": 3}),
            json!({"kind": "end"}),
        ]);
        let board = vec![
            keyworded(card(7, violet, true, [2, 1, 1]), "Alert"),
            keyworded(card(3, dash, true, [1, 1, 1]), "Evasive"),
        ];
        let message = decide(5, player(0, 6, Some(vec![FILLER, siblings]), board), player(1, 3, None, vec![]), actions);
        let (g, _) = load(&s, &message);
        let (checked, mismatches) = self_check(&s, &message);
        (checked, mismatches, shifts_onto_one(&g), shifts_onto_two(&g))
    };
    let (checked, mismatches, onto_one, onto_two) = check(&[]);
    assert_eq!((onto_one, onto_two), (2, 1), "Combo Shift onto Dash, onto Violet, and onto both (8.10.8.4)");
    assert_eq!(
        (checked, mismatches),
        (1, 1),
        "the referee lists only the one-base Shifts: the Shift onto Dash and Violet is engine-only, \
         not the Shift onto Dash"
    );
    for pairs in [&[[3, 7]][..], &[[7, 3]], &[[3, 7], [7, 3]]] {
        let (checked, mismatches, _, _) = check(pairs);
        assert_eq!(
            (checked, mismatches),
            (1, 0),
            "the Shift onto both, listed as {pairs:?} (8.10.8.4: \"in any order\")"
        );
    }
}

/// Mickey Mouse & Minnie Mouse - Adventuring Duo, "Duo Shift 0 ⬡": "put this card on top of the two
/// characters that each share one of the names of this character" (rule 8.10.8.3). With Mickey
/// Mouse - True Friend (uid 3, the lowest) and two characters named Minnie Mouse in play, Minnie
/// Mouse - Spinning Skater (5) and Minnie Mouse - Curious Adventurer (9), the Duo Shift onto Mickey
/// and Spinning Skater and the Duo Shift onto Mickey and Curious Adventurer cover different
/// characters: two moves, though Mickey is the lower uid of both. If the referee lists only one of
/// the pairs (in both stack orders), the self-check shows the other as engine-only.
#[test]
fn adventuring_duo_onto_each_minnie_is_its_own_move() {
    let duo = "Mickey Mouse & Minnie Mouse - Adventuring Duo";
    let mickey = "Mickey Mouse - True Friend"; // 3 ⬡, 3/3, 2 ◊, no text
    let skater = "Minnie Mouse - Spinning Skater"; // 2 ⬡, 3/3, 1 ◊, no text
    let adventurer = "Minnie Mouse - Curious Adventurer"; // 1 ⬡, 2/2, 1 ◊, no text
    let s = session(&[duo, mickey, skater, adventurer]);
    let free = || json!({"ready_ink": 0, "ink_drops": 0});
    let check = |pairs: &[[u32; 2]]| -> (u32, u32, usize) {
        let mut actions = vec![play_filler()];
        for pair in pairs {
            actions.push(variant_shift(duo, 1, pair, free()));
            actions.push(variant_shift(duo, 1, &[pair[1], pair[0]], free()));
        }
        actions.extend([
            json!({"kind": "quest", "source": 5}),
            json!({"kind": "quest", "source": 9}),
            json!({"kind": "quest", "source": 3}),
            json!({"kind": "end"}),
        ]);
        let board = vec![
            card(5, skater, true, [3, 3, 1]),
            card(9, adventurer, true, [2, 2, 1]),
            card(3, mickey, true, [3, 3, 2]),
        ];
        let message = decide(5, player(0, 4, Some(vec![FILLER, duo]), board), player(1, 3, None, vec![]), actions);
        let (g, _) = load(&s, &message);
        let (checked, mismatches) = self_check(&s, &message);
        (checked, mismatches, shifts_onto_two(&g))
    };
    let (checked, mismatches, onto_two) = check(&[[3, 5], [3, 9]]);
    assert_eq!(onto_two, 2, "a Duo Shift onto Mickey and each Minnie (8.10.8.3)");
    assert_eq!((checked, mismatches), (1, 0), "both pairs, each in both stack orders");
    for (pair, other) in [([3, 5], "Mickey and Curious Adventurer"), ([3, 9], "Mickey and Spinning Skater")] {
        let (checked, mismatches, _) = check(&[pair]);
        assert_eq!(
            (checked, mismatches),
            (1, 1),
            "the referee lists only {pair:?}: the Duo Shift onto {other} is engine-only"
        );
    }
}

/// Baymax - Amped Up, "Shift Remove 2 ink drops (You may remove 2 ink drops to play this on top of
/// one of your characters named Baymax.)": shifting is an alternate cost (rule 1.5.5.2) whose total
/// cost is the 2 ink drops (4.3.2.3), paid once (4.3.2.4). The referee lists this Shift as
/// `shift_variant` and its payment as `{"ready_ink": 0, "ink_drops": 2}`: the drops the cost
/// removes are in `ink_drops`. Quoted as they are, the engine (which removes the Shift's drops
/// itself) would charge 2 drops plus 2 more, so with 2 drops and 1 ready ink it would not offer the
/// Shift at all. It is offered, the self-check matches, and shifting leaves the 1 ready ink.
#[test]
fn baymax_amped_up_variant_shift_quote_pays_the_two_ink_drops_once() {
    let amped = "Baymax - Amped Up";
    let low_battery = "Baymax - Low Battery"; // 2 ⬡, 3/2, 2 ◊, a Baymax
    let s = session(&[amped, low_battery]);
    let mut me = player(0, 1, Some(vec![amped]), vec![card(1, low_battery, true, [3, 2, 2])]);
    me["ink_drops"] = json!(2);
    let offered = vec![
        json!({"kind": "shift_variant", "card": amped, "index": 0, "source": 1, "exerted": false, "mode": 0,
               "payment": {"ready_ink": 0, "ink_drops": 2}}),
        json!({"kind": "quest", "source": 1}),
        json!({"kind": "end"}),
    ];
    let message = decide(5, me, player(1, 3, None, vec![]), offered);
    let (mut g, map) = load(&s, &message);
    assert_eq!((g.ink_ready(0), g.ink_drops(0)), (1, 2));
    let shift = Move::Play { hand: 0, how: How::Shift { onto: map[&1], exerted: false } };
    assert!(moves(&g).contains(&shift), "the Shift costs the 2 drops only: {:?}", moves(&g));
    assert_eq!(self_check(&s, &message), (1, 0), "the referee's shift_variant is the engine's Shift (8.10.8)");
    g.apply(shift);
    while !g.is_settled() {
        let next = moves(&g)[0];
        g.apply(next);
    }
    assert_eq!((g.ink_ready(0), g.ink_drops(0)), (1, 0), "2 ink drops removed, the ready ink left (4.3.2.4)");
}

/// The loader keeps one quote per hand card and kind of play. Sulley & Boo - Scare Buddies, "Combo
/// Shift 4 ⬡ (You may pay 4 ⬡ to play this on top of one of your characters named Sulley, one named
/// Boo, or one of each.)", with Sulley - Strategic Scarer and Boo - Human Child in play, 4 ready ink
/// and 3 ink drops: the referee lists the Shift once per target (each base alone, and both in
/// either stack order: rule 8.10.8.4) and per payment (0 to 3 drops toward the 4 ⬡: 1.13.1.2,
/// 4.3.2.4), 16 `shift_variant` rows ahead of the card's other plays (engine.py `_legal_actions`
/// lists a hand card's variant Shifts first), which filled the engine's 16-row quote table.
/// Tick-Tock - Canal Croc (8 ⬡) is listed after them at the referee's price, 7 (its total cost after
/// a payment modifier the loaded position doesn't show: 4.3.2.3). With its quote lost the engine
/// priced it at 8 and didn't offer it; with one quote per card and kind of play the engine offers
/// it, and every Shift as well.
#[test]
fn variant_shift_rows_leave_room_for_the_quotes_listed_after_them() {
    let buddies = "Sulley & Boo - Scare Buddies"; // 6 ⬡, Combo Shift 4
    let sulley = "Sulley - Strategic Scarer"; // 3 ⬡, 4/3, 1 ◊ (+2 ¤ only with 5 or more inkwell cards)
    let boo = "Boo - Human Child"; // 1 ⬡, 0/3, 1 ◊ (+2 ◊ only with 5 or more inkwell cards)
    let croc = "Tick-Tock - Canal Croc"; // 8 ⬡, 9/9, 3 ◊, no text
    let s = session(&[buddies, sulley, boo, croc]);
    let mut actions = Vec::new();
    for bases in [&[2][..], &[4], &[2, 4], &[4, 2]] {
        for drops in 0..=3u8 {
            actions.push(variant_shift(buddies, 0, bases, json!({"ready_ink": 4 - drops, "ink_drops": drops})));
        }
    }
    assert_eq!(actions.len(), 16);
    let play = |name: &str, index: u8, ready: u8, drops: u8| {
        json!({"kind": "play", "card": name, "index": index, "exerted": false,
               "payment": {"ready_ink": ready, "ink_drops": drops}})
    };
    actions.extend([
        // Sulley & Boo for its 6 ⬡ too: 2 or 3 of the drops with the ready ink.
        play(buddies, 0, 4, 2),
        play(buddies, 0, 3, 3),
        play(croc, 1, 4, 3),
        json!({"kind": "quest", "source": 2}),
        json!({"kind": "quest", "source": 4}),
        json!({"kind": "end"}),
    ]);
    let board = vec![card(2, sulley, true, [4, 3, 1]), card(4, boo, true, [0, 3, 1])];
    let mut me = player(0, 4, Some(vec![buddies, croc]), board);
    me["ink_drops"] = json!(3);
    let message = decide(5, me, player(1, 3, None, vec![]), actions);
    let (g, _) = load(&s, &message);
    assert_eq!((g.ink_ready(0), g.ink_drops(0)), (4, 3));
    let croc_play = Move::Play { hand: 1, how: How::Cast { exerted: false } };
    assert!(moves(&g).contains(&croc_play), "Tick-Tock at the referee's 7, after the 16 Shift rows: {:?}", moves(&g));
    assert_eq!(
        (shifts_onto_one(&g), shifts_onto_two(&g)),
        (2, 1),
        "Combo Shift onto Sulley, onto Boo, and onto both"
    );
    assert_eq!(self_check(&s, &message), (1, 0));
}
