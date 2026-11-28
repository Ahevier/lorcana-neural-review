//! Unit d05_source_sites (D05, the rest of part 1): a triggered ability waiting in the bag acts on
//! its own card, never on a new card that took that card's slot.
//!
//! Rules (references/rules-2026-10.txt):
//! - 7.1.6: "If a card enters any other zone from play, all gained effects, damage, and other
//!   gained characteristics are removed, and that card becomes a new card."
//! - 6.1.6: "another"/"other" "refers to any card that effect or ability doesn't originate from".
//! - 6.1.5.2: "If the effect is '[A] or [B],' ... If [A] can't be chosen, then [B] has to be
//!   chosen, and vice versa."
//! - 7.7.4.2: the active player chooses which of their triggered abilities resolves first, so a
//!   card can leave play, and another card take its slot, while an ability of the first waits.
//!
//! Rust keeps a card in play by its slot and gives a new card of either player the lowest free
//! slot. c7520cb (D05 part 1) made the bag remember the source's `Perm::seq` (`Frame::src_seq`,
//! `live_src`); the sites pinned here read the source slot by occupancy alone. Each test runs its
//! positive control first: the same sequence with the slot left alone.
//!
//! The common sequence: the card's ability and a second ability both wait in the bag
//! (`legal() == [Choose(0), Choose(1)]`); the card leaves play (`test_banish`) and a new card is
//! put into play (`test_spawn`), taking the same slot; then the bag resolves.

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// Resolve pending choices by always taking the first legal move ("may" is accepted; the first
/// option of an "[A] or [B]" is [A]).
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

/// Resolve pending choices by always taking the last legal move (a "may" is declined, the second
/// option of an "[A] or [B]" is taken, a "choose and discard a card or banish" takes the banish
/// while it is offered).
fn settle_last(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let l = g.legal();
        let m = *l.as_slice().last().unwrap();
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

/// How many copies of `name` are in player `p`'s `zone` ("hand", "discard", "deck").
fn count(g: &Game, p: usize, zone: &str, name: &str) -> usize {
    names(&player(g, p)[zone]).iter().filter(|n| n.as_str() == name).count()
}

/// How many cards are in player `p`'s `zone`.
fn zone_len(g: &Game, p: usize, zone: &str) -> usize {
    names(&player(g, p)[zone]).len()
}

/// The number of cards under the card named `name` on player `p`'s board (`summary`'s `underN`).
fn under_of(g: &Game, p: usize, name: &str) -> usize {
    let board = names(&player(g, p)["board"]);
    let entry = board.iter().find(|b| b.starts_with(&format!("{name}|"))).unwrap_or_else(|| panic!("{name} is not on the board: {board:?}"));
    let field = entry.split('|').find(|f| f.starts_with("under")).expect("an under field");
    field["under".len()..].parse().unwrap()
}

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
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

const TWO_WAIT: &[Move] = &[Move::Choose(0), Move::Choose(1)];

/// lab_exec.rs `apply_lab`, `OpKind::BanishSource`. Abu - Wise Sultan, RULER FOR A DAY: "When this
/// character quests, banish him."
///
/// Abu quests with Aurelian Gyrosensor in play (SEEKING KNOWLEDGE: "Whenever one of your
/// characters quests, you may look at the top card of your deck ..."), so both abilities wait for
/// player 0's choice (7.7.4.2). Abu leaves play and a new character (Minnie Mouse - Curious
/// Adventurer, player 1's) is put into his slot first. "Him" is Abu, who left play (7.1.6): Minnie
/// stays in play. Rust banished the card in Abu's slot. With the slot left alone, Abu is banished.
#[test]
fn ruler_for_a_day_does_not_banish_a_card_put_in_abus_slot() {
    let db = db();
    let abu = card(&db, "Abu - Wise Sultan");
    let gyro = card(&db, "Aurelian Gyrosensor");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for fill in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        let a = g.test_spawn(0, abu, false, false).unwrap();
        g.test_spawn(0, gyro, false, false).unwrap();
        assert!(g.legal().as_slice().contains(&Move::Quest(a)));
        g.apply(Move::Quest(a));
        assert_eq!(g.legal().as_slice(), TWO_WAIT, "RULER FOR A DAY and SEEKING KNOWLEDGE wait");
        if fill {
            g.test_banish(a);
            let m = g.test_spawn(1, minnie, false, false).unwrap();
            assert_eq!(m, a, "the new character takes the slot Abu left");
        }
        settle(&mut g);
        assert_eq!(count(&g, 0, "discard", "Abu - Wise Sultan"), 1, "Abu is in the discard (slot filled: {fill})");
        if fill {
            assert_eq!(g.test_card_at(a), Some(minnie), "'him' is Abu, who left play: Minnie is not banished");
            assert_eq!(count(&g, 1, "discard", "Minnie Mouse - Curious Adventurer"), 0);
        } else {
            assert!(!g.test_in_play(a), "RULER FOR A DAY banishes Abu");
        }
    }
}

