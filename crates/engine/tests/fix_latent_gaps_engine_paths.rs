//! Unit latent_gaps_engine_paths (issue D13, items 4-9): engine paths no Core card reaches, each
//! made to follow the rules or to stop loudly where a new card would meet it, so that an
//! unsupported situation never becomes a silent no-op. Every Core card is run by its lab program,
//! so the native compiler and its instructions never run in a Core game, and no Core program has
//! an `exert` extra cost, a second extra cost, a "next_end" or "while_source" duration, or a
//! floating ability with an "if"; the tests below therefore use synthetic cards and programs, or
//! Core programs edited in a copy of the card database, as each test says. Rules references are
//! to references/rules-2026-10.txt; card texts are the current ones in data/allCards.json (1.1.5).

use std::sync::Arc;

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// Resolve pending choices by always taking the first legal move ("yes" to every "may").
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

/// Take the scripted moves when they are offered and the first legal move otherwise.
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

/// A card list for `CardDb::from_json` (the shape of data/cards.json).
fn raw_card(id: u32, full_name: &str, ctype: &str, abilities: Value, effects: Value, text: &str) -> Value {
    let name = full_name.split(" - ").next().unwrap();
    serde_json::json!({
        "id": id, "name": name, "names": [name], "full_name": full_name, "set": "T", "cost": 1,
        "inkable": true, "colors": ["Amber"], "type": ctype, "strength": null, "willpower": null,
        "lore": null, "move_cost": null, "subtypes": [], "abilities": abilities, "effects": effects,
        "max_copies": 4, "text": text
    })
}

/// A one-card lab catalog (the shape of data/executable.min.json) with one activated ability.
fn lab_catalog(cost: Value, operations: Value) -> String {
    serde_json::json!({"cards": [{
        "label": "Test Card - Synthetic", "type": "Character", "keywords": {},
        "effects": [{"trigger": "activate", "operations": operations, "optional": false, "cost": cost, "alternative": null}],
        "statics": [], "printed_names": ["Test Card"]
    }]})
    .to_string()
}

fn parse_lab(text: &str) -> LabCatalog {
    LabCatalog::parse(text, &mut Interner::new(), &mut Interner::new())
}

fn draw_op() -> Value {
    serde_json::json!([{"op": "draw", "amount": 1}])
}

// ---- Item 4: dead native paths that disagree with the live ones. ----

/// D13 item 4. A numbered Singer grant ("Chosen character gains Singer 5 this turn") compiled to
/// a native grant that `apply_grant` kept as the larger number while `sing_value` adds it to the
/// character's Singer as a difference (Singer N sings "as though they had cost N", 8.11.1-8.11.2), and
/// for every duration as "this turn". The ◊ class aura ("Your Floodborn characters get +1 ◊")
/// was carried by that same Singer grant. No card the native compiler runs has either text (every
/// Core card is run by its lab program; Ring of Stones - Taken by the Vine is), so both texts are
/// now refused by the native compiler: the synthetic cards below are unimplemented there, and
/// no card's native program or static carries a numbered Singer.
#[test]
fn d13_4_native_compiler_refuses_numbered_singer_grants_and_lore_auras() {
    let cards = serde_json::json!({"cards": [
        raw_card(900001, "Test Grant - Singer Five", "Action", serde_json::json!([]),
            serde_json::json!(["Chosen character gains Singer 5 this turn."]), "Chosen character gains Singer 5 this turn."),
        raw_card(900002, "Test Aura - Floodborn Lore", "Item",
            serde_json::json!([{"t": "static", "e": "Your Floodborn characters get +1 ◊.", "c": []}]),
            serde_json::json!([]), "Your Floodborn characters get +1 ◊."),
        raw_card(900003, "Test Grant - Rush", "Action", serde_json::json!([]),
            serde_json::json!(["Chosen character gains Rush this turn."]), "Chosen character gains Rush this turn."),
        raw_card(900004, "Test Aura - Floodborn Strength", "Item",
            serde_json::json!([{"t": "static", "e": "Your Floodborn characters get +1 ¤.", "c": []}]),
            serde_json::json!([]), "Your Floodborn characters get +1 ¤."),
    ]});
    let synthetic = CardDb::from_json(&cards.to_string());
    let implemented = |name: &str| synthetic.cards[card(&synthetic, name) as usize].implemented;
    assert!(!implemented("Test Grant - Singer Five"), "a numbered Singer grant isn't compiled natively");
    assert!(!implemented("Test Aura - Floodborn Lore"), "a ◊ class aura isn't compiled natively");
    assert!(implemented("Test Grant - Rush"), "control: other keyword grants still compile");
    assert!(implemented("Test Aura - Floodborn Strength"), "control: a ¤ class aura still compiles");

    let db = db();
    assert!(
        !db.program.iter().any(|i| matches!(i, Instr::GrantChosen(KwGrant::Singer(_), _, _))),
        "no native program grants a numbered Singer"
    );
    for c in &db.cards {
        assert!(
            !c.statics[..c.static_len as usize].iter().any(|s| matches!(s, StaticFx::GrantYourClass(KwGrant::Singer(_), _))),
            "{} carries a ◊ aura as a Singer grant",
            c.full_name
        );
    }
}

