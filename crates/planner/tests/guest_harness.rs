//! The `planner_guest` binary (this project's own Rust planner, not the black-box guest) replays
//! recorded referee messages: one valid reply per message, the adapter's self-check unchanged,
//! and every chosen move mapped back to the referee action the self-check pairs it with.

use std::collections::{HashMap, HashSet};
use std::io::Write;
use std::process::{Command, Stdio};

use lorcana_guest::planner_hook::{self, Canon};
use lorcana_guest::Session;
use serde_json::{json, Value};

fn data(path: &str) -> std::path::PathBuf {
    std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..").join(path)
}

/// The referee's side of the protocol sample: 51 messages, 46 of them decisions.
fn sample_messages() -> Vec<Value> {
    let text = std::fs::read_to_string(data("data/guest-protocol-sample.jsonl")).expect("protocol sample");
    text.lines()
        .map(|line| serde_json::from_str::<Value>(line).expect("sample line"))
        .filter(|record| record["dir"] == "to_guest")
        .map(|record| record["message"].clone())
        .collect()
}

fn crash_messages() -> Vec<Value> {
    let text = std::fs::read_to_string(data("crates/guest/tests/fixtures/crash-input-g0021.jsonl")).expect("crash input");
    text.lines().filter(|l| !l.trim().is_empty()).map(|l| serde_json::from_str(l).expect("crash line")).collect()
}

struct Run {
    replies: Vec<Value>,
    stderr: Vec<String>,
}

impl Run {
    fn logs(&self, kind: &str) -> Vec<Value> {
        self.stderr
            .iter()
            .filter(|line| line.starts_with('{'))
            .filter_map(|line| serde_json::from_str::<Value>(line).ok())
            .filter(|v| v["type"] == kind)
            .collect()
    }
}

fn run(args: &[&str], self_check: bool, messages: &[Value]) -> Run {
    let mut command = Command::new(env!("CARGO_BIN_EXE_planner_guest"));
    command.args(args).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped());
    command.env_remove("PLANNER_GUEST_LOG");
    if self_check {
        command.env("LORCANA_SELF_CHECK", "1");
    } else {
        command.env_remove("LORCANA_SELF_CHECK");
    }
    let mut child = command.spawn().expect("spawn planner_guest");
    let input: String = messages.iter().map(|m| serde_json::to_string(m).unwrap() + "\n").collect();
    let mut stdin = child.stdin.take().unwrap();
    let writer = std::thread::spawn(move || {
        stdin.write_all(input.as_bytes()).expect("write messages");
    });
    let output = child.wait_with_output().expect("planner_guest output");
    writer.join().unwrap();
    let stderr = String::from_utf8_lossy(&output.stderr).lines().map(str::to_string).collect::<Vec<_>>();
    assert!(output.status.success(), "planner_guest exited {:?}\n{}", output.status, stderr.join("\n"));
    assert!(!stderr.iter().any(|l| l.contains("panicked")), "planner_guest panicked:\n{}", stderr.join("\n"));
    let replies = String::from_utf8(output.stdout)
        .expect("ascii replies")
        .lines()
        .map(|line| serde_json::from_str::<Value>(line).expect("one JSON reply per line"))
        .collect();
    Run { replies, stderr }
}

fn offered_ids(message: &Value) -> Vec<i64> {
    message["actions"].as_array().unwrap().iter().map(|a| a["id"].as_i64().unwrap()).collect()
}

/// One reply per message, of the type the protocol asks for, and every action an offered id.
fn check_replies(messages: &[Value], run: &Run) {
    assert_eq!(run.replies.len(), messages.len(), "one reply per message");
    for (message, reply) in messages.iter().zip(&run.replies) {
        match message["type"].as_str().unwrap() {
            "hello" => {
                assert_eq!(reply["protocol"], "lorcana-guest/1");
                let name = reply["name"].as_str().unwrap();
                assert!(name.contains("not the black-box guest") && name.len() <= 80, "{name}");
            }
            "game_start" => assert_eq!(reply["type"], "ready", "{reply}"),
            "mulligan" => assert_eq!(reply, &json!({"type": "mulligan", "put_back": []})),
            "decide" => {
                assert_eq!(reply["type"], "choose");
                assert_eq!(reply["decision"], message["decision"]);
                let action = reply["action"].as_i64().expect("action id");
                assert!(offered_ids(message).contains(&action), "decision {}: {action}", message["decision"]);
                assert!(reply.get("disagreement").is_none(), "{reply}");
            }
            "game_over" => assert_eq!(reply["type"], "ok"),
            "bye" => assert_eq!(reply["type"], "bye"),
            other => panic!("unexpected message {other}"),
        }
    }
}

