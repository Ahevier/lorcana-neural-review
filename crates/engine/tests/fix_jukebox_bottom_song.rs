//! Unit jukebox_bottom_song (issue A03, the case port-A02 left): Jukebox's ON REPEAT after a song
//! that went to the bottom of the deck instead of into the discard. Rules references are to
//! references/rules-2026-10.txt; card text is the cards' current text (1.1.5).
//!
//! Jukebox, ON REPEAT: "Once during your turn, whenever you play a song, if it has the same name as
//! another card in your discard, you may ready chosen character. If you do, they can't quest for
//! the rest of this turn."
//! Max Goof - Chart Topper, NUMBER ONE HIT: "Whenever this character quests, you may play a song
//! card with cost 4 or less from your discard for free, then put it on the bottom of your deck
//! instead of into your discard."
//!
//! The "if" is checked only as ON REPEAT resolves (6.2.4), after the song's effect has resolved and
//! the song has left the Play zone (4.3.3.2, 5.4.1.2, 6.7.1.2, 4.3.4). "It" is the song played,
//! wherever it went (7.1.6: "Some abilities and effects may still refer to the card in its new
//! zone"); "another card" is any card but that one (6.1.6), so another copy of the song counts
//! (5.2.6, 5.2.6.1: the same name). Max Goof's card text puts the song on the bottom of the deck
//! "instead of into your discard" (1.2.1, 6.5), so when ON REPEAT resolves the song isn't in the
//! discard at all and one other copy there is enough. Rust took any card with the song's card id
//! in the discard to be the song itself, so with exactly one other copy it read false.

use lorcana_engine::*;
use serde_json::Value;
use std::sync::Arc;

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

/// Take the first legal move until the game asks a plain yes or no (`[Choose(1), Decline]`: a "you
/// may" with nothing to pay) or settles. True when the yes or no was asked.
fn until_yes_no(g: &mut Game) -> bool {
    for _ in 0..64 {
        if g.is_settled() {
            return false;
        }
        let moves = g.legal().as_slice().to_vec();
        if moves == [Move::Choose(1), Move::Decline] {
            return true;
        }
        g.apply(moves[0]);
    }
    panic!("did not settle");
}

struct Table {
    g: Game,
    max: u8,
    boo: u8,
}

