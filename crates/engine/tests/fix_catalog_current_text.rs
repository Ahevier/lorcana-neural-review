//! Unit catalog_current_text (known issue A17): each Core card plays by its current printing.
//! Rule 1.1.5: "Card text and rules may be updated. The most current updated information is the
//! official version for gameplay." The catalog compiled every card from its oldest printing (lab.py
//! `normalize`, official_identity.py `canonicalize_official_cards`, rules_catalog.py
//! `compile_catalog`), so these cards ran superseded text in both engines (they read the same
//! compiled programs, data/executable.min.json), and Winnie the Pooh - Hunny Wizard lacked the
//! classification its current printing adds (data/cards.json, which this engine reads for
//! classifications). Rules references are to references/rules-2026-10.txt; card ids are
//! data/allCards.json's.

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

/// Resolve pending choices taking the first offered move that isn't a decline (a "may" is
/// `[Choose(1), Decline]`, so every "may" is accepted).
fn accept(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        g.apply(moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]));
    }
    panic!("did not settle");
}

/// Take first moves until a "may" (a `Decline`) is offered; false if the position settles first.
fn until_may(g: &mut Game) -> bool {
    for _ in 0..32 {
        if g.is_settled() {
            return false;
        }
        let moves = g.legal().as_slice().to_vec();
        if moves.contains(&Move::Decline) {
            return true;
        }
        g.apply(moves[0]);
    }
    panic!("did not settle");
}

/// Apply the scripted moves in order, each when it is offered, and the first legal move otherwise,
/// until the position settles; every scripted move must have been applied.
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

/// The "may" (6.1.4) is offered as yes or no: `[Choose(1), Decline]`.
fn assert_yes_no(g: &Game, what: &str) {
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(1), Move::Decline], "{what}: a yes/no");
}

