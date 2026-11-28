//! Unit port-A24 (issues A24 and A20): every removal of damage is a "healed" event that names the
//! remover and the amount removed (rules 1.9.2.3, 1.9.2.4), Temporary Shift's end-of-turn
//! removal included (8.10.8.5), and an ability that a removal triggers counts "each 1 damage
//! removed" from that removal (6.1.8). Rules references are to references/rules-2026-10.txt.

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

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn names(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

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

fn lore(g: &Game) -> i64 {
    player(g, 0)["lore"].as_i64().unwrap()
}

/// Isabela Madrigal - Caring Cultivator, DO NO WRONG: "Whenever you remove damage from one of your
/// characters, gain 1 lore for each 1 damage removed." The number is the damage the triggering
/// removal took off (rules 1.9.2.3, 6.1.8); moving damage off a character removes it (1.9.2.4).
/// The triggered ability's `removed_damage` was the 0 of a fresh frame, so it never gained lore.
#[test]
fn pm2_caring_cultivator_gains_1_lore_for_each_damage_removed() {
    let db = db();
    let cultivator = card(&db, "Isabela Madrigal - Caring Cultivator");
    let heir = card(&db, "Jasmine - Heir of Agrabah");
    let control = card(&db, "Isabela Madrigal - Perfectly in Control");
    let raven = card(&db, "Diablo - Watchful Raven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    // Jasmine - Heir of Agrabah removes 1 of Raven's 2 damage: 1 lore.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[heir], &[]], 0);
    g.test_ink(0, 1);
    g.test_spawn(0, cultivator, false, false).unwrap();
    let r = g.test_spawn(0, raven, false, false).unwrap();
    g.test_damage(r, 2);
    play(&mut g, heir);
    drive(&mut g, &[Move::Choose(r as u16), Move::Choose(1)]);
    assert_eq!(g.test_damage_of(r), 1);
    assert_eq!(lore(&g), 1, "1 damage removed: 1 lore");

    // SELF-CARE removes all 3 of Perfectly in Control's damage at the end of the turn: 3 lore.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, cultivator, false, false).unwrap();
    let c = g.test_spawn(0, control, false, false).unwrap();
    g.test_damage(c, 3);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.test_damage_of(c), 0);
    assert_eq!(lore(&g), 3, "3 damage removed: 3 lore");

    // Belle - Accomplished Mystic, ENHANCED HEALING: "move up to 3 damage counters from chosen
    // character to chosen opposing character". Moving Raven's 2 damage removes it from Raven
    // (1.9.2.4): 2 lore.
    let belle = card(&db, "Belle - Accomplished Mystic");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[belle], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(0, cultivator, false, false).unwrap();
    let r = g.test_spawn(0, raven, false, false).unwrap();
    let foe = g.test_spawn(1, raven, false, false).unwrap();
    g.test_damage(r, 2);
    play(&mut g, belle);
    drive(&mut g, &[Move::Choose(r as u16), Move::Choose(foe as u16), Move::Choose(2)]);
    assert_eq!((g.test_damage_of(r), g.test_damage_of(foe)), (0, 2));
    assert_eq!(lore(&g), 2, "2 damage moved off Raven: 2 lore");

    // Morgana Macawber - Reformed Spellcaster, JUST FOR YOU: "move 1 damage from each other
    // character to them". Each character's removal is its own event with its own amount: two
    // triggers, 1 + 1 lore.
    let morgana = card(&db, "Morgana Macawber - Reformed Spellcaster");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[morgana], &[]], 0);
    g.test_ink(0, 6);
    g.test_spawn(0, cultivator, false, false).unwrap();
    let a = g.test_spawn(0, raven, false, false).unwrap();
    let b = g.test_spawn(0, raven, false, false).unwrap();
    let foe = g.test_spawn(1, raven, false, false).unwrap();
    g.test_damage(a, 2);
    g.test_damage(b, 1);
    play(&mut g, morgana);
    drive(&mut g, &[Move::Choose(foe as u16)]);
    assert_eq!((g.test_damage_of(a), g.test_damage_of(b), g.test_damage_of(foe)), (1, 0, 2));
    assert_eq!(lore(&g), 2, "1 moved off each Raven: 1 + 1 lore");

    // Jasmine - Soothing Princess removes 2 from one Raven and 1 from the other: two triggers, each
    // counting its own removal, 3 lore (and 2 for her quest).
    let soothing = card(&db, "Jasmine - Soothing Princess");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, cultivator, false, false).unwrap();
    let j = g.test_spawn(0, soothing, false, false).unwrap();
    g.test_put_under(j, 1);
    let a = g.test_spawn(0, raven, false, false).unwrap();
    let b = g.test_spawn(0, raven, false, false).unwrap();
    g.test_damage(a, 2);
    g.test_damage(b, 1);
    g.apply(Move::Quest(j));
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        // Remove as much as allowed each time.
        let most = g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Choose(_))).max_by_key(|m| match m {
            Move::Choose(n) => *n,
            _ => 0,
        });
        g.apply(most.unwrap_or(g.legal().as_slice()[0]));
    }
    assert_eq!((g.test_damage_of(a), g.test_damage_of(b)), (0, 0));
    assert_eq!(lore(&g), 2 + 3, "her quest, then 2 + 1 damage removed");
}

