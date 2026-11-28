//! Checks the round-1 reviewers wrote while reviewing the lockstep fixes (planner/lockstep.py,
//! engine-rs/PARITY.md), in private engine copies that were never part of the suite. Each states
//! what the Python engine does; rules references are to references/rules-2026-10.txt.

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

/// Resolve pending choices: each scripted move when it is offered, in order; otherwise the first
/// legal move. Every scripted move must have been used.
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

/// Settle taking the first legal move; the player to move at each pending choice.
fn settle_log(g: &mut Game) -> Vec<u8> {
    let mut who = Vec::new();
    for _ in 0..200 {
        if g.is_settled() {
            return who;
        }
        who.push(g.to_move());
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

fn board_has(g: &Game, p: usize, prefix: &str) -> bool {
    names(&player(g, p)["board"]).iter().any(|b| b.starts_with(prefix))
}

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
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

/// Every play move offered for `card` from the hand of the player to move.
fn plays_of(g: &Game, card: u16) -> Vec<Move> {
    let me = g.to_move();
    g.legal()
        .as_slice()
        .iter()
        .copied()
        .filter(|m| matches!(m, Move::Play { hand, .. } if g.hand_card(me, *hand) == card))
        .collect()
}

fn activate(g: &mut Game, slot: u8) {
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot))
        .expect("the ability can be used");
    g.apply(m);
}

/// The defenders `attacker` may challenge.
fn challenges(g: &Game, attacker: u8) -> Vec<u8> {
    g.legal()
        .as_slice()
        .iter()
        .filter_map(|m| match m {
            Move::Challenge { attacker: a, defender } if *a == attacker => Some(*defender),
            _ => None,
        })
        .collect()
}

// ---- Payment modifiers with a filter (Python `payment_modifiers` keeps the filter, `any_of`
// included, and `shift_only`). ----

/// Aurora - Holding Court: "Whenever this character quests, you pay 1 ⬡ less for the next Princess
/// or Queen character you play this turn." Daisy Duck - Isabel is neither: she pays her full 3.
#[test]
fn aurora_holding_court_discount_skips_a_non_princess() {
    let db = db();
    let aurora = card(&db, "Aurora - Holding Court");
    let daisy = card(&db, "Daisy Duck - Isabel");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[daisy], &[]], 0);
    g.test_ink(0, 6);
    let a = g.test_spawn(0, aurora, false, false).unwrap();
    g.apply(Move::Quest(a));
    settle(&mut g);
    let before = g.ink_ready(0);
    play(&mut g, daisy);
    settle(&mut g);
    assert_eq!(before - g.ink_ready(0), 3, "a character that is not a Princess or Queen pays its full 3");
}

/// Aurora - Holding Court's discount reaches a Princess: Ariel - On Human Legs costs 4 less 1.
#[test]
fn aurora_holding_court_discount_reaches_a_princess() {
    let db = db();
    let aurora = card(&db, "Aurora - Holding Court");
    let ariel = card(&db, "Ariel - On Human Legs");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[ariel], &[]], 0);
    g.test_ink(0, 6);
    let a = g.test_spawn(0, aurora, false, false).unwrap();
    g.apply(Move::Quest(a));
    settle(&mut g);
    let before = g.ink_ready(0);
    play(&mut g, ariel);
    settle(&mut g);
    assert_eq!(before - g.ink_ready(0), 3, "Ariel (a Princess) costs 4 less 1");
}

/// Buzz's Arm: "⟳ — You pay 1 ⬡ less for the next action or item you play this turn." A character
/// (Daisy Duck - Isabel) pays its full 3.
#[test]
fn buzzs_arm_discount_skips_a_character() {
    let db = db();
    let arm = card(&db, "Buzz's Arm");
    let daisy = card(&db, "Daisy Duck - Isabel");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[daisy], &[]], 0);
    g.test_ink(0, 6);
    let b = g.test_spawn(0, arm, false, false).unwrap();
    activate(&mut g, b);
    settle(&mut g);
    let before = g.ink_ready(0);
    play(&mut g, daisy);
    settle(&mut g);
    assert_eq!(before - g.ink_ready(0), 3, "a character pays its full 3");
}

