//! Unit a53_duo_challenger (known issue A53): a Duo or Combo Shift onto the challenging character in
//! the middle of its challenge keeps the stack in the challenge whichever base the challenger is.
//! Rules references are to references/rules-2026-10.txt; the cards' current text governs (1.1.5).
//!
//! A Duo Shift puts its card "on top of the two characters" (8.10.8.3; Combo Shift, 8.10.8.4), and
//! the shifted character "can perform all turn actions of the character it was put on top of" and
//! "does keep any effects that apply to that character" (8.10.5). Whether the stack is still "the
//! challenging character" (4.6.2) is the open question B26; both engines read it (a), the stack,
//! and the Rust engine did so when the challenger was the first base, whose slot and `Perm::seq`
//! the stack keeps. As the second base, `absorb_stack` empties its slot, and `Challenge::attacker`
//! still named it: `in_the_challenge` found no card there, so the Challenge Damage step ended the
//! challenge with no damage dealt either way (4.6.9). Python points the challenge at the merged stack
//! in either stacking order (`cover_shift_bases`, `resolve_uid`). The tests play the Core sequence:
//! the challenged character's "is challenged" ability makes the challenger's player discard
//! Mickey Mouse & Minnie Mouse - Adventuring Duo, and FRESH START (Rapunzel & Flynn Rider - Unlikely
//! Pair: "During your turn, whenever you discard a character card, you may play that character from
//! your discard. (You pay all costs.)") Duo-shifts it onto Minnie Mouse - Spinning Skater and the
//! challenger, Mickey Mouse - True Friend, before the damage step.

use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

fn in_zone(g: &Game, p: usize, zone: &str, name: &str) -> bool {
    g.summary()["players"][p][zone].as_array().unwrap().iter().any(|c| c.as_str() == Some(name))
}

const PAIR: &str = "Rapunzel & Flynn Rider - Unlikely Pair"; // FRESH START
const DUO: &str = "Mickey Mouse & Minnie Mouse - Adventuring Duo"; // 5 ¤ 5 ⛉, Duo Shift 0
const TRUE_FRIEND: &str = "Mickey Mouse - True Friend"; // 3 ¤ 3 ⛉
const SKATER: &str = "Minnie Mouse - Spinning Skater"; // 3 ¤ 3 ⛉
const BUSHROOT: &str = "Dr. Bushroot - Evil Botanist"; // 4 ¤ 3 ⛉, FAIR IS FAIR
const MERFOLK: &str = "Cursed Merfolk - Ursula's Handiwork"; // 0 ¤ 1 ⛉, POOR SOULS

/// Player 0 has Rapunzel & Flynn Rider - Unlikely Pair, Minnie Mouse - Spinning Skater and Mickey
/// Mouse - True Friend in play (True Friend in the higher slot with `friend_second`, so he is the
/// Duo Shift's second base) and the Duo in hand; player 1 has `ally` (if any) and an exerted
/// `defender`. True Friend challenges it; its "is challenged" ability makes player 0 discard the
/// Duo, and FRESH START Duo-shifts it onto Spinning Skater and True Friend before the Challenge
/// Damage step. Every other choice takes the first legal move (yes to a "you may"). Returns the
/// settled game, the stack's slot (the first base's) and the defender's slot.
fn challenge_across_a_duo_shift_with(defender: &str, friend_second: bool, ally: Option<&str>) -> (Game, u8, u8) {
    let db = db();
    let duo = card(&db, DUO);
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[duo], &[]], 0);
    g.test_spawn(0, card(&db, PAIR), false, false).unwrap();
    let (skater, friend) = if friend_second {
        let s = g.test_spawn(0, card(&db, SKATER), false, false).unwrap();
        (s, g.test_spawn(0, card(&db, TRUE_FRIEND), false, false).unwrap())
    } else {
        let f = g.test_spawn(0, card(&db, TRUE_FRIEND), false, false).unwrap();
        (g.test_spawn(0, card(&db, SKATER), false, false).unwrap(), f)
    };
    assert_eq!(friend > skater, friend_second, "True Friend's slot against Spinning Skater's");
    if let Some(name) = ally {
        g.test_spawn(1, card(&db, name), false, false).unwrap();
    }
    let target = g.test_spawn(1, card(&db, defender), true, false).unwrap();
    g.apply(Move::Challenge { attacker: friend, defender: target });
    let mut shifted = false;
    for _ in 0..40 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let after = |m: Move| {
            let mut h = g.clone();
            h.apply(m);
            h
        };
        // The Duo Shift is the move that plays the Duo from the discard (what follows it in the same
        // move may already have banished the stack).
        let duo_shift = moves
            .iter()
            .copied()
            .find(|&m| in_zone(&g, 0, "discard", DUO) && !in_zone(&after(m), 0, "discard", DUO));
        let discard_duo = moves.iter().copied().find(|&m| in_zone(&after(m), 0, "discard", DUO) && !in_zone(&g, 0, "discard", DUO));
        let m = if let Some(m) = duo_shift {
            shifted = true;
            m
        } else if let Some(m) = discard_duo {
            m
        } else if moves == [Move::Choose(1), Move::Decline] {
            Move::Choose(1)
        } else {
            moves[0]
        };
        g.apply(m);
    }
    assert!(g.is_settled(), "did not settle");
    assert!(shifted, "FRESH START played the Duo during the challenge");
    (g, friend.min(skater), target)
}