fn chosen_slots(g: &Game) -> Vec<u8> {
    g.test_chosen_this_turn().iter().map(|(s, _)| *s).collect()
}

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn names(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

fn board_has(g: &Game, p: usize, prefix: &str) -> bool {
    names(&player(g, p)["board"]).iter().any(|b| b.starts_with(prefix))
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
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

/// Moana - Of Motunui, WE CAN FIX IT (current text, id 1956): "Whenever this character quests, you
/// may ready your other exerted Princess characters. If you do, they can't quest for the rest of
/// this turn." Rules 1.1.5 and 6.1.5.1 ("If [A] can't be completely performed, the effect can't
/// continue in sequence"). Accepted: the exerted Princess (Moana - Undeterred Voyager) is readied
/// and can't quest; the ready, dry Aurora - Regal Princess is untouched and can quest. With no other
/// exerted Princess nobody is restricted (the set 9 Q&A on id 1956: "If you don't use We Can Fix
/// It, your other Princess characters can quest as normal"). Main compiles the oldest text (id 14:
/// "ready your other Princess characters. They can't quest ..."): Aurora can't quest.
#[test]
fn moana_of_motunui_readies_and_restricts_only_her_other_exerted_princesses() {
    let db = db();
    let moana = card(&db, "Moana - Of Motunui");
    let voyager = card(&db, "Moana - Undeterred Voyager");
    let aurora = card(&db, "Aurora - Regal Princess");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let m = g.test_spawn(0, moana, false, false).unwrap();
    let v = g.test_spawn(0, voyager, true, false).unwrap();
    let a = g.test_spawn(0, aurora, false, false).unwrap();
    g.apply(Move::Quest(m));
    accept(&mut g);
    assert!(!g.test_exerted(v), "the exerted Princess is readied");
    assert!(!g.legal().as_slice().contains(&Move::Quest(v)), "the Princess she readied can't quest");
    assert!(!g.test_exerted(a));
    assert!(g.legal().as_slice().contains(&Move::Quest(a)), "the Princess that was already ready can still quest");

    // No other exerted Princess: nothing is readied, so nobody is restricted.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let m = g.test_spawn(0, moana, false, false).unwrap();
    let a = g.test_spawn(0, aurora, false, false).unwrap();
    g.apply(Move::Quest(m));
    accept(&mut g);
    assert!(g.legal().as_slice().contains(&Move::Quest(a)), "no exerted Princess: Aurora can still quest");
}

/// Raya - Headstrong, NOTE TO SELF, DON'T DIE (current text, id 2063): "During your turn, whenever
/// this character banishes another character in a challenge, you may ready this character. If you
/// do, she can't quest for the rest of this turn." Rules 1.1.5, 6.1.5.1 and RULES-DECISIONS
/// section 4 (readying a ready character readies nothing, so "If you do" fails). Raya banishes an
/// exerted Abigail & Amelia - Gossiping Geese; before the ability resolves the test readies her
/// (standing for anything that readies her first). Accepted, she may still quest. Main compiles the
/// oldest text (id 338: "She can't quest ..." as its own sentence, `restriction_conditional:
/// false`): restricted. Exerted (the ordinary case), she is readied and can't quest.
#[test]
fn raya_headstrong_already_ready_is_not_restricted() {
    let db = db();
    let raya = card(&db, "Raya - Headstrong");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for already_ready in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        let r = g.test_spawn(0, raya, false, false).unwrap();
        let d = g.test_spawn(1, geese, true, false).unwrap();
        g.apply(Move::Challenge { attacker: r, defender: d });
        assert!(until_may(&mut g), "NOTE TO SELF, DON'T DIE waits for its \"may\"");
        assert!(!g.test_in_play(d) || g.test_card_at(d) != Some(geese), "setup: the Geese are banished");
        assert!(g.test_exerted(r), "setup: the challenge exerted Raya");
        if already_ready {
            g.test_ready(r);
        }
        accept(&mut g);
        assert!(!g.test_exerted(r));
        assert_eq!(
            g.legal().as_slice().contains(&Move::Quest(r)),
            already_ready,
            "{}",
            if already_ready { "already ready: nothing readied, no restriction" } else { "readied: she can't quest" }
        );
    }
}

/// Robin Hood - Unrivaled Archer, FEED THE POOR (current text, id 2098): "When you play this
/// character, if an opponent has more cards in their hand than you, you may draw a card." Rule
/// 6.1.4: "If an effect contains the word 'may,' the player whose ability generated the effect can
/// choose whether they want it to happen as the effect resolves." Declined: the hand and the deck
/// are unchanged; accepted: 1 card is drawn. Main compiles the oldest text (ids 157 and 664: "draw
/// a card"): no choice, drawn.
#[test]
fn robin_hood_unrivaled_archer_feed_the_poor_is_a_may() {
    let db = db();
    let robin = card(&db, "Robin Hood - Unrivaled Archer");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    for accepted in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[robin], &[filler, filler]], 0);
        g.test_ink(0, 6);
        let deck_before = g.deck_len(0);
        play(&mut g, robin);
        assert!(until_may(&mut g), "FEED THE POOR offers no \"may\" (6.1.4); hand {}", g.hand_len(0));
        assert_yes_no(&g, "FEED THE POOR");
        g.apply(if accepted { Move::Choose(1) } else { Move::Decline });
        settle(&mut g);
        assert_eq!(
            (g.hand_len(0), g.deck_len(0)),
            (accepted as u8, deck_before - accepted as u8),
            "{}",
            if accepted { "accepted: 1 card drawn" } else { "declined: nothing drawn" }
        );
    }
}