/// D13 item 4. Every `move_damage` instruction has its RevealSpec (lab.rs), so `lab_move_damage`
/// moves the damage; `apply_lab`'s generic arm, which only took damage off the chosen card, is
/// gone, and an instruction without its spec stops. Mim's Malice ("Move up to 3 damage from chosen
/// character to chosen opposing character") with its spec removed in a copy of the database (no
/// loaded program can lack it): it used to take the damage off silently.
#[test]
#[should_panic(expected = "D13: a move_damage instruction without its RevealSpec")]
fn d13_4_move_damage_without_its_spec_stops() {
    let mut copy = (*db()).clone();
    for op in copy.lab.ops.iter_mut() {
        if format!("{:?}", op.kind) == "MoveDamage" {
            op.ext = 0;
        }
    }
    let db = Arc::new(copy);
    let malice = card(&db, "Mim's Malice");
    let manny = card(&db, "Headless Manhorse - Manny");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[malice], &[]], 0);
    g.test_ink(0, 2);
    let mine = g.test_spawn(0, manny, false, false).unwrap();
    let theirs = g.test_spawn(1, manny, false, false).unwrap();
    g.test_damage(mine, 3);
    play(&mut g, malice);
    // Damage from Manny of player 0 to Manny of player 1. Before the change the generic arm took
    // the 3 damage off player 0's Manny and put it nowhere, asking for no destination.
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let pick = [Move::Choose(mine as u16), Move::Choose(theirs as u16)].into_iter().find(|m| moves.contains(m));
        g.apply(pick.unwrap_or(moves[0]));
    }
}

// ---- Item 5: activated-ability extra costs Rust doesn't pay (1.5.3). ----

/// D13 item 5. "A cost must be paid in full" (1.5.3). An `exert` extra-cost atom ("⟳ one of your
/// characters") was never paid: the program loaded with that cost waived. It now stops the
/// catalog from loading. Synthetic program: no Core effect has one.
#[test]
#[should_panic(expected = "D13: an extra-cost atom of kind \"exert\"")]
fn d13_5_an_exert_extra_cost_is_refused() {
    parse_lab(&lab_catalog(
        serde_json::json!({"exert": true, "extra": [{"kind": "exert", "filter": {"type": "Character"}, "other": true}]}),
        draw_op(),
    ));
}

/// D13 item 5. Only the first of two extra-cost atoms was kept, so the second was waived (1.5.3).
/// Synthetic program: no Core effect has two.
#[test]
#[should_panic(expected = "D13: 2 extra-cost atoms")]
fn d13_5_a_second_extra_cost_is_refused() {
    parse_lab(&lab_catalog(
        serde_json::json!({"extra": [{"kind": "banish", "self": true}, {"kind": "discard", "filter": {}}]}),
        draw_op(),
    ));
}

/// D13 item 5. An extra-cost atom of a kind Rust doesn't know was read as no cost (1.5.3).
#[test]
#[should_panic(expected = "D13: an extra-cost atom of kind \"lore\"")]
fn d13_5_an_unknown_extra_cost_is_refused() {
    parse_lab(&lab_catalog(serde_json::json!({"extra": [{"kind": "lore", "amount": 1}]}), draw_op()));
}

/// D13 item 5. A cost entry other than ⬡, ⟳ and the extra costs was ignored (1.5.3).
#[test]
#[should_panic(expected = "D13: a cost with \"lore\"")]
fn d13_5_an_unknown_cost_entry_is_refused() {
    parse_lab(&lab_catalog(serde_json::json!({"ink": 1, "lore": 2}), draw_op()));
}

/// Control: the costs Core uses still load (⬡, ⟳, one banish-this-card atom).
#[test]
fn d13_5_supported_costs_still_load() {
    let cat = parse_lab(&lab_catalog(serde_json::json!({"exert": true, "ink": 2, "extra": [{"kind": "banish", "self": true}]}), draw_op()));
    assert_eq!(cat.effects.len(), 1);
    assert_eq!(cat.effects[0].cost_extra, 1, "a banish-this-card cost");
    assert_eq!(cat.effects[0].cost_ink, 2);
}

// ---- Item 6: legacy put damage and durations. ----

