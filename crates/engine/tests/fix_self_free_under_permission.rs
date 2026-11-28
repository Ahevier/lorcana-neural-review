//! Unit self_free_under_permission (N2, found in passing): a card's own "play this for free" rule
//! is offered when a permission lets the card be played from the discard or from under an item.
//!
//! Cards (rule 1.2.1):
//! - Hand-in-the-Box - Sid's Toy, SPRING-LOADED: "You may put a Toy character card from your
//!   discard on the bottom of your deck to play this character for free."
//! - Pudge - Controls the Weather, GOOD FRIEND: "If you have a character named Lilo in play, you can
//!   play this character for free."
//! - The Horned King - Merciless Master, CAULDRON'S POWER: "While this character is exerted, you may
//!   play characters from your discard. If you do, they enter play exerted. (You pay all costs.)"
//!   Remember Me ("For the rest of this turn, you may play characters from your discard. If you do,
//!   they enter play exerted and you can't play characters with the same name as characters you
//!   played this way this turn.") and The Black Cauldron's RISE AND JOIN ME! ("This turn, you may
//!   play characters from under this item.") are the same kind of permission.
//!
//! Rules references are to references/rules-2026-10.txt. A permission changes only where a card can
//! be played from (1.2.1; 4.3.2 otherwise limits it to the hand). The card is announced and revealed
//! from that zone (4.3.2.1), then its player announces how to play it, "whether for its ink cost or
//! an alternate cost" (4.3.2.2, 1.5.5), and "An ability or effect that allows a player to play a card
//! 'for free' is an alternate cost" (1.5.5.3): SPRING-LOADED and GOOD FRIEND are both. CAULDRON'S
//! POWER's "(You pay all costs.)" is reminder text, "only a memory aid" (1.1.7); none of these
//! permissions plays "for free" (6.1.7). A cost must be paid in full (1.5.3), so SPRING-LOADED is
//! offered only with a Toy character card in the discard to put on the bottom of the deck. Rust
//! offered only paid casts and Shifts under a permission (lab_reveal.rs `plays_as_from_hand`);
//! Python offers both rules (play_rules.py `_card_self_free_options`).
//!
//! Current behaviour, not a rules result: played from the discard, Hand-in-the-Box's own card (a Toy
//! character card in the discard) isn't offered as the card that pays its SPRING-LOADED cost. That
//! is the task file's reading and Python's (`c.instance!=cid.instance`). Whether the card being
//! played can pay part of its own alternate cost is open question OQ-11 (r10/open-questions.md);
//! the assertions that depend on it say so.
//!
//! The control on "for free" (6.1.7: "the player ignores all costs and can't choose to play that
//! card by paying any other alternate cost") uses Lilo - Rock Star's I'LL COUNT YOU IN, a play
//! instruction (no Core permission plays "for free"); it holds before and after this unit.

use lorcana_engine::*;
use serde_json::Value;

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

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn names(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

fn board_has(g: &Game, p: usize, prefix: &str) -> bool {
    names(&player(g, p)["board"]).iter().any(|b| b.starts_with(prefix))
}

/// The moves that play a card from another zone than the hand (1 the discard, 2 under an item).
fn plays_from(g: &Game, zone: u8) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::PlayRule { zone: z, .. } if *z == zone)).collect()
}

/// Those that play `card` (any copy), split into the ones using one of the card's own play rules
/// (`cost` other than 255) and the paid ones (`cost` 255).
fn plays_of(g: &Game, zone: u8, card: u16) -> (Vec<Move>, Vec<Move>) {
    plays_from(g, zone)
        .into_iter()
        .filter(|m| matches!(m, Move::PlayRule { zone, index, perm, .. } if g.play_rule_card(0, *zone, *index, *perm) == Some(card)))
        .partition(|m| matches!(m, Move::PlayRule { cost, .. } if *cost != 255))
}

/// The discard card a SPRING-LOADED move puts on the bottom of the deck (its `cost`).
fn cost_card(g: &Game, m: Move) -> u16 {
    match m {
        Move::PlayRule { cost, .. } if cost < 0x80 => g.zone_card(0, 1, cost).expect("a discard card"),
        other => panic!("not a move paying with a discard card: {other:?}"),
    }
}

