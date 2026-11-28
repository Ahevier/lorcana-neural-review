//! Unit a46_temporary_return_subject (known issue A46): "them" is the returned Temporary Shift card,
//! never the card its return uncovers. Rules references are to references/rules-2026-10.txt; card
//! text is the cards' current text (rule 1.1.5).
//!
//! Mirabel Madrigal - Family Guardian, MIRACULOUS PROTECTION: "Whenever you remove damage from one
//! of your characters, you may ready them. If you do, they can't quest or challenge for the rest of
//! this turn." "Them" is the character the damage was removed from (6.1.11). Temporary Shift (8.10.8.5)
//! ends: "At the end of your turn, if this card is in play, remove all damage from it and return only
//! that card to your hand." The character is the Temporary card on top of its stack: the card under it
//! isn't in play (5.1.1.5, 5.1.1.8), so it was never the damaged character. Once the Temporary card is
//! in the hand it is a new card (7.1.6), so "ready them" looks for a card that isn't in play and does
//! nothing (6.1.11.1). Rust's `ref: event_subject` (lab_exec.rs `event_subject`) checked only that the
//! slot held the same `Perm::seq`, which the uncovered card keeps, so the card under the returned one
//! was readied and restricted. It now also checks the event's card itself, by its name: still in the
//! stack, on top or covered by a Shift since. A Shift onto the event's card keeps it in the stack and
//! the subject with it (8.10.5); only the card leaving its stack ends it. The same physical card
//! played back onto the stack since is a new card (7.1.6): its name is new, so it isn't "them".
//!
//! Copies of one Temporary card in one stack each have their own return (6.2.7.2), and the player
//! picks which resolves first (7.7.4.2). A covered copy returns from the middle of the stack and the
//! damage removed is the top character's (the official Attack of the Vine ruling, 1.1.4), so with
//! the covered copy's return first, "them" is the copy on top, which stays in play. Rust's returns of
//! two copies were identical and always took the top copy, so that order couldn't be played.

use lorcana_engine::*;
use serde_json::Value;

const GUARDIAN: &str = "Mirabel Madrigal - Family Guardian";
const VOCALIST: &str = "Meilin Lee - Lead Vocalist"; // cost 1, Red Panda, no triggered ability
const POPULAR: &str = "Meilin Lee - Popular Red Panda"; // Temporary Shift 3
const SUN_YEE: &str = "Sun Yee - Red Panda Spirit"; // Temporary Red Panda Shift 2
const WISE: &str = "Grandma Wu - Wise Grandmother"; // cost 3, Red Panda
const FIERCE: &str = "Grandma Wu - Fierce Red Panda"; // Temporary Shift 4
const PROUD: &str = "Ming Lee - Proud Parent"; // cost 3
const GIANT: &str = "Ming Lee - Giant Red Panda"; // Temporary Shift 7
const PAIR: &str = "Rapunzel & Flynn Rider - Unlikely Pair"; // Shift 3, CLEVER SWAP, FRESH START
const CASA: &str = "Casa Madrigal - Courtyard"; // location, move cost 1, HEALING HOME
const MEEKO: &str = "Meeko - Skittish Scrounger"; // cost 1, BOTTOMLESS PIT
const FILLER: &str = "Hen Wen's Visions";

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

