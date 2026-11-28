//! Unit a36_instruction_paths (known issue A36, the instruction paths): Maleficent & Diablo - Evil
//! Incarnate, FOOLS!: "You may put 5 character cards from your discard on the bottom of your deck in
//! any order to shift this character for free." Rules references are to references/rules-2026-10.txt.
//!
//! An instruction to play a card that doesn't say "for free" has its player pay the card's costs:
//! Rapunzel & Flynn Rider - Unlikely Pair, FRESH START ("... you may play that character from your
//! discard. (You pay all costs.)"), Kristoff's Lute ("Reveal the top card of your deck. You may play it
//! as if it were in your hand.") and Dash Parr - Super Fast, FOLLOW ME! ("... reveal the top card of
//! your deck. If you do, you may play it. ... (You pay all costs.)"). Playing her that way, her player
//! reveals her from her current zone (4.3.2.1), then chooses how to pay, for her ink cost or an
//! alternate cost (4.3.2.2, 1.5.5); shifting is an alternate cost (1.5.5.2) and FOOLS! is her own way
//! to pay for her Shift (1.2.1). The cost must be paid in full (1.5.3), by her player, as the card
//! says (4.3.2.4: the 5 cards and their order are chosen); she is played once it is paid (4.3.3). Rust
//! offered FOOLS! from the hand (port-A36) and through a permission (fools_from_discard), never
//! through these instructions (lab_reveal.rs `pr_options`).
//!
//! A free play is not one of these: "for free" ignores all costs and allows no other alternate cost
//! (6.1.7, 4.3.2.2), so Metamorphosis ("Shift a character from your discard for free.") never offers
//! FOOLS! (a control, unchanged by the fix).
//!
//! Current behaviour, not a rules result (open question OQ-11): played from the discard, her own card
//! isn't counted among the 5 or offered as one of them, as through a permission. The assertions that
//! depend on it say so.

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

fn legal(g: &Game) -> Vec<Move> {
    g.legal().as_slice().to_vec()
}

/// Apply `m` once it is checked to be legal.
fn step(g: &mut Game, m: Move) {
    let moves = legal(g);
    assert!(moves.contains(&m), "{m:?} isn't legal here: {moves:?}");
    g.apply(m);
}

/// The discard card each payment choice would put on the bottom of the deck.
fn payment_cards(g: &Game) -> Vec<(Move, u16)> {
    legal(g)
        .iter()
        .map(|m| match m {
            Move::Choose(j) => (*m, g.zone_card(0, 1, *j as u8).expect("a discard card")),
            other => panic!("not a payment choice: {other:?}"),
        })
        .collect()
}

/// The last `n` cards of player 0's deck, top to bottom.
fn deck_bottom(g: &Game, n: usize) -> Vec<String> {
    let deck = names(&player(g, 0)["deck"]);
    deck[deck.len() - n..].to_vec()
}

struct Cards {
    md: u16,
    diablo: u16,
    geese: u16,
    pedro: u16,
    roz: u16,
    mickey: u16,
    thomas: u16,
    action: u16,
}

fn cards(db: &CardDb) -> Cards {
    Cards {
        md: card(db, "Maleficent & Diablo - Evil Incarnate"),
        diablo: card(db, "Diablo - Watchful Raven"),
        geese: card(db, "Abigail & Amelia - Gossiping Geese"),
        pedro: card(db, "Pedro Madrigal - Family Patriarch"),
        roz: card(db, "Roz - Always Watching"),
        mickey: card(db, "Mickey Mouse - True Friend"),
        thomas: card(db, "Thomas O'Malley - Savvy Vagabond"),
        action: card(db, "Hen Wen's Visions"),
    }
}

