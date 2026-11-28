//! Unit a50_left_play_if_you_do (known issue A50): "you may [A] this character. If you do, [B]"
//! after this character has left play. [A] can't be performed at all, so [B] doesn't follow, whether
//! the character's place in play is empty or another card has taken it. With two copies, each
//! copy's ability is its own (6.1.13.2), so only the copy still in play takes the damage and draws.
//!
//! Cards (their current text, rule 1.1.5, in data/allCards.json):
//! - Lady Tremaine - Scornful Snob, DELICATE SENSIBILITIES: "Once during your turn, whenever you
//!   play a song, you may deal 1 damage to this character. If you do, draw a card."
//! - Red Moon Ritual (an action, a song; Sing Together 7): "Banish chosen character."
//! - Raksha - Fearless Mother: the character the recorded game banished instead.
//!
//! Rules (references/rules-2026-10.txt):
//! - 4.3.3.2, 4.3.4 and 5.4.5: an action's effect resolves as it is played, and the triggered
//!   abilities its play added to the bag resolve after that. So Red Moon Ritual can banish Lady
//!   Tremaine before DELICATE SENSIBILITIES resolves. The ability still resolves: 7.7.4.2 has its
//!   player resolve each of their triggered abilities, and only a player leaving the game ends a
//!   waiting ability (7.7.7).
//! - 6.1.4: "the player whose ability generated the effect can choose whether they want it to
//!   happen as the effect resolves." Only an effect with a cost loses that choice when the cost
//!   can't be paid (6.1.4.1, treated as choosing not to pay), and [A] pays no ink, so it is an
//!   effect, not a cost (6.1.5). The "may" is still offered after she has left play; 6.1.5.1's
//!   Example B separates choosing not to do [A] from being "unable to do part of [A] for any reason".
//! - 7.1.6: "If a card enters any other zone from play, ... that card becomes a new card." 1.13.1.1:
//!   "Damage counters can only be placed on characters or locations in play." So "deal 1 damage to
//!   this character" can't be performed once she has left play.
//! - 6.1.5.1: "[A] is required as a part of the resolving effect. ... If [A] can't be completely
//!   performed, the effect can't continue in sequence." Example B: "If the player chooses not to do
//!   [A] or is unable to do part of [A] for any reason, they don't draw 3 cards as listed in [B]."
//!   Whatever the player chooses, no damage is dealt and no card is drawn.
//!
//! Rust (before the fix): lab_exec.rs `lab_step` gave a `self_op` "no target" (`success` 0) only
//! when a new card held the source's slot. With the slot empty it ran the damage on no card and left
//! `success` at 1, so the "If you do" draw happened. Found by the freeze's fresh corpus
//! (corpus-r3-94fe402/c04810, segment 43, turn 13): choosing Lady Tremaine for Red Moon Ritual
//! reached a position Python can't reach. Python draws nothing: its `self_op` damage finds no card
//! by uid and sets `success` False.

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

fn hand(g: &Game) -> Vec<String> {
    names(&player(g, 0)["hand"])
}

fn deck_len(g: &Game) -> usize {
    names(&player(g, 0)["deck"]).len()
}

fn discard(g: &Game) -> Vec<String> {
    names(&player(g, 0)["discard"])
}

fn legal(g: &Game) -> Vec<Move> {
    g.legal().as_slice().to_vec()
}

/// Apply `m` once it is checked to be legal.
fn step(g: &mut Game, m: Move) {
    let moves = legal(g);
    assert!(moves.contains(&m), "{m:?} isn't legal here: {moves:?}");
    g.apply(m);
}

/// Cast `ritual` (Red Moon Ritual) from player 0's hand for its ink cost.
fn cast_ritual(g: &mut Game, ritual: u16) {
    let me = g.to_move();
    let cast = legal(g)
        .into_iter()
        .find(|m| matches!(m, Move::Play { hand: i, how: How::Cast { exerted: false } } if g.hand_card(me, *i) == ritual))
        .expect("Red Moon Ritual can be cast for 7 ink");
    g.apply(cast);
}

