//! Fix unit choose_one_modes_residue (known issue A09, the part port-A09 left open): "Choose one".
//! Rule 6.1.5.2: "If the effect is '[A] or [B],' the player is required to choose [A] or [B] as part
//! of the resolving effect. If [A] can't be chosen, then [B] has to be chosen, and vice versa." A
//! mode can't be chosen only when it can't be done at all (docs/RULES-DECISIONS.md section 8,
//! decision 4); a mode that can be done in part can be chosen. Three more kinds of mode can't be
//! done at all, because each does nothing whatever the player does:
//! - a mode whose "if" is false: "While the checked condition is false, the effect doesn't apply"
//!   (6.1.16.2); "If that condition is false, the effect resolves with no effect" (6.7.2.1);
//! - an "each"/"all" instruction, a draw or a mill, over no card: it resolved with no effect, so it
//!   didn't happen (6.1.1; decision 2, RULES-DECISIONS section 6; glossary "draw": "A player can
//!   draw only from their deck");
//! - a "you may" mode with no legal card to act on: "If no legal choices exist, then the effect
//!   resolves with no effect" (1.7.7).
//! With no mode open the effect resolves with no effect (1.7.7). Rules references are to
//! references/rules-2026-10.txt.

use lorcana_engine::*;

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

fn activations_of(g: &Game, slot: u8) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot)).collect()
}

fn modes(g: &Game) -> Vec<Move> {
    g.legal().as_slice().to_vec()
}

/// Firefly Swarm: "Choose one: • Banish chosen character with 2 ¤ or less. • If 2 or more other
/// cards were put into your discard this turn, banish chosen character." With fewer than 2 other
/// cards put into its player's discard this turn the second mode's condition is false, so its
/// effect doesn't apply (6.1.16.2) and resolves with no effect (6.7.2.1): it can't be done at all,
/// and the first mode has to be chosen (6.1.5.2). Both engines used to offer it. With 2 other cards
/// both modes are open.
#[test]
fn firefly_swarm_a_false_if_mode_cannot_be_chosen() {
    let db = db();
    let swarm = card(&db, "Firefly Swarm");
    let startle = card(&db, "Startle");
    let fred = card(&db, "Donald Duck - Nephew Fred");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[swarm], &[]], 0);
    g.test_ink(0, 3);
    let f = g.test_spawn(1, fred, false, false).unwrap();
    play(&mut g, swarm);
    assert_eq!(modes(&g), vec![Move::Choose(0)], "no other card put into the discard this turn: only the first mode");
    g.apply(Move::Choose(0));
    settle(&mut g);
    assert!(!g.test_in_play(f), "the first mode banished the 2-¤ character");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[startle, startle, swarm], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(1, fred, false, false).unwrap();
    for _ in 0..2 {
        play(&mut g, startle);
        settle(&mut g);
    }
    assert_eq!(g.test_discard_len(0), 2, "two Startles put into the discard this turn");
    play(&mut g, swarm);
    assert_eq!(modes(&g), vec![Move::Choose(0), Move::Choose(1)], "2 other cards: both modes can be chosen");
}

