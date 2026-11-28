//! Unit port-A04 (issue A04): Bruno Madrigal - Undetected Uncle, YOU JUST HAVE TO SEE IT ("⟳ — Name
//! a card, then reveal the top card of your deck. If it's the named card, put it into your hand and
//! gain 3 lore. Otherwise, put it on the top of your deck.") names a card name, never a version
//! (rules 5.2.6, 5.2.6.1, 5.2.6.2 Example B, 5.2.6.3), and the names it offers say nothing about the
//! order of the deck, a private zone (7.2.2). Rules references are to references/rules-2026-10.txt;
//! card text is the cards' current text (1.1.5).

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

fn activation_of(g: &Game, slot: u8) -> Option<Move> {
    g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot))
}

/// Player 0 has Bruno Madrigal - Undetected Uncle in play (ready and dry), `hand` in hand and the
/// deck `top` (top first) over 40 Hen Wen's Visions, and uses YOU JUST HAVE TO SEE IT, naming the
/// name with id `named` (`CardDb::names`) if given. Returns the moves offered for the naming, then
/// player 0's hand, lore and deck (top first) once everything has resolved.
fn bruno_names(db: &std::sync::Arc<CardDb>, top: &[u16], hand: &[u16], named: Option<u16>) -> (Vec<Move>, Vec<String>, i64, Vec<String>) {
    let bruno = card(db, "Bruno Madrigal - Undetected Uncle");
    let filler = card(db, "Hen Wen's Visions");
    let mut deck = top.to_vec();
    deck.extend(deck_of(filler));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [hand, &[]], 0);
    let b = g.test_spawn(0, bruno, false, false).unwrap();
    g.apply(activation_of(&g, b).expect("Bruno can use it"));
    let offered: Vec<Move> = g.legal().as_slice().to_vec();
    if let Some(n) = named {
        g.apply(Move::Choose(n));
    }
    settle(&mut g);
    let p = player(&g, 0);
    (offered, names(&p["hand"]), p["lore"].as_i64().unwrap(), names(&p["deck"]))
}

