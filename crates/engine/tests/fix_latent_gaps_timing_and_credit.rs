//! Unit latent_gaps_timing_and_credit (issue D13, item 3 of its nine): Singer bookkeeping. A
//! numbered Singer granted for "this turn" keeps its number (8.11.1: Singer N means the character
//! can sing "as though they had cost N"), Singer doesn't stack and the grant of the shorter
//! duration ceases to exist (8.1.2), between a grant and a printed Singer and between two applied
//! grants, and a Singer number or singing bonus Rust has no store for stops instead of being
//! dropped: when the catalog loads (lab.rs) and, as a backstop, when a game meets it.
//!
//! No Core card reaches these paths: the only Core program that grants Singer or a singing bonus is
//! Ancestral Guitar's FROM THE HEART ("⟳, 1 ⬡ — Chosen character gains Singer and counts as having
//! +2 cost to sing songs this turn": Singer without a number, a bonus for this turn), and no native
//! program grants a numbered Singer (compile.rs refuses the text, D13 item 4). So these tests edit
//! that program in a copy of the card database, as each says. The position loader's Singer
//! (`settle_loaded_singer`) is called directly. Rules references are to
//! references/rules-2026-10.txt; card texts are the current ones in data/allCards.json (1.1.5).

use std::sync::Arc;

use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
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

fn activations_of(g: &Game, slot: u8) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot)).collect()
}

/// The ways player 0 may sing `song` from hand (not cast it).
fn sing_moves(g: &Game, song: u16) -> Vec<How> {
    g.legal()
        .as_slice()
        .iter()
        .filter_map(|m| match m {
            Move::Play { hand, how } if g.hand_card(0, *hand) == song && !matches!(how, How::Cast { .. }) => Some(*how),
            _ => None,
        })
        .collect()
}

fn alone(s: u8) -> How {
    How::Sing { a: s, b: 255, c: 255 }
}

/// A copy of the card database in which Ancestral Guitar's FROM THE HEART grants Singer `n` with
/// singing bonus `bonus` for duration code `dur` (0 "this turn", 1 "until the start of your next
/// turn"; lab.rs `dur_of`). Its `apply` is the only Core operation with a singing bonus.
fn guitar_variant(n: i8, bonus: i8, dur: u8) -> Arc<CardDb> {
    let mut copy = (*db()).clone();
    let mut edited = 0;
    for op in copy.lab.ops.iter_mut() {
        if format!("{:?}", op.kind) == "Apply" && op.singing_bonus == 2 {
            assert_eq!((op.kw_n, op.dur), (0, 0), "Core: Singer without a number, this turn");
            op.kw_n = n;
            op.singing_bonus = bonus;
            op.dur = dur;
            edited += 1;
        }
    }
    assert_eq!(edited, 1, "Ancestral Guitar's apply is the one Core singing bonus");
    Arc::new(copy)
}

/// Rule 8.11.1, "Singer N means 'This character can ⟳ to pay the alternate cost of a song card as
/// though they had cost N instead of their normal ink cost.'" Ancestral Guitar edited to "Chosen
/// character gains Singer 5 this turn" (no Core card grants a numbered Singer this way) on Baloo -
/// Laid-Back Bear, a cost-2 character without Singer: he sings Let It Go (cost 5). The grant used
/// to be kept as the Singer bit alone, so he still counted as cost 2. It ends with the turn.
#[test]
fn d13_3_a_numbered_singer_granted_this_turn_keeps_its_number() {
    let db = guitar_variant(5, 0, 0);
    let guitar = card(&db, "Ancestral Guitar");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let (song5, song3) = (card(&db, "Let It Go"), card(&db, "Fragile as a Flower"));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song5, song3], &[]], 0);
    g.test_ink(0, 1);
    let gt = g.test_spawn(0, guitar, false, false).unwrap();
    let b = g.test_spawn(0, baloo, false, false).unwrap();
    // An opposing character too, so the Guitar's "chosen character" is a choice.
    g.test_spawn(1, baloo, false, false).unwrap();
    assert!(sing_moves(&g, song3).is_empty(), "cost 2 doesn't reach a cost-3 song");
    g.apply(activations_of(&g, gt)[0]);
    drive(&mut g, &[Move::Choose(b as u16)]);
    assert_eq!(sing_moves(&g, song5), vec![alone(b)], "Singer 5 sings a cost-5 song (8.11.1)");
    assert_eq!(sing_moves(&g, song3), vec![alone(b)]);
    g.apply(Move::EndTurn);
    drive(&mut g, &[]);
    g.apply(Move::EndTurn);
    drive(&mut g, &[]);
    assert_eq!(g.active(), 0);
    assert!(sing_moves(&g, song3).is_empty(), "this turn only: cost 2 again");
}