/// Pluto - Rescue Dog, TO THE RESCUE: "When you play this character, you may remove up to 3 damage
/// from one of your characters." With Isabela Madrigal - Caring Cultivator in play, removing 2 is
/// 2 lore (1.9.2.3, 6.1.8). Rust gained 0.
#[test]
fn caring_cultivator_counts_the_2_damage_pluto_removes() {
    let db = db();
    let cultivator = card(&db, "Isabela Madrigal - Caring Cultivator");
    let pluto = card(&db, "Pluto - Rescue Dog");
    let raven = card(&db, "Diablo - Watchful Raven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[pluto], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(0, cultivator, false, false).unwrap();
    let r = g.test_spawn(0, raven, false, false).unwrap();
    g.test_damage(r, 2);
    play(&mut g, pluto);
    // "You may" (yes), the character, then the amount.
    drive(&mut g, &[Move::Choose(1), Move::Choose(r as u16), Move::Choose(2)]);
    assert_eq!(g.test_damage_of(r), 0);
    assert_eq!(lore(&g), 2, "2 damage removed: 2 lore");
}

/// Temporary Shift (8.10.8.5): "At the end of your turn, if this card is in play, remove all
/// damage from it and return only that card to your hand." That removal is a removal (1.9.2.3) by
/// you from one of your characters, so Isabela Madrigal - Caring Cultivator gains 1 lore for each
/// 1 removed (Python shift_rules.py `resolve_temporary_return` announces it: lore 2 here). Rust
/// cleared the damage without announcing it, so DO NO WRONG never triggered.
#[test]
fn pm2_temporary_shift_removal_counts_for_caring_cultivator() {
    let db = db();
    let cultivator = card(&db, "Isabela Madrigal - Caring Cultivator");
    let ming = card(&db, "Ming Lee - Overprotective Parent");
    let sun_yee = card(&db, "Sun Yee - Red Panda Spirit");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sun_yee], &[]], 0);
    g.test_ink(0, 2);
    g.test_spawn(0, cultivator, false, false).unwrap();
    let m = g.test_spawn(0, ming, false, false).unwrap();
    g.test_damage(m, 2);
    // Temporary Red Panda Shift 2 onto Ming Lee (a Red Panda).
    shift_onto(&mut g, sun_yee, m);
    settle(&mut g);
    assert_eq!((g.test_damage_of(m), lore(&g)), (2, 0));
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.test_card_at(m), Some(ming), "only Sun Yee went back to the hand");
    assert_eq!(g.test_damage_of(m), 0, "all damage removed");
    assert!(names(&player(&g, 0)["hand"]).iter().any(|c| c.starts_with("Sun Yee")));
    assert_eq!(lore(&g), 2, "2 damage removed by Temporary Shift: 2 lore");
}

