//! `planner_guest`: this project's own Rust planner at the referee's table.
//!
//! It speaks `lorcana-guest/1` (planner/GUEST_PROTOCOL.md) so that `planner/guest_match.py` can
//! referee its games against the Python pilots. It is NOT the black-box guest of AGENTS.md ("Guest
//! matches", `grok-guest/`): it is built only from this repository's engine and the
//! `lorcana-guest` adapter, and it labels itself so in its hello reply and in every log line.
//!
//! Every message first goes through the adapter (`lorcana_guest::Session`) unchanged, so
//! `LORCANA_SELF_CHECK=1` (or `--self-check`) still diffs our legal moves against the referee's
//! list and writes one `self_check` JSON line per difference to stderr, exactly as the
//! `lorcana-guest` binary does. The reply is then chosen on a Rust position of the game:
//!
//! - **The position lives through the turn.** After each reply the engine moves for it are applied
//!   to the position, and at the next decision the position is followed on through the steps the
//!   reply already settled (`effects::chain`) and compared with what the referee shows
//!   (`live::agree`: board, lore, ink, hand and deck sizes, discards, our hand). While it agrees it
//!   is used as it is, so a permanent keeps its slot from one decision to the next and a plan
//!   naming slots stays valid. It is rebuilt from the referee's visible state
//!   (`Session::load_position`) only when it disagrees, when the opponent has moved (a new turn,
//!   or a choice of theirs in ours), or when its moves differ from the referee's list. Our own
//!   hand, which we see, replaces cards the position drew at random (`live::sync_hand`).
//! - **Free moves** (a decision offering ink, play, quest, challenge, ... end): the engine's legal
//!   moves are paired with the referee's actions by canonical key (pairing.rs), the chooser picks
//!   one, and then its payment (ink drops, an extra cost, a move discount) when the referee lists
//!   several ways to pay (effects::payment).
//! - **Choices inside an effect** (a triggered ability to resolve or decline, a target, a mode, a
//!   card to discard, ...): the engine's choice moves are applied to copies, what each did is
//!   compared with what each referee option names, and the chooser picks step by step until one
//!   referee option is left (effects::project). When the positions disagree or the options can't
//!   be told apart this way, the decision falls back to `Chooser::choose_unrebuilt` (by default the
//!   first offered action) and the reason is logged.
//! - Mulligans keep the opening hand, as the Python pilots do.
//!
//!   planner_guest [--chooser first|random|pilot] [--seed N] [--self-check] [--log-decisions]
//!
//! stdin: one referee message per line. stdout: exactly one reply per line. stderr: logs, as JSON
//! lines whose `type` starts with `planner_guest`: one `planner_guest_game` per game (how each
//! decision was answered, whether the position was followed or rebuilt, the pairing, the
//! self-check's counts, the chooser's counters), a `planner_guest_effect` per choice inside an
//! effect with more than one option (steered, or the fallback's reason), `planner_guest_collision`
//! where moves share a key, `planner_guest_unpaired` where an offered move has no counterpart,
//! `planner_guest_rebuild` where a rebuilt position's counts differ from the referee's or it holds
//! a duplicated deck-top card, `planner_guest_fallback` where a free move couldn't use the
//! chooser; plus the adapter's own lines (`self_check` rows when the self-check is on).
//!
//! # The rebuilt position
//!
//! `Session::load_position` = `Game::from_visible` plus the adapter's `install_referee` and
//! `install_player_effects` (crates/guest/src/lib.rs). It rebuilds a main-phase position with
//! nothing pending: no bag, no pending card, no choice, no challenge, no singing.
//!
//! Taken from the referee's `state`, as the table shows it:
//! - turn (the engine counts rounds, `(turn + 1) / 2`; the referee's count is kept as the clock),
//!   the active seat, the starting seat;
//! - per seat: lore, inkwell size, ready ink, ink drops, cards inked this turn, hand size, discard
//!   pile in order, and the guest's own hand in order;
//! - every card in play: card, ready, drying, damage, location, face-up cards under it (and how
//!   many face-down), no_quest, no_challenge, boosted, `restricted`, current keywords, and current
//!   strength, willpower, lore, Challenger, Resist and Singer (settled to the referee's values);
//! - timed effects: each card's `lasting_effects` (stat changes, keywords, restrictions,
//!   permissions, classifications, damage barriers, ones that start later), `global_effects`,
//!   `used_this_turn`, `played_with_drop`, this turn's `turn_history`, the `player_effects` kinds
//!   play_forbidden, payment_modifier and ready_cap (play_permission, ink_allowance and next_entry
//!   are not loaded), and each offered play's `payment` (the real cost at this position).
//!
//! Dealt, because no player at the table sees them (the referee never sends them): for each seat,
//! the decklist minus its visible cards (own hand, discard, cards in play, face-up cards under) is
//! shuffled with the game's RNG, seeded from the game id and the decision number only, and dealt
//! to the face-down cards under permanents, the inkwell, the hidden hand (the opponent's) and,
//! shuffled again, the deck; a `public_deck_top` goes on top (after the hidden zones were dealt,
//! so its card can end up there twice: `pairing::deck_top_duplicates` logs it). Both inkwells
//! hold random cards of the remainder (the cards really inked were public when inked, rule
//! 4.2.1.1, but `state` doesn't list them), the opponent's hand and both deck orders are random,
//! and the same decision always rebuilds the same deal. A choice can't depend on where the hidden
//! cards really are; a planner re-deals them itself (`Game::search_redeal`, `Game::determinize`).

#[path = "planner_guest/effects.rs"]
mod effects;
#[path = "planner_guest/live.rs"]
mod live;
#[path = "planner_guest/pairing.rs"]
mod pairing;

use std::collections::{BTreeMap, HashMap};
use std::io::{self, BufRead, Write};
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::time::Instant;

use lorcana_engine::{Game, Move, Rng};
use lorcana_guest::planner_hook;
use lorcana_guest::Session;
use lorcana_planner::chooser::{Chooser, GameInfo};
use lorcana_planner::scorer::V4;
use lorcana_planner::search::{Aggregate, LoreBoardScorer, Pilot, PlannerConfig};
use lorcana_planner::Scorer;
use serde_json::{json, Value};
use std::path::{Path, PathBuf};

use effects::{Claims, Projection};
use live::Live;
use pairing::{action_id, action_kind, Paired};