/// lab_reveal.rs `lab_source_move`. Kevin - Flightless Bird, BACK TO THE NEST: "Whenever this
/// character quests, put this card on the top of your deck."
///
/// Kevin quests with Aurelian Gyrosensor in play; both abilities wait. Kevin leaves play and Minnie
/// Mouse - Curious Adventurer (player 1's) is put into his slot first. "This card" is Kevin (7.1.6),
/// never the new card in his slot: Minnie stays in play and is not put on any deck. Rust put the
/// card in Kevin's slot on top of its owner's deck. With the slot left alone, Kevin goes to the
/// deck.
///
/// Kevin himself stays in the discard: that is both engines' current behaviour for a departed
/// Kevin (Python `zone_source_move` finds no source), not a rules result. Whether "this card" still
/// finds Kevin in the discard is an open question (7.1.6: "that card becomes a new card. Some
/// abilities and effects may still refer to the card in its new zone"); see the unit's report.
#[test]
fn back_to_the_nest_does_not_move_a_card_put_in_kevins_slot() {
    let db = db();
    let kevin = card(&db, "Kevin - Flightless Bird");
    let gyro = card(&db, "Aurelian Gyrosensor");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for fill in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        let k = g.test_spawn(0, kevin, false, false).unwrap();
        g.test_spawn(0, gyro, false, false).unwrap();
        assert!(g.legal().as_slice().contains(&Move::Quest(k)));
        g.apply(Move::Quest(k));
        assert_eq!(g.legal().as_slice(), TWO_WAIT, "BACK TO THE NEST and SEEKING KNOWLEDGE wait");
        if fill {
            g.test_banish(k);
            let m = g.test_spawn(1, minnie, false, false).unwrap();
            assert_eq!(m, k, "the new character takes the slot Kevin left");
        }
        settle(&mut g);
        if fill {
            assert_eq!(g.test_card_at(k), Some(minnie), "'this card' is Kevin: Minnie stays in play");
            assert_eq!(count(&g, 1, "deck", "Minnie Mouse - Curious Adventurer"), 0, "Minnie is not put on a deck");
            assert_eq!(count(&g, 0, "discard", "Kevin - Flightless Bird"), 1, "current behaviour: the departed Kevin stays in the discard");
        } else {
            assert!(!g.test_in_play(k), "Kevin left play");
            assert_eq!(count(&g, 0, "deck", "Kevin - Flightless Bird"), 1, "BACK TO THE NEST puts Kevin in the deck");
        }
    }
}

/// Mamá Imelda - No-Nonsense Ancestor, LET ME THROUGH: "When you play this character, put 3 cards
/// from your discard on the bottom of your deck in any order or banish her." Coconut Basket's
/// CONSIDER THE COCONUT ("Whenever you play a character, you may remove up to 2 damage from chosen
/// character") also triggers, so both wait. With `fill`, Mamá Imelda leaves play and Minnie Mouse -
/// Curious Adventurer (player 1's) is put into her slot first; her discard then holds 1 card (her).
fn let_me_through(fill: bool, last: bool) -> (Game, u8, u16) {
    let db = db();
    let imelda = card(&db, "Mamá Imelda - No-Nonsense Ancestor");
    let coconut = card(&db, "Coconut Basket");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[imelda], &[]], 0);
    g.test_ink(0, 4);
    g.test_spawn(0, coconut, false, false).unwrap();
    play(&mut g, imelda);
    let i = slot_of(&g, imelda);
    assert_eq!(g.legal().as_slice(), TWO_WAIT, "LET ME THROUGH and CONSIDER THE COCONUT wait");
    if fill {
        g.test_banish(i);
        let m = g.test_spawn(1, minnie, false, false).unwrap();
        assert_eq!(m, i, "the new character takes the slot Mamá Imelda left");
    }
    if last {
        settle_last(&mut g);
    } else {
        settle(&mut g);
    }
    (g, i, minnie)
}

