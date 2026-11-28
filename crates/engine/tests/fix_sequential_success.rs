//! Unit sequential_success (known issues A14, A13, A15; F03 is A13's lockstep footprint): in "[A] to
//! [B]" and "[A]. If you do, [B]", [B] follows only an [A] that was completely performed (rule
//! 6.1.5.1: "If [A] can't be completely performed, the effect can't continue in sequence"; Example B:
//! "If the player chooses not to do [A] or is unable to do part of [A] for any reason, they don't draw
//! 3 cards as listed in [B]"). A draw from an empty or short deck (1.12.1), an exert of a card that is
//! already exerted (5.1.1.2) and a mill of an empty deck (1.2.3) are each an [A] that didn't
//! completely happen. Rules references are to references/rules-2026-10.txt; the card text governs
//! (1.2.1) and its current wording is official (1.1.5).

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// Resolve pending choices by always taking the first legal move. A "may" (`Pending::YesNo`) lists
/// `Choose(1)` (accept) first, so every "may" is accepted.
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

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
}

fn in_play(g: &Game, card: u16) -> bool {
    (0..MAX_SLOTS as u8).any(|s| g.test_card_at(s) == Some(card))
}

fn deck_of(card: u16, n: usize) -> Vec<u16> {
    vec![card; n]
}

/// Play the card from the active player's hand (cast, paid), entering play ready or exerted.
fn play(g: &mut Game, card: u16, exerted: bool) {
    let me = g.to_move();
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Cast { exerted: e } } if *e == exerted && g.hand_card(me, *hand) == card))
        .expect("the card is playable that way");
    g.apply(m);
}

/// A permanent's line in the summary: "name|R or X|dry|dmg|at|under|s{¤}w{⛉}l{◊}".
fn board_line(g: &Game, player: usize, name: &str) -> String {
    let board: Value = g.summary()["players"][player]["board"].clone();
    board
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_str().unwrap().to_string())
        .find(|l| l.starts_with(&format!("{name}|")))
        .unwrap_or_else(|| panic!("{name} is not in play"))
}

fn characters_in_play(g: &Game, db: &CardDb) -> usize {
    (0..MAX_SLOTS as u8)
        .filter_map(|s| g.test_card_at(s))
        .filter(|&c| db.cards[c as usize].ctype == CType::Character)
        .count()
}

/// The Queen - Devious Disguise, EVIL SCHEME: "When you play this character, you may draw a card. If
/// you do, each opponent gains 2 lore." Rule 6.1.5.1 with 1.12.1 ("To draw a card, a player places the
/// top card of their deck into their hand"): with an empty deck no card is drawn, so [A] wasn't
/// performed and no opponent gains lore. With a card in the deck she draws it and each opponent gains
/// 2 lore. Rust's `choice_draw` never reported a draw that didn't happen, so the opponent gained 2
/// lore with an empty deck (A14 (a)).
#[test]
fn the_queen_gives_lore_only_after_a_card_was_drawn() {
    let db = db();
    let queen = card(&db, "The Queen - Devious Disguise");
    let filler = card(&db, "Hen Wen's Visions");
    for deck in [deck_of(filler, 0), deck_of(filler, 1)] {
        let theirs = deck_of(filler, 40);
        let mut g = Game::from_setup(db.clone(), [&deck, &theirs], [&[queen], &[]], 0);
        assert_eq!((g.to_move(), g.hand_len(0), g.deck_len(0) as usize), (0, 1, deck.len()), "the setup");
        g.test_ink(0, 4);
        play(&mut g, queen, false);
        settle(&mut g);
        assert!(in_play(&g, queen));
        if deck.is_empty() {
            assert_eq!(g.hand_len(0), 0, "an empty deck draws nothing");
            assert_eq!(g.lore(1), 0, "no card was drawn, so the opponent gains no lore (6.1.5.1)");
        } else {
            assert_eq!((g.hand_len(0), g.deck_len(0)), (1, 0), "she draws the card");
            assert_eq!(g.lore(1), 2, "a card was drawn, so each opponent gains 2 lore");
        }
    }
}