/// A fresh adapter session that has seen the game's start, to rebuild positions independently.
fn session_for(messages: &[Value]) -> Session {
    let mut session = Session::new();
    for message in messages.iter().filter(|m| m["type"] == "hello" || m["type"] == "game_start") {
        session.reply(message);
    }
    session
}

/// At every free move the reply is the engine move the binary logged: same kind of move and same
/// card. Where the position was rebuilt (not followed), the first chooser's move is also the first
/// engine move, in the engine's order, whose canonical key the referee offers, re-derived here
/// independently through `planner_hook` on a fresh rebuild.
fn check_free_moves(messages: &[Value], run: &Run, first: bool) -> (usize, usize) {
    let session = session_for(messages);
    let logged: HashMap<i64, Value> =
        run.logs("planner_guest_decision").into_iter().map(|d| (d["decision"].as_i64().unwrap(), d)).collect();
    let (mut checked, mut rebuilt) = (0, 0);
    for (message, reply) in messages.iter().zip(&run.replies) {
        if message["type"] != "decide" {
            continue;
        }
        let actions = message["actions"].as_array().unwrap();
        if !planner_hook::is_main_decision(actions) {
            continue;
        }
        let chosen = reply["action"].as_i64().unwrap();
        let action = actions.iter().find(|a| a["id"].as_i64() == Some(chosen)).unwrap();
        let log = &logged[&message["decision"].as_i64().unwrap()];
        let engine = log["engine_moves"][0].as_str().unwrap_or("");
        let kind = action["kind"].as_str().unwrap();
        let expected = match kind {
            "ink" => "ink ",
            "play" | "shift" | "sing" | "begin_singing" | "play_rule" => "play ",
            "quest" => "quest with ",
            "challenge" => "challenge ",
            "move" => "move ",
            "activate" => "activate ",
            "boost" => "boost ",
            "end" => "end turn",
            other => panic!("unexpected free move {other}"),
        };
        assert!(engine.starts_with(expected), "decision {}: engine {engine:?} for {kind}", message["decision"]);
        if let Some(card) = action["card"].as_str() {
            assert!(engine.contains(card), "decision {}: engine {engine:?} for {card}", message["decision"]);
        }
        checked += 1;
        if first && log["position"] == "rebuilt" {
            let (game, uid_to_slot) = session.load_position(message).expect("position rebuilds");
            let canon = Canon::new(&uid_to_slot);
            let exerted = planner_hook::referee_exerted(message);
            let offered: HashMap<String, Vec<i64>> = actions.iter().fold(HashMap::new(), |mut map, a| {
                if let Some((key, _)) = planner_hook::referee_ext(a, &game, &exerted) {
                    map.entry(key).or_default().push(a["id"].as_i64().unwrap());
                }
                map
            });
            let first = game
                .legal()
                .as_slice()
                .iter()
                .find_map(|&mv| canon.engine_ext(mv, &game).map(|(key, _)| key).filter(|key| offered.contains_key(key)))
                .expect("some engine move is offered");
            assert!(offered[&first].contains(&chosen), "decision {}: played {chosen}, first offered move is {first}", message["decision"]);
            rebuilt += 1;
        }
    }
    (checked, rebuilt)
}

fn game_line(run: &Run) -> Value {
    let lines = run.logs("planner_guest_game");
    assert_eq!(lines.len(), 1, "one planner_guest_game line per game");
    lines[0].clone()
}