/// Max Goof - Chart Topper (ready), `jukeboxes` Jukeboxes and an exerted Boo - Human Child for ON
/// REPEAT to ready, with `discard` in player 0's discard and `hand` in their hand.
fn table_with(db: &Arc<CardDb>, discard: &[u16], hand: &[u16], jukeboxes: usize) -> Table {
    let deck = deck_of(card(db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [hand, &[]], 0);
    g.test_ink(0, 5);
    for c in discard {
        g.test_discard(0, *c);
    }
    let max = g.test_spawn(0, card(db, "Max Goof - Chart Topper"), false, false).unwrap();
    for _ in 0..jukeboxes {
        g.test_spawn(0, card(db, "Jukebox"), false, false).unwrap();
    }
    let boo = g.test_spawn(0, card(db, "Boo - Human Child"), true, false).unwrap();
    Table { g, max, boo }
}

fn table(db: &Arc<CardDb>, discard: &[u16], hand: &[u16]) -> Table {
    table_with(db, discard, hand, 1)
}

/// What the lockstep harness does after a random step (bin/lockstep.rs `resync`): each player's
/// deck, hand and discard are set from outside, here to the cards they already hold.
fn set_zones_from_outside(db: &CardDb, g: &mut Game) {
    for seat in 0..2u8 {
        let p = player(g, seat as usize);
        let ids = |k: &str| names(&p[k]).iter().map(|n| card(db, n)).collect::<Vec<u16>>();
        let (deck, hand, discard) = (ids("deck"), ids("hand"), ids("discard"));
        g.set_zone_cards(seat, &deck, &hand, Some(&discard));
    }
}

/// Quest with Max Goof, accept NUMBER ONE HIT's "you may" and play the first song it offers from
/// the discard (every option there is a One Jump Ahead). The song resolves and leaves the Play
/// zone before the next question.
fn quest_and_replay_the_song(t: &mut Table) {
    t.g.apply(Move::Quest(t.max));
    let moves = t.g.legal().as_slice().to_vec();
    assert_eq!(moves, [Move::Choose(1), Move::Decline], "NUMBER ONE HIT asks \"you may\"");
    t.g.apply(Move::Choose(1));
    let moves = t.g.legal().as_slice().to_vec();
    assert!(!moves.is_empty() && !moves.contains(&Move::Decline), "the songs it may play: {moves:?}");
    t.g.apply(moves[0]);
}

/// The case port-A02 left wrong. Discard [One Jump Ahead, One Jump Ahead]; Max Goof quests and
/// NUMBER ONE HIT plays one of them for free; it resolves and goes to the bottom of the deck
/// instead of into the discard (1.2.1, 6.5). When ON REPEAT resolves (6.2.4) the other One Jump
/// Ahead is in the discard: another card (6.1.6) with the song's name (5.2.6, 5.2.6.1). The ready
/// is offered; the chosen Boo readies and can't quest for the rest of this turn.
#[test]
fn jukebox_counts_the_other_copy_when_max_goof_put_the_song_on_the_bottom_of_the_deck() {
    let db = db();
    let song = card(&db, "One Jump Ahead");
    let mut t = table(&db, &[song, song], &[]);
    quest_and_replay_the_song(&mut t);
    assert!(
        until_yes_no(&mut t.g),
        "Jukebox's ON REPEAT offers the ready: the other One Jump Ahead is another card in the discard"
    );
    t.g.apply(Move::Choose(1));
    let moves = t.g.legal().as_slice().to_vec();
    assert!(moves.contains(&Move::Choose(t.boo as u16)), "Boo can be chosen: {moves:?}");
    t.g.apply(Move::Choose(t.boo as u16));
    settle(&mut t.g);
    assert!(!t.g.test_exerted(t.boo), "the chosen character is readied");
    assert!(!t.g.legal().as_slice().contains(&Move::Quest(t.boo)), "they can't quest for the rest of this turn");
    let me = player(&t.g, 0);
    assert_eq!(count_of(&me["discard"], "One Jump Ahead"), 1, "the played copy didn't go to the discard: {me}");
    assert_eq!(names(&me["deck"]).last().map(String::as_str), Some("One Jump Ahead"), "it went to the bottom of the deck");
}

/// Controls. With only the copy Max Goof replays in the discard, nothing with its name is left in
/// the discard when ON REPEAT resolves: no ready (6.2.4, 6.1.6). A song played from the hand goes
/// into the discard (4.3.3.2, 5.4.1.2), where it is the song itself and not another card: with a
/// copy already in the discard the ready is offered, with none it isn't.
#[test]
fn jukebox_controls_song_alone_on_the_bottom_and_songs_played_from_the_hand() {
    let db = db();
    let song = card(&db, "One Jump Ahead");

    let mut t = table(&db, &[song], &[]);
    quest_and_replay_the_song(&mut t);
    assert!(!until_yes_no(&mut t.g), "no One Jump Ahead is left in the discard: nothing offered");
    assert!(t.g.test_exerted(t.boo));
    let me = player(&t.g, 0);
    assert_eq!(count_of(&me["discard"], "One Jump Ahead"), 0, "{me}");
    assert_eq!(names(&me["deck"]).last().map(String::as_str), Some("One Jump Ahead"));

    for (in_discard, offered) in [(vec![song], true), (vec![], false)] {
        let mut t = table(&db, &in_discard, &[song]);
        play(&mut t.g, song);
        assert_eq!(until_yes_no(&mut t.g), offered, "song from the hand, discard {in_discard:?}");
        let me = player(&t.g, 0);
        assert_eq!(count_of(&me["discard"], "One Jump Ahead"), in_discard.len() + 1, "the song went to the discard: {me}");
    }
}

/// "It" stays the one song card when the discard pile is set from outside between the song's
/// cleanup and ON REPEAT's check, as the lockstep harness does after a random step. Two Jukeboxes
/// both trigger, so the bag asks for an order (7.7.4) after the song has left the Play zone; the
/// piles are set to the cards they already hold right then. Played from the hand with no copy
/// already in the discard, the One Jump Ahead in the discard is the song itself, not another card
/// (6.1.6): nothing is offered. Replayed by Max Goof - Chart Topper to the bottom of the deck with
/// one other copy in the discard (1.2.1, 6.5): that copy is another card, and the ready is offered.
#[test]
fn jukebox_tells_the_song_from_its_copies_after_the_discard_is_set_from_outside() {
    let db = db();
    let song = card(&db, "One Jump Ahead");

    let mut t = table_with(&db, &[], &[song], 2);
    play(&mut t.g, song);
    assert!(!t.g.is_settled(), "both Jukeboxes triggered: the bag asks for an order");
    let me = player(&t.g, 0);
    assert_eq!(count_of(&me["discard"], "One Jump Ahead"), 1, "the song has already gone to the discard: {me}");
    set_zones_from_outside(&db, &mut t.g);
    assert!(!until_yes_no(&mut t.g), "the One Jump Ahead in the discard is the song itself");
    assert!(t.g.test_exerted(t.boo));

    let mut t = table_with(&db, &[song, song], &[], 2);
    quest_and_replay_the_song(&mut t);
    assert!(!t.g.is_settled(), "both Jukeboxes triggered: the bag asks for an order");
    let me = player(&t.g, 0);
    assert_eq!(count_of(&me["discard"], "One Jump Ahead"), 1, "only the other copy is left in the discard: {me}");
    assert_eq!(names(&me["deck"]).last().map(String::as_str), Some("One Jump Ahead"), "the song has already gone to the bottom");
    set_zones_from_outside(&db, &mut t.g);
    assert!(until_yes_no(&mut t.g), "the other One Jump Ahead is another card in the discard");
    let me = player(&t.g, 0);
    assert_eq!(count_of(&me["discard"], "One Jump Ahead"), 1, "{me}");
}
