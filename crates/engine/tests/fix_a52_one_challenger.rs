//! Unit a52_one_challenger (known issue A52): Prince Charming - Protector of the Realm's PROTECTIVE
//! PRESENCE, "Each turn, only one character can challenge."
//!
//! Rust matched the character that had challenged by its slot and card id, Python by its stack uid.
//! A card that has left play is a new card when it comes back (7.1.6), so a card that entered the slot
//! since is another character, though it may have the same card id: Rust let it challenge, Python
//! didn't. A card shifted onto the character keeps its entry into play (decision 21, the card it is
//! shifted onto doesn't leave play; 8.10.5): Python let the stack challenge again, Rust didn't, its
//! card id having changed. Whether the stack is still the character that challenged is the kind of
//! question B29 asks; both engines now follow B29's interim reading (a), the stack, through its one
//! switch (lab_exec.rs `stack_read`, Python expressions.SHIFTED_ONTO_SOURCE_IS_STACK). Rules
//! references are to references/rules-2026-10.txt.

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

/// Player 0's first turn with Stitch - Carefree Surfer (4/8) and Abuelita - Loving Grandmother
/// ready, and player 1's Prince Charming - Protector of the Realm (3/10) exerted: Stitch challenges
/// him and both survive. Returns (game, Stitch, Abuelita, Prince Charming).
fn after_stitch_challenged() -> (Game, u8, u8, u8) {
    let db = db();
    let stitch = card(&db, "Stitch - Carefree Surfer");
    let abuelita = card(&db, "Abuelita - Loving Grandmother");
    let prince = card(&db, "Prince Charming - Protector of the Realm");
    let deck = vec![card(&db, "Hen Wen's Visions"); 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let x = g.test_spawn(0, stitch, false, false).unwrap();
    let y = g.test_spawn(0, abuelita, false, false).unwrap();
    let p = g.test_spawn(1, prince, true, false).unwrap();
    g.apply(Move::Challenge { attacker: x, defender: p });
    settle(&mut g);
    assert!(g.test_in_play(x) && g.test_in_play(p), "both survive the challenge");
    (g, x, y, p)
}

/// Control: the character that challenged may challenge again once readied; another may not.
#[test]
fn the_character_that_challenged_may_challenge_again() {
    let (mut g, x, y, p) = after_stitch_challenged();
    g.test_ready(x);
    let c = challenges(&g);
    assert!(c.contains(&(x, p)), "{c:?}");
    assert!(!c.iter().any(|&(a, _)| a == y), "another character can't: {c:?}");
}

/// A card that entered the slot after the character that challenged left play is another
/// character (7.1.6), though it is another copy of the same card in the same slot.
#[test]
fn a_card_that_entered_the_challengers_slot_is_another_character() {
    let db = db();
    let stitch = card(&db, "Stitch - Carefree Surfer");
    let (mut g, x, _, _) = after_stitch_challenged();
    g.test_banish(x);
    settle(&mut g);
    let x2 = g.test_spawn(0, stitch, false, false).unwrap();
    assert_eq!(x2, x, "the same slot");
    assert_eq!(challenges(&g), vec![], "a new card is another character");
}

/// A card shifted onto the character that challenged keeps its entry into play (decision 21,
/// 8.10.5). With B29's interim reading (a) the stack is still the character that challenged, so it
/// may challenge again, and another character still may not.
#[test]
fn a_card_shifted_onto_the_challenger_is_still_that_character() {
    let db = db();
    let rock_star = card(&db, "Stitch - Rock Star");
    let (mut g, x, y, p) = after_stitch_challenged();
    g.test_shift_onto(0, rock_star, x);
    settle(&mut g);
    g.test_ready(x);
    assert_eq!(g.test_card_at(x), Some(rock_star), "the stack's top card");
    let c = challenges(&g);
    assert!(c.contains(&(x, p)), "the stack is the character that challenged: {c:?}");
    assert!(!c.iter().any(|&(a, _)| a == y), "another character still can't: {c:?}");
}

/// Mickey Mouse & Minnie Mouse - Adventuring Duo (Duo Shift) onto Minnie Mouse - Spinning Skater
/// and Mickey Mouse - True Friend after True Friend challenged; the stack enters exerted (8.10.4.2)
/// and is readied. `friend_second`: True Friend is in the higher slot, the second base, whose slot
/// the merged stack leaves empty. Found by the review: Rust offered one Duo move per pair, so before
/// the merge alias the stack's answer depended on the slot True Friend happened to be in. Returns
/// (game, stack, the second Thomas, True Friend's old slot).
fn duo_after_challenge(friend_second: bool) -> (Game, u8, u8, u8) {
    let db = db();
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let skater_c = card(&db, "Minnie Mouse - Spinning Skater");
    let friend_c = card(&db, "Mickey Mouse - True Friend");
    let prince = card(&db, "Prince Charming - Protector of the Realm");
    let thomas = card(&db, "Thomas - Wide-Eyed Recruit");
    let deck = vec![card(&db, "Hen Wen's Visions"); 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[duo], &[]], 0);
    let (skater, friend) = if friend_second {
        let s = g.test_spawn(0, skater_c, false, false).unwrap();
        (s, g.test_spawn(0, friend_c, false, false).unwrap())
    } else {
        let f = g.test_spawn(0, friend_c, false, false).unwrap();
        (g.test_spawn(0, skater_c, false, false).unwrap(), f)
    };
    assert_eq!(friend > skater, friend_second);
    g.test_spawn(1, prince, false, false).unwrap();
    let t1 = g.test_spawn(1, thomas, true, false).unwrap();
    let t2 = g.test_spawn(1, thomas, true, false).unwrap();
    g.apply(Move::Challenge { attacker: friend, defender: t1 });
    settle(&mut g);
    assert!(g.test_in_play(friend));
    assert!(!challenges(&g).iter().any(|&(a, _)| a == skater), "Skater can't: True Friend challenged");
    let duo_moves: Vec<Move> =
        g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Play { how: How::Duo { .. }, .. })).collect();
    assert_eq!(duo_moves.len(), 1, "{duo_moves:?}");
    g.apply(duo_moves[0]);
    settle(&mut g);
    let stack = friend.min(skater);
    assert_eq!(g.test_card_at(stack), Some(duo), "the Duo on top, in the first base's slot");
    assert!(!g.test_in_play(friend.max(skater)), "the second base's slot is empty");
    g.test_ready(stack);
    (g, stack, t2, friend)
}