/// Bruno Madrigal - Undetected Uncle, YOU JUST HAVE TO SEE IT. Rule 5.2.6: "An effect that looks for
/// a card with a specified name looks only at this line and ignores the version (see 5.3.6.1). The
/// whole character or location name must be the same as the specified name to be a match." 5.2.6.1:
/// a character with an ampersand also has each singular name, and "the specified name must exactly
/// match one of the names on the card". 5.2.6.2 Example B is this ability: naming "Flotsam" matches
/// Flotsam & Jetsam; naming "Flotsam & Jetsam" doesn't match Flotsam. 5.2.6.3: Chip 'n' Dale -
/// Recovery Rangers is treated as having the ampersand. Before this fix the engine named a card and
/// compared full names (lab_reveal.rs `rv_resume`, RV_NAME: `full_name`; `look_moves`, RV_NAME:
/// `Choose(card id)`), so "Boo" couldn't be named and Boo - Human Child never matched Boo - In
/// Disguise. The branch's test
/// (audit-card-names efcc3fe), with the rules' own examples added at the end. `Choose(n)` names the
/// name with id `n` in `CardDb::names`.
#[test]
fn bruno_undetected_uncle_names_a_name_not_a_version() {
    let db = db();
    let disguise = card(&db, "Boo - In Disguise");
    let human = card(&db, "Boo - Human Child");
    let pair = card(&db, "Sulley & Boo - Scare Buddies");
    let name = |n: &str| db.names.get(n).unwrap_or_else(|| panic!("no name {n}"));
    let use_it = |top: &[u16], named: Option<u16>| bruno_names(&db, top, &[human], named);
    // Boo - In Disguise is a Boo, whatever version the player has in mind.
    let (offered, hand, lore, deck) = use_it(&[disguise, pair], Some(name("Boo")));
    assert!(hand.contains(&"Boo - In Disguise".to_string()), "5.2.6: naming Boo matches Boo - In Disguise; hand {hand:?}");
    assert_eq!(lore, 3, "5.2.6: naming Boo matches Boo - In Disguise, 3 lore");
    assert_eq!(deck[0], "Sulley & Boo - Scare Buddies");
    // A name, not a version: each name once, in name order, and the same list whatever the order
    // of the deck (it says nothing about the deck).
    let ids: Vec<u16> = offered.iter().map(|m| if let Move::Choose(n) = m { *n } else { panic!("{m:?}") }).collect();
    assert!(ids.windows(2).all(|w| w[0] < w[1]), "sorted, no repeats: {ids:?}");
    for n in ["Boo", "Sulley", "Sulley & Boo", "Bruno Madrigal", "Hen Wen's Visions"] {
        assert!(ids.contains(&name(n)), "{n} is offered");
    }
    assert_eq!(ids.len(), 6, "the player's five names and one name none of their cards has");
    let other = *ids.iter().find(|n| !["Boo", "Sulley", "Sulley & Boo", "Bruno Madrigal", "Hen Wen's Visions"].iter().any(|s| name(s) == **n)).unwrap();
    assert_eq!(use_it(&[pair, disguise], None).0, offered, "another deck order offers the same names");
    // Sulley & Boo is a character named Sulley, one named Boo and one named Sulley & Boo (5.2.6.2
    // Example A): each name matches it.
    for n in ["Boo", "Sulley", "Sulley & Boo"] {
        let (_, hand, lore, _) = use_it(&[pair, disguise], Some(name(n)));
        assert!(hand.contains(&"Sulley & Boo - Scare Buddies".to_string()), "naming {n}: {hand:?}");
        assert_eq!(lore, 3, "naming {n}");
    }
    // Naming Sulley & Boo doesn't match Boo - In Disguise (Example B: "Flotsam & Jetsam" isn't
    // Flotsam), and a name none of the player's cards has never matches: the card stays on top.
    for n in [name("Sulley & Boo"), name("Sulley"), other] {
        let (_, hand, lore, deck) = use_it(&[disguise, pair], Some(n));
        assert_eq!(hand, vec!["Boo - Human Child".to_string()]);
        assert_eq!(lore, 0);
        assert_eq!(deck[0], "Boo - In Disguise");
    }

    // The rules' own examples, with the printed cards. 5.2.6.2 Example B: naming "Flotsam" (or
    // "Jetsam", or "Flotsam & Jetsam") matches Flotsam & Jetsam - Entangling Eels; naming "Flotsam &
    // Jetsam" doesn't match Flotsam - Ursula's Spy, which stays on top. Each name named is a name of
    // one of the player's own cards, so it is offered.
    let eels = card(&db, "Flotsam & Jetsam - Entangling Eels");
    let flotsam = card(&db, "Flotsam - Ursula's Spy");
    for n in ["Flotsam", "Jetsam", "Flotsam & Jetsam"] {
        let (offered, hand, lore, _) = bruno_names(&db, &[eels], &[flotsam], Some(name(n)));
        assert!(offered.contains(&Move::Choose(name(n))), "5.2.6.2 Example B: {n} can be named: {offered:?}");
        assert!(hand.contains(&"Flotsam & Jetsam - Entangling Eels".to_string()), "5.2.6.2 Example B: naming {n}: {hand:?}");
        assert_eq!(lore, 3, "5.2.6.2 Example B: naming {n}");
    }
    let (_, hand, lore, deck) = bruno_names(&db, &[flotsam], &[eels], Some(name("Flotsam & Jetsam")));
    assert_eq!((hand, lore), (vec!["Flotsam & Jetsam - Entangling Eels".to_string()], 0), "5.2.6.2 Example B: Flotsam & Jetsam isn't Flotsam");
    assert_eq!(deck[0], "Flotsam - Ursula's Spy", "5.2.6.2 Example B: Flotsam is put back on top");
    // 5.2.6 Example B (The Sorcerer's Hat, the same naming): naming "Lucky" doesn't match Lucky Dime.
    let dime = card(&db, "Lucky Dime");
    let lucky = card(&db, "Lucky - The 15th Puppy");
    let (offered, hand, lore, deck) = bruno_names(&db, &[dime], &[lucky], Some(name("Lucky")));
    assert!(offered.contains(&Move::Choose(name("Lucky"))), "Lucky can be named: {offered:?}");
    assert_eq!((hand, lore), (vec!["Lucky - The 15th Puppy".to_string()], 0), "5.2.6 Example B: Lucky isn't Lucky Dime");
    assert_eq!(deck[0], "Lucky Dime");
    // 5.2.6.3: Chip 'n' Dale - Recovery Rangers is named Chip, Dale and Chip 'n' Dale.
    let rangers = card(&db, "Chip 'n' Dale - Recovery Rangers");
    for n in ["Chip", "Dale", "Chip 'n' Dale"] {
        let (_, hand, lore, _) = bruno_names(&db, &[rangers], &[], Some(name(n)));
        assert_eq!((hand, lore), (vec!["Chip 'n' Dale - Recovery Rangers".to_string()], 3), "5.2.6.3: naming {n}");
    }
}

/// Rule 7.2.2: "The deck is a private zone. The cards in a player's deck remain facedown at all
/// times and in a single pile. Players can't look at or change the order of cards in their decks
/// during a game." Any name may be named for Bruno Madrigal - Undetected Uncle's YOU JUST HAVE TO
/// SEE IT, so the names offered can't depend on the order of the deck. Before this fix the engine
/// listed the deck's cards from the top down (lab_reveal.rs `look_moves`, RV_NAME), so its first
/// option was the hidden top card. The names offered are the same, each once and in name-id order,
/// whatever the order of the deck.
#[test]
fn bruno_undetected_uncle_offers_the_same_names_whatever_the_deck_order() {
    let db = db();
    let disguise = card(&db, "Boo - In Disguise");
    let human = card(&db, "Boo - Human Child");
    let pair = card(&db, "Sulley & Boo - Scare Buddies");
    let filler = card(&db, "Hen Wen's Visions");
    let offered = |top: &[u16]| bruno_names(&db, top, &[human], None).0;
    let first = offered(&[disguise, pair]);
    // The two Boos swapped, then both under eight Hen Wen's Visions (a deck of 50, under the
    // 60-card zone limit).
    let mut buried = vec![filler; 8];
    buried.extend([pair, disguise]);
    for top in [vec![pair, disguise], buried] {
        assert_eq!(offered(top.as_slice()), first, "7.2.2: the names offered say nothing about the order of the deck");
    }
    let ids: Vec<u16> = first.iter().map(|m| if let Move::Choose(n) = m { *n } else { panic!("{m:?}") }).collect();
    assert!(ids.windows(2).all(|w| w[0] < w[1]), "each name once, in name order: {ids:?}");
}
