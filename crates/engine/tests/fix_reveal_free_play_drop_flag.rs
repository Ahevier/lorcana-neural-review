//! Unit reveal_free_play_drop_flag (N1, found in review of free_reveal_play_paid): a character,
//! item or location played for free from a reveal or a look was marked "played with an ink drop"
//! when ink drops had just paid for the ability that played it. Rules references are to
//! references/rules-2026-10.txt.
//!
//! The rules: playing a card "for free" is an alternate cost and "means they may play that card
//! without paying its cost" (1.5.5.3). Its player "ignores all costs to play the card and skips
//! directly to 4.3.3" (4.3.2.2), so the step where ink drops are removed to pay for a card (4.3.2.4)
//! never happens for it; an effect that instructs the free play makes the player ignore all costs
//! (6.1.7). Drops removed to pay an activated ability's cost are removed while activating it
//! (4.4.3.4), drops removed for Boost pay Boost's "pay N ⬡" (8.4.1), and "Each payment applies to
//! only one cost at a time" (1.5.3): they paid the ability or Boost, not the card played afterwards.
//! So "if you removed an ink drop to play him / her" is false for a card played for free.
//!
//! Rust's `rv_play` played a permanent with the ink paid read as 0 but with whatever ink drops the
//! last payment had removed (`trail.drops_spent`), so the card counted as played with a drop
//! whenever drops had paid for the ability that revealed it: an activated ability's ⬡ (Closet
//! Door Portal, a look) or Boost's ⬡ (Simba - King in the Making, a reveal of the top card). The
//! action arm of `rv_play` already ignored them (unit free_reveal_play_paid). Python
//! (reveal_rules.py: `enter_played` with no drops spent) was right.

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

/// Apply `m` after checking that it is legal now.
fn apply_legal(g: &mut Game, m: Move) {
    assert!(g.legal().as_slice().contains(&m), "{m:?} is not legal: {:?}", g.legal().as_slice());
    g.apply(m);
}

/// The activated ability of the permanent in `slot` (the card's only one).
fn activate(g: &mut Game, slot: u8) {
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot))
        .unwrap_or_else(|| panic!("no activated ability offered for slot {slot}: {:?}", g.legal().as_slice()));
    apply_legal(g, m);
}

/// Resolve pending choices by taking the first legal move that isn't a decline, so every "you
/// may" is accepted (the revealed card is played).
fn settle_accepting(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]);
        apply_legal(g, m);
    }
    panic!("did not settle");
}

/// Resolve pending choices by taking the first legal move (none of them is a "may" here).
fn settle(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let m = g.legal().as_slice()[0];
        apply_legal(g, m);
    }
    panic!("did not settle");
}

/// SAFETY FIRST's effect on the other character in `slot`: (Resist, Ward).
fn safety_first(g: &Game, slot: u8) -> (i16, bool) {
    (g.test_resist(slot), g.test_ward(slot))
}

/// Closet Door Portal, WHO'S THERE?: "⟳, 2 ⬡ — Look at the top 3 cards of your deck. You may reveal
/// a character, item, or location card with cost 6 or less and play it for free. Put the rest on
/// the bottom of your deck in any order. Put this card into your inkwell facedown and exerted." The
/// 2 ⬡ is paid with 2 ink drops (4.4.3.4) and the revealed Wasabi - Future Thinker (cost 5) is
/// played for free (1.5.5.3, 4.3.2.2, 6.1.7). SAFETY FIRST: "When you play this character, if you
/// removed an ink drop to play him, your other characters gain Resist +1 and Ward until the start
/// of your next turn." No drop was removed to play him (the drops paid the ability, 1.5.3), so the
/// other character gains nothing. Rust gave it Resist +1 and Ward.
#[test]
fn n1_wasabi_played_for_free_by_closet_door_portal_paid_with_drops_gains_nothing() {
    let db = db();
    let portal = card(&db, "Closet Door Portal");
    let wasabi = card(&db, "Wasabi - Future Thinker");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(wasabi);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_drops(0, 2);
    let door = g.test_spawn(0, portal, false, false).unwrap();
    let other = g.test_spawn(0, mickey, false, false).unwrap();
    assert_eq!((g.ink_ready(0), g.ink_drops(0)), (0, 2), "the 2 ⬡ can only be paid with the 2 drops");
    activate(&mut g, door);
    assert_eq!(g.ink_drops(0), 0, "WHO'S THERE?'s 2 ⬡ was paid by removing the 2 drops (4.4.3.4)");
    // The look: each of the 3 Wasabis may be revealed and played, or none ("You may").
    assert!(g.legal().as_slice().contains(&Move::Decline), "a \"may\": {:?}", g.legal().as_slice());
    apply_legal(&mut g, Move::Choose(0));
    settle(&mut g);
    let w = slot_of(&g, wasabi);
    assert!(g.test_drying(w), "Wasabi was played this turn");
    assert_eq!(g.test_card_at(door), None, "Closet Door Portal went into the inkwell");
    assert_eq!(
        safety_first(&g, other),
        (0, false),
        "played for free, no ink drop was removed to play Wasabi: SAFETY FIRST gives nothing (1.5.5.3, 4.3.2.2, 6.1.7, 1.5.3)"
    );
}

