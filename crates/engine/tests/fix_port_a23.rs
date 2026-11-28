//! Unit port-A23 (known issue A23): "Put a card under one of your characters or locations": an item
//! doesn't count. Rules references are to references/rules-2026-10.txt; the card text governs (1.2.1:
//! "If the text of a card contradicts a game rule, the card text supersedes that rule"), and these
//! cards' text names the cards the card must go under: one of your characters or locations. The Black
//! Cauldron is an item, so a card put under it (THE CAULDRON CALLS) is under neither.
//!
//! No Rust source changes: the engine already reads a listener's `filter` (`listen_ok`) and a history
//! count's `filter` (`hist_count`), `any_of` included (`lab_slot_ok`, `lab_card_ok`). The fix is in the
//! compiled programs (rules_catalog.py `event_trigger`, predicate_rules.py `compile_condition`),
//! exported to data/executable.min.json.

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

/// Like `settle`, returning how many decisions it took.
fn settle_counting(g: &mut Game) -> usize {
    let mut n = 0;
    for _ in 0..64 {
        if g.is_settled() {
            return n;
        }
        let m = g.legal().as_slice()[0];
        g.apply(m);
        n += 1;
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

fn activations_of(g: &Game, slot: u8) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot)).collect()
}

fn board_line(g: &Game, p: usize, name: &str) -> String {
    names(&player(g, p)["board"]).into_iter().find(|b| b.starts_with(name)).unwrap_or_else(|| panic!("{name} not in play"))
}

