//! Unit support_last_known (known issue A42): Support from a supporter that left play.
//!
//! Support (rule 8.13.1): "Whenever this character quests, you may add this character's ¤ to
//! another chosen character's ¤ this turn." The active player resolves their triggered abilities
//! in the order they choose (7.7.4.2), so another of the questing character's abilities can take
//! it out of play before its Support resolves. Support still resolves (the bag keeps an ability
//! whose card left play; only Vanish says otherwise, 8.14.2), and "this character's ¤" is then the
//! last known ¤ from before the card left play (6.7.7). A card that later takes the freed place
//! is a different card (7.1.6): its ¤ is never read, and it is "another" character (6.1.6).
//! Rust used to add 0 once the supporter's place was empty, or the new card's ¤ when one had taken
//! it, and never offered that new card. Rules references are to references/rules-2026-10.txt.

use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// Apply `m`, which must be offered now.
fn step(g: &mut Game, m: Move) {
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.contains(&m), "{m:?} is not offered: {moves:?}");
    g.apply(m);
}

/// Apply the only legal move while there is exactly one and the game waits on a decision (a lone
/// Decline is left to the test: it is what a choice with nothing to choose offers).
fn forced(g: &mut Game) {
    for _ in 0..16 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        if moves.len() != 1 || moves[0] == Move::Decline {
            return;
        }
        g.apply(moves[0]);
    }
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

/// Genie - Supportive Friend (3 ¤) has Support from Ranger Plane's AIR SUPPORT ("Your characters
/// gain Support."). He quests and his THREE WISHES ("Whenever this character quests, you may
/// shuffle this card into your deck to draw 3 cards.") resolves first (7.7.4.2): Support then adds
/// his last known ¤ (8.13.1, 6.7.7), so Tod - All Alone (2 ¤) has 5. Rust added 0.
#[test]
fn genie_three_wishes_first_support_adds_his_last_known_strength() {
    let db = db();
    let genie = card(&db, "Genie - Supportive Friend");
    let plane = card(&db, "Ranger Plane");
    let tod = card(&db, "Tod - All Alone");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let s = g.test_spawn(0, genie, false, false).unwrap();
    g.test_spawn(0, plane, false, false).unwrap();
    let t = g.test_spawn(0, tod, false, false).unwrap();
    g.apply(Move::Quest(s));
    // The bag holds THREE WISHES, then Support: THREE WISHES first, and yes, he shuffles himself in.
    step(&mut g, Move::Choose(0));
    step(&mut g, Move::Choose(1));
    forced(&mut g);
    assert_eq!(g.test_card_at(s), None, "Genie left play before his Support resolved");
    assert_eq!(g.hand_len(0), 3, "THREE WISHES drew 3");
    // Support: another chosen character (Tod is the only one), or nobody.
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Decline]);
    step(&mut g, Move::Choose(0));
    assert!(g.is_settled());
    assert_eq!(g.test_strength(t), 5, "Tod gets Genie's last known 3 ¤ (6.7.7)");
}

/// Kevin - Flightless Bird (1 ¤) gets +2 ¤ this turn from Eilonwy - Princess of Llyr's Support,
/// then quests with Support from Ranger Plane; his BACK TO THE NEST ("Whenever this character
/// quests, put this card on the top of your deck.") resolves first. His last known ¤ is the 3 he
/// had as he left play, modifier included (6.7.7): Tod - All Alone gets +3. Rust added 0.
#[test]
fn kevin_back_to_the_nest_first_support_adds_his_last_known_strength() {
    let db = db();
    let kevin = card(&db, "Kevin - Flightless Bird");
    let plane = card(&db, "Ranger Plane");
    let tod = card(&db, "Tod - All Alone");
    let eilonwy = card(&db, "Eilonwy - Princess of Llyr");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let k = g.test_spawn(0, kevin, false, false).unwrap();
    g.test_spawn(0, plane, false, false).unwrap();
    let t = g.test_spawn(0, tod, false, false).unwrap();
    let e = g.test_spawn(0, eilonwy, false, false).unwrap();
    // Eilonwy's printed Support (her player's only bag item): Kevin is the first other character.
    g.apply(Move::Quest(e));
    forced(&mut g);
    step(&mut g, Move::Choose(0));
    assert!(g.is_settled());
    assert_eq!(g.test_strength(k), 3, "Kevin got Eilonwy's 2 ¤ (a supporter in play, as before)");
    g.apply(Move::Quest(k));
    // The bag holds BACK TO THE NEST, then Support: BACK TO THE NEST first.
    step(&mut g, Move::Choose(0));
    forced(&mut g);
    assert_eq!(g.test_card_at(k), None, "Kevin is on top of the deck before his Support resolves");
    // Support: Tod (choice 0) or Eilonwy (choice 1), or nobody.
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Choose(1), Move::Decline]);
    step(&mut g, Move::Choose(0));
    assert!(g.is_settled());
    assert_eq!(g.test_strength(t), 5, "Tod gets Kevin's last known 3 ¤ (6.7.7)");
    assert_eq!(g.test_strength(e), 2, "Eilonwy is unchanged");
}