/// A guard (it passes on main by design): lab_exec.rs `run_lab`'s gate == 2 banish ("[A] or
/// banish her") now banishes only the ability's own card (`live_src`). On main `begin_lab_from`
/// already leaves [B] out once she is no longer the card in her slot (fd7c823, decision 4), and no
/// Core card can change that between the offer and the choice, so no Core sequence reaches the
/// banish with a new card there. Whichever option is taken, "her" is Mamá Imelda, who left play
/// (7.1.6): Minnie is never banished. With the slot left alone and an empty discard, [A] can't be
/// done at all, so [B] has to be chosen (6.1.5.2) and Mamá Imelda is banished.
#[test]
fn let_me_through_never_banishes_a_card_put_in_her_slot() {
    for last in [false, true] {
        let (g, i, _) = let_me_through(false, last);
        assert!(!g.test_in_play(i), "with 0 cards in the discard, Mamá Imelda is banished");
        assert_eq!(count(&g, 0, "discard", "Mamá Imelda - No-Nonsense Ancestor"), 1);
        let (g, i, minnie) = let_me_through(true, last);
        assert_eq!(g.test_card_at(i), Some(minnie), "'her' is Mamá Imelda, who left play: Minnie stays");
    }
}

/// lab_reveal.rs `lab_discard_or_banish` and `look_moves` DOB_CHOICE. Containment Unit, POWER
/// SUPPLY: "At the start of your turn, choose and discard a card or banish this item."
///
/// Two Containment Units; at the start of player 0's turn both POWER SUPPLYs wait. One unit leaves
/// play and Coconut Basket is put into its slot first. "This item" is the unit that left (7.1.6):
/// Coconut Basket is never banished, and banishing the departed unit can't be chosen, so with a
/// card in hand the discard has to be chosen (6.1.5.2; Python offers `vm_choice_banish` only while
/// `live_source`). Taking the last move offered, Rust's Decline banished Coconut Basket. With the
/// slot left alone, the same choices banish both units.
#[test]
fn power_supply_does_not_banish_an_item_put_in_containment_units_slot() {
    let db = db();
    let unit = card(&db, "Containment Unit");
    let coconut = card(&db, "Coconut Basket");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    for fill in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler], &[]], 1);
        let gone = g.test_spawn(0, unit, false, false).unwrap();
        let kept = g.test_spawn(0, unit, false, false).unwrap();
        assert_eq!(g.to_move(), 1);
        g.apply(Move::EndTurn);
        assert_eq!(g.legal().as_slice(), TWO_WAIT, "both POWER SUPPLYs wait at the start of player 0's turn");
        if fill {
            g.test_banish(gone);
            let it = g.test_spawn(0, coconut, false, false).unwrap();
            assert_eq!(it, gone, "the new item takes the slot the unit left");
        }
        settle_last(&mut g);
        if fill {
            assert_eq!(g.test_card_at(gone), Some(coconut), "'this item' is the unit that left play: Coconut Basket stays");
            assert_eq!(count(&g, 0, "discard", "Hen Wen's Visions"), 1, "the departed unit's POWER SUPPLY discards the card in hand (6.1.5.2)");
        } else {
            assert!(!g.test_in_play(gone), "the banish option banishes the unit");
        }
        assert!(!g.test_in_play(kept), "the banish option banishes the unit still in play");
    }
}

