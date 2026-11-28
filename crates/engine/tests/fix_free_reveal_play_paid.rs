//! Unit free_reveal_play_paid (KNOWN-ISSUES A30): an action played for free from a reveal is paid
//! 0 ⬡, so "Whenever you pay 2 ⬡ or less to play a card" triggers on it. Rules references are to
//! references/rules-2026-10.txt; the decision and its rules are docs/RULES-DECISIONS.md section 12
//! (decision 8).
//!
//! The rules: playing a card "for free" is an alternate cost and "means they may play that card
//! without paying its cost" (1.5.5.3); a player who plays a card for free "ignores all costs to
//! play the card" (4.3.2.2) and, when an effect instructs it, "ignores all costs" (6.1.7). The
//! ink paid is then 0 ⬡, which is "no more than 2 ⬡": decision 8 (the Wilds Unknown release notes
//! Q&A for each of the three cards: "That ability only cares about the total ink cost paid to play
//! a card, which is determined after all payment modifiers are applied") counts the ink paid, not
//! the card's cost. A trigger the free play causes waits in the bag until the card it played has
//! fully resolved (6.1.7).
//!
//! Rust used to announce an action played for free through `rv_play` (Prophetic Vision, MASH-UP)
//! with no ink paid recorded (`trail.paid` still 255 from the instructing card's play), so the
//! listeners dropped it; a character played the same way was already announced with 0 paid.
//! Python (engine.py `enter_played`, paid 0) was right.

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn names(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

fn count_of(v: &Value, name: &str) -> usize {
    names(v).iter().filter(|n| n.as_str() == name).count()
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

/// Resolve pending choices by taking the first legal move that isn't a decline, so every "you
/// may" is accepted (the revealed card is played) and every other choice takes its first option.
fn settle_accepting(g: &mut Game) {
    for _ in 0..96 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]);
        g.apply(m);
    }
    panic!("did not settle");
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

/// Babyhead - Leader of Sid's Toys, TIGHTEN THE BOLTS: "Whenever you pay 2 ⬡ or less to play a
/// card, chosen character gets +2 ¤ this turn." Prophetic Vision (paid 2 ⬡): "Shuffle your deck,
/// then reveal the top card. If it's an action card, you may play it for free." The revealed
/// Creative Inspiration (cost 7) is played for free, paid 0 ⬡ (1.5.5.3, 6.1.7; decision 8), so
/// TIGHTEN THE BOLTS triggers twice: once for Prophetic Vision, once for Creative Inspiration.
/// Rust triggered once (Babyhead 5 ¤).
#[test]
fn a30_babyhead_triggers_on_an_action_prophetic_vision_plays_for_free() {
    let db = db();
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let vision = card(&db, "Prophetic Vision");
    let inspiration = card(&db, "Creative Inspiration");
    let deck = deck_of(inspiration);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[vision], &[]], 0);
    g.test_ink(0, 2);
    let b = g.test_spawn(0, babyhead, false, false).unwrap();
    assert_eq!(g.test_strength(b), 3);
    play(&mut g, vision);
    // Prophetic Vision's choice: play the revealed Creative Inspiration for free.
    assert!(g.legal().as_slice().contains(&Move::Choose(0)), "{:?}", g.legal().as_slice());
    g.apply(Move::Choose(0));
    // Babyhead is the only character, so each TIGHTEN THE BOLTS chooses him.
    settle_accepting(&mut g);
    let me = player(&g, 0);
    assert_eq!(count_of(&me["discard"], "Creative Inspiration"), 1, "played for free and resolved: {me}");
    assert_eq!(g.hand_len(0), 4, "Creative Inspiration drew 4");
    assert_eq!(g.test_strength(b), 7, "TIGHTEN THE BOLTS for Prophetic Vision (2 ⬡) and for Creative Inspiration (0 ⬡)");
}

/// Jessie - Lively Cowgirl, YODEL-AY-HEE-HOO!: "Whenever you pay 2 ⬡ or less to play a card,
/// chosen opposing character gets -1 ¤ until the start of your next turn." Powerline - World's
/// Greatest Rock Star sings Magnificent, Marvelous (an alternate cost, 0 ⬡: 1.5.5.1), and MASH-UP
/// ("whenever this character sings a song, look at the top 4 cards of your deck. You may reveal a
/// song card with cost 9 or less and play it for free") plays a second Magnificent, Marvelous
/// (cost 4) for free, paid 0 ⬡ (1.5.5.3, 6.1.7; decision 8). YODEL-AY-HEE-HOO! triggers for both
/// plays. Rust triggered only for the sung song (the opposing character at 2 ¤).
#[test]
fn a30_jessie_triggers_on_a_song_mash_up_plays_for_free() {
    let db = db();
    let jessie = card(&db, "Jessie - Lively Cowgirl");
    let powerline = card(&db, "Powerline - World's Greatest Rock Star");
    let song = card(&db, "Magnificent, Marvelous");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(song);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    g.test_spawn(0, jessie, false, false).unwrap();
    let p = g.test_spawn(0, powerline, false, false).unwrap();
    let m = g.test_spawn(1, mickey, false, false).unwrap();
    assert_eq!(g.test_strength(m), 3);
    g.apply(Move::Play { hand: 0, how: How::Sing { a: p, b: 255, c: 255 } });
    // MASH-UP reveals and plays one of the four songs; Mickey is the only opposing character.
    settle_accepting(&mut g);
    assert_eq!(g.lore(0), 4, "both songs resolved: the sung one and the one MASH-UP played (2 lore each)");
    assert_eq!(count_of(&player(&g, 0)["discard"], "Magnificent, Marvelous"), 2);
    assert_eq!(g.test_strength(m), 1, "YODEL-AY-HEE-HOO! for the sung song (0 ⬡) and for the free one (0 ⬡)");
}

