//! Unit port-A01 (known issue A01): Andy's Room - Home Base, ANDY'S FAVORITE, "While you have only 1
//! character here, they get +2 ⛉ and +1 ◊." "They" is the one character at the location, not the
//! location. Rules references are to references/rules-2026-10.txt; the card's current text governs
//! (1.1.5, 1.2.1).
//!
//! - 6.1.13.5: a "while" ability applies only while its condition is true, and "while here" appears
//!   on locations. Its Example B, Pride Lands - Pride Rock's "Characters get +2 ⛉ while here": "If a
//!   character is at this location, they get the +2 ⛉." A character that leaves loses it at once.
//! - 3.2.2.2: at the Set step the active player gains lore from their locations' ◊, here the
//!   printed 1.
//!
//! The program compiled the body with scope "self": the location got 10 ⛉ and 2 ◊ (2 lore at the
//! Set step) and the character got nothing. The fix is in the compiler (rules_catalog.py
//! `_compile_native`, the "(?:While|If) (.+?), (.+)" static) and the regenerated
//! data/executable.min.json: the body becomes "Characters get +2 ⛉ and +1 ◊ while here." under the
//! same condition. The engine already runs "here" statics (Hidden Cove - Tranquil Haven).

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

/// The board line of `player`'s card whose summary starts with `prefix` (name, state, damage,
/// location, cards under it, then ¤ ⛉ ◊).
fn board_line(g: &Game, p: usize, prefix: &str) -> String {
    names(&player(g, p)["board"]).into_iter().find(|b| b.starts_with(prefix)).unwrap_or_else(|| panic!("no {prefix} on the board"))
}

/// Andy's Room - Home Base, ANDY'S FAVORITE: "While you have only 1 character here, they get +2 ⛉
/// and +1 ◊." "They" is the one character here (rule 6.1.13.5, "while here", and its Example B:
/// Pride Lands - Pride Rock's "Characters get +2 ⛉ while here" is a bonus for the character at the
/// location). The program gave the bonus to the location (scope "self"): 10 ⛉ and 2 ◊, so its
/// player got 2 lore in the Set step (3.2.2.2) and the character quested for its printed lore.
#[test]
fn pm1_andys_room_gives_its_only_character_plus_2_willpower_and_1_lore() {
    let db = db();
    let room = card(&db, "Andy's Room - Home Base");
    let raven = card(&db, "Diablo - Watchful Raven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 4);
    let r = g.test_spawn(0, room, false, false).unwrap();
    let a = g.test_spawn(0, raven, false, false).unwrap();
    let b = g.test_spawn(0, raven, false, false).unwrap();
    g.apply(Move::Relocate { character: a, location: r });
    settle(&mut g);
    let line = board_line(&g, 0, "Andy's Room - Home Base|");
    assert!(line.ends_with("w8l1"), "the location keeps its printed 8 ⛉ and 1 ◊ ({line})");
    let line = board_line(&g, 0, "Diablo - Watchful Raven|R|dry|dmg0|at:Andy's Room");
    assert!(line.ends_with("s3w5l3"), "the one character here: +2 ⛉, +1 ◊ ({line})");
    let line = board_line(&g, 0, "Diablo - Watchful Raven|R|dry|dmg0|at:-");
    assert!(line.ends_with("s3w3l2"), "not here: printed ({line})");
    g.apply(Move::Quest(a));
    settle(&mut g);
    assert_eq!(player(&g, 0)["lore"], 3, "it quests for 2 + 1");
    g.apply(Move::Relocate { character: b, location: r });
    settle(&mut g);
    for line in names(&player(&g, 0)["board"]) {
        assert!(line.ends_with(if line.starts_with("Andy's Room") { "w8l1" } else { "s3w3l2" }), "2 characters here: no bonus ({line})");
    }

    // The Set step adds the location's printed 1 ◊ (3.2.2.2).
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 2);
    let r = g.test_spawn(0, room, false, false).unwrap();
    let a = g.test_spawn(0, raven, false, false).unwrap();
    g.apply(Move::Relocate { character: a, location: r });
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(player(&g, 0)["lore"], 1, "1 lore from Andy's Room at the start of the turn");
}
