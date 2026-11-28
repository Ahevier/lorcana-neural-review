//! Unit port-A19 (KNOWN-ISSUES A19): Woody - Leader of the Toys may take a Toy character card.
//! Rules references are to references/rules-2026-10.txt.
//!
//! The card text governs (1.2.1), in its current version (1.1.5). LET'S GO HOME reads: "When you
//! play this character, look at the top 4 cards of your deck. You may reveal a Toy character card
//! or a location card named Andy's Room and put it into your hand. Put the rest on the bottom of your
//! deck in any order." Its alternatives are "a Toy character card" and "a location card named Andy's
//! Room": "named Andy's Room" qualifies the noun phrase it follows, the location card, and a name
//! test looks only at the card's name line (5.2.6). The program had the name beside `any_of`, so
//! both alternatives needed it and no Toy character could ever be taken. The fix is in the compiler
//! (rules_catalog.py `card_filter`); this engine reads the regenerated program
//! (data/executable.min.json) with its `any_of` filter as it is (`card_matches`, lab_reveal.rs).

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

/// Woody - Leader of the Toys, LET'S GO HOME (1.2.1, 5.2.6): "… You may reveal a Toy character card
/// or a location card named Andy's Room and put it into your hand. Put the rest on the bottom of
/// your deck in any order." With Buzz Lightyear - Space Ranger (a Toy character card), Andy's Room -
/// Home Base, White Agony Plains - Golden Lagoon (another location) and Abuelita - Loving
/// Grandmother (not a Toy) on top, the player may take Buzz or Andy's Room, or neither; Buzz goes
/// into the hand and the rest to the bottom. Only Andy's Room was offered.
#[test]
fn pm6_woody_may_take_a_toy_character_or_andys_room() {
    let db = db();
    let woody = card(&db, "Woody - Leader of the Toys");
    let buzz = card(&db, "Buzz Lightyear - Space Ranger");
    let room = card(&db, "Andy's Room - Home Base");
    let plains = card(&db, "White Agony Plains - Golden Lagoon");
    let abuelita = card(&db, "Abuelita - Loving Grandmother");
    let mut d0 = vec![buzz, room, plains, abuelita];
    d0.extend(deck_of(card(&db, "Hen Wen's Visions")));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let offered = |pick: Option<u16>| {
        let mut g = Game::from_setup(db.clone(), [&d0, &deck], [&[woody], &[]], 0);
        g.test_ink(0, 4);
        play(&mut g, woody);
        let mut seen = Vec::new();
        for _ in 0..32 {
            if g.is_settled() {
                break;
            }
            let moves = g.legal().as_slice().to_vec();
            if seen.is_empty() && moves.contains(&Move::Decline) {
                seen = moves.clone();
            }
            let m = match pick {
                Some(i) if !seen.is_empty() && moves.contains(&Move::Choose(i)) && moves.contains(&Move::Decline) => Move::Choose(i),
                _ => moves[0],
            };
            g.apply(m);
        }
        assert!(g.is_settled(), "did not settle");
        let p0 = player(&g, 0);
        (seen, names(&p0["hand"]), names(&p0["deck"]))
    };
    let (seen, _, _) = offered(None);
    assert!(seen.contains(&Move::Choose(0)), "Buzz Lightyear, a Toy character card: {seen:?}");
    assert!(seen.contains(&Move::Choose(1)), "Andy's Room: {seen:?}");
    assert!(!seen.contains(&Move::Choose(2)) && !seen.contains(&Move::Choose(3)), "not another location or a non-Toy: {seen:?}");
    let (_, hand, deck) = offered(Some(0));
    assert_eq!(hand, vec!["Buzz Lightyear - Space Ranger".to_string()]);
    let mut bottom = deck[deck.len() - 3..].to_vec();
    bottom.sort();
    let mut rest = vec![
        "Abuelita - Loving Grandmother".to_string(),
        "Andy's Room - Home Base".to_string(),
        "White Agony Plains - Golden Lagoon".to_string(),
    ];
    rest.sort();
    assert_eq!(bottom, rest, "the rest on the bottom");
}