/// Grand Pabbie - Oldest and Wisest, ANCIENT INSIGHT: "Whenever you remove 1 or more damage from
/// one of your characters, gain 2 lore." Sun Yee - Red Panda Spirit's Temporary Shift removes all
/// damage from her at the end of your turn (8.10.8.5): a removal by you from one of your
/// characters (1.9.2.3), so ANCIENT INSIGHT triggers. Rust set the damage to 0 silently: 0 lore.
#[test]
fn temporary_shift_removal_triggers_grand_pabbie() {
    let db = db();
    let pabbie = card(&db, "Grand Pabbie - Oldest and Wisest");
    let ming = card(&db, "Ming Lee - Overprotective Parent");
    let sun_yee = card(&db, "Sun Yee - Red Panda Spirit");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sun_yee], &[]], 0);
    g.test_ink(0, 2);
    g.test_spawn(0, pabbie, false, false).unwrap();
    let m = g.test_spawn(0, ming, false, false).unwrap();
    g.test_damage(m, 1);
    shift_onto(&mut g, sun_yee, m);
    settle(&mut g);
    assert_eq!(lore(&g), 0);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.test_card_at(m), Some(ming), "only Sun Yee went back to the hand");
    assert_eq!(g.test_damage_of(m), 0, "all damage removed");
    assert_eq!(lore(&g), 2, "ANCIENT INSIGHT: 2 lore");

    // No damage on her: nothing is removed, so nothing triggers.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sun_yee], &[]], 0);
    g.test_ink(0, 2);
    g.test_spawn(0, pabbie, false, false).unwrap();
    let m = g.test_spawn(0, ming, false, false).unwrap();
    shift_onto(&mut g, sun_yee, m);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.test_card_at(m), Some(ming));
    assert_eq!(lore(&g), 0, "no damage removed: no lore");
}

/// DO NO WRONG triggers on "one of your characters" only, removed by you (Python's healed
/// listener: `side` own and `by_owner`). Jumba Jookiba - Prolific Inventor removing 2 damage from
/// an opposing character gives Jumba's 2 lore and nothing more (Python: lore 2). A guard for this
/// port: the removal's amount reaches only the abilities the removal really triggers.
#[test]
fn pm2_removing_damage_from_an_opposing_character_gains_nothing() {
    let db = db();
    let cultivator = card(&db, "Isabela Madrigal - Caring Cultivator");
    let jumba = card(&db, "Jumba Jookiba - Prolific Inventor");
    let raven = card(&db, "Diablo - Watchful Raven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, cultivator, false, false).unwrap();
    let j = g.test_spawn(0, jumba, false, false).unwrap();
    let foe = g.test_spawn(1, raven, false, false).unwrap();
    g.test_damage(foe, 2);
    g.apply(Move::Quest(j));
    drive(&mut g, &[Move::Choose(1), Move::Choose(foe as u16)]);
    assert_eq!(g.test_damage_of(foe), 0, "Jumba removed the opposing Raven's damage");
    assert_eq!(lore(&g), 2, "Jumba's 2 lore only: not one of your characters");
}

/// I'm Never Not by Your Side: "Remove up to 4 damage total from any number of your characters.
/// You gain 1 lore for each 1 damage removed this way." Each character's removal is its own
/// event (linked_rules.py `linked_heal_spread`), so DO NO WRONG triggers once per character with
/// that character's amount: 2 + 2 removed gives 4 lore from the song and 2 + 2 from Isabela
/// (Python: lore 8). Rust gave the song's 4 only.
#[test]
fn pm2_im_never_not_by_your_side_triggers_caring_cultivator_per_character() {
    let db = db();
    let cultivator = card(&db, "Isabela Madrigal - Caring Cultivator");
    let song = card(&db, "I'm Never Not by Your Side");
    let ally = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(0, cultivator, false, false).unwrap();
    let a = g.test_spawn(0, ally, false, false).unwrap();
    let b = g.test_spawn(0, ally, false, false).unwrap();
    g.test_damage(a, 2);
    g.test_damage(b, 3);
    play(&mut g, song);
    // `Choose(slot | amount << 8)` per character, `Decline` finishes.
    let pick = |s: u8, n: u16| Move::Choose(s as u16 | n << 8);
    drive(&mut g, &[pick(a, 2), pick(b, 2), Move::Decline]);
    assert_eq!((g.test_damage_of(a), g.test_damage_of(b)), (0, 1));
    assert_eq!(lore(&g), 4 + 2 + 2, "the song's 4, then DO NO WRONG for 2 and for 2");
}