/// Buzz Lightyear - On the Way, SECRET MISSION: "Whenever you pay 2 ⬡ or less to play a
/// non-character, draw a card, then choose and discard a card." Prophetic Vision (paid 2 ⬡) plays
/// the revealed Creative Inspiration (cost 7) for free, paid 0 ⬡ (1.5.5.3, 6.1.7; decision 8):
/// SECRET MISSION triggers for each play. The one Creative Inspiration's play causes waits in the
/// bag until Creative Inspiration has fully resolved (6.1.7). Rust triggered once.
#[test]
fn a30_buzz_secret_mission_triggers_on_an_action_prophetic_vision_plays_for_free() {
    let db = db();
    let buzz = card(&db, "Buzz Lightyear - On the Way");
    let vision = card(&db, "Prophetic Vision");
    let inspiration = card(&db, "Creative Inspiration");
    let deck = deck_of(inspiration);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[vision], &[]], 0);
    g.test_ink(0, 2);
    g.test_spawn(0, buzz, false, false).unwrap();
    let deck_before = g.deck_len(0);
    play(&mut g, vision);
    assert!(g.legal().as_slice().contains(&Move::Choose(0)), "{:?}", g.legal().as_slice());
    g.apply(Move::Choose(0));
    settle_accepting(&mut g);
    let me = player(&g, 0);
    assert_eq!(g.hand_len(0), 4, "Creative Inspiration drew 4; each SECRET MISSION drew 1 and discarded 1");
    assert_eq!(
        g.deck_len(0),
        deck_before - 1 - 4 - 2,
        "the revealed card, Creative Inspiration's 4, and one card for each of two SECRET MISSIONs"
    );
    assert_eq!(count_of(&me["discard"], "Prophetic Vision"), 1, "{me}");
    assert_eq!(count_of(&me["discard"], "Creative Inspiration"), 3, "the one played for free and two discarded: {me}");
}

/// Controls for decision 8, unchanged by the fix (they pass before and after it). Babyhead -
/// Leader of Sid's Toys, TIGHTEN THE BOLTS: "Whenever you pay 2 ⬡ or less to play a card ...".
/// A card paid 3 ⬡ (Mickey Mouse - True Friend, cost 3) doesn't trigger it; a sung song (an
/// alternate cost, 0 ⬡: 1.5.5.1) does; and a revealed action that Prophetic Vision's player
/// doesn't play isn't played, so only Prophetic Vision (2 ⬡) triggers it.
#[test]
fn a30_controls_paid_three_no_trigger_sung_song_and_declined_reveal() {
    let db = db();
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let song = card(&db, "Magnificent, Marvelous");
    let vision = card(&db, "Prophetic Vision");
    let inspiration = card(&db, "Creative Inspiration");
    let deck = deck_of(inspiration);

    // Paid 3 ⬡: no trigger.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mickey], &[]], 0);
    g.test_ink(0, 3);
    let b = g.test_spawn(0, babyhead, false, false).unwrap();
    play(&mut g, mickey);
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 0, "Mickey was paid 3 ⬡");
    assert_eq!(g.test_strength(b), 3, "paid 3 ⬡: TIGHTEN THE BOLTS doesn't trigger");

    // Sung (0 ⬡): one trigger.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    let b = g.test_spawn(0, babyhead, false, false).unwrap();
    g.apply(Move::Play { hand: 0, how: How::Sing { a: b, b: 255, c: 255 } });
    settle(&mut g);
    assert_eq!(g.lore(0), 2, "the song resolved");
    assert_eq!(g.test_strength(b), 5, "sung, 0 ⬡: TIGHTEN THE BOLTS triggers once");

    // The revealed action isn't played: only Prophetic Vision triggers.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[vision], &[]], 0);
    g.test_ink(0, 2);
    let b = g.test_spawn(0, babyhead, false, false).unwrap();
    play(&mut g, vision);
    assert!(g.legal().as_slice().contains(&Move::Decline), "{:?}", g.legal().as_slice());
    g.apply(Move::Decline);
    settle(&mut g);
    assert_eq!(count_of(&player(&g, 0)["discard"], "Creative Inspiration"), 0, "not played");
    assert_eq!(g.test_strength(b), 5, "only Prophetic Vision (2 ⬡) triggers TIGHTEN THE BOLTS");
}
