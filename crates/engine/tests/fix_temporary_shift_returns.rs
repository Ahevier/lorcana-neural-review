//! Unit temporary_shift_returns (known issue A39): one delayed return per Temporary card, for that
//! card only. Rule 8.10.8.5: "Temporary Shift represents a Shift ability that creates a delayed
//! triggered ability." Its last sentence: "At the end of your turn, if this card is in play, remove
//! all damage from it and return only that card to your hand." So every Temporary Shift play makes
//! its own delayed triggered ability, which "exists outside of the bag until that condition is met.
//! When the condition is met, the delayed triggered ability is added to the bag for resolution"
//! (6.2.7.2), at the end of the turn (3.4.1.1), and the active player chooses which of their
//! triggered abilities resolves next (7.7.4.2). The official ruling (1.1.4;
//! references/attack-of-the-vine-set-notes.txt lines 275-280): "if it's in the middle or on the
//! bottom of a stack of cards in play, it still returns to your hand. For instance, if you played the
//! character using its Temporary Shift ability and then shift another card on top of it, you'll
//! return the card from the middle of the stack to your hand and remove any damage from the top
//! character of the stack as well."
//!
//! Rust keeps one `temp_shift` flag per slot (game.rs `Perm::temp_shift`, set by `shift_onto`):
//! `queue_end` makes one return (bag ability 253) for the slot, and `resolve_temp_shift` returns the
//! slot's top card. So a second Temporary card shifted onto the same stack that turn gets no return
//! of its own and the covered Temporary card stays in play, and a card shifted on top of a Temporary
//! card is the one sent to the hand. These tests fail on main and pass once each Temporary card has
//! its own return, marked on its card in the stack (`Perm::temp_shift` for the top card,
//! `Perm::temp_under` for the pile), which moves with its card and ends when the card leaves the
//! stack (7.1.6, 6.1.11.1). Rules references are to references/rules-2026-10.txt; card text is the
//! cards' current text (1.1.5).

use lorcana_engine::*;
use serde_json::Value;

const OBEDIENT: &str = "Meilin Lee - Superficially Obedient"; // cost 2, Red Panda
const POPULAR: &str = "Meilin Lee - Popular Red Panda"; // Temporary Shift 3
const SUN_YEE: &str = "Sun Yee - Red Panda Spirit"; // Temporary Red Panda Shift 2
const PABBIE: &str = "Grand Pabbie - Oldest and Wisest";
const VOCALIST: &str = "Meilin Lee - Lead Vocalist"; // cost 1, Red Panda, no triggered ability
const BAYMAX: &str = "Baymax - Giant Robot"; // Universal Shift 4
const WISE: &str = "Grandma Wu - Wise Grandmother"; // cost 3, Red Panda
const FIERCE: &str = "Grandma Wu - Fierce Red Panda"; // Temporary Shift 4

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

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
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

/// Player 0's characters as (top card, number of cards under it), sorted.
fn board(g: &Game) -> Vec<(String, u32)> {
    let mut v: Vec<(String, u32)> = names(&player(g, 0)["board"])
        .iter()
        .map(|entry| {
            let name = entry.split('|').next().unwrap().to_string();
            let under = entry.split('|').find_map(|part| part.strip_prefix("under")).expect("under count").parse().unwrap();
            (name, under)
        })
        .collect();
    v.sort();
    v
}

fn stacks(cards: &[(&str, u32)]) -> Vec<(String, u32)> {
    let mut v: Vec<(String, u32)> = cards.iter().map(|(c, n)| (c.to_string(), *n)).collect();
    v.sort();
    v
}

fn hand(g: &Game) -> Vec<String> {
    names(&player(g, 0)["hand"])
}

fn sorted(cards: &[&str]) -> Vec<String> {
    let mut v: Vec<String> = cards.iter().map(|c| c.to_string()).collect();
    v.sort();
    v
}

fn lore(g: &Game) -> i64 {
    player(g, 0)["lore"].as_i64().unwrap()
}

/// The bag choices player 0 has now (7.7.4.2: the active player chooses which of their triggered
/// abilities resolves next): every legal move is a `Choose` of a bag item. Empty when the game is
/// settled (the bag is empty and a main phase is waiting) or the other player is to move.
fn bag_choices(g: &Game) -> Vec<Move> {
    if g.is_settled() || g.to_move() != 0 {
        return Vec::new();
    }
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.iter().all(|m| matches!(m, Move::Choose(_))), "expected a bag choice, got {moves:?}");
    moves
}

