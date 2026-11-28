//! Unit zone_limits (D07, the game.rs tables): a fixed zone, pile, bag, table or move list must
//! never change a legal game silently. Each limit is either beyond what a legal game can reach,
//! grows, or stops the engine loudly. Rules references are to references/rules-2026-10.txt; card
//! text is the cards' current text (data/allCards.json).

use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// Resolve pending choices by always taking the first legal move.
fn settle(g: &mut Game) {
    for _ in 0..256 {
        if g.is_settled() {
            return;
        }
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    panic!("did not settle");
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// The number of cards under the permanent in `slot`, from the summary's board entry
/// ("name|R|dry|dmg0|at:-|under17|s1w2l3").
fn under_of(g: &Game, player: usize, name: &str) -> usize {
    let board = g.summary()["players"][player]["board"].clone();
    let entry = board
        .as_array()
        .unwrap()
        .iter()
        .map(|e| e.as_str().unwrap().to_string())
        .find(|e| e.starts_with(&format!("{name}|")))
        .unwrap_or_else(|| panic!("{name} not in play"));
    let field = entry.split('|').find(|f| f.starts_with("under")).unwrap();
    field["under".len()..].parse().unwrap()
}

fn filler(db: &CardDb) -> u16 {
    card(db, "Hen Wen's Visions")
}

/// Glossary "deck": a Core deck "consists of 60 or more cards" (no upper limit). This engine's zones
/// hold 60 cards, and a player only ever holds their own cards in their zones (1.12.1, 7.6.1), so a
/// 60-card deck never overflows a zone; a 61-card deck stops the engine where the game is built. It
/// used to be cut to 60 silently, losing a card.
#[test]
#[should_panic(expected = "MAX_ZONE")]
fn a_61_card_deck_stops_game_creation_loudly() {
    let db = db();
    let deck = vec![filler(&db); 61];
    let _ = Game::begin(db.clone(), &deck, &deck, 7, Opening::Keep);
}

/// The same bound where the lockstep runner sets a deck (`set_zone_cards`, via `from_setup`).
#[test]
#[should_panic(expected = "MAX_ZONE")]
fn a_61_card_deck_stops_from_setup_loudly() {
    let db = db();
    let deck = vec![filler(&db); 61];
    let _ = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
}

/// Boost (8.4.1): "Once during your turn, you may pay N ⬡ to put the top card of your deck facedown
/// under this character." No rule limits the cards under a card (5.1.1.5-5.1.1.7). Goofy - Ghost of
/// Jacob Marley (Boost 2 ⬡) with 16 cards under him used to be refused a Boost.
#[test]
fn goofy_boosts_onto_a_16_card_pile() {
    let db = db();
    let goofy = card(&db, "Goofy - Ghost of Jacob Marley");
    let deck = deck_of(filler(&db));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let slot = g.test_spawn(0, goofy, false, false).unwrap();
    g.test_put_under(slot, 16);
    assert_eq!(under_of(&g, 0, "Goofy - Ghost of Jacob Marley"), 16);
    g.test_ink(0, 2);
    assert!(g.legal().as_slice().contains(&Move::Boost(slot)), "Boost is offered with 16 cards under");
    g.apply(Move::Boost(slot));
    settle(&mut g);
    assert_eq!(under_of(&g, 0, "Goofy - Ghost of Jacob Marley"), 17, "the Boost card went under");
}

/// Shift (8.10.1): "You may pay N ⬡ to play this on top of one of your characters named X." Mickey
/// Mouse - Brave Little Prince (Shift 5 ⬡) onto a Mickey Mouse with 16 cards under him: the Shift is
/// paid and the card goes on top, the covered card joining the pile (17 under). It used to be paid
/// and the Shift card discarded.
#[test]
fn brave_little_prince_shifts_onto_a_16_card_stack() {
    let db = db();
    let base = card(&db, "Mickey Mouse - True Friend");
    let prince = card(&db, "Mickey Mouse - Brave Little Prince");
    let deck = deck_of(filler(&db));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[prince], &[]], 0);
    let slot = g.test_spawn(0, base, false, false).unwrap();
    g.test_put_under(slot, 16);
    g.test_ink(0, 5);
    let shift = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { how: How::Shift { onto, .. }, .. } if *onto == slot))
        .expect("the Shift onto the 16-card stack is offered");
    g.apply(shift);
    settle(&mut g);
    assert_eq!(g.test_card_at(slot), Some(prince), "the Shift card is on top");
    assert_eq!(under_of(&g, 0, "Mickey Mouse - Brave Little Prince"), 17);
    assert_eq!(g.test_discard_len(0), 0, "nothing was discarded");
}

/// 6.2.3: "When an ability's trigger condition is met, it's added to the bag to be resolved"; 1.7.2.
/// Be Prepared ("Banish all characters.") banishes 33 Tadashi Hamada - Making Waves at once, each
/// with URGENT DELIVERY ("When this character is banished, get 2 ink drops."): all 33 abilities wait
/// in the bag and resolve, 66 ink drops. The bag held 32 and dropped the 33rd.
#[test]
fn a_board_wipe_resolves_all_33_waiting_abilities() {
    let db = db();
    let tadashi = card(&db, "Tadashi Hamada - Making Waves");
    let wipe = card(&db, "Be Prepared");
    let deck = deck_of(filler(&db));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[wipe], &[]], 0);
    for _ in 0..33 {
        g.test_spawn(0, tadashi, false, false).unwrap();
    }
    g.test_ink(0, 7);
    assert_eq!(g.ink_drops(0), 0);
    let play = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand: 0, how: How::Cast { .. } }))
        .expect("Be Prepared is playable");
    g.apply(play);
    settle(&mut g);
    assert_eq!(g.ink_drops(0), 66, "every one of the 33 banish triggers resolved");
}