/// The last `n` cards of player 0's deck, top to bottom.
fn deck_bottom(g: &Game, n: usize) -> Vec<String> {
    let deck = names(&player(g, 0)["deck"]);
    deck[deck.len() - n..].to_vec()
}

fn sorted(mut v: Vec<&str>) -> Vec<String> {
    v.sort();
    v.into_iter().map(String::from).collect()
}

/// Hand-in-the-Box - Sid's Toy in the discard with The Horned King - Merciless Master exerted
/// (CAULDRON'S POWER) and no ink: SPRING-LOADED is offered from the discard (rules 1.2.1, 4.3.2.1,
/// 4.3.2.2, 1.5.5.3), one move per Toy character card that can pay (1.5.3): Woody - Waiting for a
/// Friend and Rex - Protective Dinosaur, not Mickey Mouse - True Friend (not a Toy) or the action
/// (not a character card). Each enters play exerted ("they enter play exerted"). Hand-in-the-Box's
/// own card isn't offered as the payment: current behaviour (OQ-11), not a rules result. Paying with
/// Rex: Rex goes to the bottom of the deck, Hand-in-the-Box is played for free, exerted.
#[test]
fn hand_in_the_box_spring_loaded_from_the_discard_under_the_horned_king() {
    let db = db();
    let jack = card(&db, "Hand-in-the-Box - Sid's Toy");
    let king = card(&db, "The Horned King - Merciless Master");
    let rex = card(&db, "Rex - Protective Dinosaur");
    let woody = card(&db, "Woody - Waiting for a Friend");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let action = card(&db, "Hen Wen's Visions");
    let deck = deck_of(action);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let k = g.test_spawn(0, king, true, false).unwrap();
    // The discard by index: 0 Mickey, 1 Hand-in-the-Box, 2 Woody, 3 the action, 4 Rex.
    for c in [mickey, jack, woody, action, rex] {
        g.test_discard(0, c);
    }
    let (free, paid) = plays_of(&g, 1, jack);
    assert!(paid.is_empty(), "no ink for its ink cost: {paid:?}");
    for m in &free {
        assert!(
            matches!(*m, Move::PlayRule { zone: 1, index: 1, how: How::Cast { exerted: true }, perm, cost } if perm == k && cost < 0x80),
            "SPRING-LOADED from the discard through the Horned King, entering exerted: {m:?}"
        );
    }
    let payers: Vec<u16> = free.iter().map(|m| cost_card(&g, *m)).collect();
    assert_eq!(payers, vec![woody, rex], "one move per Toy character card in the discard: {free:?}");
    assert!(
        !free.iter().any(|m| matches!(*m, Move::PlayRule { cost: 1, .. })),
        "current behaviour (open question OQ-11, not a rules result): its own card doesn't pay"
    );
    let m = free[1];
    assert!(g.legal().as_slice().contains(&m), "legal before it is applied");
    assert_eq!((g.active(), g.to_move()), (0, 0));
    g.apply(m);
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Hand-in-the-Box - Sid's Toy|X|new|dmg0"), "played, exerted: {:?}", p0["board"]);
    assert!(g.test_exerted(k), "the Horned King stays exerted");
    assert_eq!(p0["ready_ink"], 0, "for free");
    assert_eq!(deck_bottom(&g, 1), vec!["Rex - Protective Dinosaur"], "Rex on the bottom of the deck");
    assert_eq!(names(&p0["deck"]).len(), 41);
    assert_eq!(
        names(&p0["discard"]),
        sorted(vec!["Mickey Mouse - True Friend", "Woody - Waiting for a Friend", "Hen Wen's Visions"]),
        "Hand-in-the-Box and Rex left the discard"
    );
}

