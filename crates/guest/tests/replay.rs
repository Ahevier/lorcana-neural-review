use std::fs;
use std::time::Instant;

use lorcana_guest::{pool_coverage, Session};
use serde_json::Value;

fn sample_path() -> std::path::PathBuf {
    std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../data/guest-protocol-sample.jsonl")
}

fn pool_path() -> std::path::PathBuf {
    std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../data/core_pool.txt")
}

#[test]
fn replay_sample_answers_only_offered_actions() {
    let text = fs::read_to_string(sample_path()).expect("sample game");
    let mut session = Session::new();
    session.set_self_check(true);
    let mut inbound = 0usize;
    let mut decisions = 0usize;
    let mut elapsed_ms = 0u128;
    for (line_no, line) in text.lines().enumerate() {
        let record: Value = serde_json::from_str(line).unwrap_or_else(|err| panic!("line {}: {err}", line_no + 1));
        if record["dir"] != "to_guest" {
            continue;
        }
        inbound += 1;
        let message = &record["message"];
        let started = Instant::now();
        let reply = session.reply(message);
        elapsed_ms += started.elapsed().as_millis();
        let kind = message["type"].as_str().unwrap_or("");
        match kind {
            "hello" => {
                assert_eq!(reply["protocol"], "lorcana-guest/1");
                assert!(reply["name"].as_str().unwrap_or("").len() > 0);
            }
            // Every card of the sample is known: an unsupported game would skip the self-check.
            "game_start" => assert_eq!(reply["type"], "ready", "{reply}"),
            "mulligan" => {
                let hand = message["hand"].as_array().expect("hand");
                let put_back = reply["put_back"].as_array().expect("put_back");
                for pos in put_back {
                    let pos = pos.as_u64().expect("index") as usize;
                    assert!(pos < hand.len(), "put_back {pos} outside a hand of {}", hand.len());
                }
            }
            "decide" => {
                decisions += 1;
                assert_eq!(reply["type"], "choose");
                assert_eq!(reply["decision"], message["decision"]);
                let action = reply["action"].as_i64().expect("action id");
                let offered: Vec<i64> = message["actions"]
                    .as_array()
                    .expect("actions")
                    .iter()
                    .map(|a| a["id"].as_i64().expect("id"))
                    .collect();
                assert!(
                    offered.contains(&action),
                    "decision {} replied {action}, not in {offered:?}",
                    message["decision"]
                );
                assert!(
                    reply.get("disagreement").is_none(),
                    "decision {} disagreed: {}",
                    message["decision"],
                    reply["disagreement"]
                );
            }
            "game_over" => assert_eq!(reply["type"], "ok"),
            "bye" => assert_eq!(reply["type"], "bye"),
            other => panic!("unexpected message {other}"),
        }
    }
    assert_eq!(inbound, 51, "sample has 51 referee messages");
    assert!(decisions > 0);
    let average = elapsed_ms as f64 / decisions as f64;
    eprintln!("replay decisions {decisions}, average {average:.1} ms");
    assert!(average < 5_000.0, "decisions averaged {average:.0} ms");
    // 36 of the 46 decisions offer main-phase moves; the self-check compares each of them (it is
    // skipped, and would find no mismatch, when the position can't be rebuilt).
    assert_eq!(session.checked_count(), 36, "protocol sample decisions the self-check compared");
    assert_eq!(session.mismatch_count(), 0, "protocol sample self-check mismatches");
    eprintln!("protocol sample self-check mismatches: {}", session.mismatch_count());
}

#[test]
fn core_pool_card_mapping() {
    let text = fs::read_to_string(pool_path()).expect("core pool");
    let session = Session::new();
    let coverage = pool_coverage(session.db(), text.lines());
    eprintln!(
        "core pool {} playable {} unimplemented {} missing {}",
        coverage.pool, coverage.playable, coverage.unimplemented, coverage.missing
    );
    if !coverage.examples.is_empty() {
        eprintln!("examples: {}", coverage.examples.join(", "));
    }
    assert_eq!(coverage.pool, 1227);
    assert_eq!(coverage.missing, 0, "every lab card name exists in our database");
    assert_eq!(coverage.playable, 1227, "every Core card has an embedded program");
    assert_eq!(coverage.unimplemented, 0);
}

#[test]
fn crash_input_g0021_replies_without_overflow_or_disagreement() {
    let text = include_str!("fixtures/crash-input-g0021.jsonl");
    let mut session = Session::new();
    session.set_self_check(true);
    let mut decides = 0u32;
    for line in text.lines().filter(|l| !l.trim().is_empty()) {
        let message: Value = serde_json::from_str(line).expect("crash input json");
        let reply = session.reply(&message);
        if message["type"] == "decide" {
            decides += 1;
            assert_eq!(reply["type"], "choose", "decision {}", message["decision"]);
            assert_eq!(reply["decision"], message["decision"]);
            let action = reply["action"].as_i64().expect("action");
            let offered: Vec<i64> = message["actions"]
                .as_array()
                .unwrap()
                .iter()
                .map(|a| a["id"].as_i64().unwrap())
                .collect();
            assert!(offered.contains(&action), "decision {} action {action} not in {offered:?}", message["decision"]);
            assert!(
                reply.get("disagreement").is_none(),
                "decision {} disagreed: {}",
                message["decision"],
                reply["disagreement"]
            );
        }
    }
    assert_eq!(decides, 22);
    // 18 of the 22 decisions offer main-phase moves; each must have been compared.
    assert_eq!(session.checked_count(), 18, "crash input decisions the self-check compared");
    assert_eq!(session.mismatch_count(), 0, "crash input self-check mismatches");
    eprintln!("crash input self-check mismatches: {}", session.mismatch_count());
}
