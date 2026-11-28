//! D05, part 1 (queued abilities): a triggered ability waiting in the bag acts on its own card or
//! on its event's card, never on a new card that took that card's slot.
//!
//! Rules (references/rules-2026-10.txt):
//! - 7.1.6: "If a card enters any other zone from play, all gained effects, damage, and other
//!   gained characteristics are removed, and that card becomes a new card."
//! - 6.1.11.1: "If the card referenced by 'that' has changed zones, the part of the effect checking
//!   that zone for 'that' card fails and resolves with no effect".
//! - 7.7.4.2: the active player chooses which of their triggered abilities resolves first, so one
//!   ability can put a card into a slot before another ability resolves.
//!
//! Rust keeps a card in play by its slot and gives a new card of either player the lowest free
//! slot, so a slot freed while abilities wait is often refilled before they resolve.

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// Resolve pending choices by always taking the first legal move ("may" is accepted).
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

/// How many copies of `name` are in player `p`'s `zone` ("hand", "discard").
fn count(g: &Game, p: usize, zone: &str, name: &str) -> usize {
    names(&player(g, p)[zone]).iter().filter(|n| n.as_str() == name).count()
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

/// Nibs - Lost Boy, LOOK WHO'S BACK: "When this character is banished in a challenge, return this
/// card to your hand." Duke Weaselton - Surly Crook, APPREHENDED: "When this character is banished,
/// you may play a character with cost 2 or less for free."
///
/// Duke (player 0) challenges Nibs (player 1) and both are banished. Player 0 is the active player,
/// so APPREHENDED resolves first (7.7.4.2) and plays Olaf - Friendly Snowman into the slot Nibs
/// left. "This card" is Nibs, now in the discard (7.1.6): LOOK WHO'S BACK returns Nibs and Olaf
/// stays in play. Rust bounced Olaf, the card in Nibs's slot, and left Nibs in the discard. With
/// the slot left empty, Nibs returns as before.
#[test]
fn look_whos_back_returns_nibs_not_the_card_apprehended_played_into_his_slot() {
    let db = db();
    let nibs = card(&db, "Nibs - Lost Boy");
    let duke = card(&db, "Duke Weaselton - Surly Crook");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for fill in [true, false] {
        let hand0: &[u16] = if fill { &[olaf] } else { &[] };
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [hand0, &[]], 0);
        let n = g.test_spawn(1, nibs, true, false).unwrap();
        let d = g.test_spawn(0, duke, false, false).unwrap();
        assert!(n < d, "Nibs holds the lower slot, the one a new card takes first");
        g.apply(Move::Challenge { attacker: d, defender: n });
        settle(&mut g);
        assert!(!g.test_in_play(d), "Duke is banished in the challenge");
        assert_eq!(count(&g, 1, "hand", "Nibs - Lost Boy"), 1, "LOOK WHO'S BACK returns Nibs (slot filled: {fill})");
        assert_eq!(count(&g, 1, "discard", "Nibs - Lost Boy"), 0, "Nibs left the discard (slot filled: {fill})");
        if fill {
            assert_eq!(g.test_card_at(n), Some(olaf), "APPREHENDED played Olaf into the slot Nibs left");
            assert_eq!(count(&g, 0, "hand", "Olaf - Friendly Snowman"), 0, "Olaf is not 'this card' and stays in play");
        } else {
            assert!(!g.test_in_play(n));
        }
    }
}