/// Player 0 has Meilin Lee - Superficially Obedient in play and Temporary-shifts Meilin Lee -
/// Popular Red Panda onto her (Temporary Shift 3: "play this on top of one of your characters named
/// Meilin Lee"), then Sun Yee - Red Panda Spirit onto Popular Red Panda (Temporary Red Panda Shift 2:
/// "play this on top of one of your Red Panda characters"). The stack, top first: Sun Yee, Popular
/// Red Panda, Superficially Obedient. Returns the game and the stack's slot.
fn meilin_stack(with_pabbie: bool) -> (Game, u8) {
    let db = db();
    let (obedient, popular, sun_yee) = (card(&db, OBEDIENT), card(&db, POPULAR), card(&db, SUN_YEE));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[popular, sun_yee], &[]], 0);
    g.test_ink(0, 3 + 2);
    if with_pabbie {
        g.test_spawn(0, card(&db, PABBIE), false, false).unwrap();
    }
    let o = g.test_spawn(0, obedient, false, false).unwrap();
    shift_onto(&mut g, popular, o);
    settle(&mut g);
    shift_onto(&mut g, sun_yee, o);
    settle(&mut g);
    assert_eq!(g.test_card_at(o), Some(sun_yee));
    assert!(hand(&g).is_empty());
    (g, o)
}

/// Meilin Lee - Popular Red Panda and Sun Yee - Red Panda Spirit, each Temporary-shifted onto the
/// same Meilin Lee - Superficially Obedient stack in one turn, made two delayed returns (8.10.8.5,
/// 6.2.7.2). At the end of the turn both go back to the hand, Popular Red Panda from the middle of
/// the stack (the ruling, 1.1.4), and Superficially Obedient stays in play with no damage. Rust made
/// one return for the slot: Sun Yee went back and Popular Red Panda stayed in play on top.
#[test]
fn popular_red_panda_and_sun_yee_both_return_at_the_end_of_the_turn() {
    let (mut g, o) = meilin_stack(false);
    assert_eq!(board(&g), stacks(&[(SUN_YEE, 2)]));
    g.test_damage(o, 2);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 1, "player 0's turn ended");
    assert_eq!(
        board(&g),
        stacks(&[(OBEDIENT, 0)]),
        "each Temporary card returned to the hand (8.10.8.5): only Superficially Obedient stays"
    );
    assert_eq!(hand(&g), sorted(&[POPULAR, SUN_YEE]), "Popular Red Panda returned too, from the middle of the stack (1.1.4)");
    assert_eq!(g.test_damage_of(o), 0, "all damage removed (8.10.8.5)");
}

/// The same stack with 2 damage, and Grand Pabbie - Oldest and Wisest in play (ANCIENT INSIGHT:
/// "Whenever you remove 1 or more damage from one of your characters, gain 2 lore."): its trigger
/// joins the bag after the first return, so the player chooses again and the position between the two
/// returns can be read. Both returns are added to the bag at the end of the turn and the active player
/// picks which resolves first (6.2.7.2, 3.4.1.1, 7.7.4.2).
/// - Sun Yee's first: Sun Yee goes to the hand, all damage is removed and Popular Red Panda is the
///   top card again.
/// - Popular Red Panda's first: it returns from the middle of the stack and the top character's
///   (Sun Yee's) damage is removed (the ruling, 1.1.4); Sun Yee stays on top until its own return.
/// Either way the second return sends the other card back, Superficially Obedient stays with no
/// damage, and ANCIENT INSIGHT triggers once (the second return removes nothing): 2 lore. Rust put one
/// return in the bag (for the slot), so there was no order to choose and Popular Red Panda stayed.
#[test]
fn the_two_returns_resolve_in_the_order_the_player_chooses() {
    let (mut g, o) = meilin_stack(true);
    g.test_damage(o, 2);
    g.apply(Move::EndTurn);
    let choices = bag_choices(&g);
    assert_eq!(
        choices.len(),
        2,
        "two delayed returns in the bag, one per Temporary card (8.10.8.5, 6.2.7.2); the active player orders them (7.7.4.2)"
    );
    let mut between = Vec::new();
    for m in choices {
        let mut h = g.clone();
        h.apply(m);
        assert_eq!(bag_choices(&h).len(), 2, "after the first return: ANCIENT INSIGHT and the other return wait in the bag");
        between.push((board(&h), h.test_damage_of(o), hand(&h)));
        settle(&mut h);
        assert_eq!(h.to_move(), 1, "player 0's turn ended");
        assert_eq!(board(&h), stacks(&[(PABBIE, 0), (OBEDIENT, 0)]), "both Temporary cards returned (8.10.8.5)");
        assert_eq!(hand(&h), sorted(&[POPULAR, SUN_YEE]));
        assert_eq!(h.test_damage_of(o), 0);
        assert_eq!(lore(&h), 2, "2 damage removed once: ANCIENT INSIGHT once; the second return removed nothing");
    }
    between.sort();
    let mut expected = vec![
        // Sun Yee's return first: Sun Yee to the hand, Popular Red Panda on top, no damage.
        (stacks(&[(PABBIE, 0), (POPULAR, 1)]), 0, sorted(&[SUN_YEE])),
        // Popular Red Panda's return first: from the middle of the stack; the top character's damage
        // is removed (the ruling, 1.1.4).
        (stacks(&[(PABBIE, 0), (SUN_YEE, 1)]), 0, sorted(&[POPULAR])),
    ];
    expected.sort();
    assert_eq!(between, expected, "one choice resolves Sun Yee's return, the other Popular Red Panda's");
}

