//! Unit declined_reveal (known issue B11, decided by the text): a declined "you may reveal the top
//! card of your deck" leaves the later sentences to resolve. Rules references are to
//! references/rules-2026-10.txt.
//!
//! 6.1.4: "If an effect contains the word 'may,' the player whose ability generated the effect can
//! choose whether they want it to happen as the effect resolves. If the player chooses not to have it
//! happen, that effect resolves with no effect, and no part of the 'you may' sentence is performed. If
//! an ability or action has multiple effects separated by periods, and one of them contains the word
//! 'may,' the choice applies only to that specific effect; the others resolve as normal." 6.2.5: "Some
//! triggered abilities are written as, '[Trigger Condition], [Effect]. [Effect].' Both effects are
//! linked to the trigger condition, but each effect is independent of the other." 6.1.5.1: in "[A]. If
//! you do, [B]", [B] needs [A], so Dash Parr's "If you do" is false once the reveal is declined and his
//! "Otherwise" applies. The "If it's [kind]" sentences check the top card of the deck, which is there
//! whether or not it was revealed (6.1.11; an effect may direct a look, 7.1.3; 6.7.2.1); 6.1.14.3 binds
//! an action to revealed cards only "if ... that same effect revealed cards earlier". Decision 6
//! (docs/RULES-DECISIONS.md section 10; the official Prophetic Vision ruling, 1.1.4): a declined take
//! or play of the card takes "Otherwise".
//!
//! Root cause (main 0d97bd6): the exported programs make the reveal the whole ability's "may" (Dash
//! Parr - Super Fast's `playrule_top`, Monterey Jack - Watchful Ranger's and Simba - King in the
//! Making's `reveal_top`: effect `optional`, `begin_lab_from`'s YesNo), so declining it skips every
//! later sentence; and a declined reveal ends Fairy Godmother - Magical Benefactor's ability
//! (lab_reveal.rs `lab_play_top`, PT_REVEAL declined: `rv_done`).
//!
//! The reveal's yes/no is `Choose(1)` (reveal) and `Decline` (don't), in either order: on main the
//! ability's YesNo (`[Choose(1), Decline]`); after the fix the programs' own `optional` instruction
//! (the same YesNo moves; its `else` holds what a declined reveal still does: Dash Parr's
//! `zone_mill`, the others' `reveal_top` again) or, for Fairy Godmother's "their player may
//! reveal", PT_REVEAL (`[Decline, Choose(1)]`), which now goes on to the play-or-bottom choice.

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

fn deck(g: &Game, p: usize) -> Vec<String> {
    names(&player(g, p)["deck"])
}

fn hand(g: &Game, p: usize) -> Vec<String> {
    names(&player(g, p)["hand"])
}

fn discard(g: &Game, p: usize) -> Vec<String> {
    names(&player(g, p)["discard"])
}

fn board(g: &Game, p: usize) -> Vec<String> {
    names(&player(g, p)["board"])
}

fn board_has(g: &Game, p: usize, prefix: &str) -> bool {
    board(g, p).iter().any(|b| b.starts_with(prefix))
}

fn ready_ink(g: &Game, p: usize) -> i64 {
    player(g, p)["ready_ink"].as_i64().unwrap()
}