/// Rule 8.1.2: Singer has no "+N"; "If a card with a keyword that doesn't stack would get that same
/// keyword from an ability or action, the resolving effect that generates the keyword with the
/// longer duration applies, and the other one ceases to exist." Angel - Siren Singer (cost 2,
/// printed Singer 3) gets the edited Guitar's "Singer 5 this turn": her printed Singer is
/// indefinite, so the grant ceases to exist and she still counts as 3 (Fragile as a Flower, cost
/// 3, yes; Let It Go, cost 5, no). A guard: before the change the number was never kept at all.
#[test]
fn d13_3_a_numbered_singer_this_turn_ceases_under_a_printed_singer() {
    let db = guitar_variant(5, 0, 0);
    let guitar = card(&db, "Ancestral Guitar");
    let angel = card(&db, "Angel - Siren Singer");
    let (song5, song3) = (card(&db, "Let It Go"), card(&db, "Fragile as a Flower"));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song5, song3], &[]], 0);
    g.test_ink(0, 1);
    let gt = g.test_spawn(0, guitar, false, false).unwrap();
    let a = g.test_spawn(0, angel, false, false).unwrap();
    g.test_spawn(1, angel, false, false).unwrap();
    assert_eq!(sing_moves(&g, song3), vec![alone(a)], "printed Singer 3");
    g.apply(activations_of(&g, gt)[0]);
    drive(&mut g, &[Move::Choose(a as u16)]);
    assert_eq!(sing_moves(&g, song3), vec![alone(a)]);
    assert!(sing_moves(&g, song5).is_empty(), "the timed Singer 5 ceased to exist (8.1.2)");
}

/// Rule 8.1.2 for the position loader's Singer granted this turn (`settle_loaded_singer`, Python's
/// `granted`): on Angel - Siren Singer (printed Singer 3) a loaded Singer 5 ceases to exist as it is
/// loaded, so at the loaded position's first decision she already can't sing Let It Go (cost 5),
/// and still can't after the next check. It used to be kept as a difference (5 - 3) that
/// `sing_value` added to her printed Singer, which 8.1.2 never removed: she sang as 5. On Baloo -
/// Laid-Back Bear (no Singer) the loaded Singer 5 applies. No Core program grants a numbered
/// Singer, so Python never sends one in a Core game.
#[test]
fn d13_3_a_loaded_singer_is_settled_by_rule_8_1_2() {
    let db = db();
    let angel = card(&db, "Angel - Siren Singer");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let song5 = card(&db, "Let It Go");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song5, filler], &[]], 0);
    let a = g.test_spawn(0, angel, false, false).unwrap();
    let b = g.test_spawn(0, baloo, false, false).unwrap();
    g.settle_loaded_singer(a, 5);
    g.settle_loaded_singer(b, 5);
    assert_eq!(
        sing_moves(&g, song5),
        vec![alone(b)],
        "at the loaded position itself: Baloo: Singer 5; Angel: printed Singer 3 only (8.1.2)"
    );
    // Any turn action runs the next game state check, before which `settle_keywords` runs again.
    let ink = (0..g.hand_len(0)).find(|&i| g.hand_card(0, i) == filler).unwrap();
    g.apply(Move::Ink(ink));
    drive(&mut g, &[]);
    assert_eq!(sing_moves(&g, song5), vec![alone(b)], "Baloo: Singer 5; Angel: printed Singer 3 only (8.1.2)");
}

