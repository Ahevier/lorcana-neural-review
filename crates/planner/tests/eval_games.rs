//! bin fixed_tasks and bin eval_games end to end, tiny.
//!
//! * fixed_tasks: the same arguments give the same file; both games of a deal hold the same
//!   cards and differ only in who starts; consecutive deals are shuffled differently.
//! * eval_games: every task is played with side A in seat 0 and in seat 1; the folder holds
//!   EVAL_ONLY before any game; every game replays; each game's `peak_slots` is the most permanent
//!   slots its replay has in use at once; summary.json adds up; a v4 side whose network names
//!   another feature schema is refused before any game.

use std::path::{Path, PathBuf};
use std::process::Command;

use lorcana_engine::{db, MAX_SLOTS};
use lorcana_planner::record;
use serde_json::{json, Value};

/// The most permanent slots in use at once over a game line's positions (the deal and after each
/// move), from a replay of its deal and moves.
fn replayed_peak(line: &Value) -> usize {
    let db = db();
    let mut v = line.clone();
    // An eval line holds what a selfplay line needs to replay, except its format and rows.
    v["format"] = json!(record::FORMAT);
    v["rows"] = json!([]);
    let parsed = record::parse_line(&v.to_string()).unwrap();
    let mut peak = parsed.setup.deal(db.clone(), &parsed.decks, parsed.seed).usage_slots_in_use();
    record::replay(db, &parsed, |_, _, _, after| peak = peak.max(after.usage_slots_in_use())).unwrap();
    peak
}