/// Tamatoa - Seeker of Shine, ANYTHING THAT GLITTERS: "Whenever you put a card under one of your
/// characters or locations, this character gets +1 ◊ this turn." Webby's Diary, LATEST ENTRY:
/// "Whenever you put a card under one of your characters or locations, you may pay 1 ⬡ to draw a
/// card." Ares - God of War, CALL TO BATTLE: "Once during your turn, whenever you put a card under one
/// of your characters or locations, you may ready chosen character. …" Magica De Spell - Spiteful
/// Sorceress, MYSTICAL MANIPULATION: "Whenever you put a card under one of your characters or
/// locations, you may move 1 damage counter from chosen character to chosen opposing character."
/// The card text names the hosts (1.2.1): The Black Cauldron's THE CAULDRON CALLS ("Put a character
/// card from your discard under this item faceup") puts a card under an item and triggers none of
/// them. The `under_put` listener had no host filter. A Boost on a location (Scrooge's Counting House
/// - Ebenezer's Office) or on a character (Tamatoa) still triggers them.
#[test]
fn pm5_a_card_put_under_an_item_triggers_no_characters_or_locations_listener() {
    let db = db();
    let tamatoa = card(&db, "Tamatoa - Seeker of Shine");
    let cauldron = card(&db, "The Black Cauldron");
    let diary = card(&db, "Webby's Diary");
    let ares = card(&db, "Ares - God of War");
    let magica = card(&db, "Magica De Spell - Spiteful Sorceress");
    let house = card(&db, "Scrooge's Counting House - Ebenezer's Office");
    let raven = card(&db, "Diablo - Watchful Raven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    g.test_spawn(0, tamatoa, false, false).unwrap();
    let c = g.test_spawn(0, cauldron, false, false).unwrap();
    g.test_spawn(0, diary, false, false).unwrap();
    // Ares has a damage counter Magica could move, and is exerted so Ares's CALL TO BATTLE could ready him.
    let a = g.test_spawn(0, ares, true, false).unwrap();
    g.test_damage(a, 1);
    g.test_spawn(0, magica, false, false).unwrap();
    g.test_spawn(1, raven, false, false).unwrap();
    g.test_discard(0, raven);
    let hand = g.hand_len(0);
    g.apply(activations_of(&g, c)[0]);
    let decisions = settle_counting(&mut g);
    assert!(board_line(&g, 0, "The Black Cauldron|").contains("under1"), "a card went under the Cauldron");
    assert!(board_line(&g, 0, "Tamatoa - Seeker of Shine|").ends_with("l1"), "Tamatoa keeps his printed 1 ◊");
    assert_eq!(g.hand_len(0), hand, "Webby's Diary didn't trigger");
    assert!(g.test_exerted(a) && g.test_damage_of(a) == 1, "Ares's and Magica's abilities didn't trigger");
    assert!(decisions <= 1, "only the card to put under the Cauldron is chosen: nothing triggered ({decisions} decisions)");

    // A Boost on a location: Tamatoa +1 ◊ and the Diary draws.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    g.test_spawn(0, tamatoa, false, false).unwrap();
    g.test_spawn(0, diary, false, false).unwrap();
    let h = g.test_spawn(0, house, false, false).unwrap();
    let hand = g.hand_len(0);
    g.apply(Move::Boost(h));
    settle(&mut g);
    assert!(board_line(&g, 0, "Scrooge's Counting House - Ebenezer's Office|").contains("under1"));
    assert!(board_line(&g, 0, "Tamatoa - Seeker of Shine|").ends_with("l2"), "a Boost puts a card under a location: +1 ◊");
    assert_eq!(g.hand_len(0), hand + 1, "and the Diary draws");

    // A Boost on a character (Tamatoa himself).
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let t = g.test_spawn(0, tamatoa, false, false).unwrap();
    g.test_spawn(0, diary, false, false).unwrap();
    let hand = g.hand_len(0);
    g.apply(Move::Boost(t));
    settle(&mut g);
    assert!(board_line(&g, 0, "Tamatoa - Seeker of Shine|").ends_with("l2"), "a Boost puts a card under a character: +1 ◊");
    assert_eq!(g.hand_len(0), hand + 1, "and the Diary draws");
}

/// Mulan - Standing Her Ground, FLOWING BLADE: "During your turn, if you've put a card under one of
/// your characters or locations this turn, this character takes no damage from challenges." The same
/// host test as Tamatoa's, on this turn's history (1.2.1): a card put under The Black Cauldron (an
/// item) doesn't count, a Boost on a character or on a location does. Its program now carries the
/// filter `any_of` Character, Location on the `under_put` history count.
#[test]
fn pm5_mulan_does_not_count_a_card_put_under_an_item() {
    let db = db();
    let mulan = card(&db, "Mulan - Standing Her Ground");
    let cauldron = card(&db, "The Black Cauldron");
    let tamatoa = card(&db, "Tamatoa - Seeker of Shine");
    let house = card(&db, "Scrooge's Counting House - Ebenezer's Office");
    let raven = card(&db, "Diablo - Watchful Raven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    // A card under a character (Tamatoa's Boost): no damage from the challenge.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let m = g.test_spawn(0, mulan, false, false).unwrap();
    let t = g.test_spawn(0, tamatoa, false, false).unwrap();
    let foe = g.test_spawn(1, raven, true, false).unwrap();
    g.apply(Move::Boost(t));
    settle(&mut g);
    g.apply(Move::Challenge { attacker: m, defender: foe });
    settle(&mut g);
    assert!(g.test_in_play(m) && g.test_damage_of(m) == 0, "a card under a character: no damage from the challenge");

    // A card under a location (Scrooge's Counting House's Boost): no damage either.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let m = g.test_spawn(0, mulan, false, false).unwrap();
    let h = g.test_spawn(0, house, false, false).unwrap();
    let foe = g.test_spawn(1, raven, true, false).unwrap();
    g.apply(Move::Boost(h));
    settle(&mut g);
    g.apply(Move::Challenge { attacker: m, defender: foe });
    settle(&mut g);
    assert!(g.test_in_play(m) && g.test_damage_of(m) == 0, "a card under a location: no damage from the challenge");

    // A card under an item (The Black Cauldron): she takes the Raven's 3 damage and is banished.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let m = g.test_spawn(0, mulan, false, false).unwrap();
    let c = g.test_spawn(0, cauldron, false, false).unwrap();
    let foe = g.test_spawn(1, raven, true, false).unwrap();
    g.test_discard(0, raven);
    g.apply(activations_of(&g, c)[0]);
    settle(&mut g);
    assert!(board_line(&g, 0, "The Black Cauldron|").contains("under1"));
    g.apply(Move::Challenge { attacker: m, defender: foe });
    settle(&mut g);
    assert!(!g.test_in_play(m), "a card under an item: she takes the Raven's 3 damage and is banished");
}
