//! D04 (b), and (c) in Rust: "that card" / "this card" in the discard is that one card. Once it has
//! left the discard, the part of the effect looking for it there does nothing, whatever other copy
//! of it is there, and a card that left the discard and came back is not it.
//!
//! Rules (references/rules-2026-10.txt):
//! - 6.1.11: "Some abilities and effects use “that” in their text to refer to something specific
//!   mentioned earlier in the text."
//! - 6.1.11.1: "If the card referenced by “that” has changed zones, the part of the effect checking
//!   that zone for “that” card fails and resolves with no effect, even if there are other cards
//!   whose full name matches the full name of “that” card." Its example: the second Ursula's
//!   "that song" is the card sung "when the triggered abilities were added to the bag, not any
//!   other song card with the same name".
//! - 7.1.6: "If a card enters any other zone from play, ... that card becomes a new card. Some
//!   abilities and effects may still refer to the card in its new zone."
//!
//! Rust took "that card" from the discard by card id (`take_from_discard`: the copy put there last;
//! `zt_pool`: the last copy of the id; `pr_under_left`: the pile matched by id), so another copy
//! stood in once the exact card had left.

use lorcana_engine::*;
use serde_json::Value;
use std::collections::BTreeSet;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// Resolve pending choices by taking the first move that isn't "no" ("may" is accepted).
fn settle_yes(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| !matches!(m, Move::Decline)).unwrap_or(moves[0]);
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

/// How many copies of `name` are in player `p`'s `zone` ("hand", "discard", "inkwell", "deck").
fn count(g: &Game, p: usize, zone: &str, name: &str) -> usize {
    names(&player(g, p)[zone]).iter().filter(|n| n.as_str() == name).count()
}

/// How many of player `p`'s characters in play are `name`.
fn on_board(g: &Game, p: usize, name: &str) -> usize {
    names(&player(g, p)["board"]).iter().filter(|b| b.starts_with(name)).count()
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

fn chooses(g: &Game) -> usize {
    g.legal().as_slice().iter().filter(|m| matches!(m, Move::Choose(_))).count()
}

/// Nibs - Lost Boy, LOOK WHO'S BACK: "When this character is banished in a challenge, return this
/// card to your hand." Belle - Snowfield Strategist, WINTER STOCKPILE: "Whenever one of your
/// characters is banished, you may put that card from your discard into your inkwell facedown and
/// exerted."
///
/// An older Nibs is already in the discard when Nibs is banished in a challenge; both abilities wait
/// in the bag and player 0 orders them (7.7.4.2). Whichever resolves first moves the banished Nibs;
/// the second finds its card gone from the discard and does nothing (6.1.11.1), so the older Nibs
/// stays. Rust's second ability took the older Nibs (one Nibs in hand, one in the inkwell).
#[test]
fn look_whos_back_and_winter_stockpile_move_only_the_banished_nibs() {
    let db = db();
    let nibs = card(&db, "Nibs - Lost Boy");
    let belle = card(&db, "Belle - Snowfield Strategist");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_discard(0, nibs);
    g.test_spawn(0, belle, false, false).unwrap();
    let n = g.test_spawn(0, nibs, false, false).unwrap();
    let m = g.test_spawn(1, mickey, true, false).unwrap();
    g.apply(Move::Challenge { attacker: n, defender: m });
    assert!(!g.test_in_play(n), "Nibs is banished in the challenge");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "LOOK WHO'S BACK and WINTER STOCKPILE wait");
    let mut orders = BTreeSet::new();
    for first in 0..2u16 {
        let mut h = g.clone();
        h.apply(Move::Choose(first));
        settle_yes(&mut h);
        let (hand, ink) = (count(&h, 0, "hand", "Nibs - Lost Boy"), count(&h, 0, "inkwell", "Nibs - Lost Boy"));
        assert_eq!(count(&h, 0, "discard", "Nibs - Lost Boy"), 1, "the older Nibs stays in the discard (bag choice {first}; 6.1.11.1)");
        assert_eq!(hand + ink, 1, "only the banished Nibs moves (bag choice {first}): {hand} in hand, {ink} in the inkwell");
        orders.insert(if hand == 1 { "LOOK WHO'S BACK first" } else { "WINTER STOCKPILE first" });
    }
    assert_eq!(orders.len(), 2, "both bag orders were played: {orders:?}");
}