/// D13 item 3: a numbered Singer granted "until the start of your next turn" has no store for its
/// number in Rust (only "this turn" has one, `singer_turn`). It used to be kept as the Singer bit,
/// a numberless Singer; it now stops. Ancestral Guitar edited to "Chosen character gains Singer 5
/// until the start of your next turn".
#[test]
#[should_panic(expected = "D13 item 3: a numbered Singer lasting past this turn")]
fn d13_3_a_longer_numbered_singer_stops() {
    let db = guitar_variant(5, 0, 1);
    let guitar = card(&db, "Ancestral Guitar");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 1);
    let gt = g.test_spawn(0, guitar, false, false).unwrap();
    let b = g.test_spawn(0, baloo, false, false).unwrap();
    g.test_spawn(1, baloo, false, false).unwrap();
    g.apply(activations_of(&g, gt)[0]);
    drive(&mut g, &[Move::Choose(b as u16)]);
}

/// D13 item 3, 8.11.3: "counts as having +2 cost to sing songs" lasting "until the start of your
/// next turn" has no store in Rust (only this turn's `sing_bonus_turn`). It used to be dropped
/// silently; it now stops. Ancestral Guitar edited to that duration.
#[test]
#[should_panic(expected = "D13 item 3: a singing bonus lasting past this turn")]
fn d13_3_a_longer_singing_bonus_stops() {
    let db = guitar_variant(0, 2, 1);
    let guitar = card(&db, "Ancestral Guitar");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 1);
    let gt = g.test_spawn(0, guitar, false, false).unwrap();
    let b = g.test_spawn(0, baloo, false, false).unwrap();
    g.test_spawn(1, baloo, false, false).unwrap();
    g.apply(activations_of(&g, gt)[0]);
    drive(&mut g, &[Move::Choose(b as u16)]);
}

/// D13 item 3, 8.11.3: "counts as having +2 cost to sing songs" "during their next turn" (an aura
/// row, `push_aura`) has no store in Rust either (only this turn's `sing_bonus_turn`); it used to
/// be dropped silently and now stops. Ancestral Guitar edited to that duration (lab.rs `dur_of`:
/// "target_next_turn" is 2).
#[test]
#[should_panic(expected = "D13 item 3: a singing bonus lasting past this turn")]
fn d13_3_a_singing_bonus_during_their_next_turn_stops() {
    let db = guitar_variant(0, 2, 2);
    let guitar = card(&db, "Ancestral Guitar");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 1);
    let gt = g.test_spawn(0, guitar, false, false).unwrap();
    let b = g.test_spawn(0, baloo, false, false).unwrap();
    g.test_spawn(1, baloo, false, false).unwrap();
    g.apply(activations_of(&g, gt)[0]);
    drive(&mut g, &[Move::Choose(b as u16)]);
}

/// A copy of the card database with Ancestral Guitar granting Singer `n` "this turn" (as
/// `guitar_variant(n, 0, 0)`) and Gyro-Evac's TAKE HER UP ("⟳, 1 ⬡ — Chosen character of yours gains
/// Evasive until the start of your next turn") edited to grant Singer without a number for that
/// duration. No Core program grants Singer past this turn. Also returns TAKE HER UP's lab effect.
fn guitar_and_gyro(n: i8) -> (Arc<CardDb>, u16) {
    let mut copy = (*guitar_variant(n, 0, 0)).clone();
    let gyro = card(&copy, "Gyro-Evac");
    let eff = copy.lab.cards[copy.cards[gyro as usize].lab_ix as usize].effects;
    let e = copy.lab.effects[eff as usize];
    assert_eq!(e.nops, 1, "TAKE HER UP: one apply");
    let op = &mut copy.lab.ops[e.ops as usize];
    assert_eq!(
        (format!("{:?}", op.kind), op.kw, op.dur),
        ("Apply".to_string(), KW_EVASIVE, 1),
        "TAKE HER UP: Evasive until the start of your next turn"
    );
    op.kw = KW_SINGER_BIT;
    op.kw_n = 0;
    (Arc::new(copy), eff)
}

/// Gyro-Evac's TAKE HER UP, as `legal` offers it (`Move::Activate { ability: 160 + i }`).
fn take_her_up(g: &Game, gyro: u8, effect: u16) -> Move {
    let i = g.test_usable_lab_abilities(gyro).iter().position(|&e| e == effect).expect("TAKE HER UP offered");
    Move::Activate { slot: gyro, ability: 160 + i as u8 }
}

