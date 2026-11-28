//! Unit slot_reuse_history_and_floats (issues D05, its history and floating-ability parts, and
//! D07's float table). A card that leaves play becomes a new card (rule 7.1.6), so a card later put
//! into the same place in play is another card (6.1.6): it has none of the old card's history this
//! turn, and a floating triggered ability about the old card ("they", 6.2.7.1) isn't about it. The
//! rules set no limit on floating triggered abilities. Rules references are to
//! references/rules-2026-10.txt; card texts are the current ones in data/allCards.json (1.1.5).

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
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

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn names(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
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

/// Shift `card` from the hand onto the character in `onto`.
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

fn activate(g: &mut Game, slot: u8) {
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot))
        .expect("the ability can be activated");
    g.apply(m);
}

fn legal(g: &Game, m: Move) -> bool {
    g.legal().as_slice().contains(&m)
}

fn hand_len(g: &Game, p: usize) -> usize {
    names(&player(g, p)["hand"]).len()
}

fn ink_len(g: &Game, p: usize) -> i64 {
    player(g, p)["ink"].as_i64().unwrap()
}

fn discard(g: &Game, p: usize) -> Vec<String> {
    names(&player(g, p)["discard"])
}

/// Judy Hopps - Always Vigilant, GOT YOU NOW: "When you play this character, if you played another
/// character this turn, you may banish chosen character with 5 ¤ or more." Olaf - Friendly
/// Snowman, played this turn and banished, is another character played this turn (6.1.6), and
/// Judy played into the place he left is a new card with only her own history (7.1.6). The rows
/// of the history were matched to Judy by slot, so Olaf's play was taken for hers and GOT YOU NOW
/// did nothing. Her own play still isn't "another character".
#[test]
fn d05_judy_always_vigilant_counts_a_character_that_left_her_slot() {
    let db = db();
    let judy = card(&db, "Judy Hopps - Always Vigilant");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let willie = card(&db, "Willie the Giant - Ghost of Christmas Present");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[olaf, judy], &[]], 0);
    g.test_ink(0, 5);
    let big = g.test_spawn(1, willie, false, false).unwrap();
    play(&mut g, olaf);
    settle(&mut g);
    let s = slot_of(&g, olaf);
    g.test_banish(s);
    settle(&mut g);
    play(&mut g, judy);
    drive(&mut g, &[Move::Choose(big as u16)]);
    assert_eq!(slot_of(&g, judy), s, "Judy is in the place Olaf left");
    assert!(!g.test_in_play(big), "GOT YOU NOW banished Willie the Giant (7 ¤)");

    // Judy alone: her own play is no other character's, so GOT YOU NOW does nothing.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[judy], &[]], 0);
    g.test_ink(0, 4);
    let big = g.test_spawn(1, willie, false, false).unwrap();
    play(&mut g, judy);
    settle(&mut g);
    assert!(g.test_in_play(big), "no other character was played this turn");
}

/// Judy Hopps - Day Camp Instructor, LEND A PAW: "When you play this character, if you played
/// another character this turn, you may put the top card of your deck into your inkwell facedown
/// and exerted." The same: Olaf, played and banished this turn, is another character (6.1.6, 7.1.6).
#[test]
fn d05_judy_day_camp_instructor_counts_a_character_that_left_her_slot() {
    let db = db();
    let judy = card(&db, "Judy Hopps - Day Camp Instructor");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[olaf, judy], &[]], 0);
    g.test_ink(0, 3);
    play(&mut g, olaf);
    settle(&mut g);
    let s = slot_of(&g, olaf);
    g.test_banish(s);
    settle(&mut g);
    play(&mut g, judy);
    settle(&mut g);
    assert_eq!(slot_of(&g, judy), s, "Judy is in the place Olaf left");
    assert_eq!(ink_len(&g, 0), 4, "LEND A PAW put the top card of the deck into the inkwell");
}

/// Judy Hopps - Always Vigilant shifted onto Judy Hopps - Day Camp Instructor, played this turn.
/// Shift puts the card "on top of another character you have in play" (8.10.1): the Day Camp
/// Instructor is another card than the one GOT YOU NOW comes from (6.1.6), and it was played this
/// turn. The two cards share one place in play, so leaving out "this character's" rows by place
/// (and entry into play) left out the Day Camp Instructor's play too.
#[test]
fn d05_judy_always_vigilant_shifted_counts_the_character_under_her() {
    let db = db();
    let vigilant = card(&db, "Judy Hopps - Always Vigilant");
    let camp = card(&db, "Judy Hopps - Day Camp Instructor");
    let willie = card(&db, "Willie the Giant - Ghost of Christmas Present");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[camp, vigilant], &[]], 0);
    g.test_ink(0, 4);
    let big = g.test_spawn(1, willie, false, false).unwrap();
    play(&mut g, camp);
    settle(&mut g);
    let s = slot_of(&g, camp);
    shift_onto(&mut g, vigilant, s);
    drive(&mut g, &[Move::Choose(big as u16)]);
    assert_eq!(slot_of(&g, vigilant), s);
    assert!(!g.test_in_play(big), "GOT YOU NOW banished Willie the Giant (7 ¤)");
}