/// Resolve what is pending, saying yes to every "you may" and otherwise taking the first legal move.
/// Returns how many "you may" were accepted.
fn settle_accepting(g: &mut Game) -> usize {
    let mut accepted = 0;
    for _ in 0..64 {
        if g.is_settled() {
            return accepted;
        }
        let moves = g.legal().as_slice().to_vec();
        if moves == [Move::Choose(1), Move::Decline] {
            accepted += 1;
            g.apply(Move::Choose(1));
        } else {
            g.apply(moves[0]);
        }
    }
    panic!("did not settle");
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn names(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

fn hand(g: &Game) -> Vec<String> {
    names(&player(g, 0)["hand"])
}

fn sorted(cards: &[&str]) -> Vec<String> {
    let mut v: Vec<String> = cards.iter().map(|c| c.to_string()).collect();
    v.sort();
    v
}

/// Shift `card` from the hand onto the character in `onto` (Temporary Shift included).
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

/// The bag choices player 0 has now (7.7.4.2): every legal move is a `Choose` of a bag item.
fn bag_choices(g: &Game) -> Vec<Move> {
    assert!(!g.is_settled() && g.to_move() == 0, "expected a bag choice");
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.iter().all(|m| matches!(m, Move::Choose(_))), "expected a bag choice, got {moves:?}");
    moves
}

/// The one bag choice for which `pick` holds once it is made (each is tried on a copy).
fn bag_choice_where(g: &Game, what: &str, pick: impl Fn(&Game) -> bool) -> Move {
    let found: Vec<Move> = bag_choices(g)
        .into_iter()
        .filter(|&m| {
            let mut h = g.clone();
            h.apply(m);
            pick(&h)
        })
        .collect();
    assert_eq!(found.len(), 1, "exactly one bag choice is {what}: {found:?}");
    found[0]
}

/// MIRACULOUS PROTECTION in the bag: choosing it asks "you may ready them" while the other ability
/// waiting (a Temporary Shift return) hasn't resolved (`waiting` still holds).
fn miraculous_protection(g: &Game, waiting: impl Fn(&Game) -> bool) -> Move {
    bag_choice_where(g, "MIRACULOUS PROTECTION", |h| h.legal().as_slice() == [Move::Choose(1), Move::Decline] && waiting(h))
}

/// Player 0 has Mirabel Madrigal - Family Guardian in play and an exerted `base`; `temp` (a
/// Temporary Shift card) is shifted onto it and enters exerted (8.10.2). Returns the stack's slot.
fn temporary_on_exerted(db: &std::sync::Arc<CardDb>, temp: &str, base: &str, ink: u8, hand: &[&str]) -> (Game, u8) {
    let deck = deck_of(card(db, FILLER));
    let hand: Vec<u16> = hand.iter().map(|n| card(db, n)).collect();
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
    g.test_ink(0, ink);
    g.test_spawn(0, card(db, GUARDIAN), false, false).unwrap();
    let b = g.test_spawn(0, card(db, base), true, false).unwrap();
    shift_onto(&mut g, card(db, temp), b);
    settle(&mut g);
    assert_eq!(g.test_card_at(b), Some(card(db, temp)));
    assert!(g.test_exerted(b), "shifted onto an exerted character, {temp} enters exerted (8.10.2)");
    (g, b)
}

/// Each Core Temporary Shift card, damaged on an exerted character, returns at the end of the turn
/// (8.10.8.5). Removing its damage triggers MIRACULOUS PROTECTION (a removal by its player, 1.9.2.3),
/// and the player says yes. "Them" is the returned card, now a new card in the hand (7.1.6), so
/// nothing is readied (6.1.11, 6.1.11.1); the card it uncovers wasn't the damaged character (5.1.1.5,
/// 5.1.1.8) and stays exerted. With nothing readied, "If you do" doesn't follow (6.1.5.1): nothing is
/// restricted either. Two spare stacks' returns keep the bag open, so the stack is looked at as
/// MIRACULOUS PROTECTION left it, before the turn ends. Rust readied it (and restricted it) for every
/// one of the four.
#[test]
fn mirabel_readies_nothing_once_the_temporary_card_has_returned() {
    let db = db();
    for (temp, base, ink) in [(POPULAR, VOCALIST, 3), (SUN_YEE, VOCALIST, 2), (FIERCE, WISE, 4), (GIANT, PROUD, 7)] {
        let base_card = card(&db, base);
        let (mut g, b) = temporary_on_exerted(&db, temp, base, ink + 2 + 2, &[temp, SUN_YEE, SUN_YEE]);
        spare_return(&mut g, &db);
        spare_return(&mut g, &db);
        assert!(hand(&g).is_empty());
        g.test_damage(b, 2);
        g.apply(Move::EndTurn);
        let returns = bag_choice_where(&g, &format!("{temp}'s return"), |h| h.test_card_at(b) == Some(base_card));
        g.apply(returns);
        assert_eq!(hand(&g), sorted(&[temp]), "only {temp} returned to the hand (8.10.8.5)");
        assert_eq!(g.test_damage_of(b), 0, "{temp}'s return removed the damage");
        let mp = miraculous_protection(&g, |h| hand(h) == sorted(&[temp]));
        g.apply(mp);
        g.apply(Move::Choose(1));
        assert_eq!(bag_choices(&g).len(), 2, "{temp}: the spare stacks' returns still wait");
        assert_eq!(g.test_card_at(b), Some(base_card), "{base} stays in play");
        assert!(g.test_exerted(b), "{temp}: 'ready them' found no card in play (6.1.11.1); {base} wasn't them and stays exerted");
        assert_eq!(g.test_cant_quest_or_challenge(b), (false, false), "{temp}: nor restricted (6.1.5.1)");
        settle(&mut g);
        assert_eq!(g.to_move(), 1, "{temp}: player 0's turn ended");
        assert_eq!(hand(&g), sorted(&[temp, SUN_YEE, SUN_YEE]), "every Temporary card returned");
        assert_eq!(g.test_card_at(b), Some(base_card));
        assert!(g.test_exerted(b), "{temp}: {base} stays exerted");
    }
}

/// A damaged Meilin Lee - Popular Red Panda Temporary-shifted onto an exerted Meilin Lee - Lead
/// Vocalist; Meeko - Skittish Scrounger is exerted and Rapunzel & Flynn Rider - Unlikely Pair is in
/// play, with 3 ink left. At the end of the turn: (1) Popular Red Panda's return removes its damage,
/// so MIRACULOUS PROTECTION waits, and sends it to the hand (8.10.8.5); (2) BOTTOMLESS PIT ("choose
/// and discard a card or banish him") discards it; (3) FRESH START ("During your turn, whenever you
/// discard a character card, you may play that character from your discard") plays it with
/// Temporary Shift back onto Lead Vocalist, where it enters exerted (8.10.2). The physical card is on
/// top of the same stack again, but it went from play to the hand to the discard to play: each zone
/// change made it a new card (7.1.6), so it isn't the card the damage was removed from, and "ready
/// them" fails although that physical card is back (6.1.11.1). MIRACULOUS PROTECTION readies nothing,
/// and "If you do" doesn't follow (6.1.5.1). Rust's check by the card's name already did this (the
/// card played back has a new name); Python's check by the physical card readied and restricted it.
/// This pins that both engines agree. Nothing here depends on when the replayed card's own return
/// comes.
#[test]
fn the_same_card_played_back_onto_the_stack_is_not_them() {
    let db = db();
    let (popular, vocalist) = (card(&db, POPULAR), card(&db, VOCALIST));
    let (mut g, o) = temporary_on_exerted(&db, POPULAR, VOCALIST, 3 + 2 + 2 + 3, &[POPULAR, SUN_YEE, SUN_YEE]);
    let first = g.test_top_name(o);
    spare_return(&mut g, &db);
    spare_return(&mut g, &db);
    g.test_spawn(0, card(&db, MEEKO), true, false).unwrap();
    g.test_spawn(0, card(&db, PAIR), false, false).unwrap();
    assert!(hand(&g).is_empty());
    g.test_damage(o, 2);
    g.apply(Move::EndTurn);
    // (1) Popular Red Panda's return: its damage is removed, and MIRACULOUS PROTECTION waits.
    let returns = bag_choice_where(&g, "Popular Red Panda's return", |h| h.test_card_at(o) == Some(vocalist));
    g.apply(returns);
    assert_eq!(hand(&g), sorted(&[POPULAR]), "Popular Red Panda returned to the hand (8.10.8.5)");
    assert_eq!(g.test_damage_of(o), 0);
    assert!(g.test_exerted(o));
    // (2) BOTTOMLESS PIT asks for the card to discard (declining banishes Meeko).
    let pit = bag_choice_where(&g, "BOTTOMLESS PIT", |h| h.legal().as_slice() == [Move::Choose(0), Move::Decline] && hand(h) == sorted(&[POPULAR]));
    g.apply(pit);
    g.apply(Move::Choose(0));
    assert!(hand(&g).is_empty(), "BOTTOMLESS PIT discarded Popular Red Panda");
    assert_eq!(names(&player(&g, 0)["discard"]), sorted(&[POPULAR]));
    // (3) FRESH START: yes, and play it with Temporary Shift back onto Lead Vocalist (the only way 3 ink allows).
    let accept_then = |h: &Game, check: &dyn Fn(&Game) -> bool| {
        let mut h = h.clone();
        if h.legal().as_slice() != [Move::Choose(1), Move::Decline] {
            return false;
        }
        h.apply(Move::Choose(1));
        check(&h)
    };
    let fresh = bag_choice_where(&g, "FRESH START", |h| accept_then(h, &|h| h.legal().as_slice() == [Move::Choose(0)]));
    g.apply(fresh);
    g.apply(Move::Choose(1));
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0)], "FRESH START plays it onto the Lead Vocalist stack");
    g.apply(Move::Choose(0));
    assert_eq!(g.test_card_at(o), Some(popular), "the same physical card is on top of Lead Vocalist again");
    assert_ne!(g.test_top_name(o), first, "it is a new card (7.1.6)");
    assert_eq!(under_count(&g, &db, o), 1, "only Lead Vocalist is under it");
    assert!(g.test_exerted(o), "shifted onto the exerted Lead Vocalist, it enters exerted (8.10.2)");
    assert!(names(&player(&g, 0)["discard"]).is_empty());
    // (4) MIRACULOUS PROTECTION: yes, ready them.
    let mp = miraculous_protection(&g, |h| h.test_card_at(o) == Some(popular));
    g.apply(mp);
    g.apply(Move::Choose(1));
    assert!(bag_choices(&g).len() >= 2, "the spare stacks' returns still wait: the turn hasn't ended");
    assert_eq!(g.test_card_at(o), Some(popular));
    assert!(g.test_exerted(o), "Popular Red Panda, played back, is a new card (7.1.6, 6.1.11.1): not them, not readied");
    assert_eq!(g.test_cant_quest_or_challenge(o), (false, false), "nor restricted (6.1.5.1)");
}

