//! Adapter from the lab referee's `lorcana-guest/1` protocol to the rules engine.
//!
//! Each `decide` rebuilds the position and diffs our legal moves against the
//! referee when self-check is on. The reply is the first id in the offered
//! list. This package does not choose moves.

use std::collections::HashMap;
use std::time::Instant;

use lorcana_engine::{
    CardDb, Game, How, Move, RefereeEffect, SeenPermanent, SeenPlayer, KW_ADVENTUROUS, KW_ALERT, KW_BODYGUARD,
    KW_EVASIVE, KW_RECKLESS, KW_RUSH, KW_SINGER_BIT, KW_SUPPORT, KW_VANISH, KW_VOICELESS, KW_WARD,
    PERMIT_CHALLENGE_READY, RESTRICT_BE_CHALLENGED, RESTRICT_CHALLENGE, RESTRICT_CHALLENGE_DAMAGE,
    RESTRICT_DAMAGE_CHALLENGING, RESTRICT_MOVE, RESTRICT_QUEST, RESTRICT_READY, RESTRICT_SING, UNTIL_CHALLENGE,
    UNTIL_END, UNTIL_READY, UNTIL_START,
};
use serde_json::{json, Value};
pub mod planner_hook;

const PROTOCOL: &str = "lorcana-guest/1";
const NAME: &str = "lorcana-engine";
const VERSION: &str = "audit";

pub struct Session {
    db: std::sync::Arc<CardDb>,
    timeout: f64,
    table: Option<Table>,
    decisions: u32,
    decision_ms: u64,
    self_check: bool,
    mismatches: u32,
    /// Decisions whose self-check diff actually ran (a skipped rebuild is not counted).
    checks: u32,
    /// Decisions the self-check didn't compare, each reported on stderr with its reason
    /// (`checked_mismatches`): never skipped silently.
    skips: u32,
}

#[derive(Clone)]
struct Table {
    you: u8,
    first: u8,
    game: String,
    /// Expanded decklists, card indexes. Empty if the game was unsupported.
    decks: [Vec<u16>; 2],
    playable: bool,
}

impl Session {
    pub fn new() -> Self {
        Self::with_db(lorcana_engine::db())
    }

    /// A session on another card database (a test's edited copy of the catalog: a card text no
    /// Core card has). `new` uses the shipped one.
    pub fn with_db(db: std::sync::Arc<CardDb>) -> Self {
        Self {
            db,
            timeout: 30.0,
            table: None,
            decisions: 0,
            decision_ms: 0,
            self_check: false,
            mismatches: 0,
            checks: 0,
            skips: 0,
        }
    }

    /// When set, every decide diffs our legal moves against the referee list and
    /// logs one JSON object per mismatch. The diff is not used to pick a move.
    pub fn set_self_check(&mut self, enabled: bool) {
        self.self_check = enabled;
    }

    pub fn mismatch_count(&self) -> u32 {
        self.mismatches
    }

    /// How many decisions the self-check compared. A mismatch count of 0 means something only
    /// when this is not 0: the check is skipped when the position can't be rebuilt.
    pub fn checked_count(&self) -> u32 {
        self.checks
    }

    /// How many decisions the self-check didn't compare. Each was reported on stderr as it was
    /// skipped, with its reason (`self-check skipped: decision N: …`): a decision in the middle of a
    /// resolution, a position the loader couldn't rebuild, an unsupported game, a `decide` that
    /// offered no actions. With the self-check on, every decision is either compared or skipped.
    pub fn skipped_count(&self) -> u32 {
        self.skips
    }

    pub fn db(&self) -> &CardDb {
        &self.db
    }

    pub fn db_handle(&self) -> std::sync::Arc<CardDb> {
        self.db.clone()
    }

    pub fn timeout_seconds(&self) -> f64 {
        self.timeout
    }

    pub fn decision_count(&self) -> u32 {
        self.decisions
    }

    pub fn decision_millis(&self) -> u64 {
        self.decision_ms
    }

    fn from_parts(
        db: std::sync::Arc<CardDb>,
        timeout: f64,
        table: Option<Table>,
        decisions: u32,
        decision_ms: u64,
        self_check: bool,
        mismatches: u32,
    ) -> Self {
        Self { db, timeout, table, decisions, decision_ms, self_check, mismatches, checks: 0, skips: 0 }
    }

    pub fn copy_from(&mut self, other: &Self) {
        self.timeout = other.timeout;
        self.table = other.table.clone();
        self.decisions = other.decisions;
        self.decision_ms = other.decision_ms;
        self.self_check = other.self_check;
        self.mismatches = other.mismatches;
        self.checks = other.checks;
        self.skips = other.skips;
    }

    /// Run one referee message on a 16 MB stack. Unbounded recursion stops inside
    /// the engine; if the thread still panics, the reply is a legal fallback.
    pub fn reply_isolated(&mut self, message: &Value) -> Value {
        let owned = message.clone();
        let db = self.db.clone();
        let timeout = self.timeout;
        let table = self.table.clone();
        let decisions = self.decisions;
        let decision_ms = self.decision_ms;
        let self_check = self.self_check;
        let mismatches = self.mismatches;
        let checks = self.checks;
        let skips = self.skips;
        let built = std::thread::Builder::new().name("lorcana-decide".into()).stack_size(16 * 1024 * 1024);
        let handle = match built.spawn(move || {
            let mut worker = Session::from_parts(db, timeout, table, decisions, decision_ms, self_check, mismatches);
            worker.checks = checks;
            worker.skips = skips;
            let reply = worker.reply(&owned);
            (worker, reply)
        }) {
            Ok(handle) => handle,
            Err(err) => {
                eprintln!("could not start decision thread: {err}");
                return self.reply(message);
            }
        };
        match handle.join() {
            Ok((worker, reply)) => {
                self.copy_from(&worker);
                reply
            }
            Err(_) => {
                eprintln!("decision thread panicked");
                Self::fallback_reply(message)
            }
        }
    }

fn fallback_reply(message: &Value) -> Value {
    let kind = message.get("type").and_then(|v| v.as_str()).unwrap_or("");
    if kind == "decide" {
        let decision = message.get("decision").and_then(|v| v.as_i64()).unwrap_or(0);
        let action = message
            .get("actions")
            .and_then(|v| v.as_array())
            .and_then(|actions| actions.first())
            .and_then(|action| action.get("id"))
            .and_then(|v| v.as_i64())
            .unwrap_or(0);
        return json!({
            "type": "choose",
            "decision": decision,
            "action": action
        });
    }
    if kind == "mulligan" {
        return json!({"type": "mulligan", "put_back": []});
    }
    if kind == "bye" {
        return json!({"type": "bye"});
    }
    json!({"type": "ok"})
}

    pub fn reply(&mut self, message: &Value) -> Value {
        let kind = message.get("type").and_then(|v| v.as_str()).unwrap_or("");
        match kind {
            "hello" => self.hello(message),
            "game_start" => self.game_start(message),
            "mulligan" => self.mulligan(message),
            "decide" => self.decide(message),
            "game_over" => {
                if self.decisions > 0 {
                    eprintln!(
                        "game over after {} decisions, average {:.1} ms",
                        self.decisions,
                        self.decision_ms as f64 / self.decisions as f64
                    );
                }
                self.decisions = 0;
                self.decision_ms = 0;
                json!({"type": "ok"})
            }
            "bye" => json!({"type": "bye"}),
            other => {
                eprintln!("ignoring message type {other}");
                json!({"type": "ok"})
            }
        }
    }

    fn hello(&mut self, message: &Value) -> Value {
        if let Some(timeout) = message.get("decision_timeout_seconds").and_then(|v| v.as_f64()) {
            if timeout > 0.0 {
                self.timeout = timeout;
            }
        }
        json!({
            "type": "hello",
            "protocol": PROTOCOL,
            "name": NAME,
            "version": VERSION
        })
    }