/// Bruno's Return (current text, id 1965): "Return a character card from your discard to your hand.
/// You may remove up to 2 damage from chosen character." Rule 6.1.4: declined, no character is
/// chosen. The only character to choose is an opposing Flynn Rider - High-Climbing Rogue (WE CAN
/// WORK THIS OUT: "Whenever an opponent chooses this character for an action or ability, they
/// choose and discard a card"): declining keeps Bruno's player from discarding. Accepted, Flynn is
/// chosen, 1 damage (all he has) is removed from him, and Bruno's player discards a card. Main
/// compiles the oldest text (id 717: "Then remove up to 2 damage from chosen character."): Flynn
/// must be chosen.
#[test]
fn brunos_return_removal_is_a_may() {
    let db = db();
    let bruno = card(&db, "Bruno's Return");
    let flynn = card(&db, "Flynn Rider - High-Climbing Rogue");
    let abuelita = card(&db, "Abuelita - Loving Grandmother");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[bruno, filler], &[]], 0);
    g.test_ink(0, 2);
    g.test_discard(0, abuelita);
    let f = g.test_spawn(1, flynn, false, false).unwrap();
    g.test_damage(f, 1);
    play(&mut g, bruno);
    let may = until_may(&mut g);
    assert!(may, "the removal offers no \"may\" (6.1.4): hand {:?}", names(&player(&g, 0)["hand"]));
    assert_eq!(
        names(&player(&g, 0)["hand"]),
        vec!["Abuelita - Loving Grandmother".to_string(), "Hen Wen's Visions".to_string()],
        "the character card returned first"
    );
    assert_yes_no(&g, "the removal");
    let mut declined = g.clone();
    declined.apply(Move::Decline);
    settle(&mut declined);
    assert!(declined.test_chosen_this_turn().is_empty(), "no character chosen: {:?}", declined.test_chosen_this_turn());
    assert_eq!(declined.hand_len(0), 2, "Flynn wasn't chosen: nothing discarded");
    assert_eq!(declined.test_damage_of(f), 1);

    // Accepted: yes, then Flynn (the only character), then 1 damage removed.
    drive(&mut g, &[Move::Choose(1), Move::Choose(f as u16), Move::Choose(1)]);
    assert_eq!(chosen_slots(&g), vec![f], "Flynn is chosen");
    assert_eq!(g.test_damage_of(f), 0, "his damage is removed");
    assert_eq!(g.hand_len(0), 1, "WE CAN WORK THIS OUT: Bruno's player discards a card");
}

/// Pluto - Rescue Dog, TO THE RESCUE (current text, id 1952): "When you play this character, you
/// may remove up to 3 damage from chosen character of yours." "Chosen character of yours" is a
/// choice (rule 6.1.3.1 Example A: "'Banish chosen character' is an effect with a choice
/// requirement (chosen character)"), so the character the damage is removed from is noted as
/// chosen (what Tod - Knows All the Tricks and Flynn Rider - High-Climbing Rogue listen to; the
/// program's `effect_chooses` flag, written from the text, A44). Declined (6.1.4): nothing chosen,
/// nothing removed. Main compiles the oldest text (id 711: "from one of your characters"), a
/// selection, not a choice (RULES-DECISIONS section 17): nothing noted.
#[test]
fn pluto_rescue_dog_chooses_the_character_it_heals() {
    let db = db();
    let pluto = card(&db, "Pluto - Rescue Dog");
    let other = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for accepted in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[pluto], &[]], 0);
        g.test_ink(0, 5);
        let hurt = g.test_spawn(0, other, false, false).unwrap();
        g.test_damage(hurt, 2);
        play(&mut g, pluto);
        assert!(until_may(&mut g), "TO THE RESCUE is a \"may\" (6.1.4)");
        assert_yes_no(&g, "TO THE RESCUE");
        if accepted {
            // Yes, then the damaged character (Pluto is the other one to choose), then 2.
            drive(&mut g, &[Move::Choose(1), Move::Choose(hurt as u16), Move::Choose(2)]);
        } else {
            g.apply(Move::Decline);
            settle(&mut g);
        }
        assert_eq!(g.test_damage_of(hurt), if accepted { 0 } else { 2 });
        assert_eq!(
            chosen_slots(&g),
            if accepted { vec![hurt] } else { vec![] },
            "{}",
            if accepted { "\"chosen character of yours\" is chosen" } else { "declined: nothing chosen" }
        );
    }
}