/// The controls on SPRING-LOADED from the discard (rule 1.5.3: "If a card's cost can't be paid in
/// its entirety, then the card can't be played."), The Horned King - Merciless Master exerted and 2
/// ink. With no other Toy character card in the discard, SPRING-LOADED isn't offered (its own card
/// not counted: current behaviour, OQ-11) and the ink cost is, paid in ink. With Rex - Protective
/// Dinosaur in the discard both are offered (4.3.2.2: the player chooses); paying the ink leaves Rex
/// in the discard, SPRING-LOADED leaves the ink.
#[test]
fn hand_in_the_box_spring_loaded_needs_another_toy_character_card() {
    let db = db();
    let jack = card(&db, "Hand-in-the-Box - Sid's Toy");
    let king = card(&db, "The Horned King - Merciless Master");
    let rex = card(&db, "Rex - Protective Dinosaur");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let action = card(&db, "Hen Wen's Visions");
    let deck = deck_of(action);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let k = g.test_spawn(0, king, true, false).unwrap();
    for c in [jack, mickey, action] {
        g.test_discard(0, c);
    }
    g.test_ink(0, 2);
    let (free, paid) = plays_of(&g, 1, jack);
    assert!(
        free.is_empty(),
        "no other Toy character card: SPRING-LOADED can't be paid (current behaviour, OQ-11: its own card isn't counted): {free:?}"
    );
    assert!(
        matches!(paid[..], [Move::PlayRule { zone: 1, index: 0, how: How::Cast { exerted: true }, perm, cost: 255 }] if perm == k),
        "its ink cost: {paid:?}"
    );
    g.test_discard(0, rex);
    let (free, paid) = plays_of(&g, 1, jack);
    assert_eq!(paid.len(), 1, "{paid:?}");
    assert!(
        matches!(free[..], [Move::PlayRule { zone: 1, index: 0, how: How::Cast { exerted: true }, perm, cost: 3 }] if perm == k),
        "SPRING-LOADED paid with Rex (index 3): {free:?}"
    );
    assert_eq!(cost_card(&g, free[0]), rex);
    let mut h = g.clone();
    assert!(h.legal().as_slice().contains(&paid[0]));
    h.apply(paid[0]);
    settle(&mut h);
    let p0 = player(&h, 0);
    assert!(board_has(&h, 0, "Hand-in-the-Box - Sid's Toy|X|new"), "{:?}", p0["board"]);
    assert_eq!(p0["ready_ink"], 0, "2 ⬡ paid");
    assert!(names(&p0["discard"]).contains(&"Rex - Protective Dinosaur".to_string()), "Rex stays in the discard");
    assert_eq!(names(&p0["deck"]).len(), 40);
    assert!(g.legal().as_slice().contains(&free[0]));
    g.apply(free[0]);
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Hand-in-the-Box - Sid's Toy|X|new"), "{:?}", p0["board"]);
    assert_eq!(p0["ready_ink"], 2, "for free");
    assert_eq!(deck_bottom(&g, 1), vec!["Rex - Protective Dinosaur"]);
    assert_eq!(names(&p0["discard"]), sorted(vec!["Mickey Mouse - True Friend", "Hen Wen's Visions"]));
}

/// Remember Me's permission (a permission of the turn, not of a card in play) with two copies of
/// Hand-in-the-Box - Sid's Toy, Rex - Protective Dinosaur and Mickey Mouse - True Friend in the
/// discard and 1 ink left after Remember Me: SPRING-LOADED for each copy, paid by Rex or by the other
/// copy (a Toy character card that isn't the card being played), never by the copy itself (current
/// behaviour, OQ-11). Played with Rex, the copy enters play exerted, and "you can't play characters
/// with the same name as characters you played this way this turn" then holds for the other copy:
/// with Woody - Waiting for a Friend added to the discard it could pay SPRING-LOADED, but the copy
/// isn't offered, while Woody itself (cost 1) still is.
#[test]
fn hand_in_the_box_spring_loaded_from_the_discard_under_remember_me() {
    let db = db();
    let jack = card(&db, "Hand-in-the-Box - Sid's Toy");
    let remember = card(&db, "Remember Me");
    let rex = card(&db, "Rex - Protective Dinosaur");
    let woody = card(&db, "Woody - Waiting for a Friend");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let action = card(&db, "Hen Wen's Visions");
    let deck = deck_of(action);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[remember], &[]], 0);
    // The discard by index: 0 Hand-in-the-Box, 1 Rex, 2 Hand-in-the-Box, 3 Mickey.
    for c in [jack, rex, jack, mickey] {
        g.test_discard(0, c);
    }
    g.test_ink(0, 7);
    assert!(plays_from(&g, 1).is_empty(), "no permission yet");
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    settle(&mut g);
    let (free, paid) = plays_of(&g, 1, jack);
    assert!(paid.is_empty(), "1 ink left, its ink cost is 2: {paid:?}");
    let offered: Vec<(u8, u16)> = free
        .iter()
        .map(|m| match *m {
            Move::PlayRule { zone: 1, index, how: How::Cast { exerted: true }, perm, cost } if perm & 0xC0 == 0x40 && cost < 0x80 => {
                (index, cost_card(&g, *m))
            }
            other => panic!("not SPRING-LOADED through Remember Me, entering exerted: {other:?}"),
        })
        .collect();
    assert_eq!(
        offered,
        vec![(0, rex), (0, jack), (2, jack), (2, rex)],
        "each copy, paid by Rex or by the other copy (current behaviour, OQ-11: never by itself): {free:?}"
    );
    assert!(!free.iter().any(|m| matches!(*m, Move::PlayRule { index: 0, cost: 0, .. } | Move::PlayRule { index: 2, cost: 2, .. })));
    let m = free[0];
    assert!(g.legal().as_slice().contains(&m));
    g.apply(m);
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Hand-in-the-Box - Sid's Toy|X|new"), "{:?}", p0["board"]);
    assert_eq!(p0["ready_ink"], 1, "6 ⬡ for Remember Me, nothing for Hand-in-the-Box");
    assert_eq!(deck_bottom(&g, 1), vec!["Rex - Protective Dinosaur"]);
    assert_eq!(
        names(&p0["discard"]),
        sorted(vec!["Hand-in-the-Box - Sid's Toy", "Mickey Mouse - True Friend", "Remember Me"]),
        "the copy played and Rex left the discard; the resolved song is there"
    );
    g.test_discard(0, woody);
    let (free, paid) = plays_of(&g, 1, jack);
    assert!(free.is_empty() && paid.is_empty(), "the name Hand-in-the-Box is locked for the turn: {free:?} {paid:?}");
    let (_, woody_paid) = plays_of(&g, 1, woody);
    assert_eq!(woody_paid.len(), 1, "the permission still lets Woody be played: {:?}", plays_from(&g, 1));
}

