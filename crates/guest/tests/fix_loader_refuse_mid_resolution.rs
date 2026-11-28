//! Unit loader_refuse_mid_resolution (known issue D10, part 5, first step): the position loader
//! (`Session::load_position`, and the self-check, which rebuilds positions the same way) builds a
//! settled main-phase position from every `decide` message (`Game::from_visible`: nothing
//! resolving, an empty bag, no challenge, no song being sung), so a message sent from inside a
//! resolution loaded as another game, silently. The rules make what is resolving part of the game
//! state (references/rules-2026-10.txt):
//! - 1.7.2: "Effects, turn actions (see section 4), and game actions (see 1.7.1) must fully resolve
//!   before the next effect, turn action, or game action can happen."
//! - 1.7.4: triggered abilities wait to resolve in the bag; 7.7.4.2: "If any of those triggered
//!   abilities are from the active player, they choose any one of their triggered effects and fully
//!   resolve it"; 7.7.4.3: that player "continues to resolve their effects from the bag until that
//!   player has no more triggered abilities in the bag to resolve."
//! - 4.3.3.2: an action's "effect resolves immediately"; 6.1.3 (and 1.7.3): "All choices for effects
//!   are made as the effect resolves."
//! - 8.12.2: "When playing a song using Sing Together, add the ink costs of one or more of your ready
//!   characters together."
//! - 4.6.5: "challenges" triggered abilities resolve from the bag, and "Once all effects in the bag
//!   have resolved, the challenge moves to the Challenge Damage step."
//! The loader now refuses such a message, loudly, with an error naming what it can't rebuild, and a
//! settled main-phase message loads as before. The self-check reports every decision it skips, with
//! its reason, instead of skipping the decisions inside a resolution without a word.
//!
//! The messages are the referee's own (fixtures/loader_refuse_mid_resolution.jsonl): each scenario is
//! the `game_start` and every `decide` the guest (seat 0) gets, built by planner/guest_match.py's
//! `state_view`, `action_list`, `prompt_for` and `public_move`, from a settled main-phase position (the
//! first decide) to a decision inside a resolution (the last). Regenerate it from the lab root with
//!   python3 -B -m rules_tests.test_loader_refuse_mid_resolution --write-fixture <this crate>/tests/fixtures/loader_refuse_mid_resolution.jsonl

use std::io::Write;
use std::process::{Command, Stdio};

use lorcana_guest::Session;
use serde_json::{json, Value};

const FIXTURE: &str = include_str!("fixtures/loader_refuse_mid_resolution.jsonl");

const SCENARIOS: [&str; 5] = [
    "two_banish_triggers",
    "fire_the_cannons_target",
    "develop_your_brain_choice",
    "sing_together_partway",
    "challenge_with_trigger",
];

/// The referee's messages of one scenario, in the order the guest got them.
fn transcript(test: &str) -> Vec<Value> {
    let messages: Vec<Value> = FIXTURE
        .lines()
        .filter(|line| !line.trim().is_empty())
        .map(|line| serde_json::from_str::<Value>(line).expect("fixture line is JSON"))
        .filter(|row| row["test"] == test)
        .map(|row| row["message"].clone())
        .collect();
    assert!(messages.len() >= 3, "no scenario {test} in the fixture");
    messages
}

fn is_mid_resolution(message: &Value) -> bool {
    let state = &message["state"];
    let listed = |key: &str| state[key].as_array().is_some_and(|items| !items.is_empty());
    listed("bag") || listed("pending") || !state["choice"].is_null() || !state["singing"].is_null()
}

/// A session that got every message of `test` but the last one, and that last `decide`.
fn at_decision(test: &str) -> (Session, Value) {
    let mut messages = transcript(test);
    let last = messages.pop().unwrap();
    let mut s = Session::new();
    for message in &messages {
        let reply = s.reply(message);
        let want = if message["type"] == "game_start" { "ready" } else { "choose" };
        assert_eq!(reply["type"], want, "{test}: {reply}");
    }
    (s, last)
}

