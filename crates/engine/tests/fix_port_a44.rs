//! Unit port-A44 (known issue A44): a card picked while an effect resolves is "chosen" (the event
//! that Tod - Knows All the Tricks and Flynn Rider - High-Climbing Rogue listen to) only when the
//! pick is a choice, and a move chooses its characters and its location.
//!
//! - A pick the text doesn't call a choice is a selection, not a choice (docs/RULES-DECISIONS.md
//!   section 17). The glossary's "requirement": "A choice or selection that must be made in the
//!   card's instructions. For example, 'Banish up to 2 chosen characters' includes the requirement
//!   of 'up to 2 chosen characters,' while 'play a character' include the requirement of 'a
//!   character.'" Rule 6.1.3.1 Example A: "'Banish chosen character' is an effect with a choice
//!   requirement (chosen character)." Rule 6.7.3: "a choice or selection". Rule 8.15.2: "Effects
//!   that don't require the player to choose still affect a character with Ward."
//! - A move chooses its characters and its location, whatever the effect's words. Rule 4.7.1: "A
//!   player can choose only their characters to move. A player can choose only their locations to
//!   move characters to." Rule 4.7.3.1: "the player chooses one of their characters and one of
//!   their locations". Rule 4.7.4: "the chosen character moves to the chosen location". So "him"
//!   and a location the effect names ("that location") are chosen too.
//!
//! Rules references are to references/rules-2026-10.txt; card texts are the current ones (1.1.5).

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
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

fn activations_of(g: &Game, slot: u8) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot)).collect()
}

/// The slots noted as chosen this turn, in order.
fn chosen_slots(g: &Game) -> Vec<u8> {
    g.test_chosen_this_turn().iter().map(|(s, _)| *s).collect()
}

// ---- Not a choice: the text never says "choose" or "chosen" (RULES-DECISIONS section 17) ----

/// I'm Never Not by Your Side: "Remove up to 4 damage total from any number of your characters.
/// You gain 1 lore for each 1 damage removed this way." "Any number of your characters" has no
/// "choose" or "chosen" and no rule makes it a choice: it is a selection, the glossary's "a
/// character" (6.1.3.1 Example A; 6.7.3; 8.15.2; RULES-DECISIONS section 17). So a character the
/// song gives an amount, 0 included, is not chosen, and Tod - Knows All the Tricks, IMPRESSIVE
/// LEAPS ("Twice during your turn, whenever this character is chosen for an action or an item's
/// ability, you may ready him") stays exerted. Main notes every heal-spread pick as chosen
/// (lab_reveal.rs `lab_heal_spread`), so he readied.
#[test]
fn chosen_im_never_not_by_your_side_leaves_an_exerted_tod_exerted() {
    let db = db();
    let song = card(&db, "I'm Never Not by Your Side");
    let tod = card(&db, "Tod - Knows All the Tricks");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    // `Choose(slot | amount << 8)` per character, `Decline` finishes.
    let pick = |s: u8, n: u16| Move::Choose(s as u16 | n << 8);
    for (damage, amount) in [(2u8, 2u16), (0, 0)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
        g.test_ink(0, 5);
        let t = g.test_spawn(0, tod, true, false).unwrap();
        if damage > 0 {
            g.test_damage(t, damage);
        }
        let lore = g.lore(0);
        play(&mut g, song);
        // Any "you may ready him" offered afterwards is taken (the first legal move, yes).
        drive(&mut g, &[pick(t, amount), Move::Decline]);
        assert_eq!(g.test_damage_of(t), damage - amount as u8, "{amount} damage removed from Tod");
        assert_eq!(g.lore(0), lore + amount as i16, "1 lore for each 1 damage removed");
        assert!(!chosen_slots(&g).contains(&t), "given {amount}: \"any number of your characters\" doesn't choose Tod");
        assert!(g.test_exerted(t), "given {amount}: not chosen, so IMPRESSIVE LEAPS doesn't ready him");
    }
}