/// Willie the Giant - Ghost of Christmas Present, THE FOOD OF GENEROSITY: "This character can't
/// quest or challenge unless you put a card under him this turn." A card put under Lady Tremaine -
/// Sinister Socialite (Boost) before she was banished wasn't put under him: Willie, in the place she
/// left, is a new card (7.1.6) and can't quest or challenge. Boosting Willie himself lifts it.
#[test]
fn d05_willie_the_giant_does_not_inherit_a_card_put_under_the_slots_last_card() {
    let db = db();
    let willie = card(&db, "Willie the Giant - Ghost of Christmas Present");
    let lady = card(&db, "Lady Tremaine - Sinister Socialite");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let l = g.test_spawn(0, lady, false, false).unwrap();
    let foe = g.test_spawn(1, pedro, true, false).unwrap();
    g.apply(Move::Boost(l));
    settle(&mut g);
    g.test_banish(l);
    settle(&mut g);
    let w = g.test_spawn(0, willie, false, false).unwrap();
    assert_eq!(w, l, "Willie is in the place Lady Tremaine left");
    assert!(!legal(&g, Move::Quest(w)), "no card was put under Willie this turn: he can't quest");
    assert!(!legal(&g, Move::Challenge { attacker: w, defender: foe }), "nor challenge");

    // Boost 3 puts a card under Willie himself: now he can.
    g.apply(Move::Boost(w));
    settle(&mut g);
    assert!(legal(&g, Move::Quest(w)), "a card was put under him this turn");
    assert!(legal(&g, Move::Challenge { attacker: w, defender: foe }));
}

/// Lady Tremaine - Sinister Socialite, EXPEDIENT SCHEMES: "Whenever this character quests, if
/// you've put a card under her this turn, you may play an action with cost 5 or less from your
/// discard for free, then put that action card on the bottom of your deck instead of into your
/// discard." A card put under Willie the Giant (Boost) before he left her place wasn't put under
/// her (7.1.6): the ability does nothing. Boosting Lady Tremaine herself still counts.
#[test]
fn d05_lady_tremaine_does_not_inherit_a_card_put_under_the_slots_last_card() {
    let db = db();
    let lady = card(&db, "Lady Tremaine - Sinister Socialite");
    let willie = card(&db, "Willie the Giant - Ghost of Christmas Present");
    // "You and another chosen player each draw 2 cards." (cost 3)
    let song = card(&db, "If I Didn't Have You");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 3);
    g.test_discard(0, song);
    let w = g.test_spawn(0, willie, false, false).unwrap();
    g.apply(Move::Boost(w));
    settle(&mut g);
    g.test_banish(w);
    settle(&mut g);
    let l = g.test_spawn(0, lady, false, false).unwrap();
    assert_eq!(l, w, "Lady Tremaine is in the place Willie the Giant left");
    let hand = hand_len(&g, 0);
    g.apply(Move::Quest(l));
    settle(&mut g);
    assert!(discard(&g, 0).contains(&"If I Didn't Have You".to_string()), "no action was played from the discard");
    assert_eq!(hand_len(&g, 0), hand, "nothing drawn");

    // Lady Tremaine boosted herself: EXPEDIENT SCHEMES plays the song, which goes to the bottom of
    // the deck, and its player draws 2.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 2);
    g.test_discard(0, song);
    let l = g.test_spawn(0, lady, false, false).unwrap();
    g.apply(Move::Boost(l));
    settle(&mut g);
    let hand = hand_len(&g, 0);
    g.apply(Move::Quest(l));
    settle(&mut g);
    assert!(!discard(&g, 0).contains(&"If I Didn't Have You".to_string()), "the action was played from the discard");
    assert_eq!(names(&player(&g, 0)["deck"]).last().map(String::as_str), Some("If I Didn't Have You"), "then put on the bottom");
    assert_eq!(hand_len(&g, 0), hand + 2, "the song resolved: its player drew 2");
}

