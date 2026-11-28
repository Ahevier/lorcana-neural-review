//! Unit port-A02 (issues A02 and A03): "same name" and "different name" conditions on the card just
//! played compare names (rules 5.2.6, 5.2.6.1), checked as the ability resolves (6.2.4). Rules
//! references are to references/rules-2026-10.txt; card text is the cards' current text (1.1.5).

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

/// "Same name" and "different name" conditions on the card just played, checked as the ability
/// resolves (6.2.4) on names, never versions (5.2.6: "The whole character or location name must be
/// the same"; 5.2.6.1: the specified name "must exactly match one of the names on the card").
/// Spyglass Hat, HAT COUTURE ("Whenever you play this or another item, if the item you played has a
/// different name than each other item you have in play, you may put a card from your hand into
/// your inkwell facedown and exerted.") and Ariel - Collector of Oddities, ONE OF A KIND
/// ("Whenever you play an item, if the item you played has a different name than each other item
/// you have in play, draw a card.") always happened in Rust (`Pred::UniqueName => true`, A02), and
/// Jukebox, ON REPEAT ("… whenever you play a song, if it has the same name as another card in
/// your discard, you may ready chosen character. …") never did (`Pred::NameInDiscard => false`,
/// A03). Python: predicate_rules.py `pr_unique_event_name`, `pr_event_name_in_discard`. The
/// branch's test (audit-card-names efcc3fe) with its parts reordered, so that its first failure on
/// main is A02's; `jukebox_on_repeat_…` below shows A03's.
#[test]
fn same_name_and_different_name_conditions_compare_names() {
    let db = db();
    let jukebox = card(&db, "Jukebox");
    let song = card(&db, "One Jump Ahead");
    let hat = card(&db, "Spyglass Hat");
    let ariel = card(&db, "Ariel - Collector of Oddities");
    let boo = card(&db, "Boo - Human Child");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    // Spyglass Hat: a second Spyglass Hat has the name of the one in play, so neither hat's ability
    // does anything; next to another item, the new hat puts a card into the inkwell.
    for (in_play, inked) in [(hat, false), (jukebox, true)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[hat, filler], &[]], 0);
        g.test_ink(0, 5);
        g.test_spawn(0, in_play, false, false).unwrap();
        play(&mut g, hat);
        settle(&mut g);
        assert_eq!(player(&g, 0)["ink"].as_i64().unwrap(), if inked { 6 } else { 5 }, "next to {in_play}");
    }
    // Ariel - Collector of Oddities draws for a Detective's Badge next to a Jukebox, not for a
    // second Jukebox.
    let badge = card(&db, "Detective's Badge");
    for (played, draws) in [(badge, 1), (jukebox, 0)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[played], &[]], 0);
        g.test_ink(0, 5);
        g.test_spawn(0, ariel, false, false).unwrap();
        g.test_spawn(0, jukebox, false, false).unwrap();
        play(&mut g, played);
        settle(&mut g);
        assert_eq!(g.hand_len(0), draws, "playing {played}");
    }
    // Jukebox: with another One Jump Ahead in the discard, playing one lets Jukebox ready Boo; with
    // only another card there (or none), nothing happens.
    for (in_discard, readied) in [(Some(song), true), (Some(filler), false), (None, false)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
        g.test_ink(0, 5);
        if let Some(c) = in_discard {
            g.test_discard(0, c);
        }
        g.test_spawn(0, jukebox, false, false).unwrap();
        let b = g.test_spawn(0, boo, true, false).unwrap();
        play(&mut g, song);
        settle(&mut g);
        assert_eq!(!g.test_exerted(b), readied, "discard {in_discard:?}");
    }
}

/// Jukebox, ON REPEAT: "Once during your turn, whenever you play a song, if it has the same name as
/// another card in your discard, you may ready chosen character. If you do, they can't quest for
/// the rest of this turn." The "if" is checked as the ability resolves (6.2.4), after the song has
/// resolved and gone to the discard (5.4.1.2), where it is not "another" card (6.1.6), so the
/// condition needs a second card with the song's name (5.2.6, 5.2.6.1). A false "if" and a
/// declined "may" leave the ability resolved with no effect (6.2.4, 6.1.4), so not fully resolved
/// (6.1.1), and its once isn't used (6.1.13.2: it "checks to see if it has fully resolved
/// previously"); after it has fully resolved, a later song that turn gets nothing. Rust's stub
/// (`Pred::NameInDiscard => false`) never offers the ready.
#[test]
fn jukebox_on_repeat_readies_once_when_another_copy_of_the_song_is_in_the_discard() {
    let db = db();
    let jukebox = card(&db, "Jukebox");
    let song = card(&db, "One Jump Ahead");
    let boo = card(&db, "Boo - Human Child");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song, song, song, song], &[]], 0);
    g.test_ink(0, 8);
    g.test_spawn(0, jukebox, false, false).unwrap();
    let b = g.test_spawn(0, boo, true, false).unwrap();
    let x = g.test_spawn(0, boo, true, false).unwrap();
    let q = g.test_spawn(0, boo, false, false).unwrap();

    // First song, empty discard: when ON REPEAT resolves the only One Jump Ahead in the discard is
    // the song itself, not "another card". Nothing is offered, and the once isn't used.
    play(&mut g, song);
    assert!(!until_yes_no(&mut g), "the song itself is not another card in the discard");
    assert!(g.test_exerted(b) && g.test_exerted(x));

    // Second song: after it resolves the discard holds it and the first One Jump Ahead, another
    // card with its name. The ready is offered; declining it uses nothing.
    play(&mut g, song);
    assert!(until_yes_no(&mut g), "Jukebox's ON REPEAT offers the ready: another One Jump Ahead is in the discard");
    g.apply(Move::Decline);
    settle(&mut g);
    assert!(g.test_exerted(b) && g.test_exerted(x), "declined: nothing readied");

    // Third song: the declined "may" didn't fully resolve the ability, so it is offered again.
    // Ready Boo: he is ready, and can't quest for the rest of this turn (a ready, dry Boo that
    // wasn't readied by it still can).
    play(&mut g, song);
    assert!(until_yes_no(&mut g), "a declined \"may\" doesn't use the once");
    g.apply(Move::Choose(1));
    assert!(g.legal().as_slice().contains(&Move::Choose(b as u16)), "Boo can be chosen: {:?}", g.legal().as_slice());
    g.apply(Move::Choose(b as u16));
    settle(&mut g);
    assert!(!g.test_exerted(b), "the chosen character is readied");
    let moves = g.legal().as_slice().to_vec();
    assert!(!moves.contains(&Move::Quest(b)), "they can't quest for the rest of this turn");
    assert!(moves.contains(&Move::Quest(q)), "another ready, dry character can quest");

    // Fourth song: the condition holds, but ON REPEAT has fully resolved this turn: nothing.
    play(&mut g, song);
    assert!(!until_yes_no(&mut g), "once during your turn: used up by the full resolution");
    assert!(g.test_exerted(x), "nothing readied by the fourth song");
}