/// Buzz's Arm's discount reaches an item: Dinner Bell costs 4 less 1.
#[test]
fn buzzs_arm_discount_reaches_an_item() {
    let db = db();
    let arm = card(&db, "Buzz's Arm");
    let bell = card(&db, "Dinner Bell");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[bell], &[]], 0);
    g.test_ink(0, 6);
    let b = g.test_spawn(0, arm, false, false).unwrap();
    activate(&mut g, b);
    settle(&mut g);
    let before = g.ink_ready(0);
    play(&mut g, bell);
    settle(&mut g);
    assert_eq!(before - g.ink_ready(0), 3, "Dinner Bell costs 4 less 1");
}

/// Mrs. Incredible - Created by the Vine: "Whenever one of your Floodborn characters quests, you pay
/// 1 ⬡ less for the next character you shift this turn." The `shift_only` discount still reaches a
/// Shift: Donald Duck - Perfect Gentleman's Shift 3 costs 2. (lockstep_fixes.rs
/// `shift_discount_waits_for_a_shift` checks that other plays don't get it.)
#[test]
fn mrs_incredible_discount_reaches_a_shift() {
    let db = db();
    let mrs = card(&db, "Mrs. Incredible - Created by the Vine");
    let li = card(&db, "Li Shang - Valiant Leader");
    let fowl = card(&db, "Donald Duck - Boisterous Fowl");
    let gent = card(&db, "Donald Duck - Perfect Gentleman");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[gent], &[]], 0);
    g.test_ink(0, 6);
    g.test_spawn(0, mrs, false, false).unwrap();
    let l = g.test_spawn(0, li, false, false).unwrap();
    let f = g.test_spawn(0, fowl, false, false).unwrap();
    g.apply(Move::Quest(l));
    settle(&mut g);
    let before = g.ink_ready(0);
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { how: How::Shift { onto, .. }, .. } if *onto == f))
        .expect("the Shift onto Donald Duck is offered");
    g.apply(m);
    settle(&mut g);
    assert_eq!(before - g.ink_ready(0), 2, "Shift 3 less 1");
}

/// Belle - Exceptional Writer: "During your turn, whenever this character exerts, you pay 2 ⬡ less
/// for the next action you play this turn." Singing is an alternate cost (1.5.5.1) and the
/// modifier applies to the next action played even for an alternate cost (4.3.6), so a sung song
/// uses it up (engine.py `step` consumes `payment_modifiers` for 'sing' too): Card Advantage,
/// played after Mushu - Braggin' Dragon sings Marching Off to Battle, pays its full 2. The song
/// used to leave the discount for the next action.
#[test]
fn a_sung_song_uses_up_the_next_action_discount() {
    let db = db();
    let belle = card(&db, "Belle - Exceptional Writer");
    let mushu = card(&db, "Mushu - Braggin' Dragon");
    let song = card(&db, "Marching Off to Battle");
    let advantage = card(&db, "Card Advantage");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song, advantage], &[]], 0);
    g.test_ink(0, 6);
    let b = g.test_spawn(0, belle, false, false).unwrap();
    let m = g.test_spawn(0, mushu, false, false).unwrap();
    g.apply(Move::Quest(b));
    settle(&mut g);
    let sing = plays_of(&g, song)
        .into_iter()
        .find(|mv| matches!(mv, Move::Play { how: How::Sing { a, .. }, .. } if *a == m))
        .expect("Mushu can sing the song");
    g.apply(sing);
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 6, "singing pays no ink");
    play(&mut g, advantage);
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 4, "the sung song used up the discount: Card Advantage pays its full 2");
}

// ---- Stats read by linked draws (Python linked_rules.py `linked_draw`: `self.stat(target, ...)`). ----

/// Performance Review: "⟳ chosen ready character of yours to draw cards equal to that character's
/// ◊." Daisy Duck - Isabel has 3 lore: three cards.
#[test]
fn performance_review_draws_the_chosen_characters_lore() {
    let db = db();
    let review = card(&db, "Performance Review");
    let daisy = card(&db, "Daisy Duck - Isabel");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[review], &[]], 0);
    g.test_ink(0, 4);
    let d = g.test_spawn(0, daisy, false, false).unwrap();
    play(&mut g, review);
    drive(&mut g, &[Move::Choose(d as u16)]);
    assert!(g.test_exerted(d), "Daisy is exerted");
    assert_eq!(g.hand_len(0), 3, "draws cards equal to Daisy's lore");
}

// ---- `play_unless` (Clawhauser - Safety Officer: "You can't play this character unless you played
// another character this turn."; lockstep_fixes.rs `clawhauser_needs_another_character_played_this_turn`
// covers a character already in play, an action, and a character played normally). ----