/// lab_exec.rs `lab_source_bound`. The Magic Feather, NOW YOU CAN FLY!: "When you play this item,
/// choose a character of yours. While this item is in play, that character gains Evasive."
///
/// The Magic Feather is played with Charles Muntz - Obsessive Explorer in play (USEFUL GEAR:
/// "Whenever you play an item, look at the top card of your deck ..."), so both wait. The Feather
/// leaves play and Coconut Basket is put into its slot first. "This item" is the Feather, which is
/// not in play (7.1.6): the chosen character doesn't gain Evasive. Rust tied Evasive to the item in
/// the Feather's slot. With the slot left alone, the chosen character gains Evasive.
#[test]
fn now_you_can_fly_is_not_tied_to_an_item_put_in_the_feathers_slot() {
    let db = db();
    let feather = card(&db, "The Magic Feather");
    let muntz = card(&db, "Charles Muntz - Obsessive Explorer");
    let coconut = card(&db, "Coconut Basket");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for fill in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[feather], &[]], 0);
        g.test_ink(0, 2);
        let mu = g.test_spawn(0, muntz, false, false).unwrap();
        let mi = g.test_spawn(0, minnie, false, false).unwrap();
        play(&mut g, feather);
        let f = slot_of(&g, feather);
        assert_eq!(g.legal().as_slice(), TWO_WAIT, "NOW YOU CAN FLY! and USEFUL GEAR wait");
        if fill {
            g.test_banish(f);
            let it = g.test_spawn(0, coconut, false, false).unwrap();
            assert_eq!(it, f, "the new item takes the slot the Feather left");
        }
        settle(&mut g);
        if fill {
            assert_eq!(g.test_card_at(f), Some(coconut));
            assert!(!g.test_evasive(mu) && !g.test_evasive(mi), "the Feather isn't in play: no character gains Evasive");
        } else {
            assert!(g.test_evasive(mu) || g.test_evasive(mi), "while the Feather is in play, the chosen character has Evasive");
        }
    }
}

/// lab_exec.rs `lab_slot_ok` (self_only) via `md_destinations`. Isabela Madrigal - Perfectly in
/// Control, FEEL BETTER: "When you play this character and whenever she quests, you may move all
/// damage from chosen character of yours to this character."
///
/// Isabela quests with Aurelian Gyrosensor in play; both abilities wait. Isabela leaves play and
/// Diablo - Watchful Raven (player 0's, ⛉ 3) is put into her slot first. Accepting and choosing
/// Olaf - Friendly Snowman (2 damage): "this character" is Isabela, who left play (7.1.6), so no
/// damage moves; Diablo takes none. Rust moved Olaf's damage onto Diablo. With the slot left alone,
/// the damage moves to Isabela.
#[test]
fn feel_better_does_not_move_damage_onto_a_card_put_in_isabelas_slot() {
    let db = db();
    let isabela = card(&db, "Isabela Madrigal - Perfectly in Control");
    let gyro = card(&db, "Aurelian Gyrosensor");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let diablo = card(&db, "Diablo - Watchful Raven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for fill in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        let o = g.test_spawn(0, olaf, false, false).unwrap();
        g.test_damage(o, 2);
        g.test_spawn(0, gyro, false, false).unwrap();
        let i = g.test_spawn(0, isabela, false, false).unwrap();
        assert!(o < i, "Olaf is the first character offered");
        assert!(g.legal().as_slice().contains(&Move::Quest(i)));
        g.apply(Move::Quest(i));
        assert_eq!(g.legal().as_slice(), TWO_WAIT, "FEEL BETTER and SEEKING KNOWLEDGE wait");
        if fill {
            g.test_banish(i);
            let d = g.test_spawn(0, diablo, false, false).unwrap();
            assert_eq!(d, i, "the new character takes the slot Isabela left");
        }
        settle(&mut g);
        if fill {
            assert_eq!(g.test_damage_of(i), 0, "'this character' is Isabela, who left play: Diablo takes no damage");
            assert_eq!(g.test_card_at(i), Some(diablo));
            assert_eq!(g.test_damage_of(o), 2, "no damage moves off Olaf");
        } else {
            assert_eq!(g.test_damage_of(o), 0, "FEEL BETTER moves Olaf's damage");
            assert_eq!(g.test_damage_of(i), 2, "to Isabela");
        }
    }
}

