//! Unit port-A36 (known issue A36, the hand half): Maleficent & Diablo - Evil Incarnate, FOOLS!: "You
//! may put 5 character cards from your discard on the bottom of your deck in any order to shift this
//! character for free." Rules references are to references/rules-2026-10.txt; the card text governs
//! (1.2.1). It is an alternate cost for her Shift (1.5.5: "a cost a player can pay instead of paying
//! the normal ink cost of the card"; 1.5.5.2: "Shifting a character (see 8.10) is an alternate cost";
//! 8.10.1), chosen as the card is played (4.3.2.2) and paid by the player playing her, who chooses the
//! cards and their order (4.3.2.4: "If any other costs are included, the player pays those costs as
//! instructed by the card text"). It can be chosen only when it can be paid in full (1.5.3: "If a
//! card's cost can't be paid in its entirety, then the card can't be played"): 5 character cards in
//! the discard and a character her Shift can go onto. The engine parsed the rule
//! (`self_shift_free_cost`, rule 13) and never offered it.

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

fn names(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

fn board_has(g: &Game, p: usize, prefix: &str) -> bool {
    names(&player(g, p)["board"]).iter().any(|b| b.starts_with(prefix))
}

/// The slot of a card in play, or MAX_SLOTS - 1 when it isn't (no card there in these tests).
fn slot_of_card(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).unwrap_or(MAX_SLOTS as u8 - 1)
}

/// The FOOLS! moves offered (a hand card's own play rule).
fn fools(g: &Game) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::PlayRule { .. })).collect()
}

/// Maleficent & Diablo - Evil Incarnate in p0's hand, `base` in p0's play, `discard` in p0's
/// discard; both decks are Hades - King of Olympus.
fn setup(db: &std::sync::Arc<CardDb>, base: Option<u16>, discard: &[u16]) -> (Game, Option<u8>) {
    let md = card(db, "Maleficent & Diablo - Evil Incarnate");
    let deck = deck_of(card(db, "Hades - King of Olympus"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[md], &[]], 0);
    let b = base.map(|c| g.test_spawn(0, c, false, false).unwrap());
    for c in discard {
        g.test_discard(0, *c);
    }
    (g, b)
}

/// Maleficent & Diablo - Evil Incarnate, FOOLS! (rules 1.5.5, 1.5.5.2, 4.3.2.2, 4.3.2.4, 8.10.1):
/// offered from the hand onto each character her Shift takes (a Maleficent or a Diablo) when 5
/// character cards are in the discard, with no ink at all. The player playing her chooses the 5
/// cards one at a time, never a non-character card; each goes to the bottom of the deck under the
/// ones before it ("in any order": the order chosen); she isn't in play until the cost is paid, then
/// she shifts for free (8.10.4: onto a dry character she is dry). The player playing her pays the
/// cost (4.3.2.4), so `to_move` is that player at every payment choice, even when the last ability
/// to resolve was the opponent's (Remote Inklands - Desert Ruins at the start of p1's turn).
#[test]
fn maleficent_and_diablo_fools_shifts_free_for_five_character_cards() {
    let db = db();
    let md = card(&db, "Maleficent & Diablo - Evil Incarnate");
    let maleficent = card(&db, "Maleficent - Exultant Spellcaster");
    let diablo = card(&db, "Diablo - Watchful Raven");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let roz = card(&db, "Roz - Always Watching");
    let action = card(&db, "Hen Wen's Visions");
    let shifts = |g: &Game| g.legal().as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Shift { .. }, .. }));
    // Four character cards (and an action) can't pay it.
    let (g, _) = setup(&db, Some(maleficent), &[geese, geese, pedro, roz, action]);
    assert!(fools(&g).is_empty(), "4 character cards");
    // No Maleficent or Diablo in play: nothing to shift onto.
    let (g, _) = setup(&db, Some(geese), &[geese, geese, pedro, roz, action, geese]);
    assert!(fools(&g).is_empty(), "no base");
    // Onto a Diablo.
    let (g, d) = setup(&db, Some(diablo), &[geese, geese, pedro, roz, action, geese]);
    assert!(matches!(fools(&g)[..], [Move::PlayRule { zone: 0, how: How::Shift { onto, .. }, .. }] if Some(onto) == d));
    // Onto a Maleficent, with no ink: the normal Shift 5 isn't offered, FOOLS! is.
    let (mut g, b) = setup(&db, Some(maleficent), &[geese, geese, pedro, roz, action, geese]);
    assert!(!shifts(&g), "Shift 5 needs 5 ink");
    let m = fools(&g);
    assert!(matches!(m[..], [Move::PlayRule { zone: 0, index: 0, how: How::Shift { onto, exerted: false }, .. }] if Some(onto) == b), "{m:?}");
    g.apply(m[0]);
    let order = [roz, pedro, geese, geese, geese];
    for (n, want) in order.iter().enumerate() {
        let choices: Vec<Move> = g.legal().as_slice().to_vec();
        let offered: Vec<u16> = choices
            .iter()
            .map(|c| match c {
                Move::Choose(j) => g.zone_card(0, 1, *j as u8).expect("a discard card"),
                other => panic!("{other:?}"),
            })
            .collect();
        assert_eq!(offered.len(), 5 - n, "every character card left, never the action: {offered:?}");
        assert!(!offered.contains(&action));
        let pick = choices[offered.iter().position(|c| c == want).unwrap()];
        assert!(!g.test_in_play(slot_of_card(&g, md)), "she isn't in play before the cost is paid");
        g.apply(pick);
    }
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Maleficent & Diablo - Evil Incarnate|R|dry|dmg0|at:-|under1"), "{:?}", p0["board"]);
    assert_eq!(p0["ready_ink"], 0, "for free");
    assert_eq!(names(&p0["discard"]), vec!["Hen Wen's Visions".to_string()]);
    assert!(names(&p0["hand"]).is_empty());
    let deck_now = names(&p0["deck"]);
    let bottom: Vec<&str> = deck_now[deck_now.len() - 5..].iter().map(|s| s.as_str()).collect();
    assert_eq!(
        bottom,
        vec![
            "Roz - Always Watching",
            "Pedro Madrigal - Family Patriarch",
            "Abigail & Amelia - Gossiping Geese",
            "Abigail & Amelia - Gossiping Geese",
            "Abigail & Amelia - Gossiping Geese"
        ],
        "on the bottom in the order chosen, the last one lowest"
    );
    // The player playing her pays the cost (rules 4.3.2.4, 1.5.5), so they choose its cards, even
    // when the last ability to resolve was the opponent's (Remote Inklands - Desert Ruins at the
    // start of p1's turn). `to_move` used to fall back to that ability's controller.
    let inklands = card(&db, "Remote Inklands - Desert Ruins");
    let (mut g, _) = setup(&db, Some(maleficent), &[geese, geese, geese, geese, geese]);
    g.test_spawn(1, inklands, false, false).unwrap();
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!((g.active(), g.to_move()), (0, 0));
    let m = fools(&g);
    assert_eq!(m.len(), 1, "{m:?}");
    g.apply(m[0]);
    for left in (1..=5).rev() {
        let choices = g.legal();
        assert_eq!(choices.as_slice().len(), left, "{:?}", choices.as_slice());
        assert_eq!((g.active(), g.to_move()), (0, 0), "the player playing her chooses the cards ({left} left)");
        g.apply(choices.as_slice()[0]);
    }
    settle(&mut g);
    assert!(board_has(&g, 0, "Maleficent & Diablo - Evil Incarnate|R|dry|dmg0|at:-|under1"), "{:?}", player(&g, 0)["board"]);
}