/// Player 0 with Lady Tremaine - Scornful Snob and Raksha - Fearless Mother in play, Red Moon
/// Ritual in hand and 7 ink. Red Moon Ritual is cast for its ink cost (DELICATE SENSIBILITIES
/// triggers on its play) and banishes Lady Tremaine (`banish_tremaine`) or else Raksha. Returns the
/// game at DELICATE SENSIBILITIES' "may", and Lady Tremaine's place in play.
fn ritual_then_delicate_sensibilities(banish_tremaine: bool) -> (Game, u8) {
    let db = db();
    let tremaine = card(&db, "Lady Tremaine - Scornful Snob");
    let ritual = card(&db, "Red Moon Ritual");
    let raksha = card(&db, "Raksha - Fearless Mother");
    let deck = vec![card(&db, "Hen Wen's Visions"); 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[ritual], &[]], 0);
    g.test_ink(0, 7);
    let lt = g.test_spawn(0, tremaine, false, false).unwrap();
    let rk = g.test_spawn(0, raksha, false, false).unwrap();
    cast_ritual(&mut g, ritual);
    let target = if banish_tremaine { lt } else { rk };
    step(&mut g, Move::Choose(target as u16));
    assert_eq!(g.test_in_play(lt), !banish_tremaine);
    assert_eq!(g.test_in_play(rk), banish_tremaine);
    assert_eq!(
        legal(&g),
        vec![Move::Choose(1), Move::Decline],
        "DELICATE SENSIBILITIES resolves from the bag and its \"may\" is offered (6.1.4)"
    );
    (g, lt)
}

/// Red Moon Ritual banishes Lady Tremaine, and her place in play stays empty. Her player may still
/// accept the "may" (6.1.4), but "deal 1 damage to this character" can't be performed: she is a new
/// card in the discard (7.1.6) and damage counters go only on cards in play (1.13.1.1). So "If you
/// do, draw a card" doesn't happen (6.1.5.1), and accepting ends exactly as declining does. Rust
/// drew the card when the player accepted.
#[test]
fn delicate_sensibilities_draws_nothing_once_red_moon_ritual_has_banished_her() {
    let (g, lt) = ritual_then_delicate_sensibilities(true);
    assert!(!g.test_in_play(lt) && g.test_card_at(lt).is_none(), "her place in play is empty");
    assert_eq!(g.to_move(), 0, "her player answers the \"may\" (6.1.4: the player whose ability generated the effect)");
    let (hand_before, deck_before) = (hand(&g), deck_len(&g));

    let mut yes = g.clone();
    yes.apply(Move::Choose(1));
    assert!(yes.is_settled());
    assert_eq!(
        hand(&yes),
        hand_before,
        "DELICATE SENSIBILITIES (Lady Tremaine - Scornful Snob) after Red Moon Ritual banished her: \
         the damage to \"this character\" can't be dealt (7.1.6, 1.13.1.1), so \"If you do, draw a \
         card\" doesn't follow (6.1.5.1)"
    );
    assert_eq!(deck_len(&yes), deck_before, "no card left the deck");
    assert!(discard(&yes).contains(&"Lady Tremaine - Scornful Snob".to_string()));
    assert!(discard(&yes).contains(&"Red Moon Ritual".to_string()));

    let mut no = g.clone();
    no.apply(Move::Decline);
    assert!(no.is_settled());
    assert_eq!(yes.summary(), no.summary(), "accepting and declining end the same way");
}