/// lab_exec.rs `lab_slot_ok` (`f.other`) via TRIPLE SHOT's group pick. Mulan - Elite Archer,
/// TRIPLE SHOT: "During your turn, whenever this character deals damage to another character in a
/// challenge, deal the same amount of damage to up to 2 other chosen characters."
///
/// Mulan (5 damage) challenges Diablo - Watchful Raven, deals him 2 and is banished; Babyhead -
/// Leader of Sid's Toys' REPLACEMENT PARTS also triggers, so both wait. Minnie Mouse - Curious
/// Adventurer (player 1's) is put into Mulan's slot first. "Other" excludes the card the ability
/// comes from (6.1.6), Mulan, and Minnie is a new card (7.1.6): she can be chosen. Rust left the
/// card in Mulan's slot out of the choice.
#[test]
fn triple_shot_can_choose_a_card_put_in_mulans_slot() {
    let db = db();
    let mulan = card(&db, "Mulan - Elite Archer");
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let diablo = card(&db, "Diablo - Watchful Raven");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let b = g.test_spawn(0, babyhead, false, false).unwrap();
    let o1 = g.test_spawn(1, olaf, false, false).unwrap();
    let o2 = g.test_spawn(1, olaf, false, false).unwrap();
    let foe = g.test_spawn(1, diablo, true, false).unwrap();
    let m = g.test_spawn(0, mulan, false, false).unwrap();
    assert_eq!((b, o1, o2, foe, m), (0, 1, 2, 3, 4));
    g.test_damage(m, 5);
    g.apply(Move::Challenge { attacker: m, defender: foe });
    assert!(!g.test_in_play(m), "Mulan is banished in the challenge");
    assert!(g.test_in_play(foe), "Diablo survives Mulan's 2 damage");
    assert_eq!(g.legal().as_slice(), TWO_WAIT, "TRIPLE SHOT and REPLACEMENT PARTS wait");
    let new = g.test_spawn(1, minnie, false, false).unwrap();
    assert_eq!(new, m, "the new character takes the slot Mulan left");
    // Resolve until TRIPLE SHOT asks for its targets: the bag choice only offers Choose(0) and
    // Choose(1); the target pick offers the second Olaf, Choose(2).
    for _ in 0..16 {
        let l = g.legal();
        if l.as_slice().contains(&Move::Choose(o2 as u16)) {
            assert!(l.as_slice().contains(&Move::Choose(o1 as u16)), "another character is offered");
            assert!(!l.as_slice().contains(&Move::Choose(foe as u16)), "the character Mulan damaged is not offered");
            assert!(
                l.as_slice().contains(&Move::Choose(new as u16)),
                "Minnie is a new card, not Mulan: 'other chosen characters' includes her (6.1.6, 7.1.6); offered {:?}",
                l.as_slice()
            );
            return;
        }
        assert!(!g.is_settled(), "TRIPLE SHOT never asked for its targets");
        let first = l.as_slice()[0];
        g.apply(first);
    }
    panic!("TRIPLE SHOT never asked for its targets");
}

/// lab_exec.rs `apply_lab`'s default slot (an op with no target of its own acts on "this card")
/// and `lab_under` (its host fallback to the source). Graveyard of Christmas Future - Lonely
/// Resting Place, NEW ARRIVAL: "Whenever you move a character here, put the top card of your deck
/// under this location facedown."
///
/// Arthur - Merlin's Assistant moves to the Graveyard; his ARCANE DELIVERIES ("Once during your
/// turn, whenever this character moves to a location, get 1 ink drop") also triggers, so both
/// wait. The Graveyard leaves play and another location (Ring of Stones - Place of Legends) is put
/// into its slot first. "This location" is the Graveyard (7.1.6): no card leaves the deck and none
/// goes under Ring of Stones. Rust put the top card of the deck under the location in the
/// Graveyard's slot. With the slot left alone, the card goes under the Graveyard.
#[test]
fn new_arrival_does_not_put_a_card_under_a_location_put_in_the_graveyards_slot() {
    let db = db();
    let graveyard = card(&db, "Graveyard of Christmas Future - Lonely Resting Place");
    let ring = card(&db, "Ring of Stones - Place of Legends");
    let arthur = card(&db, "Arthur - Merlin's Assistant");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for fill in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, 1);
        let loc = g.test_spawn(0, graveyard, false, false).unwrap();
        let a = g.test_spawn(0, arthur, false, false).unwrap();
        let mv = Move::Relocate { character: a, location: loc };
        assert!(g.legal().as_slice().contains(&mv), "Arthur can move to the Graveyard");
        g.apply(mv);
        assert_eq!(g.legal().as_slice(), TWO_WAIT, "NEW ARRIVAL and ARCANE DELIVERIES wait");
        if fill {
            g.test_banish(loc);
            let r = g.test_spawn(0, ring, false, false).unwrap();
            assert_eq!(r, loc, "the new location takes the slot the Graveyard left");
        }
        let before = g.deck_len(0);
        settle(&mut g);
        let board = names(&player(&g, 0)["board"]).join(" ; ");
        if fill {
            assert_eq!(g.test_card_at(loc), Some(ring));
            assert_eq!(under_of(&g, 0, "Ring of Stones - Place of Legends"), 0, "nothing goes under Ring of Stones ({board})");
            assert_eq!(g.deck_len(0), before, "'this location' left play: no card leaves the deck ({board})");
        } else {
            assert_eq!(under_of(&g, 0, "Graveyard of Christmas Future - Lonely Resting Place"), 1, "NEW ARRIVAL puts a card under the Graveyard ({board})");
            assert_eq!(g.deck_len(0), before - 1, "the top card of the deck ({board})");
        }
    }
}