/// Luisa Madrigal - No Pressure, SHOULDER THE BURDEN: "move up to 3 damage from chosen character
/// to this character". "This character" names the source; it is not a choice (as a "this
/// character" selector never is). Mim's Malice's "to chosen opposing character" is one. Moving
/// damage is no move of a character (4.7). Main notes Luisa as chosen (`lab_move_damage`).
#[test]
fn chosen_moving_damage_to_this_character_does_not_choose_her() {
    let db = db();
    let luisa = card(&db, "Luisa Madrigal - No Pressure");
    let malice = card(&db, "Mim's Malice");
    let other = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let hurt = g.test_spawn(0, other, false, false).unwrap();
    let l = g.test_spawn(0, luisa, false, false).unwrap();
    assert_eq!((hurt, l), (0, 1));
    g.test_damage(hurt, 2);
    g.apply(Move::Quest(l));
    // "you may": yes (Choose(1)); from Abigail; to Luisa, the only destination; all 2 damage.
    drive(&mut g, &[Move::Choose(1), Move::Choose(hurt as u16), Move::Choose(l as u16), Move::Choose(2)]);
    assert_eq!((g.test_damage_of(hurt), g.test_damage_of(l)), (0, 2), "the damage moved to Luisa");
    assert!(g.test_chosen_this_turn().iter().any(|(s, _)| *s == hurt), "\"from chosen character\" is chosen");
    assert!(!g.test_chosen_this_turn().iter().any(|(s, _)| *s == l), "\"this character\" is not chosen");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[malice], &[]], 0);
    g.test_ink(0, 5);
    let hurt = g.test_spawn(0, other, false, false).unwrap();
    let foe = g.test_spawn(1, other, false, false).unwrap();
    g.test_damage(hurt, 2);
    play(&mut g, malice);
    drive(&mut g, &[Move::Choose(hurt as u16), Move::Choose(foe as u16)]);
    assert!(g.test_chosen_this_turn().iter().any(|(s, _)| *s == foe), "\"chosen opposing character\" is chosen");
}

/// Recovered Page, WHISPERED POWER ("1 ⬡, Banish this item — Put the top card of your deck
/// facedown under one of your characters or locations with Boost") picks a card without choosing
/// it (the glossary's "a character"; 6.1.3.1; RULES-DECISIONS section 17): nothing is recorded as
/// chosen. Main records it. (Pluto - Rescue Dog's TO THE RESCUE was the other example here, by its
/// superseded printing, id 711: "from one of your characters". Its current printing, id 1952, says
/// "from chosen character of yours", which rule 1.1.5 makes official: it chooses, see
/// `chosen_character_of_yours_is_chosen` below.)
#[test]
fn chosen_one_of_your_characters_is_not_chosen() {
    let db = db();
    let page = card(&db, "Recovered Page");
    let boost = card(&db, "Beast - Aggressive Lord");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 1);
    let p = g.test_spawn(0, page, false, false).unwrap();
    let b = g.test_spawn(0, boost, false, false).unwrap();
    g.apply(activations_of(&g, p)[0]);
    drive(&mut g, &[Move::Choose(b as u16)]);
    assert!(!g.test_in_play(p), "the cost was paid");
    assert!(g.test_chosen_this_turn().is_empty(), "Recovered Page: nothing chosen");
}

/// Pluto - Rescue Dog, TO THE RESCUE, by its current printing (id 1952; rule 1.1.5: "The most
/// current updated information is the official version for gameplay"): "When you play this
/// character, you may remove up to 3 damage from chosen character of yours." "Chosen character of
/// yours" is a choice (6.1.3.1 Example A), so the character the damage is removed from is recorded
/// as chosen. (Its superseded printing, id 711, said "from one of your characters", which chose
/// nothing; A44's point for "one of your characters" stays with Recovered Page and Roo - Little
/// Helper.)
#[test]
fn chosen_character_of_yours_is_chosen() {
    let db = db();
    let pluto = card(&db, "Pluto - Rescue Dog");
    let other = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[pluto], &[]], 0);
    g.test_ink(0, 5);
    let hurt = g.test_spawn(0, other, false, false).unwrap();
    g.test_damage(hurt, 2);
    play(&mut g, pluto);
    drive(&mut g, &[Move::Choose(hurt as u16), Move::Choose(2)]);
    assert_eq!(g.test_damage_of(hurt), 0, "2 damage removed from the character chosen");
    assert_eq!(chosen_slots(&g), vec![hurt], "Pluto: \"chosen character of yours\" is chosen");
}

