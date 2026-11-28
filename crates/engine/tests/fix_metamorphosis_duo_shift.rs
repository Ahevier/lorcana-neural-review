//! Unit metamorphosis_duo_shift (KNOWN-ISSUES A33): a play instruction that allows shifting offers
//! the two-base Duo Shift and Combo Shift too. Rules references are to
//! references/rules-2026-10.txt.
//!
//! The rules: Duo Shift and Combo Shift "are Shift abilities and follow all rules for the Shift
//! keyword" (8.10.8). Duo Shift puts the card "on top of the two characters that each share one
//! of the names of this character" (8.10.8.3); Combo Shift "represents two separate Shift
//! abilities on the same card: Shift and Duo Shift", put "on top of a character you have in play
//! that shares one of the names on this card or ... on top of two characters you have in play that
//! each share one of the names on this card" (8.10.8.4). So an instruction to shift a card
//! (Metamorphosis: "Shift a character from your discard for free.") or to play it with its costs
//! paid (Dash Parr - Super Fast's FOLLOW ME!) offers every Shift the card has, the two-base ones
//! included. A card played "for free" ignores all costs (6.1.7). With two bases, one ready and one
//! exerted, the shifted character is exerted (8.10.4.2).
//!
//! Rust's play-instruction options (`pr_options`) dropped every two-base move, so Sulley & Boo -
//! Scare Buddies and Dash Parr & Violet Parr - Super Siblings shifted onto one base only, and
//! Mickey Mouse & Minnie Mouse - Adventuring Duo (Duo Shift only) couldn't be shifted from the
//! discard at all. Python (play_rules.py `_instruction_choices`, `variant_shift_targets`) offered
//! them.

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

/// Player `p`'s characters as "name underN", sorted: who is in play and how many cards are under
/// each (the summary's board line is "name|R/X|dry/new|dmg|at|underN|stats").
fn board_shape(g: &Game, p: usize) -> Vec<String> {
    let mut v: Vec<String> = names(&player(g, p)["board"])
        .iter()
        .map(|b| {
            let parts: Vec<&str> = b.split('|').collect();
            format!("{} {}", parts[0], parts[5])
        })
        .collect();
    v.sort();
    v
}

/// The board line of player `p`'s character `name` (the full summary line).
fn board_line(g: &Game, p: usize, name: &str) -> String {
    names(&player(g, p)["board"])
        .into_iter()
        .find(|b| b.split('|').next() == Some(name))
        .unwrap_or_else(|| panic!("{name} in play: {:?}", player(g, p)["board"]))
}

/// Each option of the pending play instruction (`Move::Choose(k)`), made on a copy and settled:
/// the option and player 0's board after it. Empty when no choice is pending.
fn choice_outcomes(g: &Game) -> Vec<(Move, Vec<String>)> {
    if g.is_settled() {
        return Vec::new();
    }
    g.legal()
        .as_slice()
        .iter()
        .copied()
        .filter(|m| matches!(m, Move::Choose(_)))
        .map(|m| {
            let mut h = g.clone();
            h.apply(m);
            settle(&mut h);
            (m, board_shape(&h, 0))
        })
        .collect()
}

fn shape(list: &[&str]) -> Vec<String> {
    let mut v: Vec<String> = list.iter().map(|s| s.to_string()).collect();
    v.sort();
    v
}

