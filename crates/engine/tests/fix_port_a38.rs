//! Unit port-A38 (issues A38 and D11): Roz - Always Watching's faceup deck top is public
//! information. Rules references are to references/rules-2026-10.txt.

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

/// Roz - Always Watching, ALWAYS: "Each opponent plays with the top card of their deck faceup."
/// The card's text supersedes the rule that a deck stays facedown (rules 1.2.1, 7.2.2): the
/// opponent's top card is faceup, so it is publicly known to all players, its owner included
/// (5.1.1.9), and only that card of the deck stops being private (7.1.3). `lab.rs` compiled the
/// rule to nothing, so `determinize` dealt a random card onto that deck's top (A38). Now
/// `public_deck_top` names the card, `determinize` keeps it on top from either player's view and
/// reshuffles only the rest, and once Roz leaves play the top card is hidden again. The deck order
/// itself is unchanged.
#[test]
fn roz_always_watching_shows_each_opponents_top_card() {
    let db = db();
    let roz = card(&db, "Roz - Always Watching");
    let hades = card(&db, "Hades - King of Olympus");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let visions = card(&db, "Hen Wen's Visions");
    let mut d1 = vec![hades];
    d1.extend((0..30).map(|i| if i % 2 == 0 { geese } else { visions }));
    let d0 = deck_of(visions);
    let mut g = Game::from_setup(db.clone(), [&d0, &d1], [&[], &[geese, visions]], 0);
    let deck_after = |g: &Game, viewer: u8, seed: u64| -> Vec<String> {
        let h = g.determinize(viewer, &mut Rng::new(seed));
        names(&h.summary()["players"][1]["deck"])
    };
    let deck_n = g.deck_len(1) as usize;
    // Without Roz the top card is hidden: the opponent's view reshuffles it away.
    assert_eq!(g.public_deck_top(1), None);
    assert!(
        (0..20).any(|seed| deck_after(&g, 0, seed)[0] != "Hades - King of Olympus"),
        "a hidden top card is resampled"
    );
    // With Roz in play for player 0, player 1's top card is public.
    let r = g.test_spawn(0, roz, false, false).unwrap();
    assert_eq!(g.public_deck_top(1), Some(hades));
    assert_eq!(g.public_deck_top(0), None, "only each opponent's deck");
    let mut rest_moved = false;
    for seed in 0..20 {
        let theirs = deck_after(&g, 0, seed);
        assert_eq!(theirs.len(), deck_n, "seed {seed}: the deck keeps its size");
        assert_eq!(theirs[0], "Hades - King of Olympus", "seed {seed}: Roz's player sees the public top stay on top");
        let mine = deck_after(&g, 1, seed);
        assert_eq!(mine[0], "Hades - King of Olympus", "seed {seed}: faceup, so its owner sees it too");
        rest_moved |= theirs[1] != names(&player(&g, 1)["deck"])[1];
    }
    assert!(rest_moved, "the cards under the public top stay hidden and are reshuffled");
    // Roz leaves play: the top card is hidden again.
    g.test_damage(r, 9);
    let q = g.test_spawn(0, geese, false, false).unwrap();
    g.apply(Move::Quest(q));
    settle(&mut g);
    assert!(!g.test_in_play(r), "Roz was banished");
    assert_eq!(names(&player(&g, 1)["deck"])[0], "Hades - King of Olympus", "the deck is unchanged");
    assert_eq!(g.public_deck_top(1), None);
    assert!(
        (0..20).any(|seed| deck_after(&g, 0, seed)[0] != "Hades - King of Olympus"),
        "hidden again, so resampled again"
    );
}

