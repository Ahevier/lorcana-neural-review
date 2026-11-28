//! Unit d13_kill_credit (issue D13, item 1 of its nine): kill credit for ability damage.
//!
//! Rule 1.8.1.4: "If a character or location has damage equal to or greater than its Willpower ⛉,
//! that character or location is banished. A character or location banished as a result of taking
//! damage from a character in a challenge since the last game state check or as a result of taking
//! damage from a character's ability since the last game state check is considered banished by that
//! character." Both engines credited only challenge damage. Now the damage a character's ability
//! puts on a card since the last game state check credits that character too.
//!
//! "Whenever this character banishes another character in a challenge" (and "one of your
//! characters"): rule 4.6.2, "If an ability or effect refers to a character 'in a challenge,' it's
//! referring only to one of the characters in the current challenge"; the glossary
//! (challenging/challenged character): both "are considered 'in a challenge' for the duration of
//! the challenge"; rule 4.6.9, example B: a combatant an ability banishes while the challenge goes on
//! is banished in a challenge. So a combatant banished by the other combatant's ability's damage was
//! banished by that character in a challenge. Rule 6.1.6's example (Mulan - Imperial Soldier: "Mulan
//! must banish a character other than herself because of 'another'") reads the same way: only an
//! ability could make her banish herself in a challenge.
//!
//! No Core card reaches the new credit: every Core "banishes another character in a challenge"
//! ability reads "During your turn", and no Core character's ability damages the other combatant
//! during its own player's challenge. Merida - Gifted Archer's FIERCE PROTECTION damages the
//! challenger during the opponent's turn. So the credit is pinned with a synthetic listener: The
//! Sword of Hercules' HAND-TO-HAND with its "During your turn" removed, in a copy of the card
//! database. No Core card reads a banish credited outside a challenge ("whenever this character
//! banishes another character" with no "in a challenge" is in no Core card's text), so no new event
//! is added. Rules references are to references/rules-2026-10.txt; card texts are the current ones
//! in data/allCards.json (1.1.5). The Python side is rules_tests/test_d13_kill_credit.py.

use std::sync::Arc;

use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// Settle the position, accepting every "you may" (the first move that isn't `Decline`).
fn settle_accepting(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        g.apply(moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]));
    }
    panic!("did not settle");
}

/// A copy of the card database in which The Sword of Hercules' HAND-TO-HAND ("During your turn,
/// whenever one of your characters banishes another character in a challenge, gain 1 lore.") has
/// no "During your turn": a synthetic listener, so that a credit made during the opponent's turn
/// can be seen. Its event is `banish_in_challenge` (lab.rs `EV_BANISH_IN` = 16).
fn sword_any_turn() -> Arc<CardDb> {
    let mut copy = (*db()).clone();
    let sword = card(&copy, "The Sword of Hercules");
    let lix = copy.cards[sword as usize].lab_ix as usize;
    let (first, n) = (copy.lab.cards[lix].effects as usize, copy.lab.cards[lix].n_effects as usize);
    let mut edited = 0;
    for e in copy.lab.effects[first..first + n].iter_mut() {
        if e.listen.bits & (1 << 16) != 0 {
            assert_eq!(e.listen.during, 1, "HAND-TO-HAND reads \"During your turn\"");
            e.listen.during = 0;
            edited += 1;
        }
    }
    assert_eq!(edited, 1, "HAND-TO-HAND is The Sword of Hercules' one banish_in_challenge listener");
    Arc::new(copy)
}

/// Rule 1.8.1.4, second clause, in a challenge. Simba - Scrappy Cub (1 ⛉, no abilities) challenges
/// Merida - Gifted Archer, FIERCE PROTECTION: "While this character is exerted, whenever an opposing
/// character challenges, you may deal 1 damage to the challenging character." Merida's player
/// accepts; Simba is banished at the game state check after the ability resolves, while both are
/// in the challenge (4.6.5, 4.6.2), so Merida banished him in a challenge. The synthetic HAND-TO-HAND
/// (`sword_any_turn`) of Merida's player gains 1 lore. Both engines used to credit nobody: no lore.
/// The challenge ends with Simba out of it (4.6.9), so no challenge damage is dealt.
#[test]
fn d13_1_merida_banishes_the_challenger_with_her_ability_in_the_challenge() {
    let db = sword_any_turn();
    let simba = card(&db, "Simba - Scrappy Cub");
    let merida = card(&db, "Merida - Gifted Archer");
    let sword = card(&db, "The Sword of Hercules");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, simba, false, false).unwrap();
    let d = g.test_spawn(1, merida, true, false).unwrap();
    g.test_spawn(1, sword, false, false).unwrap();
    assert_eq!(g.active(), 0);
    g.apply(Move::Challenge { attacker: a, defender: d });
    settle_accepting(&mut g);
    assert!(!g.test_in_play(a), "FIERCE PROTECTION's 1 damage banished Simba (1 ⛉)");
    assert!(g.test_in_play(d));
    assert_eq!(g.test_damage_of(d), 0, "the challenge ended before the Challenge Damage step (4.6.9)");
    assert_eq!(g.lore(1), 1, "Merida banished Simba in a challenge (1.8.1.4, 4.6.2): HAND-TO-HAND");
    assert_eq!(g.lore(0), 0);
}

