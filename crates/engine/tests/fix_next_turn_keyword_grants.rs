//! Unit next_turn_keyword_grants (A29; D07's aura table). A keyword granted "during their next
//! turn" applies only within that turn, and no live timed grant is dropped.
//!
//! Rule 6.1.13.1: "During – An ability with this duration applies only at the specified moment or
//! within a specific period listed after the word 'during.' If the current moment or specific
//! period doesn't match the one listed after 'during' in the ability or effect, then that ability
//! or effect doesn't apply." Contrast 6.1.13.3: an "until" effect "applies as soon as it's
//! generated". Rust applied these grants from the moment they resolved, so the chosen character
//! had Reckless or Adventurous for the rest of the granting player's turn. "Can't challenge and
//! must quest ... if able" is the Adventurous keyword (8.16.2, 8.16.3); Reckless is 8.7.2-8.7.3.
//! Rules references are to references/rules-2026-10.txt; card text is the cards' current text.

use lorcana_engine::*;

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

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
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

/// End the turn and let the next one start (both players' "start of turn" steps resolve).
fn pass_turn(g: &mut Game) {
    g.apply(Move::EndTurn);
    settle(g);
}

/// The challenges a position offers, as (attacker, defender) slots.
fn challenges(g: &Game) -> Vec<(u8, u8)> {
    g.legal()
        .as_slice()
        .iter()
        .filter_map(|m| match *m {
            Move::Challenge { attacker, defender } => Some((attacker, defender)),
            _ => None,
        })
        .collect()
}

fn reckless(g: &Game, slot: u8) -> bool {
    g.test_keywords(slot) & KW_RECKLESS != 0
}

fn adventurous(g: &Game, slot: u8) -> bool {
    g.test_keywords(slot) & KW_ADVENTUROUS != 0
}

/// John Silver - Alien Pirate, PICK YOUR FIGHTS: "When you play this character and whenever he
/// quests, chosen opposing character gains Reckless during their next turn. (They can't quest and
/// must challenge if able.)" Rule 6.1.13.1: the period is the chosen character's player's next
/// turn, so during the turn John Silver quested in the character has no Reckless. In its player's
/// next turn it has Reckless: it can't quest (8.7.2) and its player can't end the turn while it is
/// ready and can challenge (8.7.3), the challenge being offered. After that turn it is gone.
#[test]
fn john_silver_reckless_applies_only_during_their_next_turn() {
    let db = db();
    let silver = card(&db, "John Silver - Alien Pirate");
    let nakoma = card(&db, "Nakoma - Waiting Out the Storm");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let s = g.test_spawn(0, silver, false, false).unwrap();
    let n = g.test_spawn(1, nakoma, false, false).unwrap();
    g.apply(Move::Quest(s));
    drive(&mut g, &[Move::Choose(n as u16)]);
    assert!(!reckless(&g, n), "6.1.13.1: no Reckless during the turn John Silver quested in");

    pass_turn(&mut g);
    assert_eq!(g.active(), 1);
    assert!(reckless(&g, n), "Reckless during their next turn");
    let moves = g.legal().as_slice().to_vec();
    assert!(!moves.contains(&Move::Quest(n)), "8.7.2: it can't quest");
    assert!(moves.contains(&Move::Challenge { attacker: n, defender: s }), "it can challenge the exerted John Silver");
    assert!(!moves.contains(&Move::EndTurn), "8.7.3: no end of turn while it is ready and can challenge");
    g.apply(Move::Challenge { attacker: n, defender: s });
    settle(&mut g);
    assert!(g.test_in_play(n) && g.test_in_play(s), "both survive the challenge");

    pass_turn(&mut g);
    assert_eq!(g.active(), 0);
    assert!(!reckless(&g, n), "the grant ended with their turn");
    // An exerted character of John Silver's player for Nakoma to challenge next turn.
    g.test_spawn(0, mickey, true, false).unwrap();
    pass_turn(&mut g);
    assert_eq!(g.active(), 1);
    assert!(!reckless(&g, n), "and doesn't come back");
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.contains(&Move::Quest(n)), "it can quest again: {moves:?}");
    assert!(moves.contains(&Move::EndTurn), "nothing forces a challenge: {moves:?}");
}

