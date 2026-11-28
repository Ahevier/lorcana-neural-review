//! `Game::from_setup_opening`: a dealt game (exact decks and hands, as the planner's game tasks deal
//! them) that stops on the mulligan decisions (2.2.2) instead of starting with both hands kept.
//! Rules references are to references/rules-2026-10.txt.

use lorcana_engine::*;

/// Two 60-card decks of implemented cards, each split into a 7-card hand and a deck, top card first.
fn deal() -> ([Vec<u16>; 2], [Vec<u16>; 2]) {
    let db = db();
    let ids: Vec<u16> = (0..db.cards.len() as u16).filter(|&c| db.cards[c as usize].implemented).collect();
    assert!(ids.len() >= 120, "{} implemented cards", ids.len());
    let deck = |k: usize| -> Vec<u16> { (0..60).map(|i| ids[(k * 60 + i * 7) % ids.len()]).collect() };
    let (a, b) = (deck(0), deck(1));
    ([a[7..].to_vec(), b[7..].to_vec()], [a[..7].to_vec(), b[..7].to_vec()])
}

fn game(opening: Opening, starting: u8) -> (Game, [Vec<u16>; 2], [Vec<u16>; 2]) {
    let (decks, hands) = deal();
    let g = Game::from_setup_opening(db(), [&decks[0], &decks[1]], [&hands[0], &hands[1]], starting, opening);
    (g, decks, hands)
}

fn hand(g: &Game, seat: u8) -> Vec<u16> {
    g.summary()["players"][seat as usize]["hand"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_str().unwrap().to_string())
        .map(|name| db().cards.iter().position(|c| c.full_name == name).unwrap() as u16)
        .collect()
}

fn mulligans(g: &Game) -> Vec<u8> {
    g.legal()
        .as_slice()
        .iter()
        .map(|m| match *m {
            Move::Mulligan(mask) => mask,
            other => panic!("not a mulligan: {other:?}"),
        })
        .collect()
}

/// `Opening::Keep` is exactly `from_setup`.
#[test]
fn keep_is_from_setup() {
    for starting in 0..2u8 {
        let (g, decks, hands) = game(Opening::Keep, starting);
        let f = Game::from_setup(db(), [&decks[0], &decks[1]], [&hands[0], &hands[1]], starting);
        assert_eq!(g.summary(), f.summary());
        assert_eq!(g.fingerprint(), f.fingerprint());
    }
}

/// With `Opening::Mulligan` the starting player decides first, then the other player (2.2.2.1,
/// 2.2.2.2): each is offered every subset of their 7-card hand. When both keep, the game is the
/// one `from_setup` starts.
#[test]
fn mulligan_asks_the_starting_player_then_the_other() {
    for starting in 0..2u8 {
        let (mut g, decks, hands) = game(Opening::Mulligan, starting);
        assert_eq!(g.to_move(), starting);
        assert_eq!(mulligans(&g), (0..128u8).collect::<Vec<_>>());
        g.apply(Move::Mulligan(0));
        assert_eq!(g.to_move(), 1 - starting);
        assert_eq!(mulligans(&g).len(), 128);
        g.apply(Move::Mulligan(0));
        let f = Game::from_setup(db(), [&decks[0], &decks[1]], [&hands[0], &hands[1]], starting);
        assert_eq!(g.summary(), f.summary());
        assert_eq!(g.fingerprint(), f.fingerprint());
    }
}

/// Putting back two cards: they go to the bottom of the deck, the player draws two from the top,
/// then shuffles (2.2.2.1, 2.2.2.3). The hand keeps its other five cards and its size.
#[test]
fn putting_back_draws_from_the_top_then_shuffles() {
    let (mut g, decks, hands) = game(Opening::Mulligan, 0);
    g.apply(Move::Mulligan(0b0000_0011));
    let mut want: Vec<u16> = hands[0][2..].to_vec();
    want.extend_from_slice(&decks[0][..2]);
    want.sort_unstable();
    // `summary` lists a hand in its own order.
    let mut got = hand(&g, 0);
    got.sort_unstable();
    assert_eq!(got, want);
    let deck_size = g.summary()["players"][0]["deck"].as_array().map(|d| d.len()).unwrap_or(0);
    assert_eq!(deck_size, decks[0].len());
    // The other player still decides.
    assert_eq!(g.to_move(), 1);
}