    fn game_start(&mut self, message: &Value) -> Value {
        let you = message.get("you").and_then(|v| v.as_u64()).unwrap_or(0).min(1) as u8;
        let first = message.get("first_player").and_then(|v| v.as_u64()).unwrap_or(0).min(1) as u8;
        let game = message.get("game").and_then(|v| v.as_str()).unwrap_or("").to_string();
        let mut unknown = Vec::new();
        let mut decks = [Vec::new(), Vec::new()];
        if let Some(lists) = message.get("decks").and_then(|v| v.as_array()) {
            for (seat, list) in lists.iter().take(2).enumerate() {
                let Some(entries) = list.as_array() else { continue };
                for entry in entries {
                    let name = entry.get("name").and_then(|v| v.as_str()).unwrap_or("");
                    let count = entry.get("count").and_then(|v| v.as_u64()).unwrap_or(1) as usize;
                    match self.lookup(name) {
                        CardRef::Playable(idx) | CardRef::Partial(idx) => {
                            for _ in 0..count {
                                decks[seat].push(idx);
                            }
                        }
                        CardRef::Missing => {
                            if !unknown.iter().any(|n: &String| n == name) {
                                unknown.push(name.to_string());
                            }
                        }
                    }
                }
            }
        }
        if unknown.is_empty() {
            self.table = Some(Table {
                you,
                first,
                game,
                decks,
                playable: true,
            });
            json!({"type": "ready"})
        } else {
            eprintln!("unsupported game {game}: {}", unknown.join(", "));
            self.table = Some(Table {
                you,
                first,
                game,
                decks: [Vec::new(), Vec::new()],
                playable: false,
            });
            json!({
                "type": "unsupported",
                "unknown_cards": unknown,
                "message": "these cards are not in this engine's card database"
            })
        }
    }

    fn mulligan(&self, _message: &Value) -> Value {
        json!({"type": "mulligan", "put_back": []})
    }

    fn decide(&mut self, message: &Value) -> Value {
        let started = Instant::now();
        let decision = message.get("decision").and_then(|v| v.as_i64()).unwrap_or(0);
        let actions = message.get("actions").and_then(|v| v.as_array()).cloned().unwrap_or_default();
        if actions.is_empty() {
            eprintln!("decide {decision} offered no actions");
            // With the self-check on, every decision is compared or reported as skipped
            // (`skipped_count`): this one has no list to compare, so it is skipped, with its reason, in
            // the line planner/loader_check.py collects. It used to be neither (D10).
            if self.self_check {
                eprintln!("self-check skipped: decision {decision}: the referee offered no actions, so there is no list to compare");
                self.skips = self.skips.saturating_add(1);
            }
            return json!({
                "type": "choose",
                "decision": decision,
                "action": 0,
                "disagreement": {"wanted": "any legal move", "reason": "referee offered an empty list"}
            });
        }
        let choice = self.choose(&actions, message);
        let elapsed = started.elapsed();
        self.decisions += 1;
        self.decision_ms += elapsed.as_millis() as u64;
        let mut reply = json!({
            "type": "choose",
            "decision": decision,
            "action": choice.action
        });
        if let Some(disagreement) = choice.disagreement {
            reply["disagreement"] = disagreement;
            eprintln!(
                "decide {decision} disagreement: {}",
                reply["disagreement"]
            );
        }
        for row in &choice.mismatches {
            eprintln!("{}", serde_json::to_string(row).unwrap_or_else(|_| "{}".into()));
        }
        self.mismatches = self.mismatches.saturating_add(choice.mismatches.len() as u32);
        self.checks = self.checks.saturating_add(choice.checked as u32);
        // `checked_mismatches` reported every decision it didn't compare.
        self.skips = self.skips.saturating_add((self.self_check && !choice.checked) as u32);
        reply
    }

    /// First id in the referee's list. Self-check may log mismatches and does not
    /// change this id.
    fn choose(&self, actions: &[Value], message: &Value) -> Choice {
        let action = actions.iter().find_map(action_id).unwrap_or(0);
        let checked = self.checked_mismatches(actions, message);
        Choice {
            action,
            disagreement: None,
            checked: checked.is_some(),
            mismatches: checked.unwrap_or_default(),
        }
    }

    /// The position a `decide` message describes, as the self-check rebuilds it: the engine game
    /// and the referee uids mapped to its slots. Needs a `game_start` first.
    ///
    /// Only a settled position can be rebuilt (`rebuild`): a message from the middle of a resolution
    /// (something in the bag or resolving, a choice, a song being sung together) is refused with an
    /// error naming what the loaded position couldn't hold (`mid_resolution`).
    pub fn load_position(&self, message: &Value) -> Result<(Game, HashMap<u32, u8>), String> {
        let table = self.table.as_ref().ok_or("no game_start yet")?;
        if !table.playable {
            return Err("the game was unsupported".into());
        }
        rebuild(self.db.clone(), table, message)
    }

    /// The self-check's mismatches, or `None` when this decision wasn't compared.
    ///
    /// It compares the decisions that offer a main-phase move (`is_main_kind`). With the self-check
    /// on, a decision it doesn't compare is never skipped silently: one line on stderr,
    /// `self-check skipped: decision N: <reason>`, says why (the line planner/loader_check.py
    /// collects), and `decide` counts it (`skipped_count`). A decision that offers no main-phase move
    /// is in the middle of a resolution, which the loader can't rebuild (`mid_resolution` names it).
    fn checked_mismatches(&self, actions: &[Value], message: &Value) -> Option<Vec<Value>> {
        if !self.self_check {
            return None;
        }
        let position = match self.table.as_ref() {
            None => Err("no game_start yet".to_string()),
            Some(table) if !table.playable => Err("the game was unsupported".to_string()),
            Some(table) if actions.iter().any(|action| is_main_kind(action_kind(action))) => {
                rebuild(self.db.clone(), table, message)
            }
            Some(_) => Err(message.get("state").and_then(mid_resolution).unwrap_or_else(|| {
                let kinds: Vec<&str> = actions.iter().map(action_kind).collect();
                format!("the referee offers no main-phase move ({})", kinds.join(", "))
            })),
        };
        match position {
            Ok((game, uid_to_slot)) => Some(self_check_diff(&game, actions, &uid_to_slot, message)),
            Err(reason) => {
                let decision = message.get("decision").and_then(|v| v.as_i64()).unwrap_or(0);
                eprintln!("self-check skipped: decision {decision}: {reason}");
                None
            }
        }
    }

    fn lookup(&self, name: &str) -> CardRef {
        match self.db.get(name) {
            Some(idx) if self.db.cards[idx as usize].implemented => CardRef::Playable(idx),
            // Printed stats and keywords are still in the database, so the card
            // can be played. Its uncompiled text is enforced by the referee.
            Some(idx) => CardRef::Partial(idx),
            None => CardRef::Missing,
        }
    }
}

impl Default for Session {
    fn default() -> Self {
        Self::new()
    }
}

enum CardRef {
    Playable(u16),
    Partial(u16),
    Missing,
}

struct Choice {
    action: i64,
    disagreement: Option<Value>,
    /// The self-check compared this decision.
    checked: bool,
    mismatches: Vec<Value>,
}

fn self_check_diff(game: &Game, actions: &[Value], uid_to_slot: &HashMap<u32, u8>, message: &Value) -> Vec<Value> {
    let slot_to_uid = invert(uid_to_slot);
    let mut ours = std::collections::BTreeMap::new();
    for mv in game.legal().as_slice() {
        if let Some((key, body)) = engine_canon(*mv, game, &slot_to_uid) {
            ours.entry(key).or_insert(body);
        }
    }
    let exerted_uids = referee_exerted(message);
    let mut theirs = std::collections::BTreeMap::new();
    for action in actions {
        if let Some((key, body)) = referee_canon(action, game, &exerted_uids) {
            theirs.entry(key).or_insert(body);
        }
    }
    let state = state_hash(message.get("state"));
    let decision = message.get("decision").and_then(|v| v.as_i64()).unwrap_or(0);
    let game_id = message.get("game").and_then(|v| v.as_str()).unwrap_or("");
    let mut rows = Vec::new();
    for (key, body) in &ours {
        if !theirs.contains_key(key) {
            rows.push(json!({
                "type": "self_check",
                "side": "engine",
                "kind": body.get("kind").and_then(|v| v.as_str()).unwrap_or(""),
                "card": body.get("card").and_then(|v| v.as_str()).unwrap_or(""),
                "engine": body,
                "referee": null,
                "decision": decision,
                "game": game_id,
                "state": state,
            }));
        }
    }
    for (key, body) in &theirs {
        if !ours.contains_key(key) {
            rows.push(json!({
                "type": "self_check",
                "side": "referee",
                "kind": body.get("kind").and_then(|v| v.as_str()).unwrap_or(""),
                "card": body.get("card").and_then(|v| v.as_str()).unwrap_or(""),
                "engine": null,
                "referee": body,
                "decision": decision,
                "game": game_id,
                "state": state,
            }));
        }
    }
    rows
}