/// The checks after an Adventurous grant "during their next turn" resolved on `x` (an opposing
/// character, ready and dry), from the granting turn on. `mine` is an exerted character of the
/// granting player's that `x` could challenge; `spare` is a card of theirs to put in play exerted
/// for the last check.
fn adventurous_only_during_their_next_turn(g: &mut Game, x: u8, mine: u8, spare: u16, what: &str) {
    assert_eq!(g.active(), 0);
    assert!(!adventurous(g, x), "{what}: 6.1.13.1, no Adventurous during the granting turn");

    pass_turn(g);
    assert_eq!(g.active(), 1);
    assert!(adventurous(g, x), "{what}: Adventurous during their next turn");
    let moves = g.legal().as_slice().to_vec();
    assert!(!moves.contains(&Move::Challenge { attacker: x, defender: mine }), "{what}: 8.16.2, it can't challenge");
    assert!(moves.contains(&Move::Quest(x)), "{what}: it can quest: {moves:?}");
    assert!(!moves.contains(&Move::EndTurn), "{what}: 8.16.3, no end of turn while it is ready and can quest");
    g.apply(Move::Quest(x));
    settle(g);
    assert!(g.legal().as_slice().contains(&Move::EndTurn), "{what}: it quested, the turn may end");

    pass_turn(g);
    assert_eq!(g.active(), 0);
    assert!(!adventurous(g, x), "{what}: none in the granting player's next turn");
    let target = g.test_spawn(0, spare, true, false).unwrap();
    pass_turn(g);
    assert_eq!(g.active(), 1);
    assert!(!adventurous(g, x), "{what}: and none after");
    assert!(challenges(g).contains(&(x, target)), "{what}: it can challenge again");
    assert!(g.legal().as_slice().contains(&Move::EndTurn), "{what}: nothing forces a quest");
}

/// This Growing Pressure: "Chosen opposing character can't challenge and must quest during their
/// next turn if able. Draw a card." Cobra Bubbles - Dedicated Official, AURA OF AUTHORITY:
/// "Whenever this character quests, chosen opposing character can't challenge and must quest
/// during their next turn if able." Rule 6.1.13.1 with 8.16.2-8.16.3 (the Adventurous keyword):
/// no Adventurous in the granting turn; in the target's turn it can't challenge and its player
/// can't end the turn while it can quest; none in the granting player's next turn.
#[test]
fn this_growing_pressure_and_cobra_bubbles_apply_only_during_their_next_turn() {
    let db = db();
    let pressure = card(&db, "This Growing Pressure");
    let cobra = card(&db, "Cobra Bubbles - Dedicated Official");
    let nakoma = card(&db, "Nakoma - Waiting Out the Storm");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[pressure], &[]], 0);
    g.test_ink(0, 3);
    let mine = g.test_spawn(0, mickey, true, false).unwrap();
    let x = g.test_spawn(1, nakoma, false, false).unwrap();
    play(&mut g, pressure);
    drive(&mut g, &[Move::Choose(x as u16)]);
    adventurous_only_during_their_next_turn(&mut g, x, mine, mickey, "This Growing Pressure");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let c = g.test_spawn(0, cobra, false, false).unwrap();
    let x = g.test_spawn(1, nakoma, false, false).unwrap();
    g.apply(Move::Quest(c));
    drive(&mut g, &[Move::Choose(x as u16)]);
    adventurous_only_during_their_next_turn(&mut g, x, c, mickey, "Cobra Bubbles - Dedicated Official");
}

/// Gaston - Frightful Bully, TOP THAT!: "Whenever this character quests, if there's a card under
/// him, chosen opposing character can't challenge and must quest if able during their next turn."
/// Ariel - Curious Traveler, FAMILIAR GROUND: "Whenever this character quests, if you played
/// another character this turn, chosen opposing character can't challenge and must quest during
/// their next turn if able." The same period (6.1.13.1) and the same keyword (8.16.2-8.16.3).
#[test]
fn gaston_and_ariel_apply_only_during_their_next_turn() {
    let db = db();
    let gaston = card(&db, "Gaston - Frightful Bully");
    let ariel = card(&db, "Ariel - Curious Traveler");
    let nakoma = card(&db, "Nakoma - Waiting Out the Storm");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let s = g.test_spawn(0, gaston, false, false).unwrap();
    g.test_put_under(s, 1);
    let x = g.test_spawn(1, nakoma, false, false).unwrap();
    g.apply(Move::Quest(s));
    drive(&mut g, &[Move::Choose(x as u16)]);
    adventurous_only_during_their_next_turn(&mut g, x, s, mickey, "Gaston - Frightful Bully");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mickey], &[]], 0);
    g.test_ink(0, 3);
    let a = g.test_spawn(0, ariel, false, false).unwrap();
    let x = g.test_spawn(1, nakoma, false, false).unwrap();
    play(&mut g, mickey);
    settle(&mut g);
    g.apply(Move::Quest(a));
    drive(&mut g, &[Move::Choose(x as u16)]);
    adventurous_only_during_their_next_turn(&mut g, x, a, mickey, "Ariel - Curious Traveler");
}