/// `challenge_across_a_duo_shift_with` and no other card, after which the stack is in play: the
/// Duo on top of both bases, in the first base's slot.
fn challenge_across_a_duo_shift(defender: &str, friend_second: bool) -> (Game, u8, u8) {
    let (g, stack, target) = challenge_across_a_duo_shift_with(defender, friend_second, None);
    assert_eq!(g.test_card_at(stack), Some(card(&db(), DUO)), "the Duo is on top of both bases, in the first base's slot");
    assert_eq!(g.summary()["players"][0]["board"].as_array().unwrap().len(), 2, "the stack and Rapunzel & Flynn Rider: the second base's place is empty");
    (g, stack, target)
}

/// The stack fought Dr. Bushroot - Evil Botanist (FAIR IS FAIR: "Whenever this character is
/// challenged, chosen opponent chooses and discards a card."): it dealt 5 (the Duo's ¤), banishing
/// him (3 ⛉), and took his 4.
fn assert_stack_fought_bushroot(g: &Game, stack: u8, bushroot: u8) {
    assert!(!g.test_in_play(bushroot), "the stack's 5 damage banished Dr. Bushroot");
    assert!(in_zone(g, 1, "discard", BUSHROOT));
    assert_eq!(g.test_damage_of(stack), 4, "the stack took Dr. Bushroot's 4");
}

/// A53: True Friend is the second base (the higher slot). The stack he joined is the challenging
/// character, as Python has it in either stacking order: it deals 5 and takes 4. Rust ended the
/// challenge with no damage (the stack and Dr. Bushroot both had 0).
#[test]
fn a53_the_challenger_as_the_second_base_stays_in_the_challenge() {
    let (g, stack, bushroot) = challenge_across_a_duo_shift(BUSHROOT, true);
    assert_stack_fought_bushroot(&g, stack, bushroot);
}

/// First-base control: True Friend is the first base, whose slot the stack keeps: it deals 5 and
/// takes 4, before this unit and after.
#[test]
fn a53_control_the_challenger_as_the_first_base() {
    let (g, stack, bushroot) = challenge_across_a_duo_shift(BUSHROOT, false);
    assert_stack_fought_bushroot(&g, stack, bushroot);
}

/// The same path through another challenged character that makes the challenger's player discard:
/// Cursed Merfolk - Ursula's Handiwork (POOR SOULS: "Whenever this character is challenged, each
/// opponent chooses and discards a card."; 0 ¤, 1 ⛉), with True Friend the second base. The stack
/// deals 5 and banishes it, and takes nothing. Rust dealt nothing, so it stayed in play.
#[test]
fn a53_the_same_through_cursed_merfolk() {
    let (g, stack, merfolk) = challenge_across_a_duo_shift(MERFOLK, true);
    assert!(!g.test_in_play(merfolk), "the stack's 5 damage banished Cursed Merfolk");
    assert!(in_zone(&g, 1, "discard", MERFOLK));
    assert_eq!(g.test_damage_of(stack), 0, "Cursed Merfolk deals no damage (0 ¤)");
}

const JOSHUA: &str = "Joshua Sweet - Field Surgeon"; // Emerald, 2 ¤ 1 ⛉, NO PATIENCE
const GOOFY: &str = "Goofy - Emerald Champion"; // EVEN THE SCORE

/// After the damage step (the challenge lasts until the bag is empty, 4.6.7): Joshua Sweet - Field
/// Surgeon (NO PATIENCE: "Whenever this character is challenged, chosen opponent chooses and discards
/// a card."; Emerald, 2 ¤, 1 ⛉) is the defender, with Goofy - Emerald Champion in play (EVEN THE
/// SCORE: "Whenever one of your other Emerald characters is challenged and banished, banish the
/// challenging character."). The stack banishes Joshua Sweet; EVEN THE SCORE banishes the
/// challenging character, the stack, and the Duo's THINKING OF YOU ("If this character would be
/// banished, put them into your inkwell facedown and exerted instead") puts its 3 cards into the
/// inkwell, with True Friend either base, as Python does. With True Friend the second base, Rust
/// dealt no damage, so nothing was banished.
#[test]
fn a53_even_the_score_banishes_the_stack_in_either_base_order() {
    for friend_second in [true, false] {
        let (g, stack, joshua) = challenge_across_a_duo_shift_with(JOSHUA, friend_second, Some(GOOFY));
        assert!(!g.test_in_play(joshua) && in_zone(&g, 1, "discard", JOSHUA), "the stack's 5 damage banished Joshua Sweet");
        assert!(!g.test_in_play(stack), "EVEN THE SCORE banished the challenging character, the stack");
        for name in [DUO, TRUE_FRIEND, SKATER] {
            assert!(in_zone(&g, 0, "inkwell", name), "THINKING OF YOU put {name} into the inkwell (friend_second {friend_second})");
        }
        assert_eq!(g.summary()["players"][0]["inkwell"].as_array().unwrap().len(), 3);
    }
}