/// The last decision of `test` is refused, with an error naming each of `names`.
fn refused(test: &str, names: &[&str]) -> String {
    let (s, m) = at_decision(test);
    assert!(is_mid_resolution(&m), "{test}: the fixture's last decision is inside a resolution");
    let error = match s.load_position(&m) {
        Ok(_) => panic!(
            "{test}: a decision inside a resolution loaded as a settled main-phase position (Game::from_visible), \
             with what was resolving lost; it must be refused"
        ),
        Err(error) => error,
    };
    for name in names {
        assert!(error.contains(name), "{test}: the refusal names {name:?}: {error}");
    }
    error
}

/// Fire the Cannons! ("Deal 2 damage to chosen character.") banished the active player's own Kuzco -
/// Wanted Llama (OK, WHERE AM I? "When this character is banished, you may draw a card.") while
/// Belle - Snowfield Strategist (WINTER STOCKPILE "Whenever one of your characters is banished, you
/// may put that card from your discard into your inkwell facedown and exerted.") is in play: both
/// wait in the bag (1.7.4), and the active player resolves one, then the other (7.7.4.2, 7.7.4.3).
#[test]
fn kuzco_and_belle_waiting_in_the_bag_are_refused() {
    refused(
        "two_banish_triggers",
        &["2 triggered abilities wait in the bag", "Kuzco - Wanted Llama", "Belle - Snowfield Strategist", "7.7.4"],
    );
}

/// Fire the Cannons! has been played and paid for, and its effect resolves (4.3.3.2): it waits for
/// its target, chosen as the effect resolves (6.1.3).
#[test]
fn fire_the_cannons_waiting_for_its_target_is_refused() {
    refused("fire_the_cannons_target", &["an effect is resolving", "Fire the Cannons!", "6.1.3"]);
}

/// Develop Your Brain ("Look at the top 2 cards of your deck. Put one into your hand and the other on
/// the bottom of your deck.") is resolving and its player chooses the card to keep (1.7.3, 6.1.3).
#[test]
fn develop_your_brain_choosing_the_card_to_keep_is_refused() {
    refused("develop_your_brain_choice", &["a choice is being made", "reveal_take", "Develop Your Brain", "6.1.3"]);
}

/// A Pirate's Life ("Sing Together 6 … Each opponent loses 2 lore. You gain 2 lore.") is being sung
/// together by the four Abigail & Amelia - Gossiping Geese (cost 2 each), the first singer (uid 1)
/// chosen: the singers' costs are added until they reach 6 (8.12.2).
#[test]
fn a_pirates_life_partway_through_sing_together_is_refused() {
    refused("sing_together_partway", &["sung together", "A Pirate's Life", "total 6 needed", "singers [1]", "8.12.2"]);
}

/// Abigail & Amelia - Gossiping Geese challenge an exerted Olaf - Friendly Snowman, and Queen of
/// Hearts - Sensing Weakness's LET THE GAME BEGIN ("Whenever one of your characters challenges
/// another character, you may draw a card.") waits in the bag: the challenge moves to its Challenge
/// Damage step once the bag is empty (4.6.5). The protocol doesn't show the challenge; the refusal
/// names the bag, and the challenge that waits for it.
#[test]
fn a_challenge_waiting_on_queen_of_hearts_is_refused() {
    refused(
        "challenge_with_trigger",
        &["1 triggered ability waits in the bag", "Queen of Hearts - Sensing Weakness", "Challenge Damage step", "4.6.5"],
    );
}

/// Control: each scenario's first decision is a settled main-phase position (an empty bag, nothing
/// pending, no choice, no song being sung). It still loads, and the self-check finds the loaded
/// position's moves the same as the referee's.
#[test]
fn a_settled_main_phase_message_still_loads() {
    for test in SCENARIOS {
        let messages = transcript(test);
        let first = &messages[1];
        assert_eq!((first["type"].as_str(), first["decision"].as_i64()), (Some("decide"), Some(1)));
        assert!(!is_mid_resolution(first), "{test}: the first decision is settled");
        let mut s = Session::new();
        assert_eq!(s.reply(&messages[0])["type"], "ready");
        s.load_position(first).unwrap_or_else(|error| panic!("{test}: a settled message loads: {error}"));
        s.set_self_check(true);
        assert_eq!(s.reply(first)["type"], "choose");
        assert_eq!((s.checked_count(), s.mismatch_count()), (1, 0), "{test}: compared, with no mismatch");
    }
}

