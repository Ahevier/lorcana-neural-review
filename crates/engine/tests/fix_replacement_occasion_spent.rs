//! Unit replacement_occasion_spent (KNOWN-ISSUES B01): when two different damage replacements can
//! both replace one damage event, that event uses up both, whichever one the affected player
//! applies. Rules references are to references/rules-2026-10.txt; the cards' current text governs
//! (1.1.5).
//!
//! Lilo - Bundled Up, EXTRA LAYERS: "During each opponent's turn, the first time this character
//! would take damage, she takes no damage instead." Rapunzel - Ready for Adventure, ACT OF
//! KINDNESS: "Whenever one of your characters is chosen for Support, until the start of your next
//! turn, the next time they would be dealt damage they take no damage instead." When both can
//! apply to the same event, Lilo's player chooses one (6.5.7, 6.5.7.2). Each text names one
//! occasion (1.2.1), and this event is that occasion for both: the first time she would take
//! damage this opponent's turn, and the next time she would be dealt damage after the barrier was
//! made. Replacement effects "wait for the stated condition to occur" (6.5.1), and it occurred,
//! whichever was applied. The official Winterspell Q&A on Lilo - Bundled Up (1.1.4;
//! references/winterspell-set-notes.txt): "It applies only the first time that she would take
//! damage during each opponent's turn. It doesn't apply to damage she would take after that."
//! 6.5.7.3 only asks whether the other also applies to the modified event (it can't: no damage is
//! dealt now); it gives the other no later occasion. `resolve_replacement` used up only the one
//! chosen (`Choose(0)` EXTRA LAYERS, `Choose(1)` the barrier), so the other replaced her next
//! damage that turn. The choice itself stays (6.5.7.2); both answers now leave the same state.

use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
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

/// Resolve pending choices taking the first offered move that isn't a decline (the optional
/// "you may" and "chosen" choices of these tests are accepted).
fn accept(g: &mut Game) {
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]);
        g.apply(m);
    }
    assert!(g.is_settled(), "did not settle");
}

/// Resolve pending choices: each scripted move when it is offered, in order; otherwise the first
/// legal move. Every scripted move must have been used.
fn drive(g: &mut Game, script: &[Move]) {
    let mut k = 0;
    for _ in 0..96 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        if k < script.len() && moves.contains(&script[k]) {
            g.apply(script[k]);
            k += 1;
        } else {
            g.apply(moves[0]);
        }
    }
    assert!(g.is_settled(), "did not settle");
    assert_eq!(k, script.len(), "a scripted choice was never offered");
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

/// Player 1's Rapunzel - Ready for Adventure and Lilo - Bundled Up, player 0's Abigail Callaghan -
/// Seasoned Test Pilot (7 ¤) and Big Nose - Lovesick Poet (1 ¤), all ready, in player 1's turn.
/// Rapunzel quests and Lilo is chosen for Support: ACT OF KINDNESS gives her the barrier.
/// Returns the game, Lilo and Big Nose and Abigail's slots.
fn lilo_with_barrier(lilo_quests: bool, hand: &[u16]) -> (Game, u8, u8, u8) {
    let db = db();
    let rapunzel = card(&db, "Rapunzel - Ready for Adventure");
    let lilo = card(&db, "Lilo - Bundled Up");
    let abigail = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let big_nose = card(&db, "Big Nose - Lovesick Poet");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], hand], 1);
    let r = g.test_spawn(1, rapunzel, false, false).unwrap();
    let l = g.test_spawn(1, lilo, false, false).unwrap();
    let a = g.test_spawn(0, abigail, false, false).unwrap();
    let n = g.test_spawn(0, big_nose, false, false).unwrap();
    if lilo_quests {
        g.apply(Move::Quest(l));
        settle(&mut g);
    }
    g.apply(Move::Quest(r));
    accept(&mut g);
    assert_eq!(g.test_strength(l), 2, "Lilo was chosen for Support");
    (g, l, n, a)
}

/// `lilo_with_barrier` with Lilo exerted by questing; in player 0's turn Abigail challenges her:
/// the first time she would take damage this turn and the next time she would be dealt damage.
/// Both replacements can apply, and her player chooses (6.5.7.2).
fn challenged_with_both() -> (Game, u8, u8) {
    let (mut g, l, n, a) = lilo_with_barrier(true, &[]);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 0);
    g.apply(Move::Challenge { attacker: a, defender: l });
    assert_eq!(g.to_move(), 1, "Lilo's player chooses");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)]);
    (g, l, n)
}

/// Lilo - Bundled Up's EXTRA LAYERS and Rapunzel - Ready for Adventure's barrier on the first
/// challenge of the opponent's turn: her player applies the barrier (`Choose(1)`) and she takes no
/// damage. That was the first time she would take damage this turn (6.5.1; the Winterspell Q&A on
/// Lilo - Bundled Up: "It doesn't apply to damage she would take after that"), so Big Nose -
/// Lovesick Poet's challenge later that turn deals her its 1 damage. Rust kept EXTRA LAYERS for it.
#[test]
fn b01_choosing_the_barrier_uses_up_extra_layers_too() {
    let (mut g, l, n) = challenged_with_both();
    g.apply(Move::Choose(1));
    settle(&mut g);
    assert_eq!(g.test_damage_of(l), 0, "the barrier replaced the first damage");
    g.apply(Move::Challenge { attacker: n, defender: l });
    assert!(g.is_settled(), "nothing is left to choose from");
    assert_eq!(g.test_damage_of(l), 1, "EXTRA LAYERS was used up by the first event");
}

/// The same with EXTRA LAYERS applied (`Choose(0)`): the first challenge was also "the next time
/// they would be dealt damage" for Rapunzel - Ready for Adventure's barrier (6.5.1, 1.2.1), so Big
/// Nose - Lovesick Poet's challenge later that turn deals Lilo - Bundled Up its 1 damage. Rust kept
/// the barrier for it.
#[test]
fn b01_choosing_extra_layers_uses_up_the_barrier_too() {
    let (mut g, l, n) = challenged_with_both();
    g.apply(Move::Choose(0));
    settle(&mut g);
    assert_eq!(g.test_damage_of(l), 0, "EXTRA LAYERS replaced the first damage");
    g.apply(Move::Challenge { attacker: n, defender: l });
    assert!(g.is_settled(), "nothing is left to choose from");
    assert_eq!(g.test_damage_of(l), 1, "the barrier was used up by the first event");
}

/// Control: in Lilo - Bundled Up's own turn EXTRA LAYERS can't apply ("During each opponent's
/// turn"), so only Rapunzel - Ready for Adventure's barrier replaces the first Piercing Attack
/// ("Deal 2 damage to chosen character."), with no choice to make (6.5.7 needs several). It is used
/// up: the second Piercing Attack banishes her (2 damage, 2 ⛉).
#[test]
fn b01_control_the_barrier_alone_applies_once_in_lilos_own_turn() {
    let db = db();
    let piercing = card(&db, "Piercing Attack");
    let (mut g, l, _, _) = lilo_with_barrier(false, &[piercing, piercing]);
    g.test_ink(1, 4);
    play(&mut g, piercing);
    drive(&mut g, &[Move::Choose(l as u16)]);
    assert_eq!(g.test_damage_of(l), 0, "the barrier replaced the damage");
    play(&mut g, piercing);
    drive(&mut g, &[Move::Choose(l as u16)]);
    assert!(!g.test_in_play(l), "the barrier was used up: 2 damage banishes her");
}