/// How every log line and the summary of a match name this program.
const GUEST_LABEL: &str = "this project's Rust planner (not the black-box guest)";
/// The hello reply's `name` (the referee keeps 80 characters).
const HELLO_NAME: &str = "lorcana-lab Rust planner (own; not the black-box guest)";
/// The search may recurse deeply; the engine's own decision thread uses 16 MB.
const STACK_BYTES: usize = 256 * 1024 * 1024;
/// Engine steps followed or walked for one reply.
const STEP_LIMIT: usize = 12;
/// Forced replies in a row whose effect the position may show only later.
const FORCED_LIMIT: u32 = 8;

const USAGE: &str = "usage: planner_guest [--chooser first|random|pilot|v4] [--seed N] [--self-check] [--log-decisions]
                     [--encoder FILE] [--net FILE] [--width W] [--depth D] [--samples K] [--vote]
                     [--keep-looked-at] [--hide-all]
  --chooser first   play the first of the engine's moves that fit the referee's options (default)
  --chooser random  play a uniformly random one, from a seed (--seed, default 0) mixed with the game id
  --chooser pilot   v4's turn search (search::Pilot) with the stand-in lore-and-board score, seeded by --seed
  --chooser v4      v4's turn search with v4's board score (scorer::V4: the encoder + v4's network); the
                    data files default to crates/planner/data/encoder-v4.json and data/v4-net
  --width/--depth/--samples/--vote/--keep-looked-at/--hide-all   planner settings for pilot and v4
                    (search::PlannerConfig; the defaults are v4's)
  --self-check      diff our legal moves against the referee's on stderr (also LORCANA_SELF_CHECK=1)
  --log-decisions   one planner_guest_decision JSON line per decision on stderr (also PLANNER_GUEST_LOG=decisions)";

// --- choosers ---------------------------------------------------------------------------------

/// The first move that fits (engine order).
struct FirstChooser;

impl Chooser for FirstChooser {
    fn choose(&mut self, _g: &Game, _me: u8, _legal: &[Move]) -> usize {
        0
    }

    fn name(&self) -> String {
        "first".into()
    }
}

/// A uniformly random move that fits, and a uniformly random action where nothing can be mapped.
/// Reseeded at every game from `--seed` and the game id, so a game replays the same way no matter
/// which games the process played before it.
struct RandomChooser {
    seed: u64,
    rng: Rng,
}

impl RandomChooser {
    fn new(seed: u64) -> Self {
        Self { seed, rng: Rng::new(mix(seed, "")) }
    }
}

impl Chooser for RandomChooser {
    fn choose(&mut self, _g: &Game, _me: u8, legal: &[Move]) -> usize {
        self.rng.gen_index(legal.len())
    }

    fn choose_unrebuilt(&mut self, _decide: &Value, actions: &[Value]) -> Option<usize> {
        Some(self.rng.gen_index(actions.len()))
    }

    fn new_game(&mut self, info: &GameInfo) {
        self.rng = Rng::new(mix(self.seed, &info.game));
    }

    fn name(&self) -> String {
        format!("random:{}", self.seed)
    }
}

/// v4's turn search (`search::Pilot`) over a board score: the stand-in lore-and-board score
/// (`--chooser pilot`, a functional test of plan following through this binary) or v4's own
/// (`--chooser v4`, scorer::V4).
struct PilotChooser<S: Scorer> {
    pilot: Pilot<S>,
    label: String,
    /// This game's calls, the calls with more than one move, and the search's counters when the
    /// game started (they run on through the process).
    calls: u64,
    choices: u64,
    at_start: lorcana_planner::search::Stats,
}

impl<S: Scorer> PilotChooser<S> {
    fn new(config: PlannerConfig, scorer: S, label: String) -> Self {
        let pilot = Pilot::new(config, scorer);
        let at_start = pilot.stats();
        Self { pilot, label, calls: 0, choices: 0, at_start }
    }
}

impl<S: Scorer> Chooser for PilotChooser<S> {
    fn choose(&mut self, g: &Game, me: u8, legal: &[Move]) -> usize {
        self.calls += 1;
        self.choices += u64::from(legal.len() > 1);
        self.pilot.choose(g, me, legal)
    }

    fn new_game(&mut self, _info: &GameInfo) {
        self.pilot.clear_plan();
        self.calls = 0;
        self.choices = 0;
        self.at_start = self.pilot.stats();
    }

    fn name(&self) -> String {
        self.label.clone()
    }

    /// This game's counters: calls (every engine move taken for us), choices (calls with more than
    /// one move), the search's searches, replans (a plan was there but didn't fit), greedy picks
    /// and nodes.
    fn report(&self) -> Value {
        let (s, a) = (self.pilot.stats(), self.at_start);
        json!({"calls": self.calls, "choices": self.choices, "searches": s.searches - a.searches,
               "replans": s.replans - a.replans, "greedy": s.greedy - a.greedy, "nodes": s.nodes - a.nodes,
               "lethal_searches": s.lethal_searches - a.lethal_searches, "lethal_found": s.lethal_found - a.lethal_found,
               "plan_left": self.pilot.plan().len()})
    }
}

/// The planner settings: v4's (`PlannerConfig::default()`) with any command-line overrides.
fn planner_config(o: &Options) -> PlannerConfig {
    let mut c = PlannerConfig { seed: o.seed, ..PlannerConfig::default() };
    if let Some(w) = o.width {
        c.width = w;
    }
    if let Some(d) = o.depth {
        c.depth = d;
    }
    if let Some(k) = o.samples {
        c.samples = k;
    }
    if o.vote {
        c.aggregate = Aggregate::Vote;
    }
    c.keep_looked_at |= o.keep_looked_at;
    c.hide_all |= o.hide_all;
    c
}

/// The settings in a chooser's name, so a transcript says exactly which planner played.
fn settings_label(c: &PlannerConfig) -> String {
    let mut s = format!("w{}:d{}:k{}", c.width, c.depth, c.samples);
    if c.samples > 1 {
        s += if c.aggregate == Aggregate::Vote { ":vote" } else { ":mean" };
    }
    if c.keep_looked_at {
        s += ":keep-looked-at";
    }
    if c.hide_all {
        s += ":hide-all";
    }
    format!("{s}:seed{}", c.seed)
}

fn make_chooser(o: &Options) -> Result<Box<dyn Chooser>, String> {
    let config = planner_config(o);
    match o.chooser.as_str() {
        "first" => Ok(Box::new(FirstChooser)),
        "random" => Ok(Box::new(RandomChooser::new(o.seed))),
        "pilot" => {
            let label = format!("pilot:lore-board:{}", settings_label(&config));
            Ok(Box::new(PilotChooser::new(config, LoreBoardScorer, label)))
        }
        "v4" => {
            let data = Path::new(env!("CARGO_MANIFEST_DIR")).join("data");
            let encoder = o.encoder.clone().unwrap_or_else(|| data.join("encoder-v4.json"));
            let net = o.net.clone().unwrap_or_else(|| data.join("v4-net"));
            let label = format!("v4:{}", settings_label(&config));
            Ok(Box::new(PilotChooser::new(config, V4::load(&encoder, &net), label)))
        }
        other => Err(format!("unknown chooser {other:?}")),
    }
}

/// FNV-1a of the text, mixed with the seed (the adapter seeds its hidden-card fill the same way).
fn mix(seed: u64, text: &str) -> u64 {
    let mut hash = 0xcbf2_9ce4_8422_2325u64;
    for byte in text.bytes() {
        hash ^= byte as u64;
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    }
    hash ^ seed.wrapping_mul(0x9E37_79B9_7F4A_7C15)
}

fn kinds_of(actions: &[Value]) -> String {
    let mut kinds: Vec<&str> = actions.iter().map(action_kind).collect();
    kinds.sort_unstable();
    kinds.dedup();
    kinds.join("+")
}

fn log(line: Value) {
    eprintln!("{}", serde_json::to_string(&line).unwrap_or_default());
}

// --- the harness --------------------------------------------------------------------------------

/// How a decision was answered.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Route {
    /// A free move the chooser picked among the paired engine moves.
    Chooser,
    /// A choice inside an effect with one option.
    Forced,
    /// A choice inside an effect the chooser made on the engine's choice moves.
    Steered,
    /// A choice inside an effect that fell back to `choose_unrebuilt`.
    EffectFallback,
    /// Free-move fallbacks: no position, the other seat to move, nothing paired, a bad index, a
    /// panic, no game.
    RebuildFailed,
    WrongSeat,
    NoPairedMove,
    OutOfRange,
    Panic,
    NoGame,
}

const ROUTES: [Route; 10] = [
    Route::Chooser,
    Route::Forced,
    Route::Steered,
    Route::EffectFallback,
    Route::RebuildFailed,
    Route::WrongSeat,
    Route::NoPairedMove,
    Route::OutOfRange,
    Route::Panic,
    Route::NoGame,
];

impl Route {
    fn as_str(self) -> &'static str {
        match self {
            Route::Chooser => "chooser",
            Route::Forced => "forced",
            Route::Steered => "steered",
            Route::EffectFallback => "effect_fallback",
            Route::RebuildFailed => "rebuild_failed",
            Route::WrongSeat => "wrong_seat",
            Route::NoPairedMove => "no_paired_move",
            Route::OutOfRange => "out_of_range",
            Route::Panic => "panic",
            Route::NoGame => "no_game",
        }
    }
}

