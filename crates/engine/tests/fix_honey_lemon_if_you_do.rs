//! Unit honey_lemon_if_you_do (known issue A16): in a sequential effect, "[A]. If you do, [B]" or
//! "[A] to [B]", every part of [B] depends on [A]. Rules references are to
//! references/rules-2026-10.txt. Rule 6.1.5: sequential effects are "normally written as '[A] to
//! [B],' '[A] or [B],' or '[A]. If you do, [B].' Note that both [A] and [B] can have multiple
//! parts." Rule 6.1.5.1: "[A] is required as a part of the resolving effect. ... If [A] can't be
//! completely performed, the effect can't continue in sequence." Its Example B ("you may shuffle
//! this card into your deck to draw 3 cards") reads "[A] to [B]" the same way as "If you do". The
//! card text governs (1.2.1) and its current wording is official (1.1.5).
//!
//! One root cause, two abilities: the catalog compiler (rules_catalog.py `_compile_native`) split the
//! body at an "and" inside [B] and joined the pieces, so the part after the "and" sat after the
//! `requires_previous` block:
//! - Honey Lemon - Testing the Limits, ADVANCED CHEMISTRY: "When you play this character and
//!   whenever she quests, you may banish chosen item of yours. If you do, draw a card and get 1 ink
//!   drop." [B] is "draw a card and get 1 ink drop"; the program was `[banish own item,
//!   effect_block{draw, requires_previous}, gain_drops]`.
//! - Syndrome's Remote, LEARN FROM THEIR LOSSES: "Whenever a Robot character is banished, you may
//!   banish this item to discard your hand and draw 2 cards." [B] is "discard your hand and draw 2
//!   cards"; the program was `[banish this item, effect_block{discard_own_hand, requires_previous},
//!   draw 2]`.
//!
//! No Rust source changes: the VM skips an op flagged `requires_previous` (`F_REQ_PREV`, defined in
//! lab.rs; `run_lab` in lab_exec.rs tests it as `1 << 5`) when the previous step didn't happen, for a
//! whole `effect_block` too. The fix is in the compiled programs, exported to
//! data/executable.min.json. No Core game reaches either difference today (with no item of hers, or
//! once the Remote has left play, the "may" isn't offered, `lab_first_pick_empty`; with the item
//! there the banish happens), so the behaviour tests are pins that pass before and after.

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// Play the card from the active player's hand (cast, paid, ready).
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

/// Every position reachable from `g` until it settles, trying every legal choice (as the lockstep
/// outcome-set check does).
fn every_outcome(g: &Game) -> Vec<Game> {
    fn walk(g: Game, depth: usize, out: &mut Vec<Game>) {
        if g.is_settled() || depth == 0 {
            out.push(g);
            return;
        }
        for &m in g.legal().as_slice() {
            let mut h = g.clone();
            h.apply(m);
            walk(h, depth - 1, out);
        }
    }
    let mut out = Vec::new();
    walk(g.clone(), 24, &mut out);
    out
}

/// ADVANCED CHEMISTRY's program: [A] is the banish; [B], the draw and the ink drop, is one
/// `requires_previous` block, and nothing follows it (6.1.5, 6.1.5.1). The ink drop used to follow
/// the block, outside "If you do".
#[test]
fn advanced_chemistry_gets_the_ink_drop_only_if_the_item_was_banished() {
    let programs: Value = serde_json::from_str(include_str!("../../../data/executable.min.json")).unwrap();
    let honey = programs["cards"]
        .as_array()
        .unwrap()
        .iter()
        .find(|c| c["label"] == "Honey Lemon - Testing the Limits")
        .expect("Honey Lemon - Testing the Limits is in the catalog");
    let effects = honey["effects"].as_array().unwrap();
    assert_eq!(effects.len(), 1, "one ability, ADVANCED CHEMISTRY");
    let effect = &effects[0];
    assert_eq!(effect["optional"], true, "\"you may\" (6.1.4)");
    let ops = effect["operations"].as_array().unwrap();
    let kinds: Vec<&str> = ops.iter().map(|o| o["op"].as_str().unwrap()).collect();
    assert_eq!(kinds, ["banish", "effect_block"], "[A], then [B] as one block with nothing after it: {ops:?}");
    assert_eq!(ops[0]["selector"]["type"], "Item", "[A]: banish chosen item");
    assert_eq!(ops[0]["selector"]["side"], "own", "[A]: an item of yours");
    let block = &ops[1];
    assert_eq!(block["requires_previous"], true, "[B] waits on [A] (6.1.5.1)");
    let inner: Vec<(&str, i64)> = block["operations"]
        .as_array()
        .unwrap()
        .iter()
        .map(|o| (o["op"].as_str().unwrap(), o["amount"].as_i64().unwrap()))
        .collect();
    assert_eq!(inner, [("draw", 1), ("gain_drops", 1)], "both parts of [B], \"draw a card and get 1 ink drop\" (6.1.5)");
}

/// The card's effect whose program the test reads, from data/executable.min.json (`index` in the
/// card's printed order).
fn exported_effect(label: &str, index: usize) -> Value {
    let programs: Value = serde_json::from_str(include_str!("../../../data/executable.min.json")).unwrap();
    let card = programs["cards"]
        .as_array()
        .unwrap()
        .iter()
        .find(|c| c["label"] == label)
        .unwrap_or_else(|| panic!("{label} is in the catalog"))
        .clone();
    card["effects"][index].clone()
}