/// Rivera Family Photo, HONOR THE PAST: "⟳, 1 ⬡ — Choose one: • Put the top 2 cards of your deck
/// into your discard. • If you have 10 or more cards in your discard, gain 1 lore." With 9 cards in
/// the discard the lore mode's "if" is false (6.1.16.2, 6.7.2.1), so only the mill can be chosen.
/// With an empty deck the mill moves no card (6.1.1), so only the lore mode can be chosen. With 1
/// card in the deck the mill can be done in part, so it can be chosen and mills that card (decision
/// 4; 1.2.3). With an empty deck and 9 cards in the discard neither mode can be done: the ability
/// resolves with no effect (1.7.7), its cost paid.
#[test]
fn rivera_family_photo_a_false_if_or_an_empty_deck_closes_a_mode() {
    let db = db();
    let photo = card(&db, "Rivera Family Photo");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let honor = |own_deck: &[u16], discard: usize| -> (Game, u8) {
        let mut g = Game::from_setup(db.clone(), [own_deck, &deck], [&[], &[]], 0);
        g.test_ink(0, 1);
        let p = g.test_spawn(0, photo, false, false).unwrap();
        for _ in 0..discard {
            g.test_discard(0, filler);
        }
        assert_eq!((g.deck_len(0) as usize, g.test_discard_len(0) as usize), (own_deck.len(), discard));
        g.apply(activations_of(&g, p)[0]);
        (g, p)
    };
    let (g, _) = honor(&deck, 9);
    assert_eq!(modes(&g), vec![Move::Choose(0)], "9 cards in the discard: the lore mode can't be chosen");
    let (mut g, _) = honor(&[], 10);
    assert_eq!(modes(&g), vec![Move::Choose(1)], "an empty deck: the mill can't be chosen");
    g.apply(Move::Choose(1));
    settle(&mut g);
    assert_eq!(g.lore(0), 1);
    let (mut g, _) = honor(&[filler], 9);
    assert_eq!(modes(&g), vec![Move::Choose(0)], "1 card in the deck: the mill can be done in part");
    g.apply(Move::Choose(0));
    settle(&mut g);
    assert_eq!((g.deck_len(0), g.test_discard_len(0)), (0, 10), "the one card was milled");
    let (g, p) = honor(&[], 9);
    assert!(g.is_settled(), "neither mode can be done: no effect");
    assert!(g.test_exerted(p), "the cost was paid");
    assert_eq!((g.lore(0), g.test_discard_len(0)), (0, 9));
    let (g, _) = honor(&deck, 10);
    assert_eq!(modes(&g), vec![Move::Choose(0), Move::Choose(1)], "both can be done: the player chooses");
}

/// Trust In Me: "Choose one: • Each opposing character gets -1 ◊ until the start of your next turn.
/// • Each opponent chooses and discards 2 cards." With no opposing character "each opposing
/// character" is over no card: the mode resolves with no effect, so it didn't happen (6.1.1;
/// decision 2) and can't be chosen; the discard has to be (6.1.5.2). With the opponent's hand empty
/// only the -1 ◊ mode is open (the Megara example, port-A09). With neither, no effect (1.7.7).
#[test]
fn trust_in_me_each_opposing_character_over_none_cannot_be_chosen() {
    let db = db();
    let trust = card(&db, "Trust In Me");
    let fred = card(&db, "Donald Duck - Nephew Fred");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let sing = |foe_hand: &[u16], foe: bool| -> Game {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[trust], foe_hand], 0);
        g.test_ink(0, 6);
        if foe {
            g.test_spawn(1, fred, false, false).unwrap();
        }
        play(&mut g, trust);
        g
    };
    let mut g = sing(&[filler, filler], false);
    assert_eq!(modes(&g), vec![Move::Choose(1)], "no opposing character: the discard has to be chosen");
    g.apply(Move::Choose(1));
    settle(&mut g);
    assert_eq!((g.hand_len(1), g.test_discard_len(1)), (0, 2), "the opponent discarded 2 cards");
    assert_eq!(modes(&sing(&[], true)), vec![Move::Choose(0)], "the opponent's hand empty: the -1 ◊ mode");
    let g = sing(&[], false);
    assert!(g.is_settled(), "neither mode can be done: no effect");
    assert_eq!(g.test_discard_len(0), 1, "Trust In Me resolved and went to the discard");
}