/// The ruling's own example (1.1.4; references/attack-of-the-vine-set-notes.txt lines 278-280): "if
/// you played the character using its Temporary Shift ability and then shift another card on top of
/// it, you'll return the card from the middle of the stack to your hand and remove any damage from the
/// top character of the stack as well." Sun Yee - Red Panda Spirit is Temporary-shifted onto Meilin
/// Lee - Lead Vocalist, then Baymax - Giant Robot is shifted onto Sun Yee with his Universal Shift 4
/// ("You may pay 4 ⬡ to play this on top of any one of your characters", 8.10.8.2), a Shift that
/// makes no delayed return. At the end of the turn Sun Yee's return sends "only that card" to the
/// hand (8.10.8.5), from the middle of the stack, and Baymax stays in play on Lead Vocalist with his
/// damage removed. Baymax - Giant Robot is not a Core card: in Core only Temporary cards can be
/// shifted onto a Temporary card, so no Core card makes the ruling's example. Rust's one return for
/// the slot sent the top card, Baymax, to the hand and left Sun Yee in play on top.
#[test]
fn a_temporary_card_under_another_shift_returns_from_the_middle_and_the_top_stays() {
    let db = db();
    let (vocalist, sun_yee, baymax) = (card(&db, VOCALIST), card(&db, SUN_YEE), card(&db, BAYMAX));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sun_yee, baymax], &[]], 0);
    g.test_ink(0, 2 + 4);
    let v = g.test_spawn(0, vocalist, false, false).unwrap();
    shift_onto(&mut g, sun_yee, v);
    settle(&mut g);
    shift_onto(&mut g, baymax, v);
    settle(&mut g);
    assert_eq!(board(&g), stacks(&[(BAYMAX, 2)]));
    assert!(hand(&g).is_empty());
    g.test_damage(v, 2);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 1, "player 0's turn ended");
    assert_eq!(hand(&g), sorted(&[SUN_YEE]), "only Sun Yee, the Temporary card, returns to the hand (8.10.8.5, 1.1.4)");
    assert_eq!(board(&g), stacks(&[(BAYMAX, 1)]), "Baymax stays in play on Lead Vocalist: Sun Yee left the middle of the stack");
    assert_eq!(g.test_damage_of(v), 0, "the top character's damage is removed (1.1.4)");
}

