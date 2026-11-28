//! Activated abilities: once per turn, payable costs, items, and "during your turn".

use lorcana_engine::*;

fn fresh(card: u16) -> Game {
    let db = db();
    let deck = vec![card; 20];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    g
}

fn empty_board(card: u16, hand: Vec<u16>, ink: u8) -> (Game, u8) {
    let db = db();
    let deck = vec![card; 16];
    let character = SeenPermanent {
        uid: 1,
        card,
        ready: true,
        dry: true,
        damage: 0,
        strength: 1,
        willpower: 3,
        lore: 1,
        location: None,
        under: Vec::new(),
        facedown: 0,
        no_quest: false,
        no_challenge: false,
        boosted: false,
        keywords: 0,
        restricted: 0,
    };
    let seat = |board: Vec<SeenPermanent>, hand: Vec<u16>, ink: u8| SeenPlayer {
        lore: 0,
        ink,
        ready_ink: ink,
        ink_drops: 0,
        inked_this_turn: 0,
        hand,
        hand_hidden: false,
        hand_size: 0,
        deck_size: 10,
        discard: Vec::new(),
        board,
        public_top: None,
    };
    let (g, map) = Game::from_visible(
        db,
        0,
        0,
        0,
        4,
        [deck.clone(), deck],
        [seat(vec![character], hand, ink), seat(vec![], vec![], 0)],
        1,
    )
    .unwrap();
    (g, map[&1])
}

fn activates(g: &Game, slot: u8) -> bool {
    g.legal()
        .as_slice()
        .iter()
        .any(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot))
}

/// "Once during your turn, you may discard a card to …" is an activated ability (1.6.1) whose cost is the
/// discard (1.6.1.2). With a card it is offered, using it asks
/// no yes/no, and once it has fully resolved it is spent (6.1.1, 6.1.13.2). With an empty hand it
/// isn't offered: a cost must be payable in full to use the ability (1.5.2, 4.4.3.4;
/// docs/RULES-DECISIONS.md). Changed Nov 17 with the full-resolution fix (B1), in both engines: before it, this test
/// asserted that the no-op use was offered (it then spent the once, which the rules don't allow).
#[test]
fn rapunzel_needs_a_card_to_use_and_then_is_spent() {
    let db = db();
    let rapunzel = db.require("Rapunzel - Escaping the Tower");
    let filler = db.require("Kida - Guardian of the Path");
    let (mut g, slot) = empty_board(rapunzel, vec![], 0);
    assert!(!activates(&g, slot), "with no card to discard the use would change nothing");
    g.test_hand(0, filler);
    assert!(activates(&g, slot));
    let mv = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot))
        .unwrap();
    g.apply(mv);
    assert!(!g.legal().as_slice().contains(&Move::Decline), "using it was the yes: no decline");
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    assert_eq!(g.hand_len(0), 0, "the card was discarded");
    assert!(!activates(&g, slot), "once per turn");
}

/// "Once during your turn, you may pay 2 ⬡ to …" is used by choosing to pay (8.4.1). Its first step
/// pays ⬡, so it is a cost (6.1.5) that must be paid in full (1.5.3, Alex's ink rule): with 1 ink it
/// isn't offered; with 2 it is, and using it pays at once. Changed Nov 17 with the full-resolution
/// fix (B1), in both engines.
#[test]
fn pongo_needs_two_ink_to_use_and_then_is_spent() {
    let db = db();
    let pongo = db.require("Pongo - Determined Father");
    let (mut g, slot) = empty_board(pongo, vec![], 1);
    assert!(!activates(&g, slot), "with 1 ink the use would change nothing");
    g.test_ink(0, 2);
    assert!(activates(&g, slot));
    let mv = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot))
        .unwrap();
    g.apply(mv);
    assert!(!g.legal().as_slice().contains(&Move::Decline), "using it was the choice to pay");
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    assert_eq!(g.ink_ready(0), 0, "paid 2 when used");
    assert!(!activates(&g, slot), "once during your turn");
}

#[test]
fn jasmine_discard_cost_needs_a_card() {
    let db = db();
    let jasmine = db.require("Jasmine - Fearless Princess");
    let filler = db.require("Kida - Guardian of the Path");
    let (mut g, slot) = empty_board(jasmine, vec![], 0);
    assert!(!activates(&g, slot));
    g.test_hand(0, filler);
    assert!(activates(&g, slot));
}

#[test]
fn an_item_can_activate_the_turn_it_enters() {
    let db = db();
    let crutch = db.require("Tiny Tim's Crutch");
    let mut g = fresh(crutch);
    let slot = g.test_spawn(0, crutch, false, true).unwrap();
    assert!(g.test_drying(slot));
    assert!(activates(&g, slot), "items are not drying characters");
}

#[test]
fn jafar_is_evasive_only_on_his_turn() {
    let db = db();
    let jafar = db.require("Jafar - Royal Vizier");
    let attacker = db.require("Dewey - Showy Nephew");
    let deck = vec![jafar, attacker, jafar, attacker, jafar, attacker, jafar, attacker, jafar, attacker];
    let mut g = Game::begin(db, &deck, &deck, 2, Opening::Keep);
    g.test_main(0);
    let foe = g.test_spawn(1, jafar, true, false).unwrap();
    let me = g.test_spawn(0, attacker, false, false).unwrap();
    g.test_ready(me);
    assert!(!g.test_evasive(foe), "on our turn Jafar is not Evasive");
    assert!(g.legal().as_slice().iter().any(|m| matches!(m, Move::Challenge { defender, .. } if *defender == foe)));
    g.test_main(1);
    assert!(g.test_evasive(foe), "on his turn the ability is on");
}

#[test]
fn next_stop_olympus_discounts_only_with_a_big_character() {
    let db = db();
    let song = db.require("Next Stop, Olympus");
    let big = db.require("Chief Powhatan - Protective Leader");
    let cost = db.cards[song as usize].cost;
    assert!(cost >= 2, "printed cost {cost}");
    let mut plain = fresh(song);
    plain.test_ink(0, cost.saturating_sub(1));
    assert!(
        !plain.legal().as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Cast { .. }, .. })),
        "no 5-strength character, no discount"
    );
    let mut discounted = fresh(song);
    let slot = discounted.test_spawn(0, big, false, false).unwrap();
    assert!(discounted.test_strength(slot) >= 5);
    discounted.test_ink(0, cost - 2);
    assert!(
        discounted.legal().as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Cast { .. }, .. })),
        "a character with 5 strength makes the song cost 2 less"
    );
}