/// Baloo - Carefree Bear, ROLL WITH IT: "When you play this character, choose one: • Each player
/// draws a card. • Each player chooses and discards a card." With both decks empty no player can
/// draw ("A player can draw only from their deck", glossary "draw"): the draw mode moves no card
/// (6.1.1) and can't be chosen, so the discard has to be (6.1.5.2). With one deck empty the draw
/// is done in part and can be chosen (decision 4). With both decks and both hands empty, no effect
/// (1.7.7).
#[test]
fn baloo_each_player_draws_from_two_empty_decks_cannot_be_chosen() {
    let db = db();
    let baloo = card(&db, "Baloo - Carefree Bear");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let roll = |own_deck: &[u16], foe_deck: &[u16], cards: bool| -> Game {
        let (own, foe) = if cards { (vec![baloo, filler], vec![filler]) } else { (vec![baloo], vec![]) };
        let mut g = Game::from_setup(db.clone(), [own_deck, foe_deck], [&own, &foe], 0);
        g.test_ink(0, 5);
        play(&mut g, baloo);
        g
    };
    let mut g = roll(&[], &[], true);
    assert_eq!(modes(&g), vec![Move::Choose(1)], "both decks empty: the discard has to be chosen");
    g.apply(Move::Choose(1));
    settle(&mut g);
    assert_eq!((g.test_discard_len(0), g.test_discard_len(1)), (1, 1), "each player discarded a card");
    assert_eq!(modes(&roll(&[], &deck, true)), vec![Move::Choose(0), Move::Choose(1)], "one deck empty: done in part");
    assert!(roll(&[], &[], false).is_settled(), "both decks and both hands empty: no effect");
}

/// Buzz Lightyear - Providing Cover, ACTION FIGURE: "When you play this character, choose one of
/// the following. If you have another Toy character in play, choose both instead: • You may return
/// an action card with cost 2 or less from your discard to your hand. • You may play an action with
/// cost 2 or less for free." With no other Toy it is a "choose one". A "may" with no legal card to
/// act on resolves with no effect (1.7.7), so that mode can't be done at all and the other has to
/// be chosen (6.1.5.2): with only Smash (cost 3) in the discard and Hen Wen's Visions (cost 1) in
/// hand, only the play mode; with Fire the Cannons! (cost 1) in the discard and no action in hand,
/// only the return mode; with neither, no effect. Woody - Helping a Friend, HANG ON!, is the same
/// for characters: with no character card in the discard, only "You may play a character with cost
/// 2 or less for free".
#[test]
fn buzz_and_woody_a_may_mode_with_no_card_to_act_on_cannot_be_chosen() {
    let db = db();
    let buzz = card(&db, "Buzz Lightyear - Providing Cover");
    let woody = card(&db, "Woody - Helping a Friend");
    let visions = card(&db, "Hen Wen's Visions");
    let smash = card(&db, "Smash");
    let cannons = card(&db, "Fire the Cannons!");
    let fred = card(&db, "Donald Duck - Nephew Fred");
    let deck = deck_of(card(&db, "Mickey Mouse - True Friend"));
    let cover = |who: u16, hand: &[u16], discard: &[u16]| -> Game {
        let mut own = vec![who];
        own.extend_from_slice(hand);
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&own, &[]], 0);
        g.test_ink(0, 4);
        for &c in discard {
            g.test_discard(0, c);
        }
        play(&mut g, who);
        g
    };
    let mut g = cover(buzz, &[visions], &[smash]);
    assert_eq!(modes(&g), vec![Move::Choose(1)], "no action with cost 2 or less in the discard: the play mode");
    g.apply(Move::Choose(1));
    settle(&mut g);
    assert_eq!(modes(&cover(buzz, &[], &[cannons])), vec![Move::Choose(0)], "no action in hand: the return mode");
    let g = cover(buzz, &[], &[smash]);
    assert!(g.is_settled(), "neither mode has a card to act on: no effect");
    assert_eq!(modes(&cover(buzz, &[visions], &[cannons])), vec![Move::Choose(0), Move::Choose(1)]);
    assert_eq!(modes(&cover(woody, &[fred], &[])), vec![Move::Choose(1)], "Woody: no character card in the discard");
}