struct Pick {
    action: i64,
    route: Route,
    /// Where the position came from: "followed", "rebuilt", or none.
    position: Option<&'static str>,
    engine_moves: Vec<String>,
    offered: usize,
    reason: Option<String>,
}

/// The reply we sent, to follow it in the position at the next decision.
struct Sent {
    /// The position before the reply, if there was one.
    before: Option<Live>,
    actions: Vec<Value>,
    state: Value,
    /// At a free move, how the engine moves paired with `actions`.
    main: Option<Paired>,
    /// The option sent (index into `actions`), and the engine moves taken for it, already told
    /// to the chooser.
    chosen: usize,
    path: Vec<Move>,
    /// Forced replies in a row the position hasn't shown yet.
    forced_run: u32,
    /// Why there was no position for the reply (passed on to the next decision).
    why_none: Option<String>,
    /// The reply was a steered choice inside an effect: whether the position agrees at the next
    /// decision checks the pairing.
    steered: bool,
}

/// The position at a decision, followed from the previous reply.
struct Followed {
    live: Option<Live>,
    /// The position agrees with the referee's state at this decision.
    verified: bool,
    reason: Option<String>,
    forced_run: u32,
}

impl Followed {
    fn none(reason: impl Into<String>) -> Self {
        Self { live: None, verified: false, reason: Some(reason.into()), forced_run: 0 }
    }
}

#[derive(Default)]
struct GameStats {
    decisions: u32,
    mulligans: u32,
    routes: BTreeMap<&'static str, u32>,
    /// Free moves: position followed, or rebuilt (and why).
    positions: BTreeMap<String, u32>,
    /// Choices inside effects with more than one option: steered, or fell back (and why); by kind.
    effects: BTreeMap<String, u32>,
    effect_kinds: BTreeMap<String, [u32; 2]>,
    payments: BTreeMap<String, u32>,
    /// At the decision after a steered choice: the position agreed, or why not.
    after_steered: BTreeMap<String, u32>,
    /// Free moves at which a fresh rebuild was compared with the followed position, and those at
    /// which some permanent would have changed slot.
    slots_compared: u32,
    slots_renumbered: u32,
    hand_syncs: u32,
    collisions: u32,
    ambiguous: u32,
    engine_moves: u64,
    engine_keyless: u64,
    engine_unoffered: u64,
    referee_keyed: u64,
    referee_reached: u64,
    referee_unkeyed: u64,
    chooser_options: u64,
    size_diffs: u32,
    deck_top_duplicates: u32,
    ms_total: u64,
    ms_max: u64,
    checks_before: u32,
    mismatches_before: u32,
}

fn bump(map: &mut BTreeMap<String, u32>, key: impl Into<String>) {
    *map.entry(key.into()).or_insert(0) += 1;
}

struct Harness {
    session: Session,
    chooser: Box<dyn Chooser>,
    chooser_name: String,
    self_check: bool,
    log_decisions: bool,
    game: Option<GameInfo>,
    decks: [HashMap<String, usize>; 2],
    sent: Option<Sent>,
    stats: GameStats,
    games: u32,
}

impl Harness {
    fn new(chooser: Box<dyn Chooser>, self_check: bool, log_decisions: bool) -> Self {
        let mut session = Session::new();
        session.set_self_check(self_check);
        let chooser_name = chooser.name();
        Self {
            session,
            chooser,
            chooser_name,
            self_check,
            log_decisions,
            game: None,
            decks: [HashMap::new(), HashMap::new()],
            sent: None,
            stats: GameStats::default(),
            games: 0,
        }
    }