/// D11, the position loader (`Game::from_visible`, which the guest protocol rebuilds positions
/// with). Roz - Always Watching is in player 0's play, so player 1 plays with the top card of
/// their deck faceup and the referee sends it as `public_deck_top`: that card is publicly known
/// (rules 1.2.1, 5.1.1.9) and, as a card is in only one zone at a time (7.1.5), it is on top of
/// the deck and in no hidden zone. The loader dealt the facedown card under Gaston - Frightful
/// Bully (Boost), the inkwell and the hidden hand from the hidden pool first and only then took
/// the public top out of the pool: whenever the dealing drew that card, the rebuilt deck held it
/// a second time and was a card longer than the referee's deck. Player 1's decklist has one Hades
/// - King of Olympus, the public top; every seed must deal it only onto the top.
#[test]
fn loader_deals_a_public_deck_top_card_only_on_top_of_the_deck() {
    let db = db();
    let roz = card(&db, "Roz - Always Watching");
    let gaston = card(&db, "Gaston - Frightful Bully");
    let hades = card(&db, "Hades - King of Olympus");
    let visions = card(&db, "Hen Wen's Visions");
    let permanent = |uid: u32, c: u16, facedown: u8| {
        let spec = &db.cards[c as usize];
        SeenPermanent {
            uid,
            card: c,
            ready: true,
            dry: true,
            damage: 0,
            strength: spec.strength as i16,
            willpower: spec.willpower as i16,
            lore: spec.lore as i16,
            location: None,
            under: Vec::new(),
            facedown,
            no_quest: false,
            no_challenge: false,
            boosted: false,
            keywords: 0,
            restricted: 0,
        }
    };
    let seat = |board: Vec<SeenPermanent>, hand: Option<Vec<u16>>, hand_size: u8, ink: u8, deck: u8, top: Option<u16>| {
        SeenPlayer {
            lore: 0,
            ink,
            ready_ink: ink,
            ink_drops: 0,
            inked_this_turn: 0,
            hand_hidden: hand.is_none(),
            hand: hand.unwrap_or_default(),
            hand_size,
            deck_size: deck,
            discard: Vec::new(),
            board,
            public_top: top,
        }
    };
    let mut d0 = vec![roz];
    d0.extend(vec![visions; 15]);
    // Gaston, the public top, and seven unknown cards: one under Gaston, two in the inkwell, two
    // in the hand and two under the public top.
    let mut d1 = vec![gaston, hades];
    d1.extend(vec![visions; 7]);
    for seed in 0..32u64 {
        let seats = [
            seat(vec![permanent(1, roz, 0)], Some(vec![visions, visions]), 2, 2, 11, None),
            seat(vec![permanent(2, gaston, 1)], None, 2, 2, 3, Some(hades)),
        ];
        let (g, _) = Game::from_visible(db.clone(), 0, 0, 0, 7, [d0.clone(), d1.clone()], seats, seed).unwrap();
        g.audit().unwrap_or_else(|e| panic!("seed {seed}: {e}"));
        let p1 = player(&g, 1);
        let deck = names(&p1["deck"]);
        assert_eq!(deck.len(), 3, "seed {seed}: the referee's deck size: {deck:?}");
        assert_eq!(deck[0], "Hades - King of Olympus", "seed {seed}: the public top is on top");
        assert_eq!(g.public_deck_top(1), Some(hades), "seed {seed}");
        assert_eq!(g.public_deck_top(0), None, "seed {seed}");
        let hidden: Vec<String> = names(&p1["hand"]).into_iter().chain(names(&p1["inkwell"])).collect();
        assert_eq!((g.hand_len(1), g.ink_total(1)), (2, 2), "seed {seed}: the hidden hand and inkwell are dealt");
        assert!(!hidden.contains(&"Hades - King of Olympus".to_string()), "seed {seed}: not in a hidden zone: {hidden:?}");
        assert_eq!(deck.iter().filter(|n| *n == "Hades - King of Olympus").count(), 1, "seed {seed}: once: {deck:?}");
        let board = names(&p1["board"]);
        assert!(board[0].contains("|under1|"), "seed {seed}: one facedown card under Gaston: {board:?}");
    }
}