/// The merged stack is the character that challenged in either stacking order (reading (a)):
/// True Friend as the first base keeps his slot and entry; as the second base his "challenges" row
/// follows him into the stack (`merged_entry`), as Python's does through `uid_aliases`.
#[test]
fn a_duo_or_combo_stack_is_the_challenger_in_either_base_order() {
    for friend_second in [false, true] {
        let (g, stack, t2, _) = duo_after_challenge(friend_second);
        let c = challenges(&g);
        assert!(c.contains(&(stack, t2)), "True Friend the {} base: {c:?}", if friend_second { "second" } else { "first" });
        assert!(g.test_one_challenger_blocks_with(stack, false), "reading (b): the Duo on top is another card");
    }
}

/// Reading (b) asks for the physical card that challenged, still on top (`Hist::name`), not its card
/// id: Stitch - Rock Star shifted onto a Stitch - Rock Star that challenged is another card (6.1.6),
/// though the same card id. Reading (a) lets the stack challenge; an unshifted challenger may under
/// either reading.
#[test]
fn reading_b_asks_for_the_physical_card_that_challenged() {
    let db = db();
    let rock = card(&db, "Stitch - Rock Star");
    let abuelita = card(&db, "Abuelita - Loving Grandmother");
    let prince = card(&db, "Prince Charming - Protector of the Realm");
    let thomas = card(&db, "Thomas - Wide-Eyed Recruit");
    let deck = vec![card(&db, "Hen Wen's Visions"); 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let x = g.test_spawn(0, rock, false, false).unwrap();
    let y = g.test_spawn(0, abuelita, false, false).unwrap();
    g.test_spawn(1, prince, false, false).unwrap();
    let t1 = g.test_spawn(1, thomas, true, false).unwrap();
    g.test_spawn(1, thomas, true, false).unwrap();
    g.apply(Move::Challenge { attacker: x, defender: t1 });
    settle(&mut g);
    g.test_ready(x);
    for stack in [true, false] {
        assert!(!g.test_one_challenger_blocks_with(x, stack), "unshifted, reading {}", if stack { "(a)" } else { "(b)" });
        assert!(g.test_one_challenger_blocks_with(y, stack), "another character");
    }
    g.test_shift_onto(0, rock, x);
    settle(&mut g);
    g.test_ready(x);
    assert_eq!(g.test_card_at(x), Some(rock), "a copy of the same card on top");
    assert!(!g.test_one_challenger_blocks_with(x, true), "reading (a): the stack");
    assert!(g.test_one_challenger_blocks_with(x, false), "reading (b): another card");
}