/// Pay FOOLS! with the discard cards `order`, one at a time: at each choice the player playing her
/// chooses (4.3.2.4), every character card still to be chosen is offered, never an action card (not
/// a character card) and, from the discard, never her own card (current behaviour, OQ-11); she stays
/// where she is until the cost is paid (4.3.3): in the discard (`in_discard`) or on top of the deck.
fn pay_fools(g: &mut Game, c: &Cards, order: &[u16], in_discard: bool) {
    for (n, want) in order.iter().enumerate() {
        assert_eq!((g.active(), g.to_move()), (0, 0), "the player playing her chooses the cards ({n} paid)");
        let offered = payment_cards(g);
        let offered_cards: Vec<u16> = offered.iter().map(|(_, k)| *k).collect();
        let mut left: Vec<u16> = order[n..].to_vec();
        left.sort();
        let mut seen = offered_cards.clone();
        seen.sort();
        assert_eq!(seen, left, "every character card still to choose, and only those ({n} paid)");
        assert!(!offered_cards.contains(&c.action), "not a character card");
        assert!(
            !offered_cards.contains(&c.md),
            "current behaviour (open question OQ-11, not a rules result): her own card isn't offered ({n} paid)"
        );
        let p0 = player(g, 0);
        if in_discard {
            assert!(names(&p0["discard"]).contains(&"Maleficent & Diablo - Evil Incarnate".to_string()), "she stays in the discard");
        } else {
            assert_eq!(names(&p0["deck"])[0], "Maleficent & Diablo - Evil Incarnate", "she stays on top of the deck");
        }
        let pick = offered.iter().find(|(_, k)| k == want).unwrap().0;
        step(g, pick);
    }
}

/// After FOOLS!: she is on top of the Diablo, shifted for free; the 5 cards are on the bottom of the
/// deck in the order chosen, the last one lowest ("in any order"; 4.3.2.4); only the action is left
/// in the discard.
fn assert_fools_paid(g: &Game, ready_ink: u64, order: &[&str]) {
    let p0 = player(g, 0);
    assert!(board_has(g, 0, "Maleficent & Diablo - Evil Incarnate|R|dry|dmg0|at:-|under1"), "{:?}", p0["board"]);
    assert!(!board_has(g, 0, "Diablo - Watchful Raven"), "she is on top of the Diablo: {:?}", p0["board"]);
    assert_eq!(p0["ready_ink"], ready_ink, "she was shifted for free");
    assert_eq!(names(&p0["discard"]), vec!["Hen Wen's Visions".to_string()]);
    assert_eq!(deck_bottom(g, 5), order, "on the bottom in the order chosen, the last one lowest");
}

/// Rapunzel & Flynn Rider - Unlikely Pair quests in a position with `ink` ready ink, Diablo - Watchful
/// Raven in play and 5 other character cards and an action in the discard (`others` the character
/// cards); CLEVER SWAP ("you may draw a card, then choose and discard a card") draws and discards
/// Maleficent & Diablo - Evil Incarnate, and FRESH START ("During your turn, whenever you discard a
/// character card, you may play that character from your discard. (You pay all costs.)") is accepted.
fn fresh_start(c: &Cards, others: &[u16], ink: u8) -> Game {
    let db = db();
    let pair = card(&db, "Rapunzel & Flynn Rider - Unlikely Pair");
    let deck = deck_of(c.action);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[c.md], &[]], 0);
    g.test_ink(0, ink);
    let r = g.test_spawn(0, pair, false, false).unwrap();
    g.test_spawn(0, c.diablo, false, false).unwrap();
    for (n, k) in others.iter().enumerate() {
        g.test_discard(0, *k);
        if n == 1 {
            g.test_discard(0, c.action);
        }
    }
    step(&mut g, Move::Quest(r));
    // CLEVER SWAP: draw (yes), then discard her (hand index 0, before the card drawn).
    step(&mut g, Move::Choose(1));
    assert_eq!(g.hand_card(0, 0), c.md);
    step(&mut g, Move::Choose(0));
    // FRESH START for her: yes.
    step(&mut g, Move::Choose(1));
    g
}

/// FRESH START plays Maleficent & Diablo - Evil Incarnate from the discard paying costs (rules 1.2.1,
/// 4.3.2.1, 4.3.2.2, 1.5.5.2), with no ink: FOOLS! is the only way, and it is offered and works. Her
/// 5 other character cards go to the bottom of the deck in the order her player chooses, and she
/// shifts onto Diablo - Watchful Raven for 0 ⬡. Rust ended FRESH START with no choice: no way to play
/// her was listed.
#[test]
fn a36_fresh_start_offers_fools_from_the_discard() {
    let db = db();
    let c = cards(&db);
    let mut g = fresh_start(&c, &[c.geese, c.pedro, c.roz, c.mickey, c.thomas], 0);
    assert_eq!(legal(&g), vec![Move::Choose(0)], "FRESH START's one way to play her: FOOLS! onto the Diablo");
    step(&mut g, Move::Choose(0));
    pay_fools(&mut g, &c, &[c.thomas, c.geese, c.mickey, c.pedro, c.roz], true);
    settle(&mut g);
    assert_fools_paid(
        &g,
        0,
        &[
            "Thomas O'Malley - Savvy Vagabond",
            "Abigail & Amelia - Gossiping Geese",
            "Mickey Mouse - True Friend",
            "Pedro Madrigal - Family Patriarch",
            "Roz - Always Watching",
        ],
    );
    assert_eq!(names(&player(&g, 0)["hand"]), vec!["Hen Wen's Visions".to_string()], "the card CLEVER SWAP drew");
}

