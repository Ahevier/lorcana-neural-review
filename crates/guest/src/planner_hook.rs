//! Read-only hooks for this project's own Rust planner at the referee's table: the
//! `planner_guest` binary of `crates/planner`, which answers `decide` with a chooser instead of
//! the first offered action. It is not the black-box guest of AGENTS.md ("Guest matches").
//!
//! They expose, unchanged, what the self-check already uses: which decisions it compares, and
//! the canonical key it gives an engine move and a referee action
//! (`kind|index|source|target|exerted`, board slots written as the referee's uids). A move the
//! planner picks therefore maps back to a referee action id exactly as `self_check_diff` pairs the
//! two lists. Additive only: the adapter never calls this module, and nothing here changes what
//! `Session` replies, checks or logs.

use std::collections::{HashMap, HashSet};

use lorcana_engine::{Game, How, Move};
use serde_json::{json, Value};

/// The decisions the self-check compares, and so the ones `Session::load_position` is for: those
/// offering a main-phase move (ink, play, shift, sing, quest, challenge, move, activate, boost,
/// end). The others (a triggered ability to resolve, the pending card, a choice inside an effect)
/// stop in the middle of resolving something, which the rebuilt position (`Game::from_visible`:
/// the main phase, nothing pending, an empty bag) cannot hold.
pub fn is_main_decision(actions: &[Value]) -> bool {
    actions.iter().any(|action| super::is_main_kind(super::action_kind(action)))
}

/// The self-check's canonical form of the moves at one rebuilt position.
pub struct Canon {
    slot_to_uid: HashMap<u8, u32>,
}

impl Canon {
    /// `uid_to_slot` is the map `Session::load_position` returned with the position.
    pub fn new(uid_to_slot: &HashMap<u32, u8>) -> Self {
        Self { slot_to_uid: super::invert(uid_to_slot) }
    }

    /// An engine move's key and body, as `engine_canon` gives them. `None` for the moves the
    /// self-check doesn't compare: `Choose`, `Decline`, `Mulligan` and `PlayRule`.
    pub fn engine(&self, mv: Move, game: &Game) -> Option<(String, Value)> {
        super::engine_canon(mv, game, &self.slot_to_uid)
    }
}

/// The board cards the referee's `decide` message shows exerted, by uid: the self-check's view of
/// a Shift's bases (a Shift onto an exerted card enters play exerted, rule 8.10.2), which
/// `referee_canon` and `referee_ext` take.
pub fn referee_exerted(message: &Value) -> HashSet<u32> {
    super::referee_exerted(message)
}

/// A referee action's key and body, as `referee_canon` gives them. `None` for the kinds the
/// self-check doesn't compare (`resolve`, `vm_*` choices, `play_rule`, ...). `exerted_uids` is
/// `referee_exerted` of the action's message.
pub fn referee_canon(action: &Value, game: &Game, exerted_uids: &HashSet<u32>) -> Option<(String, Value)> {
    super::referee_canon(action, game, exerted_uids)
}

// --- keys the self-check doesn't use --------------------------------------------------------------
//
// Added for the chooser only. The self-check's keys above (`engine_canon`, `referee_canon`) are
// unchanged and still decide what the self-check compares.

impl Canon {
    /// `engine` for every move, plus a key for a play by permission (`Move::PlayRule`), which the
    /// self-check leaves out: `play_rule|zone|index|onto|exerted|cost`, with the zone written as
    /// the referee writes it (`hand`, `discard`, `under`), `onto` the uid a shift goes onto (-1
    /// for none) and `cost` the discard card put on the bottom to pay (-1 for none).
    pub fn engine_ext(&self, mv: Move, game: &Game) -> Option<(String, Value)> {
        let Move::PlayRule { zone, index, how, cost, .. } = mv else {
            return self.engine(mv, game);
        };
        let seat = game.to_move();
        let card = game
            .zone_card(seat, zone, index)
            .map(|c| game.db.cards[c as usize].full_name.clone())
            .unwrap_or_default();
        let uid = |slot: u8| self.slot_to_uid.get(&slot).map(|u| *u as i64).unwrap_or(-1);
        let (onto, exerted) = match how {
            How::Cast { exerted } => (-1, exerted),
            How::Shift { onto, exerted } => (uid(onto), exerted),
            How::Duo { a, .. } => (uid(a), false),
            How::Sing { a, .. } => (uid(a), false),
            How::SingAll | How::Together => (-1, false),
        };
        // As `engine_canon`: only a Shift has a base, and the engine's state says whether it is
        // exerted.
        let onto_exerted = matches!(how, How::Shift { onto, .. } if game.test_exerted(onto));
        let exerted = if card.is_empty() { exerted } else { super::normalize_exerted(&card, exerted, onto_exerted, game) };
        let zone_name = match zone {
            0 => "hand",
            1 => "discard",
            2 => "under",
            _ => "other",
        };
        let cost = if cost == 255 { -1 } else { cost as i64 };
        play_rule_key(zone_name, index as i64, onto, exerted, cost, &card)
    }
}

/// `referee_canon` for every action, plus the key `Canon::engine_ext` gives a play by permission
/// (`play_rule`): the zone, the index there, the card a shift goes onto (`source`, else `target`),
/// whether it enters exerted by choice, and the discard card paid (`bottom_cost_index`).
/// `exerted_uids` is `referee_exerted` of the action's message: the base a shift goes onto is
/// exerted in the referee's view.
pub fn referee_ext(action: &Value, game: &Game, exerted_uids: &HashSet<u32>) -> Option<(String, Value)> {
    if super::action_kind(action) != "play_rule" {
        return super::referee_canon(action, game, exerted_uids);
    }
    let card = action.get("card").and_then(|v| v.as_str()).unwrap_or("").to_string();
    let zone = action.get("zone").and_then(|v| v.as_str()).unwrap_or("hand");
    let index = super::action_index(action).unwrap_or(-1);
    let onto = super::action_uid(action, "source")
        .or_else(|| super::action_uid(action, "target"))
        .map(|n| n as i64)
        .unwrap_or(-1);
    let exerted = action.get("exerted").and_then(|v| v.as_bool()).unwrap_or(false);
    let onto_exerted = onto >= 0 && exerted_uids.contains(&(onto as u32));
    let exerted = if card.is_empty() { exerted } else { super::normalize_exerted(&card, exerted, onto_exerted, game) };
    let cost = action.get("bottom_cost_index").and_then(|v| v.as_i64()).unwrap_or(-1);
    play_rule_key(zone, index, onto, exerted, cost, &card)
}

fn play_rule_key(zone: &str, index: i64, onto: i64, exerted: bool, cost: i64, card: &str) -> Option<(String, Value)> {
    let key = format!("play_rule|{zone}|{index}|{onto}|{exerted}|{cost}");
    let body = json!({"kind": "play_rule", "card": card, "zone": zone, "index": index, "source": onto,
                      "exerted": exerted, "cost": cost});
    Some((key, body))
}