#[test]
fn sample_game_with_the_first_chooser() {
    let messages = sample_messages();
    assert_eq!(messages.len(), 51);
    let run = run(&["--chooser", "first", "--log-decisions"], true, &messages);
    check_replies(&messages, &run);
    let (checked, rebuilt) = check_free_moves(&messages, &run, true);
    assert_eq!(checked, 36);
    assert!(rebuilt > 0 && rebuilt < 36, "{rebuilt} free moves on a rebuilt position");
    // The adapter's self-check ran unchanged: 36 main-phase decisions compared, no difference.
    assert!(run.logs("self_check").is_empty(), "{:?}", run.logs("self_check"));
    let game = game_line(&run);
    assert_eq!(game["guest"], "this project's Rust planner (not the black-box guest)");
    assert_eq!(game["decisions"], 46);
    // 36 free moves, 7 lone resolves, 3 choices inside effects steered on the position.
    assert_eq!(game["routes"]["chooser"], 36);
    assert_eq!(game["routes"]["forced"], 7);
    assert_eq!(game["routes"]["steered"], 3);
    for route in ["effect_fallback", "rebuild_failed", "wrong_seat", "no_paired_move", "out_of_range", "panic", "no_game"] {
        assert_eq!(game["routes"][route], 0, "{route}");
    }
    assert_eq!(game["effects"], json!({"steered": 3}));
    // The sample's moves are a random stand-in's: the position follows them through `moves`, and
    // is rebuilt only at the start of each turn of ours (after the opponent's) and once at the start.
    let positions = game["positions"].as_object().unwrap();
    assert_eq!(positions["followed"].as_u64().unwrap() as usize, 36 - rebuilt);
    for (reason, n) in positions {
        assert!(reason == "followed" || reason.starts_with("rebuilt: the opponent moved") || reason.starts_with("rebuilt: no position"),
                "{reason}: {n}");
    }
    // A fresh rebuild would have moved some permanent to another slot at some of them.
    assert!(game["slots"]["renumbered"].as_u64().unwrap() > 0);
    assert_eq!(game["after_steered"], json!({"agrees": 3}));
    assert_eq!(game["self_check"], json!({"enabled": true, "checked": 36, "mismatches": 0}));
    // Every engine move and every referee action at those decisions has its counterpart.
    let pairing = &game["pairing"];
    assert_eq!(pairing["engine_unoffered"], 0);
    assert_eq!(pairing["referee_unkeyed"], 0);
    assert_eq!(pairing["referee_keyed"], pairing["referee_reached"]);
    // The rebuilt zone sizes and totals are the referee's at every one of them.
    assert_eq!(game["rebuild_size_diffs"], 0);
    assert!(run.logs("planner_guest_rebuild").is_empty());
    assert_eq!(run.logs("planner_guest_decision").len(), 46);
    assert_eq!(run.logs("planner_guest_effect").len(), 3);
    assert!(run.logs("planner_guest_fallback").is_empty());
}

#[test]
fn random_chooser_is_seeded_and_stays_on_the_list() {
    let messages = sample_messages();
    let a = run(&["--chooser", "random", "--seed", "7"], false, &messages);
    let b = run(&["--chooser", "random", "--seed", "7"], false, &messages);
    let c = run(&["--chooser", "random", "--seed", "8"], false, &messages);
    for r in [&a, &b, &c] {
        check_replies(&messages, r);
        assert_eq!(game_line(r)["routes"]["chooser"], 36);
        assert_eq!(game_line(r)["self_check"]["enabled"], false);
        let line = game_line(r);
        let fell_back = line["routes"]["effect_fallback"].as_u64().unwrap();
        assert_eq!(line["routes"]["forced"].as_u64().unwrap() + line["routes"]["steered"].as_u64().unwrap() + fell_back, 10);
    }
    assert_eq!(a.replies, b.replies, "same seed, same game, same replies");
    assert_ne!(a.replies, c.replies, "another seed plays differently");
    // Not just the first action: it reaches moves the first chooser never plays.
    let first = run(&["--chooser", "first"], false, &messages);
    assert_ne!(a.replies, first.replies);
}

#[test]
fn crash_input_replays_to_the_end_of_input() {
    // No game_over or bye: the input just ends, as when a referee crashed.
    let messages = crash_messages();
    let run = run(&["--chooser", "first", "--log-decisions"], true, &messages);
    check_replies(&messages, &run);
    assert_eq!(check_free_moves(&messages, &run, true).0, 18);
    assert!(run.logs("self_check").is_empty());
    assert!(run.logs("planner_guest_game").is_empty(), "no game_over, no game line");
    assert_eq!(run.logs("planner_guest_exit").len(), 1);
    let random = self::run(&["--chooser", "random", "--seed", "3"], true, &messages);
    check_replies(&messages, &random);
}