/// A second stack of player 0's, apart from the one a test watches: Sun Yee - Red Panda Spirit
/// (Temporary Red Panda Shift 2; one more in the hand and 2 more ink) shifted onto a ready Meilin Lee
/// - Lead Vocalist. Its own return waits in the bag at the end of the turn too (8.10.8.5) and removes
/// no damage. Rust resolves a player's last waiting ability at once, so without it the watched
/// stack's last return would follow MIRACULOUS PROTECTION inside the same move; with it the bag
/// still holds two abilities and asks which resolves (7.7.4.2), and the watched stack can be looked
/// at as MIRACULOUS PROTECTION left it.
fn spare_return(g: &mut Game, db: &CardDb) -> u8 {
    let v = g.test_spawn(0, card(db, VOCALIST), false, false).unwrap();
    shift_onto(g, card(db, SUN_YEE), v);
    settle(g);
    assert_eq!(g.test_card_at(v), Some(card(db, SUN_YEE)));
    v
}

/// Two Grandma Wu - Fierce Red Panda Temporary-shifted onto one exerted Grandma Wu - Wise Grandmother
/// (the second onto the first), the stack damaged. The player resolves the top copy's return first
/// (7.7.4.2): it removes that copy's damage and sends it to the hand (8.10.8.5); MIRACULOUS
/// PROTECTION resolves before the second return, while the other Fierce Red Panda is on top. That
/// copy is another card, not the one the damage was removed from (6.1.11, 6.1.11.1, 7.1.6), so
/// nothing is readied or restricted, and Wise Grandmother stays exerted after the second return.
/// Copies of one card share everything a slot holds, so this needs the card itself (`test_top_name`
/// tells the copies apart).
#[test]
fn the_copy_left_on_top_is_not_them() {
    let db = db();
    let (fierce, wise) = (card(&db, FIERCE), card(&db, WISE));
    let (mut g, w) = temporary_on_exerted(&db, FIERCE, WISE, 8 + 2, &[FIERCE, FIERCE, SUN_YEE]);
    let lower = g.test_top_name(w);
    shift_onto(&mut g, fierce, w);
    settle(&mut g);
    assert_eq!(g.test_card_at(w), Some(fierce));
    assert_ne!(g.test_top_name(w), lower, "the second copy is another card");
    spare_return(&mut g, &db);
    assert!(hand(&g).is_empty());
    g.test_damage(w, 2);
    g.apply(Move::EndTurn);
    // The top copy's return: after it, the first copy is the top card again.
    let top_returns = bag_choices(&g)
        .into_iter()
        .find(|&m| {
            let mut h = g.clone();
            h.apply(m);
            hand(&h) == sorted(&[FIERCE]) && h.test_top_name(w) == lower
        })
        .expect("a bag choice is the top copy's return");
    g.apply(top_returns);
    assert_eq!(hand(&g), sorted(&[FIERCE]), "the top copy's return sent it to the hand");
    assert_eq!(g.test_card_at(w), Some(fierce), "the other copy is on top again");
    assert_eq!(g.test_top_name(w), lower);
    assert_eq!(g.test_damage_of(w), 0);
    let mp = miraculous_protection(&g, |h| hand(h) == sorted(&[FIERCE]));
    g.apply(mp);
    g.apply(Move::Choose(1));
    assert_eq!(bag_choices(&g).len(), 2, "the other copy's return and the spare stack's still wait");
    assert_eq!(g.test_top_name(w), lower);
    assert!(g.test_exerted(w), "the Fierce Red Panda on top now isn't them: nothing is readied");
    assert_eq!(g.test_cant_quest_or_challenge(w), (false, false), "nor restricted (6.1.5.1)");
    settle(&mut g);
    assert_eq!(g.to_move(), 1, "player 0's turn ended");
    assert_eq!(hand(&g), sorted(&[FIERCE, FIERCE, SUN_YEE]), "every Temporary card returned");
    assert_eq!(g.test_card_at(w), Some(wise));
    assert!(g.test_exerted(w), "Wise Grandmother stays exerted");
}