/// Roo - Little Helper, HOPPING IN: "⟳ — Put this character facedown under one of your characters
/// or locations with Boost." The recipient is selected, not chosen (RULES-DECISIONS section 17).
/// Main notes it (lab_reveal.rs `lab_source_under`, a path the audit branch never saw).
#[test]
fn chosen_roo_goes_under_one_of_your_characters_without_choosing_it() {
    let db = db();
    let roo = card(&db, "Roo - Little Helper");
    let boost = card(&db, "Beast - Aggressive Lord");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let r = g.test_spawn(0, roo, false, false).unwrap();
    let b = g.test_spawn(0, boost, false, false).unwrap();
    g.apply(activations_of(&g, r)[0]);
    drive(&mut g, &[Move::Choose(b as u16)]);
    assert!(!g.test_in_play(r), "Roo went under Beast");
    assert!(g.test_chosen_this_turn().is_empty(), "\"one of your characters or locations with Boost\": nothing chosen");
}

// ---- A move chooses its characters and its location (4.7.1, 4.7.3.1, 4.7.4) ----

/// Hyperia City Express, EASY COMMUTE: "⟳ — Move a character of yours to a location for free."
/// The text never says "chosen", but a move chooses its character and its location (rule 4.7.1:
/// "A player can choose only their characters to move. A player can choose only their locations to
/// move characters to"; 4.7.3.1; 4.7.4: "the chosen character moves to the chosen location"),
/// whether a turn action or an effect moves it. So Tod - Knows All the Tricks is chosen for an
/// item's ability, and IMPRESSIVE LEAPS ("Twice during your turn, whenever this character is
/// chosen for an action or an item's ability, you may ready him") readies him. (Main passes: a
/// guard for the port, whose `F_NO_CHOICE` must not reach a move's picks.)
#[test]
fn chosen_hyperia_city_express_moving_an_exerted_tod_readies_him() {
    let db = db();
    let tod = card(&db, "Tod - Knows All the Tricks");
    let express = card(&db, "Hyperia City Express");
    let cove = card(&db, "Hidden Cove - Tranquil Haven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let t = g.test_spawn(0, tod, true, false).unwrap();
    let x = g.test_spawn(0, express, false, false).unwrap();
    let c = g.test_spawn(0, cove, false, false).unwrap();
    g.apply(activations_of(&g, x)[0]);
    // Tod, Hidden Cove, then IMPRESSIVE LEAPS's "you may ready him": yes (Choose(1)).
    drive(&mut g, &[Move::Choose(t as u16), Move::Choose(c as u16), Move::Choose(1)]);
    assert_eq!(g.test_at(t), c, "Tod moved to Hidden Cove");
    assert_eq!(chosen_slots(&g), vec![t, c], "the move chooses Tod and Hidden Cove");
    assert!(!g.test_exerted(t), "chosen for an item's ability: IMPRESSIVE LEAPS readies him");
}

/// Hyperia City Express moving Tod - Knows All the Tricks: the move chooses Tod once and the
/// location once (4.7.3.1), so exactly one "chosen" each, whichever path notes it. The port
/// replaces main's location note in `lab_move_free` with `note_pick`: keeping both would note
/// the location twice. (Main passes: a guard for the port.)
#[test]
fn chosen_hyperia_city_express_notes_tod_and_the_location_once_each() {
    let db = db();
    let tod = card(&db, "Tod - Knows All the Tricks");
    let express = card(&db, "Hyperia City Express");
    let cove = card(&db, "Hidden Cove - Tranquil Haven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let t = g.test_spawn(0, tod, false, false).unwrap();
    let x = g.test_spawn(0, express, false, false).unwrap();
    let c = g.test_spawn(0, cove, false, false).unwrap();
    g.apply(activations_of(&g, x)[0]);
    drive(&mut g, &[Move::Choose(t as u16), Move::Choose(c as u16)]);
    assert_eq!(g.test_at(t), c, "Tod moved to Hidden Cove");
    let notes = chosen_slots(&g);
    assert_eq!(notes.iter().filter(|s| **s == t).count(), 1, "Tod is chosen once: {notes:?}");
    assert_eq!(notes.iter().filter(|s| **s == c).count(), 1, "Hidden Cove is chosen once: {notes:?}");
    assert_eq!(notes.len(), 2, "nothing else is chosen: {notes:?}");
}

/// Touch the Sky (an action): "Move a character of yours to a location for free. Then, draw cards
/// equal to that location's ◊." The move chooses Tod - Knows All the Tricks and the location, for
/// an action: IMPRESSIVE LEAPS readies him (rules 4.7.1, 4.7.3.1, 4.7.4). (Main passes: a guard.)
#[test]
fn chosen_touch_the_sky_moving_an_exerted_tod_readies_him() {
    let db = db();
    let tod = card(&db, "Tod - Knows All the Tricks");
    let sky = card(&db, "Touch the Sky");
    let cove = card(&db, "Hidden Cove - Tranquil Haven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sky], &[]], 0);
    g.test_ink(0, 9);
    let t = g.test_spawn(0, tod, true, false).unwrap();
    let c = g.test_spawn(0, cove, false, false).unwrap();
    play(&mut g, sky);
    drive(&mut g, &[Move::Choose(t as u16), Move::Choose(c as u16), Move::Choose(1)]);
    assert_eq!(g.test_at(t), c, "Tod moved to Hidden Cove");
    assert_eq!(chosen_slots(&g), vec![t, c], "the move chooses Tod and Hidden Cove");
    assert!(!g.test_exerted(t), "chosen for an action: IMPRESSIVE LEAPS readies him");
}

/// The Game's Afoot! (an action): "Move up to 2 of your characters to the same location for free.
/// That location gains Resist +2 until the start of your next turn." No "choose" in the text, but
/// the move chooses each character and the location (4.7.1, 4.7.3.1, 4.7.4), for an action: Tod -
/// Knows All the Tricks, IMPRESSIVE LEAPS readies him. (Main passes: a guard for the port's
/// `lab_move_many`.)
#[test]
fn chosen_the_games_afoot_moving_an_exerted_tod_readies_him() {
    let db = db();
    let tod = card(&db, "Tod - Knows All the Tricks");
    let afoot = card(&db, "The Game's Afoot!");
    let other = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let cove = card(&db, "Hidden Cove - Tranquil Haven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[afoot], &[]], 0);
    g.test_ink(0, 9);
    let t = g.test_spawn(0, tod, true, false).unwrap();
    let o = g.test_spawn(0, other, false, false).unwrap();
    let c = g.test_spawn(0, cove, false, false).unwrap();
    play(&mut g, afoot);
    // Tod, Abigail, Hidden Cove, then "you may ready him": yes (Choose(1)).
    drive(&mut g, &[Move::Choose(t as u16), Move::Choose(o as u16), Move::Choose(c as u16), Move::Choose(1)]);
    assert_eq!((g.test_at(t), g.test_at(o)), (c, c), "both moved to Hidden Cove");
    assert_eq!(chosen_slots(&g), vec![t, o, c], "each character, then the location");
    assert!(!g.test_exerted(t), "chosen for an action: IMPRESSIVE LEAPS readies him");
}

/// Colonel Hathi - On the March, HUP, TWO, THREE, FOUR: "Whenever this character quests, you may
/// move him to one of your locations for free." The effect names the character, and the move
/// still chooses him and the location (rules 4.7.3.1, 4.7.4). Main notes the location only
/// (`lab_move_free`'s `mv_self` start notes nothing).
#[test]
fn chosen_moving_him_chooses_him_and_the_location() {
    let db = db();
    let hathi = card(&db, "Colonel Hathi - On the March");
    let cove = card(&db, "Hidden Cove - Tranquil Haven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let h = g.test_spawn(0, hathi, false, false).unwrap();
    let c = g.test_spawn(0, cove, false, false).unwrap();
    g.apply(Move::Quest(h));
    // "you may": yes (Choose(1)); Hidden Cove.
    drive(&mut g, &[Move::Choose(1), Move::Choose(c as u16)]);
    assert_eq!(g.test_at(h), c, "he moved to Hidden Cove");
    assert_eq!(chosen_slots(&g), vec![h, c], "the move chooses him and Hidden Cove");
}

/// Tuk Tuk - Lively Partner, ON A ROLL: "When you play this character, you may move him and one of
/// your other characters to the same location for free." The move chooses Tuk Tuk, the other
/// character and the location (rules 4.7.1, 4.7.3.1, 4.7.4). Main notes the other character and
/// the location, not him (`lab_move_group`).
#[test]
fn chosen_tuk_tuk_chooses_him_the_other_character_and_the_location() {
    let db = db();
    let tuk = card(&db, "Tuk Tuk - Lively Partner");
    let other = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let cove = card(&db, "Hidden Cove - Tranquil Haven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tuk], &[]], 0);
    g.test_ink(0, 9);
    let o = g.test_spawn(0, other, false, false).unwrap();
    let c = g.test_spawn(0, cove, false, false).unwrap();
    play(&mut g, tuk);
    // "you may": yes (Choose(1)); the other character; Hidden Cove.
    drive(&mut g, &[Move::Choose(1), Move::Choose(o as u16), Move::Choose(c as u16)]);
    let k = slot_of(&g, tuk);
    assert_eq!((g.test_at(k), g.test_at(o)), (c, c), "both moved to Hidden Cove");
    assert_eq!(chosen_slots(&g), vec![k, o, c], "the move chooses Tuk Tuk, the other character and Hidden Cove");
}

/// Tuk Tuk - Lively Partner moving an exerted Tod - Knows All the Tricks chooses him (rules 4.7.1,
/// 4.7.3.1), but for a character's ability, not "for an action or an item's ability": IMPRESSIVE
/// LEAPS doesn't ready him (`choosing_source_types`, on main since 568a2ed; the branch had this
/// test ignored for want of it). Main fails on the missing "him" note.
#[test]
fn chosen_tuk_tuk_moving_an_exerted_tod_leaves_him_exerted() {
    let db = db();
    let tuk = card(&db, "Tuk Tuk - Lively Partner");
    let tod = card(&db, "Tod - Knows All the Tricks");
    let cove = card(&db, "Hidden Cove - Tranquil Haven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tuk], &[]], 0);
    g.test_ink(0, 9);
    let t = g.test_spawn(0, tod, true, false).unwrap();
    let c = g.test_spawn(0, cove, false, false).unwrap();
    play(&mut g, tuk);
    // "you may": yes (Choose(1)); Tod; Hidden Cove.
    drive(&mut g, &[Move::Choose(1), Move::Choose(t as u16), Move::Choose(c as u16)]);
    let k = slot_of(&g, tuk);
    assert_eq!((g.test_at(k), g.test_at(t)), (c, c), "both moved to Hidden Cove");
    assert_eq!(chosen_slots(&g), vec![k, t, c], "the move chooses Tuk Tuk, Tod and Hidden Cove");
    assert!(g.test_exerted(t), "chosen for a character's ability: IMPRESSIVE LEAPS doesn't ready him");
}

/// Carl Fredricksen - On the Move, MOVING PARTNER: "Whenever you play a location, you may move this
/// character and up to 1 of your other characters to that location for free." The move chooses
/// Carl, the other character and the location (4.7.3.1: "the player chooses one of their
/// characters and one of their locations"; 4.7.4), "that location" included: the effect naming it
/// doesn't stop the move choosing it, as "him" doesn't. Main notes the other character only (and
/// nothing at all with no other character): `lab_move_group` and `mg_complete`. This reverses
/// lockstep_fixes.rs `moving_partner_chooses_the_other_character_not_that_location`.
#[test]
fn chosen_moving_partner_chooses_him_the_other_character_and_that_location() {
    let db = db();
    let carl = card(&db, "Carl Fredricksen - On the Move");
    let friend = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let cove = card(&db, "Hidden Cove - Tranquil Haven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[cove], &[]], 0);
    g.test_ink(0, 4);
    let k = g.test_spawn(0, carl, false, false).unwrap();
    let f = g.test_spawn(0, friend, false, false).unwrap();
    play(&mut g, cove);
    // "you may": yes (Choose(1)); the other character.
    drive(&mut g, &[Move::Choose(1), Move::Choose(f as u16)]);
    let l = slot_of(&g, cove);
    assert_eq!((g.test_at(k), g.test_at(f)), (l, l), "both moved to Hidden Cove");
    assert_eq!(chosen_slots(&g), vec![k, f, l], "the move chooses Carl, the other character and that location");

    // No other character: Carl and that location.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[cove], &[]], 0);
    g.test_ink(0, 4);
    let k = g.test_spawn(0, carl, false, false).unwrap();
    play(&mut g, cove);
    drive(&mut g, &[Move::Choose(1)]);
    let l = slot_of(&g, cove);
    assert_eq!(g.test_at(k), l, "Carl moved to Hidden Cove");
    assert_eq!(chosen_slots(&g), vec![k, l], "alone: the move chooses Carl and that location");
}

/// Goofy - Set for Adventure, FAMILY VACATION: "Once during your turn, whenever this character
/// moves to a location, you may move one of your other characters to that location for free. If
/// you do, draw a card." The move chooses the other character and "that location" (4.7.3.1,
/// 4.7.4). Main notes the character only (`lab_move_free`, `mv_fixed_loc`). Goofy's own move is a
/// turn action, so only the notes after it are compared.
#[test]
fn chosen_family_vacation_chooses_the_other_character_and_that_location() {
    let db = db();
    let goofy = card(&db, "Goofy - Set for Adventure");
    let friend = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let cove = card(&db, "Hidden Cove - Tranquil Haven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let gf = g.test_spawn(0, goofy, false, false).unwrap();
    let f = g.test_spawn(0, friend, false, false).unwrap();
    let c = g.test_spawn(0, cove, false, false).unwrap();
    g.apply(Move::Relocate { character: gf, location: c });
    let before = chosen_slots(&g).len();
    // "you may": yes (Choose(1)); the other character.
    drive(&mut g, &[Move::Choose(1), Move::Choose(f as u16)]);
    assert_eq!((g.test_at(gf), g.test_at(f)), (c, c), "both at Hidden Cove");
    assert_eq!(chosen_slots(&g)[before..].to_vec(), vec![f, c], "the move chooses the other character and that location");
}

// ---- The programs carry whether their text chooses ----

/// Whether an ability's text chooses what it picks travels with its card's program
/// (`effect_chooses`, one flag per effect, written by tools/export_cards.py from the text with
/// Python `chosen_rules.text_chooses`; `LabOp::chooses`). Pluto - Rescue Dog's superseded printing
/// (id 711: "from one of your characters") compiled to the same program as Antonio Madrigal -
/// Animal Doctor's "from chosen character of yours"; only the text told them apart (the glossary's
/// "requirement", 6.1.3.1). Its current printing (id 1952), which rule 1.1.5 makes official, says
/// "from chosen character of yours" too, so both choose. Lonely Grave's cost chooses ("Banish chosen character of yours") and its effect doesn't. The
/// move cards' texts never say "choose" either (Hyperia City Express, Tuk Tuk - Lively Partner, The
/// Game's Afoot!, Touch the Sky), so their flags are false too, yet their moves choose all the
/// same (rule 4.7.1; `Game::pick_is_choice`, the move tests above). Main's programs have no
/// `effect_chooses` and LabOp has no `chooses` (this file does not compile on main for that alone).
#[test]
fn chosen_programs_carry_whether_their_text_chooses() {
    let programs: Value = serde_json::from_str(include_str!("../../../data/executable.min.json")).unwrap();
    for program in programs["cards"].as_array().unwrap() {
        let n = program["effects"].as_array().map_or(0, |e| e.len());
        assert_eq!(
            program["effect_chooses"].as_array().map(|f| f.len()),
            Some(n),
            "{}: one flag per effect (regenerate data/executable.min.json with tools/export_cards.py)",
            program["label"]
        );
    }
    let db = db();
    let ops = |label: &str| -> Vec<bool> {
        let lix = *db.lab.by_label.get(&label.to_lowercase()).unwrap_or_else(|| panic!("no program for {label}")) as usize;
        let c = &db.lab.cards[lix];
        (0..c.n_effects as u16)
            .flat_map(|k| {
                let e = &db.lab.effects[(c.effects + k) as usize];
                (e.ops..e.ops + e.nops).map(|i| db.lab.ops[i as usize].chooses()).collect::<Vec<_>>()
            })
            .collect()
    };
    for label in [
        "Darkwing Tower - Icy Headquarters",
        "Recovered Page",
        "Lonely Grave",
        "Roo - Little Helper",
        "I'm Never Not by Your Side",
        // Moves: the text chooses nothing, the move does (rule 4.7.1).
        "Hyperia City Express",
        "Tuk Tuk - Lively Partner",
        "The Game's Afoot!",
        "Touch the Sky",
    ] {
        let o = ops(label);
        assert!(!o.is_empty() && o.iter().all(|c| !c), "{label}: its text chooses nothing");
    }
    // Pluto - Rescue Dog: its current printing chooses (1.1.5).
    for label in [
        "Antonio Madrigal - Animal Doctor",
        "Pluto - Rescue Dog",
        "Carl's House - Flying High",
        "Mim's Malice",
        "The Claw",
        "Escape Plan",
    ] {
        let o = ops(label);
        assert!(!o.is_empty() && o.iter().all(|c| *c), "{label}: its text chooses");
    }
    let lix = *db.lab.by_label.get("lonely grave").unwrap() as usize;
    assert!(db.lab.effects[db.lab.cards[lix].effects as usize].cost_chosen, "Lonely Grave's cost is chosen");
}