/// A character played with Shift was played this turn (rule 8.10, an alternate cost of playing it).
#[test]
fn clawhauser_counts_a_shifted_character() {
    let db = db();
    let claw = card(&db, "Clawhauser - Safety Officer");
    let gent = card(&db, "Donald Duck - Perfect Gentleman");
    let fowl = card(&db, "Donald Duck - Boisterous Fowl");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[claw, gent], &[]], 0);
    g.test_ink(0, 8);
    g.test_spawn(0, fowl, false, false).unwrap();
    assert_eq!(plays_of(&g, claw).len(), 0, "nothing played yet");
    let shift = plays_of(&g, gent)
        .into_iter()
        .find(|m| matches!(m, Move::Play { how: How::Shift { .. }, .. }))
        .expect("the Shift is offered");
    g.apply(shift);
    settle(&mut g);
    assert_eq!(plays_of(&g, claw).len(), 2, "a shifted character was played this turn: ready or exerted (Bodyguard)");
}

/// A character played on an earlier turn doesn't count on the next one.
#[test]
fn clawhauser_ignores_a_character_played_on_an_earlier_turn() {
    let db = db();
    let claw = card(&db, "Clawhauser - Safety Officer");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[claw, pedro], &[]], 0);
    g.test_ink(0, 8);
    play(&mut g, pedro);
    settle(&mut g);
    assert_eq!(plays_of(&g, claw).len(), 2, "same turn");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 1);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 0);
    assert_eq!(plays_of(&g, claw).len(), 0, "Pedro was played on an earlier turn");
}

/// A character the opponent played on their turn doesn't count on ours ("you played").
#[test]
fn clawhauser_ignores_the_opponents_plays() {
    let db = db();
    let claw = card(&db, "Clawhauser - Safety Officer");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[claw], &[pedro]], 1);
    g.test_ink(0, 8);
    g.test_ink(1, 8);
    assert_eq!(g.to_move(), 1);
    play(&mut g, pedro);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 0);
    assert_eq!(plays_of(&g, claw).len(), 0);
}

/// Mickey Mouse - Trumpeter: "⟳, 2 ⬡ — Play a character for free." Playing for free is still
/// playing, so Clawhauser can't be chosen until another character was played; Pedro is.
#[test]
fn trumpeter_cannot_play_clawhauser_without_another_character() {
    let db = db();
    let claw = card(&db, "Clawhauser - Safety Officer");
    let trumpeter = card(&db, "Mickey Mouse - Trumpeter");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[claw, pedro], &[]], 0);
    g.test_ink(0, 2);
    let slot = g.test_spawn(0, trumpeter, false, false).unwrap();
    activate(&mut g, slot);
    settle(&mut g);
    assert!(!board_has(&g, 0, "Clawhauser"), "Clawhauser can't be played for free first");
    assert!(board_has(&g, 0, "Pedro Madrigal"), "Pedro was played instead");
}

// ---- Grants while the source is in play (The Magic Feather, Containment Unit; Python
// `source_bound_apply` lasts `while_source`). ----

/// Containment Unit leaves play and another card is put into its old slot: the hold doesn't come
/// back with the slot.
#[test]
fn containment_unit_hold_does_not_come_back_on_a_reused_slot() {
    let db = db();
    let unit = card(&db, "Containment Unit");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let cheap = card(&db, "Meeko - Skittish Scrounger");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[unit, cheap], &[]], 0);
    g.test_ink(0, 5);
    let t = g.test_spawn(1, pedro, false, false).unwrap();
    play(&mut g, unit);
    drive(&mut g, &[Move::Choose(t as u16)]);
    let unit_slot = slot_of(&g, unit);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(!g.legal().as_slice().contains(&Move::Quest(t)), "held");
    g.apply(Move::EndTurn);
    // POWER SUPPLY: banish the item (the last choice).
    let banish = *g.legal().as_slice().last().unwrap();
    g.apply(banish);
    settle(&mut g);
    assert!(!board_has(&g, 0, "Containment Unit"));
    play(&mut g, cheap);
    settle(&mut g);
    assert_eq!(slot_of(&g, cheap), unit_slot, "Meeko took the item's slot");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(g.legal().as_slice().contains(&Move::Quest(t)), "free after the item left, slot reused");
}