#[test]
fn games_are_independent_within_one_process() {
    // The referee plays many games per process: the second copy of a game must be answered as if
    // it were the first (the random chooser reseeds from the game id at every game_start).
    let messages = sample_messages();
    let game: Vec<Value> = messages[1..messages.len() - 1].to_vec(); // game_start .. game_over
    let mut twice = vec![messages[0].clone()];
    twice.extend(game.iter().cloned());
    twice.extend(game.iter().cloned());
    twice.push(messages[messages.len() - 1].clone());
    let run = run(&["--chooser", "random", "--seed", "5"], true, &twice);
    check_replies(&twice, &run);
    let n = game.len();
    assert_eq!(run.replies[1..1 + n], run.replies[1 + n..1 + 2 * n]);
    let lines = run.logs("planner_guest_game");
    assert_eq!(lines.len(), 2);
    for line in &lines {
        assert_eq!(line["self_check"], json!({"enabled": true, "checked": 36, "mismatches": 0}), "per-game counts");
    }
}

#[test]
fn unsupported_game_and_stray_decide_fall_back_to_the_list() {
    let mut messages = sample_messages();
    let start = messages.iter_mut().find(|m| m["type"] == "game_start").unwrap();
    start["decks"][1].as_array_mut().unwrap().push(json!({"name": "No Such Card - Anywhere", "count": 1}));
    let run = run(&["--chooser", "first"], true, &messages[..2]);
    assert_eq!(run.replies[1]["type"], "unsupported");
    assert_eq!(run.replies[1]["unknown_cards"], json!(["No Such Card - Anywhere"]));
    // A referee never sends a decide for a skipped game; if one came, it is still answered legally.
    let decide = messages.iter().find(|m| m["type"] == "decide").unwrap().clone();
    let stray = self::run(&["--chooser", "first"], false, &[messages[0].clone(), decide.clone()]);
    assert_eq!(stray.replies[1]["action"], decide["actions"][0]["id"]);
    let fallback = stray.logs("planner_guest_fallback");
    assert_eq!(fallback.len(), 1);
    assert_eq!(fallback[0]["route"], "no_game");
    let ids: HashSet<i64> = offered_ids(&decide).into_iter().collect();
    assert!(ids.contains(&stray.replies[1]["action"].as_i64().unwrap()));
}

#[test]
fn pilot_chooser_plays_the_sample_and_reports_its_search() {
    // v4's turn search with the stand-in score: a functional check that a searching chooser runs
    // through the binary (free moves, choices inside effects, followed positions), not a measure
    // of strength. The sample's recorded moves are a random stand-in's, so most plans get broken
    // by moves the pilot didn't choose and it replans.
    let messages = sample_messages();
    let run = run(&["--chooser", "pilot", "--seed", "3", "--log-decisions"], true, &messages);
    check_replies(&messages, &run);
    check_free_moves(&messages, &run, false);
    let game = game_line(&run);
    assert_eq!(game["chooser"], "pilot:lore-board:w8:d12:k1:seed3");
    let report = &game["chooser_report"];
    assert!(report["searches"].as_u64().unwrap() > 0, "{report}");
    assert!(report["calls"].as_u64().unwrap() >= 36, "{report}");
    assert!(report["replans"].as_u64().unwrap() <= report["searches"].as_u64().unwrap());
    assert_eq!(game["routes"]["steered"], 3);
    assert!(run.logs("self_check").is_empty());
}

#[test]
fn v4_chooser_plays_the_sample_with_v4s_board_score() {
    // v4's turn search with v4's own board score (scorer::V4: the encoder + v4's network, from
    // crates/planner/data): the same functional check as the stand-in pilot above, not a measure
    // of strength. The chooser's name carries its settings so a transcript says what played.
    let messages = sample_messages();
    let run = run(&["--chooser", "v4", "--seed", "3", "--log-decisions"], true, &messages);
    check_replies(&messages, &run);
    check_free_moves(&messages, &run, false);
    let game = game_line(&run);
    assert_eq!(game["chooser"], "v4:w8:d12:k1:seed3");
    let report = &game["chooser_report"];
    assert!(report["searches"].as_u64().unwrap() > 0, "{report}");
    assert!(report["nodes"].as_u64().unwrap() > 0, "{report}");
    assert!(report["replans"].as_u64().unwrap() <= report["searches"].as_u64().unwrap());
    assert!(run.logs("self_check").is_empty());
}