/// Merlin - Envisioning the Future, AGE OF INCONVENIENCE: "When this character is banished, put this
/// card from your discard on the bottom of your deck." Belle - Snowfield Strategist, WINTER
/// STOCKPILE (above) also triggers.
///
/// An older Merlin is already in the discard when Merlin is banished. Resolved first, AGE OF
/// INCONVENIENCE moves only his own card. Resolved after WINTER STOCKPILE put his card into the
/// inkwell, it finds this card gone from the discard and moves nothing (6.1.11.1; 7.1.6: the card
/// in the discard is the one that left play). Either way the older Merlin stays. Rust's second
/// ability took the older Merlin.
#[test]
fn age_of_inconvenience_moves_only_merlins_own_card() {
    let db = db();
    let merlin = card(&db, "Merlin - Envisioning the Future");
    let belle = card(&db, "Belle - Snowfield Strategist");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_discard(0, merlin);
    g.test_spawn(0, belle, false, false).unwrap();
    let me = g.test_spawn(0, merlin, false, false).unwrap();
    g.test_damage(me, 3);
    let m = g.test_spawn(1, mickey, true, false).unwrap();
    g.apply(Move::Challenge { attacker: me, defender: m });
    assert!(!g.test_in_play(me), "Merlin is banished in the challenge");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "AGE OF INCONVENIENCE and WINTER STOCKPILE wait");
    let name = "Merlin - Envisioning the Future";
    let mut orders = BTreeSet::new();
    for first in 0..2u16 {
        let mut h = g.clone();
        let deck_before = h.deck_len(0);
        h.apply(Move::Choose(first));
        // WINTER STOCKPILE chosen first asks "you may" (yes or no) before anything moves. AGE OF
        // INCONVENIENCE isn't optional: chosen first, it has either already put a card on the bottom
        // or asks which discard card it puts there (no "no").
        let age_first = h.deck_len(0) == deck_before + 1 || !h.legal().as_slice().contains(&Move::Decline);
        settle_yes(&mut h);
        let order = if age_first { "AGE OF INCONVENIENCE first" } else { "WINTER STOCKPILE first" };
        let bottom = names(&player(&h, 0)["deck"]).last().cloned().unwrap_or_default();
        assert_eq!(count(&h, 0, "discard", name), 1, "the older Merlin stays in the discard ({order}; 6.1.11.1)");
        if age_first {
            assert_eq!(bottom, name, "AGE OF INCONVENIENCE put his own card on the bottom");
            assert_eq!(count(&h, 0, "inkwell", name), 0, "WINTER STOCKPILE then finds that card gone");
        } else {
            assert_eq!(count(&h, 0, "inkwell", name), 1, "WINTER STOCKPILE put that card into the inkwell");
            assert_eq!(count(&h, 0, "deck", name), 0, "AGE OF INCONVENIENCE then finds this card gone and moves nothing");
        }
        orders.insert(order);
    }
    assert_eq!(orders.len(), 2, "both bag orders were played: {orders:?}");
}