fn engine_canon(mv: Move, game: &Game, slot_to_uid: &HashMap<u8, u32>) -> Option<(String, Value)> {
    let seat = game.to_move();
    let uid = |slot: u8| slot_to_uid.get(&slot).copied().map(|n| n as i64).unwrap_or(-1);
    let hand_card = |index: u8| -> String {
        if index >= game.hand_len(seat) {
            return String::new();
        }
        game.db.cards[game.hand_card(seat, index) as usize].full_name.clone()
    };
    let board_card = |slot: u8| -> String {
        game.test_card_at(slot)
            .map(|idx| game.db.cards[idx as usize].full_name.clone())
            .unwrap_or_default()
    };
    let (kind, card, index, source, target, exerted) = match mv {
        Move::EndTurn => ("end", String::new(), -1, -1, -1, false),
        Move::Ink(index) => ("ink", hand_card(index), index as i64, -1, -1, false),
        Move::InkDiscard(index) => {
            let card = game.zone_card(seat, 1, index).map(|c| game.db.cards[c as usize].full_name.clone()).unwrap_or_default();
            ("ink_discard", card, index as i64, -1, -1, false)
        }
        Move::Play { hand, how } => match how {
            How::Cast { exerted } => {
                let card = hand_card(hand);
                let exerted = normalize_exerted(&card, exerted, false, game);
                ("play", card, hand as i64, -1, -1, exerted)
            }
            How::Shift { onto, exerted } => {
                let card = hand_card(hand);
                // The engine's view of the base: exerted, the card enters play exerted (8.10.2).
                let exerted = normalize_exerted(&card, exerted, game.test_exerted(onto), game);
                ("shift", card, hand as i64, uid(onto), -1, exerted)
            }
            // A Shift onto two characters (Duo Shift, rule 8.10.8.3; Combo Shift onto two, 8.10.8.4)
            // is keyed by both bases, the lower uid as the source and the higher as the target, as
            // `referee_canon` keys the referee's `sources`. The two stack orders are one move ("Stack
            // the two cards under the Duo Shift card in any order"), but a Shift onto one character
            // (target -1) and a Shift onto two are different moves (8.10.8.4: "two separate Shift
            // abilities"), and so are two different pairs.
            How::Duo { a, b } => {
                let (low, high) = (uid(a).min(uid(b)), uid(a).max(uid(b)));
                ("shift", hand_card(hand), hand as i64, low, high, false)
            }
            How::Sing { a, b, c } => {
                if b == 255 && c == 255 {
                    ("sing", hand_card(hand), hand as i64, uid(a), -1, false)
                } else {
                    ("begin_singing", hand_card(hand), hand as i64, -1, -1, false)
                }
            }
            How::SingAll | How::Together => ("begin_singing", hand_card(hand), hand as i64, -1, -1, false),
        },
        Move::Quest(slot) => ("quest", board_card(slot), -1, uid(slot), -1, false),
        Move::Challenge { attacker, defender } => ("challenge", board_card(attacker), -1, uid(attacker), uid(defender), false),
        Move::Relocate { character, location } => ("move", board_card(character), -1, uid(character), uid(location), false),
        Move::Activate { slot, .. } => ("activate", board_card(slot), -1, uid(slot), -1, false),
        Move::Boost(slot) => ("boost", board_card(slot), -1, uid(slot), -1, false),
        _ => return None,
    };
    let key = format!("{kind}|{index}|{source}|{target}|{exerted}");
    let body = json!({
        "kind": kind,
        "card": card,
        "index": index,
        "source": source,
        "target": target,
        "exerted": exerted,
    });
    Some((key, body))
}

/// The board cards the referee's `decide` message shows exerted (`"ready": false`), by uid.
fn referee_exerted(message: &Value) -> std::collections::HashSet<u32> {
    let players = message.get("state").and_then(|s| s.get("players")).and_then(|v| v.as_array());
    players
        .into_iter()
        .flatten()
        .filter_map(|player| player.get("board").and_then(|v| v.as_array()))
        .flatten()
        .filter(|card| card.get("ready").and_then(|v| v.as_bool()) == Some(false))
        .filter_map(|card| card.get("uid").and_then(|v| v.as_u64()).map(|n| n as u32))
        .collect()
}

fn referee_canon(action: &Value, game: &Game, exerted_uids: &std::collections::HashSet<u32>) -> Option<(String, Value)> {
    // Python's `shift_variant` (a variant Shift from a `shift_mode` static: [Classification],
    // Universal, Duo, Combo, Temporary and Potato Shift, and Baymax - Amped Up's "Shift Remove 2
    // ink drops") is a Shift: rule 8.10.8, "These variant keywords are Shift abilities". The
    // engine's move is `How::Shift` or `How::Duo`. Left out, every variant Shift the engine offers
    // looked engine-only (Sun Yee - Red Panda Spirit onto Meilin Lee - Losing Control,
    // loader-check corpus-1/c09908).
    let kind = match action_kind(action) {
        "shift_variant" => "shift",
        other => other,
    };
    if !matches!(kind, "end" | "ink" | "play" | "shift" | "quest" | "challenge" | "move" | "sing" | "begin_singing" | "activate" | "boost") {
        return None;
    }
    let card = action.get("card").and_then(|v| v.as_str()).unwrap_or("").to_string();
    let index = action_index(action).unwrap_or(-1);
    // A Duo Shift (or a Combo Shift onto two characters) lists both bases (`sources`), once per
    // stack order (shift_rules.py `variant_shift_targets`; rules 8.10.8.3, 8.10.8.4: "in any
    // order"). Keyed by both bases, the lower uid as the source and the higher as the target, as
    // `engine_canon` keys `How::Duo`: both stack orders are one move, while a Shift onto one of
    // the two (target -1) or onto another pair is a different move (8.10.8.4).
    let sources: Vec<i64> = action
        .get("sources")
        .and_then(|v| v.as_array())
        .map(|list| list.iter().filter_map(|v| v.as_i64()).collect())
        .unwrap_or_default();
    let two_bases = match sources.as_slice() {
        [a, b] => Some(((*a).min(*b), (*a).max(*b))),
        _ => None,
    };
    let source = match two_bases {
        Some((low, _)) => low,
        None => action_uid(action, "source").map(|n| n as i64).unwrap_or(-1),
    };
    let target = match two_bases {
        Some((_, high)) => high,
        None => action_uid(action, "target")
            .or_else(|| action_uid(action, "to_target"))
            .map(|n| n as i64)
            .unwrap_or(-1),
    };
    let mut exerted = action.get("exerted").and_then(|v| v.as_bool()).unwrap_or(false);
    if matches!(kind, "play" | "shift") {
        // The referee's view of the bases (its message's `ready`): a Shift onto an exerted card, or
        // onto two characters one of which is exerted (8.10.4.2), enters play exerted.
        let bases: Vec<u32> = if sources.is_empty() {
            action_uid(action, "source").into_iter().collect()
        } else {
            sources.iter().map(|uid| *uid as u32).collect()
        };
        let onto_exerted = kind == "shift" && bases.iter().any(|uid| exerted_uids.contains(uid));
        exerted = normalize_exerted(&card, exerted, onto_exerted, game);
    }
    let from_discard = kind == "ink" && action.get("zone").and_then(|v| v.as_str()) == Some("discard");
    let canon_kind = if from_discard { "ink_discard" } else { kind };
    let key = format!("{canon_kind}|{index}|{source}|{target}|{exerted}");
    let body = json!({
        "kind": canon_kind,
        "card": card,
        "index": index,
        "source": source,
        "target": target,
        "exerted": exerted,
    });
    Some((key, body))
}

/// The entry choice a play or a Shift is keyed by: `true` only where entering play exerted is a
/// choice that changes the move.
///
/// - A card that must enter play exerted has no choice: the referee lists a normal play.
/// - A Shift onto an exerted card enters play exerted whatever is chosen (rule 8.10.2: "If a
///   shifted character is put on top of an exerted card, the shifted character enters play
///   exerted"; onto two characters, one of them exerted, 8.10.4.2). Bodyguard's entry ability, "This
///   character may enter play with the exerted state rather than the ready state" (8.3.2), then
///   has no ready state to replace, so its two choices are one move. The engine lists that Shift
///   once (`legal_shifts`: "Onto an exerted base the card enters exerted either way"), the referee
///   once per choice (engine.py `entry_options`). Keyed apart, the referee's exerted row looked
///   referee-only: Pluto - Determined Defender ("Shift 5 ⬡ … Bodyguard") onto Pluto - Suspicious
///   Sentry after he quested, corpus-r1/c09895 turn 12 (known issue D14). Onto a ready card the
///   choice decides the card's state (8.3.2, 8.10.3) and stays in the key.
/// - A card whose exerted entry also pays for something ("This character may enter play exerted
///   to draw a card", Merida - Wisp Conjurer's FOCUSED ENERGY) keeps the choice onto an exerted
///   card too: the engine runs that payment only on that choice (`TR_PLAYED` with `entry_choice`),
///   so there the two are different moves.
fn normalize_exerted(card: &str, exerted: bool, onto_exerted: bool, game: &Game) -> bool {
    if exerted {
        if let Some(idx) = game.db.get(card) {
            if game.db.cards[idx as usize].forced_exerted {
                return false;
            }
            if onto_exerted && !entry_pays(game, idx) {
                return false;
            }
        }
    }
    exerted
}

