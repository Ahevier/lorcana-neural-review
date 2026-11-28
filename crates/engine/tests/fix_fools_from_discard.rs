//! Unit fools_from_discard (known issue A36, the discard half): Maleficent & Diablo - Evil Incarnate,
//! FOOLS!: "You may put 5 character cards from your discard on the bottom of your deck in any order
//! to shift this character for free." The Horned King - Merciless Master, CAULDRON'S POWER: "While
//! this character is exerted, you may play characters from your discard. If you do, they enter play
//! exerted. (You pay all costs.)" Rules references are to references/rules-2026-10.txt; the card
//! text governs (1.2.1: CAULDRON'S POWER lets characters be played from the discard, which 4.3.2
//! otherwise limits to the hand). Playing her from the discard, her player announces her and reveals
//! her from the discard (4.3.2.1), then chooses how to play her, for her ink cost or an alternate
//! cost (4.3.2.2); FOOLS! is one of her alternate costs (1.5.5, 1.5.5.2: "Shifting a character (see
//! 8.10) is an alternate cost"), so it is offered from the discard as from the hand. The cost must
//! be paid in full (1.5.3) by the player playing her, as the card says (4.3.2.4). "They enter play
//! exerted" applies to her when shifted (8.10.3). Rust offered FOOLS! from the hand only.
//!
//! Current behaviour, not a rules result: her own card isn't counted among the 5 or offered as one
//! of them. That is the task file's reading and Python's (play_rules.py counts
//! `c.instance!=cid.instance`). Whether the card being played can pay its own FOOLS! cost is an open
//! question the text doesn't decide (the unit report's open question): FOOLS! has no "other"
//! (6.1.6), and 4.3.2 covers a card that changes zones while it is being played. The assertions
//! that depend on it say so; every other copy of her in the discard counts like any character card.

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

/// The moves that play a card from another zone than the hand (the discard, or under an item).
fn plays_from(g: &Game, zone: u8) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::PlayRule { zone: z, .. } if *z == zone)).collect()
}

/// Those that play `card`, split into FOOLS! moves (the card's own cost rule named in `cost`) and
/// the others (paid, `cost` 255).
fn plays_of(g: &Game, zone: u8, card: u16) -> (Vec<Move>, Vec<Move>) {
    plays_from(g, zone)
        .into_iter()
        .filter(|m| matches!(m, Move::PlayRule { zone, index, perm, .. } if g.play_rule_card(0, *zone, *index, *perm) == Some(card)))
        .partition(|m| matches!(m, Move::PlayRule { cost, .. } if *cost != 255))
}