    fn handle(&mut self, message: &Value) -> Value {
        match message.get("type").and_then(|v| v.as_str()).unwrap_or("") {
            "hello" => {
                let mut reply = self.session.reply_isolated(message);
                reply["name"] = json!(HELLO_NAME);
                reply["version"] = json!(format!("planner_guest {} chooser={}", env!("CARGO_PKG_VERSION"), self.chooser_name));
                reply
            }
            "game_start" => self.game_start(message),
            "mulligan" => {
                self.stats.mulligans += 1;
                self.session.reply_isolated(message)
            }
            "decide" => self.decide(message),
            "game_over" => {
                self.finish_game(message);
                self.session.reply_isolated(message)
            }
            _ => self.session.reply_isolated(message),
        }
    }

    fn game_start(&mut self, message: &Value) -> Value {
        let reply = self.session.reply_isolated(message);
        self.stats = GameStats {
            checks_before: self.session.checked_count(),
            mismatches_before: self.session.mismatch_count(),
            ..GameStats::default()
        };
        self.sent = None;
        if reply.get("type").and_then(|v| v.as_str()) != Some("ready") {
            self.game = None;
            return reply;
        }
        for seat in 0..2 {
            self.decks[seat] = message["decks"][seat]
                .as_array()
                .into_iter()
                .flatten()
                .filter_map(|e| Some((e.get("name")?.as_str()?.to_string(), e.get("count")?.as_u64()? as usize)))
                .collect();
        }
        let seat = |key: &str| message.get(key).and_then(|v| v.as_u64()).unwrap_or(0).min(1) as u8;
        let info = GameInfo {
            game: message.get("game").and_then(|v| v.as_str()).unwrap_or("").to_string(),
            you: seat("you"),
            first_player: seat("first_player"),
            timeout_seconds: self.session.timeout_seconds(),
        };
        self.games += 1;
        if catch_unwind(AssertUnwindSafe(|| self.chooser.new_game(&info))).is_err() {
            log(json!({"type": "planner_guest_fallback", "guest": GUEST_LABEL, "game": info.game,
                       "reason": "chooser panicked in new_game"}));
        }
        self.game = Some(info);
        reply
    }

    fn decide(&mut self, message: &Value) -> Value {
        let started = Instant::now();
        // The adapter's own decide: its self-check diff and log, and its first-action reply.
        let base = self.session.reply_isolated(message);
        let actions: Vec<Value> = message.get("actions").and_then(|v| v.as_array()).cloned().unwrap_or_default();
        if actions.is_empty() || base.get("type").and_then(|v| v.as_str()) != Some("choose") {
            self.sent = None;
            return base; // an empty list: the adapter's reply, with its disagreement note
        }
        let pick = match catch_unwind(AssertUnwindSafe(|| self.pick(message, &actions))) {
            Ok(pick) => pick,
            Err(_) => {
                self.sent = None;
                Pick {
                    action: action_id(&actions[0]).unwrap_or(0),
                    route: Route::Panic,
                    position: None,
                    engine_moves: Vec::new(),
                    offered: actions.len(),
                    reason: Some("picking panicked".into()),
                }
            }
        };
        let ms = started.elapsed().as_millis() as u64;
        let stats = &mut self.stats;
        stats.decisions += 1;
        *stats.routes.entry(pick.route.as_str()).or_insert(0) += 1;
        stats.ms_total += ms;
        stats.ms_max = stats.ms_max.max(ms);
        let decision = base.get("decision").cloned().unwrap_or(Value::Null);
        let game_id = message.get("game").cloned().unwrap_or(Value::Null);
        if matches!(pick.route, Route::RebuildFailed | Route::WrongSeat | Route::NoPairedMove | Route::OutOfRange | Route::Panic | Route::NoGame) {
            log(json!({"type": "planner_guest_fallback", "guest": GUEST_LABEL, "game": game_id, "decision": decision,
                       "route": pick.route.as_str(), "reason": pick.reason, "kinds": kinds_of(&actions)}));
        }
        if self.log_decisions {
            let chosen = actions.iter().find(|a| action_id(a) == Some(pick.action));
            log(json!({"type": "planner_guest_decision", "game": game_id, "decision": decision,
                       "route": pick.route.as_str(), "position": pick.position, "reason": pick.reason,
                       "action": pick.action, "kind": chosen.map(action_kind), "label": chosen.and_then(|a| a.get("label")).cloned(),
                       "engine_moves": pick.engine_moves, "offered": pick.offered, "ms": ms}));
        }
        json!({"type": "choose", "decision": decision, "action": pick.action})
    }

    fn pick(&mut self, message: &Value, actions: &[Value]) -> Pick {
        self.chooser.observe_decide(message);
        let Some(info) = self.game.clone() else {
            self.sent = None;
            return self.fallback(message, actions, Route::NoGame, None, None);
        };
        let main = planner_hook::is_main_decision(actions);
        let followed = self.follow(message, info.you, main, actions.len() == 1);
        if main {
            self.free_move(message, actions, &info, followed)
        } else {
            self.effect_choice(message, actions, &info, followed)
        }
    }

    /// The position for this decision: the previous one followed through our reply.
    fn follow(&mut self, message: &Value, you: u8, main: bool, forced: bool) -> Followed {
        let Some(sent) = self.sent.take() else { return Followed::none("no position") };
        let Some(before) = sent.before.clone() else {
            return Followed::none(sent.why_none.clone().unwrap_or_else(|| "no position since our previous reply".into()));
        };
        let moves = message.get("moves").and_then(|v| v.as_array()).cloned().unwrap_or_default();
        let seat_of = |m: &Value| m.get("seat").and_then(|v| v.as_u64()).map(|s| s as u8);
        let Some(first) = moves.first() else { return Followed::none("no move reported") };
        if seat_of(first) != Some(you) || moves[1..].iter().any(|m| seat_of(m) != Some(you)) {
            return Followed::none("the opponent moved");
        }
        // Which option the referee applied: ours, or (when a recorded game is replayed) another one
        // with the label the referee reports; several with that label are each tried in turn.
        let text = first.get("text").and_then(|v| v.as_str()).unwrap_or("");
        let kind = first.get("kind").and_then(|v| v.as_str()).unwrap_or("");
        let mut named: Vec<usize> = (0..sent.actions.len())
            .filter(|&i| action_kind(&sent.actions[i]) == kind && sent.actions[i].get("label").and_then(|v| v.as_str()) == Some(text))
            .collect();
        if named.is_empty() {
            return Followed::none("our move is not one we can name");
        }
        if let Some(i) = named.iter().position(|&i| i == sent.chosen) {
            named.swap(0, i);
        }
        let mut last = String::new();
        for &reported in &named {
            match self.attempt(&sent, &before, reported, message, you, main, forced) {
                Ok((live, report, unverified)) => {
                    for (position, mv) in &report {
                        self.chooser.choose(position, you, std::slice::from_ref(mv));
                    }
                    let verified = unverified.is_none();
                    if sent.steered {
                        bump(&mut self.stats.after_steered, if verified { "agrees" } else { "not yet shown (forced reply)" });
                    }
                    let forced_run = if verified { 0 } else { sent.forced_run + 1 };
                    let reason = unverified.map(|why| format!("disagrees: {why}"));
                    return Followed { live: Some(live), verified, reason, forced_run };
                }
                Err(e) => last = e,
            }
        }
        if sent.steered {
            bump(&mut self.stats.after_steered, format!("disagrees: {}", reason_class(&last)));
        }
        Followed::none(format!("disagrees: {last}"))
    }