/// D13 item 6. Durations Rust has no expiry for ("next_end": "until the end of your next turn";
/// "while_source") were read as "this turn". Synthetic program: no Core program uses them.
#[test]
#[should_panic(expected = "D13: an instruction with duration \"next_end\"")]
fn d13_6_a_next_end_duration_is_refused() {
    parse_lab(&lab_catalog(
        serde_json::json!({}),
        serde_json::json!([{"op": "apply", "duration": "next_end", "changes": {"strength": 2}, "keywords": {},
            "selector": {"type": "Character", "side": "any", "other": false, "state": null}}]),
    ));
}

#[test]
#[should_panic(expected = "D13: an instruction with duration \"while_source\"")]
fn d13_6_a_while_source_duration_is_refused() {
    parse_lab(&lab_catalog(
        serde_json::json!({}),
        serde_json::json!([{"op": "apply", "duration": "while_source", "changes": {"strength": 2}, "keywords": {},
            "selector": {"type": "Character", "side": "any", "other": false, "state": null}}]),
    ));
}

/// D13 item 6. Damage put on a card isn't dealt (1.9.2.2), but the card takes it (1.9.3), so a
/// replacement of damage it would take applies (6.5). Lilo - Bundled Up, EXTRA LAYERS: "During
/// each opponent's turn, the first time this character would take damage, she takes no damage
/// instead." Mosquito Bite ("Put 1 damage counter on chosen character.", not a Core card, so run
/// by the native compiler's legacy put-damage instruction) used to put the counter on her anyway.
/// The second Bite that turn puts its counter (only the first time).
#[test]
fn d13_6_legacy_put_damage_meets_lilo_bundled_ups_replacement() {
    let db = db();
    let bite = card(&db, "Mosquito Bite");
    assert!(db.cards[bite as usize].implemented && db.cards[bite as usize].lab_ix == u16::MAX, "Mosquito Bite runs natively");
    let lilo = card(&db, "Lilo - Bundled Up");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[bite, bite], &[]], 0);
    g.test_ink(0, 2);
    let l = g.test_spawn(1, lilo, false, false).unwrap();
    play(&mut g, bite);
    drive(&mut g, &[Move::Choose(l as u16)]);
    assert_eq!(g.test_damage_of(l), 0, "the first damage she would take is replaced");
    play(&mut g, bite);
    drive(&mut g, &[Move::Choose(l as u16)]);
    assert_eq!(g.test_damage_of(l), 1, "only the first time");
}

/// D13 items 5 and 6: the Core catalog has none of the programs the loader now refuses.
#[test]
fn d13_core_catalog_has_no_refused_cost_or_duration() {
    fn walk(v: &Value, label: &str) {
        match v {
            Value::Object(m) => {
                if let Some(cost) = m.get("cost").and_then(|c| c.as_object()) {
                    for key in cost.keys() {
                        assert!(matches!(key.as_str(), "ink" | "exert" | "extra"), "{label}: cost {key}");
                    }
                    if let Some(atoms) = cost.get("extra").and_then(|e| e.as_array()) {
                        assert!(atoms.len() <= 1, "{label}: {} extra-cost atoms", atoms.len());
                        for atom in atoms {
                            let kind = atom.get("kind").and_then(|k| k.as_str()).unwrap_or("");
                            assert!(matches!(kind, "banish" | "discard" | "damage" | "reveal_name_pair"), "{label}: extra cost {kind}");
                        }
                    }
                }
                for key in ["duration", "grant_duration"] {
                    if let Some(d) = m.get(key).and_then(|d| d.as_str()) {
                        assert!(
                            matches!(d, "this_turn" | "next_start" | "target_next_turn" | "target_next_ready" | "this_challenge"),
                            "{label}: {key} {d}"
                        );
                    }
                }
                for x in m.values() {
                    walk(x, label);
                }
            }
            Value::Array(a) => {
                for x in a {
                    walk(x, label);
                }
            }
            _ => {}
        }
    }
    let catalog: Value = serde_json::from_str(include_str!("../../../data/executable.min.json")).unwrap();
    let cards = catalog["cards"].as_array().unwrap();
    assert_eq!(cards.len(), 1227);
    for c in cards {
        walk(c, c["label"].as_str().unwrap());
    }
    assert!(!db().lab.effects.is_empty(), "the catalog loads");
}

// ---- Item 7: a floating ability's "if" is checked as it resolves (6.2.4). ----