/// The discard card each payment choice would put on the bottom of the deck.
fn payment_cards(g: &Game) -> Vec<(Move, u16)> {
    g.legal()
        .as_slice()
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

/// The Horned King - Merciless Master exerted (CAULDRON'S POWER) and Diablo - Watchful Raven in
/// p0's play, the discard holding Maleficent & Diablo - Evil Incarnate among 5 other character cards
/// (and an action), no ink: FOOLS! is offered from the discard, one move onto the Diablo (rules
/// 1.2.1, 1.5.5.2, 4.3.2.2, 8.10.1). The player playing her chooses the 5 cards, one at a time
/// (4.3.2.4), never the action (not a character card); each goes to the bottom of the deck under
/// the ones before it ("in any order": the order chosen), and `to_move` is that player at every
/// choice. Her own card isn't offered either: current behaviour, the task file's and Python's
/// reading of the open self-payment question, not a rules result. She stays in the discard until
/// the cost is paid (4.3.3), then shifts for free onto the Diablo and enters play exerted
/// (CAULDRON'S POWER, 8.10.3), dry on a dry base (8.10.4).
#[test]
fn maleficent_and_diablo_fools_from_the_discard_under_the_horned_king() {
    let db = db();
    let md = card(&db, "Maleficent & Diablo - Evil Incarnate");
    let king = card(&db, "The Horned King - Merciless Master");
    let diablo = card(&db, "Diablo - Watchful Raven");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let roz = card(&db, "Roz - Always Watching");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let action = card(&db, "Hen Wen's Visions");
    let deck = deck_of(action);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let k = g.test_spawn(0, king, true, false).unwrap();
    let d = g.test_spawn(0, diablo, false, false).unwrap();
    for c in [geese, pedro, md, roz, action, mickey, thomas] {
        g.test_discard(0, c);
    }
    let (fools, paid) = plays_of(&g, 1, md);
    assert!(paid.is_empty(), "no ink for her ink cost or Shift 5: {paid:?}");
    assert_eq!(fools.len(), 1, "{fools:?}");
    assert!(
        matches!(fools[0], Move::PlayRule { zone: 1, index: 2, how: How::Shift { onto, exerted: true }, perm, .. } if onto == d && perm == k),
        "onto the Diablo, entering exerted, through the Horned King: {:?}",
        fools[0]
    );
    g.apply(fools[0]);
    let order = [thomas, geese, mickey, pedro, roz];
    for (n, want) in order.iter().enumerate() {
        assert_eq!((g.active(), g.to_move()), (0, 0), "the player playing her chooses the cards ({n} paid)");
        let offered = payment_cards(&g);
        let cards: Vec<u16> = offered.iter().map(|(_, c)| *c).collect();
        assert_eq!(cards.len(), 5 - n, "every other character card left: {cards:?}");
        assert!(
            !cards.contains(&md),
            "current behaviour (open question, not a rules result): her own card isn't offered ({n} paid)"
        );
        assert!(!cards.contains(&action), "not a character card");
        assert!(names(&player(&g, 0)["discard"]).contains(&"Maleficent & Diablo - Evil Incarnate".to_string()), "she stays in the discard until the cost is paid");
        let pick = offered.iter().find(|(_, c)| c == want).unwrap().0;
        g.apply(pick);
    }
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Maleficent & Diablo - Evil Incarnate|X|dry|dmg0|at:-|under1"), "{:?}", p0["board"]);
    assert!(!board_has(&g, 0, "Diablo - Watchful Raven"), "she is on top of the Diablo: {:?}", p0["board"]);
    assert!(g.test_exerted(k), "the Horned King stays exerted");
    assert_eq!(p0["ready_ink"], 0, "for free");
    assert_eq!(names(&p0["discard"]), vec!["Hen Wen's Visions".to_string()]);
    assert_eq!(
        deck_bottom(&g, 5),
        vec![
            "Thomas O'Malley - Savvy Vagabond",
            "Abigail & Amelia - Gossiping Geese",
            "Mickey Mouse - True Friend",
            "Pedro Madrigal - Family Patriarch",
            "Roz - Always Watching"
        ],
        "on the bottom in the order chosen, the last one lowest"
    );
}

/// Maleficent & Diablo - Evil Incarnate in the discard with 4, then 5, other character cards.
/// With 4, FOOLS! isn't offered from the discard because her own card isn't counted among the 5:
/// current behaviour (the task file's and Python's reading of the open self-payment question), not
/// a rules result; counted, she would make the fifth (rule 1.5.3: "If a card's cost can't be paid
/// in its entirety, then the card can't be played."). Her Shift 5 ⬡ is offered either way, paid in
/// ink (CAULDRON'S POWER: "You pay all costs"), and she enters play exerted (8.10.3). With a fifth
/// other character card FOOLS! is offered: 5 other character cards pay it in full on any reading.
#[test]
fn maleficent_and_diablo_fools_from_the_discard_with_four_or_five_other_character_cards() {
    let db = db();
    let md = card(&db, "Maleficent & Diablo - Evil Incarnate");
    let king = card(&db, "The Horned King - Merciless Master");
    let diablo = card(&db, "Diablo - Watchful Raven");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let action = card(&db, "Hen Wen's Visions");
    let deck = deck_of(action);
    let setup = |extra: &[u16]| {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_spawn(0, king, true, false).unwrap();
        let d = g.test_spawn(0, diablo, false, false).unwrap();
        for c in [geese, md, pedro, action, geese, pedro].iter().chain(extra) {
            g.test_discard(0, *c);
        }
        g.test_ink(0, 5);
        (g, d)
    };
    let (mut g, d) = setup(&[]);
    let (fools, paid) = plays_of(&g, 1, md);
    assert!(
        fools.is_empty(),
        "current behaviour (open question, not a rules result): her own card isn't counted, so 4 other character cards don't pay it: {fools:?}"
    );
    let shift: Vec<Move> =
        paid.iter().copied().filter(|m| matches!(m, Move::PlayRule { how: How::Shift { onto, exerted: true }, .. } if *onto == d)).collect();
    assert_eq!(shift.len(), 1, "her Shift 5 from the discard, paid in ink: {paid:?}");
    g.apply(shift[0]);
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Maleficent & Diablo - Evil Incarnate|X|dry|dmg0|at:-|under1"), "{:?}", p0["board"]);
    assert_eq!(p0["ready_ink"], 0, "5 ⬡ paid");
    assert_eq!(names(&p0["discard"]).len(), 5, "the character cards stay in the discard: {:?}", p0["discard"]);
    let (g, d) = setup(&[geese]);
    let (fools, _) = plays_of(&g, 1, md);
    assert!(
        matches!(fools[..], [Move::PlayRule { zone: 1, index: 1, how: How::Shift { onto, exerted: true }, .. }] if onto == d),
        "5 other character cards pay it: {fools:?}"
    );
}

/// CAULDRON'S POWER works "While this character is exerted" (6.1.13.5: a "while" ability applies
/// only while its condition is true). With The Horned King - Merciless Master ready, nothing is
/// played from the discard: neither FOOLS! nor Shift 5 ⬡, with 5 ink and 5 other character cards.
#[test]
fn maleficent_and_diablo_nothing_from_the_discard_while_the_horned_king_is_ready() {
    let db = db();
    let md = card(&db, "Maleficent & Diablo - Evil Incarnate");
    let king = card(&db, "The Horned King - Merciless Master");
    let diablo = card(&db, "Diablo - Watchful Raven");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let k = g.test_spawn(0, king, false, false).unwrap();
    g.test_spawn(0, diablo, false, false).unwrap();
    for c in [md, geese, geese, geese, geese, geese] {
        g.test_discard(0, c);
    }
    g.test_ink(0, 5);
    assert!(plays_from(&g, 1).is_empty(), "{:?}", plays_from(&g, 1));
    // The same position with him exerted offers both.
    g.apply(Move::Quest(k));
    settle(&mut g);
    let (fools, paid) = plays_of(&g, 1, md);
    assert_eq!((fools.len(), paid.len()), (1, 1), "{fools:?} {paid:?}");
}

/// Remember Me: "For the rest of this turn, you may play characters from your discard. If you do,
/// they enter play exerted and you can't play characters with the same name as characters you
/// played this way this turn." A permission of the turn, not of a card in play: FOOLS! is offered
/// through it too, she enters play exerted, and once the cost is paid and she is played, her names
/// are locked for the turn: she is named Maleficent, Diablo and Maleficent & Diablo (5.2.6.1), so
/// Maleficent - Exultant Spellcaster can't follow her from the discard.
#[test]
fn maleficent_and_diablo_fools_from_the_discard_under_remember_me() {
    let db = db();
    let md = card(&db, "Maleficent & Diablo - Evil Incarnate");
    let remember = card(&db, "Remember Me");
    let diablo = card(&db, "Diablo - Watchful Raven");
    let spellcaster = card(&db, "Maleficent - Exultant Spellcaster");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let action = card(&db, "Hen Wen's Visions");
    let deck = deck_of(action);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[remember], &[]], 0);
    let d = g.test_spawn(0, diablo, false, false).unwrap();
    for c in [geese, geese, md, geese, geese, geese, spellcaster] {
        g.test_discard(0, c);
    }
    g.test_ink(0, 7);
    assert!(plays_from(&g, 1).is_empty());
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    settle(&mut g);
    assert_eq!(plays_of(&g, 1, spellcaster).1.len(), 1, "Maleficent - Exultant Spellcaster is playable from the discard");
    let (fools, _) = plays_of(&g, 1, md);
    assert!(matches!(fools[..], [Move::PlayRule { zone: 1, index: 2, how: How::Shift { onto, exerted: true }, .. }] if onto == d), "{fools:?}");
    g.apply(fools[0]);
    for n in 0..5 {
        let offered = payment_cards(&g);
        assert_eq!(
            offered.len(),
            6 - n,
            "the Geese left and Maleficent - Exultant Spellcaster; her own card isn't offered (current behaviour, open question): {offered:?}"
        );
        assert!(offered.iter().all(|(_, c)| *c == geese || *c == spellcaster), "{offered:?}");
        g.apply(offered.iter().find(|(_, c)| *c == geese).unwrap().0);
    }
    settle(&mut g);
    assert!(board_has(&g, 0, "Maleficent & Diablo - Evil Incarnate|X|dry|dmg0|at:-|under1"), "{:?}", player(&g, 0)["board"]);
    assert_eq!(player(&g, 0)["ready_ink"], 1, "6 ⬡ for Remember Me, nothing for her");
    assert!(plays_of(&g, 1, spellcaster).1.is_empty(), "the name Maleficent is locked: {:?}", plays_from(&g, 1));
}