    /// Follow the previous decision's option `reported` from `before`: the engine moves sent for it
    /// (or, for another option, the engine move paired with it), then the steps it settles, up to
    /// the first position that shows what the referee shows now. Returns that position, the moves
    /// to tell the chooser about (not yet told), and, for a position that doesn't agree yet, why (it
    /// is kept through a forced reply, whose effect the referee may show only later).
    fn attempt(
        &mut self,
        sent: &Sent,
        before: &Live,
        reported: usize,
        message: &Value,
        you: u8,
        main: bool,
        forced: bool,
    ) -> Result<(Live, Vec<(Game, Move)>, Option<String>), String> {
        let claims = effects::claims(&sent.actions[reported], &sent.state, you);
        let mut start = before.game.clone();
        let mut report = Vec::new();
        if reported == sent.chosen {
            for &mv in &sent.path {
                start.apply(mv);
            }
        } else if let Some(paired) = &sent.main {
            let engine: Vec<Move> =
                (0..paired.moves.len()).filter(|&i| paired.groups[i].contains(&reported)).map(|i| paired.moves[i]).collect();
            if engine.len() != 1 {
                return Err("the reported free move has no single engine move".into());
            }
            report.push((start.clone(), engine[0]));
            start.apply(engine[0]);
        }
        let (positions, steps) = effects::chain(&start, before, &claims, you, STEP_LIMIT);
        let mut last = String::new();
        for (k, position) in positions.iter().enumerate() {
            let mut candidate = Live { game: position.clone(), uid_to_slot: before.uid_to_slot.clone() };
            match self.agree(&mut candidate, &message["state"], you) {
                Ok(map) => {
                    let fits = if main {
                        position.is_settled() && position.to_move() == you && position.active() == you
                    } else {
                        effects::our_choice(position, you)
                    };
                    if !fits {
                        last = if main { "the position is still resolving".into() } else { "the position has no choice for us".into() };
                        continue;
                    }
                    report.extend((0..k).map(|i| (positions[i].clone(), steps[i])));
                    candidate.uid_to_slot = map;
                    return Ok((candidate, report, None));
                }
                Err(e) => last = e,
            }
        }
        if main {
            // The engine may ask what the referee settled by itself (an order of triggered abilities,
            // a choice with one sensible answer): look among the few ways to finish for one that ends
            // settled and agrees.
            let k = positions.len() - 1;
            if effects::our_choice(&positions[k], you) {
                if let Some((live, tail)) = self.complete(&positions[k], before, message, you) {
                    report.extend((0..k).map(|i| (positions[i].clone(), steps[i])));
                    report.extend(tail);
                    return Ok((live, report, None));
                }
            }
        }
        if forced && sent.forced_run < FORCED_LIMIT {
            let k = positions.len() - 1;
            report.extend((0..k).map(|i| (positions[i].clone(), steps[i])));
            let live = Live { game: positions[k].clone(), uid_to_slot: before.uid_to_slot.clone() };
            return Ok((live, report, Some(last)));
        }
        Err(last)
    }

    /// A settled position reached from `g` through our own engine choices (at most 4 of them, 64
    /// positions tried) that agrees with the referee's state, and the moves to it.
    fn complete(&mut self, g: &Game, before: &Live, message: &Value, you: u8) -> Option<(Live, Vec<(Game, Move)>)> {
        let mut stack: Vec<(Game, Vec<(Game, Move)>)> = vec![(g.clone(), Vec::new())];
        let mut tried = 0usize;
        while let Some((cur, path)) = stack.pop() {
            if tried >= 64 {
                break;
            }
            tried += 1;
            if cur.is_settled() {
                if cur.to_move() == you && cur.active() == you {
                    let mut candidate = Live { game: cur.clone(), uid_to_slot: before.uid_to_slot.clone() };
                    if let Ok(map) = self.agree(&mut candidate, &message["state"], you) {
                        candidate.uid_to_slot = map;
                        return Some((candidate, path));
                    }
                }
                continue;
            }
            if path.len() >= 4 || !effects::our_choice(&cur, you) {
                continue;
            }
            let legal: Vec<Move> = cur.legal().as_slice().to_vec();
            for &mv in legal.iter().rev() {
                let mut next = cur.clone();
                next.apply(mv);
                let mut p = path.clone();
                p.push((cur.clone(), mv));
                stack.push((next, p));
            }
        }
        None
    }

    /// `live::agree`, after putting our real hand into the position when that is the only
    /// difference (cards the position drew at random, or the hand's order).
    fn agree(&mut self, candidate: &mut Live, state: &Value, you: u8) -> Result<HashMap<u32, u8>, String> {
        match live::agree(candidate, state, you) {
            Err(e) if e == live::HAND_DIFFERS || e == live::HAND_ORDER => {
                let real: Vec<String> = state["players"][you as usize]["hand"]
                    .as_array()
                    .into_iter()
                    .flatten()
                    .filter_map(|v| v.as_str().map(str::to_string))
                    .collect();
                live::sync_hand(&mut candidate.game, you, &real).map_err(|why| format!("{e} ({why})"))?;
                let map = live::agree(candidate, state, you)?;
                self.stats.hand_syncs += 1;
                Ok(map)
            }
            other => other,
        }
    }