/// The card has an entry ability whose exerted entry pays for an effect (a lab `entry` static with
/// effects, Python's `entry_reward`), which the engine queues only when that entry is chosen.
fn entry_pays(game: &Game, card: u16) -> bool {
    let lix = game.db.cards[card as usize].lab_ix;
    let Some(lab_card) = game.db.lab.cards.get(lix as usize) else {
        return false;
    };
    (0..lab_card.n_statics as usize).any(|k| {
        game.db.lab.statics
            .get(lab_card.statics as usize + k)
            .is_some_and(|st| st.kind == 3 && st.n_eff > 0)
    })
}

fn state_hash(state: Option<&Value>) -> String {
    let Some(state) = state else {
        return "0".into();
    };
    let mut parts = Vec::new();
    parts.push(format!("t{}", state.get("turn").and_then(|v| v.as_i64()).unwrap_or(0)));
    parts.push(format!("a{}", state.get("active").and_then(|v| v.as_i64()).unwrap_or(0)));
    if let Some(players) = state.get("players").and_then(|v| v.as_array()) {
        for player in players {
            parts.push(format!(
                "L{}I{}R{}D{}",
                player.get("lore").and_then(|v| v.as_i64()).unwrap_or(0),
                player.get("ink").and_then(|v| v.as_i64()).unwrap_or(0),
                player.get("ready_ink").and_then(|v| v.as_i64()).unwrap_or(0),
                player.get("ink_drops").and_then(|v| v.as_i64()).unwrap_or(0)
            ));
            if let Some(hand) = player.get("hand").and_then(|v| v.as_array()) {
                for card in hand {
                    parts.push(card.as_str().unwrap_or("").to_string());
                }
            }
            if let Some(board) = player.get("board").and_then(|v| v.as_array()) {
                for card in board {
                    parts.push(format!(
                        "{}:{}:{}:{}",
                        card.get("uid").and_then(|v| v.as_i64()).unwrap_or(0),
                        card.get("card").and_then(|v| v.as_str()).unwrap_or(""),
                        card.get("ready").and_then(|v| v.as_bool()).unwrap_or(true),
                        card.get("dry").and_then(|v| v.as_bool()).unwrap_or(true)
                    ));
                }
            }
        }
    }
    format!("{:016x}", fnv1a(&parts.join("|")))
}

fn fnv1a(text: &str) -> u64 {
    let mut hash = 0xcbf2_9ce4_8422_2325u64;
    for byte in text.as_bytes() {
        hash ^= *byte as u64;
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    }
    hash
}

/// What a `decide` message's `state` is in the middle of resolving, as an error naming what a loaded
/// position can't hold; `None` for a settled position (an empty `bag` and `pending`, no `choice`, no
/// `singing`; an absent field counts as empty).
///
/// `Game::from_visible` builds a settled main-phase position: nothing resolving, an empty bag, no
/// challenge, no song being sung. Rule 1.7.2: effects, turn actions and game actions "must fully
/// resolve before the next effect, turn action, or game action can happen", so a message from inside
/// a resolution loaded that way would be another game, silently. `rebuild` refuses it instead:
/// - `bag`: triggered abilities waiting in the bag (1.7.4), which the player resolves one at a time
///   until none are left (7.7.4.2, 7.7.4.3). Whatever they interrupted waits for them too, and the
///   protocol doesn't show it: a challenge moves to its Challenge Damage step only once the bag is
///   empty (4.6.5, 4.6.6);
/// - `pending`: an effect resolving, an action's (4.3.3.2) or an activated ability's (4.4.4), waiting
///   for the choices made as it resolves (1.7.3, 6.1.3);
/// - `choice`: a choice being made as an effect resolves (1.7.3, 6.1.3);
/// - `singing`: a song being sung with Sing Together while its singers are chosen (8.12.1, 8.12.2).
fn mid_resolution(state: &Value) -> Option<String> {
    let listed = |key: &str| state.get(key).and_then(|v| v.as_array()).cloned().unwrap_or_default();
    let shown = |key: &str| state.get(key).filter(|v| !v.is_null());
    let name = |value: &Value, key: &str| value.get(key).and_then(|v| v.as_str()).unwrap_or("?").to_string();
    let names = |items: &[Value]| items.iter().map(|item| name(item, "card")).collect::<Vec<_>>().join(", ");
    let mut parts = Vec::new();
    let bag = listed("bag");
    if !bag.is_empty() {
        parts.push(format!(
            "{} triggered {} in the bag to resolve ({}; 1.7.4, 7.7.4.2-7.7.4.3), and whatever the bag interrupted, \
             such as a challenge before its Challenge Damage step (4.6.5), waits for it to empty",
            bag.len(),
            if bag.len() == 1 { "ability waits" } else { "abilities wait" },
            names(&bag)
        ));
    }
    let pending = listed("pending");
    if !pending.is_empty() {
        parts.push(format!(
            "an effect is resolving ({}; 1.7.2, 4.3.3.2, 4.4.4) and waits for the choices made as it resolves (6.1.3)",
            names(&pending)
        ));
    }
    if let Some(choice) = shown("choice") {
        let source = choice.get("source_card").and_then(|v| v.as_str()).map(|card| format!(", {card}")).unwrap_or_default();
        parts.push(format!(
            "a choice is being made as an effect resolves ({}{source}; 1.7.3, 6.1.3)",
            name(choice, "kind")
        ));
    }
    if let Some(singing) = shown("singing") {
        let selected = singing.get("selected").map(|v| v.to_string()).unwrap_or_else(|| "[]".into());
        let required = singing.get("required").map(|v| v.to_string()).unwrap_or_else(|| "?".into());
        parts.push(format!(
            "a song is being sung together and its singers are being chosen ({}: total {required} needed, singers {selected} \
             chosen; 8.12.2)",
            name(singing, "card")
        ));
    }
    if parts.is_empty() {
        return None;
    }
    Some(format!(
        "the message is in the middle of a resolution, which a loaded position can't hold: {}",
        parts.join("; ")
    ))
}

/// The refusal of a `decide` message whose `turn_history` can't be marked exactly (known issue D05
/// part (3), site 6, decided as option (c): guest import stays paused, native games unaffected), as
/// an error naming the limit; `None` when every row's card can be told.
///
/// A row of the referee's history names its stack by uid and its card by name only (the referee
/// leaves the card instance out of what a player sees). A card is played into a stack that already
/// exists only by Shift (4.3.3.1, 8.10.1), so a stack's 'played' row after an earlier 'played' row
/// of it marks a Shift, and the rows before it are the covered card's (`Hist::top`). But when the
/// stack's first 'played' row this turn comes after other rows of it, the stack was in play before
/// the turn and that row is a Shift onto it: the rows before it were written by the card it covered
/// (5.1.1.5), which the engine, inferring Shifts from 'played' rows alone, would take for the Shift
/// card's own rows (with a copy of the same card, also in "another" and "this character" counts,
/// 6.1.6). A card-instance field in the loader's history rows (option (a)) would tell them apart, if
/// guest import is resumed. `in_play` gives a row's uid when its stack is in the loaded position.
fn history_shift_unmarkable(events: &[Value], in_play: &dyn Fn(&Value) -> Option<u32>) -> Option<String> {
    let mut first: HashMap<u32, usize> = HashMap::new();
    for (i, event) in events.iter().enumerate() {
        let Some(uid) = in_play(event) else { continue };
        let earlier = *first.entry(uid).or_insert(i);
        if event.get("event").and_then(|v| v.as_str()) != Some("played") {
            continue;
        }
        let played_before = events[..i].iter().any(|e| in_play(e) == Some(uid) && e.get("event").and_then(|v| v.as_str()) == Some("played"));
        if earlier < i && !played_before {
            let field = |e: &Value, key: &str| e.get(key).and_then(|v| v.as_str()).unwrap_or("?").to_string();
            let row = &events[earlier];
            return Some(format!(
                "turn_history row {earlier} ('{}' of {}) comes before row {i}, the 'played' row of {} shifted onto the same stack \
                 (uid {uid}), which has no earlier 'played' row this turn: the Shift covered the card that wrote the earlier rows, \
                 and the history rows carry no card instance, so which card of the stack wrote which row can't be told from \
                 'played' rows alone (known issue D05 site 6; guest import is paused: the loader would need a card-instance \
                 field in its history rows)",
                field(row, "event"),
                field(row, "card"),
                field(event, "card"),
            ));
        }
    }
    None
}

