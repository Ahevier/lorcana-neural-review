//! Unit b29_this_character_stack (open question B29): "this character" after a card is shifted onto
//! it while its ability waits. The main session's interim reading for Alex (2026-11-20, not a
//! ruling; the same as B26's for "them"): the card a character is shifted onto doesn't leave play
//! (decision 21; 8.10.5), and the stack is still "this character" (reading (a)). This engine reads
//! it so already (`live_src` keeps the slot's `Perm::seq` through a Shift); these tests pin it. The
//! Python engine read (b) in its `live_source` reads until the same unit (rules_tests/
//! test_b29_this_character_stack.py).
//!
//! Cards (current text, rule 1.1.5, data/allCards.json):
//! - Meeko - Skittish Scrounger, BOTTOMLESS PIT: "At the end of your turn, if this character is
//!   exerted, choose and discard a card or banish him."
//! - Rapunzel & Flynn Rider - Unlikely Pair, FRESH START: "During your turn, whenever you discard a
//!   character card, you may play that character from your discard. (You pay all costs.)"
//! - Pocahontas & Meeko - Adventurous Friends: "Shift 2 ⬡ (You may pay 2 ⬡ to play this on top of
//!   one of your characters named Pocahontas or Meeko.)"
//!
//! Rules (references/rules-2026-10.txt): both BOTTOMLESS PITs wait in the bag at the end of the turn
//! and their player orders them (7.7.3.1, 7.7.4.2); FRESH START triggers while the first resolves
//! and waits too (7.7.5). A shifted character put on top of an exerted card enters play exerted
//! (8.10.2). When the stack leaves play, all its cards go to the same zone (8.10.7, 5.1.1.7). A card
//! that leaves play is a new card (7.1.6): only a Shift onto it keeps it "this character".

use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn legal(g: &Game) -> Vec<Move> {
    g.legal().as_slice().to_vec()
}

/// Apply `m` once it is checked to be legal (`Game::apply` doesn't check).
fn step(g: &mut Game, m: Move) {
    let moves = legal(g);
    assert!(moves.contains(&m), "{m:?} isn't legal here: {moves:?}");
    g.apply(m);
}

fn names(g: &Game, zone: &str) -> Vec<String> {
    let mut v: Vec<String> =
        g.summary()["players"][0][zone].as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect();
    v.sort();
    v
}

const MEEKO: &str = "Meeko - Skittish Scrounger";
const PM: &str = "Pocahontas & Meeko - Adventurous Friends";

/// Two exerted Meeko - Skittish Scrounger and Rapunzel & Flynn Rider - Unlikely Pair in play for
/// player 0, Pocahontas & Meeko (hand index 0) and Hen Wen's Visions in hand, 2 ink. The turn ends:
/// both BOTTOMLESS PITs wait in the bag. Returns the game and the two Meekos' places in play.
fn meeko_end_of_turn() -> (Game, u8, u8) {
    let db = db();
    let meeko = card(&db, MEEKO);
    let pm = card(&db, PM);
    let filler = card(&db, "Hen Wen's Visions");
    let deck = vec![filler; 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[pm, filler], &[]], 0);
    g.test_ink(0, 2);
    let m1 = g.test_spawn(0, meeko, true, false).unwrap();
    let m2 = g.test_spawn(0, meeko, true, false).unwrap();
    g.test_spawn(0, card(&db, "Rapunzel & Flynn Rider - Unlikely Pair"), false, false).unwrap();
    assert_eq!(g.hand_card(0, 0), pm);
    g.apply(Move::EndTurn);
    assert_eq!((g.to_move(), legal(&g)), (0, vec![Move::Choose(0), Move::Choose(1)]), "both BOTTOMLESS PITs wait in the bag");
    (g, m1, m2)
}