/// The same stack, but the player resolves the covered copy's return first (7.7.4.2): each copy's
/// Temporary Shift play created its own return (6.2.7.2). The covered copy returns from the middle
/// of the stack, and the damage removed is the top character's (the official Attack of the Vine
/// ruling, 1.1.4; 8.10.8.5): the copy on top, which stays in play. So "them" is that copy (6.1.11):
/// MIRACULOUS PROTECTION readies it, and it can't quest or challenge for the rest of this turn
/// (6.1.5.1). Rust's returns of the two copies were identical and both took the top copy, so this
/// order couldn't be played (on main no bag choice returns the covered copy).
#[test]
fn the_covered_copy_returning_first_leaves_them_on_top() {
    let db = db();
    let (fierce, wise) = (card(&db, FIERCE), card(&db, WISE));
    let (mut g, w) = temporary_on_exerted(&db, FIERCE, WISE, 8 + 2, &[FIERCE, FIERCE, SUN_YEE]);
    let lower = g.test_top_name(w);
    shift_onto(&mut g, fierce, w);
    settle(&mut g);
    let upper = g.test_top_name(w);
    assert_ne!(upper, lower, "the second copy is another card");
    spare_return(&mut g, &db);
    g.test_damage(w, 2);
    g.apply(Move::EndTurn);
    assert_eq!(bag_choices(&g).len(), 3, "three returns wait, one per Temporary Shift play (6.2.7.2)");
    let covered_returns =
        bag_choice_where(&g, "the covered copy's return", |h| hand(h) == sorted(&[FIERCE]) && h.test_top_name(w) == upper);
    g.apply(covered_returns);
    assert_eq!(hand(&g), sorted(&[FIERCE]), "the covered copy went to the hand");
    assert_eq!(g.test_card_at(w), Some(fierce), "the copy on top stays in play");
    assert_eq!(g.test_top_name(w), upper);
    assert_eq!(under_count(&g, &db, w), 1, "only Wise Grandmother is under it now");
    assert_eq!(g.test_damage_of(w), 0, "the top character's damage was removed (1.1.4)");
    let mp = miraculous_protection(&g, |h| hand(h) == sorted(&[FIERCE]) && h.test_top_name(w) == upper);
    g.apply(mp);
    g.apply(Move::Choose(1));
    assert_eq!(bag_choices(&g).len(), 2, "the top copy's return and the spare stack's still wait");
    assert_eq!(g.test_top_name(w), upper);
    assert!(!g.test_exerted(w), "the copy on top, still in play, is them and is readied");
    assert_eq!(g.test_cant_quest_or_challenge(w), (true, true), "and can't quest or challenge for the rest of this turn (6.1.5.1)");
    settle(&mut g);
    assert_eq!(g.to_move(), 1, "player 0's turn ended");
    assert_eq!(hand(&g), sorted(&[FIERCE, FIERCE, SUN_YEE]), "the top copy's return followed: every Temporary card returned");
    assert_eq!(g.test_card_at(w), Some(wise));
}