/// A card that takes the supporter's freed place is not the supporter (7.1.6). Cruella De Vil -
/// Judgmental Traveler (4 ¤) has Support from Ranger Plane and quests; her YOU'RE OUT OF FASHION
/// ("if you played another character this turn, you may banish chosen damaged character")
/// banishes Wreck-It Ralph - Raging Wrecker, whose WHO'S COMIN' WITH ME? ("When this character is
/// banished, banish all characters with ¤ equal to or less than the ¤ he had in play", 4 with one
/// card under him) banishes Cruella and Duke Weaselton - Surly Crook, whose APPREHENDED ("you may
/// play a character with cost 2 or less for free") plays Tod - All Alone into Cruella's place.
/// Then her Support resolves: Tod is another character (6.1.6), and gets her last known 4 ¤
/// (6.7.7), not his own 2. Rust didn't offer Tod (his place was the source's) and would have
/// added his own ¤.
#[test]
fn cruella_support_after_a_new_card_took_her_place() {
    let db = db();
    let cruella = card(&db, "Cruella De Vil - Judgmental Traveler");
    let ralph = card(&db, "Wreck-It Ralph - Raging Wrecker");
    let duke = card(&db, "Duke Weaselton - Surly Crook");
    let plane = card(&db, "Ranger Plane");
    let tod = card(&db, "Tod - All Alone");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[duke, tod], &[]], 0);
    g.test_ink(0, 3);
    let c = g.test_spawn(0, cruella, false, false).unwrap();
    let r = g.test_spawn(0, ralph, false, false).unwrap();
    g.test_spawn(0, plane, false, false).unwrap();
    g.test_put_under(r, 1);
    g.test_damage(r, 1);
    assert_eq!(g.test_strength(r), 4, "POWERED UP: +1 ¤ for the card under him");
    // Another character played this turn.
    play(&mut g, duke);
    forced(&mut g);
    assert!(g.is_settled());
    g.apply(Move::Quest(c));
    // The bag holds YOU'RE OUT OF FASHION, then Support: YOU'RE OUT OF FASHION first, yes, and
    // the only damaged character, Ralph, is banished.
    step(&mut g, Move::Choose(0));
    step(&mut g, Move::Choose(1));
    forced(&mut g);
    assert_eq!(g.test_card_at(r), None, "Ralph is banished");
    // The bag holds Support, then WHO'S COMIN' WITH ME?: Ralph's ability first.
    step(&mut g, Move::Choose(1));
    forced(&mut g);
    assert_eq!(g.test_card_at(c), None, "Cruella is banished before her Support resolves");
    // The bag holds Support, then APPREHENDED: APPREHENDED first, yes, Tod from the hand.
    step(&mut g, Move::Choose(1));
    step(&mut g, Move::Choose(1));
    forced(&mut g);
    assert_eq!(g.test_card_at(c), Some(tod), "Tod was played into Cruella's place");
    // Support: Tod is another character (6.1.6, 7.1.6), or nobody.
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Decline], "Tod is offered");
    step(&mut g, Move::Choose(0));
    assert!(g.is_settled());
    assert_eq!(g.test_strength(c), 6, "Tod gets Cruella's last known 4 ¤, not his own 2");
}

/// Control: Genie - Supportive Friend resolves his Support (from Ranger Plane) while he is still
/// in play, then declines THREE WISHES: Tod - All Alone gets his 3 ¤, as before.
#[test]
fn control_support_from_a_supporter_still_in_play() {
    let db = db();
    let genie = card(&db, "Genie - Supportive Friend");
    let plane = card(&db, "Ranger Plane");
    let tod = card(&db, "Tod - All Alone");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let s = g.test_spawn(0, genie, false, false).unwrap();
    g.test_spawn(0, plane, false, false).unwrap();
    let t = g.test_spawn(0, tod, false, false).unwrap();
    g.apply(Move::Quest(s));
    // Support first: Tod is the only other character.
    step(&mut g, Move::Choose(1));
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Decline]);
    step(&mut g, Move::Choose(0));
    // THREE WISHES: no.
    forced(&mut g);
    step(&mut g, Move::Decline);
    assert!(g.is_settled());
    assert_eq!(g.test_card_at(s), Some(genie), "Genie stayed");
    assert_eq!(g.test_strength(t), 5, "Tod gets Genie's 3 ¤");
}
