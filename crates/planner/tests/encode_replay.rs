//! Two recorded games replayed by `encode_check`'s own code, compared with the features
//! planner/encode.py computed for them (crates/planner/data/encoder-v4.fixture.jsonl, written by
//! `python3 -B -m planner.rust_encode_parity --records-only`):
//!
//! * guest-grok2-v4-20261117/g0539, segments 0-33: John Silver - Alien Pirate gives an opposing
//!   character Reckless "during their next turn" (segment 27); Python shows it only on that turn
//!   (segments 28-32), which is what `encode_character` counts.
//! * corpus-r1/c05709, segments 0-18, with the positions inside segments: Un Poco Loco returns two
//!   characters to their player's hand, and this engine puts them there in the other order
//!   (segment 18). The hand's card sum is a float32 sum in hand order, so that one position
//!   matches only once the hand has Python's order.
//!
//! planner/rust_encode_parity.py runs the same comparison on every recorded game.

#[allow(dead_code)]
#[path = "../src/bin/encode_check.rs"]
mod check;

use lorcana_planner::encode::Encoder;
use serde_json::Value;

#[test]
fn recorded_positions_match_python_bit_for_bit() {
    let db = lorcana_engine::db();
    let enc = Encoder::v4();
    let mut games = Vec::new();
    for line in include_str!("../data/encoder-v4.fixture.jsonl").lines() {
        let record: Value = serde_json::from_str(line).expect("fixture line");
        let mut kept = Vec::new();
        let result = check::run_game(&db, &enc, &record, &mut kept, 0);
        let game = record["game"].as_str().unwrap_or("?").to_string();
        assert_eq!(result["status"], "ok", "{game}: {result}");
        games.push((game, result));
    }
    let n = |r: &Value, part: &str, key: &str| r[part][key].as_u64().unwrap_or(u64::MAX);
    let (g0539, c05709) = (&games[0], &games[1]);
    assert_eq!(g0539.0, "guest-grok2-v4-20261117/g0539");
    assert_eq!(n(&g0539.1, "encode", "positions"), 70, "{}", g0539.1);
    assert_eq!(n(&g0539.1, "encode", "exact"), 70, "{}", g0539.1);
    assert_eq!(c05709.0, "corpus-r1/c05709");
    assert_eq!(n(&c05709.1, "encode", "positions"), 40, "{}", c05709.1);
    assert_eq!(n(&c05709.1, "encode", "exact"), 39, "{}", c05709.1);
    assert_eq!(n(&c05709.1, "encode", "exact_aligned"), 1, "the Un Poco Loco hand order: {}", c05709.1);
    // Positions inside segments this engine reaches too (same summary, waiting triggers and player
    // to act, not at a free move); the other 6 are stops only Python makes.
    assert_eq!(n(&c05709.1, "inside", "positions"), 6, "{}", c05709.1);
    assert_eq!(n(&c05709.1, "inside", "exact"), 6, "{}", c05709.1);
    assert_eq!(n(&c05709.1, "inside", "unmatched"), 6, "{}", c05709.1);
    for (game, r) in &games {
        assert_eq!(n(r, "encode", "mismatched"), 0, "{game}: {r}");
        assert_eq!(n(r, "inside", "mismatched"), 0, "{game}: {r}");
    }
}