/// The Black Cauldron, RISE AND JOIN ME!: "⟳, 1 ⬡ — This turn, you may play characters from under
/// this item." With Maleficent & Diablo - Evil Incarnate under it (THE CAULDRON CALLS put her there
/// faceup) and 5 character cards in the discard, FOOLS! is offered from under the item: the 5 cards
/// go to the bottom of the deck and she shifts for free onto the Diablo, ready (this permission
/// doesn't exert).
#[test]
fn maleficent_and_diablo_fools_from_under_the_black_cauldron() {
    let db = db();
    let md = card(&db, "Maleficent & Diablo - Evil Incarnate");
    let cauldron = card(&db, "The Black Cauldron");
    let diablo = card(&db, "Diablo - Watchful Raven");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let d = g.test_spawn(0, diablo, false, false).unwrap();
    let c = g.test_spawn(0, cauldron, false, false).unwrap();
    g.test_discard(0, md);
    g.test_ink(0, 2);
    let activations = |g: &Game| -> Vec<Move> {
        g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot, .. } if *slot == c)).collect()
    };
    g.apply(activations(&g)[0]);
    settle(&mut g);
    assert!(board_has(&g, 0, "The Black Cauldron|X|-|dmg0|at:-|under1|"), "{:?}", player(&g, 0)["board"]);
    for _ in 0..5 {
        g.test_discard(0, geese);
    }
    g.test_ready(c);
    g.apply(activations(&g)[1]);
    settle(&mut g);
    let (fools, paid) = plays_of(&g, 2, md);
    assert!(paid.is_empty(), "no ink left: {paid:?}");
    assert!(matches!(fools[..], [Move::PlayRule { zone: 2, index: 0, how: How::Shift { onto, exerted: false }, .. }] if onto == d), "{fools:?}");
    g.apply(fools[0]);
    for left in (1..=5).rev() {
        let offered = payment_cards(&g);
        assert_eq!(offered.len(), left);
        g.apply(offered[0].0);
    }
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Maleficent & Diablo - Evil Incarnate|R|dry|dmg0|at:-|under1"), "{:?}", p0["board"]);
    assert!(board_has(&g, 0, "The Black Cauldron|X|-|dmg0|at:-|under0|"), "{:?}", p0["board"]);
    assert!(names(&p0["discard"]).is_empty());
    assert_eq!(deck_bottom(&g, 5), vec!["Abigail & Amelia - Gossiping Geese"; 5]);
}