/// Scar - Finally King, STICK WITH ME: "At the end of your turn, if this character is exerted, you may
/// draw cards equal to the ¤ of chosen Ally character of yours. If you do, choose and discard 2 cards
/// and banish that character." BE GRATEFUL ("Your Ally characters get +1 ¤") makes Baloo - Laid-Back
/// Bear (2 ¤) a 3 ¤ Ally. Rule 6.1.5.1: [B] (discard 2 and banish the Ally) follows only when all 3
/// cards were drawn (1.12.1). An empty deck draws nothing and a 1-card deck draws 1: neither discards
/// nor banishes. A 5-card deck draws 3, then 2 are discarded and Baloo is banished. Rust's draw arms
/// never reported a short draw, so Scar's player discarded 2 cards and lost the Ally after drawing 0
/// or 1 (A14 (b)). (The players with 0 or 1 card left lose as the turn ends, rule 1.8.1.2; STICK WITH
/// ME resolves first, at the end of the turn.)
#[test]
fn scar_discards_and_banishes_only_after_drawing_every_card() {
    let db = db();
    let scar = card(&db, "Scar - Finally King");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let filler = card(&db, "Hen Wen's Visions");
    let hand = [filler, filler, filler];
    for (deck_len, drawn, completed) in [(0usize, 0u8, false), (1, 1, false), (5, 3, true)] {
        let deck = deck_of(filler, deck_len);
        let theirs = deck_of(filler, 40);
        let mut g = Game::from_setup(db.clone(), [&deck, &theirs], [&hand, &[]], 0);
        assert_eq!((g.to_move(), g.hand_len(0), g.deck_len(0) as usize), (0, 3, deck_len), "the setup");
        g.test_spawn(0, scar, true, false).unwrap();
        g.test_spawn(0, baloo, false, false).unwrap();
        assert_eq!(g.test_strength(slot_of(&g, baloo)), 3, "BE GRATEFUL: Baloo is a 3 ¤ Ally");
        g.apply(Move::EndTurn);
        settle(&mut g);
        assert_eq!(g.deck_len(0) as usize, deck_len - drawn as usize, "{deck_len} in deck: {drawn} drawn");
        if completed {
            assert_eq!(g.hand_len(0), 3 + drawn - 2, "all 3 cards drawn, then 2 discarded");
            assert_eq!(g.test_discard_len(0), 3, "the 2 discarded cards and Baloo");
            assert!(!in_play(&g, baloo), "the Ally is banished");
        } else {
            assert_eq!(g.hand_len(0), 3 + drawn, "{deck_len} in deck: no discard (6.1.5.1)");
            assert_eq!(g.test_discard_len(0), 0, "{deck_len} in deck: nothing discarded");
            assert!(in_play(&g, baloo), "{deck_len} in deck: the Ally stays (6.1.5.1)");
        }
    }
}

/// Stitch - Rock Star, ADORING FANS: "Whenever you play a character with cost 2 or less, you may
/// exert them to draw a card." Rule 5.1.1.2: "When a card is exerted, it's turned sideways"; a card
/// already sideways can't be exerted, so [A] isn't performed and the card isn't drawn (6.1.5.1). David -
/// Protective Snowboarder (Bodyguard: "This character may enter play exerted") played exerted draws
/// nothing. With two Rock Stars, the first ADORING FANS exerts the played character and draws; the
/// second finds it exerted and draws nothing. Rust's Exert op never reported an exert that didn't
/// happen, so both drew (A13; corpus-r1/c01264 is F03).
#[test]
fn stitch_draws_only_when_exerting_the_played_character_happens() {
    let db = db();
    let stitch = card(&db, "Stitch - Rock Star");
    let david = card(&db, "David - Protective Snowboarder");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler, 40);

    // A Bodyguard character played exerted: there is nothing to exert, so no card is drawn.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[david], &[]], 0);
    g.test_ink(0, 2);
    g.test_spawn(0, stitch, false, false).unwrap();
    let (hand, deck_len) = (g.hand_len(0), g.deck_len(0));
    play(&mut g, david, true);
    settle(&mut g);
    assert!(g.test_exerted(slot_of(&g, david)), "David entered play exerted");
    assert_eq!((g.hand_len(0), g.deck_len(0)), (hand - 1, deck_len), "exerting him did nothing, so nothing is drawn");

    // Two Rock Stars and a ready cost-2 character: one exert, one card.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[baloo], &[]], 0);
    g.test_ink(0, 2);
    g.test_spawn(0, stitch, false, false).unwrap();
    g.test_spawn(0, stitch, false, false).unwrap();
    let (hand, deck_len) = (g.hand_len(0), g.deck_len(0));
    play(&mut g, baloo, false);
    settle(&mut g);
    assert!(g.test_exerted(slot_of(&g, baloo)), "the first ADORING FANS exerted Baloo");
    assert_eq!((g.hand_len(0), g.deck_len(0)), (hand - 1 + 1, deck_len - 1), "exactly one card is drawn");
}