/// Each return is its own card's (8.10.8.5: "return only that card"; 6.2.7.2: each Temporary
/// Shift play created its own), wherever that card is in the stack as the return resolves. Two
/// Grandma Wu - Fierce Red Panda Temporary-shifted onto Grandma Wu - Wise Grandmother; Meeko -
/// Skittish Scrounger is exerted and Rapunzel & Flynn Rider - Unlikely Pair is in play. At the end
/// of the turn BOTTOMLESS PIT ("choose and discard a card or banish him") discards a third Fierce
/// Red Panda, and FRESH START ("During your turn, whenever you discard a character card, you may
/// play that character from your discard") plays it with Temporary Shift onto the stack, on top of
/// the other two, while their returns wait in the bag. Each of those returns takes its own copy,
/// now from the middle of the stack (the official Attack of the Vine ruling, 1.1.4), and the third
/// copy stays on top. Rust's returns took the first copy of the card with a return waiting, the
/// top one first, so a return took the third copy instead (on main both did). Nothing here depends
/// on when the third copy's own return comes.
#[test]
fn a_copy_shifted_on_top_since_isnt_taken_by_another_copys_return() {
    let db = db();
    let fierce = card(&db, FIERCE);
    let (mut g, w) = temporary_on_exerted(&db, FIERCE, WISE, 4 + 4 + 2 + 2 + 4, &[FIERCE, FIERCE, SUN_YEE, SUN_YEE, FIERCE]);
    let lower = g.test_top_name(w);
    shift_onto(&mut g, fierce, w);
    settle(&mut g);
    let upper = g.test_top_name(w);
    // Two spare stacks: their returns keep the bag open until both earlier copies' have resolved.
    spare_return(&mut g, &db);
    spare_return(&mut g, &db);
    g.test_spawn(0, card(&db, MEEKO), true, false).unwrap();
    g.test_spawn(0, card(&db, PAIR), false, false).unwrap();
    assert_eq!(hand(&g), sorted(&[FIERCE]), "the third Fierce Red Panda waits in the hand");
    g.apply(Move::EndTurn);
    // BOTTOMLESS PIT asks for the card to discard (declining banishes Meeko); no return resolves.
    let pit = bag_choice_where(&g, "BOTTOMLESS PIT", |h| h.legal().as_slice() == [Move::Choose(0), Move::Decline] && hand(h) == sorted(&[FIERCE]));
    g.apply(pit);
    g.apply(Move::Choose(0));
    assert!(hand(&g).is_empty(), "BOTTOMLESS PIT discarded the third Fierce Red Panda");
    // FRESH START: yes, and play it with Temporary Shift onto the stack (the only way 4 ink allows).
    let fresh = bag_choice_where(&g, "FRESH START", |h| h.legal().as_slice() == [Move::Choose(1), Move::Decline]);
    g.apply(fresh);
    g.apply(Move::Choose(1));
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0)], "FRESH START plays it onto the Grandma Wu stack");
    g.apply(Move::Choose(0));
    let third = g.test_top_name(w);
    assert_eq!(g.test_card_at(w), Some(fierce));
    assert!(third != lower && third != upper, "the third copy is another card, on top of the other two");
    assert_eq!(under_count(&g, &db, w), 3, "both earlier copies and Wise Grandmother are under it");
    // The two earlier copies' returns wait, with the spare stacks'. Whichever is chosen first
    // (7.7.4.2), it returns its own copy from the middle of the stack.
    let returns: Vec<Move> = bag_choices(&g)
        .into_iter()
        .filter(|&m| {
            let mut h = g.clone();
            h.apply(m);
            hand(&h) == sorted(&[FIERCE])
        })
        .collect();
    assert_eq!(returns.len(), 2, "the two earlier copies' returns wait: {returns:?}");
    for &m in &returns {
        let mut h = g.clone();
        h.apply(m);
        assert_eq!(h.test_top_name(w), third, "{m:?}: that return took its own copy from the middle (1.1.4); the third copy stays on top");
        assert_eq!(under_count(&h, &db, w), 2, "{m:?}: one copy left the pile");
    }
    g.apply(returns[0]);
    let second = bag_choice_where(&g, "the other copy's return", |h| hand(h) == sorted(&[FIERCE, FIERCE]));
    g.apply(second);
    assert_eq!(bag_choices(&g).len(), 2, "the spare stacks' returns still wait");
    assert_eq!(g.test_card_at(w), Some(fierce));
    assert_eq!(g.test_top_name(w), third, "both earlier copies returned; the third copy is still on top");
    assert_eq!(under_count(&g, &db, w), 1, "only Wise Grandmother is under it");
}