/// The open question this unit keeps as both engines had it (current behaviour, not a rules
/// result): a character outside the challenge whose ability's damage banishes a combatant is
/// credited with the banish (1.8.1.4), but the text doesn't say whether "banishes another character
/// in a challenge" needs the banisher in the challenge too, so no such ability triggers. Merida -
/// Gifted Archer is exerted but not challenged; Simba - Scrappy Cub challenges Flounder - Voice of
/// Reason, and FIERCE PROTECTION banishes Simba. The synthetic HAND-TO-HAND doesn't trigger.
#[test]
fn d13_1_current_behaviour_a_banisher_outside_the_challenge_is_not_credited_in_it() {
    let db = sword_any_turn();
    let simba = card(&db, "Simba - Scrappy Cub");
    let merida = card(&db, "Merida - Gifted Archer");
    let flounder = card(&db, "Flounder - Voice of Reason");
    let sword = card(&db, "The Sword of Hercules");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, simba, false, false).unwrap();
    let m = g.test_spawn(1, merida, true, false).unwrap();
    let d = g.test_spawn(1, flounder, true, false).unwrap();
    g.test_spawn(1, sword, false, false).unwrap();
    g.apply(Move::Challenge { attacker: a, defender: d });
    settle_accepting(&mut g);
    assert!(!g.test_in_play(a), "FIERCE PROTECTION's 1 damage banished Simba");
    assert!(g.test_in_play(m) && g.test_in_play(d));
    assert_eq!(g.lore(1), 0, "Merida wasn't in the challenge (current behaviour; open question)");
}

/// Control: the first clause of rule 1.8.1.4 is unchanged. Robin Hood - Champion of Sherwood (3 ¤,
/// 6 ⛉), SKILLED COMBATANT: "During your turn, whenever this character banishes another character
/// in a challenge, gain 2 lore." He challenges Flounder - Voice of Reason (2 ¤, 2 ⛉): his challenge
/// damage banishes Flounder, and he gains 2 lore.
#[test]
fn d13_1_control_challenge_damage_still_credits_the_other_combatant() {
    let db = db();
    let robin = card(&db, "Robin Hood - Champion of Sherwood");
    let flounder = card(&db, "Flounder - Voice of Reason");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, robin, false, false).unwrap();
    let d = g.test_spawn(1, flounder, true, false).unwrap();
    g.apply(Move::Challenge { attacker: a, defender: d });
    settle_accepting(&mut g);
    assert!(!g.test_in_play(d));
    assert_eq!(g.test_damage_of(a), 2);
    assert_eq!(g.lore(0), 2, "SKILLED COMBATANT");
}

/// Control: a banish credited outside a challenge is not "in a challenge" (4.6.2). Tinker Bell -
/// Giant Fairy, ROCK THE BOAT: "When you play this character, deal 1 damage to each opposing
/// character." It banishes Simba - Scrappy Cub (1 ⛉), so Tinker Bell banished him (1.8.1.4), but no
/// challenge is in progress: her PUNY PIRATE! ("During your turn, whenever this character banishes
/// another character in a challenge, you may deal 2 damage to chosen opposing character.") doesn't
/// trigger, and Flounder - Voice of Reason keeps his 1 damage.
#[test]
fn d13_1_control_tinker_bell_banishing_outside_a_challenge_is_not_in_a_challenge() {
    let db = db();
    let tink = card(&db, "Tinker Bell - Giant Fairy");
    let simba = card(&db, "Simba - Scrappy Cub");
    let flounder = card(&db, "Flounder - Voice of Reason");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tink], &[]], 0);
    g.test_ink(0, 6);
    let s = g.test_spawn(1, simba, false, false).unwrap();
    let f = g.test_spawn(1, flounder, false, false).unwrap();
    let play = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Cast { exerted: false } } if g.hand_card(0, *hand) == tink))
        .expect("Tinker Bell can be played");
    g.apply(play);
    settle_accepting(&mut g);
    assert!(!g.test_in_play(s), "ROCK THE BOAT banished Simba");
    assert!(g.test_in_play(f));
    assert_eq!(g.test_damage_of(f), 1, "PUNY PIRATE! didn't trigger: no challenge (4.6.2)");
}