/// With the self-check on, every decision is compared or reported as skipped: each scenario's settled
/// decision is compared, and every decision inside a resolution is skipped and counted. So are the
/// referee's own messages in data/guest-protocol-sample.jsonl: 36 of its 46 decisions offer
/// main-phase moves, and the other 10 are inside a resolution (9 with abilities in the bag, 1 with an
/// effect resolving).
#[test]
fn the_self_check_counts_every_decision_it_skips() {
    for test in SCENARIOS {
        let messages = transcript(test);
        let inside = messages.iter().filter(|m| m["type"] == "decide" && is_mid_resolution(m)).count() as u32;
        assert!(inside >= 1);
        let mut s = Session::new();
        s.set_self_check(true);
        for message in &messages {
            s.reply(message);
        }
        assert_eq!(s.checked_count(), 1, "{test}: the settled decision is compared");
        assert_eq!(s.skipped_count(), inside, "{test}: each decision inside a resolution is skipped, and counted");
        assert_eq!(s.mismatch_count(), 0, "{test}");
    }
    let sample = std::fs::read_to_string(
        std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../data/guest-protocol-sample.jsonl"),
    )
    .expect("protocol sample");
    let mut s = Session::new();
    s.set_self_check(true);
    let mut decisions = 0;
    for line in sample.lines().filter(|line| !line.trim().is_empty()) {
        let record: Value = serde_json::from_str(line).expect("sample line is JSON");
        if record["dir"] != "to_guest" {
            continue;
        }
        decisions += (record["message"]["type"] == "decide") as u32;
        s.reply(&record["message"]);
    }
    assert_eq!(decisions, 46);
    assert_eq!((s.checked_count(), s.skipped_count()), (36, 10), "protocol sample: compared, skipped");
}

/// The `lorcana-guest` binary with LORCANA_SELF_CHECK=1, as planner/loader_check.py and
/// planner/engine_check.py run it: its stderr has one `self-check skipped: decision N: <reason>` line
/// for each decision inside a resolution, naming what it is in the middle of, and none for the
/// settled one.
#[test]
fn the_guest_binary_prints_each_skipped_decision_with_its_reason() {
    let reasons = [
        ("two_banish_triggers", vec![(2, "an effect is resolving"), (3, "wait in the bag")]),
        ("fire_the_cannons_target", vec![(2, "an effect is resolving")]),
        ("develop_your_brain_choice", vec![(2, "an effect is resolving"), (3, "a choice is being made")]),
        ("sing_together_partway", vec![(2, "sung together"), (3, "sung together")]),
        ("challenge_with_trigger", vec![(2, "Challenge Damage step")]),
    ];
    for (test, want) in reasons {
        let mut messages = vec![json!({"type": "hello", "protocol": "lorcana-guest/1", "referee": "lorcana-lab",
                                       "decision_timeout_seconds": 30})];
        messages.extend(transcript(test));
        messages.push(json!({"type": "bye"}));
        let input: String = messages.iter().map(|m| format!("{m}\n")).collect();
        let mut child = Command::new(env!("CARGO_BIN_EXE_lorcana-guest"))
            .env("LORCANA_SELF_CHECK", "1")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .expect("start lorcana-guest");
        let mut stdin = child.stdin.take().unwrap();
        let writer = std::thread::spawn(move || stdin.write_all(input.as_bytes()));
        let output = child.wait_with_output().expect("lorcana-guest output");
        writer.join().unwrap().expect("write the messages");
        assert!(output.status.success(), "{test}: {output:?}");
        let stderr = String::from_utf8_lossy(&output.stderr);
        let skipped: Vec<&str> = stderr.lines().filter(|line| line.starts_with("self-check skipped")).collect();
        assert_eq!(skipped.len(), want.len(), "{test}: one line per decision inside a resolution: {stderr}");
        for ((decision, reason), line) in want.iter().zip(&skipped) {
            assert!(
                line.starts_with(&format!("self-check skipped: decision {decision}: ")) && line.contains(reason),
                "{test}: decision {decision} reported with {reason:?}: {line}"
            );
        }
    }
}