/// The position a `decide` message shows, rebuilt: a settled position only. A message from the
/// middle of a resolution is refused (`mid_resolution`), never loaded as a settled position.
fn rebuild(
    db: std::sync::Arc<CardDb>,
    table: &Table,
    message: &Value,
) -> Result<(Game, HashMap<u32, u8>), String> {
    let state = message.get("state").ok_or("decide has no state")?;
    if let Some(what) = mid_resolution(state) {
        return Err(what);
    }
    let you = table.you;
    let active = state.get("active").and_then(|v| v.as_u64()).unwrap_or(you as u64).min(1) as u8;
    let turn = state.get("turn").and_then(|v| v.as_u64()).unwrap_or(1) as u16;
    let players = state.get("players").and_then(|v| v.as_array()).ok_or("state has no players")?;
    if players.len() < 2 {
        return Err("state needs two players".into());
    }
    let seats = [
        read_seat(&players[0], &db)?,
        read_seat(&players[1], &db)?,
    ];
    let active = if active == you { you } else { active };
    let decks = table.decks.clone();
    let seed = mix_seed(&table.game, message);
    let mut universe: Vec<u16> = table.decks[0].iter().chain(table.decks[1].iter()).copied().collect();
    universe.sort_unstable();
    universe.dedup();
    let (mut game, uid_to_slot) = Game::from_visible(db, you, table.first, active, turn, decks, seats, seed)?;
    install_referee(&mut game, state, message, &uid_to_slot)?;
    install_player_effects(&mut game, state, &universe, &uid_to_slot)?;
    Ok((game, uid_to_slot))
}

/// The row waits to start applying: it names a turn it starts in (`from_turn`) and isn't in force
/// yet (`active_now`, `active` when the row doesn't say).
fn row_waits(effect: &Value, active: bool) -> bool {
    effect.get("from_turn").and_then(|v| v.as_u64()).unwrap_or(0) != 0
        && !effect.get("active_now").and_then(|v| v.as_bool()).unwrap_or(active)
}

/// A lasting row starts applying when the engine would start it (`Game::start_referee`): one waiting
/// for referee turn T (`from_turn`, not `active_now`) starts in T's readying (3.2.1.1) when it ends
/// with T's Ready step (`until` phase "ready"), and any other one after the readying, when effects
/// that apply "during your turn" start applying (3.2.1.2). The referee says when its row starts:
/// `from_phase` "ready" is "in force only during that turn's ready step" (planner/GUEST_PROTOCOL.md;
/// Python's `target_next_ready`, "can't ready at the start of their next turn", which ends with that
/// step); with no `from_phase` a waiting row starts after the readying. A row the engine would start
/// or hold at another moment is refused with an error naming it (D10): one in force only during a
/// Ready step that lasts past it (the engine has no row in force only during part of its duration),
/// one with no `from_phase` that waits for a turn and ends at a Ready step (the engine would start it
/// in the readying), and an unknown `from_phase`. No Core card makes any of them. `active` is whether
/// a row that doesn't give `active_now` is in force, as its caller reads it.
fn check_row_start(what: &str, effect: &Value, active: bool) -> Result<(), String> {
    let from_turn = effect.get("from_turn").and_then(|v| v.as_u64()).unwrap_or(0);
    let (until_turn, until_phase, _) = parse_until(effect.get("until"));
    let until = effect.get("until").unwrap_or(&Value::Null);
    match effect.get("from_phase") {
        None | Some(Value::Null) if row_waits(effect, active) && until_phase == UNTIL_READY => Err(format!(
            "{what} waits for turn {from_turn} with no `from_phase` and ends at a Ready step (`until` {until}): it starts \
             applying after that turn's readying (3.2.1.2), and this engine would start it in the readying (3.2.1.1), as \
             a `from_phase` \"ready\" row"
        )),
        None | Some(Value::Null) => Ok(()),
        Some(Value::String(phase)) if phase == "ready" => {
            if from_turn != 0 && until_turn as u64 == from_turn && until_phase == UNTIL_READY {
                Ok(())
            } else {
                Err(format!(
                    "{what} is in force only during the Ready step of turn {from_turn} (`from_phase` \"ready\") but its \
                     `until` is {until}: this engine holds such a row only when it ends with that Ready step (3.2.1.1, \
                     3.2.1.3), as \"can't ready at the start of their next turn\" does"
                ))
            }
        }
        Some(other) => Err(format!("{what} starts at an unknown phase (`from_phase` {other}): this engine knows only \"ready\"")),
    }
}