/// HeiHei - Persistent Presence, HE'S BACK! (current text, id 2521): "When this character is
/// banished in a challenge, return this card from your discard to your hand." Rule 6.1.11.1: "If
/// card text references a specific zone where 'that' card is put or located, only that zone is
/// checked." On the opponent's turn Duke Weaselton - Surly Crook (1 damage) challenges the exerted
/// HeiHei; both are banished. Duke's APPREHENDED ("you may play a character with cost 2 or less for
/// free"), the active player's, resolves first (accepted) and puts Aurora - Regal Princess into
/// HeiHei's old slot (slot 0, the lowest free one). HE'S BACK! then returns HeiHei from the discard
/// and Aurora stays in play. A guard (passes on main): main compiles the oldest text (id 259:
/// "return this card to your hand") to `zone_source_return`, and `lab_source_return` already
/// bounces only the source's own card (`live_src`, the slot-identity fixes), so Aurora stayed; the
/// current text compiles to a `zone_transform` from the discard (which finds "this card" there by
/// its discard serial, D04), which must do the same.
#[test]
fn heihei_persistent_presence_returns_only_from_the_discard() {
    let db = db();
    let heihei = card(&db, "HeiHei - Persistent Presence");
    let duke = card(&db, "Duke Weaselton - Surly Crook");
    let aurora = card(&db, "Aurora - Regal Princess");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[aurora]], 1);
    let h = g.test_spawn(0, heihei, true, false).unwrap();
    let d = g.test_spawn(1, duke, false, false).unwrap();
    g.test_damage(d, 1);
    g.apply(Move::Challenge { attacker: d, defender: h });
    assert!(!g.test_in_play(h) && !g.test_in_play(d), "setup: both are banished in the challenge");
    // APPREHENDED's "may" (the active player's, first) is accepted; it plays Aurora, the only card
    // in her player's hand.
    assert!(until_may(&mut g) && g.to_move() == 1, "setup: APPREHENDED offers its \"may\" first");
    accept(&mut g);
    let (p0, p1) = (player(&g, 0), player(&g, 1));
    let state = format!(
        "HeiHei's player: hand {} discard {}; Duke's player: board {} hand {}",
        p0["hand"], p0["discard"], p1["board"], p1["hand"]
    );
    assert_eq!(
        names(&player(&g, 0)["hand"]),
        vec!["HeiHei - Persistent Presence".to_string()],
        "HeiHei returned from the discard (6.1.11.1): {state}"
    );
    assert_eq!(g.test_discard_len(0), 0);
    assert!(board_has(&g, 1, "Aurora"), "Aurora, played into HeiHei's old slot, stays in play: {state}");
    assert_eq!(g.test_card_at(h), Some(aurora), "Aurora is in HeiHei's old slot");
    assert!(names(&player(&g, 1)["hand"]).is_empty(), "Aurora wasn't returned: {state}");

    // Attacking: banished in the challenge, back to the hand from the discard.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let h = g.test_spawn(0, heihei, false, false).unwrap();
    let x = g.test_spawn(1, geese, true, false).unwrap();
    g.apply(Move::Challenge { attacker: h, defender: x });
    accept(&mut g);
    assert_eq!(names(&player(&g, 0)["hand"]), vec!["HeiHei - Persistent Presence".to_string()]);
    assert_eq!(g.test_discard_len(0), 0);
}

/// Tuk Tuk - Lively Partner, ON A ROLL (current text, id 2065): "When you play this character, you
/// may move him and one of your other characters to the same location for free. If you do, the
/// other character gets +2 ¤ this turn." Rules 6.1.5.1 and 4.7.2 ("If a player chooses to move a
/// character to a location and that character is already at that location, the move doesn't
/// happen"). Big Nose - Lovesick Poet (1 ¤) is already at Zootopia - Tundratown: his move doesn't
/// happen, so no +2 ¤. Main compiles the oldest text (id 818: "The other character gets +2 ¤ this
/// turn." as its own sentence, `other_requires_complete: false`): +2 ¤. When both move, +2 ¤.
#[test]
fn tuk_tuk_lively_partner_bonus_only_if_both_moved() {
    let db = db();
    let tuk = card(&db, "Tuk Tuk - Lively Partner");
    let place = card(&db, "Zootopia - Tundratown");
    let poet = card(&db, "Big Nose - Lovesick Poet");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for already_there in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tuk], &[]], 0);
        g.test_ink(0, 5);
        let z = g.test_spawn(0, place, false, false).unwrap();
        let o = g.test_spawn(0, poet, false, false).unwrap();
        if already_there {
            g.apply(Move::Relocate { character: o, location: z });
            settle(&mut g);
            assert_eq!(g.test_at(o), z, "setup: Big Nose is at Zootopia");
        }
        play(&mut g, tuk);
        // The only other character and the only location: every choice is the "may" (accepted),
        // Big Nose and Zootopia.
        accept(&mut g);
        let t = (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(tuk)).expect("Tuk Tuk in play");
        assert_eq!((g.test_at(t), g.test_at(o)), (z, z), "both at Zootopia");
        assert_eq!(
            g.test_strength(o),
            if already_there { 1 } else { 3 },
            "{}",
            if already_there { "his move didn't happen: no +2 ¤" } else { "both moved: +2 ¤" }
        );
    }
}

