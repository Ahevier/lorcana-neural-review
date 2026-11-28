//! Sing Together (D06, RULES-CHECK B38). Rules references are to references/rules-2026-10.txt.
//!
//! 8.12.1: Sing Together N means "You and your teammates may pay '⟳ a number of your characters
//! with total ink cost N or greater' to play this card instead of its ink cost".
//! 8.12.2: "When playing a song using Sing Together, add the ink costs of one or more of your ready
//! characters together. If the total meets or exceeds the cost listed for Sing Together, the
//! character or characters can sing the song." Every such group may sing, extra singers included;
//! the rules set no limit on how many characters sing together.
//! 8.12.3: each character "singing the song with Sing Together" meets its own "Whenever this
//! character sings a song" condition.
//!
//! Rust listed each group of singers as one move (through a play instruction such as Kristoff's
//! Lute, one play option), smallest groups first, and stopped at 512 groups (`Game::sing_masks`, a
//! move list's worth): from 10 eligible singers on, the largest groups, every singer included,
//! could never sing. Now the singers are chosen one at a time, as Python does (engine.py
//! `choose_singer` in uid order, then `finish_singing`): `Pending::Singers` offers a finish
//! (`Decline`) once the singers chosen reach the number, then `Choose(slot)` for each singer after
//! the last one chosen, so each step offers at most the singers and a finish.
//!
//! These tests don't depend on how the choice of singers is encoded as moves: `sung_groups` tries
//! every legal move and records which singers are exerted once the song has been sung. They hold
//! for a group per move (as on main) and for singers chosen one at a time, in any order.

use lorcana_engine::*;
use std::collections::{BTreeSet, HashSet};

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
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

/// The Sing Together move for the song in hand (`How::Together`, Python `begin_singing`).
fn together(g: &Game, song: u16) -> Move {
    let me = g.to_move();
    g.legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Together } if g.hand_card(me, *hand) == song))
        .expect("Sing Together is offered")
}

fn activations_of(g: &Game, slot: u8) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot)).collect()
}

/// What `sung_groups` found.
struct Found {
    /// Every group of the watched singers that sang the song (slots, ascending).
    groups: BTreeSet<Vec<u8>>,
    /// The most moves offered at one step before the song was sung.
    widest: usize,
}

/// Every group of `singers` that can end up singing the song from `g`, a decision on the way to
/// singing it. Every legal move is tried. The song has been sung once it has left its player's hand
/// and deck and some of `singers` are exerted (they exert to pay, 8.12.1): the exerted ones are the
/// group, and `on_sung` sees that position. A move back to a free move without singing ends its
/// branch; any other move goes on choosing. A position from which the song can be sung at once is
/// named by the groups that would sing it there and is explored only once, so the same singers
/// chosen in another order aren't explored again.
fn sung_groups(g: &Game, singers: &[u8], on_sung: &mut dyn FnMut(&[u8], &Game)) -> Found {
    let me = g.to_move();
    let before = g.hand_len(me) as u16 + g.deck_len(me) as u16;
    let mut found = Found { groups: BTreeSet::new(), widest: 0 };
    let mut seen = HashSet::new();
    let mut nodes = 0;
    walk(g, singers, me, before, 0, &mut seen, &mut nodes, &mut found, on_sung);
    found
}

#[allow(clippy::too_many_arguments)]
fn walk(
    g: &Game,
    singers: &[u8],
    me: u8,
    before: u16,
    depth: usize,
    seen: &mut HashSet<Vec<Vec<u8>>>,
    nodes: &mut usize,
    found: &mut Found,
    on_sung: &mut dyn FnMut(&[u8], &Game),
) {
    assert!(depth <= singers.len() + 3, "still choosing singers after {depth} moves");
    *nodes += 1;
    assert!(*nodes <= 200_000, "more than 200,000 positions while choosing singers");
    let moves = g.legal().as_slice().to_vec();
    found.widest = found.widest.max(moves.len());
    let mut here: Vec<Vec<u8>> = Vec::new();
    let mut next: Vec<Game> = Vec::new();
    for m in moves {
        let mut h = g.clone();
        h.apply(m);
        let mut group: Vec<u8> = singers.iter().copied().filter(|s| h.test_exerted(*s)).collect();
        group.sort_unstable();
        let left = (h.hand_len(me) as u16 + h.deck_len(me) as u16) < before;
        if left && !group.is_empty() {
            if found.groups.insert(group.clone()) {
                on_sung(&group, &h);
            }
            here.push(group);
        } else if !h.is_settled() {
            next.push(h);
        }
    }
    here.sort();
    here.dedup();
    if !here.is_empty() && !seen.insert(here) {
        return;
    }
    for h in next {
        walk(&h, singers, me, before, depth + 1, seen, nodes, found, on_sung);
    }
}