/// Sulley & Boo - Scare Buddies, THE POWER OF FRIENDSHIP: "When this character is banished, if any
/// of the cards that were under them are character cards, you may play those characters from your
/// discard for free."
///
/// Under them: Sulley - Strategic Scarer and Boo - Human Child; another Boo - Human Child is already
/// in the discard. "Those characters" are the two cards that were under them (6.1.11): two cards
/// are offered, never the other Boo. Rust offered three (the pile matched to the discard by card).
#[test]
fn the_power_of_friendship_offers_only_the_cards_that_were_under_them() {
    let db = db();
    let sb = card(&db, "Sulley & Boo - Scare Buddies");
    let sulley = card(&db, "Sulley - Strategic Scarer");
    let boo = card(&db, "Boo - Human Child");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let filler = card(&db, "Hen Wen's Visions");
    let mut deck0 = vec![sulley, boo];
    deck0.extend(deck_of(filler));
    let mut g = Game::from_setup(db.clone(), [&deck0, &deck_of(filler)], [&[], &[]], 0);
    g.test_discard(0, boo);
    let s = g.test_spawn(0, sb, false, false).unwrap();
    g.test_put_under(s, 2);
    g.test_damage(s, 4);
    let m = g.test_spawn(1, mickey, true, false).unwrap();
    g.apply(Move::Challenge { attacker: s, defender: m });
    assert!(!g.test_in_play(s), "Sulley & Boo are banished in the challenge");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(1), Move::Decline], "you may");
    g.apply(Move::Choose(1));
    assert_eq!(chooses(&g), 2, "only the 2 cards that were under them are offered, not the other Boo (6.1.11)");
    settle_yes(&mut g);
    assert_eq!(on_board(&g, 0, "Sulley - Strategic Scarer"), 1);
    assert_eq!(on_board(&g, 0, "Boo - Human Child"), 1);
    assert_eq!(count(&g, 0, "discard", "Boo - Human Child"), 1, "the other Boo stays");
}

/// THE POWER OF FRIENDSHIP (above), with the Boo that was under them gone from the discard before
/// it resolves. Be Prepared ("Banish all characters.") banishes Sulley & Boo - Scare Buddies and
/// Duke Weaselton - Surly Crook (APPREHENDED: "When this character is banished, you may play a
/// character with cost 2 or less for free."). APPREHENDED resolves first (7.7.4.2) and plays Anna -
/// Little Sister (UNEXPECTED DISCOVERY: "When you play this character, you may put a card from
/// chosen player's discard on the bottom of their deck."), whose ability is chosen next (7.7.5) and
/// puts the Boo that was under them on the bottom of the deck. THE POWER OF FRIENDSHIP then offers only Sulley: the older Boo - Human
/// Child in the discard is not one of "those characters" (6.1.11.1, "even if there are other cards
/// whose full name matches"). Rust offered and played the older Boo.
#[test]
fn the_power_of_friendship_does_not_play_another_copy_of_a_card_that_left_the_discard() {
    let db = db();
    let sb = card(&db, "Sulley & Boo - Scare Buddies");
    let sulley = card(&db, "Sulley - Strategic Scarer");
    let boo = card(&db, "Boo - Human Child");
    let duke = card(&db, "Duke Weaselton - Surly Crook");
    let anna = card(&db, "Anna - Little Sister");
    let prepared = card(&db, "Be Prepared");
    let filler = card(&db, "Hen Wen's Visions");
    let mut deck0 = vec![sulley, boo];
    deck0.extend(deck_of(filler));
    let mut g = Game::from_setup(db.clone(), [&deck0, &deck_of(filler)], [&[prepared, anna], &[]], 0);
    g.test_ink(0, 7);
    g.test_discard(0, boo);
    let s = g.test_spawn(0, sb, false, false).unwrap();
    g.test_put_under(s, 2);
    g.test_spawn(0, duke, false, false).unwrap();
    play(&mut g, prepared);
    assert_eq!(on_board(&g, 0, "Sulley & Boo"), 0, "Be Prepared banished Sulley & Boo");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "THE POWER OF FRIENDSHIP and APPREHENDED wait");
    // APPREHENDED first: the bag choice after which accepting and taking the first option plays Anna.
    let apprehended = (0..2u16)
        .find(|&i| {
            let mut h = g.clone();
            h.apply(Move::Choose(i));
            h.apply(Move::Choose(1));
            h.apply(Move::Choose(0));
            on_board(&h, 0, "Anna - Little Sister") == 1
        })
        .expect("one bag choice is APPREHENDED");
    g.apply(Move::Choose(apprehended));
    g.apply(Move::Choose(1));
    g.apply(Move::Choose(0));
    assert_eq!(on_board(&g, 0, "Anna - Little Sister"), 1, "APPREHENDED played Anna");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "THE POWER OF FRIENDSHIP and UNEXPECTED DISCOVERY wait");
    // UNEXPECTED DISCOVERY next: the bag choice after which "yes", then player 0, asks for a card of
    // the discard (no card is played).
    let discovery = (0..2u16)
        .find(|&i| {
            let mut h = g.clone();
            h.apply(Move::Choose(i));
            h.apply(Move::Choose(1));
            h.apply(Move::Choose(0));
            on_board(&h, 0, "Sulley - Strategic Scarer") + on_board(&h, 0, "Boo - Human Child") == 0
        })
        .expect("one bag choice is UNEXPECTED DISCOVERY");
    g.apply(Move::Choose(discovery));
    g.apply(Move::Choose(1));
    g.apply(Move::Choose(0));
    // The Boo that was under them is the later Boo in the discard (the older one was there first).
    let under_boo = (0..g.test_discard_len(0)).rev().find(|&i| g.zone_card(0, 1, i) == Some(boo)).expect("a Boo in the discard");
    assert!(g.legal().as_slice().contains(&Move::Choose(under_boo as u16)), "UNEXPECTED DISCOVERY offers that Boo");
    g.apply(Move::Choose(under_boo as u16));
    assert_eq!(names(&player(&g, 0)["deck"]).last().map(String::as_str), Some("Boo - Human Child"), "that Boo is on the bottom of the deck");
    assert_eq!(count(&g, 0, "discard", "Boo - Human Child"), 1, "the older Boo is still in the discard");
    // THE POWER OF FRIENDSHIP: "you may", then the choice of what to play.
    assert_eq!(g.legal().as_slice(), &[Move::Choose(1), Move::Decline], "you may");
    g.apply(Move::Choose(1));
    assert_eq!(chooses(&g), 1, "only Sulley, the one card that was under them still in the discard, is offered (6.1.11.1)");
    settle_yes(&mut g);
    assert_eq!(on_board(&g, 0, "Sulley - Strategic Scarer"), 1, "Sulley is played");
    assert_eq!(on_board(&g, 0, "Boo - Human Child"), 0, "the older Boo is not one of those characters");
    assert_eq!(count(&g, 0, "discard", "Boo - Human Child"), 1, "the older Boo stays in the discard");
}