/// Metamorphosis: "Shift a character from your discard for free." Sulley & Boo - Scare Buddies:
/// "Combo Shift 4 ⬡ (You may pay 4 ⬡ to play this on top of one of your characters named Sulley,
/// one named Boo, or one of each.)" With Sulley - Strategic Scarer and Boo - Human Child in play,
/// the instruction offers both Shifts of the Combo Shift (8.10.8, 8.10.8.4): onto Sulley, onto
/// Boo, and onto both. Onto both, one character stays in play with both bases under it, and the
/// Shift is free (6.1.7): only Metamorphosis' 3 ⬡ is paid. Rust offered one base each.
#[test]
fn a33_metamorphosis_offers_the_combo_shift_onto_both_bases() {
    let db = db();
    let meta = card(&db, "Metamorphosis");
    let combo = card(&db, "Sulley & Boo - Scare Buddies");
    let sulley = card(&db, "Sulley - Strategic Scarer");
    let boo = card(&db, "Boo - Human Child");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[meta], &[]], 0);
    g.test_ink(0, 7);
    g.test_spawn(0, sulley, false, false).unwrap();
    g.test_spawn(0, boo, false, false).unwrap();
    g.test_discard(0, combo);
    play(&mut g, meta);
    let outcomes = choice_outcomes(&g);
    let boards: Vec<&Vec<String>> = outcomes.iter().map(|(_, b)| b).collect();
    let onto_sulley = shape(&["Boo - Human Child under0", "Sulley & Boo - Scare Buddies under1"]);
    let onto_boo = shape(&["Sulley - Strategic Scarer under0", "Sulley & Boo - Scare Buddies under1"]);
    let onto_both = shape(&["Sulley & Boo - Scare Buddies under2"]);
    assert!(boards.contains(&&onto_sulley), "onto Sulley: {boards:?}");
    assert!(boards.contains(&&onto_boo), "onto Boo: {boards:?}");
    assert!(boards.contains(&&onto_both), "onto both (8.10.8.4): {boards:?}");
    let (both, _) = outcomes.iter().find(|(_, b)| *b == onto_both).unwrap().clone();
    g.apply(both);
    settle(&mut g);
    assert_eq!(board_shape(&g, 0), onto_both);
    let me = player(&g, 0);
    assert_eq!(names(&me["discard"]), vec!["Metamorphosis".to_string()], "both bases are under it: {me}");
    assert_eq!(me["ready_ink"], 4, "Metamorphosis 3 ⬡, the Combo Shift free (6.1.7): {me}");
}

/// Mickey Mouse & Minnie Mouse - Adventuring Duo: "Duo Shift 0 ⬡ (You may pay 0 ⬡ to play this on
/// top of two of your characters, one named Mickey Mouse and one named Minnie Mouse.)" Its Duo
/// Shift is a Shift ability (8.10.8, 8.10.8.3), so Metamorphosis shifts it from the discard onto
/// Mickey Mouse - True Friend and Minnie Mouse - Spinning Skater. Rust offered nothing.
#[test]
fn a33_metamorphosis_offers_the_duo_shift() {
    let db = db();
    let meta = card(&db, "Metamorphosis");
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let minnie = card(&db, "Minnie Mouse - Spinning Skater");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[meta], &[]], 0);
    g.test_ink(0, 3);
    g.test_spawn(0, mickey, false, false).unwrap();
    g.test_spawn(0, minnie, false, false).unwrap();
    g.test_discard(0, duo);
    play(&mut g, meta);
    let onto_both = shape(&["Mickey Mouse & Minnie Mouse - Adventuring Duo under2"]);
    let boards: Vec<Vec<String>> = choice_outcomes(&g).into_iter().map(|(_, b)| b).collect();
    assert_eq!(boards, vec![onto_both.clone()], "the Duo Shift onto both (8.10.8.3) is the one option");
    settle(&mut g);
    assert_eq!(board_shape(&g, 0), onto_both);
    let me = player(&g, 0);
    assert_eq!(names(&me["discard"]), vec!["Metamorphosis".to_string()], "{me}");
    assert_eq!(me["ready_ink"], 0, "{me}");
}