fn install_referee(
    game: &mut Game,
    state: &Value,
    message: &Value,
    uid_to_slot: &HashMap<u32, u8>,
) -> Result<(), String> {
    let players = state.get("players").and_then(|v| v.as_array()).ok_or("state has no players")?;
    for player in players.iter().take(2) {
        let Some(board) = player.get("board").and_then(|v| v.as_array()) else {
            continue;
        };
        for card in board {
            let uid = card.get("uid").and_then(|v| v.as_u64()).unwrap_or(0) as u32;
            let Some(&slot) = uid_to_slot.get(&uid) else { continue };
            let what = format!("a lasting effect on {} (uid {uid})", card.get("card").and_then(|v| v.as_str()).unwrap_or("?"));
            let mut timed_keywords = 0u16;
            if let Some(effects) = card.get("lasting_effects").and_then(|v| v.as_array()) {
                for effect in effects {
                    // A damage barrier (damage_rules.py `damage_barrier`: "the next time they would
                    // be dealt damage they take no damage instead") is the card's own state, not a
                    // referee row: its row carries nothing else. It applies as it is loaded, so one
                    // that starts later (waiting for its `from_turn`, or with a `from_phase`) is
                    // refused (D10); Python makes none.
                    if effect.get("damage_barrier").and_then(|v| v.as_bool()) == Some(true) {
                        if row_waits(effect, false) || effect.get("from_phase").is_some_and(|v| !v.is_null()) {
                            return Err(format!(
                                "{what} is a damage barrier that starts later (`from_turn` {}, `from_phase` {}): \
                                 this engine applies a loaded barrier at once",
                                effect.get("from_turn").unwrap_or(&Value::Null),
                                effect.get("from_phase").unwrap_or(&Value::Null)
                            ));
                        }
                        let (until_turn, _, _) = parse_until(effect.get("until"));
                        game.set_loaded_barrier(slot, until_turn);
                        continue;
                    }
                    check_row_start(&what, effect, false)?;
                    let mut keywords = keyword_bits(effect.get("keywords"));
                    // "Gains Singer" without a number (Ancestral Guitar) is listed as `Singer: 0`:
                    // still the keyword (engine.py `keywords` keeps it), so keep its bit.
                    if effect.get("keywords").and_then(|k| k.get("Singer")).is_some() {
                        keywords |= KW_SINGER_BIT;
                    }
                    let active = effect.get("active_now").and_then(|v| v.as_bool()).unwrap_or(false);
                    if active {
                        timed_keywords |= keywords;
                    }
                    let (until_turn, until_phase, while_uid) = parse_until(effect.get("until"));
                    let while_slot = while_uid.and_then(|id| uid_to_slot.get(&id).copied());
                    // Triggered abilities the card gained for a time (`abilities`; Mulan - Martial
                    // Arts Master's WAY OF THE HERO, Hero Work): the referee names the ability that
                    // gave them (`source_ability`), and the engine's grant table holds them as that
                    // ability's grant does (rule 6.1.13.4: gained "this turn", they are the card's
                    // own until the turn ends). The row's stat changes stay a referee row below.
                    let granted = strings(effect.get("abilities")).len();
                    if granted > 0 || effect.get("source_ability").is_some_and(|v| !v.is_null()) {
                        let loaded = source_ability(effect.get("source_ability"), game)
                            .is_some_and(|(card, index)| game.load_grant(slot, card, index, until_turn, until_phase));
                        if !loaded {
                            eprintln!("granted ability not loaded: {effect}");
                        }
                    }
                    game.add_referee_row(RefereeEffect {
                        slot: Some(slot),
                        restrict: restrict_bits(effect.get("restrictions")),
                        keywords,
                        d_str: stat_delta(effect.get("changes"), "strength"),
                        d_wp: stat_delta(effect.get("changes"), "willpower"),
                        d_lore: stat_delta(effect.get("changes"), "lore"),
                        permit: permit_bits(effect.get("permissions")),
                        challenger: keyword_amount(effect.get("keywords"), "Challenger"),
                        resist: keyword_amount(effect.get("keywords"), "Resist"),
                        singer: keyword_amount(effect.get("keywords"), "Singer"),
                        // `_lasting` `singing_bonus`: "counts as having +N cost to sing songs" (8.11.3).
                        singing_bonus: effect.get("singing_bonus").and_then(|v| v.as_i64()).unwrap_or(0).clamp(-127, 127) as i8,
                        active,
                        from_turn: effect.get("from_turn").and_then(|v| v.as_u64()).unwrap_or(0) as u16,
                        until_turn,
                        until_phase,
                        while_slot,
                        // "… gains the Detective classification until …" (Detective's Badge).
                        class: game.class_id(
                            effect
                                .get("classifications")
                                .and_then(|c| c.as_array())
                                .and_then(|list| list.first())
                                .and_then(|c| c.as_str())
                                .unwrap_or(""),
                        ),
                    });
                }
            }
            if timed_keywords != 0 {
                game.revoke_grant(slot, timed_keywords);
            }
            // What this card used this turn that is limited per turn ("once during your turn").
            if let Some(used) = card.get("used_this_turn").and_then(|v| v.as_array()) {
                for entry in used {
                    let Some(index) = entry.get("index").and_then(|v| v.as_u64()) else { continue };
                    let uses = entry.get("uses").and_then(|v| v.as_u64()).unwrap_or(1).min(255) as u8;
                    match entry.get("kind").and_then(|v| v.as_str()).unwrap_or("") {
                        "ability" => {
                            game.mark_loaded_ability(slot, index.min(255) as u8, uses);
                        }
                        // A limited discount and a limited move discount (Raksha - Fearless Mother)
                        // both count in the card's per-static uses (`move:` and `payment:` keys).
                        "payment" | "move_discount" => {
                            game.mark_loaded_payment(slot, index.min(255) as u8, uses);
                        }
                        // Lilo - Bundled Up's first-damage prevention, used this turn (Python
                        // `prevent_damage:…`; `index` is its static).
                        "damage_prevention" => {
                            game.mark_loaded_prevention(slot, index.min(255) as u8, uses);
                        }
                        _ => {}
                    }
                }
            }
            if card.get("played_with_drop").and_then(|v| v.as_bool()) == Some(true) {
                game.set_played_with_drop(slot, true);
            }
        }
    }
    if let Some(globals) = state.get("global_effects").and_then(|v| v.as_array()) {
        for effect in globals {
            check_row_start("a global effect", effect, true)?;
            let (until_turn, until_phase, while_uid) = parse_until(effect.get("until"));
            let while_slot = while_uid.and_then(|id| uid_to_slot.get(&id).copied());
            game.add_referee_effect(
                None,
                restrict_bits(effect.get("restriction").or_else(|| effect.get("restrictions"))),
                keyword_bits(effect.get("keywords")),
                stat_delta(effect.get("changes"), "strength"),
                stat_delta(effect.get("changes"), "willpower"),
                stat_delta(effect.get("changes"), "lore"),
                effect.get("active_now").and_then(|v| v.as_bool()).unwrap_or(true),
                effect.get("from_turn").and_then(|v| v.as_u64()).unwrap_or(0) as u16,
                until_turn,
                until_phase,
                while_slot,
            );
        }
    }
    // Floating triggered abilities (rule 6.2.7.1: they "exist outside of the bag" until their
    // duration expires; Medallion Weights, Next Stop, Olympus, Wisdom of the Willow, Yama -
    // Notorious Criminal): the ability that created each (`source_ability`), the card it came from
    // (`source`) and the character it is tied to (`bound`). One tied to a character that has left
    // play can never trigger again (rule 7.1.6: that card is gone), so there is nothing to load.
    // The card it came from is `source` only while that card is in play: once it has left, the
    // ability still exists (6.2.7.1) and loads with no source when it never refers to that card,
    // as no Core one does; one that does would read the card's last known characteristics (6.7.7),
    // which the protocol doesn't carry, so the position is refused (`float_loads_without_source`,
    // D10).
    if let Some(floats) = state.get("floating").and_then(|v| v.as_array()) {
        for row in floats {
            let owner = row.get("controller").and_then(|v| v.as_u64()).unwrap_or(0).min(1) as u8;
            let slot_of = |key: &str| row.get(key).and_then(|v| v.as_u64()).and_then(|uid| uid_to_slot.get(&(uid as u32)).copied());
            if row.get("bound").is_some_and(|v| !v.is_null()) && slot_of("bound").is_none() {
                continue;
            }
            let ability = source_ability(row.get("source_ability"), game);
            let source = slot_of("source");
            if let Some((card, index)) = ability {
                if source.is_none() && !game.float_loads_without_source(card, index) {
                    return Err(format!(
                        "a floating ability that ability {index} of {} created refers to the card it came from, which is \
                         not in play: it would read that card's last known characteristics (6.7.7), which the protocol \
                         doesn't carry, so this loader can't rebuild it: {row}",
                        game.db.cards[card as usize].full_name
                    ));
                }
            }
            let loaded = ability.is_some_and(|(card, index)| game.load_float(owner, card, index, source, slot_of("bound")));
            if !loaded {
                eprintln!("floating ability not loaded: {row}");
            }
        }
    }
    // This turn's events, for conditions on what happened this turn (Baloo - Delivery Pilot: "can't
    // quest or challenge unless you got an ink drop this turn"; Prince Charming - Protector of the
    // Realm: "each turn, only one character can challenge").
    if let Some(events) = state.get("turn_history").and_then(|v| v.as_array()) {
        // Which card of a stack each row is about (D05 part (3), site 6). The rows carry the stack's
        // uid and the card's name, no card instance, so the loader infers it from the stack's
        // 'played' rows: a card is played into a stack that already exists only by Shift (4.3.3.1,
        // 8.10.1), and a Shift card covers the card that wrote the stack's earlier rows. The rows from
        // the stack's last 'played' row on are about the card on top now (`load_history_event_top`
        // names that card); the earlier rows are about cards a Shift covered later, told apart by
        // their marks (`load_history_event_at`). A Shift that is the stack's first 'played' row this
        // turn, after other rows of the stack, can't be told from 'played' rows alone (the engine
        // would take it for the stack's own play), so neither can which card wrote those rows: the
        // position is refused (`history_shift_unmarkable`).
        let in_play = |event: &Value| {
            event.get("uid").and_then(|v| v.as_u64()).map(|uid| uid as u32).filter(|uid| uid_to_slot.contains_key(uid))
        };
        if let Some(what) = history_shift_unmarkable(events, &in_play) {
            return Err(what);
        }
        let mut last_played: HashMap<u32, usize> = HashMap::new();
        for (i, event) in events.iter().enumerate() {
            if let Some(uid) = in_play(event).filter(|_| event.get("event").and_then(|v| v.as_str()) == Some("played")) {
                last_played.insert(uid, i);
            }
        }
        for (i, event) in events.iter().enumerate() {
            let name = event.get("event").and_then(|v| v.as_str()).unwrap_or("");
            let player = event.get("player").and_then(|v| v.as_u64()).unwrap_or(0).min(1) as u8;
            let slot = event
                .get("uid")
                .and_then(|v| v.as_u64())
                .and_then(|uid| uid_to_slot.get(&(uid as u32)).copied());
            let card = event.get("card").and_then(|v| v.as_str()).and_then(|name| game.db.get(name));
            // Where the card was (Vine Entrance's "the first time … moves here each turn") and who
            // did it (`by_owner`: "if you removed damage from a character this turn").
            let at = event
                .get("location")
                .and_then(|v| v.as_u64())
                .and_then(|uid| uid_to_slot.get(&(uid as u32)).copied());
            let by = event.get("by_owner").and_then(|v| v.as_u64()).map(|b| b.min(1) as u8);
            // About the card on top of its stack now: no Shift onto the stack after this row.
            let top = in_play(event).is_some_and(|uid| last_played.get(&uid).is_none_or(|&p| i >= p));
            if top {
                game.load_history_event_top(name, player, slot, card, at, by);
            } else {
                game.load_history_event_at(name, player, slot, card, at, by);
            }
        }
    }
    // Last, make every card's current values the referee's: the rest is this turn's change. Every
    // card's stats first, then the Singer numbers: rule 8.1.2 for one card reads the others (a
    // "while" static's condition), so it runs only once every card is loaded
    // (`settle_loaded_singers`, D10). Settled card by card, a card's 8.1.2 read the cards after it
    // while their strength still counted their timed rows twice.
    let mut singers = Vec::new();
    for player in players.iter().take(2) {
        let Some(board) = player.get("board").and_then(|v| v.as_array()) else {
            continue;
        };
        for card in board {
            let uid = card.get("uid").and_then(|v| v.as_u64()).unwrap_or(0) as u32;
            let Some(&slot) = uid_to_slot.get(&uid) else { continue };
            let stat = |key: &str| card.get(key).and_then(as_i16);
            let (Some(strength), Some(willpower), Some(lore)) = (stat("strength"), stat("willpower"), stat("lore")) else {
                continue;
            };
            let kw = |name: &str| keyword_amount(card.get("keywords"), name) as i16;
            game.settle_loaded_stats(slot, strength, willpower, lore, kw("Challenger"), kw("Resist"));
            singers.push((slot, kw("Singer")));
        }
    }
    game.settle_loaded_singers(&singers);
    let you = message.get("you").and_then(|v| v.as_u64()).unwrap_or(0).min(1) as u8;
    if let Some(actions) = message.get("actions").and_then(|v| v.as_array()) {
        // One quote per hand card and kind of play (cast or Shift). `Game::quote` reads only the
        // first quote that matches, and the table holds 16: a card's later rows change nothing,
        // and kept, they could fill the table before the cards listed after it. A variant Shift
        // lists one row per base, stack order, location and payment (Sulley & Boo - Scare Buddies
        // with a Sulley, a Boo, 4 ready ink and 3 ink drops lists 16), and the cards after it would
        // lose their quotes and fall back to the engine's own price.
        let mut quoted = std::collections::HashSet::new();
        for action in actions {
            let Some(payment) = action.get("payment") else { continue };
            let kind = action_kind(action);
            // A variant Shift (`shift_variant`) is a Shift (rule 8.10.8), so its quote is a
            // Shift's quote.
            let variant = kind == "shift_variant";
            let shift = kind == "shift" || variant;
            if kind != "play" && !shift {
                continue;
            }
            let Some(index) = action_index(action) else { continue };
            if index < 0 {
                continue;
            }
            let name = action.get("card").and_then(|v| v.as_str()).unwrap_or("");
            let Some(card) = game.db.get(name) else { continue };
            let ready = payment.get("ready_ink").and_then(|v| v.as_u64()).unwrap_or(0);
            let drops = payment.get("ink_drops").and_then(|v| v.as_u64()).unwrap_or(0);
            // A variant Shift's `ink_drops` also counts the drops its cost removes (Baymax -
            // Amped Up, "Shift Remove 2 ink drops"; the referee's payment view adds the mode's
            // `required_drops`). The engine removes those itself with the cost (`kw.shift_drops`,
            // `pay_with_drops`), so the quote is the rest: quoted too, they would be paid twice.
            // Shifting is an alternate cost (1.5.5.2) and the player pays that total cost once
            // (4.3.2.3, 4.3.2.4).
            let removed = if variant { game.db.cards[card as usize].kw.shift_drops as u64 } else { 0 };
            let cost = ready.saturating_add(drops).saturating_sub(removed);
            if quoted.insert((index, card, shift)) {
                game.quote_payment(you, index as u8, card, shift, cost.min(255) as u8);
            }
        }
    }
    Ok(())
}