/// The same root cause through Boost and a reveal of the top card. Simba - King in the Making:
/// "Boost 3 ⬡ (Once during your turn, you may pay 3 ⬡ to put the top card of your deck facedown
/// under this character.)" and TIMELY ALLIANCE: "Whenever you put a card under this character, you
/// may reveal the top card of your deck. If it's a character card, you may play that character for
/// free and they enter play exerted. ..." Boost's 3 ⬡ is paid with 3 ink drops (8.4.1, 1.13.1.2);
/// the revealed Madam Mim - Resourceful Trickster (cost 8) is played for free (1.5.5.3, 4.3.2.2,
/// 6.1.7). UPPER HAND: "When you play this character, if you removed an ink drop to play her, draw
/// 2 cards." The drops paid for Boost, not for her (1.5.3), so she draws nothing. Rust drew 2.
#[test]
fn n1_madam_mim_played_for_free_by_timely_alliance_after_a_boost_paid_with_drops_draws_nothing() {
    let db = db();
    let simba = card(&db, "Simba - King in the Making");
    let mim = card(&db, "Madam Mim - Resourceful Trickster");
    let deck = deck_of(mim);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_drops(0, 3);
    let s = g.test_spawn(0, simba, false, false).unwrap();
    assert_eq!((g.ink_ready(0), g.ink_drops(0), g.hand_len(0)), (0, 3, 0), "Boost's 3 ⬡ can only be paid with the 3 drops");
    apply_legal(&mut g, Move::Boost(s));
    assert_eq!(g.ink_drops(0), 0, "Boost's 3 ⬡ was paid by removing the 3 drops (8.4.1)");
    // TIMELY ALLIANCE: reveal the top Madam Mim and play her for free.
    settle_accepting(&mut g);
    let m = slot_of(&g, mim);
    assert!(g.test_exerted(m), "TIMELY ALLIANCE: \"they enter play exerted\"");
    assert_eq!(
        g.hand_len(0),
        0,
        "played for free, no ink drop was removed to play Madam Mim: UPPER HAND draws nothing (1.5.5.3, 4.3.2.2, 6.1.7, 1.5.3)"
    );
}

/// The control for the cases above, unchanged by the fix (it passes before and after it): Wasabi -
/// Future Thinker (cost 5) played from the hand with 4 ready ink and 1 ink drop, so the drop must
/// be removed to pay for him (4.3.2.4, 1.13.1.2). SAFETY FIRST applies: the other character gains
/// Resist +1 and Ward.
#[test]
fn n1_control_wasabi_played_from_hand_removing_a_drop_gives_resist_and_ward() {
    let db = db();
    let wasabi = card(&db, "Wasabi - Future Thinker");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[wasabi], &[]], 0);
    g.test_ink(0, 4);
    g.test_drops(0, 1);
    let other = g.test_spawn(0, mickey, false, false).unwrap();
    apply_legal(&mut g, Move::Play { hand: 0, how: How::Cast { exerted: false } });
    settle(&mut g);
    slot_of(&g, wasabi);
    assert_eq!((g.ink_ready(0), g.ink_drops(0)), (0, 0), "4 ready ink and the drop paid the 5 ⬡");
    assert_eq!(safety_first(&g, other), (1, true), "a drop was removed to play him: Resist +1 and Ward");
}

/// The other way a card is played for free by an ability paid with ink drops, a play instruction
/// from the hand, was already right (it passes before and after the fix): Mickey Mouse - Trumpeter,
/// SOUND THE CALL: "⟳, 2 ⬡ — Play a character for free." The 2 ⬡ is paid with 2 ink drops
/// (4.4.3.4); Wasabi - Future Thinker is played for free (1.5.5.3, 4.3.2.2, 6.1.7), so no drop was
/// removed to play him and SAFETY FIRST gives nothing.
#[test]
fn n1_guard_wasabi_played_for_free_by_sound_the_call_paid_with_drops_gains_nothing() {
    let db = db();
    let trumpeter = card(&db, "Mickey Mouse - Trumpeter");
    let wasabi = card(&db, "Wasabi - Future Thinker");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[wasabi], &[]], 0);
    g.test_drops(0, 2);
    let t = g.test_spawn(0, trumpeter, false, false).unwrap();
    let other = g.test_spawn(0, mickey, false, false).unwrap();
    activate(&mut g, t);
    settle(&mut g);
    slot_of(&g, wasabi);
    assert_eq!((g.ink_drops(0), g.hand_len(0)), (0, 0), "the drops paid SOUND THE CALL; Wasabi left the hand");
    assert_eq!(safety_first(&g, other), (0, false), "played for free: SAFETY FIRST gives nothing");
}
