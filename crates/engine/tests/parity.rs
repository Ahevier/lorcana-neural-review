//! Differences from the Python engine (the project's reference) found by
//! planner/engine_check.py, each pinned by a test once fixed. Rules references are
//! to the pinned October 2026 comprehensive rules (references/rules-2026-10.txt).

use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn fresh(deck_card: u16) -> Game {
    let deck = vec![deck_card; 30];
    let mut g = Game::begin(db(), &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    g
}

fn activations(g: &Game, slot: u8) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot)).collect()
}

fn plays_of(g: &Game, card: u16) -> usize {
    g.legal().as_slice().iter().filter(|m| matches!(m, Move::Play { hand, .. } if g.hand_card(0, *hand) == card)).count()
}

/// Pongo - Determined Father: "Once per turn, you may pay 2 ⬡ to reveal the top card of your deck…".
/// Using this costless "once" ability is choosing to pay (8.4.1, the shape of Boost). Its first step
/// pays ⬡, so it is a cost (6.1.5) that must be paid in full (1.5.3, Alex's ink rule): with no ink it
/// isn't offered (that use would also be a declined payment, 6.1.4.1, which doesn't fully resolve,
/// 6.1.1, and could be repeated without end); with 2 ink it is, and it pays at once. Changed Nov 17
/// night in both engines (review of the B1 fix); this test used to assert that the no-op use and its
/// decline were offered.
#[test]
fn pongo_needs_the_ink_to_use_his_ability_and_pays_at_once() {
    let db = db();
    let pongo = card(&db, "Pongo - Determined Father");
    let mut g = fresh(pongo);
    g.test_ink(0, 0);
    let me = g.test_spawn(0, pongo, false, false).unwrap();
    assert!(activations(&g, me).is_empty(), "with no ink the use would change nothing");

    let mut g = fresh(pongo);
    g.test_ink(0, 2);
    let me = g.test_spawn(0, pongo, false, false).unwrap();
    let acts = activations(&g, me);
    assert_eq!(acts.len(), 1, "with 2 ink it is usable");
    g.apply(acts[0]);
    assert!(!g.legal().as_slice().contains(&Move::Decline), "using it was the choice to pay");
    assert_eq!(g.ink_ready(0), 0, "paid 2");
}

/// Rapunzel - Escaping the Tower: "Once during your turn, you may discard a card to give this character…".
/// It is an activated ability (1.6.1) whose cost is the discard (1.6.1.2). With an empty hand it
/// isn't offered: a cost must be payable in full to use the ability (1.5.2, 4.4.3.4;
/// docs/RULES-DECISIONS.md). Changed Nov 17 night in both engines.
#[test]
fn rapunzel_needs_a_card_to_use_her_ability() {
    let db = db();
    let rapunzel = card(&db, "Rapunzel - Escaping the Tower");
    let mut g = fresh(rapunzel);
    let me = g.test_spawn(0, rapunzel, false, false).unwrap();
    assert_eq!(activations(&g, me).len(), 1, "usable with cards in hand");
    g.test_empty_hand(0);
    assert_eq!(g.hand_len(0), 0);
    assert!(activations(&g, me).is_empty(), "with an empty hand the use would change nothing");
}

/// Jasmine - Fearless Princess: "Choose and discard a card — …". Here the discard is the cost (written
/// before the dash, 6.3.1), so with an empty hand the ability can't be used. Guards the fix above.
#[test]
fn jasmine_still_needs_a_card_to_discard() {
    let db = db();
    let jasmine = card(&db, "Jasmine - Fearless Princess");
    let mut g = fresh(jasmine);
    let me = g.test_spawn(0, jasmine, false, false).unwrap();
    assert!(!activations(&g, me).is_empty(), "usable with cards in hand");
    g.test_empty_hand(0);
    assert!(activations(&g, me).is_empty(), "not usable with an empty hand");
}

/// Scar - Eerily Prepared has Boost 2. Cards under a character aren't limited to 4.
#[test]
fn a_fifth_boost_is_allowed() {
    let db = db();
    let scar = card(&db, "Scar - Eerily Prepared");
    let mut g = fresh(scar);
    g.test_ink(0, 10);
    let me = g.test_spawn(0, scar, false, false).unwrap();
    g.test_put_under(me, 4);
    assert!(g.legal().as_slice().contains(&Move::Boost(me)), "Boost with 4 cards already under him");
}

