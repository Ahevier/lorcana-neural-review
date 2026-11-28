//! Port unit A43 (known issue A43): an "if" about the card an ability handled is checked before its
//! "may". Rule 6.7.2.1: "if the effect includes a secondary “if” condition, make any choices
//! required by the secondary “if” condition and check if the condition is true or false (see 6.2.4).
//! If that condition is false, the effect resolves with no effect. Otherwise, proceed to the next
//! step." The "may" (6.1.4) is made in step 6.7.2.3, so a false "if" means it is never offered
//! (6.1.16.2: "While the checked condition is false, the effect doesn’t apply"; 6.2.4: "If the
//! condition is false, the ability resolves with no effect"). Rule 6.2.5 makes the second sentence
//! of Widow Tweed and Tiana an effect of its own, so its "if" is checked after the first sentence's
//! return or discard. play_rules.py compiles these "If [those cards are X], you may play them"
//! sentences into a play instruction bound to the cards an earlier part handled, whose filter is
//! the "if"; both engines offered the "may" first and only then found nothing to play. Rules
//! references are to references/rules-2026-10.txt; card text is the cards' current text (1.1.5).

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

fn board_has(g: &Game, p: usize, prefix: &str) -> bool {
    names(&player(g, p)["board"]).iter().any(|b| b.starts_with(prefix))
}

/// A "may" (Pending::YesNo) is offered: "no" is a legal move.
fn may_offered(g: &Game) -> bool {
    g.legal().as_slice().contains(&Move::Decline)
}

/// Rule 6.7.2.1 on an "if" before a "may" inside the program (the `optional` op, `lab_step`):
/// - Widow Tweed - Kindly Soul, I'VE GOT YOU: "When you play this character, return a character card
///   from your discard to your hand. If that character is named Tod, you may play him for free."
///   Abuelita - Loving Grandmother returned, or nothing returned (an empty discard): "that
///   character" is not named Tod, so there is no "may", and the Tod - All Alone already in the hand
///   isn't played.
/// - Tiana - Party Hostess, IDEAL VENUE: "When you play this character, you may draw 2 cards, then
///   choose and discard a card. If you discarded a location card this way, you may play it from your
///   discard for free." The first "may" declined (nothing discarded), or a character discarded: no
///   second "may".
/// When You Need Help, Just Call ("If an opponent has more characters in play than you, you may play
/// a character with cost 4 or less for free.") is the control: main already checks its condition
/// first (2 characters against 2: nothing to choose; 1 against 2: the "may").
#[test]
fn cc2_an_if_is_checked_before_its_may_is_offered() {
    let db = db();
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let abuelita = card(&db, "Abuelita - Loving Grandmother");

    // When You Need Help, Just Call: 2 characters against 2, then 1 against 2.
    let song = card(&db, "When You Need Help, Just Call");
    let koslov = card(&db, "Koslov - Imposing Enforcer");
    let woody = card(&db, "Woody - Waiting for a Friend");
    for (mine, offered) in [(2, false), (1, true)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song, koslov], &[]], 0);
        let singer = g.test_spawn(0, abuelita, false, false).unwrap();
        if mine == 2 {
            g.test_spawn(0, woody, false, false).unwrap();
        }
        g.test_spawn(1, abuelita, false, false).unwrap();
        g.test_spawn(1, woody, false, false).unwrap();
        g.apply(Move::Play { hand: 0, how: How::Sing { a: singer, b: 255, c: 255 } });
        assert_eq!(may_offered(&g), offered, "When You Need Help with {mine} characters against 2");
        assert_eq!(g.is_settled(), !offered);
    }

    // Widow Tweed returns Abuelita: no "may", and the Tod already in the hand isn't played.
    let tweed = card(&db, "Widow Tweed - Kindly Soul");
    let tod = card(&db, "Tod - All Alone");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tweed, tod], &[]], 0);
    g.test_ink(0, 6);
    g.test_discard(0, abuelita);
    play(&mut g, tweed);
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0)], "the return is mandatory");
    g.apply(Move::Choose(0));
    assert!(!may_offered(&g), "Widow Tweed returned Abuelita, not named Tod: no may (6.7.2.1)");
    assert!(g.is_settled(), "Widow Tweed returned Abuelita: the ability is over");
    let hand = names(&player(&g, 0)["hand"]);
    assert_eq!(hand, vec!["Abuelita - Loving Grandmother".to_string(), "Tod - All Alone".to_string()]);

    // Widow Tweed with nothing to return: "that character" is no card, so no "may" either.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tweed, tod], &[]], 0);
    g.test_ink(0, 6);
    play(&mut g, tweed);
    for _ in 0..8 {
        if g.is_settled() || may_offered(&g) {
            break;
        }
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    assert!(!may_offered(&g), "Widow Tweed returned nothing: no may (6.7.2.1)");
    assert!(g.is_settled());
    assert_eq!(names(&player(&g, 0)["hand"]), vec!["Tod - All Alone".to_string()]);

    // Tiana - Party Hostess: the draw-and-discard declined, then a character discarded.
    let tiana = card(&db, "Tiana - Party Hostess");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tiana], &[]], 0);
    g.test_ink(0, 7);
    play(&mut g, tiana);
    assert!(may_offered(&g), "you may draw 2 cards, then choose and discard a card");
    g.apply(Move::Decline);
    assert!(!may_offered(&g), "Tiana discarded nothing: no second may (6.7.2.1)");
    assert!(g.is_settled(), "Tiana discarded nothing: the ability is over");
    let mut top = vec![abuelita, abuelita];
    top.extend(deck_of(filler));
    let mut g = Game::from_setup(db.clone(), [&top, &deck], [&[tiana], &[]], 0);
    g.test_ink(0, 7);
    play(&mut g, tiana);
    g.apply(Move::Choose(1));
    let a = (0..2).find(|i| g.hand_card(0, *i) == abuelita).expect("Abuelita drawn");
    g.apply(Move::Choose(a as u16));
    assert!(!may_offered(&g), "Tiana discarded a character, not a location: no second may (6.7.2.1)");
    assert!(g.is_settled(), "Tiana discarded a character: the ability is over");
}