/// Sun Yee - Red Panda Spirit Temporary-shifted onto Meilin Lee - Popular Red Panda, itself
/// Temporary-shifted onto an exerted Meilin Lee - Lead Vocalist; the stack is damaged. Sun Yee's
/// return resolves first: the damage removed is Sun Yee's (the top character), Sun Yee goes to the
/// hand, and Popular Red Panda is the top card again. MIRACULOUS PROTECTION then readies nothing:
/// Popular Red Panda wasn't in play when the damage was removed (5.1.1.5, 5.1.1.8), and Sun Yee is a
/// new card in the hand (7.1.6, 6.1.11.1).
#[test]
fn the_temporary_card_uncovered_is_not_them_either() {
    let db = db();
    let (popular, sun_yee, vocalist) = (card(&db, POPULAR), card(&db, SUN_YEE), card(&db, VOCALIST));
    let (mut g, o) = temporary_on_exerted(&db, POPULAR, VOCALIST, 3 + 2 + 2, &[POPULAR, SUN_YEE, SUN_YEE]);
    shift_onto(&mut g, sun_yee, o);
    settle(&mut g);
    assert_eq!(g.test_card_at(o), Some(sun_yee));
    spare_return(&mut g, &db);
    g.test_damage(o, 2);
    g.apply(Move::EndTurn);
    let sun_yee_returns = bag_choice_where(&g, "Sun Yee's return", |h| h.test_card_at(o) == Some(popular));
    g.apply(sun_yee_returns);
    assert_eq!(hand(&g), sorted(&[SUN_YEE]));
    assert_eq!(g.test_damage_of(o), 0);
    let mp = miraculous_protection(&g, |h| h.test_card_at(o) == Some(popular));
    g.apply(mp);
    g.apply(Move::Choose(1));
    assert_eq!(bag_choices(&g).len(), 2, "Popular Red Panda's return and the spare stack's still wait");
    assert_eq!(g.test_card_at(o), Some(popular));
    assert!(g.test_exerted(o), "Popular Red Panda, uncovered, isn't them: nothing is readied");
    assert_eq!(g.test_cant_quest_or_challenge(o), (false, false), "nor restricted (6.1.5.1)");
    settle(&mut g);
    assert_eq!(hand(&g), sorted(&[POPULAR, SUN_YEE, SUN_YEE]));
    assert_eq!(g.test_card_at(o), Some(vocalist));
    assert!(g.test_exerted(o), "Lead Vocalist stays exerted");
}