/// Every group of `singers` (slots) whose singing values, `value` each, add up to `need` or more
/// (8.12.2), as ascending slot lists.
fn groups_reaching(singers: &[u8], value: u16, need: u16) -> BTreeSet<Vec<u8>> {
    let n = singers.len();
    (1u32..1 << n)
        .filter(|mask| mask.count_ones() as u16 * value >= need)
        .map(|mask| {
            let mut group: Vec<u8> = (0..n).filter(|i| mask & 1 << i != 0).map(|i| singers[i]).collect();
            group.sort_unstable();
            group
        })
        .collect()
}

fn assert_every_group(found: &Found, want: &BTreeSet<Vec<u8>>, what: &str) {
    let missing: Vec<&Vec<u8>> = want.difference(&found.groups).collect();
    let below: Vec<&Vec<u8>> = found.groups.difference(want).collect();
    assert!(
        missing.is_empty() && below.is_empty(),
        "{what}: {} of the {} groups that reach the number can sing (8.12.2); {} can't, the largest of them with {} \
         singers; {} groups below the number sang",
        found.groups.len() - below.len(),
        want.len(),
        missing.len(),
        missing.iter().map(|g| g.len()).max().unwrap_or(0),
        below.len()
    );
}

/// A Pirate's Life: "Sing Together 6 (Any number of your or your teammates' characters with total
/// cost 6 or more may ⟳ to sing this song for free.) Each opponent loses 2 lore. You gain 2 lore."
/// Ten ready Mickey Mouse - True Friend (cost 3, no abilities): every group of two or more reaches
/// 6, so each of the 1,013 such groups may sing it (8.12.1, 8.12.2), all ten included, and no lone
/// Mickey may. Rust offered the 512 smallest groups as 512 moves: no group of six or more singers.
/// Chosen one at a time (Python `choose_singer`), each step offers at most the ten singers and a
/// finish.
#[test]
fn a_pirates_life_can_be_sung_by_every_group_of_ten_mickeys_that_reaches_6() {
    let db = db();
    let song = card(&db, "A Pirate's Life");
    assert_eq!(db.cards[song as usize].kw.sing_together, 6);
    let mickey = card(&db, "Mickey Mouse - True Friend");
    assert_eq!(db.cards[mickey as usize].cost, 3);
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    let singers: Vec<u8> = (0..10).map(|_| g.test_spawn(0, mickey, false, false).unwrap()).collect();
    g.apply(together(&g, song));
    assert!(!g.is_settled(), "the singers are chosen next");
    let found = sung_groups(&g, &singers, &mut |_, _| {});
    let want = groups_reaching(&singers, 3, 6);
    assert_eq!(want.len(), 1013);
    assert_every_group(&found, &want, "ten Mickeys, A Pirate's Life");
    let mut all = singers.clone();
    all.sort_unstable();
    assert!(found.groups.contains(&all), "all ten Mickeys sing it together");
    assert!(
        found.widest <= singers.len() + 1,
        "singers chosen one at a time: at most the 10 singers and a finish per step, not {} moves",
        found.widest
    );
}

/// Miguel Rivera - Promising Musician (cost 3): "CROWD PLEASER Whenever this character sings a
/// song, gain 1 lore." Ten of them sing A Pirate's Life (Sing Together 6) together: each is "one of
/// the characters singing the song with Sing Together", so all ten CROWD PLEASERs trigger (8.12.3):
/// 2 lore from the song and 10 from the triggers. Rust never let all ten sing it (at most 5).
#[test]
fn ten_miguels_singing_a_pirates_life_together_gain_a_lore_each() {
    let db = db();
    let song = card(&db, "A Pirate's Life");
    let miguel = card(&db, "Miguel Rivera - Promising Musician");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    let singers: Vec<u8> = (0..10).map(|_| g.test_spawn(0, miguel, false, false).unwrap()).collect();
    assert_eq!(g.lore(0), 0);
    g.apply(together(&g, song));
    let mut all_ten: Option<i16> = None;
    let mut largest = 0;
    sung_groups(&g, &singers, &mut |group, h| {
        largest = largest.max(group.len());
        if group.len() == singers.len() {
            let mut h = h.clone();
            settle(&mut h);
            all_ten = Some(h.lore(0));
        }
    });
    let lore = all_ten.unwrap_or_else(|| {
        panic!("the ten Miguels may sing A Pirate's Life together (8.12.1, 8.12.2); at most {largest} of them could")
    });
    assert_eq!(lore, 2 + 10, "the song's 2 lore and each of the ten CROWD PLEASERs' 1 (8.12.3)");
}