/// Will o' the Wisp - Forest Spirit, COME ON OUT: "When this character is banished in a challenge,
/// you may return this card to your hand."
///
/// Will o' the Wisp (¤ 0) challenges Diablo - Watchful Raven and is banished; Babyhead - Leader of
/// Sid's Toys' REPLACEMENT PARTS ("During your turn, whenever one of your other characters is
/// banished, draw a card") also triggers, so both wait in the bag for player 0's choice. A
/// character (Minnie Mouse - Curious Adventurer) is put into the freed slot before COME ON OUT
/// resolves. Accepting returns Will o' the Wisp from the discard (7.1.6); Minnie stays in play.
/// Rust returned Minnie to her player's hand instead.
#[test]
fn come_on_out_returns_will_o_the_wisp_not_the_card_put_in_its_slot() {
    let db = db();
    let will = card(&db, "Will o' the Wisp - Forest Spirit");
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let diablo = card(&db, "Diablo - Watchful Raven");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let w = g.test_spawn(0, will, false, false).unwrap();
    g.test_spawn(0, babyhead, false, false).unwrap();
    let foe = g.test_spawn(1, diablo, true, false).unwrap();
    g.apply(Move::Challenge { attacker: w, defender: foe });
    assert!(!g.test_in_play(w), "Will o' the Wisp is banished in the challenge");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "COME ON OUT and REPLACEMENT PARTS wait");
    let m = g.test_spawn(1, minnie, false, false).unwrap();
    assert_eq!(m, w, "the new character takes the slot Will o' the Wisp left");
    settle(&mut g);
    assert_eq!(count(&g, 0, "hand", "Will o' the Wisp - Forest Spirit"), 1, "this card returns to its player's hand");
    assert_eq!(count(&g, 0, "discard", "Will o' the Wisp - Forest Spirit"), 0);
    assert_eq!(g.test_card_at(m), Some(minnie), "the card in the slot is not 'this card' and stays in play");
    assert_eq!(count(&g, 1, "hand", "Minnie Mouse - Curious Adventurer"), 0);
}

/// Merida - Formidable Archer, STEADY AIM: "Whenever one of your actions deals damage to an
/// opposing character, deal 2 damage to that character."
///
/// Fire the Cannons! deals 2 damage to Minnie Mouse - Curious Adventurer, who is banished. Two
/// Meridas' STEADY AIM wait in the bag; before they resolve another opposing character (Olaf -
/// Friendly Snowman) is put into Minnie's slot. "That character" has changed zones, so each STEADY
/// AIM resolves with no effect (6.1.11.1, 7.1.6): Olaf takes no damage. Rust dealt 2 + 2 to Olaf
/// and banished him.
#[test]
fn steady_aim_does_not_damage_a_card_put_in_that_characters_slot() {
    let db = db();
    let merida = card(&db, "Merida - Formidable Archer");
    let cannons = card(&db, "Fire the Cannons!");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[cannons], &[]], 0);
    g.test_ink(0, 1);
    let target = g.test_spawn(1, minnie, false, false).unwrap();
    g.test_spawn(0, merida, false, false).unwrap();
    g.test_spawn(0, merida, false, false).unwrap();
    play(&mut g, cannons);
    g.apply(Move::Choose(target as u16));
    assert!(!g.test_in_play(target), "Fire the Cannons! banished Minnie");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "both STEADY AIMs wait");
    let new = g.test_spawn(1, olaf, false, false).unwrap();
    assert_eq!(new, target, "the new character takes the slot Minnie left");
    settle(&mut g);
    assert_eq!(g.test_card_at(new), Some(olaf), "Olaf is still in play");
    assert_eq!(g.test_damage_of(new), 0, "STEADY AIM finds no 'that character' and deals no damage");
}

/// Stitch - Rock Star, ADORING FANS: "Whenever you play a character with cost 2 or less, you may
/// exert them to draw a card."
///
/// Olaf - Friendly Snowman (cost 1) is played with two Stitches in play; both ADORING FANS wait in
/// the bag. Olaf leaves play and a new character (Minnie Mouse - Curious Adventurer) is put into his
/// slot before they resolve. "Them" is Olaf (6.1.11.1, 7.1.6): accepting exerts nothing, and Minnie
/// stays ready. Rust exerted Minnie. (Whether a card is still drawn after an exert that did nothing
/// is A13, not asserted here.)
#[test]
fn adoring_fans_does_not_exert_a_card_put_in_the_played_characters_slot() {
    let db = db();
    let stitch = card(&db, "Stitch - Rock Star");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[olaf], &[]], 0);
    g.test_ink(0, 1);
    g.test_spawn(0, stitch, false, false).unwrap();
    g.test_spawn(0, stitch, false, false).unwrap();
    play(&mut g, olaf);
    let o = slot_of(&g, olaf);
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "both ADORING FANS wait");
    g.test_banish(o);
    let m = g.test_spawn(0, minnie, false, false).unwrap();
    assert_eq!(m, o, "the new character takes the slot Olaf left");
    settle(&mut g);
    assert_eq!(g.test_card_at(m), Some(minnie));
    assert!(!g.test_exerted(m), "'them' is Olaf, who left play: the new character isn't exerted");
}