/// Control (passes before and after the fix): the same stack, Popular Red Panda's return first. It
/// leaves from the middle of the stack and the damage removed is the top character's, Sun Yee's (the
/// official Attack of the Vine ruling, 1.1.4; 8.10.8.5). Sun Yee stays in play, so "them" is Sun Yee:
/// MIRACULOUS PROTECTION readies her and she can't quest or challenge for the rest of this turn
/// (6.1.5.1), as for any character that stays in play.
#[test]
fn damage_removed_from_a_character_that_stays_readies_it() {
    let db = db();
    let (sun_yee, vocalist) = (card(&db, SUN_YEE), card(&db, VOCALIST));
    let (mut g, o) = temporary_on_exerted(&db, POPULAR, VOCALIST, 3 + 2 + 2, &[POPULAR, SUN_YEE, SUN_YEE]);
    shift_onto(&mut g, sun_yee, o);
    settle(&mut g);
    spare_return(&mut g, &db);
    g.test_damage(o, 2);
    g.apply(Move::EndTurn);
    let popular_returns = bag_choice_where(&g, "Popular Red Panda's return", |h| {
        h.test_card_at(o) == Some(sun_yee) && hand(h) == sorted(&[POPULAR])
    });
    g.apply(popular_returns);
    assert_eq!(g.test_damage_of(o), 0, "the top character's damage is removed (1.1.4)");
    let mp = miraculous_protection(&g, |h| h.test_card_at(o) == Some(sun_yee));
    g.apply(mp);
    g.apply(Move::Choose(1));
    assert_eq!(bag_choices(&g).len(), 2, "Sun Yee's return and the spare stack's still wait");
    assert_eq!(g.test_card_at(o), Some(sun_yee));
    assert!(!g.test_exerted(o), "Sun Yee, still in play, is them and is readied");
    assert_eq!(g.test_cant_quest_or_challenge(o), (true, true), "and can't quest or challenge for the rest of this turn (6.1.5.1)");
    settle(&mut g);
    assert_eq!(hand(&g), sorted(&[POPULAR, SUN_YEE, SUN_YEE]));
    assert_eq!(g.test_card_at(o), Some(vocalist), "Sun Yee's own return followed (8.10.8.5)");
}

/// How many cards are under the card in `slot`, from player 0's board ("name|R|dry|dmg0|at:…|under1|…").
fn under_count(g: &Game, db: &CardDb, slot: u8) -> u32 {
    let name = db.cards[g.test_card_at(slot).expect("in play") as usize].full_name.clone();
    let board = names(&player(g, 0)["board"]);
    let entries: Vec<&String> = board.iter().filter(|e| e.split('|').next() == Some(name.as_str())).collect();
    assert_eq!(entries.len(), 1, "one {name} in play");
    entries[0].split('|').find_map(|part| part.strip_prefix("under")).expect("under count").parse().unwrap()
}