/// Red Moon Ritual: "Sing Together 7 (...) Banish chosen character." Eleven ready Chien-Po - Snow
/// Warrior (cost 7, no abilities): each one alone reaches 7, so every one of the 2,047 groups of
/// them may sing it together (8.12.1 "one or more", 8.12.2), all eleven included. Rust offered the
/// 512 smallest groups: none of five or more singers.
#[test]
fn red_moon_ritual_can_be_sung_by_any_of_the_2047_groups_of_eleven_cost_7_characters() {
    let db = db();
    let song = card(&db, "Red Moon Ritual");
    assert_eq!(db.cards[song as usize].kw.sing_together, 7);
    let chien_po = card(&db, "Chien-Po - Snow Warrior");
    assert_eq!(db.cards[chien_po as usize].cost, 7);
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    let singers: Vec<u8> = (0..11).map(|_| g.test_spawn(0, chien_po, false, false).unwrap()).collect();
    g.apply(together(&g, song));
    let found = sung_groups(&g, &singers, &mut |_, _| {});
    let want = groups_reaching(&singers, 7, 7);
    assert_eq!(want.len(), 2047);
    assert_every_group(&found, &want, "eleven Chien-Pos, Red Moon Ritual");
    assert!(
        found.widest <= singers.len() + 1,
        "singers chosen one at a time: at most the 11 singers and a finish per step, not {} moves",
        found.widest
    );
}

/// Kristoff's Lute, MOMENT OF INSPIRATION: "⟳, 2 ⬡ — Reveal the top card of your deck. You may play
/// it as if it were in your hand. Otherwise, put it in your discard." Played as if from the hand,
/// Red Moon Ritual (Sing Together 7) may be sung together by any group of ten ready Chien-Po -
/// Snow Warrior (cost 7): all 1,023 groups, the ten together included (8.12.1, 8.12.2). Through the
/// instruction Rust listed each group as its own play option, the 512 smallest only, so the largest
/// groups were cut off from ten singers on. Now Sing Together is one option and its singers are
/// chosen next, as from the hand: the instruction offers declining, each lone singer and Sing
/// Together, then each step at most the singers and a finish.
#[test]
fn kristoffs_lute_lets_any_group_of_ten_sing_red_moon_ritual_together() {
    let db = db();
    let lute = card(&db, "Kristoff's Lute");
    let song = card(&db, "Red Moon Ritual");
    let chien_po = card(&db, "Chien-Po - Snow Warrior");
    let mut deck = vec![song];
    deck.extend(deck_of(card(&db, "Hen Wen's Visions")));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 2);
    let l = g.test_spawn(0, lute, false, false).unwrap();
    let singers: Vec<u8> = (0..10).map(|_| g.test_spawn(0, chien_po, false, false).unwrap()).collect();
    let activate = *activations_of(&g, l).first().expect("the Lute can be used");
    g.apply(activate);
    assert!(!g.is_settled(), "Red Moon Ritual is revealed and may be played");
    let found = sung_groups(&g, &singers, &mut |_, _| {});
    let want = groups_reaching(&singers, 7, 7);
    assert_eq!(want.len(), 1023);
    assert_every_group(&found, &want, "Kristoff's Lute, ten Chien-Pos, Red Moon Ritual");
    let mut all = singers.clone();
    all.sort_unstable();
    assert!(found.groups.contains(&all), "all ten sing it together");
    assert!(
        found.widest <= singers.len() + 2,
        "the instruction offers declining, the 10 lone singers and Sing Together, then at most the singers and a \
         finish per step, not {} moves",
        found.widest
    );
}