/// Lasting effects have no limit in the rules (6.4.2.1: they last as long as their duration). 25
/// rows of "+1 ¤" on one character all apply; the 24-row table used to drop the 25th.
#[test]
fn a_25th_lasting_effect_row_is_kept() {
    let db = db();
    let tadashi = card(&db, "Tadashi Hamada - Making Waves");
    let deck = deck_of(filler(&db));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let slot = g.test_spawn(0, tadashi, false, false).unwrap();
    let base = g.test_strength(slot);
    for _ in 0..25 {
        g.add_referee_effect(Some(slot), 0, 0, 1, 0, 0, true, 0, 0, 0, None);
    }
    assert_eq!(g.test_strength(slot), base + 25);
}

/// 7.3.3: "There's no maximum hand size." The referee quotes a price for each hand card
/// (`quote_payment`); with 17 five-cost cards (Tadashi Hamada - Making Waves) quoted at 1 ⬡ and one
/// ink, all 17 are playable. The 16-row payment table dropped the 17th quote, so that card cost 5.
#[test]
fn a_17th_quoted_payment_is_kept() {
    let db = db();
    let tadashi = card(&db, "Tadashi Hamada - Making Waves");
    let deck = deck_of(filler(&db));
    let hand = vec![tadashi; 17];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
    for i in 0..17u8 {
        g.quote_payment(0, i, tadashi, false, 1);
    }
    g.test_ink(0, 1);
    let mut playable: Vec<u8> = g
        .legal()
        .as_slice()
        .iter()
        .filter_map(|m| match m {
            Move::Play { hand, how: How::Cast { .. } } => Some(*hand),
            _ => None,
        })
        .collect();
    playable.sort();
    playable.dedup();
    assert_eq!(playable, (0..17u8).collect::<Vec<_>>());
}

/// 4.4 (Use an Activated Ability) sets no limit on uses while the cost can be paid. Stitch - Little
/// Trickster, NEED A HAND? "1 ⬡ — This character gets +1 ¤ this turn.": with 9 ink it can be used
/// 9 times in one turn (+9 ¤). A card's 9th activation in a turn used to be refused.
#[test]
fn stitch_little_trickster_activates_a_ninth_time() {
    let db = db();
    let stitch = card(&db, "Stitch - Little Trickster");
    let deck = deck_of(filler(&db));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let slot = g.test_spawn(0, stitch, false, false).unwrap();
    g.test_ink(0, 9);
    let base = g.test_strength(slot);
    for use_n in 1..=9 {
        let act = g
            .legal()
            .as_slice()
            .iter()
            .copied()
            .find(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot))
            .unwrap_or_else(|| panic!("use {use_n} of NEED A HAND? is offered"));
        g.apply(act);
        settle(&mut g);
    }
    assert_eq!(g.test_strength(slot), base + 9);
    assert_eq!(g.ink_ready(0), 0);
}

/// The legal moves of a position have no fixed number (a hand has no maximum size, 7.3.3, and every
/// ready character may challenge each eligible character). The move list held 512 moves and
/// dropped the rest silently; it now moves to the heap past 512.
#[test]
fn the_move_list_keeps_more_than_512_moves() {
    let mut list = MoveList::default();
    for i in 0..600u16 {
        list.push(Move::Choose(i));
    }
    assert_eq!(list.len, 600);
    let moves = list.as_slice();
    assert_eq!(moves.len(), 600);
    assert!(moves.iter().enumerate().all(|(i, m)| *m == Move::Choose(i as u16)));
    let copy = list.clone();
    assert_eq!(copy.as_slice(), moves);
}

/// No rule limits the permanents in play; this engine holds MAX_SLOTS (40). With 40 in play a
/// character in hand is still offered (the play is legal), where the engine used to hide it.
#[test]
fn a_play_is_offered_on_a_full_board() {
    let db = db();
    let tadashi = card(&db, "Tadashi Hamada - Making Waves");
    let stitch = card(&db, "Stitch - Little Trickster");
    let deck = deck_of(filler(&db));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[stitch], &[]], 0);
    for i in 0..MAX_SLOTS {
        g.test_spawn((i % 2) as u8, tadashi, false, false).unwrap();
    }
    g.test_ink(0, 2);
    assert!(g
        .legal()
        .as_slice()
        .iter()
        .any(|m| matches!(m, Move::Play { hand: 0, how: How::Cast { .. } })));
}

/// ... and playing it, a 41st permanent, stops the engine loudly instead of putting the card into
/// the discard (which changed the game silently).
#[test]
#[should_panic(expected = "MAX_SLOTS")]
fn a_41st_permanent_stops_the_engine_loudly() {
    let db = db();
    let tadashi = card(&db, "Tadashi Hamada - Making Waves");
    let stitch = card(&db, "Stitch - Little Trickster");
    let deck = deck_of(filler(&db));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[stitch], &[]], 0);
    for i in 0..MAX_SLOTS {
        g.test_spawn((i % 2) as u8, tadashi, false, false).unwrap();
    }
    g.test_ink(0, 2);
    // On a board where the play isn't offered, play it directly: the card must not vanish.
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    settle(&mut g);
}