/// Rule 6.2.4 / 6.7.2.1 on a triggered ability whose own "may" is its first choice (the trigger-level
/// "may", `eff.optional`, asked in `begin_lab_from`): Sulley & Boo - Scare Buddies, THE POWER OF
/// FRIENDSHIP: "When this character is banished, if any of the cards that were under them are
/// character cards, you may play those characters from your discard for free." Banished by Dragon
/// Fire ("Banish chosen character.") with nothing under them, or only an action (Dragon Fire): the
/// "if" is false, the ability resolves with no effect and nothing is asked. Abuelita - Loving
/// Grandmother under them: the "may" is offered. (On the branch this case sat inside
/// `cc2_an_if_is_checked_before_its_may_is_offered`; it is its own test here because its "if" is the
/// ability's condition, not an `optional` op's.)
#[test]
fn cc2_sulley_and_boo_check_their_if_before_their_may() {
    let db = db();
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let abuelita = card(&db, "Abuelita - Loving Grandmother");
    let sb = card(&db, "Sulley & Boo - Scare Buddies");
    let fire = card(&db, "Dragon Fire");
    for (under, offered) in [(None, false), (Some(fire), false), (Some(abuelita), true)] {
        let mut d0 = Vec::new();
        d0.extend(under);
        d0.extend(deck_of(filler));
        let mut g = Game::from_setup(db.clone(), [&d0, &deck], [&[fire], &[]], 0);
        g.test_ink(0, 5);
        let s = g.test_spawn(0, sb, false, false).unwrap();
        if under.is_some() {
            g.test_put_under(s, 1);
        }
        play(&mut g, fire);
        g.apply(Move::Choose(s as u16));
        assert!(!g.test_in_play(s));
        let what = under.map(|c| db.cards[c as usize].full_name.clone());
        assert_eq!(may_offered(&g), offered, "Sulley & Boo banished with {what:?} under them");
        if !offered {
            assert!(g.is_settled(), "Sulley & Boo with {what:?} under them: the ability resolves with no effect");
        }
    }
}