/// lab_exec.rs `apply_lab`'s default slot and `lab_take_under` (its host fallback to the source).
/// Alice - Well-Read Whisper, MYSTICAL INSIGHT: "Whenever this character quests, put all cards from
/// under her into your hand."
///
/// Alice (2 cards under her, as Boost puts them) quests with Aurelian Gyrosensor in play; both
/// abilities wait. Alice leaves play and Minnie Mouse - Curious Adventurer (player 1's, 2 cards
/// under her) is put into her slot first. "Her" is Alice, who left play (7.1.6): the cards under
/// Minnie stay there and no hand gains a card. Rust put the cards from under the card in Alice's
/// slot into its owner's hand. With the slot left alone, Alice's 2 cards go to player 0's hand.
#[test]
fn mystical_insight_does_not_take_the_cards_under_a_card_put_in_alices_slot() {
    let db = db();
    let alice = card(&db, "Alice - Well-Read Whisper");
    let gyro = card(&db, "Aurelian Gyrosensor");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for fill in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        let a = g.test_spawn(0, alice, false, false).unwrap();
        g.test_put_under(a, 2);
        g.test_spawn(0, gyro, false, false).unwrap();
        assert!(g.legal().as_slice().contains(&Move::Quest(a)));
        g.apply(Move::Quest(a));
        assert_eq!(g.legal().as_slice(), TWO_WAIT, "MYSTICAL INSIGHT and SEEKING KNOWLEDGE wait");
        if fill {
            g.test_banish(a);
            let m = g.test_spawn(1, minnie, false, false).unwrap();
            assert_eq!(m, a, "the new character takes the slot Alice left");
            g.test_put_under(m, 2);
        }
        let hands = (zone_len(&g, 0, "hand"), zone_len(&g, 1, "hand"));
        settle(&mut g);
        if fill {
            assert_eq!(g.test_card_at(a), Some(minnie));
            assert_eq!(under_of(&g, 1, "Minnie Mouse - Curious Adventurer"), 2, "'her' is Alice, who left play: Minnie keeps her cards");
            assert_eq!((zone_len(&g, 0, "hand"), zone_len(&g, 1, "hand")), hands, "no card goes to a hand");
        } else {
            assert_eq!(zone_len(&g, 0, "hand"), hands.0 + 2, "MYSTICAL INSIGHT puts Alice's 2 cards into the hand");
        }
    }
}