/// Control (passes before and after the fix): with Sulley - Strategic Scarer in play and no Boo
/// (Mickey Mouse - True Friend shares no name with Sulley & Boo - Scare Buddies), Metamorphosis
/// offers the one-base Shift of the Combo Shift only (8.10.8.4), for free (6.1.7).
#[test]
fn a33_control_metamorphosis_one_base_combo_shift() {
    let db = db();
    let meta = card(&db, "Metamorphosis");
    let combo = card(&db, "Sulley & Boo - Scare Buddies");
    let sulley = card(&db, "Sulley - Strategic Scarer");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[meta], &[]], 0);
    g.test_ink(0, 7);
    g.test_spawn(0, sulley, false, false).unwrap();
    g.test_spawn(0, mickey, false, false).unwrap();
    g.test_discard(0, combo);
    play(&mut g, meta);
    let onto_sulley = shape(&["Mickey Mouse - True Friend under0", "Sulley & Boo - Scare Buddies under1"]);
    let boards: Vec<Vec<String>> = choice_outcomes(&g).into_iter().map(|(_, b)| b).collect();
    assert_eq!(boards, vec![onto_sulley.clone()], "onto Sulley only");
    settle(&mut g);
    assert_eq!(board_shape(&g, 0), onto_sulley);
    assert_eq!(player(&g, 0)["ready_ink"], 4, "the Shift is free (6.1.7)");
}

/// Dash Parr - Super Fast, FOLLOW ME!: "Whenever this character quests, you may reveal the top
/// card of your deck. If you do, you may play it. Otherwise, put it into your discard. (You pay
/// all costs.)" The revealed Dash Parr & Violet Parr - Super Siblings ("Combo Shift 6 ⬡ (You may
/// pay 6 ⬡ to play this on top of one of your characters named Dash Parr, one named Violet Parr,
/// or one of each.)") may be shifted onto Dash, onto Violet Parr - Force Field Practice, or onto
/// both (8.10.8, 8.10.8.4), paying the Combo Shift's 6 ⬡. Onto the exerted Dash (he quested) and
/// the ready Violet, the character is exerted (8.10.4.2). Rust offered one base each.
#[test]
fn a33_follow_me_offers_the_paid_combo_shift_onto_both_bases() {
    let db = db();
    let dash = card(&db, "Dash Parr - Super Fast");
    let violet = card(&db, "Violet Parr - Force Field Practice");
    let siblings = card(&db, "Dash Parr & Violet Parr - Super Siblings");
    let mut d0 = vec![siblings];
    d0.extend(deck_of(card(&db, "Hen Wen's Visions")));
    let d1 = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&d0, &d1], [&[], &[]], 0);
    g.test_ink(0, 6);
    let d = g.test_spawn(0, dash, false, false).unwrap();
    g.test_spawn(0, violet, false, false).unwrap();
    g.apply(Move::Quest(d));
    // FOLLOW ME! is accepted and the top card revealed, up to the choice of how to play it.
    for _ in 0..16 {
        let moves = g.legal().as_slice().to_vec();
        if g.is_settled() || moves.iter().filter(|m| matches!(m, Move::Choose(_))).count() >= 2 {
            break;
        }
        g.apply(moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]));
    }
    let outcomes = choice_outcomes(&g);
    let boards: Vec<&Vec<String>> = outcomes.iter().map(|(_, b)| b).collect();
    let onto_dash = shape(&["Violet Parr - Force Field Practice under0", "Dash Parr & Violet Parr - Super Siblings under1"]);
    let onto_violet = shape(&["Dash Parr - Super Fast under0", "Dash Parr & Violet Parr - Super Siblings under1"]);
    let onto_both = shape(&["Dash Parr & Violet Parr - Super Siblings under2"]);
    assert!(boards.contains(&&onto_dash), "onto Dash: {boards:?}");
    assert!(boards.contains(&&onto_violet), "onto Violet: {boards:?}");
    assert!(boards.contains(&&onto_both), "onto both (8.10.8.4): {boards:?}");
    let (both, _) = outcomes.iter().find(|(_, b)| *b == onto_both).unwrap().clone();
    g.apply(both);
    settle(&mut g);
    assert_eq!(board_shape(&g, 0), onto_both);
    let me = player(&g, 0);
    assert_eq!(me["ready_ink"], 0, "the Combo Shift's 6 ⬡ is paid: {me}");
    let line = board_line(&g, 0, "Dash Parr & Violet Parr - Super Siblings");
    assert_eq!(line.split('|').nth(1), Some("X"), "onto an exerted and a ready base it is exerted (8.10.4.2): {line}");
}