/// The Magic Feather: "While this item is in play, that character gains Evasive." On the
/// opponent's turn the exerted character can't be challenged by a character without Evasive;
/// returned to the hand (GROUNDED), the item takes Evasive with it.
#[test]
fn the_magic_feather_keeps_its_character_from_being_challenged() {
    let db = db();
    let feather = card(&db, "The Magic Feather");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[feather], &[]], 0);
    g.test_ink(0, 7);
    let mine = g.test_spawn(0, pedro, false, false).unwrap();
    let theirs = g.test_spawn(1, pedro, false, false).unwrap();
    play(&mut g, feather);
    drive(&mut g, &[Move::Choose(mine as u16)]);
    assert!(g.test_evasive(mine));
    g.apply(Move::Quest(mine));
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(g.test_evasive(mine), "still Evasive on the opponent's turn");
    assert!(
        !g.legal().as_slice().contains(&Move::Challenge { attacker: theirs, defender: mine }),
        "only characters with Evasive can challenge him"
    );
    g.apply(Move::EndTurn);
    settle(&mut g);
    let f = slot_of(&g, feather);
    activate(&mut g, f);
    settle(&mut g);
    assert!(!board_has(&g, 0, "The Magic Feather"));
    assert!(!g.test_evasive(mine), "Evasive gone once the item left");
}

// ---- `refill_hand` (Python control_rules.py: counts frozen at the start, then draw up to or
// choose and discard down to). ----

/// Search for Clues: "The player or players with the most cards in their hands choose and discard
/// 2 cards." Tied at 4: both discard 2, the active player first.
#[test]
fn search_for_clues_tie_both_discard_active_player_first() {
    let db = db();
    let clues = card(&db, "Search for Clues");
    let f = card(&db, "Hen Wen's Visions");
    let deck = deck_of(f);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[clues, f, f, f, f], &[f, f, f, f]], 0);
    g.test_ink(0, 4);
    play(&mut g, clues);
    let who = settle_log(&mut g);
    assert_eq!((g.hand_len(0), g.hand_len(1)), (2, 2));
    assert_eq!(who, vec![0, 0, 1, 1], "the active player chooses first");
}

/// Search for Clues with the opponent holding the most cards: only they discard.
#[test]
fn search_for_clues_only_the_bigger_hand_discards() {
    let db = db();
    let clues = card(&db, "Search for Clues");
    let f = card(&db, "Hen Wen's Visions");
    let deck = deck_of(f);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[clues, f, f], &[f, f, f, f, f]], 0);
    g.test_ink(0, 4);
    play(&mut g, clues);
    let who = settle_log(&mut g);
    assert_eq!((g.hand_len(0), g.hand_len(1)), (2, 3));
    assert_eq!(who, vec![1, 1], "only the opponent chooses");
}

/// Search for Clues with both hands empty: nothing to choose.
#[test]
fn search_for_clues_with_both_hands_empty_does_nothing() {
    let db = db();
    let clues = card(&db, "Search for Clues");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[clues], &[]], 0);
    g.test_ink(0, 4);
    play(&mut g, clues);
    let who = settle_log(&mut g);
    assert!(who.is_empty(), "{who:?}");
    assert_eq!((g.hand_len(0), g.hand_len(1)), (0, 0));
}

/// Woody & Buzz Lightyear - Best Buddies: "When you play this character, if chosen opponent has
/// more cards in their hand than you, draw cards until you have the same number." 1 against 5.
#[test]
fn woody_and_buzz_draw_up_to_the_opponents_hand() {
    let db = db();
    let woody = card(&db, "Woody & Buzz Lightyear - Best Buddies");
    let f = card(&db, "Hen Wen's Visions");
    let deck = deck_of(f);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[woody, f], &[f, f, f, f, f]], 0);
    g.test_ink(0, 7);
    play(&mut g, woody);
    settle(&mut g);
    assert_eq!((g.hand_len(0), g.hand_len(1)), (5, 5));
}

/// Demona - Scourge of the Wyvern Clan: "each player with fewer than 3 cards in their hand draws
/// until they have 3." Both hands empty: both draw 3. (lockstep_fixes.rs
/// `demona_refills_each_hand_below_three_to_three` covers a hand already at 3.)
#[test]
fn demona_refills_both_empty_hands_to_three() {
    let db = db();
    let demona = card(&db, "Demona - Scourge of the Wyvern Clan");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[demona], &[]], 0);
    g.test_ink(0, 6);
    play(&mut g, demona);
    settle(&mut g);
    assert_eq!((g.hand_len(0), g.hand_len(1)), (3, 3));
}

