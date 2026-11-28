//! Unit port-A18 (KNOWN-ISSUES A18): Mirabel Madrigal - Family Guardian readies the character the
//! damage was removed from. Rules references are to references/rules-2026-10.txt.
//!
//! MIRACULOUS PROTECTION's current text (rule 1.1.5): "Whenever you remove damage from one of your
//! characters, you may ready them. If you do, they can't quest or challenge for the rest of this
//! turn." "Them" refers back to the one character the trigger names, the character the damage was
//! removed from (rule 6.1.11: text refers back "to something specific mentioned earlier in the
//! text"), not to Mirabel. The "may" is the choice of the ready (6.1.4), and the restriction follows
//! only a ready that happened (6.1.5.1; docs/RULES-DECISIONS.md section 4, on main since 9a6b7fb).
//! The fix is in the compiled program alone (event_patterns.py `_event_body`: `ready` with `ref:
//! event_subject`); the Rust engine already reads `ref: event_subject` and `restriction_conditional`.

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

/// Resolve what is pending: say yes to every "you may" and, when it is offered, choose `target`.
fn accept_choosing(g: &mut Game, target: u8) {
    for _ in 0..32 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = if moves == [Move::Choose(1), Move::Decline] {
            Move::Choose(1)
        } else if moves.contains(&Move::Choose(target as u16)) {
            Move::Choose(target as u16)
        } else {
            moves[0]
        };
        g.apply(m);
    }
    panic!("did not settle");
}

fn challenges(moves: &[Move], slot: u8) -> bool {
    moves.iter().any(|m| matches!(m, Move::Challenge { attacker, .. } if *attacker == slot))
}

/// Mirabel Madrigal - Family Guardian, MIRACULOUS PROTECTION: "Whenever you remove damage from one
/// of your characters, you may ready them. If you do, they can't quest or challenge for the rest of
/// this turn." "Them" is the character the damage was removed from (rule 6.1.11), here Abigail
/// Callaghan - Seasoned Test Pilot, healed by Mirabel Madrigal - Resourceful Daughter's THIS WILL
/// HELP; she is readied and can't quest or challenge (6.1.5.1). The program readied Mirabel
/// herself: a ready Mirabel was not readied, so nothing happened, and an exerted Mirabel was readied
/// and restricted, while the healed character stayed exerted either way.
#[test]
fn mirabel_family_guardian_readies_the_character_she_healed() {
    let db = db();
    let guardian = card(&db, "Mirabel Madrigal - Family Guardian");
    let daughter = card(&db, "Mirabel Madrigal - Resourceful Daughter");
    let big = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for mirabel_exerted in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[daughter], &[]], 0);
        g.test_ink(0, 9);
        let m = g.test_spawn(0, guardian, mirabel_exerted, false).unwrap();
        let c = g.test_spawn(0, big, true, false).unwrap();
        g.test_spawn(1, geese, true, false).unwrap();
        g.test_damage(c, 3);
        play(&mut g, daughter);
        g.apply(Move::Choose(c as u16));
        g.apply(Move::Choose(2));
        assert_eq!(g.test_damage_of(c), 1, "2 damage removed");
        assert_eq!(g.legal().as_slice(), &[Move::Choose(1), Move::Decline], "you may ready them");
        g.apply(Move::Choose(1));
        settle(&mut g);
        assert!(!g.test_exerted(c), "the healed character is readied (Mirabel exerted: {mirabel_exerted})");
        let moves = g.legal().as_slice().to_vec();
        assert!(!moves.contains(&Move::Quest(c)), "and can't quest");
        assert!(!challenges(&moves, c), "or challenge");
        assert_eq!(g.test_exerted(m), mirabel_exerted, "Mirabel is not readied");
        g.test_ready(m);
        let moves = g.legal().as_slice().to_vec();
        assert!(moves.contains(&Move::Quest(m)), "nor restricted (Mirabel exerted: {mirabel_exerted})");
        assert!(challenges(&moves, m), "nor restricted (Mirabel exerted: {mirabel_exerted})");
    }
}

/// A pin of main's "If you do" rule (9a6b7fb; docs/RULES-DECISIONS.md section 4) for the one shape
/// its tests lack, a chosen character under a once: Tigger - Hunny Barbarian, PROTECTIVE CHARGE:
/// "Once during your turn, whenever this character challenges another character, you may ready
/// chosen Hunny character. If you do, that character can't quest for the rest of this turn."
/// Readying turns an exerted card upright (rule 5.1.1.1), so choosing a ready Piglet - Hunny Mage
/// Apprentice readies nothing and "If you do" doesn't follow (6.1.5.1); an effect that didn't happen
/// leaves the ability not fully resolved (6.1.1), so its once is still there (6.1.13.2;
/// docs/RULES-DECISIONS.md sections 1 and 4, fix B1). After Piglet quests, the second challenge
/// readies him and restricts him. (The branch test's Abby Park - Over the Top and Goofy -
/// Marley's Clumsy Spirit halves are main's abby_park_is_restricted_only_when_she_is_readied and
/// if_you_do_needs_the_ready_to_happen in lockstep_fixes.rs, so they are not repeated here.)
#[test]
fn ready_riders_if_you_do_needs_the_ready_to_happen() {
    let db = db();
    let tigger = card(&db, "Tigger - Hunny Barbarian");
    let piglet = card(&db, "Piglet - Hunny Mage Apprentice");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let t = g.test_spawn(0, tigger, false, false).unwrap();
    let p = g.test_spawn(0, piglet, false, false).unwrap();
    let foes: Vec<u8> = (0..2).map(|_| g.test_spawn(1, geese, true, false).unwrap()).collect();
    g.apply(Move::Challenge { attacker: t, defender: foes[0] });
    accept_choosing(&mut g, p);
    assert!(g.legal().as_slice().contains(&Move::Quest(p)), "Piglet was already ready: no restriction");
    g.apply(Move::Quest(p));
    settle(&mut g);
    assert!(g.test_exerted(p));
    g.test_ready(t);
    g.test_damage(t, 0);
    g.apply(Move::Challenge { attacker: t, defender: foes[1] });
    accept_choosing(&mut g, p);
    assert!(!g.test_exerted(p), "the first use didn't happen, so the once is still there");
    assert!(!g.legal().as_slice().contains(&Move::Quest(p)), "readied this time: can't quest");
}
