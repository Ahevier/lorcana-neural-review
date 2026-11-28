//! The card-usage count (src/usage.rs, `selfplay --card-usage`, bin card_usage).
//!
//! 1. A scripted turn plays one card of every kind, with exact lists expected: a song sung by one
//!    character, Sing Together, a Shift, a character, an item, a location and an action cast from
//!    hand, a character played from hand by an item's ability (Mystical Inkcaster), and a
//!    character played from the top of the deck (Kristoff's Lute). Cards put in play by the test
//!    itself count as in play, never as played.
//! 2. End to end: selfplay with records and `--card-usage`, one game made to panic, then the same
//!    tasks with `--no-records`: the usage lines are the same game for game (the light mode plays
//!    the same games), the panicked game has an error line, and bin card_usage confirms every line
//!    against a replay of the records.

use std::collections::BTreeSet;
use std::path::{Path, PathBuf};
use std::process::Command;

use lorcana_engine::{db, CardDb, Game, How, Move, Outcome, Rng};
use lorcana_planner::usage::{removed_from_hand, Tracker};
use serde_json::{json, Value};

fn id(db: &CardDb, name: &str) -> u16 {
    db.get(name).unwrap_or_else(|| panic!("no card {name:?}"))
}

/// Applies `mv` with the tracker around it, then settles any decision it opened by `pick`.
fn apply(g: &mut Game, t: &mut Tracker, mv: Move, pick: &dyn Fn(&Game, &[Move]) -> Move) {
    t.before(g, mv);
    g.apply(mv);
    t.after(g);
    let mut guard = 0;
    while !g.is_settled() && g.outcome() == Outcome::Ongoing {
        let legal = g.legal();
        let m = pick(g, legal.as_slice());
        t.before(g, m);
        g.apply(m);
        t.after(g);
        guard += 1;
        assert!(guard < 20, "a decision that does not end");
    }
}

/// The first decision move that is not a decline.
fn first_choice(_: &Game, legal: &[Move]) -> Move {
    *legal.iter().find(|m| **m != Move::Decline).unwrap_or(&legal[0])
}

fn names(db: &CardDb, set: &BTreeSet<u16>) -> BTreeSet<String> {
    set.iter().map(|&c| db.cards[c as usize].full_name.clone()).collect()
}

fn set(v: &[&str]) -> BTreeSet<String> {
    v.iter().map(|s| s.to_string()).collect()
}