/// `player_effects`: timed effects on a player rather than a card. A filter is matched through the
/// cards the referee lists as taken by it (`cards`), among both decklists; a row the referee names
/// the ability of (`source_ability`) is made as that ability makes it. An error names a row the
/// engine has no place for (D10).
fn install_player_effects(game: &mut Game, state: &Value, universe: &[u16], uid_to_slot: &HashMap<u32, u8>) -> Result<(), String> {
    let Some(rows) = state.get("player_effects").and_then(|v| v.as_array()) else { return Ok(()) };
    for row in rows {
        let num = |key: &str| row.get(key).and_then(|v| v.as_i64()).unwrap_or(0);
        let player = num("player").clamp(0, 1) as u8;
        let applied_by = row.get("applied_by").and_then(|v| v.as_i64()).unwrap_or(player as i64).clamp(0, 1) as u8;
        let (until_turn, until_phase, _) = parse_until(row.get("until"));
        let matching: Vec<u16> = strings(row.get("cards")).iter().filter_map(|name| game.db.get(name)).collect();
        match row.get("kind").and_then(|v| v.as_str()).unwrap_or("") {
            "play_forbidden" => {
                if !game.load_play_forbid(applied_by, until_turn, &matching, universe) {
                    eprintln!("player effect not loaded: {row}");
                }
            }
            "payment_modifier" => {
                let shift_only = row.get("shift_only").and_then(|v| v.as_bool()).unwrap_or(false);
                if !game.load_reduction(player, num("amount").clamp(0, 255) as u8, shift_only, &matching, universe) {
                    eprintln!("player effect not loaded: {row}");
                }
            }
            "ready_cap" => game.load_ready_cap(player, num("maximum").clamp(0, 255) as u8, until_turn),
            // "The next character you play this turn enters play exerted and gains Bodyguard …"
            // (Powhatan's Staff): rule 6.7.9, it applies as that character is played.
            "next_entry" => {
                let loaded = source_ability(row.get("source_ability"), game)
                    .is_some_and(|(card, index)| game.load_next_entry(player, card, index, until_turn));
                if !loaded {
                    eprintln!("player effect not loaded: {row}");
                }
            }
            // This turn's permission to play from the discard (Remember Me) or from under an item
            // (The Black Cauldron's RISE AND JOIN ME!, its item `source`).
            "play_permission" => {
                let source = row.get("source").and_then(|v| v.as_u64()).and_then(|uid| uid_to_slot.get(&(uid as u32)).copied());
                let used = strings(row.get("used_names"));
                let loaded = source_ability(row.get("source_ability"), game)
                    .is_some_and(|(card, index)| game.load_play_permission(player, card, index, source, &used));
                if !loaded {
                    eprintln!("player effect not loaded: {row}");
                }
            }
            // "This turn, you may ink an additional card" (rule 4.2.3.1). The engine keeps extra ink
            // for this turn only (`load_ink_allowance`), so a row that ends at another moment is
            // refused (D10). No Core card makes one, and Python's ends with its turn.
            "ink_allowance" => {
                if !game.load_ink_allowance(player, num("additional").clamp(0, 255) as u8, until_turn, until_phase) {
                    return Err(format!(
                        "an ink allowance (4.2.3.1) that doesn't end at the end of this turn (`until` {}): this engine \
                         keeps extra ink for this turn only: {row}",
                        row.get("until").unwrap_or(&Value::Null)
                    ));
                }
            }
            other => eprintln!("player effect of unknown kind {other:?} not loaded: {row}"),
        }
    }
    Ok(())
}

/// The referee's `source_ability` (`{"card": name, "index": i}`): the card and the ability's position
/// in its program (as `used_this_turn` gives it) whose effect made a timed row or a floating ability.
fn source_ability(value: Option<&Value>, game: &Game) -> Option<(u16, u8)> {
    let value = value?;
    let card = game.db.get(value.get("card")?.as_str()?)?;
    let index = value.get("index")?.as_u64()?;
    (index < 256).then_some((card, index as u8))
}

fn restrict_bits(value: Option<&Value>) -> u8 {
    match value {
        Some(Value::String(name)) => one_restrict(name),
        Some(Value::Array(names)) => names.iter().fold(0u8, |bits, name| bits | one_restrict(name.as_str().unwrap_or(""))),
        _ => 0,
    }
}

fn one_restrict(name: &str) -> u8 {
    match name {
        "quest" => RESTRICT_QUEST,
        "challenge" => RESTRICT_CHALLENGE,
        "be_challenged" => RESTRICT_BE_CHALLENGED,
        "ready" => RESTRICT_READY,
        "move" => RESTRICT_MOVE,
        "sing" => RESTRICT_SING,
        // "Takes no damage from challenges" / "… while challenging" for a time (Beast - Snowfield
        // Troublemaker, Pushing Boundaries).
        "challenge_damage" => RESTRICT_CHALLENGE_DAMAGE,
        "damage_while_challenging" => RESTRICT_DAMAGE_CHALLENGING,
        _ => 0,
    }
}

fn permit_bits(value: Option<&Value>) -> u8 {
    let names: Vec<&str> = match value {
        Some(Value::String(name)) => vec![name.as_str()],
        Some(Value::Array(names)) => names.iter().filter_map(|n| n.as_str()).collect(),
        _ => Vec::new(),
    };
    names.iter().fold(0u8, |bits, name| bits | if *name == "challenge_ready" { PERMIT_CHALLENGE_READY } else { 0 })
}

/// A numeric keyword's amount (`{"Challenger": 2}`), 0 when absent.
fn keyword_amount(keywords: Option<&Value>, name: &str) -> i8 {
    keywords
        .and_then(|v| v.get(name))
        .and_then(|v| v.as_i64().or_else(|| v.as_bool().map(|b| b as i64)))
        .unwrap_or(0)
        .clamp(-127, 127) as i8
}