/// Two Grandma Wu - Fierce Red Panda (Temporary Shift 4: "play this on top of one of your characters
/// named Grandma Wu") Temporary-shifted onto the same Grandma Wu - Wise Grandmother stack in one turn,
/// the second onto the first. Each play made its own return (8.10.8.5, 6.2.7.2): both copies go back
/// to the hand at the end of the turn, the covered one from the middle of the stack (the ruling,
/// 1.1.4), and Wise Grandmother stays. Rust made one return for the slot and the covered Fierce Red
/// Panda stayed in play on top.
#[test]
fn two_fierce_red_pandas_on_one_stack_both_return() {
    let db = db();
    let (wise, fierce) = (card(&db, WISE), card(&db, FIERCE));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[fierce, fierce], &[]], 0);
    g.test_ink(0, 4 + 4);
    let w = g.test_spawn(0, wise, false, false).unwrap();
    shift_onto(&mut g, fierce, w);
    settle(&mut g);
    shift_onto(&mut g, fierce, w);
    settle(&mut g);
    assert_eq!(board(&g), stacks(&[(FIERCE, 2)]));
    assert!(hand(&g).is_empty());
    g.apply(Move::EndTurn);
    let mut end = g.clone();
    settle(&mut end);
    assert_eq!(end.to_move(), 1, "player 0's turn ended");
    assert_eq!(board(&end), stacks(&[(WISE, 0)]), "both Fierce Red Pandas returned (8.10.8.5): only Wise Grandmother stays");
    assert_eq!(hand(&end), sorted(&[FIERCE, FIERCE]), "the covered Fierce Red Panda returned too, from the middle of the stack (1.1.4)");
    assert_eq!(
        bag_choices(&g).len(),
        2,
        "two delayed returns in the bag, one per Temporary Shift play (8.10.8.5, 6.2.7.2), ordered by the active player (7.7.4.2)"
    );
}

const PAST: &str = "Visiting Christmas Past"; // cost 3 action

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

/// A Temporary card that leaves its stack has no return any more, and the one under it keeps its
/// own. Meilin Lee - Popular Red Panda and Sun Yee - Red Panda Spirit are Temporary-shifted onto
/// Meilin Lee - Superficially Obedient, then Baymax - Giant Robot onto Sun Yee with Universal Shift
/// 4: the stack, top first, is Baymax, Sun Yee, Popular Red Panda, Superficially Obedient. Visiting
/// Christmas Past ("Put any number of cards from under your characters and locations into your
/// inkwell facedown and exerted") puts Sun Yee into the inkwell. She changed zones, so she is a new
/// card (7.1.6) and her delayed return finds no card in play (8.10.8.5, 6.1.11.1). Popular Red
/// Panda's own return still finds her in the middle of the stack (the ruling, 1.1.4): at the end of
/// the turn she alone goes to the hand, and Baymax stays on Superficially Obedient, which has no
/// return of its own (it was never played with Temporary Shift). Rust made one return for the slot
/// and sent the top card, Baymax, to the hand.
#[test]
fn sun_yee_inked_from_under_baymax_has_no_return_and_popular_red_panda_keeps_hers() {
    let db = db();
    let (obedient, popular, sun_yee, baymax, past) =
        (card(&db, OBEDIENT), card(&db, POPULAR), card(&db, SUN_YEE), card(&db, BAYMAX), card(&db, PAST));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[popular, sun_yee, baymax, past], &[]], 0);
    g.test_ink(0, 3 + 2 + 4 + 3);
    let o = g.test_spawn(0, obedient, false, false).unwrap();
    for c in [popular, sun_yee, baymax] {
        shift_onto(&mut g, c, o);
        settle(&mut g);
    }
    assert_eq!(board(&g), stacks(&[(BAYMAX, 3)]));
    play(&mut g, past);
    // The three cards under Baymax are offered in pile order (then finish): pick the first, Sun
    // Yee, then finish.
    let picks: Vec<Move> = g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Choose(_))).collect();
    assert_eq!(picks.len(), 3, "each card under Baymax can be picked: {:?}", g.legal().as_slice());
    g.apply(picks[0]);
    assert!(g.legal().as_slice().contains(&Move::Decline));
    g.apply(Move::Decline);
    settle(&mut g);
    assert_eq!(board(&g), stacks(&[(BAYMAX, 2)]), "Sun Yee left the stack");
    assert!(names(&player(&g, 0)["inkwell"]).iter().any(|c| c == SUN_YEE), "Sun Yee is in the inkwell");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 1, "player 0's turn ended");
    assert_eq!(hand(&g), sorted(&[POPULAR]), "only Popular Red Panda's return found its card (8.10.8.5, 1.1.4)");
    assert_eq!(board(&g), stacks(&[(BAYMAX, 1)]), "Baymax stays on Superficially Obedient: neither has a return");
    assert!(names(&player(&g, 0)["inkwell"]).iter().any(|c| c == SUN_YEE), "Sun Yee stays in the inkwell");
}