#[test]
fn every_kind_of_play_lands_in_its_list() {
    let db = db();
    // A filler no effect here can pick: not a character, not a song.
    let filler = id(&db, "Dragon Fire");
    let pilot = id(&db, "Mickey Mouse - Steamboat Pilot");
    // Player 0's deck, top card first: the Steamboat Pilot on top for Kristoff's Lute.
    let mut deck0 = vec![pilot];
    deck0.extend(std::iter::repeat(filler).take(52));
    let deck1 = vec![filler; 53];
    let hands = [vec![filler; 7], vec![filler; 7]];
    let mut g = Game::from_setup(db.clone(), [&deck0, &deck1], [&hands[0], &hands[1]], 0);
    g.test_main(0);
    g.test_empty_hand(0);
    g.test_ink(0, 40);
    let spawn = |g: &mut Game, name: &str| g.test_spawn(0, id(&db, name), false, false).expect("a free slot");
    let aurora = spawn(&mut g, "Aurora - Regal Princess");
    let inkcaster = spawn(&mut g, "Mystical Inkcaster");
    let lute = spawn(&mut g, "Kristoff's Lute");
    spawn(&mut g, "Sven - Official Ice Deliverer");
    spawn(&mut g, "Mufasa - King of the Pride Lands");
    for name in [
        "Under the Sea",
        "One Jump Ahead",
        "Aurora - Dreaming Guardian",
        "Mickey Mouse - True Friend",
        "Lantern",
        "Agrabah - Marketplace",
        "Improvise",
        "Olaf - Friendly Snowman",
    ] {
        g.test_hand(0, id(&db, name));
    }
    let decks = [deck0.clone(), deck1.clone()];
    let mut t = Tracker::new(&g, &decks);
    let hand_index = |g: &Game, name: &str| -> u8 {
        let c = id(&db, name);
        (0..g.hand_len(0)).find(|&i| g.hand_card(0, i) == c).unwrap_or_else(|| panic!("{name} not in hand"))
    };
    let find = |g: &Game, f: &dyn Fn(&Move) -> bool, what: &str| -> Move {
        *g.legal().as_slice().iter().find(|m| f(m)).unwrap_or_else(|| panic!("no legal move: {what}"))
    };

    // Kristoff's Lute: reveal the top card and play it as if it were in hand (from the deck).
    let mv = find(&g, &|m| matches!(m, Move::Activate { slot, .. } if *slot == lute), "activate Kristoff's Lute");
    apply(&mut g, &mut t, mv, &first_choice);
    // One Jump Ahead, sung by Aurora alone.
    let h = hand_index(&g, "One Jump Ahead");
    let mv = find(&g, &|m| matches!(m, Move::Play { hand, how: How::Sing { a, .. } } if *hand == h && *a == aurora), "sing One Jump Ahead");
    apply(&mut g, &mut t, mv, &first_choice);
    // Under the Sea by Sing Together (Sven and Mufasa: cost 12 of 8).
    let h = hand_index(&g, "Under the Sea");
    let mv = find(&g, &|m| matches!(m, Move::Play { hand, how: How::Together } if *hand == h), "Sing Together Under the Sea");
    apply(&mut g, &mut t, mv, &first_choice);
    // Shift Aurora - Dreaming Guardian onto Aurora - Regal Princess.
    let h = hand_index(&g, "Aurora - Dreaming Guardian");
    let mv = find(&g, &|m| matches!(m, Move::Play { hand, how: How::Shift { onto, .. } } if *hand == h && *onto == aurora), "shift onto Aurora");
    apply(&mut g, &mut t, mv, &first_choice);
    // A character, an item, a location and an action, cast from hand.
    for name in ["Mickey Mouse - True Friend", "Lantern", "Agrabah - Marketplace", "Improvise"] {
        let h = hand_index(&g, name);
        let mv = find(&g, &|m| matches!(m, Move::Play { hand, how: How::Cast { .. } } if *hand == h), name);
        apply(&mut g, &mut t, mv, &first_choice);
    }
    // Mystical Inkcaster: play a character with cost 5 or less from hand for free (Olaf, the
    // only character left in hand).
    let mv = find(&g, &|m| matches!(m, Move::Activate { slot, .. } if *slot == inkcaster), "activate Mystical Inkcaster");
    apply(&mut g, &mut t, mv, &first_choice);

    let s = &t.seats()[0];
    assert_eq!(
        names(&db, &s.played),
        set(&[
            "Under the Sea",
            "One Jump Ahead",
            "Aurora - Dreaming Guardian",
            "Mickey Mouse - True Friend",
            "Lantern",
            "Agrabah - Marketplace",
            "Improvise",
            "Olaf - Friendly Snowman",
        ])
    );
    assert_eq!(names(&db, &s.played_elsewhere), set(&["Mickey Mouse - Steamboat Pilot"]));
    assert_eq!(
        names(&db, &s.in_play),
        set(&[
            "Aurora - Regal Princess",
            "Mystical Inkcaster",
            "Kristoff's Lute",
            "Sven - Official Ice Deliverer",
            "Mufasa - King of the Pride Lands",
            "Mickey Mouse - Steamboat Pilot",
            "Aurora - Dreaming Guardian",
            "Mickey Mouse - True Friend",
            "Lantern",
            "Agrabah - Marketplace",
            "Olaf - Friendly Snowman",
        ])
    );
    assert_eq!(names(&db, &s.deck), set(&["Mickey Mouse - Steamboat Pilot", "Dragon Fire"]));
    let other = &t.seats()[1];
    assert!(other.played.is_empty() && other.played_elsewhere.is_empty() && other.in_play.is_empty());
    let n = t.notes();
    assert_eq!((n.effect_plays_from_hand, n.effect_plays_elsewhere, n.sung_together), (1, 1, 1), "{n:?}");
    assert!(!n.anything_unseen(), "{n:?}");
}

#[test]
fn hand_order_finds_the_card_that_left() {
    // Play a card and draw another copy of it in the same move: it still left.
    assert_eq!(removed_from_hand(&[4, 9, 7], &[4, 7, 9]), vec![9]);
}

// ------------------------------------------------------------------ end to end
fn deck(db: &CardDb, salt: usize) -> Vec<String> {
    let pool: Vec<u16> = include_str!("../../../data/core_pool.txt")
        .lines()
        .filter_map(|n| db.get(n.trim()))
        .filter(|&c| db.cards[c as usize].implemented)
        .collect();
    (0..15)
        .flat_map(|k| std::iter::repeat(pool[(salt * 131 + k * 977) % pool.len()]).take(4))
        .map(|c| db.cards[c as usize].full_name.clone())
        .collect()
}

fn tasks(path: &Path, pairs: u64) {
    let db = db();
    let mut lines = Vec::new();
    for pair in 0..pairs {
        let decks = [deck(&db, pair as usize + 3), deck(&db, pair as usize + 17)];
        let mut rng = Rng::new(4321 + pair);
        let mut deal = |d: &Vec<String>| {
            let mut d = d.clone();
            rng.shuffle(&mut d);
            (d[7..].to_vec(), d[..7].to_vec())
        };
        let ((d0, h0), (d1, h1)) = (deal(&decks[0]), deal(&decks[1]));
        for start in 0..2u64 {
            lines.push(
                json!({"format": "lorcana-rust-selfplay-tasks/1", "pair": 800 + pair, "start": start,
                       "game": (800 + pair) * 2 + start, "seed": 6_000_000 + pair, "decks": decks,
                       "deck_kinds": ["test", "test"],
                       "setup": {"decks_top_first": [d0, d1], "hands": [h0, h1], "starting": start},
                       "made_by": "tests/card_usage.rs"})
                .to_string(),
            );
        }
    }
    std::fs::write(path, lines.join("\n") + "\n").unwrap();
}

