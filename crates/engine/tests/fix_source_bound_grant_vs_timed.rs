//! Unit source_bound_grant_vs_timed (KNOWN-ISSUES B06; RULES-CHECK B34 (c); Alex's review OQ-5).
//! Rule 8.1.2 between a grant that lasts while its source stays in play and a timed grant of the
//! same non-stacking keyword.
//!
//! Rule 8.1.2: "A keyword ability that doesn't have a +[N] doesn't stack with other effects that
//! provide that keyword. If a card with a keyword that doesn't stack would get that same keyword from
//! an ability or action, the resolving effect that generates the keyword with the longer duration
//! applies, and the other one ceases to exist." The Magic Feather, NOW YOU CAN FLY!: "When you play
//! this item, choose a character of yours. While this item is in play, that character gains
//! Evasive." GROUNDED: "3 ⬡ — Return this item to your hand." Stand Out: "Chosen character gets +3 ¤
//! and gains Evasive until the start of your next turn."
//!
//! The text doesn't decide which of the two durations is longer: 6.1.13.5 makes "while" a duration
//! whose end isn't known when the grant resolves, while 6.4.1 calls "for as long as the card
//! generating the effect is in play" the period of a static that specifies no duration (8.1.2's
//! example: "indefinite"). Provisional, for engine consistency; not a publisher ruling (Alex's review
//! OQ-5): the source-bound grant is read as the longer one, as both engines read the B34 (a) "while"
//! statics and as Python's durations.py `settle_keywords` reads its "source" rows. So Stand Out's
//! Evasive ceases to exist, in either order, and doesn't come back when the Feather leaves play;
//! its +3 ¤ is a separate effect and stays. Rust's `settle_keywords` used to skip the Feather's row
//! (`while_slot`) and keep both grants, so after GROUNDED the character kept Stand Out's Evasive.
//! Rules references are to references/rules-2026-10.txt; card text is the cards' current text.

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

/// End the turn and let the next one start.
fn pass_turn(g: &mut Game) {
    g.apply(Move::EndTurn);
    settle(g);
}

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
}

/// The challenges a position offers, as (attacker, defender) slots.
fn challenges(g: &Game) -> Vec<(u8, u8)> {
    g.legal()
        .as_slice()
        .iter()
        .filter_map(|m| match *m {
            Move::Challenge { attacker, defender } => Some((attacker, defender)),
            _ => None,
        })
        .collect()
}

/// Use The Magic Feather's GROUNDED: the item returns to its player's hand.
fn grounded(g: &mut Game, feather: u16) {
    let f = slot_of(g, feather);
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Activate { slot, .. } if *slot == f))
        .expect("GROUNDED can be used");
    g.apply(m);
    settle(g);
    assert!(!g.test_in_play(f), "the item left play");
}

struct Table {
    g: Game,
    feather: u16,
    stand: u16,
    /// p0's character that gets both grants (Abigail & Amelia - Gossiping Geese: no text).
    mine: u8,
    /// p1's Hades - King of Olympus: no Evasive, so 8.2's limiter keeps him from challenging an
    /// Evasive character.
    hades: u8,
    strength: i16,
}

fn table() -> Table {
    let db = db();
    let feather = card(&db, "The Magic Feather");
    let stand = card(&db, "Stand Out");
    let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[feather, stand], &[]], 0);
    // The Magic Feather 2, Stand Out 3, GROUNDED 3.
    g.test_ink(0, 8);
    let mine = g.test_spawn(0, geese, false, false).unwrap();
    let hades = g.test_spawn(1, hades, false, false).unwrap();
    let strength = g.test_strength(mine);
    Table { g, feather, stand, mine, hades, strength }
}

/// After both grants: GROUNDED returns the Feather this turn, the character quests (so it is
/// exerted) and the turn passes. Stand Out's Evasive had ceased to exist (8.1.2, provisional B34
/// (c)), so the character has no Evasive and Hades may challenge it on p1's turn, though Stand Out's
/// "until the start of your next turn" hasn't ended; its +3 ¤ stays (a separate effect).
fn feather_leaves_and_the_timed_evasive_stays_gone(t: &mut Table) {
    let (mine, hades) = (t.mine, t.hades);
    let g = &mut t.g;
    assert!(g.test_evasive(mine), "Evasive while the Feather is in play");
    assert_eq!(g.test_strength(mine), t.strength + 3, "Stand Out's +3 ¤");
    grounded(g, t.feather);
    assert!(
        !g.test_evasive(mine),
        "Stand Out's Evasive ceased to exist when the two met (8.1.2), so it doesn't come back"
    );
    assert_eq!(g.test_strength(mine), t.strength + 3, "the +3 ¤ is a separate effect and stays");
    g.apply(Move::Quest(mine));
    settle(g);
    pass_turn(g);
    assert_eq!(g.active(), 1);
    assert!(!g.test_evasive(mine), "still no Evasive on p1's turn");
    assert!(
        challenges(g).contains(&(hades, mine)),
        "Hades (no Evasive) can challenge it: 8.2's limiter no longer applies"
    );
}

/// The Magic Feather first, then Stand Out on the same character (rule 8.1.2; B06, OQ-5).
#[test]
fn magic_feather_then_stand_out_the_timed_evasive_ceases_to_exist() {
    let mut t = table();
    let mine = t.mine;
    play(&mut t.g, t.feather);
    drive(&mut t.g, &[Move::Choose(mine as u16)]);
    assert!(t.g.test_evasive(mine), "NOW YOU CAN FLY!");
    play(&mut t.g, t.stand);
    drive(&mut t.g, &[Move::Choose(mine as u16)]);
    feather_leaves_and_the_timed_evasive_stays_gone(&mut t);
}

/// Stand Out first, then The Magic Feather on the same character: the comparison is the same
/// whichever grant resolves second (rule 8.1.2; B06, OQ-5).
#[test]
fn stand_out_then_magic_feather_the_timed_evasive_ceases_to_exist() {
    let mut t = table();
    let mine = t.mine;
    play(&mut t.g, t.stand);
    drive(&mut t.g, &[Move::Choose(mine as u16)]);
    assert!(t.g.test_evasive(mine), "Stand Out's Evasive");
    play(&mut t.g, t.feather);
    drive(&mut t.g, &[Move::Choose(mine as u16)]);
    feather_leaves_and_the_timed_evasive_stays_gone(&mut t);
}