/// The Horned King - Wicked Ruler, ARISE!: "Whenever one of your other characters is banished in a
/// challenge, you may return that card to your hand, then choose and discard a card."
///
/// Two Horned Kings; Mickey Mouse - True Friend is banished in a challenge, so both ARISE! wait. The
/// first returns that card to the hand and its player chooses and discards that same card: it has
/// left the discard and come back. The second ARISE!'s "that card" has changed zones, so returning
/// it fails (6.1.11.1), though a card of that name is in the discard: Mickey ends in the discard,
/// not in the hand. (Whether the rest, "then choose and discard a card", still happens is not
/// asserted.) Rust's second ARISE! returned Mickey again.
#[test]
fn arise_does_not_return_a_card_that_left_the_discard_and_came_back() {
    let db = db();
    let king = card(&db, "The Horned King - Wicked Ruler");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler], &[]], 0);
    g.test_spawn(0, king, false, false).unwrap();
    g.test_spawn(0, king, false, false).unwrap();
    let c = g.test_spawn(0, mickey, false, false).unwrap();
    let foe = g.test_spawn(1, mickey, true, false).unwrap();
    g.apply(Move::Challenge { attacker: c, defender: foe });
    assert!(!g.test_in_play(c), "Mickey is banished in the challenge");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "both ARISE! wait");
    let in_hand = |g: &Game| (0..g.hand_len(0)).find(|&i| g.hand_card(0, i) == mickey);
    // The first ARISE!: return that card, then discard that same card.
    let mut came_back = false;
    for _ in 0..64 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let only_chooses = moves.iter().all(|m| matches!(m, Move::Choose(_)));
        let m = match in_hand(&g) {
            Some(i) if only_chooses && !came_back && moves.contains(&Move::Choose(i as u16)) => {
                came_back = true;
                Move::Choose(i as u16)
            }
            // Afterwards, a discard choice keeps Mickey if it can (so a second return shows).
            Some(i) if only_chooses && came_back && g.hand_len(0) > 1 => {
                moves.iter().copied().find(|m| *m != Move::Choose(i as u16)).unwrap_or(moves[0])
            }
            _ => moves.iter().copied().find(|m| !matches!(m, Move::Decline)).unwrap_or(moves[0]),
        };
        g.apply(m);
    }
    assert!(g.is_settled(), "did not settle");
    assert!(came_back, "the first ARISE! returned Mickey and Mickey was discarded again");
    assert_eq!(count(&g, 0, "hand", "Mickey Mouse - True Friend"), 0, "the second ARISE! returns nothing (6.1.11.1)");
    assert_eq!(count(&g, 0, "discard", "Mickey Mouse - True Friend"), 1, "Mickey stays in the discard");
}