/// This Growing Pressure played seventeen times in one turn: sixteen on one opposing character,
/// the seventeenth on another. The rules set no limit on timed effects (6.1.13.1 applies each one
/// for its period), so in the target's turn both characters can't challenge (8.16.2). Rust kept
/// them in a 16-row table and silently dropped the seventeenth live grant (D07).
#[test]
fn seventeen_live_timed_grants_all_apply() {
    let db = db();
    let pressure = card(&db, "This Growing Pressure");
    let penumbra = card(&db, "Penumbra - Moon Alien");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let hand = vec![pressure; 17];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
    let mine = g.test_spawn(0, penumbra, true, false).unwrap();
    let a = g.test_spawn(1, hades, false, false).unwrap();
    let b = g.test_spawn(1, hades, false, false).unwrap();
    g.test_ink(0, 60);
    for _ in 0..16 {
        play(&mut g, pressure);
        drive(&mut g, &[Move::Choose(a as u16)]);
    }
    play(&mut g, pressure);
    drive(&mut g, &[Move::Choose(b as u16)]);
    pass_turn(&mut g);
    assert_eq!(g.active(), 1);
    for (x, what) in [(a, "the character chosen sixteen times"), (b, "the seventeenth grant's character")] {
        assert!(adventurous(&g, x), "{what} has Adventurous");
        assert!(!challenges(&g).contains(&(x, mine)), "8.16.2: {what} can't challenge");
    }
}

/// The lockstep harness keeps one position per fingerprint. A grant waiting for "their next turn"
/// is part of the position (6.1.13.1: it applies then), so two positions that differ only in it
/// must have different fingerprints: This Growing Pressure on one Hades or on another (the turn
/// history, which records who was chosen, is cleared so that only the grant tells them apart), and
/// the same for a seventeenth live grant, which the 16-row table used to drop (D07).
#[test]
fn a_grant_waiting_for_their_next_turn_is_part_of_the_position() {
    let db = db();
    let pressure = card(&db, "This Growing Pressure");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let hand = vec![pressure; 17];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
    let a = g.test_spawn(1, hades, false, false).unwrap();
    let b = g.test_spawn(1, hades, false, false).unwrap();
    let c = g.test_spawn(1, hades, false, false).unwrap();
    g.test_ink(0, 60);

    let on = |g: &Game, x: u8| {
        let mut g = g.clone();
        play(&mut g, pressure);
        drive(&mut g, &[Move::Choose(x as u16)]);
        g.test_clear_history();
        g
    };
    let (x, y) = (on(&g, b), on(&g, c));
    assert_eq!(x.summary(), y.summary(), "the summaries can't tell");
    assert_ne!(x.fingerprint(), y.fingerprint(), "one waiting grant on b or on c");

    for _ in 0..16 {
        play(&mut g, pressure);
        drive(&mut g, &[Move::Choose(a as u16)]);
    }
    let (x, y) = (on(&g, b), on(&g, c));
    assert_eq!(x.summary(), y.summary(), "the summaries can't tell");
    assert_ne!(x.fingerprint(), y.fingerprint(), "a seventeenth waiting grant on b or on c");
}

/// The Beast is Mine! (run by the engine's own effect code, not a lab program): "Chosen character
/// gains Reckless during their next turn." Chosen on one of its player's own characters in their
/// turn, "their next turn" is that player's next turn (6.1.13.1), so for the rest of this turn
/// the character may still quest (8.7.2 doesn't apply yet), and in the opponent's turn it has no
/// Reckless either. `flags_only` OR'd the waiting `grant_next` into the keywords at once.
#[test]
fn a_native_grant_for_their_next_turn_waits_for_that_turn() {
    let db = db();
    let beast = card(&db, "The Beast is Mine!");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[beast], &[]], 0);
    g.test_ink(0, 3);
    let m = g.test_spawn(0, mickey, false, false).unwrap();
    play(&mut g, beast);
    drive(&mut g, &[Move::Choose(m as u16)]);
    assert!(!reckless(&g, m), "6.1.13.1: not during this turn");
    assert!(g.legal().as_slice().contains(&Move::Quest(m)), "it may still quest this turn");

    pass_turn(&mut g);
    assert_eq!(g.active(), 1);
    assert!(!reckless(&g, m), "nor during the opponent's turn");

    pass_turn(&mut g);
    assert_eq!(g.active(), 0);
    assert!(reckless(&g, m), "Reckless during its player's next turn");
    assert!(!g.legal().as_slice().contains(&Move::Quest(m)), "8.7.2: it can't quest");

    pass_turn(&mut g);
    pass_turn(&mut g);
    assert_eq!(g.active(), 0);
    assert!(!reckless(&g, m), "gone after that turn");
}