/// Control (passes before and after the fix): a Shift onto "them" keeps them (8.10.5). Rapunzel &
/// Flynn Rider - Unlikely Pair (Shift 3) is at Casa Madrigal - Courtyard with 2 damage and quests:
/// HEALING HOME ("Whenever a character quests while here, you may remove up to 2 damage from them")
/// and CLEVER SWAP ("you may draw a card, then choose and discard a card") are added to the bag.
/// HEALING HOME resolves first and removes the damage, so MIRACULOUS PROTECTION triggers and waits.
/// CLEVER SWAP draws another Rapunzel & Flynn Rider and discards it, and FRESH START ("During your
/// turn, whenever you discard a character card, you may play that character from your discard")
/// plays it with Shift onto the healed one for 3. When MIRACULOUS PROTECTION resolves, the healed
/// character's card is still in the stack, under the shifted one: the stack is them (8.10.5: the
/// shifted character keeps the effects that applied to the character it was put on), so it is
/// readied and can't quest for the rest of the turn (6.1.5.1).
#[test]
fn a_shift_onto_them_keeps_them() {
    let db = db();
    let (pair, casa) = (card(&db, PAIR), card(&db, CASA));
    let deck = deck_of(pair);
    let other = deck_of(card(&db, FILLER));
    let mut g = Game::from_setup(db.clone(), [&deck, &other], [&[], &[]], 0);
    g.test_ink(0, 1 + 3);
    g.test_spawn(0, card(&db, GUARDIAN), false, false).unwrap();
    let loc = g.test_spawn(0, casa, false, false).unwrap();
    let x = g.test_spawn(0, pair, false, false).unwrap();
    g.apply(Move::Relocate { character: x, location: loc });
    assert_eq!(g.test_at(x), loc, "moved to Casa Madrigal - Courtyard");
    g.test_damage(x, 2);
    g.apply(Move::Quest(x));
    let accept_then = |h: &Game, check: &dyn Fn(&Game) -> bool| {
        let mut h = h.clone();
        if h.legal().as_slice() != [Move::Choose(1), Move::Decline] {
            return false;
        }
        h.apply(Move::Choose(1));
        check(&h)
    };
    // HEALING HOME: saying yes asks how much damage to remove (up to 2); nothing is drawn.
    let healing = bag_choice_where(&g, "HEALING HOME", |h| {
        accept_then(h, &|h| hand(h).is_empty() && h.legal().as_slice() == [Move::Choose(0), Move::Choose(1), Move::Choose(2)])
    });
    g.apply(healing);
    g.apply(Move::Choose(1));
    g.apply(Move::Choose(2));
    assert_eq!(g.test_damage_of(x), 0, "HEALING HOME removed 2 damage from them");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(1), Move::Decline], "then: you may remove damage from this location");
    g.apply(Move::Decline);
    // CLEVER SWAP: saying yes draws the other Rapunzel & Flynn Rider.
    let swap = bag_choice_where(&g, "CLEVER SWAP", |h| accept_then(h, &|h| hand(h) == sorted(&[PAIR])));
    g.apply(swap);
    g.apply(Move::Choose(1));
    assert_eq!(hand(&g), sorted(&[PAIR]));
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0)], "choose and discard a card: the one in hand");
    g.apply(Move::Choose(0));
    assert_eq!(names(&player(&g, 0)["discard"]), sorted(&[PAIR]));
    // FRESH START: saying yes offers to play it; the healed character is still exerted.
    let fresh = bag_choice_where(&g, "FRESH START", |h| accept_then(h, &|h| h.test_exerted(x) && h.legal().as_slice() == [Move::Choose(0)]));
    g.apply(fresh);
    g.apply(Move::Choose(1));
    g.apply(Move::Choose(0));
    assert_eq!(under_count(&g, &db, x), 1, "the discarded Rapunzel & Flynn Rider was shifted onto the healed one (Shift 3)");
    assert!(names(&player(&g, 0)["discard"]).is_empty());
    assert!(g.test_exerted(x), "shifted onto an exerted character, it enters exerted (8.10.2)");
    // MIRACULOUS PROTECTION, the one ability left: yes, ready them.
    assert_eq!(settle_accepting(&mut g), 1, "MIRACULOUS PROTECTION asked once");
    assert!(!g.test_exerted(x), "the healed character's stack is them and is readied (8.10.5)");
    let moves = g.legal().as_slice().to_vec();
    assert!(!moves.contains(&Move::Quest(x)), "and can't quest for the rest of this turn (6.1.5.1)");
    assert_eq!(g.test_cant_quest_or_challenge(x), (true, true), "nor challenge (6.1.5.1)");
}