/// LEARN FROM THEIR LOSSES's program: [A] is the banish of this item; [B], "discard your hand and
/// draw 2 cards", is one `requires_previous` block holding both parts in that order, and nothing
/// follows it (6.1.5; 6.1.5.1, Example B: "[A] to [B]"). The draw used to follow the block, outside
/// [B].
#[test]
fn learn_from_their_losses_draws_only_if_the_remote_was_banished() {
    let effect = exported_effect("Syndrome's Remote", 1);
    assert_eq!(effect["trigger"], "event", "LEARN FROM THEIR LOSSES, after ZERO-POINT ENERGY");
    assert_eq!(effect["listen"]["events"], serde_json::json!(["banished"]));
    assert_eq!(effect["listen"]["filter"]["classification"], "Robot", "whenever a Robot character is banished");
    assert_eq!(effect["optional"], true, "\"you may\" (6.1.4)");
    let ops = effect["operations"].as_array().unwrap();
    let kinds: Vec<&str> = ops.iter().map(|o| o["op"].as_str().unwrap()).collect();
    assert_eq!(kinds, ["banish", "effect_block"], "[A], then [B] as one block with nothing after it: {ops:?}");
    assert_eq!(
        ops[0]["selector"],
        serde_json::json!({"type": "Item", "side": "own", "self": true}),
        "[A]: banish this item"
    );
    let block = &ops[1];
    assert_eq!(block["requires_previous"], true, "[B] waits on [A] (6.1.5.1)");
    let inner: Vec<(&str, Option<i64>)> = block["operations"]
        .as_array()
        .unwrap()
        .iter()
        .map(|o| (o["op"].as_str().unwrap(), o["amount"].as_i64()))
        .collect();
    assert_eq!(
        inner,
        [("discard_own_hand", None), ("draw", Some(2))],
        "both parts of [B], \"discard your hand and draw 2 cards\", in order (6.1.5)"
    );
}

/// LEARN FROM THEIR LOSSES's behaviour (a pin: the same before and after, since with the Remote in
/// play the banish always happens). Two Omnidroid - V.8 (Robots, 2 ¤ 2 ⛉) banish each other in a
/// challenge, so the ability triggers twice. Accepting banishes the Remote, discards the hand and
/// then draws 2 cards; the other trigger then can't banish the Remote, which has left play, so its
/// [B] doesn't happen (6.1.5.1); declining both does none of it.
#[test]
fn learn_from_their_losses_accepted_or_declined() {
    let db = db();
    let remote = card(&db, "Syndrome's Remote");
    let robot = card(&db, "Omnidroid - V.8");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler], &[]], 0);
    let mine = g.test_spawn(0, remote, false, false).unwrap();
    let attacker = g.test_spawn(0, robot, false, false).unwrap();
    let defender = g.test_spawn(1, robot, true, false).unwrap();
    let deck_before = g.deck_len(0);
    g.apply(Move::Challenge { attacker, defender });
    let mut seen: Vec<(bool, u8, u8, u8)> = every_outcome(&g)
        .iter()
        .map(|o| (o.test_in_play(mine), o.hand_len(0), deck_before - o.deck_len(0), o.test_discard_len(0)))
        .collect();
    seen.sort();
    seen.dedup();
    // Accepted: the Remote and the one card in hand join the Robot in the discard, then 2 cards are
    // drawn. Declined: only the Robot is in the discard.
    assert_eq!(seen, [(false, 2, 2, 3), (true, 1, 0, 1)], "(Remote in play, hand, drawn, discard) accepted and declined");
}

/// The behaviour, played and quested (a pin: the same before and after, since with an item of hers
/// chosen the banish always happens): accepting banishes her item, draws one card and gets one ink
/// drop; declining does none of the three. No outcome gets a drop or a card without the banish.
#[test]
fn advanced_chemistry_accepted_or_declined() {
    let db = db();
    let honey = card(&db, "Honey Lemon - Testing the Limits");
    let item = card(&db, "Potato");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    // When you play this character.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[honey], &[]], 0);
    g.test_ink(0, 9);
    let mine = g.test_spawn(0, item, false, false).unwrap();
    let deck_before = g.deck_len(0);
    play(&mut g, honey);
    let mut seen: Vec<(bool, u8, u8, u8)> = every_outcome(&g)
        .iter()
        .map(|o| (o.test_in_play(mine), o.hand_len(0), deck_before - o.deck_len(0), o.ink_drops(0)))
        .collect();
    seen.sort();
    seen.dedup();
    assert_eq!(seen, [(false, 1, 1, 1), (true, 0, 0, 0)], "played: (item in play, hand, drawn, drops) accepted and declined");

    // Whenever she quests.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let h = g.test_spawn(0, honey, false, false).unwrap();
    let mine = g.test_spawn(0, item, false, false).unwrap();
    let deck_before = g.deck_len(0);
    g.apply(Move::Quest(h));
    let mut seen: Vec<(bool, u8, u8, u8)> = every_outcome(&g)
        .iter()
        .map(|o| (o.test_in_play(mine), o.hand_len(0), deck_before - o.deck_len(0), o.ink_drops(0)))
        .collect();
    seen.sort();
    seen.dedup();
    assert_eq!(seen, [(false, 1, 1, 1), (true, 0, 0, 0)], "quested: (item in play, hand, drawn, drops) accepted and declined");
}