/// Next Stop, Olympus: "If you have a character with 5 ¤ or more in play, you pay 2 ⬡ less to play this
/// action." Without such a character it costs 2.
#[test]
fn next_stop_olympus_discount_needs_a_strong_character() {
    let db = db();
    let next_stop = card(&db, "Next Stop, Olympus");
    let weak = db
        .cards
        .iter()
        .position(|c| c.ctype == CType::Character && c.strength > 0 && c.strength < 5 && c.full_name.starts_with("Boo - "))
        .expect("a weak character") as u16;
    let strong = db
        .cards
        .iter()
        .position(|c| c.ctype == CType::Character && c.strength >= 5 && c.full_name.starts_with("Pluto - "))
        .expect("a strong character") as u16;
    let mut g = fresh(next_stop);
    g.test_ink(0, 0);
    g.test_spawn(0, weak, false, false).unwrap();
    assert_eq!(plays_of(&g, next_stop), 0, "with no 5-strength character it costs 2 and there is no ink");
    g.test_spawn(0, strong, false, false).unwrap();
    assert!(plays_of(&g, next_stop) > 0, "with a 5-strength character it costs nothing");
}

fn sings(g: &Game, song: u16) -> Vec<How> {
    g.legal()
        .as_slice()
        .iter()
        .filter_map(|m| match m {
            Move::Play { hand, how } if g.hand_card(0, *hand) == song && !matches!(how, How::Cast { .. }) => Some(*how),
            _ => None,
        })
        .collect()
}

/// Miguel Rivera - Street Musician: "While you have a song card in your discard, this character gets +1 ◊
/// and gains Singer 3." Singer granted by card text counts when singing (it used to be ignored).
#[test]
fn miguel_sings_as_cost_3_only_with_a_song_in_the_discard() {
    let db = db();
    let miguel = card(&db, "Miguel Rivera - Street Musician");
    let song3 = db
        .cards
        .iter()
        .position(|c| c.is_song && c.cost == 3 && c.kw.sing_together < 0)
        .expect("a cost-3 song") as u16;
    let mut g = fresh(miguel);
    g.test_spawn(0, miguel, false, false).unwrap();
    g.test_hand(0, song3);
    assert!(sings(&g, song3).is_empty(), "cost 1 with no song in the discard: can't sing a cost-3 song");
    g.test_discard(0, song3);
    assert!(!sings(&g, song3).is_empty(), "Singer 3 with a song in the discard");
}

/// Sing Together adds each singer's singing value, as the Python engine does: two Miguels with
/// Singer 3 (a song in the discard) reach Sing Together 6 although their printed costs add to 2.
/// Singer N lets a character pay "the alternate cost of a song card as though they had cost N"
/// (8.11.1), and Sing Together is such an alternate cost (8.12.1); 8.12.2 doesn't undo that.
#[test]
fn sing_together_adds_singing_values() {
    let db = db();
    let miguel = card(&db, "Miguel Rivera - Street Musician");
    let remember_me = card(&db, "Remember Me");
    let song = db.cards.iter().position(|c| c.is_song && c.kw.sing_together < 0).expect("a song") as u16;
    let mut g = fresh(miguel);
    g.test_spawn(0, miguel, false, false).unwrap();
    g.test_spawn(0, miguel, false, false).unwrap();
    g.test_hand(0, remember_me);
    assert!(sings(&g, remember_me).is_empty(), "printed costs 1 + 1 don't reach 6");
    g.test_discard(0, song);
    assert!(!sings(&g, remember_me).is_empty(), "Singer 3 + 3 reaches Sing Together 6");
}

/// Sing Together N can be paid by one character alone when its singing value reaches N (8.12.1:
/// "one or more of their … characters").
#[test]
fn one_character_alone_can_pay_sing_together() {
    let db = db();
    let remember_me = card(&db, "Remember Me");
    let big = db
        .cards
        .iter()
        .position(|c| c.ctype == CType::Character && c.cost >= 6 && c.kw.singer <= 0 && c.full_name.starts_with("Hades - "))
        .expect("a character costing 6 or more") as u16;
    let mut g = fresh(big);
    let me = g.test_spawn(0, big, false, false).unwrap();
    g.test_hand(0, remember_me);
    let ways = sings(&g, remember_me);
    assert!(
        ways.contains(&How::Sing { a: me, b: 255, c: 255 }),
        "a cost-6 character sings Remember Me (Sing Together 6) by itself: {ways:?}"
    );
}