/// Medallion Weights, DISCIPLINE AND STRENGTH: "⟳, 2 ⬡ — Chosen character gets +2 ¤ this turn.
/// Whenever they challenge another character this turn, you may draw a card." The floating
/// triggered ability (6.2.7.1) is about the chosen character. Once Pedro Madrigal - Family
/// Patriarch is banished he is a new card (7.1.6), and Audrey Ramirez - Gutsy Mechanic (Rush),
/// played into the place he left, isn't "they": her challenge draws nothing. The float was kept by
/// slot, so she drew. Pedro challenging while still in play draws.
#[test]
fn d05_medallion_weights_float_does_not_pass_to_a_new_card_in_the_slot() {
    let db = db();
    let weights = card(&db, "Medallion Weights");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let audrey = card(&db, "Audrey Ramirez - Gutsy Mechanic");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[audrey], &[]], 0);
    g.test_ink(0, 3);
    let mw = g.test_spawn(0, weights, false, false).unwrap();
    let p = g.test_spawn(0, pedro, false, false).unwrap();
    let foe = g.test_spawn(1, pedro, true, false).unwrap();
    activate(&mut g, mw);
    drive(&mut g, &[Move::Choose(p as u16)]);
    g.test_banish(p);
    settle(&mut g);
    play(&mut g, audrey);
    settle(&mut g);
    let a = slot_of(&g, audrey);
    assert_eq!(a, p, "Audrey is in the place Pedro left");
    let hand = hand_len(&g, 0);
    g.apply(Move::Challenge { attacker: a, defender: foe });
    settle(&mut g);
    assert_eq!(hand_len(&g, 0), hand, "Audrey isn't the chosen character: no card drawn");

    // Pedro, still in play, challenges: "you may draw a card".
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 2);
    let mw = g.test_spawn(0, weights, false, false).unwrap();
    let p = g.test_spawn(0, pedro, false, false).unwrap();
    let foe = g.test_spawn(1, pedro, true, false).unwrap();
    activate(&mut g, mw);
    drive(&mut g, &[Move::Choose(p as u16)]);
    let hand = hand_len(&g, 0);
    g.apply(Move::Challenge { attacker: p, defender: foe });
    settle(&mut g);
    assert_eq!(hand_len(&g, 0), hand + 1, "the chosen character challenged: one card drawn");
}

/// Next Stop, Olympus: "Ready chosen character. They can't quest for the rest of this turn. The
/// next time they challenge a character this turn, gain 1 lore." Pedro Madrigal - Family Patriarch
/// is chosen and then banished; Audrey Ramirez - Gutsy Mechanic (Rush) in the place he left is a
/// new card (7.1.6), not "they" (6.2.7.1): her challenge gains no lore.
#[test]
fn d05_next_stop_olympus_float_does_not_pass_to_a_new_card_in_the_slot() {
    let db = db();
    let next_stop = card(&db, "Next Stop, Olympus");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let audrey = card(&db, "Audrey Ramirez - Gutsy Mechanic");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[next_stop, audrey], &[]], 0);
    g.test_ink(0, 3);
    let p = g.test_spawn(0, pedro, true, false).unwrap();
    let foe = g.test_spawn(1, pedro, true, false).unwrap();
    play(&mut g, next_stop);
    drive(&mut g, &[Move::Choose(p as u16)]);
    assert!(!g.test_exerted(p), "Pedro was readied");
    g.test_banish(p);
    settle(&mut g);
    play(&mut g, audrey);
    settle(&mut g);
    let a = slot_of(&g, audrey);
    assert_eq!(a, p, "Audrey is in the place Pedro left");
    let lore = g.lore(0);
    g.apply(Move::Challenge { attacker: a, defender: foe });
    settle(&mut g);
    assert_eq!(g.lore(0), lore, "Audrey isn't the chosen character: no lore");
}

/// Nine floating triggered abilities in one turn: nine Medallion Weights, each activated on Pedro
/// Madrigal - Family Patriarch. Each is its own floating triggered ability (6.2.7.1), and the rules
/// set no limit on how many exist, so his challenge triggers all nine: nine "may draw a card". The
/// float table held 8 and silently dropped the ninth (D07).
#[test]
fn d07_a_ninth_floating_ability_is_kept() {
    let db = db();
    let weights = card(&db, "Medallion Weights");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 18);
    let items: Vec<u8> = (0..9).map(|_| g.test_spawn(0, weights, false, false).unwrap()).collect();
    let p = g.test_spawn(0, pedro, false, false).unwrap();
    let foe = g.test_spawn(1, pedro, true, false).unwrap();
    for &mw in &items {
        activate(&mut g, mw);
        drive(&mut g, &[Move::Choose(p as u16)]);
    }
    assert_eq!(g.test_strength(p), 3 + 9 * 2, "nine times +2 ¤");
    let hand = hand_len(&g, 0);
    g.apply(Move::Challenge { attacker: p, defender: foe });
    settle(&mut g);
    assert_eq!(hand_len(&g, 0), hand + 9, "all nine floating abilities triggered");
}