/// The board entry of player `p`'s character `name` (the summary's "name|R|dry|dmg0|at:-|underN|…").
fn board_entry(g: &Game, p: usize, name: &str) -> String {
    names(&player(g, p)["board"]).into_iter().find(|b| b.starts_with(name)).unwrap_or_default()
}

/// Mickey Mouse - Bob Cratchit, A GIVING HEART: "When this character is banished in a challenge,
/// you may put all cards that were under him under another chosen character or location of yours
/// facedown."
///
/// Under him: Boo - Human Child and Sulley - Strategic Scarer; another Boo - Human Child is already
/// in player 1's discard. Duke Weaselton - Surly Crook challenges him and both are banished. The
/// active player's abilities resolve first (7.7.4.2, 7.7.5): APPREHENDED ("When this character is
/// banished, you may play a character with cost 2 or less for free") plays Anna - Little Sister,
/// whose UNEXPECTED DISCOVERY ("you may put a card from chosen player's discard on the bottom of
/// their deck") puts the Boo that was under him on the bottom of player 1's deck. A GIVING HEART
/// then moves only Sulley: the older Boo is not one of "the cards that were under him" (6.1.11.1,
/// "even if there are other cards whose full name matches"). Rust matched the pile to the discard
/// by card and moved the older Boo too.
#[test]
fn a_giving_heart_moves_only_the_cards_that_were_under_him() {
    let db = db();
    let cratchit = card(&db, "Mickey Mouse - Bob Cratchit");
    let duke = card(&db, "Duke Weaselton - Surly Crook");
    let anna = card(&db, "Anna - Little Sister");
    let friend = card(&db, "Mickey Mouse - True Friend");
    let boo = card(&db, "Boo - Human Child");
    let sulley = card(&db, "Sulley - Strategic Scarer");
    let filler = card(&db, "Hen Wen's Visions");
    let mut deck1 = vec![boo, sulley];
    deck1.extend(deck_of(filler));
    let mut g = Game::from_setup(db.clone(), [&deck_of(filler), &deck1], [&[anna], &[]], 0);
    g.test_discard(1, boo);
    let d = g.test_spawn(0, duke, false, false).unwrap();
    let m = g.test_spawn(1, cratchit, true, false).unwrap();
    g.test_put_under(m, 2);
    let recipient = g.test_spawn(1, friend, false, false).unwrap();
    g.apply(Move::Challenge { attacker: d, defender: m });
    assert!(!g.test_in_play(m) && !g.test_in_play(d), "both are banished in the challenge");
    // APPREHENDED: yes, play Anna (the one card it can play).
    assert_eq!(g.legal().as_slice(), &[Move::Choose(1), Move::Decline], "APPREHENDED: you may");
    g.apply(Move::Choose(1));
    g.apply(Move::Choose(0));
    assert_eq!(on_board(&g, 0, "Anna - Little Sister"), 1, "APPREHENDED played Anna");
    // UNEXPECTED DISCOVERY: yes, chosen player 1, the Boo that was under him (the later Boo in
    // that discard: the older one was there first).
    g.apply(Move::Choose(1));
    g.apply(Move::Choose(1));
    let under_boo = (0..g.test_discard_len(1)).rev().find(|&i| g.zone_card(1, 1, i) == Some(boo)).expect("a Boo in the discard");
    assert!(g.legal().as_slice().contains(&Move::Choose(under_boo as u16)), "UNEXPECTED DISCOVERY offers that Boo");
    g.apply(Move::Choose(under_boo as u16));
    assert_eq!(names(&player(&g, 1)["deck"]).last().map(String::as_str), Some("Boo - Human Child"), "that Boo is on the bottom of the deck");
    assert_eq!(count(&g, 1, "discard", "Boo - Human Child"), 1, "the older Boo is still in the discard");
    // A GIVING HEART: yes, under Mickey Mouse - True Friend.
    assert_eq!(g.legal().as_slice(), &[Move::Choose(1), Move::Decline], "A GIVING HEART: you may");
    g.apply(Move::Choose(1));
    assert!(g.legal().as_slice().contains(&Move::Choose(recipient as u16)), "Mickey Mouse - True Friend can get the cards");
    g.apply(Move::Choose(recipient as u16));
    settle_yes(&mut g);
    assert!(
        board_entry(&g, 1, "Mickey Mouse - True Friend").contains("|under1|"),
        "only Sulley, the one card that was under him still in the discard, goes under (6.1.11.1): {}",
        board_entry(&g, 1, "Mickey Mouse - True Friend")
    );
    assert_eq!(count(&g, 1, "discard", "Boo - Human Child"), 1, "the older Boo stays in the discard");
    assert_eq!(count(&g, 1, "discard", "Sulley - Strategic Scarer"), 0, "Sulley left the discard");
}