fn stat_delta(changes: Option<&Value>, key: &str) -> i8 {
    changes
        .and_then(|v| v.get(key))
        .and_then(|v| v.as_i64())
        .unwrap_or(0)
        .clamp(-127, 127) as i8
}

fn parse_until(value: Option<&Value>) -> (u16, u8, Option<u32>) {
    let Some(until) = value else { return (0, 0, None) };
    if let Some(uid) = until.get("while_in_play").and_then(|v| v.as_u64()) {
        return (0, 0, Some(uid as u32));
    }
    let turn = until.get("turn").and_then(|v| v.as_u64()).unwrap_or(0) as u16;
    let phase = match until.get("phase").and_then(|v| v.as_str()).unwrap_or("") {
        "start" => UNTIL_START,
        "ready" => UNTIL_READY,
        "end" => UNTIL_END,
        "challenge" => UNTIL_CHALLENGE,
        _ => 0,
    };
    (turn, phase, None)
}

fn read_seat(player: &Value, db: &CardDb) -> Result<SeenPlayer, String> {
    let hand_hidden = player.get("hand").map(|v| v.is_null()).unwrap_or(true);
    let hand_names = if hand_hidden {
        Vec::new()
    } else {
        strings(player.get("hand"))
    };
    let mut hand = Vec::new();
    for name in &hand_names {
        hand.push(require_card(db, name)?);
    }
    let mut discard = Vec::new();
    for name in strings(player.get("discard")) {
        discard.push(require_card(db, &name)?);
    }
    let mut board = Vec::new();
    if let Some(cards) = player.get("board").and_then(|v| v.as_array()) {
        for card in cards {
            board.push(read_permanent(card, db)?);
        }
    }
    let public_top = player
        .get("public_deck_top")
        .and_then(|v| v.as_str())
        .map(|name| require_card(db, name))
        .transpose()?;
    Ok(SeenPlayer {
        lore: player.get("lore").and_then(|v| v.as_i64()).unwrap_or(0) as i16,
        ink: player.get("ink").and_then(|v| v.as_u64()).unwrap_or(0) as u8,
        ready_ink: player.get("ready_ink").and_then(|v| v.as_u64()).unwrap_or(0) as u8,
        ink_drops: player.get("ink_drops").and_then(|v| v.as_u64()).unwrap_or(0) as u8,
        inked_this_turn: player.get("inked_this_turn").and_then(|v| v.as_u64()).unwrap_or(0) as u8,
        hand_size: player.get("hand_size").and_then(|v| v.as_u64()).unwrap_or(hand.len() as u64) as u8,
        hand,
        hand_hidden,
        deck_size: player.get("deck_size").and_then(|v| v.as_u64()).unwrap_or(0) as u8,
        discard,
        board,
        public_top,
    })
}

fn read_permanent(card: &Value, db: &CardDb) -> Result<SeenPermanent, String> {
    let name = card.get("card").and_then(|v| v.as_str()).unwrap_or("");
    let mut under = Vec::new();
    let mut facedown = 0u8;
    if let Some(stack) = card.get("under").and_then(|v| v.as_array()) {
        for entry in stack {
            let faceup = entry.get("faceup").and_then(|v| v.as_bool()).unwrap_or(false);
            if faceup {
                if let Some(name) = entry.get("card").and_then(|v| v.as_str()) {
                    under.push(require_card(db, name)?);
                }
            } else {
                facedown = facedown.saturating_add(1);
            }
        }
    }
    Ok(SeenPermanent {
        uid: card.get("uid").and_then(|v| v.as_u64()).unwrap_or(0) as u32,
        card: require_card(db, name)?,
        ready: card.get("ready").and_then(|v| v.as_bool()).unwrap_or(true),
        dry: card.get("dry").and_then(|v| v.as_bool()).unwrap_or(true),
        damage: card.get("damage").and_then(|v| v.as_u64()).unwrap_or(0) as u8,
        strength: card.get("strength").and_then(as_i16).unwrap_or(0),
        willpower: card.get("willpower").and_then(as_i16).unwrap_or(0),
        lore: card.get("lore").and_then(as_i16).unwrap_or(0),
        location: card.get("location").and_then(|v| v.as_u64()).map(|n| n as u32),
        under,
        facedown,
        no_quest: card.get("no_quest").and_then(|v| v.as_bool()).unwrap_or(false),
        no_challenge: card.get("no_challenge").and_then(|v| v.as_bool()).unwrap_or(false),
        boosted: card.get("boosted").and_then(|v| v.as_bool()).unwrap_or(false),
        keywords: keyword_bits(card.get("keywords")),
        restricted: restrict_bits(card.get("restricted")),
    })
}

fn keyword_bits(value: Option<&Value>) -> u16 {
    let Some(obj) = value.and_then(|v| v.as_object()) else {
        return 0;
    };
    let mut bits = 0u16;
    for (name, amount) in obj {
        let on = amount.as_bool() == Some(true) || amount.as_i64().unwrap_or(0) != 0;
        if !on {
            continue;
        }
        bits |= match name.as_str() {
            "Bodyguard" => KW_BODYGUARD,
            "Evasive" => KW_EVASIVE,
            "Reckless" => KW_RECKLESS,
            "Rush" => KW_RUSH,
            "Ward" => KW_WARD,
            "Support" => KW_SUPPORT,
            "Vanish" => KW_VANISH,
            "Alert" => KW_ALERT,
            "Adventurous" => KW_ADVENTUROUS,
            "Voiceless" => KW_VOICELESS,
            _ => 0,
        };
    }
    bits
}

fn require_card(db: &CardDb, name: &str) -> Result<u16, String> {
    db.get(name).ok_or_else(|| format!("unknown card {name}"))
}

fn invert(uid_to_slot: &HashMap<u32, u8>) -> HashMap<u8, u32> {
    uid_to_slot.iter().map(|(uid, slot)| (*slot, *uid)).collect()
}

fn action_uid(action: &Value, field: &str) -> Option<u32> {
    action.get(field).and_then(|v| v.as_u64()).map(|n| n as u32)
}

fn action_index(action: &Value) -> Option<i64> {
    action.get("index").and_then(|v| v.as_i64())
}

fn action_id(action: &Value) -> Option<i64> {
    action.get("id").and_then(|v| v.as_i64())
}

fn action_kind(action: &Value) -> &str {
    action.get("kind").and_then(|v| v.as_str()).unwrap_or("")
}

fn is_main_kind(kind: &str) -> bool {
    matches!(
        kind,
        "ink" | "play" | "shift" | "shift_variant" | "sing" | "begin_singing" | "quest" | "challenge" | "move" | "activate"
            | "boost" | "end"
    )
}

fn strings(value: Option<&Value>) -> Vec<String> {
    value
        .and_then(|v| v.as_array())
        .map(|arr| arr.iter().filter_map(|v| v.as_str().map(|s| s.to_string())).collect())
        .unwrap_or_default()
}

fn as_i16(value: &Value) -> Option<i16> {
    value.as_i64().map(|n| n.clamp(i16::MIN as i64, i16::MAX as i64) as i16)
}

/// Seed for filling hidden zones from the known decklists. Same decision, same fill.
fn mix_seed(game: &str, message: &Value) -> u64 {
    let decision = message.get("decision").and_then(|v| v.as_u64()).unwrap_or(0);
    let mut hash = 0xcbf29ce484222325u64;
    for byte in game.bytes() {
        hash ^= byte as u64;
        hash = hash.wrapping_mul(0x100000001b3);
    }
    hash ^ decision.wrapping_mul(0x9E3779B97F4A7C15)
}

/// How many names from a pool our engine can actually play.
pub fn pool_coverage(db: &CardDb, names: impl IntoIterator<Item = impl AsRef<str>>) -> PoolCoverage {
    let mut coverage = PoolCoverage::default();
    for name in names {
        let name = name.as_ref();
        if name.is_empty() {
            continue;
        }
        coverage.pool += 1;
        match db.get(name) {
            Some(idx) if db.cards[idx as usize].implemented => coverage.playable += 1,
            Some(_) => {
                coverage.unimplemented += 1;
                if coverage.examples.len() < 12 {
                    coverage.examples.push(name.to_string());
                }
            }
            None => {
                coverage.missing += 1;
                if coverage.examples.len() < 12 {
                    coverage.examples.push(name.to_string());
                }
            }
        }
    }
    coverage
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct PoolCoverage {
    pub pool: usize,
    pub playable: usize,
    pub unimplemented: usize,
    pub missing: usize,
    pub examples: Vec<String>,
}
