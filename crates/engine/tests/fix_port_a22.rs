//! Unit port-A22 (known issue A22): "If a character was banished this turn" counts only a banished
//! character. Rules references are to references/rules-2026-10.txt; the card text governs (1.2.1) and
//! its current wording is official (1.1.5).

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

/// Cast Marching Off to Battle (paid) and return how many cards the hand gained by it.
fn march_draws(g: &mut Game, march: u16) -> i16 {
    let before = g.hand_len(0) as i16;
    play(g, march);
    settle(g);
    g.hand_len(0) as i16 - (before - 1)
}

/// Mother Gothel - Underhanded Schemer, SOMEBODY'S GOT TO USE IT: "If a character was banished this
/// turn, this character gets +2 ¤." Marching Off to Battle: "If a character was banished this turn,
/// draw 2 cards." The text asks about a character (1.2.1); an item or a location is not one (5.3.1,
/// 5.5.1, 5.6.1; the glossary's "banish/banished" names the three kinds of permanent separately). The
/// compiled history condition had no Character filter, so an item banished by Judy Hopps - Optimistic
/// Officer, or a location banished in a challenge, gave +2 ¤ and 2 cards. "A character" is
/// unrestricted: an opponent's banished character counts.
#[test]
fn pm4_a_banished_item_is_not_a_banished_character() {
    let db = db();
    let gothel = card(&db, "Mother Gothel - Underhanded Schemer");
    let judy = card(&db, "Judy Hopps - Optimistic Officer");
    let jukebox = card(&db, "Jukebox");
    let lab = card(&db, "The Great Illuminary - Abandoned Laboratory");
    let march = card(&db, "Marching Off to Battle");
    let raven = card(&db, "Diablo - Watchful Raven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    // An item: Judy Hopps - Optimistic Officer, DON'T CALL ME CUTE ("you may banish chosen item").
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[judy, march], &[]], 0);
    g.test_ink(0, 7);
    let m = g.test_spawn(0, gothel, false, false).unwrap();
    let j = g.test_spawn(1, jukebox, false, false).unwrap();
    play(&mut g, judy);
    drive(&mut g, &[Move::Choose(1), Move::Choose(j as u16)]);
    assert!(!g.test_in_play(j), "Judy banished the Jukebox");
    assert_eq!(g.test_strength(m), 2, "an item was banished, not a character");
    assert_eq!(march_draws(&mut g, march), 0, "Marching Off to Battle draws nothing");

    // A location: the Raven's 3 ¤ banish The Great Illuminary - Abandoned Laboratory (3 ⛉).
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[march], &[]], 0);
    g.test_ink(0, 4);
    let m = g.test_spawn(0, gothel, false, false).unwrap();
    let a = g.test_spawn(0, raven, false, false).unwrap();
    let l = g.test_spawn(1, lab, false, false).unwrap();
    g.apply(Move::Challenge { attacker: a, defender: l });
    settle(&mut g);
    assert!(!g.test_in_play(l), "the location was banished");
    assert_eq!(g.test_strength(m), 2, "a location was banished, not a character");
    assert_eq!(march_draws(&mut g, march), 0, "Marching Off to Battle draws nothing");

    // A character: the Raven banishes an exerted opposing Mother Gothel - Underhanded Schemer (1 ⛉).
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[march], &[]], 0);
    g.test_ink(0, 4);
    let m = g.test_spawn(0, gothel, false, false).unwrap();
    let a = g.test_spawn(0, raven, false, false).unwrap();
    let foe = g.test_spawn(1, gothel, true, false).unwrap();
    g.apply(Move::Challenge { attacker: a, defender: foe });
    settle(&mut g);
    assert!(!g.test_in_play(foe), "the opposing character was banished");
    assert_eq!(g.test_strength(m), 4, "a character was banished: +2 ¤");
    assert_eq!(march_draws(&mut g, march), 2, "a character was banished: draw 2 cards");
}