// ---- `permissions` on continuous statics (Python `permitted(s,b,'challenge_ready')`). ----

/// Maximus - Relentless Stallion: "If you discarded a card this turn, this character gains
/// Challenger +2 and can challenge ready characters this turn." No ready target before a discard;
/// after Jasmine - Fearless Princess discards one he may challenge a ready character, a ready
/// Bodyguard then must be chosen (8.3.3), and Jasmine still may not challenge ready characters.
#[test]
fn maximus_may_challenge_ready_characters_after_a_discard() {
    let db = db();
    let maximus = card(&db, "Maximus - Relentless Stallion");
    let jasmine = card(&db, "Jasmine - Fearless Princess");
    let vanilla = card(&db, "Bagheera - Cautious Explorer");
    let guard = card(&db, "Fergus - King of DunBroch");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler, filler], &[]], 0);
    let m = g.test_spawn(0, maximus, false, false).unwrap();
    let j = g.test_spawn(0, jasmine, false, false).unwrap();
    let v = g.test_spawn(1, vanilla, false, false).unwrap();
    assert!(!challenges(&g, m).contains(&v), "no permission before a discard");
    // NOW'S MY CHANCE: "Choose and discard a card —".
    activate(&mut g, j);
    settle(&mut g);
    assert_eq!(g.test_discard_len(0), 1);
    assert!(challenges(&g, m).contains(&v), "permission after a discard");
    let b = g.test_spawn(1, guard, false, false).unwrap();
    assert_eq!(challenges(&g, m), vec![b], "a ready Bodyguard must be chosen");
    assert!(challenges(&g, j).is_empty(), "Jasmine has no permission to challenge ready characters");
}

/// Maximus - Relentless Stallion after a discard: 4 ¤ and Challenger +2 deal 6 to Genie -
/// Investigative Mind (7 willpower).
#[test]
fn maximus_gains_challenger_two_after_a_discard() {
    let db = db();
    let maximus = card(&db, "Maximus - Relentless Stallion");
    let jasmine = card(&db, "Jasmine - Fearless Princess");
    let genie = card(&db, "Genie - Investigative Mind");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler, filler], &[]], 0);
    let m = g.test_spawn(0, maximus, false, false).unwrap();
    let j = g.test_spawn(0, jasmine, false, false).unwrap();
    let v = g.test_spawn(1, genie, true, false).unwrap();
    activate(&mut g, j);
    settle(&mut g);
    g.apply(Move::Challenge { attacker: m, defender: v });
    settle(&mut g);
    assert!(g.test_in_play(v), "7 willpower survives 6 damage");
    assert_eq!(g.test_damage_of(v), 6, "4 + Challenger 2");
}

// ---- `Game::from_visible` (review_fixes.rs `from_visible_matches_lore_after_strength`). ----

/// Alice - Growing Girl: "While this character has 10 ¤ or more, she gets +4 ◊." Shown at s10 w4
/// l5 (an unseen +9 strength this turn), she imports with her own lore bonus: l5, not l1.
#[test]
fn from_visible_matches_a_self_lore_bonus_after_strength() {
    let db = db();
    let alice = card(&db, "Alice - Growing Girl");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = vec![filler; 40];
    let seat = |board: Vec<SeenPermanent>| SeenPlayer {
        lore: 0,
        ink: 0,
        ready_ink: 0,
        ink_drops: 0,
        inked_this_turn: 0,
        hand: Vec::new(),
        hand_hidden: false,
        hand_size: 0,
        deck_size: 20,
        discard: Vec::new(),
        board,
        public_top: None,
    };
    let shown = SeenPermanent {
        uid: 1,
        card: alice,
        ready: true,
        dry: true,
        damage: 0,
        strength: 10,
        willpower: 4,
        lore: 5,
        location: None,
        under: Vec::new(),
        facedown: 0,
        no_quest: false,
        no_challenge: false,
        boosted: false,
        keywords: 0,
        restricted: 0,
    };
    let (g, _) = Game::from_visible(db.clone(), 0, 0, 0, 5, [deck.clone(), deck], [seat(vec![shown]), seat(vec![])], 1).unwrap();
    let board = names(&player(&g, 0)["board"]);
    assert!(board.iter().any(|b| b.starts_with("Alice - Growing Girl|") && b.ends_with("|s10w4l5")), "{board:?}");
}
