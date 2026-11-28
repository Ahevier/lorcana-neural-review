//! Unit knowledge_v1 (docs/KNOWLEDGE.md), test 1: one scenario per row of the "Who learns what"
//! table, with real Core cards, checking both viewers' facts and floats after the event. Rules
//! references are to references/rules-2026-10.txt.
//!
//! Viewer 0 and viewer 1 are the two players. `know_deck_fact(viewer, owner, n)` is a fact on the
//! card n below the top of the owner's deck; `know_hand_facts` and `know_ink_facts` are the facts on
//! the owner's hand and inkwell as sorted multisets (`know_hand_fact` by index); `know_rows` and
//! `know_floats` list the floats as (card, zones).

mod knowledge_common;

use knowledge_common::*;
use lorcana_engine::*;
use std::sync::Arc;

const D: u8 = KNOW_DECK;
const H: u8 = KNOW_HAND;
const I: u8 = KNOW_INK;
const U: u8 = KNOW_UNDER;

struct Cards {
    db: Arc<CardDb>,
}

impl Cards {
    fn new() -> Cards {
        Cards { db: db() }
    }

    fn id(&self, name: &str) -> u16 {
        card(&self.db, name)
    }

    /// A deck, top card first: `top` then plain characters of four inks.
    fn deck(&self, top: &[&str], n: usize) -> Vec<u16> {
        let fill = ["Thomas - Wide-Eyed Recruit", "Olaf - Friendly Snowman", "Big Nose - Lovesick Poet", "Pepita - Sweet Kitty"];
        let mut v: Vec<u16> = top.iter().map(|c| self.id(c)).collect();
        let mut k = 0;
        while v.len() < n {
            v.push(self.id(fill[k % fill.len()]));
            k += 1;
        }
        v
    }

    fn ids(&self, names: &[&str]) -> Vec<u16> {
        names.iter().map(|c| self.id(c)).collect()
    }

    /// Player 0 starts; both hands exactly as given; player 0 is in its main phase.
    fn game(&self, deck0: &[u16], deck1: &[u16], hand0: &[&str], hand1: &[&str]) -> Game {
        Game::from_setup(self.db.clone(), [deck0, deck1], [&self.ids(hand0), &self.ids(hand1)], 0)
    }
}

fn moves(g: &Game) -> Vec<Move> {
    g.legal().as_slice().to_vec()
}

/// Play `card` from the hand of the player to move, cast normally.
fn play(g: &mut Game, card: u16) {
    let me = g.to_move();
    let m = moves(g)
        .into_iter()
        .find(|m| matches!(m, Move::Play { hand, how: How::Cast { exerted: false } } if g.hand_card(me, *hand) == card))
        .unwrap_or_else(|| panic!("card {card} not playable: {:?}", moves(g)));
    g.apply(m);
}

/// Take the first legal move until settled.
fn settle(g: &mut Game) {
    for _ in 0..200 {
        if g.is_settled() {
            return;
        }
        let m = moves(g)[0];
        g.apply(m);
    }
    panic!("did not settle");
}

/// Apply `m` if it is legal.
fn answer(g: &mut Game, m: Move) {
    assert!(moves(g).contains(&m), "{m:?} not legal: {:?}", moves(g));
    g.apply(m);
}

/// A plain "you may" (`[Choose(1), Decline]` in either order) is answered yes, if asked now.
fn yes(g: &mut Game) {
    let mut ms = moves(g);
    ms.sort_by_key(|m| format!("{m:?}"));
    if ms == [Move::Choose(1), Move::Decline] {
        g.apply(Move::Choose(1));
    }
}

/// End the turn of the player to move and let the next turn start (its draw included).
fn end_turn(g: &mut Game) {
    answer(g, Move::EndTurn);
    settle(g);
}

fn hand_index(g: &Game, p: u8, card: u16) -> u8 {
    (0..g.hand_len(p)).find(|i| g.hand_card(p, *i) == card).expect("card in hand")
}

fn sorted(mut v: Vec<(u16, u8)>) -> Vec<(u16, u8)> {
    v.sort_unstable();
    v
}

/// Every fact and float is still true (principle 3), and nothing was ever dropped.
fn clean(g: &mut Game) {
    assert_eq!(g.know_audit(), 0, "{:?}", g.know_problems());
    assert_eq!(g.know_errors(), 0);
}

/// Row "Draw": the owner sees the card drawn; the opponent learns nothing about it.
#[test]
fn draw_is_seen_by_its_owner_only() {
    let c = Cards::new();
    let marker = "Kevin - Flightless Bird";
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[marker], 30), &[], &[]);
    end_turn(&mut g);
    // Player 1 drew Kevin as its turn began (1.12.1, 7.3.2).
    assert_eq!(g.hand_card(1, 0), c.id(marker));
    assert!(g.know_rows(0, 1).is_empty(), "the opponent learns nothing: {:?}", g.know_rows(0, 1));
    assert!(g.know_rows(1, 1).is_empty(), "the owner's own hand is implicit");
    assert_eq!(g.know_deck_fact(0, 1, 0), None);
    clean(&mut g);
}

/// Row "Draw" (the opponent knew the top card) and row "Roz's public top": with Roz - Always
/// Watching in play the opponent's top card is faceup (1.2.1, 5.1.1.9, 7.1.3), so both players know
/// it on the deck, and the opponent knows it in the hand once it is drawn.
#[test]
fn a_faceup_top_card_drawn_is_known_to_both() {
    let c = Cards::new();
    let (roz, marker, next) = (c.id("Roz - Always Watching"), c.id("Kevin - Flightless Bird"), c.id("Olaf - Friendly Snowman"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&["Kevin - Flightless Bird", "Olaf - Friendly Snowman"], 30), &[], &[]);
    g.test_spawn(0, roz, false, false);
    end_turn(&mut g);
    assert_eq!(g.hand_card(1, 0), marker);
    assert_eq!(g.know_hand_facts(0, 1), vec![marker], "seen faceup on top, then drawn");
    // The new top card is faceup too.
    assert_eq!(g.know_deck_fact(0, 1, 0), Some(next));
    assert_eq!(g.know_deck_fact(1, 1, 0), Some(next));
    clean(&mut g);
}

/// Row "Draw" (floats): a card the opponent knows is somewhere in the deck may be the one drawn,
/// so its float gains HAND; the owner, who sees the draw, keeps the float only if it wasn't drawn.
/// Genie - Supportive Friend's THREE WISHES shuffles Genie into its owner's deck (a public card:
/// both know it is in the deck) and draws 3.
#[test]
fn a_draw_widens_the_opponents_floats_on_that_deck() {
    let c = Cards::new();
    let genie = c.id("Genie - Supportive Friend");
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &[], &[]);
    let s = g.test_spawn(0, genie, false, false).unwrap();
    answer(&mut g, Move::Quest(s));
    // "you may shuffle this card into your deck to draw 3 cards"
    answer(&mut g, Move::Choose(1));
    settle(&mut g);
    assert_eq!(g.hand_len(0), 3);
    let drew_genie = (0..3).any(|i| g.hand_card(0, i) == genie);
    assert_eq!(g.know_rows(1, 0), vec![(genie, D | H)], "it may have been drawn");
    if drew_genie {
        assert!(g.know_rows(0, 0).is_empty(), "the owner saw it drawn");
    } else {
        assert_eq!(g.know_rows(0, 0), vec![(genie, D)], "the owner saw it wasn't");
    }
    clean(&mut g);
}

