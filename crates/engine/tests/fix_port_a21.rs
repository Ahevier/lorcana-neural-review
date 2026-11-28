//! Unit port-A21 (KNOWN-ISSUES A21): "move all damage from chosen character" moves every damage
//! counter on the chosen character. Rules references are to references/rules-2026-10.txt.
//!
//! The rules: to move damage is to remove a number of damage counters from one character or
//! location and put them on another (1.9.2.4, 1.9.2.3, 1.9.2.2). "All damage from X" names that
//! number: every counter on X, the card the damage moves from, when the instruction resolves. The
//! card's current text governs (1.1.5, 1.2.1). The program read the number as this card's own
//! damage (`source_damage`), so Isabela Madrigal - Perfectly in Control's FEEL BETTER moved what
//! was on Isabela, nothing at all when she had just been played. "Move all damage from X" now
//! compiles to `move_damage` with `all: true`, and `lab_move_damage` (`RevealSpec::md_all`) takes
//! every counter on the chosen origin.

use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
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

/// Isabela Madrigal - Perfectly in Control, FEEL BETTER: "When you play this character and
/// whenever she quests, you may move all damage from chosen character of yours to this
/// character." All the damage on the chosen character moves (1.9.2.4; the card text governs,
/// 1.2.1). The program moved as much as was on Isabela herself (`source_damage`): nothing when she
/// was just played, and only her 1 when she quested with 1 damage.
#[test]
fn pm3_feel_better_moves_all_damage_from_the_chosen_character() {
    let db = db();
    let control = card(&db, "Isabela Madrigal - Perfectly in Control");
    let raven = card(&db, "Diablo - Watchful Raven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    // When you play this character: she enters play undamaged (5.1.2.1); Raven's 2 move to her.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[control], &[]], 0);
    g.test_ink(0, 6);
    let r = g.test_spawn(0, raven, false, false).unwrap();
    g.test_damage(r, 2);
    play(&mut g, control);
    // "You may" (yes), then the chosen character of yours; "this character" is no choice.
    drive(&mut g, &[Move::Choose(1), Move::Choose(r as u16)]);
    let i = slot_of(&g, control);
    assert_eq!((g.test_damage_of(r), g.test_damage_of(i)), (0, 2), "played with 0 damage: Raven's 2 move to her");

    // Whenever she quests: with 1 damage on her, all 2 of Raven's move (not her 1).
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let i = g.test_spawn(0, control, false, false).unwrap();
    let r = g.test_spawn(0, raven, false, false).unwrap();
    g.test_damage(i, 1);
    g.test_damage(r, 2);
    g.apply(Move::Quest(i));
    drive(&mut g, &[Move::Choose(1), Move::Choose(r as u16)]);
    assert_eq!((g.test_damage_of(r), g.test_damage_of(i)), (0, 3), "she quests with 1 damage: all 2 of Raven's move");
}

/// Luisa Madrigal - Confident Climber, I CAN TAKE IT: "1 ⬡ — Move up to 1 damage from chosen
/// character of yours to this character. Then, if this character has 3 or more damage, move all
/// damage from this character to chosen opposing character." Her program changes shape the same
/// way ("all damage from this character" is every counter on her) with the same behaviour. The
/// rules' own example under 1.8.5: Luisa has 3 damage, 1 more is moved to her (4), then all 4 move
/// to the chosen opposing character, and at the game state check after the effect she has no
/// damage and isn't banished (1.8.5, 1.8.1.4).
#[test]
fn i_can_take_it_moves_all_of_luisas_damage_as_in_the_rule_1_8_5_example() {
    let db = db();
    let luisa = card(&db, "Luisa Madrigal - Confident Climber");
    let raven = card(&db, "Diablo - Watchful Raven");
    let tomago = card(&db, "Go Go Tomago - Working Late");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 1);
    let l = g.test_spawn(0, luisa, false, false).unwrap();
    let r = g.test_spawn(0, raven, false, false).unwrap();
    let t = g.test_spawn(1, tomago, false, false).unwrap();
    g.test_damage(l, 3);
    g.test_damage(r, 1);
    let activate = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Activate { slot, .. } if *slot == l))
        .expect("I CAN TAKE IT can be activated");
    g.apply(activate);
    // Move up to 1 from Raven to Luisa: Raven, then 1 (Luisa has 4); then all of hers to Tomago.
    drive(&mut g, &[Move::Choose(r as u16), Move::Choose(1), Move::Choose(t as u16)]);
    assert!(g.test_in_play(l), "Luisa has no damage at the game state check (1.8.5)");
    assert_eq!(
        (g.test_damage_of(l), g.test_damage_of(r), g.test_damage_of(t)),
        (0, 0, 4),
        "all 4 of Luisa's damage moved to the chosen opposing character"
    );
}