/// Jack-Jack Parr - Incredible Potential, WEIRD THINGS ARE HAPPENING: "At the start of your turn, you
/// may put the top card of your deck into your discard. If its card type is: • character, this
/// character gets +2 ¤ this turn. • action or item, this character gets +2 ◊ this turn. • location,
/// banish chosen character." Rule 1.2.3: the player does as much as possible, and with an empty deck
/// that is nothing: no card is put into the discard, so there is no "its card type" and no branch
/// applies. Rust read the unset type as an action and gave him +2 ◊ (A15). Each card type keeps its
/// branch.
#[test]
fn jack_jack_gets_no_branch_when_nothing_was_put_into_the_discard() {
    let db = db();
    let jack = card(&db, "Jack-Jack Parr - Incredible Potential");
    let name = "Jack-Jack Parr - Incredible Potential";
    let filler = card(&db, "Hen Wen's Visions");
    let action = card(&db, "Hen Wen's Visions");
    let item = card(&db, "Jukebox");
    let character = card(&db, "Baloo - Laid-Back Bear");
    let location = card(&db, "The Great Illuminary - Abandoned Laboratory");
    let theirs = deck_of(filler, 40);
    // (top card, expected stats, characters left in play): his printed stats are 4 ¤, 4 ⛉, 1 ◊.
    let cases: [(Option<u16>, &str, usize); 5] = [
        (None, "s4w4l1", 2),
        (Some(action), "s4w4l3", 2),
        (Some(item), "s4w4l3", 2),
        (Some(character), "s6w4l1", 2),
        (Some(location), "", 1),
    ];
    for (top, stats, left) in cases {
        let mut deck = Vec::new();
        if let Some(c) = top {
            deck.push(c);
            deck.extend(deck_of(filler, 10));
        }
        let mut g = Game::from_setup(db.clone(), [&deck, &theirs], [&[], &[]], 1);
        assert_eq!(g.to_move(), 1, "the opponent's turn");
        g.test_spawn(0, jack, false, false).unwrap();
        g.test_spawn(1, character, false, false).unwrap();
        g.apply(Move::EndTurn);
        settle(&mut g);
        assert_eq!(g.to_move(), 0, "Jack-Jack's player's turn");
        assert_eq!(characters_in_play(&g, &db), left, "{top:?}: characters left in play");
        if top.is_none() {
            assert_eq!(g.test_discard_len(0), 0, "an empty deck puts nothing into the discard");
            assert!(board_line(&g, 0, name).ends_with(stats), "an empty deck: no branch (1.2.3): {}", board_line(&g, 0, name));
        } else {
            // The milled card, and for a location the banished character (either player's).
            let discards = g.test_discard_len(0) as usize + g.test_discard_len(1) as usize;
            assert_eq!(discards, 1 + (2 - left), "{top:?}: the top card is in the discard");
            if !stats.is_empty() {
                assert!(board_line(&g, 0, name).ends_with(stats), "{top:?}: {}", board_line(&g, 0, name));
            }
        }
    }
}