/// Rule 1.5.3: "A cost must be paid in full. If a card's cost can't be paid in its entirety, then the
/// card can't be played." FOOLS! costs 5 character cards from the discard: with 4 character cards
/// there (and two action cards, which the cost can't take) it isn't offered; a fifth character card
/// makes it so.
#[test]
fn maleficent_and_diablo_fools_needs_five_character_cards_in_the_discard() {
    let db = db();
    let maleficent = card(&db, "Maleficent - Exultant Spellcaster");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let action = card(&db, "Hen Wen's Visions");
    let (mut g, b) = setup(&db, Some(maleficent), &[geese, action, pedro, geese, action, pedro]);
    assert!(fools(&g).is_empty(), "4 character cards can't pay it: {:?}", fools(&g));
    g.test_discard(0, geese);
    let m = fools(&g);
    assert!(matches!(m[..], [Move::PlayRule { zone: 0, index: 0, how: How::Shift { onto, .. }, .. }] if Some(onto) == b), "{m:?}");
}

/// Rules 1.5.5 and 4.3.2.2: an alternate cost is paid instead of the normal cost, and the player
/// chooses which as they play the card. With 5 ready ink both her Shift 5 and FOOLS! are offered;
/// paid with FOOLS!, the Shift is free (1.5.5.3), so the ink stays ready.
#[test]
fn maleficent_and_diablo_fools_is_paid_instead_of_the_shift_cost() {
    let db = db();
    let maleficent = card(&db, "Maleficent - Exultant Spellcaster");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let (mut g, b) = setup(&db, Some(maleficent), &[geese; 5]);
    g.test_ink(0, 5);
    let shift = g.legal().as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Shift { onto, .. }, .. } if Some(*onto) == b));
    assert!(shift, "her Shift 5 is offered with 5 ink");
    let m = fools(&g);
    assert_eq!(m.len(), 1, "{m:?}");
    g.apply(m[0]);
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Maleficent & Diablo - Evil Incarnate|R|dry|dmg0|at:-|under1"), "{:?}", p0["board"]);
    assert_eq!(p0["ready_ink"], 5, "no ink paid");
    assert!(names(&p0["discard"]).is_empty(), "the 5 character cards paid the cost");
}