/// The card ids of a summary zone, in order.
fn ids(db: &CardDb, v: &Value) -> Vec<u16> {
    names(v).iter().map(|n| card(db, n)).collect()
}

/// The lockstep harness copies the other engine's deck, hand and discard after a random step
/// (`set_zone_cards`). A discard pile set that way keeps the serials of the cards that were
/// already in it, so an ability still waiting for "that card" (rule 6.1.11.1) finds it: here
/// Belle - Snowfield Strategist's WINTER STOCKPILE and Nibs - Lost Boy's LOOK WHO'S BACK wait for
/// the banished Nibs while the discard (an older Nibs, the banished one) is set again in the
/// other order. Exactly one Nibs moves, as without the reset: setting the pile again lost both
/// serials (nothing moved), and matching by card moved both copies.
#[test]
fn a_discard_set_again_keeps_that_card() {
    let db = db();
    let nibs = card(&db, "Nibs - Lost Boy");
    let belle = card(&db, "Belle - Snowfield Strategist");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_discard(0, nibs);
    g.test_spawn(0, belle, false, false).unwrap();
    let n = g.test_spawn(0, nibs, false, false).unwrap();
    let m = g.test_spawn(1, mickey, true, false).unwrap();
    g.apply(Move::Challenge { attacker: n, defender: m });
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "LOOK WHO'S BACK and WINTER STOCKPILE wait");
    let me = player(&g, 0);
    let mut discard = ids(&db, &me["discard"]);
    discard.reverse();
    assert_eq!(discard, vec![nibs, nibs], "the older Nibs and the banished one");
    g.set_zone_cards(0, &ids(&db, &me["deck"]), &ids(&db, &me["hand"]), Some(&discard));
    for first in 0..2u16 {
        let mut h = g.clone();
        h.apply(Move::Choose(first));
        settle_yes(&mut h);
        let moved = count(&h, 0, "hand", "Nibs - Lost Boy") + count(&h, 0, "inkwell", "Nibs - Lost Boy");
        assert_eq!(moved, 1, "the banished Nibs moves once, and only it (bag choice {first})");
        assert_eq!(count(&h, 0, "discard", "Nibs - Lost Boy"), 1, "the older Nibs stays (bag choice {first})");
    }
}
