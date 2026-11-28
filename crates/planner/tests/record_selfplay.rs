//! The self-play driver (src/bin/selfplay.rs) end to end, tiny: a task file written here (Core
//! decks dealt with this test's own shuffle, so without a Python opening to check against), one
//! game made to panic, and the same games played by one worker and by two.
//!
//! Checks: every record parses and replays (the driver's own --verify, plus record::replay
//! here); the panicked game is an error record with the moves before the panic and its message,
//! and the other games are still played (by a fresh thread); the records do not depend on the
//! number of workers; summary.json adds up.

use std::path::{Path, PathBuf};
use std::process::Command;

use lorcana_engine::{db, CardDb, Rng};
use lorcana_planner::record;
use serde_json::{json, Value};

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
        let decks = [deck(&db, pair as usize), deck(&db, pair as usize + 9)];
        let mut rng = Rng::new(1234 + pair);
        let mut deal = |d: &Vec<String>| {
            let mut d = d.clone();
            rng.shuffle(&mut d);
            (d[7..].to_vec(), d[..7].to_vec())
        };
        let ((d0, h0), (d1, h1)) = (deal(&decks[0]), deal(&decks[1]));
        for start in 0..2u64 {
            lines.push(
                json!({"format": "lorcana-rust-selfplay-tasks/1", "pair": 700 + pair, "start": start,
                       "game": (700 + pair) * 2 + start, "seed": 5_000_000 + pair, "decks": decks,
                       "deck_kinds": ["test", "test"],
                       "setup": {"decks_top_first": [d0, d1], "hands": [h0, h1], "starting": start},
                       "made_by": "tests/record_selfplay.rs"})
                .to_string(),
            );
        }
    }
    std::fs::write(path, lines.join("\n") + "\n").unwrap();
}

fn run(tasks: &Path, out: &Path, workers: usize) -> Value {
    let _ = std::fs::remove_dir_all(out);
    let status = Command::new(env!("CARGO_BIN_EXE_selfplay"))
        .args(["--scorer", "standin", "--features", "observe", "--width", "4", "--depth", "6", "--test-panic", "1403@9"])
        .arg("--tasks")
        .arg(tasks)
        .arg("--out")
        .arg(out)
        .arg("--workers")
        .arg(workers.to_string())
        .output()
        .unwrap();
    assert!(status.status.success(), "selfplay failed:\n{}{}", String::from_utf8_lossy(&status.stdout), String::from_utf8_lossy(&status.stderr));
    serde_json::from_str(&std::fs::read_to_string(out.join("summary.json")).unwrap()).unwrap()
}

/// Every record of a run, by game id, without the wall-clock fields.
fn records(out: &Path) -> Vec<(u64, Value)> {
    let mut all = Vec::new();
    for e in std::fs::read_dir(out).unwrap().flatten() {
        let name = e.file_name().to_string_lossy().to_string();
        if name.starts_with("worker-") {
            for line in std::fs::read_to_string(e.path()).unwrap().lines() {
                let mut v: Value = serde_json::from_str(line).unwrap();
                v.as_object_mut().unwrap().remove("seconds");
                all.push((v["game"].as_u64().unwrap(), v));
            }
        }
    }
    all.sort_by_key(|(g, _)| *g);
    all
}

#[test]
fn driver_plays_records_and_survives_a_panic() {
    let dir: PathBuf = Path::new(env!("CARGO_TARGET_TMPDIR")).join("record_selfplay");
    std::fs::create_dir_all(&dir).unwrap();
    let task_file = dir.join("tasks.jsonl");
    tasks(&task_file, 3);
    let one = run(&task_file, &dir.join("one"), 1);
    let two = run(&task_file, &dir.join("two"), 2);

    for s in [&one, &two] {
        assert_eq!(s["games"], 6);
        assert_eq!(s["errors"], 1, "{s}");
        assert_eq!(s["replaced_workers"], 1);
        assert!(s["verify"]["failed"].as_array().unwrap().is_empty());
        let done = s["completed"].as_u64().unwrap() + s["draws"].as_u64().unwrap() + s["unfinished"].as_u64().unwrap();
        assert_eq!(done + 1, 6);
        let seats: u64 = s["wins_by_seat"].as_array().unwrap().iter().map(|v| v.as_u64().unwrap()).sum();
        let starters = s["wins_by_starting_player"]["starter"].as_u64().unwrap() + s["wins_by_starting_player"]["other"].as_u64().unwrap();
        assert_eq!(seats, s["completed"].as_u64().unwrap());
        assert_eq!(starters, seats);
    }
    let (a, b) = (records(&dir.join("one")), records(&dir.join("two")));
    assert_eq!(a.len(), 6);
    assert_eq!(a, b, "the records depend on the number of workers");

    let db = db();
    for (game, v) in &a {
        let line = v.to_string();
        let parsed = record::parse_line(&line).unwrap();
        if *game == 1403 {
            assert_eq!(v["status"], "error");
            assert_eq!(v["error"]["phase"], "choose");
            assert_eq!(v["error"]["ply"], 9);
            assert!(v["error"]["message"].as_str().unwrap().contains("--test-panic"));
            assert_eq!(parsed.moves.len(), 9);
            assert!(parsed.rows.is_empty());
        }
        // The moves replay from the setup (for the error game, up to the panic).
        let last = record::replay(db.clone(), &parsed, |_, _, _, _| {}).unwrap();
        if v["status"] == "completed" {
            assert_eq!(Some(v["winner"].as_u64().unwrap() as u8), match last.outcome() {
                lorcana_engine::Outcome::Win(w) => Some(w),
                _ => None,
            });
            assert_eq!(v["starting_player"], v["setup"]["starting"]);
        }
    }
}