/// Rule 8.1.2 between two applied grants: "If a card with a keyword that doesn't stack would get
/// that same keyword from an ability or action, the resolving effect that generates the keyword
/// with the longer duration applies, and the other one ceases to exist." Baloo - Laid-Back Bear
/// (cost 2, no Singer) gets the edited Ancestral Guitar's "Singer 5 this turn" and the edited
/// Gyro-Evac's "Singer until the start of your next turn", in either order: the second lasts
/// longer, so the Singer 5 ceases to exist and he sings at his cost (neither Let It Go, cost 5,
/// nor Fragile as a Flower, cost 3). Python's durations.py `settle_keywords` drops the shorter row
/// the same way. The Singer 5 used to stay next to the longer grant.
#[test]
fn d13_3_a_singer_this_turn_ceases_next_to_a_longer_applied_singer() {
    let (db, take) = guitar_and_gyro(5);
    let guitar = card(&db, "Ancestral Guitar");
    let gyro = card(&db, "Gyro-Evac");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let (song5, song3) = (card(&db, "Let It Go"), card(&db, "Fragile as a Flower"));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for guitar_first in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song5, song3], &[]], 0);
        g.test_ink(0, 2);
        let gt = g.test_spawn(0, guitar, false, false).unwrap();
        let gy = g.test_spawn(0, gyro, false, false).unwrap();
        let b = g.test_spawn(0, baloo, false, false).unwrap();
        // Another character on each side, so both items' "chosen character" is a choice.
        g.test_spawn(0, baloo, false, false).unwrap();
        g.test_spawn(1, baloo, false, false).unwrap();
        if guitar_first {
            g.apply(activations_of(&g, gt)[0]);
            drive(&mut g, &[Move::Choose(b as u16)]);
            assert_eq!(sing_moves(&g, song5), vec![alone(b)], "on its own the Singer 5 applies (8.11.1)");
            g.apply(take_her_up(&g, gy, take));
            drive(&mut g, &[Move::Choose(b as u16)]);
        } else {
            g.apply(take_her_up(&g, gy, take));
            drive(&mut g, &[Move::Choose(b as u16)]);
            assert!(sing_moves(&g, song3).is_empty(), "a Singer without a number: his cost");
            g.apply(activations_of(&g, gt)[0]);
            drive(&mut g, &[Move::Choose(b as u16)]);
        }
        assert!(sing_moves(&g, song5).is_empty(), "guitar first: {guitar_first}: the Singer 5 ceased to exist (8.1.2)");
        assert!(sing_moves(&g, song3).is_empty(), "guitar first: {guitar_first}: he counts as cost 2");
    }
}

/// Rule 8.1.2 between applied grants, for the position loader's rows (`ref_fx`, Python's timed
/// rows; `add_referee_row` as crates/guest loads them). One Baloo - Laid-Back Bear has a loaded
/// "gains Singer until the start of your next turn" row and gets the edited Ancestral Guitar's
/// Singer 5 this turn: the loaded row is longer, so the Singer 5 ceases to exist. Another has a
/// loaded "Singer 5 this turn" row and gets the edited Gyro-Evac's Singer until the start of your
/// next turn: the loaded row is shorter and ceases to exist, number and all. Neither sings Let It
/// Go (cost 5). The second used to: a loaded row was dropped only next to a printed, static or
/// source-bound Singer.
#[test]
fn d13_3_loaded_singer_rows_follow_rule_8_1_2_between_applied_grants() {
    let (db, take) = guitar_and_gyro(5);
    let guitar = card(&db, "Ancestral Guitar");
    let gyro = card(&db, "Gyro-Evac");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let (song5, song3) = (card(&db, "Let It Go"), card(&db, "Fragile as a Flower"));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song5, song3], &[]], 0);
    g.test_ink(0, 2);
    let gt = g.test_spawn(0, guitar, false, false).unwrap();
    let gy = g.test_spawn(0, gyro, false, false).unwrap();
    let long = g.test_spawn(0, baloo, false, false).unwrap();
    let short = g.test_spawn(0, baloo, false, false).unwrap();
    g.test_spawn(1, baloo, false, false).unwrap();
    // Player turn 1 now; player 0's next turn is player turn 3.
    g.add_referee_row(RefereeEffect {
        slot: Some(long),
        keywords: KW_SINGER_BIT,
        active: true,
        until_turn: 3,
        until_phase: UNTIL_START,
        ..RefereeEffect::default()
    });
    g.add_referee_row(RefereeEffect {
        slot: Some(short),
        keywords: KW_SINGER_BIT,
        singer: 5,
        active: true,
        until_turn: 1,
        until_phase: UNTIL_END,
        ..RefereeEffect::default()
    });
    assert_eq!(sing_moves(&g, song5), vec![alone(short)], "on its own the loaded Singer 5 applies");
    g.apply(activations_of(&g, gt)[0]);
    drive(&mut g, &[Move::Choose(long as u16)]);
    g.apply(take_her_up(&g, gy, take));
    drive(&mut g, &[Move::Choose(short as u16)]);
    assert!(sing_moves(&g, song5).is_empty(), "both Singer 5s ceased to exist next to a longer Singer (8.1.2)");
    assert!(sing_moves(&g, song3).is_empty(), "both count as cost 2");
}