fn tmp(name: &str) -> PathBuf {
    let d = Path::new(env!("CARGO_TARGET_TMPDIR")).join(name);
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

fn decks_file(dir: &Path) -> PathBuf {
    let db = db();
    let pool: Vec<String> = include_str!("../../../data/core_pool.txt")
        .lines()
        .filter_map(|n| db.get(n.trim()))
        .filter(|&c| db.cards[c as usize].implemented)
        .map(|c| db.cards[c as usize].full_name.clone())
        .collect();
    let deck = |salt: usize| -> Vec<String> { (0..15).flat_map(|k| std::iter::repeat(pool[(salt * 131 + k * 977) % pool.len()].clone()).take(4)).collect() };
    let path = dir.join("decks.json");
    let v = json!({"format": "lorcana-fixed-decks/1", "decks": [{"name": "d0", "cards": deck(1)}, {"name": "d1", "cards": deck(2)}]});
    std::fs::write(&path, v.to_string()).unwrap();
    path
}

fn fixed_tasks(decks: &Path, out: &Path, seed_base: u64, deals: u64) -> Value {
    let o = Command::new(env!("CARGO_BIN_EXE_fixed_tasks"))
        .arg("--decks")
        .arg(decks)
        .args(["--seed-base", &seed_base.to_string(), "--pair-base", "500", "--deals", &deals.to_string(), "--out"])
        .arg(out)
        .output()
        .unwrap();
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    serde_json::from_slice(&o.stdout).unwrap()
}

fn lines(path: &Path) -> Vec<Value> {
    std::fs::read_to_string(path).unwrap().lines().map(|l| serde_json::from_str(l).unwrap()).collect()
}

#[test]
fn fixed_deals_are_reproducible_and_paired() {
    let dir = tmp("fixed_tasks");
    let decks = decks_file(&dir);
    let a = fixed_tasks(&decks, &dir.join("a.jsonl"), 77, 6);
    let b = fixed_tasks(&decks, &dir.join("b.jsonl"), 77, 6);
    assert_eq!(a["sha256"], b["sha256"], "same arguments, same deals");
    assert_eq!(a["games"], 12);
    let t = lines(&dir.join("a.jsonl"));
    for pair in t.chunks(2) {
        assert_eq!(pair[0]["pair"], pair[1]["pair"]);
        assert_eq!((pair[0]["start"].as_u64(), pair[1]["start"].as_u64()), (Some(0), Some(1)));
        assert_eq!(pair[0]["setup"]["hands"], pair[1]["setup"]["hands"], "both games of a deal hold the same cards");
        assert_eq!(pair[0]["setup"]["decks_top_first"], pair[1]["setup"]["decks_top_first"]);
        assert_eq!(pair[0]["setup"]["starting"], 0);
        assert_eq!(pair[1]["setup"]["starting"], 1);
    }
    assert_ne!(t[0]["setup"]["hands"], t[2]["setup"]["hands"], "neighbouring deals are shuffled differently");
    // Two decks give three pairings, (0,0), (0,1), (1,1), in turn.
    let kinds: Vec<Value> = t.iter().step_by(2).map(|l| l["deal"]["pairing"].clone()).collect();
    assert_eq!(kinds, vec![json!([0, 0]), json!([0, 1]), json!([1, 1]), json!([0, 0]), json!([0, 1]), json!([1, 1])]);
    // The output is written once.
    let again = Command::new(env!("CARGO_BIN_EXE_fixed_tasks"))
        .arg("--decks")
        .arg(&decks)
        .args(["--seed-base", "1", "--pair-base", "1", "--deals", "1", "--out"])
        .arg(dir.join("a.jsonl"))
        .output()
        .unwrap();
    assert!(!again.status.success());
}

#[test]
fn eval_plays_both_seats_and_marks_its_folder() {
    let dir = tmp("eval_games");
    let decks = decks_file(&dir);
    fixed_tasks(&decks, &dir.join("tasks.jsonl"), 900, 3);
    let out = dir.join("eval");
    let o = Command::new(env!("CARGO_BIN_EXE_eval_games"))
        .arg("--tasks")
        .arg(dir.join("tasks.jsonl"))
        .arg("--out")
        .arg(&out)
        .args(["--a", "standin", "--b", "random", "--workers", "2", "--width", "4", "--depth", "6"])
        .output()
        .unwrap();
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    assert!(out.join("EVAL_ONLY").exists());
    let mut games: Vec<Value> = std::fs::read_dir(&out)
        .unwrap()
        .flatten()
        .filter(|e| e.file_name().to_string_lossy().starts_with("eval-"))
        .flat_map(|e| lines(&e.path()))
        .collect();
    games.sort_by_key(|g| g["game"].as_u64());
    assert_eq!(games.len(), 12, "3 deals x 2 starts x 2 seat assignments");
    for g in &games {
        assert_eq!(g["format"], "lorcana-rust-eval/1");
        assert_eq!(g["verified"], true, "{g}");
        assert_eq!(g["game"].as_u64().unwrap(), g["task_game"].as_u64().unwrap() * 2 + g["a_seat"].as_u64().unwrap());
        let a_seat = g["a_seat"].as_u64().unwrap() as usize;
        assert_eq!(g["seats"][a_seat], "a");
        if let Some(w) = g["winner"].as_u64() {
            assert_eq!(g["winner_side"], if w as usize == a_seat { "a" } else { "b" });
        }
        assert_eq!(g["settings"]["width"], 4);
        assert!(g.get("rows").is_none(), "evaluation games hold no training rows");
        let peak = g["peak_slots"].as_u64().unwrap_or_else(|| panic!("no peak_slots: {g}")) as usize;
        assert_eq!(peak, replayed_peak(g), "game {}", g["game"]);
        assert!(peak <= MAX_SLOTS);
    }
    assert!(games.iter().any(|g| g["peak_slots"].as_u64() > Some(2)), "the stand-in fills the table some");
    for pair in games.chunks(2) {
        assert_eq!(pair[0]["task_game"], pair[1]["task_game"]);
        assert_eq!((pair[0]["a_seat"].as_u64(), pair[1]["a_seat"].as_u64()), (Some(0), Some(1)));
    }
    let s: Value = serde_json::from_str(&std::fs::read_to_string(out.join("summary.json")).unwrap()).unwrap();
    let (a, b) = (s["wins"]["a"].as_u64().unwrap(), s["wins"]["b"].as_u64().unwrap());
    let rest = s["draws"].as_u64().unwrap() + s["errors"].as_u64().unwrap() + s["unfinished"].as_u64().unwrap();
    assert_eq!(a + b + rest, 12);
    assert!(a > b, "the stand-in planner should beat random moves ({a} - {b})");
    let run: Value = serde_json::from_str(&std::fs::read_to_string(out.join("run.json")).unwrap()).unwrap();
    assert_eq!(run["identical_search_settings"], true);
    // An occupied folder is refused.
    let again = Command::new(env!("CARGO_BIN_EXE_eval_games"))
        .arg("--tasks")
        .arg(dir.join("tasks.jsonl"))
        .arg("--out")
        .arg(&out)
        .args(["--a", "standin", "--b", "random"])
        .output()
        .unwrap();
    assert!(!again.status.success());
}

#[test]
fn eval_refuses_a_network_of_another_schema() {
    let dir = tmp("eval_schema");
    let data = Path::new(env!("CARGO_MANIFEST_DIR")).join("data");
    let mut h: Value = serde_json::from_str(&std::fs::read_to_string(data.join("v4-net.json")).unwrap()).unwrap();
    h["schema_id"] = json!("1".repeat(64));
    std::fs::write(dir.join("net.json"), h.to_string()).unwrap();
    std::fs::copy(data.join("v4-net.bin"), dir.join("net.bin")).unwrap();
    let o = Command::new(env!("CARGO_BIN_EXE_eval_games"))
        .args(["--check", "--a", "v4", "--b", "random", "--a-net"])
        .arg(dir.join("net"))
        .arg("--encoder")
        .arg(data.join("encoder-v4.json"))
        .output()
        .unwrap();
    assert!(!o.status.success());
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(err.contains("is not the network's"), "{err}");
    // v4's own files pass the check, and it names their schema.
    let ok = Command::new(env!("CARGO_BIN_EXE_eval_games"))
        .args(["--check", "--a", "v4", "--b", "standin", "--a-net"])
        .arg(data.join("v4-net"))
        .arg("--encoder")
        .arg(data.join("encoder-v4.json"))
        .output()
        .unwrap();
    assert!(ok.status.success(), "{}", String::from_utf8_lossy(&ok.stderr));
    let v: Value = serde_json::from_slice(&ok.stdout).unwrap();
    assert_eq!(v["a"]["scorer"]["schema_id"], "c0f664345fa4dbb4c6bc46ec1573f33df029275b3587a0fe7d813bf2d2fade7a");
}