/// With 7 ink FRESH START offers her ink cost (7 ⬡), her Shift 5 ⬡ and FOOLS! (0 ⬡): "you pay all
/// costs" lets her player choose any of them (4.3.2.2, 1.5.5). FOOLS! is listed after the other two,
/// which keep their positions (the first casts her for 7 ⬡, the second shifts her for 5 ⬡). Rust
/// offered only the first two.
#[test]
fn a36_fresh_start_offers_fools_beside_her_ink_cost_and_shift() {
    let db = db();
    let c = cards(&db);
    let g = fresh_start(&c, &[c.geese, c.pedro, c.roz, c.mickey, c.thomas], 7);
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1), Move::Choose(2)], "ink cost, Shift 5, FOOLS!");
    let mut cast = g.clone();
    step(&mut cast, Move::Choose(0));
    settle(&mut cast);
    assert!(board_has(&cast, 0, "Maleficent & Diablo - Evil Incarnate|R|new|dmg0|at:-|under0"), "{:?}", player(&cast, 0)["board"]);
    assert_eq!(player(&cast, 0)["ready_ink"], 0, "7 ⬡");
    let mut shift = g.clone();
    step(&mut shift, Move::Choose(1));
    settle(&mut shift);
    assert!(board_has(&shift, 0, "Maleficent & Diablo - Evil Incarnate|R|dry|dmg0|at:-|under1"), "{:?}", player(&shift, 0)["board"]);
    assert_eq!(player(&shift, 0)["ready_ink"], 2, "5 ⬡");
    assert_eq!(names(&player(&shift, 0)["discard"]).len(), 6, "the character cards stay in the discard");
    let mut fools = g.clone();
    step(&mut fools, Move::Choose(2));
    pay_fools(&mut fools, &c, &[c.roz, c.pedro, c.mickey, c.geese, c.thomas], true);
    settle(&mut fools);
    assert_fools_paid(
        &fools,
        7,
        &[
            "Roz - Always Watching",
            "Pedro Madrigal - Family Patriarch",
            "Mickey Mouse - True Friend",
            "Abigail & Amelia - Gossiping Geese",
            "Thomas O'Malley - Savvy Vagabond",
        ],
    );
}

/// A paid top-of-deck play instruction reveals Maleficent & Diablo - Evil Incarnate: Kristoff's Lute
/// ("⟳, 2 ⬡ — Reveal the top card of your deck. You may play it as if it were in your hand.
/// Otherwise, put it in your discard.") and Dash Parr - Super Fast, FOLLOW ME! ("Whenever this
/// character quests, you may reveal the top card of your deck. If you do, you may play it.
/// Otherwise, put it into your discard. (You pay all costs.)"). With no ink left, FOOLS! is the one
/// way to play her (rules 1.2.1, 4.3.2.1, 4.3.2.2, 1.5.5.2), beside declining: offered, and it works.
/// She stays on top of the deck while the cost is paid (4.3.2.1, 4.3.3); every character card in the
/// discard can pay. Rust offered only the decline (her cards went to the discard).
#[test]
fn a36_a_paid_top_of_deck_reveal_offers_fools() {
    let db = db();
    let c = cards(&db);
    let lute = card(&db, "Kristoff's Lute");
    let dash = card(&db, "Dash Parr - Super Fast");
    for use_lute in [true, false] {
        let mut deck0 = vec![c.md];
        deck0.extend(deck_of(c.action));
        let deck1 = deck_of(c.action);
        let mut g = Game::from_setup(db.clone(), [&deck0, &deck1], [&[], &[]], 0);
        let source = if use_lute {
            g.test_ink(0, 2);
            g.test_spawn(0, lute, false, false).unwrap()
        } else {
            g.test_spawn(0, dash, false, false).unwrap()
        };
        g.test_spawn(0, c.diablo, false, false).unwrap();
        for k in [c.geese, c.pedro, c.action, c.roz, c.mickey, c.thomas] {
            g.test_discard(0, k);
        }
        if use_lute {
            let act = legal(&g).into_iter().find(|m| matches!(m, Move::Activate { slot, .. } if *slot == source)).expect("the Lute");
            step(&mut g, act);
        } else {
            step(&mut g, Move::Quest(source));
            // FOLLOW ME!: reveal (yes).
            step(&mut g, Move::Choose(1));
        }
        let which = if use_lute { "Kristoff's Lute" } else { "Dash Parr - Super Fast" };
        assert_eq!(legal(&g), vec![Move::Decline, Move::Choose(0)], "{which}: decline, or FOOLS! onto the Diablo");
        step(&mut g, Move::Choose(0));
        pay_fools(&mut g, &c, &[c.mickey, c.thomas, c.roz, c.geese, c.pedro], false);
        settle(&mut g);
        assert_fools_paid(
            &g,
            0,
            &[
                "Mickey Mouse - True Friend",
                "Thomas O'Malley - Savvy Vagabond",
                "Roz - Always Watching",
                "Abigail & Amelia - Gossiping Geese",
                "Pedro Madrigal - Family Patriarch",
            ],
        );
        assert_eq!(names(&player(&g, 0)["deck"])[0], "Hen Wen's Visions", "{which}: she left the top of the deck");
    }
}