/// A one-card lab catalog (the shape of data/executable.min.json) whose activated ability is one
/// `apply`, written as Ancestral Guitar's FROM THE HEART is, with the given keywords, singing bonus
/// and duration.
fn apply_catalog(keywords: serde_json::Value, singing_bonus: i64, duration: &str) -> String {
    serde_json::json!({"cards": [{
        "label": "Test Item - Synthetic", "type": "Item", "keywords": {},
        "effects": [{"trigger": "activate", "operations": [{
            "op": "apply", "selector": {"type": "Character", "side": "any", "other": false, "state": null},
            "duration": duration, "keywords": keywords, "singing_bonus": singing_bonus
        }], "optional": false, "cost": {"exert": true, "ink": 1}, "alternative": null}],
        "statics": [], "printed_names": ["Test Item"]
    }]})
    .to_string()
}

fn parse_lab(text: &str) -> LabCatalog {
    LabCatalog::parse(text, &mut Interner::new(), &mut Interner::new())
}

/// D13 item 3 when the catalog loads: a program granting a numbered Singer "until the start of
/// your next turn" has no store for the number (8.11.1, 8.1.2), so lab.rs refuses it as the
/// catalog loads instead of in the middle of a game (the run-time stop above stays as a
/// backstop). Synthetic program: no Core program grants a numbered Singer.
#[test]
#[should_panic(expected = "D13 item 3, refused when the catalog loads: a numbered Singer lasting past this turn")]
fn d13_3_a_longer_numbered_singer_is_refused_when_the_catalog_loads() {
    parse_lab(&apply_catalog(serde_json::json!({"Singer": 5}), 0, "next_start"));
}

/// D13 item 3 when the catalog loads, 8.11.3: "counts as having +2 cost to sing songs" "during
/// their next turn" has no store, so the catalog refuses it. Synthetic program: Ancestral Guitar's
/// singing bonus, the only one in Core, lasts this turn.
#[test]
#[should_panic(expected = "D13 item 3, refused when the catalog loads: a singing bonus lasting past this turn")]
fn d13_3_a_longer_singing_bonus_is_refused_when_the_catalog_loads() {
    parse_lab(&apply_catalog(serde_json::json!({"Singer": 0}), 2, "target_next_turn"));
}

/// Control: the Singer grants Rust has a store for still load: Ancestral Guitar's own shape
/// (Singer without a number and +2, this turn), a numbered Singer this turn (`singer_turn`) or on
/// an aura row ("during their next turn", "this challenge"), and Singer without a number until
/// the start of your next turn (`grant_long`).
#[test]
fn d13_3_singer_grants_with_a_store_still_load() {
    for (n, bonus, dur) in [
        (0i64, 2i64, "this_turn"),
        (5, 0, "this_turn"),
        (5, 0, "target_next_turn"),
        (5, 0, "this_challenge"),
        (0, 0, "next_start"),
    ] {
        let cat = parse_lab(&apply_catalog(serde_json::json!({"Singer": n}), bonus, dur));
        assert_eq!(cat.effects.len(), 1, "Singer {n}, bonus {bonus}, {dur}");
    }
}