    fn free_move(&mut self, message: &Value, actions: &[Value], info: &GameInfo, followed: Followed) -> Pick {
        let you = info.you;
        let state = &message["state"];
        let exerted = planner_hook::referee_exerted(message);
        let mut why = followed.reason.clone().unwrap_or_else(|| "no position".into());
        let mut chosen: Option<(Live, Paired, &'static str)> = None;
        if let (Some(live), true) = (followed.live, followed.verified) {
            let paired = pairing::pair(&live.game, &live.uid_to_slot, actions, &exerted);
            if paired.complete() {
                chosen = Some((live, paired, "followed"));
            } else {
                why = format!("its moves differ ({} engine moves not offered, {} of {} referee actions not reached)",
                              paired.engine_unoffered, paired.referee_keyed - paired.referee_reached, paired.referee_keyed);
            }
        }
        let rebuilt = self.session.load_position(message);
        if let (Some((live, _, _)), Ok((_, map))) = (&chosen, &rebuilt) {
            self.stats.slots_compared += 1;
            if map.iter().any(|(uid, slot)| live.uid_to_slot.get(uid).is_some_and(|s| s != slot)) {
                self.stats.slots_renumbered += 1;
            }
        }
        let (live, paired, position) = match chosen {
            Some(x) => x,
            None => {
                bump(&mut self.stats.positions, format!("rebuilt: {}", reason_class(&why)));
                let (game, uid_to_slot) = match rebuilt {
                    Ok(x) => x,
                    Err(reason) => return self.fallback(message, actions, Route::RebuildFailed, Some(reason), None),
                };
                let sizes = pairing::zone_size_diffs(&game, state);
                let duplicates = pairing::deck_top_duplicates(&game, state, &self.decks);
                if !sizes.is_empty() || !duplicates.is_empty() {
                    self.stats.size_diffs += u32::from(!sizes.is_empty());
                    self.stats.deck_top_duplicates += duplicates.len() as u32;
                    log(json!({"type": "planner_guest_rebuild", "guest": GUEST_LABEL, "game": info.game,
                               "decision": message.get("decision"), "differences": sizes, "duplicates": duplicates}));
                }
                let paired = pairing::pair(&game, &uid_to_slot, actions, &exerted);
                (Live { game, uid_to_slot }, paired, "rebuilt")
            }
        };
        if position == "followed" {
            bump(&mut self.stats.positions, "followed");
        }
        if live.game.to_move() != you {
            let reason = format!("seat {} to move in the position, the guest is {you}", live.game.to_move());
            return self.fallback(message, actions, Route::WrongSeat, Some(reason), Some(position));
        }
        let stats = &mut self.stats;
        stats.engine_moves += paired.engine_total as u64;
        stats.engine_keyless += paired.engine_keyless as u64;
        stats.engine_unoffered += paired.engine_unoffered as u64;
        stats.referee_keyed += paired.referee_keyed as u64;
        stats.referee_reached += paired.referee_reached as u64;
        stats.referee_unkeyed += paired.referee_unkeyed as u64;
        stats.collisions += paired.collisions.len() as u32;
        stats.ambiguous += paired.ambiguous as u32;
        if !paired.collisions.is_empty() {
            log(json!({"type": "planner_guest_collision", "guest": GUEST_LABEL, "game": info.game,
                       "decision": message.get("decision"), "keys": paired.collisions}));
        }
        if !paired.unpaired.is_empty() {
            log(json!({"type": "planner_guest_unpaired", "guest": GUEST_LABEL, "game": info.game,
                       "decision": message.get("decision"), "items": paired.unpaired}));
        }
        if paired.moves.is_empty() {
            let reason = format!("{} engine moves, {} referee actions with a key, none shared", paired.engine_total, paired.referee_keyed);
            return self.fallback(message, actions, Route::NoPairedMove, Some(reason), Some(position));
        }
        self.stats.chooser_options += paired.moves.len() as u64;
        let i = self.chooser.choose(&live.game, you, &paired.moves);
        let (i, route) = if i < paired.moves.len() { (i, Route::Chooser) } else { (0, Route::OutOfRange) };
        let mv = paired.moves[i];
        let mut engine_moves = vec![live.game.describe(mv)];
        let mut path = vec![mv];
        let variants = paired.groups[i].clone();
        let option = if variants.len() == 1 {
            variants[0]
        } else {
            let mut after = live.clone();
            after.game.apply(mv);
            let claims: Vec<Claims> = actions.iter().map(|a| effects::claims(a, state, you)).collect();
            let chooser = &mut self.chooser;
            match effects::payment(&after, &claims, variants.clone(), you, &mut |g, legal| chooser.choose(g, you, legal)) {
                Projection::Paired { option, path: steps, .. } => {
                    engine_moves.extend(steps.iter().map(|&m| format!("{m:?}")));
                    path.extend(steps);
                    bump(&mut self.stats.payments, "steered");
                    option
                }
                Projection::Fallback { reason, .. } => {
                    bump(&mut self.stats.payments, format!("first way to pay: {reason}"));
                    variants[0]
                }
            }
        };
        let pick = Pick {
            action: action_id(&actions[option]).unwrap_or(0),
            route,
            position: Some(position),
            engine_moves,
            offered: paired.moves.len(),
            reason: if route == Route::OutOfRange {
                Some(format!("chooser returned an index past {} moves", paired.moves.len()))
            } else {
                (position == "rebuilt").then_some(why)
            },
        };
        self.sent = Some(Sent {
            before: Some(live),
            actions: actions.to_vec(),
            state: state.clone(),
            main: Some(paired),
            chosen: option,
            path,
            forced_run: 0,
            why_none: None,
            steered: false,
        });
        pick
    }

    fn effect_choice(&mut self, message: &Value, actions: &[Value], info: &GameInfo, followed: Followed) -> Pick {
        let you = info.you;
        let state = &message["state"];
        if actions.len() == 1 {
            let why_none = followed.live.is_none().then(|| followed.reason.clone()).flatten();
            self.sent = Some(Sent {
                before: followed.live,
                actions: actions.to_vec(),
                state: state.clone(),
                main: None,
                chosen: 0,
                path: Vec::new(),
                forced_run: followed.forced_run,
                why_none,
                steered: false,
            });
            return Pick {
                action: action_id(&actions[0]).unwrap_or(0),
                route: Route::Forced,
                position: None,
                engine_moves: Vec::new(),
                offered: 1,
                reason: followed.reason,
            };
        }
        let kinds = kinds_of(actions);
        let choice = state["choice"].get("kind").and_then(|v| v.as_str()).unwrap_or("").to_string();
        let revealed = state["choice"].get("visible_cards").and_then(|v| v.as_array()).is_some_and(|v| !v.is_empty());
        let outcome = match (&followed.live, followed.verified) {
            (Some(live), true) => {
                let claims: Vec<Claims> = actions.iter().map(|a| effects::claims(a, state, you)).collect();
                let chooser = &mut self.chooser;
                effects::project(live, &claims, (0..actions.len()).collect(), you, revealed, STEP_LIMIT, &mut |g, legal| {
                    chooser.choose(g, you, legal)
                })
            }
            (Some(_), false) => Projection::Fallback {
                reason: "position disagrees",
                detail: followed.reason.clone().unwrap_or_default(),
            },
            (None, _) => Projection::Fallback {
                reason: no_position_class(followed.reason.as_deref().unwrap_or("")),
                detail: followed.reason.clone().unwrap_or_default(),
            },
        };
        let (pick, line) = match outcome {
            Projection::Paired { option, path, levels } => {
                bump(&mut self.stats.effects, "steered");
                self.stats.effect_kinds.entry(kinds.clone()).or_insert([0, 0])[0] += 1;
                let engine_moves: Vec<String> = path.iter().map(|m| format!("{m:?}")).collect();
                let line = json!({"route": "steered", "levels": levels, "engine_moves": engine_moves});
                self.sent = Some(Sent {
                    before: followed.live,
                    actions: actions.to_vec(),
                    state: state.clone(),
                    main: None,
                    chosen: option,
                    path,
                    forced_run: 0,
                    why_none: None,
                    steered: true,
                });
                let pick = Pick {
                    action: action_id(&actions[option]).unwrap_or(0),
                    route: Route::Steered,
                    position: Some("followed"),
                    engine_moves,
                    offered: actions.len(),
                    reason: None,
                };
                (pick, line)
            }
            Projection::Fallback { reason, detail } => {
                bump(&mut self.stats.effects, format!("fallback: {reason}"));
                self.stats.effect_kinds.entry(kinds.clone()).or_insert([0, 0])[1] += 1;
                let line = json!({"route": "fallback", "reason": reason, "detail": detail});
                let pick = self.fallback(message, actions, Route::EffectFallback, Some(format!("{reason}: {detail}")), None);
                let chosen = actions.iter().position(|a| action_id(a) == Some(pick.action)).unwrap_or(0);
                // Keep the position: following the fallback's reply may still work.
                let kept = followed.live.filter(|_| followed.verified);
                let why_none = kept.is_none().then(|| followed.reason.clone()).flatten();
                self.sent = Some(Sent {
                    before: kept,
                    actions: actions.to_vec(),
                    state: state.clone(),
                    main: None,
                    chosen,
                    path: Vec::new(),
                    forced_run: 0,
                    why_none,
                    steered: false,
                });
                (pick, line)
            }
        };
        let mut line = line;
        line["type"] = json!("planner_guest_effect");
        line["guest"] = json!(GUEST_LABEL);
        line["game"] = json!(info.game);
        line["decision"] = message.get("decision").cloned().unwrap_or(Value::Null);
        line["kinds"] = json!(kinds);
        line["choice"] = json!(choice);
        line["zone"] = state["choice"].get("zone").cloned().unwrap_or(Value::Null);
        line["zone_owner"] = state["choice"].get("zone_owner").cloned().unwrap_or(Value::Null);
        line["revealed"] = json!(revealed);
        line["options"] = json!(actions.len());
        line["labels"] = json!(actions.iter().take(6).map(|a| a.get("label").cloned().unwrap_or(Value::Null)).collect::<Vec<_>>());
        log(line);
        pick
    }

    fn fallback(&mut self, message: &Value, actions: &[Value], route: Route, reason: Option<String>, position: Option<&'static str>) -> Pick {
        let index = match catch_unwind(AssertUnwindSafe(|| self.chooser.choose_unrebuilt(message, actions))) {
            Ok(Some(i)) if i < actions.len() => i,
            _ => 0,
        };
        if route != Route::EffectFallback {
            self.sent = None;
        }
        Pick { action: action_id(&actions[index]).unwrap_or(0), route, position, engine_moves: Vec::new(), offered: actions.len(), reason }
    }

    fn finish_game(&mut self, message: &Value) {
        let s = &self.stats;
        let mut routes = serde_json::Map::new();
        for route in ROUTES {
            routes.insert(route.as_str().into(), json!(s.routes.get(route.as_str()).copied().unwrap_or(0)));
        }
        log(json!({
            "type": "planner_guest_game",
            "guest": GUEST_LABEL,
            "game": message.get("game").cloned().unwrap_or_else(|| json!(self.game.as_ref().map(|g| g.game.clone()))),
            "you": self.game.as_ref().map(|g| g.you),
            "chooser": self.chooser_name,
            "status": message.get("status"),
            "winner": message.get("winner"),
            "decisions": s.decisions,
            "mulligans": s.mulligans,
            "routes": routes,
            "positions": s.positions,
            "effects": s.effects,
            "effect_kinds": s.effect_kinds,
            "payments": s.payments,
            "after_steered": s.after_steered,
            "slots": {"compared": s.slots_compared, "renumbered": s.slots_renumbered},
            "hand_syncs": s.hand_syncs,
            "collisions": s.collisions,
            "ambiguous": s.ambiguous,
            "rebuild_size_diffs": s.size_diffs,
            "deck_top_duplicates": s.deck_top_duplicates,
            "pairing": {
                "engine_moves": s.engine_moves,
                "engine_keyless": s.engine_keyless,
                "engine_unoffered": s.engine_unoffered,
                "referee_keyed": s.referee_keyed,
                "referee_reached": s.referee_reached,
                "referee_unkeyed": s.referee_unkeyed,
                "chooser_options": s.chooser_options,
            },
            "self_check": {
                "enabled": self.self_check,
                "checked": self.session.checked_count().saturating_sub(s.checks_before),
                "mismatches": self.session.mismatch_count().saturating_sub(s.mismatches_before),
            },
            "chooser_report": self.chooser.report(),
            "ms": {"total": s.ms_total, "max": s.ms_max},
        }));
        self.game = None;
        self.sent = None;
    }
}

/// A short, stable name for why a free move's position was rebuilt (the counts' keys).
fn reason_class(why: &str) -> String {
    let w = why.trim_start_matches("disagrees: ");
    for (prefix, class) in [
        ("no position since", "no position since our previous reply"),
        ("no position", "no position"),
        ("the opponent moved", "the opponent moved"),
        ("our move is not", "our move is not one we can name"),
        ("the reported free move", "the reported free move has no single engine move"),
        ("its moves differ", "its moves differ"),
        ("our hand", "our hand differs"),
        ("the position is still resolving", "still resolving"),
        ("the position has no choice", "no choice for us"),
    ] {
        if w.starts_with(prefix) {
            return class.into();
        }
    }
    if w.starts_with("seat") && w.contains("board") {
        return "board differs".into();
    }
    if w.starts_with("seat") {
        return w.split(':').next().unwrap_or(w).split_whitespace().skip(2).collect::<Vec<_>>().join(" ") + " differs";
    }
    if w.contains("uid") {
        return "a permanent differs".into();
    }
    w.split(':').next().unwrap_or(w).to_string()
}

/// Why there was no position for a choice inside an effect.
fn no_position_class(why: &str) -> &'static str {
    if why.starts_with("the opponent moved") {
        "the opponent moved"
    } else if why.starts_with("disagrees") {
        "position disagrees"
    } else if why.starts_with("our move") || why.starts_with("the reported") {
        "our previous reply has no engine move"
    } else {
        "no position"
    }
}