fn moves(g: &Game) -> Vec<Move> {
    g.legal().as_slice().to_vec()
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

const ALAN: &str = "Alan-a-Dale - Loyal Bard"; // a character card, cost 2 (Singer 4, nothing else)
const VISIONS: &str = "Hen Wen's Visions"; // an action card
const POT_OF_HONEY: &str = "Pot of Honey"; // an item card, cost 1 (one activated ability)
const LANTERN: &str = "Lantern"; // an item card: the filler under the tested top card
const ABUELITA: &str = "Abuelita - Loving Grandmother"; // a vanilla opposing character to banish

/// A deck, top card first: `top` and then five Lanterns, so its top and bottom differ.
fn deck_with(db: &CardDb, top: &str) -> Vec<u16> {
    let mut d = vec![card(db, top)];
    d.extend(vec![card(db, LANTERN); 5]);
    d
}

fn lanterns_then(last: Option<&str>) -> Vec<String> {
    let mut v = vec![LANTERN.to_string(); 5];
    v.extend(last.map(|s| s.to_string()));
    v
}

/// The reveal's yes/no for `who`: exactly `Choose(1)` (reveal) and `Decline` (don't), either order.
fn at_reveal(g: &Game, who: u8) {
    assert!(!g.is_settled(), "the reveal's yes/no is offered");
    assert_eq!(g.to_move(), who, "the revealing player decides (6.1.4, 1.4.3)");
    let ms = moves(g);
    assert!(ms.len() == 2 && ms.contains(&Move::Choose(1)) && ms.contains(&Move::Decline), "the reveal is a yes/no: {ms:?}");
}

/// The "you may [take or play] it" choice for `who`: `Decline` first, then the take or play moves.
/// Returns the first take or play.
fn take_or_decline(g: &Game, who: u8, what: &str) -> Move {
    assert!(!g.is_settled(), "{what}: nothing is offered (main: the declined reveal ended the ability)");
    assert_eq!(g.to_move(), who, "{what}: the wrong player decides");
    let ms = moves(g);
    assert_eq!(ms[0], Move::Decline, "{what}: \"you may\" can be declined (decision 6): {ms:?}");
    assert!(ms.len() >= 2, "{what}: no take or play is offered: {ms:?}");
    ms[1]
}

/// Dash Parr - Super Fast, FOLLOW ME!: "Whenever this character quests, you may reveal the top card
/// of your deck. If you do, you may play it. Otherwise, put it into your discard. (You pay all
/// costs.)" Declined, the reveal is not performed (6.1.4), so "If you do" is false (6.1.5.1) and
/// "Otherwise" puts the top card into the discard: the deck is one card shorter. Accepted: the card
/// may be played paying its cost, or declined into the discard (decision 6), as before.
#[test]
fn dash_parr_super_fast_declined_reveal_puts_the_top_card_into_the_discard() {
    let db = db();
    let dash = card(&db, "Dash Parr - Super Fast");
    let quest = || {
        let mut g = Game::from_setup(db.clone(), [&deck_with(&db, ALAN), &deck_of(card(&db, LANTERN))], [&[], &[]], 0);
        g.test_ink(0, 3);
        let d = g.test_spawn(0, dash, false, false).unwrap();
        g.apply(Move::Quest(d));
        at_reveal(&g, 0);
        g
    };

    // Accepted (as before).
    let mut g = quest();
    g.apply(Move::Choose(1));
    let play_it = take_or_decline(&g, 0, &format!("revealed {ALAN}"));
    let mut declined = g.clone();
    declined.apply(Move::Decline);
    settle(&mut declined);
    assert_eq!((discard(&declined, 0), deck(&declined, 0)), (vec![ALAN.to_string()], lanterns_then(None)),
               "decision 6: a declined play takes \"Otherwise\", the discard");
    g.apply(play_it);
    settle(&mut g);
    assert!(board_has(&g, 0, &format!("{ALAN}|")), "played: {:?}", board(&g, 0));
    assert_eq!(ready_ink(&g, 0), 1, "\"You pay all costs\": 2 of the 3 ink");
    assert_eq!((discard(&g, 0), deck(&g, 0)), (vec![], lanterns_then(None)));

    // Declined: "If you do" is false, "Otherwise" applies.
    let mut g = quest();
    g.apply(Move::Decline);
    assert!(g.is_settled(), "no play is offered: the card was not revealed (\"If you do\", 6.1.5.1): {:?}", moves(&g));
    assert_eq!((discard(&g, 0), deck(&g, 0)), (vec![ALAN.to_string()], lanterns_then(None)),
               "6.1.4/6.1.5.1: with the reveal declined, \"Otherwise, put it into your discard\" moves the top card");
    assert_eq!(board(&g, 0).len(), 1, "nothing is played: {:?}", board(&g, 0));
    assert_eq!(ready_ink(&g, 0), 3);
}

/// Monterey Jack - Watchful Ranger, BIRD'S-EYE VIEW: "When you play this character, you may reveal the
/// top card of your deck. If it's a character card, you may put it into your hand. Otherwise, put it
/// on the bottom of your deck." The declined "may" covers its own sentence only (6.1.4, 6.2.5): a
/// character on top may still be put into the hand, and declining that too takes "Otherwise"
/// (decision 6); any other card goes on the bottom.
#[test]
fn monterey_jack_watchful_ranger_declined_reveal_still_checks_the_top_card() {
    let db = db();
    let jack = card(&db, "Monterey Jack - Watchful Ranger");
    let start = |top: &str| {
        let mut g = Game::from_setup(db.clone(), [&deck_with(&db, top), &deck_of(card(&db, LANTERN))], [&[jack], &[]], 0);
        g.test_ink(0, 3);
        play(&mut g, jack);
        at_reveal(&g, 0);
        g.apply(Move::Decline);
        g
    };

    let mut g = start(ALAN);
    let take = take_or_decline(&g, 0, &format!("unrevealed {ALAN} on top"));
    assert_eq!(moves(&g), vec![Move::Decline, Move::Choose(0)], "take it into the hand, or not");
    let mut declined = g.clone();
    declined.apply(Move::Decline);
    settle(&mut declined);
    assert_eq!((hand(&declined, 0), deck(&declined, 0)), (vec![], lanterns_then(Some(ALAN))),
               "decision 6: the declined take takes \"Otherwise\", the bottom");
    g.apply(take);
    settle(&mut g);
    assert_eq!((hand(&g, 0), deck(&g, 0)), (vec![ALAN.to_string()], lanterns_then(None)), "into the hand");

    let g = start(VISIONS);
    assert!(g.is_settled(), "no take is offered for an action card: {:?}", moves(&g));
    assert_eq!(deck(&g, 0), lanterns_then(Some(VISIONS)),
               "6.1.4/6.2.5: with the reveal declined, \"Otherwise, put it on the bottom of your deck\"");
}

/// Simba - King in the Making, TIMELY ALLIANCE: "Whenever you put a card under this character, you
/// may reveal the top card of your deck. If it's a character card, you may play that character for
/// free and they enter play exerted. Otherwise, put it on the bottom of your deck." Boost puts the top
/// card under him. The reveal declined (6.1.4, 6.2.5): a character on top may still be played for free,
/// exerted; declined, it goes on the bottom (decision 6); any other card goes on the bottom.
#[test]
fn simba_king_in_the_making_declined_reveal_still_offers_a_free_exerted_play() {
    let db = db();
    let simba = card(&db, "Simba - King in the Making");
    let lantern = card(&db, LANTERN);
    let start = |top: &str| {
        let mut d0 = vec![lantern]; // Boost puts this Lantern under Simba
        d0.extend(deck_with(&db, top));
        let mut g = Game::from_setup(db.clone(), [&d0, &deck_of(lantern)], [&[], &[]], 0);
        g.test_ink(0, 5);
        let s = g.test_spawn(0, simba, false, false).unwrap();
        g.apply(Move::Boost(s));
        assert_eq!(ready_ink(&g, 0), 2, "Boost 3");
        at_reveal(&g, 0);
        g.apply(Move::Decline);
        g
    };

    let mut g = start(ALAN);
    let play_it = take_or_decline(&g, 0, &format!("unrevealed {ALAN} on top"));
    let mut declined = g.clone();
    declined.apply(Move::Decline);
    settle(&mut declined);
    assert_eq!(deck(&declined, 0), lanterns_then(Some(ALAN)), "decision 6: the declined play takes \"Otherwise\", the bottom");
    assert!(!board_has(&declined, 0, &format!("{ALAN}|")));
    g.apply(play_it);
    settle(&mut g);
    assert!(board_has(&g, 0, &format!("{ALAN}|X|")), "\"for free and they enter play exerted\": {:?}", board(&g, 0));
    assert_eq!((ready_ink(&g, 0), deck(&g, 0)), (2, lanterns_then(None)), "for free");

    let g = start(VISIONS);
    assert!(g.is_settled(), "no play is offered for an action card: {:?}", moves(&g));
    assert_eq!(deck(&g, 0), lanterns_then(Some(VISIONS)),
               "6.1.4/6.2.5: with the reveal declined, \"Otherwise, put it on the bottom of your deck\"");
}

/// Fairy Godmother - Magical Benefactor, STUNNING TRANSFORMATION: "Whenever you put a card under this
/// character, you may banish chosen opposing character. If you do, their player may reveal the top
/// card of their deck. If that card is a character or item card, they may play it for free. Otherwise,
/// they put it on the bottom of their deck." Their player declines the reveal: that "may" covers its
/// own sentence only (6.1.4, 6.2.5), so a character or item on top may still be played for free by that
/// player (declined: the bottom, decision 6), and anything else goes on the bottom.
#[test]
fn fairy_godmother_magical_benefactor_declined_reveal_still_offers_their_player_a_free_play() {
    let db = db();
    let fairy = card(&db, "Fairy Godmother - Magical Benefactor");
    let abuelita = card(&db, ABUELITA);
    let start = |top: &str| {
        let mut g = Game::from_setup(db.clone(), [&deck_of(card(&db, LANTERN)), &deck_with(&db, top)], [&[], &[]], 0);
        g.test_ink(0, 3);
        g.test_ink(1, 2);
        let f = g.test_spawn(0, fairy, false, false).unwrap();
        let t = g.test_spawn(1, abuelita, false, false).unwrap();
        g.apply(Move::Boost(f));
        // "you may banish chosen opposing character": yes, then Abuelita.
        for _ in 0..4 {
            if g.is_settled() || g.to_move() != 0 {
                break;
            }
            let ms = moves(&g);
            let m = if ms == [Move::Choose(1), Move::Decline] {
                Move::Choose(1)
            } else {
                assert!(ms.contains(&Move::Choose(t as u16)), "Abuelita can be chosen: {ms:?}");
                Move::Choose(t as u16)
            };
            g.apply(m);
        }
        assert_eq!(discard(&g, 1), vec![ABUELITA.to_string()], "banished");
        at_reveal(&g, 1);
        g.apply(Move::Decline);
        g
    };

    for top in [ALAN, POT_OF_HONEY] {
        let mut g = start(top);
        let play_it = take_or_decline(&g, 1, &format!("unrevealed {top} on top of their deck"));
        let mut declined = g.clone();
        declined.apply(Move::Decline);
        settle(&mut declined);
        assert_eq!(deck(&declined, 1), lanterns_then(Some(top)),
                   "decision 6: the declined play takes \"Otherwise\", the bottom of their deck");
        g.apply(play_it);
        settle(&mut g);
        assert!(board_has(&g, 1, &format!("{top}|")), "played by their player: {:?}", board(&g, 1));
        assert_eq!((ready_ink(&g, 1), deck(&g, 1)), (2, lanterns_then(None)), "for free");
    }

    let mut g = start(VISIONS);
    assert!(moves(&g).iter().all(|m| *m == Move::Decline) || g.is_settled(), "no play is offered for an action card: {:?}", moves(&g));
    settle(&mut g);
    assert_eq!(deck(&g, 1), lanterns_then(Some(VISIONS)),
               "6.1.4/6.2.5: with the reveal declined, \"Otherwise, they put it on the bottom of their deck\"");
}