/// Donald Duck - Sleepwalker, STARTLED AWAKE: "Whenever you play an action, this character gets +2
/// ¤ this turn."
///
/// Fire the Cannons! is played with two Donalds in play; both STARTLED AWAKE wait in the bag. One
/// Donald is banished and a new character (Minnie Mouse - Curious Adventurer, ¤ 2) is put into his
/// slot before they resolve. "This character" is that Donald, who left play (7.1.6): Minnie gets
/// nothing, and the other Donald still gets his +2 ¤. Rust gave Minnie +2 ¤.
#[test]
fn startled_awake_does_not_pump_a_card_put_in_donalds_slot() {
    let db = db();
    let donald = card(&db, "Donald Duck - Sleepwalker");
    let cannons = card(&db, "Fire the Cannons!");
    let diablo = card(&db, "Diablo - Watchful Raven");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[cannons], &[]], 0);
    g.test_ink(0, 1);
    let gone = g.test_spawn(0, donald, false, false).unwrap();
    let kept = g.test_spawn(0, donald, false, false).unwrap();
    let foe = g.test_spawn(1, diablo, false, false).unwrap();
    play(&mut g, cannons);
    g.apply(Move::Choose(foe as u16));
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "both STARTLED AWAKE wait");
    g.test_banish(gone);
    let m = g.test_spawn(0, minnie, false, false).unwrap();
    assert_eq!(m, gone, "the new character takes the slot the banished Donald left");
    settle(&mut g);
    assert_eq!(g.test_card_at(m), Some(minnie));
    assert_eq!(g.test_strength(m), 2, "'this character' left play: Minnie keeps her ¤ 2");
    assert_eq!(g.test_strength(kept), 2, "the Donald still in play gets +2 ¤");
}

/// Raya - Headstrong, NOTE TO SELF, DON'T DIE: "During your turn, whenever this character banishes
/// another character in a challenge, you may ready this character. She can't quest for the rest of
/// this turn."
///
/// Raya (with 1 damage) challenges Minnie Mouse - Curious Adventurer and both are banished; Babyhead
/// - Leader of Sid's Toys' REPLACEMENT PARTS also triggers, so both abilities wait for player 0's
/// choice. An exerted character (Olaf - Friendly Snowman) is put into Raya's slot first. "This
/// character" is Raya, who left play (7.1.6): Olaf isn't readied. Rust readied Olaf.
#[test]
fn note_to_self_does_not_ready_a_card_put_in_rayas_slot() {
    let db = db();
    let raya = card(&db, "Raya - Headstrong");
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let r = g.test_spawn(0, raya, false, false).unwrap();
    g.test_spawn(0, babyhead, false, false).unwrap();
    let foe = g.test_spawn(1, minnie, true, false).unwrap();
    g.test_damage(r, 1);
    g.apply(Move::Challenge { attacker: r, defender: foe });
    assert!(!g.test_in_play(r) && !g.test_in_play(foe), "both are banished in the challenge");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "NOTE TO SELF and REPLACEMENT PARTS wait");
    let o = g.test_spawn(0, olaf, true, false).unwrap();
    assert_eq!(o, r, "the new character takes the slot Raya left");
    settle(&mut g);
    assert_eq!(g.test_card_at(o), Some(olaf));
    assert!(g.test_exerted(o), "'this character' is Raya, who left play: Olaf stays exerted");
}