// --- the program ------------------------------------------------------------------------------

struct Options {
    chooser: String,
    seed: u64,
    self_check: bool,
    log_decisions: bool,
    encoder: Option<PathBuf>,
    net: Option<PathBuf>,
    width: Option<usize>,
    depth: Option<usize>,
    samples: Option<usize>,
    vote: bool,
    keep_looked_at: bool,
    hide_all: bool,
}

fn count(flag: &str, value: Option<String>) -> Result<usize, String> {
    let value = value.ok_or(format!("{flag} needs a value"))?;
    match value.parse::<usize>() {
        Ok(n) if n > 0 => Ok(n),
        _ => Err(format!("{flag} {value:?} is not a positive whole number")),
    }
}

fn env_on(name: &str, on: &[&str]) -> bool {
    std::env::var(name).map(|v| on.contains(&v.as_str())).unwrap_or(false)
}

fn parse_options(args: impl Iterator<Item = String>) -> Result<Options, String> {
    let mut options = Options {
        chooser: "first".into(),
        seed: 0,
        self_check: env_on("LORCANA_SELF_CHECK", &["1", "true", "yes", "on"]),
        log_decisions: env_on("PLANNER_GUEST_LOG", &["decisions"]),
        encoder: None,
        net: None,
        width: None,
        depth: None,
        samples: None,
        vote: false,
        keep_looked_at: false,
        hide_all: false,
    };
    let mut args = args.peekable();
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--chooser" => options.chooser = args.next().ok_or("--chooser needs a value")?,
            "--encoder" => options.encoder = Some(args.next().ok_or("--encoder needs a file")?.into()),
            "--net" => options.net = Some(args.next().ok_or("--net needs a file")?.into()),
            "--width" => options.width = Some(count("--width", args.next())?),
            "--depth" => options.depth = Some(count("--depth", args.next())?),
            "--samples" => options.samples = Some(count("--samples", args.next())?),
            "--vote" => options.vote = true,
            "--keep-looked-at" => options.keep_looked_at = true,
            "--hide-all" => options.hide_all = true,
            "--seed" => {
                let value = args.next().ok_or("--seed needs a value")?;
                options.seed = value.parse().map_err(|_| format!("--seed {value:?} is not a whole number"))?;
            }
            "--self-check" => options.self_check = true,
            "--log-decisions" => options.log_decisions = true,
            "-h" | "--help" => return Err(String::new()),
            other => return Err(format!("unknown argument {other:?}")),
        }
    }
    Ok(options)
}