/// Row "Colors of the Wind's revealed draw": each player reveals their top card (6.1.14.1), so both
/// know both; the singer's first card drawn is the one revealed.
#[test]
fn colors_of_the_wind_shows_both_top_cards() {
    let c = Cards::new();
    let (song, top0, top1) = (c.id("Colors of the Wind"), c.id("Thomas - Wide-Eyed Recruit"), c.id("Pepita - Sweet Kitty"));
    // Amber and Ruby: two ink types, so player 0 draws two cards, the revealed one first.
    let mut g = c.game(&c.deck(&["Thomas - Wide-Eyed Recruit", "Big Nose - Lovesick Poet"], 30), &c.deck(&["Pepita - Sweet Kitty"], 30), &["Colors of the Wind"], &[]);
    g.test_ink(0, 4);
    play(&mut g, song);
    settle(&mut g);
    assert_eq!(g.hand_len(0), 2);
    assert_eq!(g.know_hand_facts(1, 0), vec![top0], "the revealed top card, drawn; the second draw is unknown");
    for v in 0..2 {
        assert_eq!(g.know_deck_fact(v, 1, 0), Some(top1), "player 1's revealed top stays on its deck");
    }
    clean(&mut g);
}

/// Row "Turn-action ink from hand": the card is chosen and revealed, then put into the inkwell
/// (4.2.1.1-4.2.1.3), so both know it is there; a hand fact the opponent had on it goes.
#[test]
fn the_turn_action_ink_is_known_to_both() {
    let c = Cards::new();
    let (mkb, olaf) = (c.id("Mother Knows Best"), c.id("Olaf - Friendly Snowman"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Mother Knows Best"], &[]);
    g.test_ink(0, 3);
    let s = g.test_spawn(0, olaf, false, false).unwrap();
    // Mother Knows Best: "Return chosen character to their player's hand" (public to hidden).
    play(&mut g, mkb);
    answer(&mut g, Move::Choose(s as u16));
    settle(&mut g);
    assert_eq!(g.know_hand_facts(1, 0), vec![olaf]);
    let i = hand_index(&g, 0, olaf);
    answer(&mut g, Move::Ink(i));
    assert_eq!(g.know_hand_facts(1, 0), Vec::<u16>::new(), "it left the hand, seen");
    assert_eq!(g.know_ink_facts(1, 0), vec![olaf]);
    assert_eq!(g.know_ink_facts(0, 0), vec![olaf]);
    clean(&mut g);
}

/// Row "Ink from hand by an effect, unrevealed" (4.2.3.2, 7.5.6): Daisy Duck - Savvy Investor puts
/// a card from the hand into the inkwell facedown. Its owner knows which; the opponent's facts on
/// that hand may each be the card that went, so they float over the hand and the inkwell, the same
/// whichever card was chosen (principle 2).
#[test]
fn an_effect_ink_from_hand_is_known_to_its_owner_only() {
    let c = Cards::new();
    let (mkb, daisy, olaf, kitty) =
        (c.id("Mother Knows Best"), c.id("Daisy Duck - Savvy Investor"), c.id("Olaf - Friendly Snowman"), c.id("Pepita - Sweet Kitty"));
    let mut views = Vec::new();
    for chosen in [olaf, kitty] {
        let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Mother Knows Best", "Daisy Duck - Savvy Investor", "Pepita - Sweet Kitty"], &[]);
        g.test_ink(0, 8);
        let s = g.test_spawn(0, olaf, false, false).unwrap();
        play(&mut g, mkb);
        answer(&mut g, Move::Choose(s as u16));
        settle(&mut g);
        assert_eq!(g.know_hand_facts(1, 0), vec![olaf]);
        play(&mut g, daisy);
        // "you may put a card from your hand into your inkwell facedown and exerted"
        yes(&mut g);
        let i = hand_index(&g, 0, chosen);
        answer(&mut g, Move::Choose(i as u16));
        settle(&mut g);
        assert_eq!(g.know_ink_facts(0, 0), vec![chosen], "its owner knows which card it inked");
        assert_eq!(g.know_ink_facts(1, 0), Vec::<u16>::new(), "the opponent doesn't");
        assert_eq!(g.know_rows(1, 0), vec![(olaf, H | I)], "Olaf may have gone, whichever was chosen");
        views.push(g.know_view(1));
        clean(&mut g);
    }
    assert_eq!(views[0], views[1], "choice independence");
}

/// Row "Mulligan" (2.2.2.1-2.2.2.3): the cards go to the bottom unrevealed, then the deck is
/// shuffled: its owner knows they are in the deck, the opponent knows nothing.
#[test]
fn a_mulligan_is_known_to_its_owner_only() {
    let c = Cards::new();
    let deck: Vec<u16> = c.deck(&[], 40);
    let mut g = Game::begin(c.db.clone(), &deck, &deck, 7, Opening::Mulligan);
    let p = g.to_move();
    let hand: Vec<u16> = (0..g.hand_len(p)).map(|i| g.hand_card(p, i)).collect();
    // Put the first two cards back.
    g.apply(Move::Mulligan(0b11));
    let mut want: Vec<(u16, u8)> = vec![(hand[0], D), (hand[1], D)];
    want.sort_unstable();
    assert_eq!(g.know_rows(p, p), want, "on the bottom, then shuffled: somewhere in the deck");
    assert!(g.know_rows(1 - p, p).is_empty());
    for t in 0..g.deck_len(p) {
        assert_eq!(g.know_deck_fact(p, p, t), None, "no position survives the shuffle");
    }
    clean(&mut g);
}

/// Row "Public to hidden": a character returned to its player's hand (Mother Knows Best) was public,
/// so the opponent knows it is in that hand.
#[test]
fn a_bounced_card_is_known_in_the_hand() {
    let c = Cards::new();
    let (mkb, kitty) = (c.id("Mother Knows Best"), c.id("Pepita - Sweet Kitty"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Mother Knows Best"], &[]);
    g.test_ink(0, 3);
    let s = g.test_spawn(1, kitty, false, false).unwrap();
    play(&mut g, mkb);
    answer(&mut g, Move::Choose(s as u16));
    settle(&mut g);
    assert_eq!(g.know_hand_facts(0, 1), vec![kitty]);
    assert!(g.know_rows(1, 1).is_empty(), "its owner's own hand is implicit");
    clean(&mut g);
}

/// Kevin - Flightless Bird, BACK TO THE NEST: "Whenever this character quests, put this card on the
/// top of your deck." A public card put on a deck: both players know it is the top card.
fn kevin_on_top(c: &Cards, g: &mut Game, p: u8) {
    let kevin = c.id("Kevin - Flightless Bird");
    let s = g.test_spawn(p, kevin, false, false).unwrap();
    answer(g, Move::Quest(s));
    settle(g);
    for v in 0..2 {
        assert_eq!(g.know_deck_fact(v, p, 0), Some(kevin), "Kevin went on top in plain sight");
    }
}

/// Row "Top of deck to inkwell, facedown (ramp)": a player who knew the top card follows it into the
/// inkwell (it is carried); nobody looks at it there (7.5.4, 7.5.6).
#[test]
fn a_ramped_known_card_is_carried_into_the_inkwell() {
    let c = Cards::new();
    let (oja, kevin) = (c.id("One Jump Ahead"), c.id("Kevin - Flightless Bird"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["One Jump Ahead"], &[]);
    g.test_ink(0, 2);
    kevin_on_top(&c, &mut g, 0);
    play(&mut g, oja);
    settle(&mut g);
    for v in 0..2 {
        assert_eq!(g.know_ink_facts(v, 0), vec![kevin]);
        assert_eq!(g.know_deck_fact(v, 0, 0), None);
    }
    clean(&mut g);
}

/// Row "Top of deck to inkwell, facedown (ramp)", an unknown card: every float that may be in that
/// deck may now be in the inkwell.
#[test]
fn a_ramped_unknown_card_widens_the_floats_on_that_deck() {
    let c = Cards::new();
    let (oja, genie) = (c.id("One Jump Ahead"), c.id("Genie - Supportive Friend"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["One Jump Ahead"], &[]);
    g.test_ink(0, 2);
    let s = g.test_spawn(0, genie, false, false).unwrap();
    answer(&mut g, Move::Quest(s));
    answer(&mut g, Move::Choose(1));
    settle(&mut g);
    let drew_genie = (0..g.hand_len(0)).any(|i| g.hand_card(0, i) == genie);
    play(&mut g, oja);
    settle(&mut g);
    assert_eq!(g.know_rows(1, 0), vec![(genie, D | H | I)]);
    if drew_genie {
        assert!(g.know_rows(0, 0).is_empty());
    } else {
        assert_eq!(g.know_rows(0, 0), vec![(genie, D | I)], "its owner didn't see the ramped card either (7.5.4)");
    }
    clean(&mut g);
}

/// Row "Top of deck to inkwell" with Roz - Always Watching: the top card was faceup, so both know it
/// in the inkwell. Sudden Scare: "Put chosen opposing character into their player's inkwell
/// facedown. That player puts the top card of their deck into their inkwell facedown." (Row "Public
/// to hidden": the character was public too.)
#[test]
fn a_faceup_top_card_ramped_and_a_character_inked_are_known_to_both() {
    let c = Cards::new();
    let (scare, roz, kitty, top) =
        (c.id("Sudden Scare"), c.id("Roz - Always Watching"), c.id("Pepita - Sweet Kitty"), c.id("Big Nose - Lovesick Poet"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&["Big Nose - Lovesick Poet"], 30), &["Sudden Scare"], &[]);
    g.test_ink(0, 5);
    g.test_spawn(0, roz, false, false);
    let s = g.test_spawn(1, kitty, false, false).unwrap();
    play(&mut g, scare);
    answer(&mut g, Move::Choose(s as u16));
    settle(&mut g);
    let mut want = vec![kitty, top];
    want.sort_unstable();
    for v in 0..2 {
        assert_eq!(g.know_ink_facts(v, 1), want);
    }
    clean(&mut g);
}

/// Row "Top of deck facedown under a permanent (Boost)": nobody may look at it (8.4.2), but a player
/// who knew the top card (Kevin - Flightless Bird went there in plain sight) remembers it under the
/// booster, at its place in the pile; nobody learns anything else. The re-deal keeps it there.
#[test]
fn boost_carries_a_known_top_card_under() {
    let c = Cards::new();
    let (pete, kevin) = (c.id("Pete - Ghost of Christmas Future"), c.id("Kevin - Flightless Bird"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &[], &[]);
    g.test_ink(0, 1);
    let s = g.test_spawn(0, pete, false, false).unwrap();
    kevin_on_top(&c, &mut g, 0);
    answer(&mut g, Move::Boost(s));
    settle(&mut g);
    assert_eq!(g.test_hidden_cards(0)[3], vec![kevin]);
    for v in 0..2 {
        assert_eq!(g.know_under_facts(v, 0), vec![(s, 0, kevin)], "player {v} saw Kevin go under Pete");
        assert_eq!(g.know_under_fact(v, s, 0), Some(kevin));
        assert!(g.know_rows(v, 0).is_empty(), "{:?}", g.know_rows(v, 0));
        assert_eq!(g.know_deck_fact(v, 0, 0), None);
        for seed in 0..5 {
            assert_eq!(g.redeal_known(v, &mut Rng::new(seed)).test_hidden_cards(0)[3], vec![kevin], "the re-deal keeps it there");
        }
    }
    clean(&mut g);
}

/// Row "Top of deck facedown under a permanent", floats: Boost of an unknown card widens every
/// float on that deck by the cards under the owner's permanents (it may have been any of them), as
/// a ramp widens them by the inkwell.
#[test]
fn boost_of_an_unknown_card_widens_the_floats_on_that_deck() {
    let c = Cards::new();
    let (pete, genie) = (c.id("Pete - Ghost of Christmas Future"), c.id("Genie - Supportive Friend"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &[], &[]);
    g.test_ink(0, 1);
    let p = g.test_spawn(0, pete, false, false).unwrap();
    let s = g.test_spawn(0, genie, false, false).unwrap();
    answer(&mut g, Move::Quest(s));
    answer(&mut g, Move::Choose(1));
    settle(&mut g);
    assert_eq!(g.know_rows(1, 0), vec![(genie, D | H)]);
    let drew_genie = (0..g.hand_len(0)).any(|i| g.hand_card(0, i) == genie);
    answer(&mut g, Move::Boost(p));
    settle(&mut g);
    assert_eq!(g.know_floats(1, 0), vec![(genie, D | H | U)], "Genie may be in that deck, the hand or under Pete");
    if drew_genie {
        assert!(g.know_floats(0, 0).is_empty());
    } else {
        assert_eq!(g.know_floats(0, 0), vec![(genie, D | U)], "its owner didn't see the Boosted card either (8.4.2)");
    }
    assert!(g.know_under_facts(0, 0).is_empty() && g.know_under_facts(1, 0).is_empty(), "nobody knows the Boosted card");
    clean(&mut g);
}

/// Row "Mill, reveal then discard, play from the top (public)": the card is seen leaving, so a fact
/// on it goes and so does one float for that card. Chernabog - Unnatural Force shuffles a chosen
/// opposing character into its player's deck (both know it is in that deck); Though I Have to Say
/// Goodbye then puts the top 3 into the discard.
#[test]
fn a_milled_card_is_seen_by_both() {
    let c = Cards::new();
    let (chern, olaf, mill) = (c.id("Chernabog - Unnatural Force"), c.id("Olaf - Friendly Snowman"), c.id("Though I Have to Say Goodbye"));
    // Player 1's deck is all Olaf, so the milled cards are Olaf whatever the shuffle did.
    let deck1 = vec![olaf; 30];
    let mut g = c.game(&c.deck(&[], 30), &deck1, &["Chernabog - Unnatural Force"], &["Though I Have to Say Goodbye"]);
    g.test_ink(0, 5);
    let s = g.test_spawn(1, olaf, false, false).unwrap();
    play(&mut g, chern);
    yes(&mut g);
    answer(&mut g, Move::Choose(s as u16));
    settle(&mut g);
    for v in 0..2 {
        assert_eq!(g.know_rows(v, 1), vec![(olaf, D)], "shuffled into that deck in plain sight");
    }
    end_turn(&mut g);
    g.test_ink(1, 2);
    play(&mut g, mill);
    settle(&mut g);
    for v in 0..2 {
        assert!(g.know_rows(v, 1).is_empty(), "an Olaf was milled: one float for Olaf goes ({:?})", g.know_rows(v, 1));
    }
    clean(&mut g);
}

/// Row "Look at the top N (chooser only)": Develop Your Brain. Its player learns the cards; before any
/// moves, the other player's fact on the top card becomes a float over the deck and the hand, the
/// same whichever card is taken (principle 2).
#[test]
fn a_private_look_shows_the_chooser_and_floats_the_other() {
    let c = Cards::new();
    let (dyb, kevin) = (c.id("Develop Your Brain"), c.id("Kevin - Flightless Bird"));
    let mut views = Vec::new();
    for take in [0u16, 1] {
        let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Develop Your Brain"], &[]);
        g.test_ink(0, 1);
        kevin_on_top(&c, &mut g, 0);
        let second = c.id("Thomas - Wide-Eyed Recruit");
        play(&mut g, dyb);
        // The look has started: player 0 sees both cards, player 1 only knows Kevin is among them.
        assert_eq!(g.know_deck_fact(0, 0, 0), Some(kevin));
        assert_eq!(g.know_deck_fact(0, 0, 1), Some(second));
        assert_eq!(g.know_deck_fact(1, 0, 0), None);
        assert_eq!(g.know_rows(1, 0), vec![(kevin, D | H)]);
        answer(&mut g, Move::Choose(take));
        settle(&mut g);
        let taken = if take == 0 { kevin } else { second };
        let other = if take == 0 { second } else { kevin };
        assert_eq!(g.hand_card(0, g.hand_len(0) - 1), taken);
        assert_eq!(g.know_deck_fact(0, 0, g.deck_len(0) - 1), Some(other), "its player knows what went to the bottom");
        assert_eq!(g.know_rows(1, 0), vec![(kevin, D | H)]);
        views.push(g.know_view(1));
        clean(&mut g);
    }
    assert_eq!(views[0], views[1], "choice independence");
}

/// Row "Reveal": Russell - Finding Adventure reveals the top 2 cards (6.1.14.1): both see the
/// character go to the hand and the rest go to the bottom.
#[test]
fn revealed_cards_are_known_to_both() {
    let c = Cards::new();
    let (russell, kevin, mkb) = (c.id("Russell - Finding Adventure"), c.id("Kevin - Flightless Bird"), c.id("Mother Knows Best"));
    let mut g = c.game(&c.deck(&["Kevin - Flightless Bird", "Mother Knows Best"], 30), &c.deck(&[], 30), &[], &[]);
    let s = g.test_spawn(0, russell, false, false).unwrap();
    let m = moves(&g).into_iter().find(|m| matches!(m, Move::Activate { slot, .. } if *slot == s)).expect("HIDE AND SEEK");
    answer(&mut g, m);
    settle(&mut g);
    assert_eq!(g.know_hand_facts(1, 0), vec![kevin]);
    for v in 0..2 {
        assert_eq!(g.know_deck_fact(v, 0, g.deck_len(0) - 1), Some(mkb), "revealed, then put on the bottom");
    }
    clean(&mut g);
}

/// Row "Reveal (reveal_look's taken card when revealed)": Focused Search, "You may reveal a character
/// card named Kevin or an item card and put it into your hand": the catalog marks the take
/// revealed (`reveal_take`), so both know it; the rest went to the bottom unseen by player 1.
#[test]
fn a_revealed_take_is_known_to_both() {
    let c = Cards::new();
    let (fs, kevin) = (c.id("Focused Search"), c.id("Kevin - Flightless Bird"));
    let mut g = c.game(&c.deck(&["Olaf - Friendly Snowman", "Kevin - Flightless Bird"], 30), &c.deck(&[], 30), &["Focused Search"], &[]);
    g.test_ink(0, 1);
    play(&mut g, fs);
    // Take Kevin, the second card.
    answer(&mut g, Move::Choose(1));
    settle(&mut g);
    assert_eq!(g.know_hand_facts(1, 0), vec![kevin]);
    for t in 0..g.deck_len(0) {
        assert_eq!(g.know_deck_fact(1, 0, t), None, "player 1 saw none of the rest");
    }
    clean(&mut g);
}

/// Row "Search a deck": Don't Be Nervous. The searcher sees the whole deck, then shuffles it: they
/// know every card still in it (floats), positions gone. The found card isn't revealed by any
/// catalog mark, so player 1 doesn't learn it (knowing less).
#[test]
fn a_search_shows_the_searcher_the_whole_deck() {
    let c = Cards::new();
    let (dbn, rapunzel) = (c.id("Don't Be Nervous"), c.id("Rapunzel - Outgoing Artist"));
    let deck0 = c.deck(&["Olaf - Friendly Snowman", "Rapunzel - Outgoing Artist"], 12);
    let mut g = c.game(&deck0, &c.deck(&[], 30), &["Don't Be Nervous"], &[]);
    g.test_ink(0, 5);
    play(&mut g, dbn);
    let i = moves(&g).into_iter().find(|m| matches!(m, Move::Choose(_))).expect("a Princess to find");
    answer(&mut g, i);
    settle(&mut g);
    assert!((0..g.hand_len(0)).any(|i| g.hand_card(0, i) == rapunzel));
    let mut deck: Vec<(u16, u8)> = g.test_hidden_cards(0)[1].iter().map(|c| (*c, D)).collect();
    deck.sort_unstable();
    assert_eq!(g.know_rows(0, 0), deck, "the searcher knows every card in the shuffled deck");
    assert!(g.know_rows(1, 0).is_empty());
    clean(&mut g);
}

/// Row "Shuffle" with Roz: every fact on the deck becomes a float; the new faceup top is seen again,
/// and so is each card drawn from the top while it is faceup.
#[test]
fn a_shuffle_floats_facts_and_a_faceup_top_is_seen_again() {
    let c = Cards::new();
    let (roz, genie) = (c.id("Roz - Always Watching"), c.id("Genie - Supportive Friend"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &[], &[]);
    g.test_spawn(1, roz, false, false);
    let s = g.test_spawn(0, genie, false, false).unwrap();
    answer(&mut g, Move::Quest(s));
    answer(&mut g, Move::Choose(1));
    settle(&mut g);
    // Each of the 3 cards drawn was the faceup top when drawn: player 1 knows all three.
    let mut drawn: Vec<u16> = (0..g.hand_len(0)).map(|i| g.hand_card(0, i)).collect();
    drawn.sort_unstable();
    assert_eq!(g.know_hand_facts(1, 0), drawn);
    let top = g.test_hidden_cards(0)[1].last().copied();
    for v in 0..2 {
        assert_eq!(g.know_deck_fact(v, 0, 0), top, "the new top is faceup");
    }
    if drawn.contains(&genie) {
        assert!(g.know_floats(1, 0).is_empty(), "Genie was seen drawn");
    } else if top == Some(genie) {
        assert!(g.know_floats(1, 0).is_empty(), "Genie is the faceup top");
    } else {
        assert_eq!(g.know_floats(1, 0), vec![(genie, D)]);
    }
    clean(&mut g);
}

/// Row "Hand reveal": Copper - Hound Pup, "chosen player reveals their hand" (6.1.14.1): the other
/// player knows exactly that hand.
#[test]
fn a_revealed_hand_is_known_exactly() {
    let c = Cards::new();
    let copper = c.id("Copper - Hound Pup");
    let hand1 = ["Olaf - Friendly Snowman", "Olaf - Friendly Snowman", "Kevin - Flightless Bird"];
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Copper - Hound Pup"], &hand1);
    g.test_ink(0, 1);
    play(&mut g, copper);
    // Choose player 1.
    answer(&mut g, Move::Choose(1));
    settle(&mut g);
    let mut want = c.ids(&hand1);
    want.sort_unstable();
    assert_eq!(g.know_hand_facts(0, 1), want);
    clean(&mut g);
}

/// Row "Hand reveal" (one card): Rapunzel - Outgoing Artist, "reveal a character card in your hand".
#[test]
fn a_card_revealed_from_a_hand_is_known() {
    let c = Cards::new();
    let (rap, olaf) = (c.id("Rapunzel - Outgoing Artist"), c.id("Olaf - Friendly Snowman"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Olaf - Friendly Snowman", "Mother Knows Best"], &[]);
    let s = g.test_spawn(0, rap, false, false).unwrap();
    g.test_spawn(0, olaf, false, false).unwrap();
    answer(&mut g, Move::Quest(s));
    yes(&mut g);
    // Choose the other character, then the card to reveal: the Olaf in hand.
    let pick = moves(&g).into_iter().find(|m| matches!(m, Move::Choose(x) if g.card_in(*x as u8) == Some(olaf))).expect("Olaf");
    answer(&mut g, pick);
    let i = hand_index(&g, 0, olaf);
    answer(&mut g, Move::Choose(i as u16));
    settle(&mut g);
    assert_eq!(g.know_hand_facts(1, 0), vec![olaf], "{}", debug(&g));
    clean(&mut g);
}

/// Row "Public to hidden": discard to hand (Bruno's Return), discard to the top of the deck
/// (Gazelle - Ballad Singer), play to the bottom (Above the Crowd).
#[test]
fn public_cards_put_into_hidden_zones_are_known_there() {
    let c = Cards::new();
    let (br, olaf) = (c.id("Bruno's Return"), c.id("Olaf - Friendly Snowman"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Bruno's Return"], &[]);
    g.test_ink(0, 2);
    g.test_discard(0, olaf);
    play(&mut g, br);
    settle(&mut g);
    assert_eq!(g.know_hand_facts(1, 0), vec![olaf], "from the discard to the hand");
    clean(&mut g);

    let (gaz, song) = (c.id("Gazelle - Ballad Singer"), c.id("Mother Knows Best"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Gazelle - Ballad Singer"], &[]);
    g.test_ink(0, 5);
    g.test_discard(0, song);
    play(&mut g, gaz);
    yes(&mut g);
    settle(&mut g);
    for v in 0..2 {
        assert_eq!(g.know_deck_fact(v, 0, 0), Some(song), "from the discard to the top");
    }
    clean(&mut g);

    let (atc, kitty) = (c.id("Above the Crowd"), c.id("Pepita - Sweet Kitty"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Above the Crowd"], &[]);
    g.test_ink(0, 5);
    let s = g.test_spawn(1, kitty, false, false).unwrap();
    play(&mut g, atc);
    answer(&mut g, Move::Choose(s as u16));
    settle(&mut g);
    for v in 0..2 {
        assert_eq!(g.know_deck_fact(v, 1, g.deck_len(1) - 1), Some(kitty), "from play to the bottom");
    }
    clean(&mut g);
}

/// Row "Cards put on a deck in any order when any was faceup" (7.2.3): Under the Sea puts two
/// opposing characters on the bottom of their deck; their player orders them, and both players
/// know the order.
#[test]
fn faceup_cards_ordered_onto_a_deck_are_followed_by_both() {
    let c = Cards::new();
    let (uts, olaf, kitty) = (c.id("Under the Sea"), c.id("Olaf - Friendly Snowman"), c.id("Pepita - Sweet Kitty"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Under the Sea"], &[]);
    g.test_ink(0, 8);
    g.test_spawn(1, olaf, false, false).unwrap();
    g.test_spawn(1, kitty, false, false).unwrap();
    play(&mut g, uts);
    settle(&mut g);
    let n = g.deck_len(1);
    let bottom: Vec<u16> = g.test_hidden_cards(1)[1][..2].to_vec();
    let mut got = bottom.clone();
    got.sort_unstable();
    let mut want = vec![olaf, kitty];
    want.sort_unstable();
    assert_eq!(got, want);
    for v in 0..2 {
        assert_eq!(g.know_deck_fact(v, 1, n - 1), Some(bottom[0]));
        assert_eq!(g.know_deck_fact(v, 1, n - 2), Some(bottom[1]));
    }
    clean(&mut g);
}

/// Row "Facedown pile cards carried by a stack to a hand": a boosted character returned to its
/// player's hand takes its facedown card along; only the faceup card is known to the opponent.
#[test]
fn a_facedown_card_carried_to_a_hand_stays_unknown_to_the_opponent() {
    let c = Cards::new();
    let (pete, mkb) = (c.id("Pete - Ghost of Christmas Future"), c.id("Mother Knows Best"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Mother Knows Best"], &[]);
    g.test_ink(0, 4);
    let s = g.test_spawn(0, pete, false, false).unwrap();
    answer(&mut g, Move::Boost(s));
    settle(&mut g);
    play(&mut g, mkb);
    answer(&mut g, Move::Choose(s as u16));
    settle(&mut g);
    assert_eq!(g.hand_len(0), 2);
    assert_eq!(g.know_hand_facts(1, 0), vec![pete]);
    clean(&mut g);
}

/// Row "Inkwell to hand (Minnie Mouse - Urban Visionary)": after choosing to look, her player knows
/// the whole inkwell; the card returned is seen by its owner and not by the opponent, whose facts
/// on that inkwell float over the inkwell and the hand.
#[test]
fn minnie_looks_at_the_inkwell_and_returns_a_card() {
    let c = Cards::new();
    let (minnie, kevin) = (c.id("Minnie Mouse - Urban Visionary"), c.id("Kevin - Flightless Bird"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Kevin - Flightless Bird"], &[]);
    g.test_ink(0, 2);
    // Kevin inked as the turn action: both know it is in the inkwell.
    answer(&mut g, Move::Ink(0));
    assert_eq!(g.know_ink_facts(1, 0), vec![kevin]);
    let s = g.test_spawn(0, minnie, false, false).unwrap();
    answer(&mut g, Move::Quest(s));
    settle(&mut g);
    answer(&mut g, Move::EndTurn);
    // "you may look at the cards in your inkwell": Choose(1) looks.
    answer(&mut g, Move::Choose(1));
    let unknown = g.test_hidden_cards(0)[2].iter().copied().find(|c| *c != kevin).unwrap();
    let mut whole: Vec<u16> = g.test_hidden_cards(0)[2].clone();
    whole.sort_unstable();
    assert_eq!(g.know_ink_facts(0, 0), whole, "she looked: she knows the whole inkwell");
    // Return Kevin.
    let k = g.test_hidden_cards(0)[2].iter().position(|c| *c == kevin).unwrap();
    answer(&mut g, Move::Choose(k as u16));
    settle(&mut g);
    assert_eq!(g.know_rows(1, 0), vec![(kevin, H | I)], "it may have been any card of that inkwell");
    assert_eq!(g.know_ink_facts(0, 0), vec![unknown, unknown], "{}", debug(&g));
    clean(&mut g);
}

/// Row "Effects that put cards from a hand on a deck, unrevealed": Aladdin & Genie - Mischievous Pals
/// put cards from the hand on the bottom of the deck in any order. Their owner knows where; the
/// opponent's facts on that hand float over the hand and the deck.
#[test]
fn cards_put_from_a_hand_on_the_bottom_are_known_to_their_owner() {
    let c = Cards::new();
    let (ag, mkb, olaf, kitty) =
        (c.id("Aladdin & Genie - Mischievous Pals"), c.id("Mother Knows Best"), c.id("Olaf - Friendly Snowman"), c.id("Pepita - Sweet Kitty"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Mother Knows Best", "Aladdin & Genie - Mischievous Pals", "Pepita - Sweet Kitty"], &[]);
    g.test_ink(0, 8);
    let s = g.test_spawn(0, olaf, false, false).unwrap();
    play(&mut g, mkb);
    answer(&mut g, Move::Choose(s as u16));
    settle(&mut g);
    assert_eq!(g.know_hand_facts(1, 0), vec![olaf]);
    play(&mut g, ag);
    yes(&mut g);
    // Put Pepita on the bottom, then finish.
    let i = hand_index(&g, 0, kitty);
    answer(&mut g, Move::Choose(i as u16));
    answer(&mut g, Move::Decline);
    settle(&mut g);
    assert_eq!(g.know_deck_fact(0, 0, g.deck_len(0) - 1), Some(kitty));
    assert_eq!(g.know_deck_fact(1, 0, g.deck_len(0) - 1), None);
    assert_eq!(g.know_rows(1, 0), vec![(olaf, D | H)]);
    clean(&mut g);
}

/// Row "Reveal (reveal_top)" and its private form: Monterey Jack - Watchful Ranger, "you may reveal
/// the top card of your deck. If it's a character card, you may put it into your hand." Revealed,
/// both know the card taken; with the reveal declined, the catalog's `private` reveal is looked at by
/// its player alone, so the other player's fact on that top card floats.
#[test]
fn monterey_jacks_reveal_is_public_and_its_declined_reveal_private() {
    let c = Cards::new();
    let (jack, kevin) = (c.id("Monterey Jack - Watchful Ranger"), c.id("Kevin - Flightless Bird"));
    for reveal in [true, false] {
        let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Monterey Jack - Watchful Ranger"], &[]);
        g.test_ink(0, 3);
        kevin_on_top(&c, &mut g, 0);
        play(&mut g, jack);
        // The "you may reveal" (Choose(1) reveals; Decline runs the private look instead).
        answer(&mut g, if reveal { Move::Choose(1) } else { Move::Decline });
        // Put the character into the hand.
        let take = moves(&g).into_iter().find(|m| matches!(m, Move::Choose(_))).expect("take Kevin");
        answer(&mut g, take);
        settle(&mut g);
        assert_eq!(g.hand_card(0, g.hand_len(0) - 1), kevin);
        if reveal {
            assert_eq!(g.know_hand_facts(1, 0), vec![kevin], "revealed, then put into the hand");
        } else {
            assert_eq!(g.know_hand_facts(1, 0), Vec::<u16>::new());
            assert_eq!(g.know_rows(1, 0), vec![(kevin, D | H)], "player 1 only knows Kevin was the top card");
        }
        clean(&mut g);
    }
}

/// Review round 1, the reviewer's probe: Scrooge McDuck - Reformed Ebenezer puts player 0's top card
/// facedown under Kevin - Flightless Bird (nobody sees it, 8.4.2). With player 1's Roz - Always
/// Watching in play, Kevin quests and BACK TO THE NEST puts Kevin and that card on top of the deck, in
/// an order player 0 chooses (7.2.3). Nobody may learn the facedown card, unless it ends up the faceup
/// top card once the stack is on the deck. Before the fix, each card of the stack was granted as the
/// "top" while the next one went over it.
#[test]
fn roz_does_not_reveal_a_facedown_card_put_on_top_with_its_stack() {
    let c = Cards::new();
    let (roz, kevin, scrooge) = (c.id("Roz - Always Watching"), c.id("Kevin - Flightless Bird"), c.id("Scrooge McDuck - Reformed Ebenezer"));
    for facedown_on_top in [false, true] {
        let deck0 = c.deck(&["Olaf - Friendly Snowman", "Pepita - Sweet Kitty", "Big Nose - Lovesick Poet"], 14);
        let mut g = c.game(&deck0, &c.deck(&[], 30), &["Scrooge McDuck - Reformed Ebenezer"], &[]);
        g.test_ink(0, 9);
        let k = g.test_spawn(0, kevin, false, false).unwrap();
        play(&mut g, scrooge);
        // "you may put a card from the top of your deck facedown under each of your other characters"
        let mut guard = 0;
        while !g.is_settled() && guard < 10 {
            let ms = moves(&g);
            let m = ms
                .iter()
                .copied()
                .find(|m| matches!(m, Move::Choose(x) if *x as u8 == k))
                .or_else(|| ms.iter().copied().find(|m| matches!(m, Move::Choose(1))))
                .unwrap_or(ms[0]);
            g.apply(m);
            guard += 1;
        }
        let under = g.test_hidden_cards(0)[3].clone();
        assert_eq!(under.len(), 1, "one facedown card under Kevin");
        let hidden = under[0];
        g.test_spawn(1, roz, false, false);
        g.apply(Move::Quest(k));
        // Player 0 orders the two cards (ZS_ORDER). Until then neither card of the stack is the
        // faceup top, and nobody knows the facedown one.
        assert!(!g.is_settled(), "the stack waits to be ordered");
        let n = g.deck_len(0);
        for v in 0..2u8 {
            for t in 0..n {
                let real = g.test_hidden_cards(0)[1][(n - 1 - t) as usize];
                if real == hidden {
                    assert_eq!(g.know_deck_fact(v, 0, t), None, "player {v} knows the facedown card while the stack is ordered");
                }
            }
        }
        assert_eq!(g.know_fits(&g.redeal_known(1, &mut Rng::new(5)), 1), 0);
        // First pick: Kevin (Choose(0)) or the facedown card (Choose(1)) goes on top.
        answer(&mut g, Move::Choose(if facedown_on_top { 1 } else { 0 }));
        settle(&mut g);
        let top = g.test_hidden_cards(0)[1].last().copied().unwrap();
        for v in 0..2u8 {
            assert_eq!(g.know_deck_fact(v, 0, 0), Some(top), "the faceup top card is known to both");
            if !facedown_on_top {
                assert_eq!(top, kevin);
                assert_eq!(g.know_deck_fact(v, 0, 1), None, "the facedown card under Kevin stays unknown to player {v}");
            } else {
                assert_eq!(top, hidden, "on top it is faceup (Roz), so both know it");
                assert_eq!(g.know_deck_fact(v, 0, 1), Some(kevin), "Kevin's place is known (7.2.3)");
            }
        }
        clean(&mut g);
    }
}

/// Review round 1: with Roz in play, a stack of Kevin and two facedown cards ordered onto the top of
/// the deck shows no card while its order is still being chosen; the first card picked for the top
/// is known only once the order is done.
#[test]
fn roz_shows_no_card_of_a_stack_until_its_order_is_chosen() {
    let c = Cards::new();
    let (roz, kevin) = (c.id("Roz - Always Watching"), c.id("Kevin - Flightless Bird"));
    let deck0 = c.deck(&["Olaf - Friendly Snowman", "Pepita - Sweet Kitty", "Big Nose - Lovesick Poet"], 14);
    let mut g = c.game(&deck0, &c.deck(&[], 30), &[], &[]);
    g.test_spawn(1, roz, false, false);
    let s = g.test_spawn(0, kevin, false, false).unwrap();
    g.test_put_under(s, 2);
    let under: Vec<u16> = g.test_hidden_cards(0)[3].clone();
    g.apply(Move::Quest(s));
    // First pick: the card at position 1 from the top, a facedown card, goes on top.
    answer(&mut g, Move::Choose(1));
    assert!(!g.is_settled(), "two cards left to order");
    let n = g.deck_len(0);
    let deck = g.test_hidden_cards(0)[1].clone();
    for v in 0..2u8 {
        for t in 0..3u8 {
            let real = deck[(n - 1 - t) as usize];
            if under.contains(&real) {
                assert_eq!(g.know_deck_fact(v, 0, t), None, "player {v} knows a facedown card mid-order");
            }
        }
    }
    settle(&mut g);
    let top = g.test_hidden_cards(0)[1].last().copied().unwrap();
    assert!(under.contains(&top), "the first pick is on top");
    for v in 0..2u8 {
        assert_eq!(g.know_deck_fact(v, 0, 0), Some(top), "once the order is chosen the top card is faceup");
    }
    clean(&mut g);
}

/// Review round 1: Power Surge, "Each player puts the top 2 cards of their deck into their inkwell
/// facedown and exerted": the two cards go together (7.5.2). With Roz in play only the first was ever
/// the faceup top; the second must stay unknown.
#[test]
fn power_surge_with_roz_shows_only_the_faceup_top_card() {
    let c = Cards::new();
    let (surge, roz, first, second) =
        (c.id("Power Surge"), c.id("Roz - Always Watching"), c.id("Olaf - Friendly Snowman"), c.id("Pepita - Sweet Kitty"));
    let mut g = c.game(&c.deck(&["Olaf - Friendly Snowman", "Pepita - Sweet Kitty"], 30), &c.deck(&[], 30), &["Power Surge"], &[]);
    g.test_ink(0, 9);
    g.test_spawn(1, roz, false, false);
    play(&mut g, surge);
    settle(&mut g);
    assert!(g.test_hidden_cards(0)[2].contains(&second));
    for v in 0..2u8 {
        assert_eq!(g.know_ink_facts(v, 0), vec![first], "only the faceup top card is known in the inkwell");
    }
    clean(&mut g);
}

/// The careful-opponent hand rule (Alex, November 21, 2026): a player may rearrange their hand at
/// any time (7.3.2), and a careful opponent does, so the index a card leaves a hand from never tells
/// the other player which copy it was. Player 1 has two copies of Pepita - Sweet Kitty in hand: one
/// that Mother Knows Best bounced back (player 0 knows it, at its index) and one drawn (player 0
/// doesn't know it). Player 1 plays one of them, the drawn copy or the known one: either way player
/// 0 now knows no Pepita in that hand, and no fact is left on the bounced copy's index.
#[test]
fn a_copy_played_from_a_hand_never_tells_which_copy_it_was() {
    let c = Cards::new();
    let (mkb, kitty) = (c.id("Mother Knows Best"), c.id("Pepita - Sweet Kitty"));
    let mut seen: Vec<String> = Vec::new();
    for play_known in [false, true] {
        let mut g = c.game(&c.deck(&[], 30), &c.deck(&["Pepita - Sweet Kitty"], 30), &["Mother Knows Best"], &[]);
        g.test_ink(0, 3);
        g.test_ink(1, 9);
        let s = g.test_spawn(1, kitty, false, false).unwrap();
        play(&mut g, mkb);
        answer(&mut g, Move::Choose(s as u16));
        settle(&mut g);
        let known = hand_index(&g, 1, kitty);
        assert_eq!(g.know_hand_fact(0, 1, known), Some(kitty), "the bounced copy is known at its index");
        // Player 1's turn: they draw the other copy, which player 0 doesn't see.
        end_turn(&mut g);
        let drawn = (0..g.hand_len(1)).find(|i| *i != known && g.hand_card(1, *i) == kitty).expect("the drawn copy");
        assert_eq!(g.know_hand_fact(0, 1, drawn), None, "the drawn copy is unknown to player 0");
        assert_eq!(g.know_hand_facts(0, 1), vec![kitty]);
        let index = if play_known { known } else { drawn };
        answer(&mut g, Move::Play { hand: index, how: How::Cast { exerted: false } });
        settle(&mut g);
        assert_eq!(g.test_hidden_cards(1)[0].iter().filter(|x| **x == kitty).count(), 1, "one copy is left in hand");
        assert!(g.know_hand_facts(0, 1).is_empty(), "player 0 knows no Pepita in that hand (played the known copy: {play_known})");
        assert!((0..g.hand_len(1)).all(|i| g.know_hand_fact(0, 1, i).is_none()), "no fact is left on any index");
        assert!(g.know_floats(0, 1).iter().all(|(card, _)| *card != kitty), "nor a float for it");
        seen.push(g.know_view(0));
        clean(&mut g);
    }
    assert_eq!(seen[0], seen[1], "player 0 knows the same whichever copy was played");
}

#[allow(dead_code)]
fn debug(g: &Game) -> String {
    format!("{:?} | {} | {}", moves(g), g.know_view(0), g.know_view(1))
}

#[allow(dead_code)]
fn floats(g: &Game, v: u8, p: u8) -> Vec<(u16, u8)> {
    sorted(g.know_floats(v, p))
}


// ------------------------------------------------------------------------------- facedown cards (unit cardnet_complete)

/// Activate Roo - Little Helper's HOPPING IN ("Put this character facedown under one of your characters or locations
/// with Boost") onto the permanent in `host`.
fn roo_hops_under(g: &mut Game, roo: u8, host: u8) {
    let act = moves(g).into_iter().find(|m| matches!(m, Move::Activate { slot, .. } if *slot == roo)).expect("HOPPING IN");
    g.apply(act);
    answer(g, Move::Choose(host as u16));
    settle(g);
}

/// Row "A public card put facedown under a permanent" (Roo - Little Helper's HOPPING IN): both players saw Roo in play,
/// so both remember it under Pete, though nobody may look at it now (5.1.1.10; perfect memory, AGENTS.md). Pete returns
/// to player 0's hand (Mother Knows Best), Roo with him (5.1.1.7): player 1 follows Roo into that hand.
#[test]
fn a_public_card_put_facedown_under_is_known_to_both_and_followed() {
    let c = Cards::new();
    let (roo, pete, mkb) = (c.id("Roo - Little Helper"), c.id("Pete - Ghost of Christmas Future"), c.id("Mother Knows Best"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &[], &[]);
    let r = g.test_spawn(0, roo, false, false).unwrap();
    let s = g.test_spawn(0, pete, false, false).unwrap();
    roo_hops_under(&mut g, r, s);
    assert_eq!(g.test_hidden_cards(0)[3], vec![roo]);
    for v in 0..2 {
        assert_eq!(g.know_under_facts(v, 0), vec![(s, 0, roo)], "player {v} saw Roo go under Pete");
    }
    clean(&mut g);
    // Player 1's turn: Mother Knows Best returns Pete, and Roo with him, to player 0's hand.
    g.test_main(1);
    g.test_ink(1, 3);
    g.test_hand(1, mkb);
    play(&mut g, mkb);
    answer(&mut g, Move::Choose(s as u16));
    settle(&mut g);
    assert_eq!(g.know_hand_facts(1, 0), sorted(vec![(pete, 0), (roo, 0)]).into_iter().map(|(c, _)| c).collect::<Vec<u16>>());
    assert!(g.know_under_facts(1, 0).is_empty());
    clean(&mut g);
}

/// Row "Cards from a discard put facedown under a permanent" (Mickey Mouse - Bob Cratchit, A GIVING HEART: "When this
/// character is banished in a challenge, you may put all cards that were under him under another chosen character or
/// location of yours facedown"). HARD WORK put player 0's unknown top card under him: nobody knows it. Banished in a
/// challenge, his pile goes to the discard, faceup (5.1.1.7, 7.6.2): both players see it. A GIVING HEART puts it
/// facedown under Meeko: both remember it there.
#[test]
fn cards_from_a_discard_put_facedown_under_are_known_to_both() {
    let c = Cards::new();
    let (bob, meeko, pete) = (c.id("Mickey Mouse - Bob Cratchit"), c.id("Meeko - Lucky Raccoon"), c.id("Pete - Ghost of Christmas Future"));
    let mut g = c.game(&c.deck(&["Olaf - Friendly Snowman"], 30), &c.deck(&[], 30), &[], &[]);
    let b = g.test_spawn(0, bob, false, false).unwrap();
    let m = g.test_spawn(0, meeko, false, false).unwrap();
    answer(&mut g, Move::Quest(b));
    settle(&mut g);
    let under = g.test_hidden_cards(0)[3].clone();
    assert_eq!(under.len(), 1, "HARD WORK put a card under him");
    for v in 0..2 {
        assert!(g.know_under_facts(v, 0).is_empty(), "nobody saw it");
    }
    clean(&mut g);
    g.test_main(1);
    let attacker = g.test_spawn(1, pete, false, false).unwrap();
    answer(&mut g, Move::Challenge { attacker, defender: b });
    for _ in 0..20 {
        if g.is_settled() {
            break;
        }
        // Yes to "you may", Meeko as the character to put the cards under.
        let ms = moves(&g);
        let mv = ms.iter().copied().find(|x| *x == Move::Choose(m as u16)).or_else(|| ms.iter().copied().find(|x| *x == Move::Choose(1))).unwrap_or(ms[0]);
        g.apply(mv);
    }
    assert!(!g.test_in_play(b), "Bob Cratchit was banished");
    assert_eq!(g.test_hidden_cards(0)[3], under, "the card that was under him is under Meeko now");
    for v in 0..2 {
        assert_eq!(g.know_under_facts(v, 0), vec![(m, 0, under[0])], "player {v} saw it in the discard");
    }
    clean(&mut g);
}

/// Row "A stack with a known facedown card put into a deck" (Above the Crowd: "Put chosen opposing character with 3 ¤
/// or less on the bottom of their player's deck"): Jasmine - Soothing Princess and Roo (facedown under her, known to
/// both) go to the bottom of player 0's deck in an order player 0 chooses (7.2.3). Jasmine is faceup: both know her
/// place (7.2.3). Roo is facedown: its owner, who orders the cards, knows its place; player 1 only that Roo is in that
/// deck (7.2.3.1: facedown cards are freely ordered, out of sight for a careful player).
#[test]
fn a_known_facedown_card_put_into_a_deck_is_placed_by_its_owner_only() {
    let c = Cards::new();
    let (roo, pete, atc) = (c.id("Roo - Little Helper"), c.id("Jasmine - Soothing Princess"), c.id("Above the Crowd"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &[], &[]);
    let r = g.test_spawn(0, roo, false, false).unwrap();
    let s = g.test_spawn(0, pete, false, false).unwrap();
    roo_hops_under(&mut g, r, s);
    g.test_main(1);
    g.test_ink(1, 5);
    g.test_hand(1, atc);
    play(&mut g, atc);
    answer(&mut g, Move::Choose(s as u16));
    settle(&mut g);
    let n = g.deck_len(0);
    let bottom: Vec<u16> = g.test_hidden_cards(0)[1][..2].to_vec();
    let mut got = bottom.clone();
    got.sort_unstable();
    assert_eq!(got, sorted(vec![(pete, 0), (roo, 0)]).into_iter().map(|(c, _)| c).collect::<Vec<u16>>());
    let at = |card: u16| n - 1 - bottom.iter().position(|&x| x == card).unwrap() as u8;
    assert_eq!(g.know_deck_fact(0, 0, at(roo)), Some(roo), "its owner knows where Roo is");
    assert_eq!(g.know_deck_fact(0, 0, at(pete)), Some(pete));
    assert_eq!(g.know_deck_fact(1, 0, at(pete)), Some(pete), "Jasmine was faceup: both know her place");
    assert_eq!(g.know_deck_fact(1, 0, at(roo)), None, "player 1 doesn't know Roo's place");
    assert_eq!(g.know_floats(1, 0), vec![(roo, D)], "player 1 knows Roo is in that deck");
    clean(&mut g);
}

/// Row "A pile left in the Play zone out of play" (8.10.8.5; known issue A48's scenario): Kevin - Flightless Bird goes
/// on top of player 0's deck in plain sight; Scrooge McDuck - Reformed Ebenezer's SPREADING JOY puts him facedown under
/// Meilin Lee - Popular Red Panda (Temporary-shifted onto Meilin Lee - Superficially Obedient); Visiting Christmas Past
/// puts Superficially Obedient into the inkwell, so Kevin is the first card under her; at the end of the turn she
/// returns alone (8.10.8.5) and Kevin stays facedown in player 0's Play zone, out of play. Both still know it is him,
/// and the re-deal keeps him there.
#[test]
fn a_known_facedown_card_left_in_the_play_zone_is_remembered() {
    let c = Cards::new();
    let (obedient, popular, scrooge, past, kevin) = (c.id("Meilin Lee - Superficially Obedient"), c.id("Meilin Lee - Popular Red Panda"),
        c.id("Scrooge McDuck - Reformed Ebenezer"), c.id("Visiting Christmas Past"), c.id("Kevin - Flightless Bird"));
    let mut g = c.game(&c.deck(&[], 30), &c.deck(&[], 30), &["Meilin Lee - Popular Red Panda", "Scrooge McDuck - Reformed Ebenezer",
        "Visiting Christmas Past"], &[]);
    g.test_ink(0, 3 + 6 + 3);
    let o = g.test_spawn(0, obedient, false, false).unwrap();
    let me = g.to_move();
    let shift = moves(&g)
        .into_iter()
        .find(|mv| matches!(mv, Move::Play { hand, how: How::Shift { onto, .. } } if *onto == o && g.hand_card(me, *hand) == popular))
        .expect("Temporary Shift onto Superficially Obedient");
    g.apply(shift);
    settle(&mut g);
    kevin_on_top(&c, &mut g, 0);
    play(&mut g, scrooge);
    yes(&mut g);
    settle(&mut g);
    for v in 0..2 {
        assert_eq!(g.know_under_facts(v, 0), vec![(o, 1, kevin)], "player {v} saw Kevin go under her, after Superficially Obedient");
    }
    play(&mut g, past);
    let picks: Vec<Move> = moves(&g).into_iter().filter(|m| matches!(m, Move::Choose(_))).collect();
    g.apply(picks[0]);
    g.apply(Move::Decline);
    settle(&mut g);
    for v in 0..2 {
        assert_eq!(g.know_under_facts(v, 0), vec![(o, 0, kevin)], "Kevin is the first card under her now");
    }
    clean(&mut g);
    answer(&mut g, Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.test_play_rest(0), vec![(kevin, true)], "Kevin stays facedown in the Play zone (8.10.8.5)");
    for v in 0..2 {
        assert_eq!(g.know_rest_facts(v, 0), vec![(0, kevin)], "player {v} still knows it is Kevin");
        assert!(g.know_under_facts(v, 0).is_empty());
        for seed in 0..5 {
            assert_eq!(g.redeal_known(v, &mut Rng::new(seed)).test_play_rest(0), vec![(kevin, true)], "the re-deal keeps him there");
        }
    }
    clean(&mut g);
}

/// The re-deal keeps every facedown card its viewer knows where it is, and still re-deals the ones nobody saw. Pete
/// Boosts player 0's unknown top card (nobody knows it), then Roo hops under him (both know Roo). Every copy keeps Roo
/// at its place under Pete; the Boosted card is dealt from the viewer's unknown cards, so it varies from copy to copy;
/// every copy fits what its viewer knows (`know_fits`) with no error, and a tracked copy carries the facts.
#[test]
fn the_redeal_keeps_known_facedown_cards_and_redeals_unseen_ones() {
    let c = Cards::new();
    let (roo, pete) = (c.id("Roo - Little Helper"), c.id("Pete - Ghost of Christmas Future"));
    let deck: Vec<u16> = c.deck(&["Olaf - Friendly Snowman", "Pepita - Sweet Kitty", "Big Nose - Lovesick Poet", "Genie - Supportive Friend",
        "Mother Knows Best", "Kevin - Flightless Bird"], 30);
    let mut g = c.game(&deck, &c.deck(&[], 30), &[], &[]);
    g.test_ink(0, 1);
    let s = g.test_spawn(0, pete, false, false).unwrap();
    let r = g.test_spawn(0, roo, false, false).unwrap();
    answer(&mut g, Move::Boost(s));
    settle(&mut g);
    roo_hops_under(&mut g, r, s);
    let real = g.test_hidden_cards(0)[3].clone();
    assert_eq!(real.len(), 2);
    assert_eq!(real[1], roo, "Roo went last in the pile");
    clean(&mut g);
    for v in 0..2u8 {
        assert_eq!(g.know_under_facts(v, 0), vec![(s, 1, roo)]);
        let mut dealt = std::collections::BTreeSet::new();
        for seed in 0..40 {
            let d = g.redeal_known(v, &mut Rng::new(seed));
            let under = d.test_hidden_cards(0)[3].clone();
            assert_eq!(under[1], roo, "viewer {v} seed {seed}: Roo stays where it is known to be");
            dealt.insert(under[0]);
            assert_eq!(d.know_errors(), 0);
            assert_eq!(g.know_fits(&d, v), 0, "viewer {v} seed {seed}: the copy fits what the viewer knows");
            let t = g.redeal_known_tracked(v, &mut Rng::new(seed));
            assert_eq!(t.test_hidden_key(), d.test_hidden_key(), "the tracked copy is the same deal");
            assert_eq!(t.know_under_facts(v, 0), vec![(s, 1, roo)], "and carries the viewer's facts");
            assert_eq!(t.know_view(v), g.know_view(v));
        }
        assert!(dealt.len() > 1, "viewer {v}: the unseen Boosted card is re-dealt ({dealt:?})");
    }
}