/// Two Lady Tremaine - Scornful Snob in play: playing Red Moon Ritual triggers both DELICATE
/// SENSIBILITIES, and the song banishes one copy. Each copy's ability is its own and checks its
/// "once" independently (6.1.13.2), and its "this character" is that copy. The banished copy is a
/// new card in the discard (7.1.6), so its ability deals no damage and draws nothing (1.13.1.1,
/// 6.1.5.1); the copy still in play takes 1 damage and its player draws. Her player orders the two
/// abilities (7.7.4.2) and answers both "may"s (6.1.4). Every order and every answer is tried: a
/// card is drawn exactly when the copy in play takes its damage, and only one of the two "may"s can
/// do that. Rust drew 2 cards when both were accepted.
#[test]
fn two_copies_only_the_copy_still_in_play_takes_the_damage_and_draws() {
    let db = db();
    let tremaine = card(&db, "Lady Tremaine - Scornful Snob");
    let ritual = card(&db, "Red Moon Ritual");
    let deck = vec![card(&db, "Hen Wen's Visions"); 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[ritual], &[]], 0);
    g.test_ink(0, 7);
    let gone = g.test_spawn(0, tremaine, false, false).unwrap();
    let kept = g.test_spawn(0, tremaine, false, false).unwrap();
    cast_ritual(&mut g, ritual);
    step(&mut g, Move::Choose(gone as u16));
    assert!(!g.test_in_play(gone) && g.test_in_play(kept), "Red Moon Ritual banished one copy");
    assert_eq!(g.to_move(), 0);
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1)], "both DELICATE SENSIBILITIES wait; her player orders them");
    let (hand_before, deck_before) = (hand(&g).len(), deck_len(&g));

    for first in [Move::Choose(0), Move::Choose(1)] {
        // (cards drawn, damage on the copy in play) for each pair of answers, in the order asked.
        let mut ends = Vec::new();
        for answers in [[true, true], [true, false], [false, true], [false, false]] {
            let mut o = g.clone();
            o.apply(first);
            for yes in answers {
                assert_eq!(o.to_move(), 0, "her player answers each \"may\" (6.1.4)");
                assert_eq!(legal(&o), vec![Move::Choose(1), Move::Decline], "each \"may\" is offered");
                o.apply(if yes { Move::Choose(1) } else { Move::Decline });
            }
            assert!(o.is_settled());
            assert!(!o.test_in_play(gone) && o.test_card_at(gone).is_none(), "the banished copy's place stays empty");
            let drawn = hand(&o).len() - hand_before;
            assert_eq!(deck_before - deck_len(&o), drawn);
            ends.push((answers, drawn, o.test_damage_of(kept) as usize));
        }
        let at = |a: [bool; 2]| ends.iter().find(|e| e.0 == a).map(|e| (e.1, e.2)).unwrap();
        assert_eq!(
            at([true, true]),
            (1, 1),
            "DELICATE SENSIBILITIES (Lady Tremaine - Scornful Snob), both accepted, {first:?} first: only \
             the copy in play takes 1 damage and draws; the banished copy's \"this character\" left play \
             (7.1.6, 1.13.1.1, 6.1.5.1)"
        );
        assert_eq!(at([false, false]), (0, 0), "both declined, {first:?} first");
        let (a, b) = (at([true, false]), at([false, true]));
        assert!(
            (a, b) == ((1, 1), (0, 0)) || (a, b) == ((0, 0), (1, 1)),
            "one accepted, {first:?} first: a card is drawn only with the damage to the copy in play, and \
             exactly one of the two \"may\"s is hers: {a:?} / {b:?}"
        );
    }
}

/// Control (passes before and after the fix): Red Moon Ritual banishes Raksha, so Lady Tremaine is
/// still in play when DELICATE SENSIBILITIES resolves. Accepting deals her 1 damage and draws a
/// card; declining does neither (6.1.4). Guards against a fix that stops "this character" from
/// meaning her while she is in play.
#[test]
fn control_delicate_sensibilities_damages_her_and_draws_while_she_is_in_play() {
    let (g, lt) = ritual_then_delicate_sensibilities(false);
    let (hand_before, deck_before) = (hand(&g), deck_len(&g));

    let mut yes = g.clone();
    yes.apply(Move::Choose(1));
    assert!(yes.is_settled());
    assert_eq!(yes.test_damage_of(lt), 1, "Lady Tremaine takes 1 damage");
    assert_eq!(hand(&yes).len(), hand_before.len() + 1, "and her player draws a card");
    assert_eq!(deck_len(&yes), deck_before - 1);

    let mut no = g.clone();
    no.apply(Move::Decline);
    assert!(no.is_settled());
    assert_eq!(no.test_damage_of(lt), 0);
    assert_eq!(hand(&no), hand_before);
    assert_eq!(deck_len(&no), deck_before);
}

/// Control (passes before and after the fix): after Red Moon Ritual banishes Lady Tremaine, another
/// character is put into the place she left before her ability's instructions run. That character
/// is not "this character": she became a new card when she left play (7.1.6). Accepting deals it no
/// damage and draws no card (6.1.5.1), the same end as with her place empty. Guards against a fix
/// that tells her apart by an empty place only.
#[test]
fn control_delicate_sensibilities_ignores_a_card_put_into_her_place() {
    let (mut g, lt) = ritual_then_delicate_sensibilities(true);
    let minnie = card(&db(), "Minnie Mouse - Curious Adventurer");
    let m = g.test_spawn(0, minnie, false, false).unwrap();
    assert_eq!(m, lt, "the new character takes the place Lady Tremaine left");
    let (hand_before, deck_before) = (hand(&g), deck_len(&g));

    g.apply(Move::Choose(1));
    assert!(g.is_settled());
    assert_eq!(g.test_card_at(m), Some(minnie));
    assert_eq!(g.test_damage_of(m), 0, "the new character isn't \"this character\"");
    assert_eq!(hand(&g), hand_before, "no card is drawn");
    assert_eq!(deck_len(&g), deck_before);
}