/// Winnie the Pooh - Hunny Wizard: its current printings (ids 1977 and 2145; the official gallery
/// record for culture_invariant_id 1977 lists subtypes Dreamborn, Hero, Sorcerer, Hunny) carry the
/// Hunny classification that its first printing (id 275) lacks. Rule 1.1.5 makes the current
/// information official, so Winnie is a Hunny character: Roo - Hunny Rogue's ELUSIVE EXPERTISE
/// ("While you have another Hunny character in play, this character gains Evasive") applies with
/// Winnie in play, and not with a character that isn't a Hunny. data/cards.json carried the oldest
/// printing's subtypes: Roo had no Evasive.
#[test]
fn winnie_the_pooh_hunny_wizard_is_a_hunny_character() {
    let db = db();
    let roo = card(&db, "Roo - Hunny Rogue");
    let winnie = card(&db, "Winnie the Pooh - Hunny Wizard");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for with_winnie in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        let r = g.test_spawn(0, roo, false, false).unwrap();
        let w = g.test_spawn(0, if with_winnie { winnie } else { geese }, false, false).unwrap();
        assert_eq!(g.test_has_class(w, "Hunny"), with_winnie, "Winnie is a Hunny character; the Geese aren't");
        assert_eq!(
            g.test_evasive(r),
            with_winnie,
            "{}",
            if with_winnie { "Winnie is another Hunny character: Evasive" } else { "no other Hunny character" }
        );
    }
}

/// Judy Hopps - Optimistic Officer, DON'T CALL ME CUTE (current text, id 2093): "When you play this
/// character, you may banish chosen item. If you do, its player draws a card." Rule 6.1.5.1 Example
/// C quotes this printing: "If the player chooses not to banish a chosen item, they don't draw a
/// card." Declined: nobody draws; accepted on an opposing Lantern: it is banished and its player
/// draws. The current text compiles to a new program shape (`optional [banish, effect_block
/// {linked_player draw, requires_previous}]`), which must do both.
#[test]
fn judy_hopps_optimistic_officer_draws_only_if_she_banished() {
    let db = db();
    let judy = card(&db, "Judy Hopps - Optimistic Officer");
    let lantern = card(&db, "Lantern");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for accepted in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[judy], &[]], 0);
        g.test_ink(0, 5);
        g.test_spawn(1, lantern, false, false).unwrap();
        play(&mut g, judy);
        if accepted {
            accept(&mut g);
        } else {
            assert!(until_may(&mut g), "DON'T CALL ME CUTE offers its \"may\"");
            g.apply(Move::Decline);
            settle(&mut g);
        }
        assert_eq!(
            (g.hand_len(0), g.hand_len(1)),
            (0, accepted as u8),
            "the item's player draws only if it was banished (accepted: {accepted})"
        );
        assert_eq!(g.test_discard_len(1), accepted as u8, "the Lantern is banished only if accepted");
    }
}

/// Casa Madrigal - Casita, OUR HOME (current text, id 2004): "At the start of your turn, if you
/// have a character here, gain 1 lore." The current printing only adds a comma to id 758's text;
/// its program gains `"during": null` in the listener. A guard (passes on main): the same
/// behaviour, 1 lore with a character there, 0 without, and nothing at the start of the opponent's
/// turn.
#[test]
fn casa_madrigal_casita_gains_lore_at_the_start_of_turn_with_a_character_here() {
    let db = db();
    let casa = card(&db, "Casa Madrigal - Casita");
    let poet = card(&db, "Big Nose - Lovesick Poet");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for here in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, 2);
        let l = g.test_spawn(0, casa, false, false).unwrap();
        let c = g.test_spawn(0, poet, false, false).unwrap();
        if here {
            g.apply(Move::Relocate { character: c, location: l });
            settle(&mut g);
        }
        g.apply(Move::EndTurn);
        settle(&mut g);
        assert_eq!(player(&g, 0)["lore"].as_i64(), Some(0), "not at the start of the opponent's turn");
        g.apply(Move::EndTurn);
        settle(&mut g);
        assert_eq!(player(&g, 0)["lore"].as_i64(), Some(here as i64), "1 lore only with a character here");
    }
}