/// lab_exec.rs `apply_lab`'s default slot and `lab_take_under` (the "If you do, banish this
/// location" of the same helper). Graveyard of Christmas Future - Lonely Resting Place, ANOTHER
/// CHANCE: "At the start of your turn, you may put all cards from under this location into your
/// hand. If you do, banish this location."
///
/// The closest constructed case (no Core card puts a location into play at the start of a turn):
/// two Graveyards, 1 card under each; at the start of player 0's turn both ANOTHER CHANCEs wait.
/// The first Graveyard leaves play and Ring of Stones - Place of Legends, 2 cards under it, is put
/// into its slot. "This location" is that Graveyard (7.1.6): Ring of Stones keeps its cards and
/// stays in play. Rust put Ring of Stones' cards into the hand and banished it. The other
/// Graveyard's ANOTHER CHANCE still works (its card goes to the hand and it is banished), and with
/// the slot left alone both Graveyards do.
#[test]
fn another_chance_does_not_take_from_or_banish_a_location_put_in_the_graveyards_slot() {
    let db = db();
    let graveyard = card(&db, "Graveyard of Christmas Future - Lonely Resting Place");
    let ring = card(&db, "Ring of Stones - Place of Legends");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for fill in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 1);
        let gone = g.test_spawn(0, graveyard, false, false).unwrap();
        let kept = g.test_spawn(0, graveyard, false, false).unwrap();
        g.test_put_under(gone, 1);
        g.test_put_under(kept, 1);
        assert_eq!(g.to_move(), 1);
        g.apply(Move::EndTurn);
        assert_eq!(g.legal().as_slice(), TWO_WAIT, "both ANOTHER CHANCEs wait at the start of player 0's turn");
        if fill {
            g.test_banish(gone);
            let r = g.test_spawn(0, ring, false, false).unwrap();
            assert_eq!(r, gone, "the new location takes the slot the Graveyard left");
            g.test_put_under(r, 2);
        }
        settle(&mut g);
        assert!(!g.test_in_play(kept), "the Graveyard still in play: its card goes to the hand and it is banished");
        if fill {
            assert_eq!(g.test_card_at(gone), Some(ring), "'this location' is the Graveyard that left play: Ring of Stones stays");
            assert_eq!(under_of(&g, 0, "Ring of Stones - Place of Legends"), 2, "Ring of Stones keeps the cards under it");
        } else {
            assert!(!g.test_in_play(gone), "ANOTHER CHANCE banishes the Graveyard");
        }
    }
}

/// game.rs `with_slot` (F_SELF) and `slot_ok` (F_SELF): the legacy program path's "this
/// character". No Core card runs a triggered ability on that path (every Core card's effects are
/// lab programs; the path runs only Support), so the cards are synthetic (`CardDb::from_specs`),
/// the closest constructed case: "Self Striker", whose two quest abilities are "deal 1 damage to
/// this character" as a pick (`DealChosen`, `with_slot`) and as every match (`DealEach`,
/// `slot_ok`).
///
/// One Self Striker quests: both abilities wait (7.7.4.2). It leaves play and a second Self Striker
/// is put into its slot first. "This character" is the card that quested, which left play (7.1.6):
/// the new Self Striker takes no damage. Rust dealt 2 damage to the card in the slot. With the slot
/// left alone, the questing Self Striker takes 2.
#[test]
fn a_legacy_this_character_effect_skips_a_card_put_in_its_slot() {
    let this = Filt { flags: F_SELF, side: SIDE_YOURS, ..Filt::chars() };
    let mut striker = CardSpec::character("Self Striker", 1, 1, 5, 1);
    striker.abilities.push(AbilitySpec::new(Trigger::OnQuest, Cost::None, vec![Instr::DealChosen(1, this)]));
    striker.abilities.push(AbilitySpec::new(Trigger::OnQuest, Cost::None, vec![Instr::DealEach(1, this)]));
    let filler = CardSpec::character("Filler", 1, 1, 1, 1);
    let db = CardDb::from_specs(vec![striker, filler]);
    assert_eq!(db.cards[0].lab_ix, u16::MAX, "Self Striker runs on the legacy program path");
    let deck = vec![1u16; 40];
    for fill in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        let s = g.test_spawn(0, 0, false, false).unwrap();
        assert!(g.legal().as_slice().contains(&Move::Quest(s)));
        g.apply(Move::Quest(s));
        assert_eq!(g.legal().as_slice(), TWO_WAIT, "both quest abilities wait");
        if fill {
            g.test_banish(s);
            let n = g.test_spawn(0, 0, false, false).unwrap();
            assert_eq!(n, s, "the new Self Striker takes the slot the first one left");
        }
        settle(&mut g);
        if fill {
            assert_eq!(g.test_card_at(s), Some(0));
            assert_eq!(g.test_damage_of(s), 0, "'this character' left play: the new Self Striker takes no damage");
        } else {
            assert_eq!(g.test_damage_of(s), 2, "each ability deals 1 damage to the Self Striker that quested");
        }
    }
}