/// Two copies of Maleficent & Diablo - Evil Incarnate in the discard with 4 other character cards
/// (and an action), The Horned King - Merciless Master exerted, Diablo - Watchful Raven in play, no
/// ink. FOOLS! asks for "5 character cards from your discard": her other copy is one, a character
/// card in the discard that isn't the card being played, so it counts toward the 5 and can be
/// chosen on any reading of the open self-payment question. FOOLS! is offered for each copy (rules
/// 1.2.1, 1.5.3, 1.5.5.2, 4.3.2.2), and with the second copy being played the first is offered and
/// goes to the bottom of the deck in the order chosen (4.3.2.4). The copy being played is left out
/// by its place in the discard, not by its name; that it is left out at all is current behaviour
/// (the task file's and Python's reading of the open question), not a rules result.
#[test]
fn maleficent_and_diablo_fools_from_the_discard_counts_her_other_copy() {
    let db = db();
    let md = card(&db, "Maleficent & Diablo - Evil Incarnate");
    let king = card(&db, "The Horned King - Merciless Master");
    let diablo = card(&db, "Diablo - Watchful Raven");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let roz = card(&db, "Roz - Always Watching");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let action = card(&db, "Hen Wen's Visions");
    let deck = deck_of(action);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let k = g.test_spawn(0, king, true, false).unwrap();
    let d = g.test_spawn(0, diablo, false, false).unwrap();
    // The discard by index: 0 the Geese, 1 her first copy, 2 Pedro, 3 her second copy, 4 Roz,
    // 5 Mickey, 6 the action.
    for c in [geese, md, pedro, md, roz, mickey, action] {
        g.test_discard(0, c);
    }
    let (fools, paid) = plays_of(&g, 1, md);
    assert!(paid.is_empty(), "no ink for her ink cost or Shift 5: {paid:?}");
    let indexes: Vec<u8> = fools
        .iter()
        .map(|m| match *m {
            Move::PlayRule { zone: 1, index, how: How::Shift { onto, exerted: true }, perm, .. } if onto == d && perm == k => index,
            other => panic!("not FOOLS! onto the Diablo through the Horned King: {other:?}"),
        })
        .collect();
    assert_eq!(indexes, vec![1, 3], "FOOLS! for each copy: the 4 other character cards and her other copy make 5: {fools:?}");
    // The discard index and card of each payment choice.
    let choices = |g: &Game| -> Vec<(u16, u16)> {
        payment_cards(g)
            .into_iter()
            .map(|(m, c)| match m {
                Move::Choose(j) => (j, c),
                other => panic!("not a payment choice: {other:?}"),
            })
            .collect()
    };
    g.apply(fools[1]);
    assert_eq!((g.active(), g.to_move()), (0, 0), "the player playing her chooses the cards");
    let offered = choices(&g);
    assert!(offered.contains(&(1, md)), "her other copy is a character card in the discard: it can pay: {offered:?}");
    assert!(!offered.iter().any(|(_, c)| *c == action), "not a character card: {offered:?}");
    assert!(
        offered.len() == 5 && !offered.iter().any(|(j, _)| *j == 3),
        "current behaviour (open question, not a rules result): the copy being played (index 3) isn't offered: {offered:?}"
    );
    g.apply(Move::Choose(1));
    // The copy being played is now at index 2, after the Geese and Pedro.
    let offered = choices(&g);
    assert!(
        offered.len() == 4 && !offered.iter().any(|(_, c)| *c == md),
        "current behaviour (open question, not a rules result): with her other copy paid, the copy being played isn't offered: {offered:?}"
    );
    for want in [roz, geese, mickey, pedro] {
        let pick = payment_cards(&g).iter().find(|(_, c)| *c == want).unwrap().0;
        g.apply(pick);
    }
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Maleficent & Diablo - Evil Incarnate|X|dry|dmg0|at:-|under1"), "{:?}", p0["board"]);
    assert!(!board_has(&g, 0, "Diablo - Watchful Raven"), "she is on top of the Diablo: {:?}", p0["board"]);
    assert_eq!(p0["ready_ink"], 0, "for free");
    assert_eq!(names(&p0["discard"]), vec!["Hen Wen's Visions".to_string()], "the copy played left the discard, the other paid");
    assert_eq!(
        deck_bottom(&g, 5),
        vec![
            "Maleficent & Diablo - Evil Incarnate",
            "Roz - Always Watching",
            "Abigail & Amelia - Gossiping Geese",
            "Mickey Mouse - True Friend",
            "Pedro Madrigal - Family Patriarch"
        ],
        "her other copy and the 4 on the bottom in the order chosen, the last one lowest"
    );
}