/// D13 item 7. 6.2.4: a triggered ability "checks whether the secondary condition is true only
/// when the effect resolves". Next Stop, Olympus: "The next time they challenge another character
/// this turn, gain 1 lore." In a copy of the database its floating ability gets an "if you have an
/// ink drop" (the `has_drop` condition of a Core program; no Core float has an "if"). Headless
/// Manhorse - Manny challenges with no ink drop: the ability triggers (6.2.7.1), is used up ("the
/// next time") and resolves with no effect. With a drop, his second challenge gains nothing. The
/// "if" used to be checked as the challenge happened, so the float waited for the second one.
#[test]
fn d13_7_a_floats_if_is_checked_as_it_resolves() {
    let mut copy = (*db()).clone();
    let next_stop = card(&copy, "Next Stop, Olympus");
    let has_drop = copy.lab.preds.iter().position(|p| format!("{p:?}") == "HasDrop").expect("a has_drop condition") as u16;
    let lab = copy.lab.cards[copy.cards[next_stop as usize].lab_ix as usize];
    let eff = copy.lab.effects[lab.effects as usize];
    let spawn = (eff.ops..eff.ops + eff.nops)
        .map(|i| copy.lab.ops[i as usize])
        .find(|op| format!("{:?}", op.kind) == "SpawnTrigger")
        .expect("Next Stop, Olympus spawns a floating ability");
    let float = copy.lab.reveals[spawn.ext as usize].spawn_eff as usize;
    assert_eq!(copy.lab.effects[float].cond, 0, "the Core float has no if");
    copy.lab.effects[float].cond = has_drop;
    let db = Arc::new(copy);

    let manny = card(&db, "Headless Manhorse - Manny");
    let thomas = card(&db, "Thomas - Wide-Eyed Recruit");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[next_stop], &[]], 0);
    g.test_ink(0, 2);
    let m = g.test_spawn(0, manny, false, false).unwrap();
    let t1 = g.test_spawn(1, thomas, true, false).unwrap();
    let t2 = g.test_spawn(1, thomas, true, false).unwrap();
    play(&mut g, next_stop);
    drive(&mut g, &[Move::Choose(m as u16)]);
    let lore = g.lore(0);
    assert_eq!(g.ink_drops(0), 0);
    g.apply(Move::Challenge { attacker: m, defender: t1 });
    settle(&mut g);
    assert_eq!(g.lore(0), lore, "no ink drop as it resolves: no lore");
    g.test_drops(0, 1);
    g.test_ready(m);
    g.apply(Move::Challenge { attacker: m, defender: t2 });
    settle(&mut g);
    assert_eq!(g.lore(0), lore, "the first challenge used it up");
}

// ---- Item 9: Touch the Sky draws its location's last-known ◊ (6.7.7). ----

/// D13 item 9. Touch the Sky: "Move a character of yours to a location for free. Then, draw cards
/// equal to that location's ◊." 6.7.7: a characteristic of a card that has left play is its last
/// known one. Nothing can remove the location between Touch the Sky's move and its draw, so in a
/// copy of the database Battering Ram's "Banish chosen location" is put between them. Agrabah -
/// Marketplace (2 ◊) is moved to and banished: two cards are drawn. It used to draw none.
#[test]
fn d13_9_touch_the_sky_draws_a_departed_locations_last_known_lore() {
    let mut copy = (*db()).clone();
    let sky = card(&copy, "Touch the Sky");
    let ram = card(&copy, "Battering Ram");
    let sky_eff = copy.lab.cards[copy.cards[sky as usize].lab_ix as usize].effects as usize;
    let ram_lab = copy.lab.cards[copy.cards[ram as usize].lab_ix as usize];
    let ram_banish = copy.lab.effects[ram_lab.effects as usize + 1];
    assert_eq!(ram_banish.nops, 1);
    let e = copy.lab.effects[sky_eff];
    assert_eq!(e.nops, 2, "Touch the Sky: the move, then the draw");
    let start = copy.lab.ops.len() as u16;
    let (mv, banish, draw) = (copy.lab.ops[e.ops as usize], copy.lab.ops[ram_banish.ops as usize], copy.lab.ops[e.ops as usize + 1]);
    copy.lab.ops.extend([mv, banish, draw]);
    copy.lab.effects[sky_eff].ops = start;
    copy.lab.effects[sky_eff].nops = 3;
    let db = Arc::new(copy);

    let agrabah = card(&db, "Agrabah - Marketplace");
    let manny = card(&db, "Headless Manhorse - Manny");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sky], &[]], 0);
    g.test_ink(0, 2);
    let m = g.test_spawn(0, manny, false, false).unwrap();
    let a = g.test_spawn(0, agrabah, false, false).unwrap();
    let hand = g.hand_len(0);
    play(&mut g, sky);
    drive(&mut g, &[Move::Choose(m as u16), Move::Choose(a as u16), Move::Choose(a as u16)]);
    assert!(!g.test_in_play(a), "the location was banished before the draw");
    assert_eq!(g.hand_len(0), hand - 1 + 2, "Agrabah - Marketplace's last known 2 ◊");
}