/// The Black Cauldron's RISE AND JOIN ME! with Hand-in-the-Box - Sid's Toy under it (THE CAULDRON
/// CALLS put it there faceup) and no ink left: SPRING-LOADED is offered from under the item, paid by
/// any Toy character card in the discard, another copy of Hand-in-the-Box too (the card being played
/// isn't in the discard). This permission doesn't exert: it enters play ready. Paid with Rex -
/// Protective Dinosaur: Rex goes to the bottom of the deck, the item has nothing under it.
#[test]
fn hand_in_the_box_spring_loaded_from_under_the_black_cauldron() {
    let db = db();
    let jack = card(&db, "Hand-in-the-Box - Sid's Toy");
    let cauldron = card(&db, "The Black Cauldron");
    let rex = card(&db, "Rex - Protective Dinosaur");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let c = g.test_spawn(0, cauldron, false, false).unwrap();
    g.test_discard(0, jack);
    g.test_ink(0, 2);
    let activations = |g: &Game| -> Vec<Move> {
        g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot, .. } if *slot == c)).collect()
    };
    g.apply(activations(&g)[0]);
    settle(&mut g);
    assert!(board_has(&g, 0, "The Black Cauldron|X|-|dmg0|at:-|under1|"), "{:?}", player(&g, 0)["board"]);
    // The discard by index: 0 Rex, 1 another Hand-in-the-Box, 2 Mickey.
    for x in [rex, jack, mickey] {
        g.test_discard(0, x);
    }
    g.test_ready(c);
    g.apply(activations(&g)[1]);
    settle(&mut g);
    let (free, paid) = plays_of(&g, 2, jack);
    assert!(paid.is_empty(), "no ink left: {paid:?}");
    for m in &free {
        assert!(
            matches!(*m, Move::PlayRule { zone: 2, index: 0, how: How::Cast { exerted: false }, perm, cost } if perm & 0xC0 == 0x40 && cost < 0x80),
            "SPRING-LOADED from under the item, entering ready: {m:?}"
        );
    }
    let payers: Vec<u16> = free.iter().map(|m| cost_card(&g, *m)).collect();
    assert_eq!(payers, vec![rex, jack], "Rex and the copy in the discard: {free:?}");
    let m = free[0];
    assert!(g.legal().as_slice().contains(&m));
    g.apply(m);
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Hand-in-the-Box - Sid's Toy|R|new"), "played from under the item, ready: {:?}", p0["board"]);
    assert!(board_has(&g, 0, "The Black Cauldron|X|-|dmg0|at:-|under0|"), "{:?}", p0["board"]);
    assert_eq!(p0["ready_ink"], 0);
    assert_eq!(deck_bottom(&g, 1), vec!["Rex - Protective Dinosaur"]);
    assert_eq!(names(&p0["discard"]), sorted(vec!["Hand-in-the-Box - Sid's Toy", "Mickey Mouse - True Friend"]));
}