fn selfplay(tasks: &Path, out: &Path, usage: &Path, extra: &[&str]) -> Value {
    let _ = std::fs::remove_dir_all(out);
    let _ = std::fs::remove_file(usage);
    let res = Command::new(env!("CARGO_BIN_EXE_selfplay"))
        .args(["--scorer", "standin", "--features", "observe", "--width", "4", "--depth", "6", "--workers", "2", "--test-panic", "1605@11"])
        .arg("--tasks")
        .arg(tasks)
        .arg("--out")
        .arg(out)
        .arg("--card-usage")
        .arg(usage)
        .args(extra)
        .output()
        .unwrap();
    assert!(res.status.success(), "selfplay failed:\n{}{}", String::from_utf8_lossy(&res.stdout), String::from_utf8_lossy(&res.stderr));
    serde_json::from_str(&std::fs::read_to_string(out.join("summary.json")).unwrap()).unwrap()
}

fn usage_lines(path: &Path) -> Vec<(u64, Value)> {
    let mut v: Vec<(u64, Value)> = std::fs::read_to_string(path)
        .unwrap()
        .lines()
        .map(|l| {
            let v: Value = serde_json::from_str(l).unwrap();
            (v["game"].as_u64().unwrap(), v)
        })
        .collect();
    v.sort_by_key(|(g, _)| *g);
    v
}

#[test]
fn selfplay_writes_usage_lines_that_replays_confirm() {
    let dir = PathBuf::from(env!("CARGO_TARGET_TMPDIR")).join("card-usage");
    std::fs::create_dir_all(&dir).unwrap();
    let task_file = dir.join("tasks.jsonl");
    tasks(&task_file, 6);
    let (full, light) = (dir.join("full"), dir.join("light"));
    let (full_usage, light_usage) = (dir.join("full-usage.jsonl"), dir.join("light-usage.jsonl"));
    let s = selfplay(&task_file, &full, &full_usage, &[]);
    assert_eq!(s["games"], 12);
    assert_eq!(s["errors"], 1, "the panicked game");
    let cu = &s["card_usage"];
    assert_eq!(cu["lines"], 12);
    assert_eq!(cu["checked"], 11, "every game but the panicked one is checked");
    assert_eq!(cu["check_failed"].as_array().unwrap().len(), 0);
    assert!(full.join("card-ids.json").exists());
    let ids: Value = serde_json::from_str(&std::fs::read_to_string(full.join("card-ids.json")).unwrap()).unwrap();
    assert_eq!(ids["cards"].as_array().unwrap().len(), db().cards.len());

    let lines = usage_lines(&full_usage);
    assert_eq!(lines.len(), 12);
    for (g, v) in &lines {
        assert_eq!(v["format"], "lorcana-card-usage/1");
        for k in 0..2 {
            let seat = &v["seats"][k];
            let list = |what: &str| -> BTreeSet<u64> { seat[what].as_array().unwrap().iter().map(|c| c.as_u64().unwrap()).collect() };
            assert_eq!(list("deck").len(), 15, "game {g}: 15 distinct cards per test deck");
            for what in ["played", "played_elsewhere", "in_play"] {
                assert!(list(what).is_subset(&list("deck")), "game {g} seat {k}: {what} outside the deck");
            }
        }
        if *g == 1605 {
            assert_eq!(v["status"], "error");
            assert!(v["error"].as_str().unwrap().contains("--test-panic"));
            assert_eq!(v["plies"], 11);
            assert!(v["moves_sha256"].is_null());
        } else {
            assert_eq!(v["check"]["ok"], true, "game {g}");
            assert_eq!(v["moves_sha256"].as_str().unwrap().len(), 64);
        }
    }

    // The light run plays the same games: the same lines.
    let s2 = selfplay(&task_file, &light, &light_usage, &["--no-records"]);
    assert_eq!(s2["card_usage"]["check_failed"].as_array().unwrap().len(), 0);
    assert!(!std::fs::read_dir(&light).unwrap().flatten().any(|e| e.file_name().to_string_lossy().starts_with("worker-")), "no records");
    assert_eq!(usage_lines(&light_usage), lines);

    // bin card_usage: every line against a replay of the records.
    let res = Command::new(env!("CARGO_BIN_EXE_card_usage")).arg("--records").arg(&full).arg("--usage").arg(&light_usage).output().unwrap();
    let text = String::from_utf8_lossy(&res.stdout);
    assert!(res.status.success(), "card_usage failed:\n{text}{}", String::from_utf8_lossy(&res.stderr));
    assert!(text.contains("11 records checked") && text.contains("11 match") && text.contains("0 problems"), "{text}");
}