fn run(options: Options) {
    let chooser = match make_chooser(&options) {
        Ok(chooser) => chooser,
        Err(message) => {
            eprintln!("{message}\n{USAGE}");
            std::process::exit(2);
        }
    };
    let mut harness = Harness::new(chooser, options.self_check, options.log_decisions);
    log(json!({"type": "planner_guest_start", "guest": GUEST_LABEL, "chooser": harness.chooser_name,
               "self_check": options.self_check, "log_decisions": options.log_decisions}));
    let stdin = io::stdin();
    let stdout = io::stdout();
    for line in stdin.lock().lines() {
        let line = match line {
            Ok(line) => line,
            Err(err) => {
                eprintln!("stdin: {err}");
                break;
            }
        };
        if line.trim().is_empty() {
            continue;
        }
        let message: Value = match serde_json::from_str(&line) {
            Ok(value) => value,
            Err(err) => {
                eprintln!("bad json: {err}");
                continue;
            }
        };
        let reply = harness.handle(&message);
        let encoded = serde_json::to_string(&reply).unwrap_or_else(|_| "{\"type\":\"ok\"}".into());
        let mut out = stdout.lock();
        let _ = writeln!(out, "{encoded}");
        let _ = out.flush();
        if message.get("type").and_then(|v| v.as_str()) == Some("bye") {
            break;
        }
    }
    log(json!({"type": "planner_guest_exit", "guest": GUEST_LABEL, "games": harness.games}));
}

fn main() {
    let options = match parse_options(std::env::args().skip(1)) {
        Ok(options) => options,
        Err(message) => {
            if message.is_empty() {
                println!("{USAGE}");
                return;
            }
            eprintln!("{message}\n{USAGE}");
            std::process::exit(2);
        }
    };
    let worker = std::thread::Builder::new().name("planner-guest".into()).stack_size(STACK_BYTES).spawn(move || run(options));
    match worker {
        Ok(handle) => {
            if handle.join().is_err() {
                std::process::exit(101);
            }
        }
        Err(err) => {
            eprintln!("could not start the planner thread: {err}");
            std::process::exit(1);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn random_chooser_reseeds_per_game() {
        let info = |game: &str| GameInfo { game: game.into(), you: 0, first_player: 0, timeout_seconds: 30.0 };
        let mut a = RandomChooser::new(1);
        let mut b = RandomChooser::new(1);
        a.new_game(&info("g0001"));
        let first: Vec<usize> = (0..20).map(|_| a.rng.gen_index(1000)).collect();
        b.new_game(&info("g0002"));
        b.new_game(&info("g0001"));
        let again: Vec<usize> = (0..20).map(|_| b.rng.gen_index(1000)).collect();
        assert_eq!(first, again);
    }

    #[test]
    fn rebuild_reasons_group() {
        assert_eq!(reason_class("disagrees: seat 0 lore: 3 here, 4 at the referee"), "lore differs");
        assert_eq!(reason_class("disagrees: seat 1 board: a / b"), "board differs");
        assert_eq!(reason_class("the opponent moved"), "the opponent moved");
    }
}