/// Pudge - Controls the Weather in the discard with The Horned King - Merciless Master exerted and
/// no ink: nothing is offered without a character named Lilo in play (GOOD FRIEND's condition; no
/// ink for its cost). With Lilo - Snow Artist in play, GOOD FRIEND is offered from the discard
/// (rules 1.5.5.3, 4.3.2.2): Pudge is played for free and enters play exerted (CAULDRON'S POWER).
#[test]
fn pudge_good_friend_from_the_discard_under_the_horned_king() {
    let db = db();
    let pudge = card(&db, "Pudge - Controls the Weather");
    let king = card(&db, "The Horned King - Merciless Master");
    let lilo = card(&db, "Lilo - Snow Artist");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let k = g.test_spawn(0, king, true, false).unwrap();
    g.test_discard(0, pudge);
    assert!(plays_from(&g, 1).is_empty(), "no Lilo and no ink: {:?}", plays_from(&g, 1));
    g.test_spawn(0, lilo, false, false).unwrap();
    let (free, paid) = plays_of(&g, 1, pudge);
    assert!(paid.is_empty(), "{paid:?}");
    assert!(
        matches!(free[..], [Move::PlayRule { zone: 1, index: 0, how: How::Cast { exerted: true }, perm, cost }] if perm == k && cost != 255 && cost & 0x80 != 0),
        "GOOD FRIEND through the Horned King (its rule named in `cost`), entering exerted: {free:?}"
    );
    assert!(g.legal().as_slice().contains(&free[0]));
    g.apply(free[0]);
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Pudge - Controls the Weather|X|new"), "{:?}", p0["board"]);
    assert_eq!(p0["ready_ink"], 0, "for free");
    assert!(names(&p0["discard"]).is_empty());
    assert_eq!(names(&p0["deck"]).len(), 40, "nothing else moved");
}

/// Control (rule 6.1.7): Lilo - Rock Star, I'LL COUNT YOU IN: "Whenever this character quests, you
/// may play a character with cost 2 or less from your discard for free." With Hand-in-the-Box -
/// Sid's Toy and Babyhead - Leader of Sid's Toys (a Toy character card, cost 4) in the discard, every
/// way to finish the quest leaves Babyhead in the discard and the deck as it was: a play "for free"
/// ignores all costs and allows no other alternate cost, so SPRING-LOADED isn't a choice. Holds
/// before and after this unit (a control).
#[test]
fn hand_in_the_box_played_for_free_by_lilo_rock_star_pays_no_toy() {
    let db = db();
    let jack = card(&db, "Hand-in-the-Box - Sid's Toy");
    let rock = card(&db, "Lilo - Rock Star");
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let l = g.test_spawn(0, rock, false, false).unwrap();
    for c in [jack, babyhead] {
        g.test_discard(0, c);
    }
    assert!(g.legal().as_slice().contains(&Move::Quest(l)));
    g.apply(Move::Quest(l));
    // Every way to finish the quest.
    let mut ends: Vec<Game> = Vec::new();
    let mut open = vec![g.clone()];
    while let Some(h) = open.pop() {
        if h.is_settled() {
            ends.push(h);
            continue;
        }
        assert!(open.len() + ends.len() < 64, "too many ways");
        for m in h.legal().as_slice() {
            let mut n = h.clone();
            n.apply(*m);
            open.push(n);
        }
    }
    let mut played = 0;
    for h in &ends {
        let p0 = player(h, 0);
        assert!(names(&p0["discard"]).contains(&"Babyhead - Leader of Sid's Toys".to_string()), "Babyhead stays: {p0:?}");
        assert_eq!(names(&p0["deck"]), vec!["Hen Wen's Visions".to_string(); 40], "nothing put on the bottom: {p0:?}");
        assert_eq!(p0["ready_ink"], 0);
        if board_has(h, 0, "Hand-in-the-Box - Sid's Toy") {
            played += 1;
        }
    }
    assert!(played >= 1, "Hand-in-the-Box can be played for free: {} ends", ends.len());
}