/// The first BOTTOMLESS PIT (the first Meeko's) discards Pocahontas & Meeko; FRESH START, accepted,
/// plays it from the discard with Shift onto the Meeko in place `onto`. Returns the game as the
/// second BOTTOMLESS PIT resolves.
fn after_fresh_start(onto: u16) -> (Game, u8, u8) {
    let (mut g, m1, m2) = meeko_end_of_turn();
    step(&mut g, Move::Choose(0));
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1), Move::Decline], "the first Meeko's BOTTOMLESS PIT: discard or banish");
    step(&mut g, Move::Choose(0));
    assert!(g.test_in_play(m1), "the first Meeko discarded instead of being banished");
    assert_eq!(names(&g, "discard"), vec![PM.to_string()]);
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1)], "the second BOTTOMLESS PIT and FRESH START wait");
    step(&mut g, Move::Choose(1));
    assert_eq!(legal(&g), vec![Move::Choose(1), Move::Decline], "FRESH START's \"may\"");
    step(&mut g, Move::Choose(1));
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1)], "Shift onto either Meeko (2 ⬡)");
    step(&mut g, Move::Choose(onto));
    (g, m1, m2)
}

/// FRESH START shifts Pocahontas & Meeko onto the second Meeko while his BOTTOMLESS PIT waits. It
/// enters exerted (8.10.2). "This character" is the stack (B29, reading (a)), which is exerted, so
/// BOTTOMLESS PIT offers to discard Hen Wen's Visions or banish him; banishing him puts the whole
/// stack into the discard (8.10.7). Python found its "if" false and did nothing.
#[test]
fn meeko_bottomless_pit_after_fresh_start_shifted_onto_him_offers_discard_or_banish_the_stack() {
    let (mut g, m1, m2) = after_fresh_start(1);
    let db = db();
    assert_eq!(g.test_card_at(m2), Some(card(&db, PM)), "Pocahontas & Meeko is on the second Meeko");
    assert!(g.test_exerted(m2), "it entered play exerted, as the card it was put on was (8.10.2)");
    assert_eq!(
        legal(&g),
        vec![Move::Choose(0), Move::Decline],
        "BOTTOMLESS PIT (Meeko - Skittish Scrounger) after a Shift onto him: \"this character\" is the exerted \
         stack, so it offers to discard a card or banish him"
    );
    step(&mut g, Move::Decline);
    assert!(g.is_settled() || g.to_move() == 1);
    assert!(!g.test_in_play(m2), "the stack was banished");
    assert!(g.test_in_play(m1), "the first Meeko stays");
    assert_eq!(names(&g, "discard"), vec![MEEKO.to_string(), PM.to_string()], "both cards of the stack went to the discard");
}

/// Control: FRESH START shifts onto the first Meeko instead, so the second is untouched and his
/// BOTTOMLESS PIT offers the same choice on him alone. Both readings agree here.
#[test]
fn control_a_shift_onto_the_other_meeko_leaves_his_choice_as_it_was() {
    let (mut g, m1, m2) = after_fresh_start(0);
    let db = db();
    assert_eq!(g.test_card_at(m1), Some(card(&db, PM)));
    assert_eq!(g.test_card_at(m2), Some(card(&db, MEEKO)));
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Decline]);
    step(&mut g, Move::Decline);
    assert!(!g.test_in_play(m2) && g.test_in_play(m1), "only the second Meeko was banished");
}

/// Control: the second Meeko leaves play while his BOTTOMLESS PIT waits (constructed). He is a new
/// card in the discard (7.1.6), not an exerted character in play, so its "if" is false and it
/// resolves with no effect: after the first Meeko's choice nothing more is asked, and the turn
/// passes to player 1.
#[test]
fn control_meeko_gone_his_bottomless_pit_does_nothing() {
    let (mut g, m1, m2) = meeko_end_of_turn();
    g.test_banish(m2);
    step(&mut g, Move::Choose(0));
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1), Move::Decline], "the first Meeko's BOTTOMLESS PIT");
    step(&mut g, Move::Choose(1));
    assert!(g.test_in_play(m1));
    assert!(
        g.is_settled() && g.active() == 1 && g.to_move() == 1,
        "the second Meeko left play: his BOTTOMLESS PIT asks nothing and the turn passes to player 1 \
         (settled {}, active {}, to move {}, offered {:?})",
        g.is_settled(),
        g.active(),
        g.to_move(),
        legal(&g)
    );
    assert_eq!(names(&g, "discard"), vec!["Hen Wen's Visions".to_string(), MEEKO.to_string()]);
}