/// "You may play him" / "play it" is the card the ability returned or discarded (6.1.11; 6.1.11.1:
/// only "that" card, "even if there are other cards whose full name matches"; Python
/// `exact_instance(s)`), not any matching card in that zone. Widow Tweed - Kindly Soul returning
/// Tod - Nimble Fox plays him, not the Tod - All Alone already in the hand; Tod & Copper - Best of
/// Friends is named Tod too (5.2.6.1); Tiana - Party Hostess plays the Hidden Cove - Tranquil Haven
/// she discarded, not the Zootopia - Tundratown that was in the discard before. (A guard: main
/// already plays only the card handled (`pr_exact_ok`); it must still do so once the "if" is checked.)
#[test]
fn cc2_widow_tweed_and_tiana_play_the_card_they_handled() {
    let db = db();
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);

    let tweed = card(&db, "Widow Tweed - Kindly Soul");
    let alone = card(&db, "Tod - All Alone");
    let nimble = card(&db, "Tod - Nimble Fox");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tweed, alone], &[]], 0);
    g.test_ink(0, 6);
    g.test_discard(0, nimble);
    play(&mut g, tweed);
    g.apply(Move::Choose(0));
    assert!(may_offered(&g), "named Tod: the may is offered");
    g.apply(Move::Choose(1));
    assert_eq!(g.legal().as_slice().len(), 1, "only the returned Tod");
    settle(&mut g);
    assert!(board_has(&g, 0, "Tod - Nimble Fox"));
    assert_eq!(names(&player(&g, 0)["hand"]), vec!["Tod - All Alone".to_string()]);
    // Tod & Copper - Best of Friends is named Tod too (5.2.6.1).
    let pair = card(&db, "Tod & Copper - Best of Friends");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tweed], &[]], 0);
    g.test_ink(0, 6);
    g.test_discard(0, pair);
    play(&mut g, tweed);
    g.apply(Move::Choose(0));
    assert!(may_offered(&g), "Tod & Copper is named Tod");
    g.apply(Move::Choose(1));
    settle(&mut g);
    assert!(board_has(&g, 0, "Tod & Copper"));

    let tiana = card(&db, "Tiana - Party Hostess");
    let cove = card(&db, "Hidden Cove - Tranquil Haven");
    let tundra = card(&db, "Zootopia - Tundratown");
    let mut top = vec![cove, filler];
    top.extend(deck_of(filler));
    let mut g = Game::from_setup(db.clone(), [&top, &deck], [&[tiana], &[]], 0);
    g.test_ink(0, 7);
    g.test_discard(0, tundra);
    play(&mut g, tiana);
    g.apply(Move::Choose(1));
    let c = (0..2).find(|i| g.hand_card(0, *i) == cove).expect("Hidden Cove drawn");
    g.apply(Move::Choose(c as u16));
    assert!(may_offered(&g), "a location discarded: the may is offered");
    g.apply(Move::Choose(1));
    assert_eq!(g.legal().as_slice().len(), 1, "only the discarded location");
    settle(&mut g);
    assert!(board_has(&g, 0, "Hidden Cove"));
    assert!(!board_has(&g, 0, "Zootopia"));
    assert_eq!(names(&player(&g, 0)["discard"]), vec!["Zootopia - Tundratown".to_string()]);
}

/// Sulley & Boo - Scare Buddies' "if any of the cards that were under them are character cards" is
/// checked as the ability resolves (6.2.4, 6.7.2.1), from the pile that was under them, however many
/// other piles left play with them. Raging Storm ("Banish all characters.") banishes them with 3 to
/// 10 other characters that have a card under them, on both sides (4, 5, 6 and 11 piles). (A guard:
/// main offers the "may" without reading the pile; once the "if" reads `departed_snap(source)` it must
/// still find Abuelita under them. A pile lost because another card refilled the slot is D03, not A43.)
#[test]
fn cc2_sulley_and_boo_keep_their_pile_through_a_board_wipe() {
    let db = db();
    let filler = card(&db, "Hen Wen's Visions");
    let abuelita = card(&db, "Abuelita - Loving Grandmother");
    let sb = card(&db, "Sulley & Boo - Scare Buddies");
    let storm = card(&db, "Raging Storm");
    for (mine, theirs) in [(3, 0), (4, 0), (2, 3), (6, 4)] {
        let mut d0 = vec![abuelita; 12];
        d0.extend(deck_of(filler));
        let mut d1 = vec![abuelita; 12];
        d1.extend(deck_of(filler));
        let mut g = Game::from_setup(db.clone(), [&d0, &d1], [&[storm], &[]], 0);
        g.test_ink(0, 8);
        let s = g.test_spawn(0, sb, false, false).unwrap();
        g.test_put_under(s, 1);
        for (p, n) in [(0u8, mine), (1u8, theirs)] {
            for _ in 0..n {
                let o = g.test_spawn(p, abuelita, false, false).unwrap();
                g.test_put_under(o, 1);
            }
        }
        play(&mut g, storm);
        assert!(!g.test_in_play(s));
        let piles = 1 + mine + theirs;
        // Abuelita - Loving Grandmother has no abilities: the only "may" is theirs.
        let mut offered = false;
        for _ in 0..96 {
            if g.is_settled() {
                break;
            }
            let moves = g.legal().as_slice().to_vec();
            if moves.contains(&Move::Decline) {
                assert!(!offered, "{piles} piles: one may");
                offered = true;
                assert!(moves.contains(&Move::Choose(1)), "{piles} piles: the play is free");
                g.apply(Move::Choose(1));
                continue;
            }
            g.apply(moves[0]);
        }
        assert!(g.is_settled());
        assert!(offered, "{piles} piles: an Abuelita was under them, so the may is offered");
        // Which characters it offers is the under-pile work (Python `exact_instances`); one is played.
        assert!(!names(&player(&g, 0)["board"]).is_empty(), "{piles} piles: a character is played from the discard");
    }
}