/// Controls, unchanged by the fix (they pass before and after it).
/// - Kristoff's Lute with only 4 character cards in the discard: FOOLS! can't be paid in full, so it
///   isn't offered (1.5.3); declining puts her into the discard.
/// - FRESH START with 4 other character cards: not offered either, so with no ink nothing is played.
///   Current behaviour (open question OQ-11, not a rules result): her own card, in the discard, isn't
///   counted as the fifth.
/// - Metamorphosis, "Shift a character from your discard for free.": a free play ignores all costs
///   and allows no other alternate cost (6.1.7, 4.3.2.2), so only the free Shift is offered, never
///   FOOLS!, and the character cards stay in the discard.
#[test]
fn a36_controls_four_character_cards_or_a_free_play_offer_no_fools() {
    let db = db();
    let c = cards(&db);
    let lute = card(&db, "Kristoff's Lute");
    let meta = card(&db, "Metamorphosis");

    let mut deck0 = vec![c.md];
    deck0.extend(deck_of(c.action));
    let deck1 = deck_of(c.action);
    let mut g = Game::from_setup(db.clone(), [&deck0, &deck1], [&[], &[]], 0);
    g.test_ink(0, 2);
    let l = g.test_spawn(0, lute, false, false).unwrap();
    g.test_spawn(0, c.diablo, false, false).unwrap();
    for k in [c.geese, c.pedro, c.action, c.roz, c.mickey] {
        g.test_discard(0, k);
    }
    let act = legal(&g).into_iter().find(|m| matches!(m, Move::Activate { slot, .. } if *slot == l)).expect("the Lute");
    step(&mut g, act);
    assert_eq!(legal(&g), vec![Move::Decline], "4 character cards can't pay FOOLS!");
    step(&mut g, Move::Decline);
    settle(&mut g);
    assert!(names(&player(&g, 0)["discard"]).contains(&"Maleficent & Diablo - Evil Incarnate".to_string()));

    let g = fresh_start(&c, &[c.geese, c.pedro, c.roz, c.mickey], 0);
    assert!(g.is_settled(), "current behaviour (OQ-11): nothing to play her with: {:?}", legal(&g));
    assert!(names(&player(&g, 0)["discard"]).contains(&"Maleficent & Diablo - Evil Incarnate".to_string()));

    let deck = deck_of(c.action);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[meta], &[]], 0);
    g.test_ink(0, 3);
    g.test_spawn(0, c.diablo, false, false).unwrap();
    for k in [c.geese, c.pedro, c.md, c.action, c.roz, c.mickey, c.thomas] {
        g.test_discard(0, k);
    }
    let play = legal(&g)
        .into_iter()
        .find(|m| matches!(m, Move::Play { hand: 0, how: How::Cast { exerted: false } }))
        .expect("Metamorphosis");
    step(&mut g, play);
    assert_eq!(legal(&g), vec![Move::Choose(0)], "the free Shift onto the Diablo, and no FOOLS!");
    step(&mut g, Move::Choose(0));
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Maleficent & Diablo - Evil Incarnate|R|dry|dmg0|at:-|under1"), "{:?}", p0["board"]);
    assert_eq!(names(&p0["discard"]).len(), 7, "nothing paid: the 5 character cards stay, with the action and Metamorphosis");
}
