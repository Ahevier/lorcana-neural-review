//! Self-play records for training: every game tagged with the engine commit, planner settings, network and seeds.
//!
//! # Format `lorcana-rust-selfplay/1`
//!
//! JSON Lines: one finished game per line, and every line stands alone (it carries its own
//! build, settings and network identity), so files from different workers, runs or builds can
//! be concatenated. Write one file per worker process. planner/rust_selfplay_data.py turns
//! the files into the arrays planner/valuenet.py trains on.
//!
//! A game line holds:
//!
//! * `format`: `"lorcana-rust-selfplay/1"`.
//! * `engine`: the git commit of this repository the binary was built from, baked in at build
//!   time (crates/planner/build.rs), with `dirty` (true when tracked files differed from that
//!   commit, null when unknown), the rustc version, the build profile and the crate version.
//! * `pair`, `start`, `game`: planner/selfplay.py's pairing. The two games of a pair share
//!   their decks; `start` (0 or 1) tells them apart; `game` = `pair * 2 + start` is the id
//!   valuenet.py splits and excludes by (it splits by `game // 2`, the pair).
//! * `seed`, `setup`, `opening`, `starting_player`: how the game was dealt, and nothing else.
//!   `setup.kind` "begin" is `Game::begin(db, decks[0], decks[1], seed, opening)` (the seed
//!   chooses who starts); "dealt" is `Game::from_setup(db, setup.decks_top_first, setup.hands,
//!   setup.starting)` followed by seeding the engine's random stream with
//!   `Rng::new(setup.rng_seed)`: the self-play driver deals exactly the opening that
//!   planner/selfplay.py's Python game would (planner/rust_selfplay_data.py `tasks`), where
//!   both players keep (`opening` "keep").
//! * `seats`: per seat, the pilot's `name`, its own RNG `seed`, its planner `settings` and its
//!   `scorer` (network and encoder identity: [`net_identity`], [`file_identity`]), as JSON
//!   objects the driver supplies. `pilots` repeats the two names (planner/selfplay.py's key).
//! * `decks` (card full names) and `deck_ids` (this build's card indexes), in the order given
//!   to `Game::begin`; `deck_kinds` (driver labels, e.g. "pile", "core").
//! * `status` (`"completed"`: someone won; `"draw"`: the engine's draw; `"error"`: the game
//!   panicked, with `error` {message, phase, ply, move_index} and the moves before it; otherwise
//!   the reason the driver stopped it), `outcome` (`"win"`, `"draw"`, `"ongoing"`, `"error"`),
//!   `winner` (0, 1 or null),
//!   `turns` (every player's turn counted, the Python engine's numbering), `rounds` (the Rust
//!   engine's `turn()`), `plies` and `seconds`.
//! * `moves`: the index into `Game::legal()` of every move, in order. With `seed`, `setup` and
//!   `deck_ids` this rebuilds every position of the game exactly ([`replay`]).
//! * `decisions`: what the pilots reported, e.g. one per search: `ply` (the move it was made
//!   before), `seat`, `turn`, `kind` (e.g. "search", "win", "follow", "greedy"), `line` (the
//!   chosen line, `Move` in Rust debug form), `value` (its value; null when not finite) and
//!   `nodes` (nodes searched); with features (`x`) when the driver asks for them, otherwise
//!   recomputable from `moves`.
//! * `rows`: the training rows, as planner/selfplay.py `_rows` takes them: every position right
//!   after a player ends their turn, unless that ended the game, from that player's side
//!   (`ended` 1, `ply` = the end-turn move's index); and a random `row_rule.mid_turn_rate` share
//!   (default 0.15, the same) of the quiet main-phase positions (nothing pending) before any
//!   move other than ending the turn, from the active player's side (`ended` 0, `ply` = the
//!   index of the move about to be made). Each row has `seat`, `turn`, the features `x`, and
//!   `old` (planner/evaluation.py's 9 numbers) only if the driver computes them. The label is
//!   not stored: it is `winner == seat`, and games without a winner give no training rows.
//! * `row_rule`: the mid-turn rate and the random stream (splitmix64, seeded `seed * 2 +
//!   start`, drawn only at quiet positions before a move other than ending the turn, as
//!   planner/selfplay.py draws from `random.Random(seed * 2 + start)`).
//! * `features`: `dim`, `dtype`, where they come from and `schema_id`, the feature schema the
//!   vectors follow (crate::schema; null when they are not the encoder's, e.g. `Game::observe` in
//!   smoke tests). planner/rust_selfplay_data.py refuses records whose schema it cannot find and
//!   check (bin selfplay writes the full schema as `schema.json` beside its record files). A feature vector is
//!   `{"n": dim, "i": base64(u16-le indexes), "v": base64(f32-le values)}` (sparse: every
//!   entry whose bits are not +0.0) or `{"n": dim, "d": base64(f32-le values)}` (dense), the
//!   smaller of the two: the exact bits, -0.0 and NaN included.
//! * `extra`: anything else the driver wants kept (null when nothing).

use std::fs::{File, OpenOptions};
use std::io::{self, BufWriter, Write};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Instant;

use lorcana_engine::{CardDb, Game, Move, Opening, Outcome, Rng};
use serde_json::{json, Value};

use crate::net::{sha256_hex, Net};

pub const FORMAT: &str = "lorcana-rust-selfplay/1";

/// planner/selfplay.py MID_TURN_RATE.
pub const MID_TURN_RATE: f64 = 0.15;

/// The commit of this repository the binary was built from (crates/planner/build.rs).
pub const ENGINE_COMMIT: &str = env!("PLANNER_GIT_COMMIT");
/// "true" when tracked files differed from [`ENGINE_COMMIT`] at build time, "false", or "unknown".
pub const ENGINE_DIRTY: &str = env!("PLANNER_GIT_DIRTY");
pub const RUSTC: &str = env!("PLANNER_RUSTC");
pub const BUILD_PROFILE: &str = env!("PLANNER_PROFILE");

/// The build every record carries as `engine`.
pub fn engine_identity() -> Value {
    json!({
        "commit": ENGINE_COMMIT,
        "dirty": match ENGINE_DIRTY {
            "true" => Value::Bool(true),
            "false" => Value::Bool(false),
            _ => Value::Null,
        },
        "rustc": RUSTC,
        "profile": BUILD_PROFILE,
        "crate": concat!("lorcana-planner ", env!("CARGO_PKG_VERSION")),
    })
}

/// A network's identity for a seat's `scorer`: the sha256 of the `.bin` that was loaded, and
/// the trained model it came from (path and sha256 as the export recorded them).
pub fn net_identity(net: &Net) -> Value {
    json!({
        "bin_sha256": net.bin_sha256(),
        "source": net.source_path(),
        "source_sha256": net.source_sha256(),
        "sizes": net.sizes(),
        "schema_id": net.schema_id(),
    })
}

/// A learned board score's identity for a seat's `scorer`: the network ([`net_identity`]) and,
/// when given, the encoder's data file ([`file_identity`]).
pub fn scorer_identity(kind: &str, net: &Net, encoder_file: Option<&Path>) -> io::Result<Value> {
    let encoder = match encoder_file {
        Some(p) => file_identity(p)?,
        None => Value::Null,
    };
    Ok(json!({"kind": kind, "net": net_identity(net), "encoder": encoder, "schema_id": net.schema_id()}))
}

/// Any input file's identity (an encoder's data file, say): its path, size and sha256.
pub fn file_identity(path: impl AsRef<Path>) -> io::Result<Value> {
    let path = path.as_ref();
    let bytes = std::fs::read(path)?;
    Ok(json!({"path": path.display().to_string(), "bytes": bytes.len(), "sha256": sha256_hex(&bytes)}))
}

/// One seat's player.
#[derive(Clone, Debug)]
pub struct Seat {
    /// The pilot's name, as planner/selfplay.py names pilots in `pilots` ("v4", "prev", ...).
    pub name: String,
    /// The pilot's own RNG seed (its re-deals).
    pub seed: u64,
    /// Its planner settings (width, depth, win check...), whatever the driver records.
    pub settings: Value,
    /// Its board score's identity ([`net_identity`], [`file_identity`]); null if none.
    pub scorer: Value,
}

impl Seat {
    fn to_json(&self) -> Value {
        json!({"name": self.name, "seed": self.seed, "settings": self.settings, "scorer": self.scorer})
    }
}

/// Everything about a game that is fixed before it starts.
#[derive(Clone, Debug)]
pub struct GameMeta {
    pub pair: u64,
    /// 0 or 1: which game of the pair this is (planner/selfplay.py `start`).
    pub start: u8,
    /// The game's seed (`Game::begin`'s for [`Setup::Begin`]; planner/selfplay.py's game seed for
    /// [`Setup::Dealt`]). Also seeds the row stream (`seed * 2 + start`).
    pub seed: u64,
    pub setup: Setup,
    /// The decklists, as card indexes in this build's `CardDb` (the order `Game::begin` takes).
    pub decks: [Vec<u16>; 2],
    /// Driver labels for the decks ("pile", "core", ...); empty when there are none.
    pub deck_kinds: [String; 2],
    pub seats: [Seat; 2],
    /// Where the features come from (kept in `features.from`).
    pub features_from: String,
    /// The feature schema the stored vectors follow (crate::schema; `features.schema_id`), None
    /// when they are not the encoder's.
    pub features_schema: Option<String>,
    /// Anything else to keep with the game (null for nothing).
    pub extra: Value,
}

/// How a game is dealt.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Setup {
    /// `Game::begin(db, decks[0], decks[1], seed, opening)`: the seed shuffles and picks who starts.
    Begin { opening: Opening },
    /// `Game::from_setup_opening(db, decks_top_first, hands, starting, opening)`, then the engine's
    /// random stream seeded with `Rng::new(rng_seed)` (`from_setup` itself deals with seed 0). With
    /// `Opening::Keep` both players keep these hands (`Game::from_setup`); with `Opening::Mulligan`
    /// they are the opening hands and each player first decides what to put back (2.2.2).
    Dealt { decks_top_first: [Vec<u16>; 2], hands: [Vec<u16>; 2], starting: u8, rng_seed: u64, opening: Opening },
}

impl Setup {
    /// The game this setup deals.
    pub fn deal(&self, db: Arc<CardDb>, decks: &[Vec<u16>; 2], seed: u64) -> Game {
        match self {
            Setup::Begin { opening } => Game::begin(db, &decks[0], &decks[1], seed, *opening),
            Setup::Dealt { decks_top_first, hands, starting, rng_seed, opening } => {
                assert!(*starting < 2, "starting is 0 or 1");
                let mut g = Game::from_setup_opening(db, [&decks_top_first[0], &decks_top_first[1]], [&hands[0], &hands[1]], *starting, *opening);
                *g.rng_mut() = Rng::new(*rng_seed);
                g
            }
        }
    }

    pub fn opening_name(&self) -> &'static str {
        match self {
            Setup::Begin { opening: Opening::Mulligan } | Setup::Dealt { opening: Opening::Mulligan, .. } => "mulligan",
            _ => "keep",
        }
    }

    /// The `setup` object of a record.
    pub fn to_json(&self, db: &CardDb, seed: u64) -> Value {
        let names = |d: &Vec<u16>| -> Vec<String> { d.iter().map(|&c| db.cards[c as usize].full_name.clone()).collect() };
        match self {
            Setup::Begin { .. } => json!({"kind": "begin", "seed": seed, "opening": self.opening_name()}),
            Setup::Dealt { decks_top_first, hands, starting, rng_seed, .. } => json!({
                "kind": "dealt",
                "opening": self.opening_name(),
                "decks_top_first": [names(&decks_top_first[0]), names(&decks_top_first[1])],
                "deck_ids_top_first": [decks_top_first[0], decks_top_first[1]],
                "hands": [names(&hands[0]), names(&hands[1])],
                "hand_ids": [hands[0], hands[1]],
                "starting": starting,
                "rng_seed": rng_seed,
            }),
        }
    }
}

/// What a pilot reports about one decision.
#[derive(Clone, Debug)]
pub struct Decision {
    /// "search", "win" (the win check found a line), "follow", "greedy", ...
    pub kind: String,
    /// The chosen line, first move first.
    pub line: Vec<Move>,
    /// The line's value (the board score at its end, or ±WIN_VALUE).
    pub value: f64,
    /// Nodes searched for this decision.
    pub nodes: u64,
}

/// A finished game's record: one line of a record file.
#[derive(Clone, Debug)]
pub struct GameRecord(pub Value);

impl GameRecord {
    pub fn to_line(&self) -> String {
        serde_json::to_string(&self.0).expect("a record serializes")
    }
}

/// Features for one position, written into `out` (len = the recorder's `dim`), from `me`'s side.
pub type Features<'a> = dyn FnMut(&Game, u8, &mut [f32]) + 'a;

/// planner/evaluation.py `features`: the 9 old board numbers, when a driver computes them.
pub type OldFeatures = Box<dyn FnMut(&Game, u8) -> [f32; 9]>;

/// The Python engine's turn number (every player's turn counted, from 1) for a Rust game.
pub fn python_turn(g: &Game) -> u32 {
    let round = u32::from(g.turn()).max(1);
    2 * (round - 1) + 1 + u32::from(g.active() != g.starting_player())
}

fn splitmix64(state: &mut u64) -> u64 {
    *state = state.wrapping_add(0x9E37_79B9_7F4A_7C15);
    let mut z = *state;
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    z ^ (z >> 31)
}

/// Records one game as it is played. The recorder deals the game (so the record says exactly
/// how it was set up) and applies every move (so `moves` is exactly what was played):
///
/// ```ignore
/// let (mut rec, mut g) = GameRecorder::start(meta, db.clone(), encoder.dim());
/// while g.outcome() == Outcome::Ongoing && rec.plies() < limit {
///     let (index, decision) = pilot[g.to_move() as usize].choose(&g);   // the driver's search
///     if let Some(d) = decision { rec.decision(&g, g.to_move(), &d); }
///     rec.apply(&mut g, index, &mut |g, me, out| encoder.position(g, me, out));
/// }
/// writer.write(&rec.finish(&g, (g.outcome() == Outcome::Ongoing).then_some("ply_limit")))?;
/// ```
pub struct GameRecorder {
    meta: GameMeta,
    db: Arc<CardDb>,
    dim: usize,
    rate: f64,
    row_seed: u64,
    rng: u64,
    moves: Vec<u16>,
    rows: Vec<Value>,
    decisions: Vec<Value>,
    old: Option<OldFeatures>,
    buf: Vec<f32>,
    started: Instant,
    starting: u8,
    last_turn: u32,
}

impl GameRecorder {
    /// Deals the game as `meta.setup` says and starts its record; `dim` is the feature count
    /// (the encoder's `dim()`).
    pub fn start(meta: GameMeta, db: Arc<CardDb>, dim: usize) -> (GameRecorder, Game) {
        assert!(meta.start < 2, "start is 0 or 1");
        let g = meta.setup.deal(db.clone(), &meta.decks, meta.seed);
        let row_seed = meta.seed.wrapping_mul(2).wrapping_add(u64::from(meta.start));
        let rec = GameRecorder {
            meta,
            db,
            dim,
            rate: MID_TURN_RATE,
            row_seed,
            rng: row_seed,
            moves: Vec::new(),
            rows: Vec::new(),
            decisions: Vec::new(),
            old: None,
            buf: vec![0.0; dim],
            started: Instant::now(),
            starting: g.starting_player(),
            last_turn: python_turn(&g),
        };
        (rec, g)
    }

    /// Share of quiet mid-turn positions kept as rows (default [`MID_TURN_RATE`]).
    pub fn with_mid_turn_rate(mut self, rate: f64) -> Self {
        assert!((0.0..=1.0).contains(&rate));
        self.rate = rate;
        self
    }

    /// Also store planner/evaluation.py's 9 old numbers with every row (valuenet.py's baseline).
    pub fn with_old_features(mut self, f: OldFeatures) -> Self {
        self.old = Some(f);
        self
    }

    /// Moves applied so far: the ply the next move will have.
    pub fn plies(&self) -> usize {
        self.moves.len()
    }

    fn unit(&mut self) -> f64 {
        (splitmix64(&mut self.rng) >> 11) as f64 * (1.0 / (1u64 << 53) as f64)
    }

    fn row(&mut self, g: &Game, seat: u8, ply: usize, ended: bool, features: &mut Features) {
        self.buf.fill(0.0);
        features(g, seat, &mut self.buf);
        let mut row = json!({"ply": ply, "seat": seat, "ended": u8::from(ended), "turn": python_turn(g),
                             "x": encode_features(&self.buf)});
        if let Some(old) = self.old.as_mut() {
            row["old"] = Value::String(base64(&f32_bytes(&old(g, seat))));
        }
        self.rows.push(row);
    }

    /// Applies the move at `index` in `g.legal()` to `g` and records it, with the training rows
    /// it gives. Returns the move.
    pub fn apply(&mut self, g: &mut Game, index: usize, features: &mut Features) -> Move {
        let legal = g.legal();
        let mv = *legal
            .as_slice()
            .get(index)
            .unwrap_or_else(|| panic!("ply {}: move {index} of {} legal moves", self.moves.len(), legal.len));
        let ply = self.moves.len();
        let me = g.active();
        self.last_turn = python_turn(g);
        let quiet = g.outcome() == Outcome::Ongoing && g.is_settled();
        // planner/selfplay.py: `quiet and a['kind'] != 'end' and rng.random() < MID_TURN_RATE`,
        // so the stream is drawn from only at quiet positions before a move other than ending.
        if quiet && mv != Move::EndTurn && self.unit() < self.rate {
            self.row(g, me, ply, false, features);
        }
        g.apply(mv);
        self.moves.push(u16::try_from(index).expect("move index fits u16"));
        if mv == Move::EndTurn && g.outcome() == Outcome::Ongoing {
            self.row(g, me, ply, true, features);
        }
        mv
    }

    /// [`GameRecorder::apply`] by move rather than index; panics if `mv` is not legal in `g`.
    pub fn apply_move(&mut self, g: &mut Game, mv: Move, features: &mut Features) {
        let index = g.legal().as_slice().iter().position(|m| *m == mv).unwrap_or_else(|| panic!("{mv:?} is not legal"));
        self.apply(g, index, features);
    }

    fn decision_json(&self, g: &Game, seat: u8, d: &Decision) -> Value {
        json!({
            "ply": self.moves.len(), "seat": seat, "turn": python_turn(g), "kind": d.kind,
            "line": d.line.iter().map(|m| format!("{m:?}")).collect::<Vec<_>>(),
            "value": d.value, "nodes": d.nodes,
        })
    }

    /// Records a decision made in `g` (before its move is applied).
    pub fn decision(&mut self, g: &Game, seat: u8, d: &Decision) {
        let v = self.decision_json(g, seat, d);
        self.decisions.push(v);
    }

    /// [`GameRecorder::decision`], keeping the decision position's features from `seat`'s side.
    pub fn decision_with_features(&mut self, g: &Game, seat: u8, d: &Decision, features: &mut Features) {
        let mut v = self.decision_json(g, seat, d);
        self.buf.fill(0.0);
        features(g, seat, &mut self.buf);
        v["x"] = encode_features(&self.buf);
        self.decisions.push(v);
    }

    /// The fields every record has, whatever happened.
    fn base_json(&self) -> Value {
        let m = &self.meta;
        let names = |d: &Vec<u16>| -> Vec<String> { d.iter().map(|&c| self.db.cards[c as usize].full_name.clone()).collect() };
        json!({
            "format": FORMAT,
            "engine": engine_identity(),
            "pair": m.pair,
            "start": m.start,
            "game": m.pair.wrapping_mul(2).wrapping_add(u64::from(m.start)),
            "seed": m.seed,
            "setup": m.setup.to_json(&self.db, m.seed),
            "opening": m.setup.opening_name(),
            "starting_player": self.starting,
            "seats": [m.seats[0].to_json(), m.seats[1].to_json()],
            "pilots": [m.seats[0].name, m.seats[1].name],
            "decks": [names(&m.decks[0]), names(&m.decks[1])],
            "deck_ids": [m.decks[0], m.decks[1]],
            "deck_kinds": [m.deck_kinds[0], m.deck_kinds[1]],
            "plies": self.moves.len(),
            "seconds": self.started.elapsed().as_secs_f64(),
            "row_rule": {"mid_turn_rate": self.rate, "rng": "splitmix64", "seed": self.row_seed,
                         "rule": "planner/selfplay.py _rows"},
            "features": {"dim": self.dim, "dtype": "f32-le", "from": m.features_from, "schema_id": m.features_schema},
            "moves": self.moves,
            "decisions": self.decisions,
            "rows": self.rows,
            "extra": m.extra,
        })
    }

    /// The finished record. `stopped` names why the driver stopped a game that is still going
    /// (e.g. "ply_limit"); a won game is "completed" and a drawn one "draw" whatever it says.
    pub fn finish(self, g: &Game, stopped: Option<&str>) -> GameRecord {
        let (outcome, winner, status) = match g.outcome() {
            Outcome::Win(w) => ("win", json!(w), "completed".to_string()),
            Outcome::Draw => ("draw", Value::Null, "draw".to_string()),
            Outcome::Ongoing => ("ongoing", Value::Null, stopped.unwrap_or("unfinished").to_string()),
        };
        let mut v = self.base_json();
        v["status"] = json!(status);
        v["outcome"] = json!(outcome);
        v["winner"] = winner;
        v["turns"] = g.summary()["turn"].clone();
        v["rounds"] = json!(g.turn());
        GameRecord(v)
    }

    /// The record of a game that panicked, made without touching the game (its engine state may
    /// be inconsistent): the moves played before it, no training rows (`status` "error"), and
    /// `error` {message, phase (e.g. "choose", "apply"), ply, move_index}. `turns` is the turn
    /// of the last move made.
    pub fn fail(mut self, message: &str, phase: &str, move_index: Option<usize>) -> GameRecord {
        self.rows.clear();
        let ply = self.moves.len();
        let mut v = self.base_json();
        v["status"] = json!("error");
        v["outcome"] = json!("error");
        v["winner"] = Value::Null;
        v["turns"] = json!(self.last_turn);
        v["rounds"] = Value::Null;
        v["error"] = json!({"message": message, "phase": phase, "ply": ply, "move_index": move_index});
        GameRecord(v)
    }
}

/// Appends records to a file, one line per game, flushed after every game (a crash loses at
/// most the line being written; planner/rust_selfplay_data.py skips a cut-off last line).
pub struct RecordWriter {
    out: BufWriter<File>,
    path: PathBuf,
    games: u64,
}

impl RecordWriter {
    /// Creates (or empties) `path`.
    pub fn create(path: impl AsRef<Path>) -> io::Result<RecordWriter> {
        let path = path.as_ref().to_path_buf();
        Ok(RecordWriter { out: BufWriter::new(File::create(&path)?), path, games: 0 })
    }

    /// Appends to `path`, creating it if needed.
    pub fn append(path: impl AsRef<Path>) -> io::Result<RecordWriter> {
        let path = path.as_ref().to_path_buf();
        let f = OpenOptions::new().create(true).append(true).open(&path)?;
        Ok(RecordWriter { out: BufWriter::new(f), path, games: 0 })
    }

    pub fn write(&mut self, rec: &GameRecord) -> io::Result<()> {
        self.write_line(&rec.to_line())
    }

    /// Writes one record already serialized by [`GameRecord::to_line`] (no newline in it).
    pub fn write_line(&mut self, line: &str) -> io::Result<()> {
        debug_assert!(!line.contains('\n'));
        let mut buf = String::with_capacity(line.len() + 1);
        buf.push_str(line);
        buf.push('\n');
        self.out.write_all(buf.as_bytes())?;
        self.out.flush()?;
        self.games += 1;
        Ok(())
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    pub fn games(&self) -> u64 {
        self.games
    }
}

// ------------------------------------------------------------------ features as text
const B64: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

/// Standard base64 with padding (what Python's base64.b64decode reads).
pub fn base64(bytes: &[u8]) -> String {
    let mut out = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for c in bytes.chunks(3) {
        let n = (u32::from(c[0]) << 16) | (u32::from(*c.get(1).unwrap_or(&0)) << 8) | u32::from(*c.get(2).unwrap_or(&0));
        out.push(B64[(n >> 18) as usize & 63] as char);
        out.push(B64[(n >> 12) as usize & 63] as char);
        out.push(if c.len() > 1 { B64[(n >> 6) as usize & 63] as char } else { '=' });
        out.push(if c.len() > 2 { B64[n as usize & 63] as char } else { '=' });
    }
    out
}

/// Decodes [`base64`]'s output (and any padded standard base64).
pub fn unbase64(text: &str) -> Result<Vec<u8>, String> {
    let s = text.as_bytes();
    if s.len() % 4 != 0 {
        return Err(format!("base64 length {} is not a multiple of 4", s.len()));
    }
    let val = |b: u8| -> Result<u32, String> {
        match b {
            b'A'..=b'Z' => Ok(u32::from(b - b'A')),
            b'a'..=b'z' => Ok(u32::from(b - b'a') + 26),
            b'0'..=b'9' => Ok(u32::from(b - b'0') + 52),
            b'+' => Ok(62),
            b'/' => Ok(63),
            _ => Err(format!("bad base64 byte {b:?}")),
        }
    };
    let mut out = Vec::with_capacity(s.len() / 4 * 3);
    for (k, q) in s.chunks(4).enumerate() {
        let pad = q.iter().rev().take_while(|&&b| b == b'=').count();
        if pad > 2 || (pad > 0 && k + 1 != s.len() / 4) {
            return Err("misplaced base64 padding".into());
        }
        let mut n = 0u32;
        for &b in &q[..4 - pad] {
            n = (n << 6) | val(b)?;
        }
        n <<= 6 * pad as u32;
        out.push((n >> 16) as u8);
        if pad < 2 {
            out.push((n >> 8) as u8);
        }
        if pad < 1 {
            out.push(n as u8);
        }
    }
    Ok(out)
}

fn f32_bytes(x: &[f32]) -> Vec<u8> {
    x.iter().flat_map(|v| v.to_le_bytes()).collect()
}

/// A feature vector as record text: sparse (every entry whose bits are not +0.0) or dense,
/// whichever is smaller; the exact bits either way.
pub fn encode_features(x: &[f32]) -> Value {
    let nz: Vec<usize> = (0..x.len()).filter(|&i| x[i].to_bits() != 0).collect();
    if x.len() <= usize::from(u16::MAX) && nz.len() * 6 < x.len() * 4 {
        let idx: Vec<u8> = nz.iter().flat_map(|&i| (i as u16).to_le_bytes()).collect();
        let val: Vec<u8> = nz.iter().flat_map(|&i| x[i].to_le_bytes()).collect();
        json!({"n": x.len(), "i": base64(&idx), "v": base64(&val)})
    } else {
        json!({"n": x.len(), "d": base64(&f32_bytes(x))})
    }
}

/// Inverse of [`encode_features`].
pub fn decode_features(v: &Value) -> Result<Vec<f32>, String> {
    let n = v["n"].as_u64().ok_or("features without n")? as usize;
    let floats = |s: &str| -> Result<Vec<f32>, String> {
        let b = unbase64(s)?;
        if b.len() % 4 != 0 {
            return Err("f32 bytes not a multiple of 4".into());
        }
        Ok(b.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect())
    };
    let x = if let Some(d) = v["d"].as_str() {
        floats(d)?
    } else {
        let idx = unbase64(v["i"].as_str().ok_or("sparse features without i")?)?;
        let val = floats(v["v"].as_str().ok_or("sparse features without v")?)?;
        if idx.len() != 2 * val.len() {
            return Err("sparse features: index and value counts differ".into());
        }
        let mut x = vec![0.0f32; n];
        for (c, &value) in idx.chunks_exact(2).zip(&val) {
            let i = usize::from(u16::from_le_bytes([c[0], c[1]]));
            *x.get_mut(i).ok_or("sparse index out of range")? = value;
        }
        x
    };
    if x.len() != n {
        return Err(format!("{} features, header says {n}", x.len()));
    }
    Ok(x)
}

// ------------------------------------------------------------------ reading back
/// A training row read back from a record.
#[derive(Clone, Debug)]
pub struct RowRecord {
    pub ply: usize,
    pub seat: u8,
    pub ended: bool,
    pub x: Vec<f32>,
}

/// The parts of a game line needed to rebuild the game and check its rows.
#[derive(Clone, Debug)]
pub struct ParsedGame {
    pub seed: u64,
    pub setup: Setup,
    pub decks: [Vec<u16>; 2],
    pub deck_names: [Vec<String>; 2],
    pub moves: Vec<u16>,
    pub winner: Option<u8>,
    pub status: String,
    pub turns: u64,
    pub rows: Vec<RowRecord>,
    /// `features.schema_id`, if the record names one.
    pub schema_id: Option<String>,
    pub json: Value,
}

/// Reads one record line.
pub fn parse_line(line: &str) -> Result<ParsedGame, String> {
    let v: Value = serde_json::from_str(line).map_err(|e| e.to_string())?;
    if v["format"].as_str() != Some(FORMAT) {
        return Err(format!("format {:?}, expected {FORMAT:?}", v["format"]));
    }
    let u64s = |x: &Value, what: &str| -> Result<Vec<u64>, String> {
        x.as_array().ok_or(format!("{what} is not a list"))?.iter().map(|e| e.as_u64().ok_or(format!("{what}: not an integer"))).collect()
    };
    let ids = |k: usize| -> Result<Vec<u16>, String> {
        u64s(&v["deck_ids"][k], "deck_ids")?.into_iter().map(|c| u16::try_from(c).map_err(|e| e.to_string())).collect()
    };
    let names = |k: usize| -> Vec<String> {
        v["decks"][k].as_array().map(|a| a.iter().map(|s| s.as_str().unwrap_or("").to_string()).collect()).unwrap_or_default()
    };
    let opening = match v["opening"].as_str() {
        Some("keep") => Opening::Keep,
        Some("mulligan") => Opening::Mulligan,
        other => return Err(format!("opening {other:?}")),
    };
    let pair_ids = |x: &Value, what: &str| -> Result<[Vec<u16>; 2], String> {
        let one = |k: usize| -> Result<Vec<u16>, String> {
            u64s(&x[k], what)?.into_iter().map(|c| u16::try_from(c).map_err(|e| e.to_string())).collect()
        };
        Ok([one(0)?, one(1)?])
    };
    let s = &v["setup"];
    let setup = match s["kind"].as_str() {
        None | Some("begin") => Setup::Begin { opening },
        Some("dealt") => Setup::Dealt {
            decks_top_first: pair_ids(&s["deck_ids_top_first"], "setup.deck_ids_top_first")?,
            hands: pair_ids(&s["hand_ids"], "setup.hand_ids")?,
            starting: s["starting"].as_u64().ok_or("setup without starting")? as u8,
            rng_seed: s["rng_seed"].as_u64().ok_or("setup without rng_seed")?,
            opening,
        },
        Some(other) => return Err(format!("setup kind {other:?}")),
    };
    let mut rows = Vec::new();
    for r in v["rows"].as_array().ok_or("rows is not a list")? {
        rows.push(RowRecord {
            ply: r["ply"].as_u64().ok_or("row without ply")? as usize,
            seat: r["seat"].as_u64().ok_or("row without seat")? as u8,
            ended: r["ended"].as_u64().ok_or("row without ended")? == 1,
            x: decode_features(&r["x"])?,
        });
    }
    Ok(ParsedGame {
        seed: v["seed"].as_u64().ok_or("no seed")?,
        setup,
        decks: [ids(0)?, ids(1)?],
        deck_names: [names(0), names(1)],
        moves: u64s(&v["moves"], "moves")?.into_iter().map(|m| m as u16).collect(),
        winner: v["winner"].as_u64().map(|w| w as u8),
        status: v["status"].as_str().unwrap_or("").to_string(),
        turns: v["turns"].as_u64().unwrap_or(0),
        rows,
        schema_id: v["features"]["schema_id"].as_str().map(String::from),
        json: v,
    })
}

/// Rebuilds a recorded game move by move: `visit(ply, before, move, after)` sees every move.
/// Fails if the card database is not the one the record was made with, or a recorded move
/// index is not legal. Returns the final position.
pub fn replay(db: Arc<CardDb>, game: &ParsedGame, mut visit: impl FnMut(usize, &Game, Move, &Game)) -> Result<Game, String> {
    for k in 0..2 {
        for (i, (&c, name)) in game.decks[k].iter().zip(&game.deck_names[k]).enumerate() {
            let have = db.cards.get(c as usize).map(|d| d.full_name.as_str()).unwrap_or("");
            if have != name {
                return Err(format!("deck {k} card {i}: the record has {name:?} at index {c}, this build has {have:?}"));
            }
        }
    }
    let mut g = game.setup.deal(db, &game.decks, game.seed);
    for (ply, &i) in game.moves.iter().enumerate() {
        let legal = g.legal();
        let mv = *legal.as_slice().get(i as usize).ok_or_else(|| format!("ply {ply}: move {i} of {} legal moves", legal.len))?;
        let before = g.clone();
        g.apply(mv);
        visit(ply, &before, mv, &g);
    }
    Ok(g)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn base64_matches_known_answers() {
        for (raw, text) in [("", ""), ("f", "Zg=="), ("fo", "Zm8="), ("foo", "Zm9v"), ("foob", "Zm9vYg=="), ("fooba", "Zm9vYmE="), ("foobar", "Zm9vYmFy")] {
            assert_eq!(base64(raw.as_bytes()), text);
            assert_eq!(unbase64(text).unwrap(), raw.as_bytes());
        }
        let all: Vec<u8> = (0..=255).collect();
        assert_eq!(unbase64(&base64(&all)).unwrap(), all);
        assert!(unbase64("Zg=").is_err());
        assert!(unbase64("Zg==Zg==").is_err());
    }

    #[test]
    fn features_round_trip_bit_for_bit() {
        let mut sparse = vec![0.0f32; 732];
        sparse[0] = 0.25;
        sparse[3] = -0.0;
        sparse[700] = f32::from_bits(0x7fc0_1234); // a NaN with a payload
        sparse[731] = 1e-40; // subnormal
        let dense: Vec<f32> = (0..50).map(|i| (i as f32 * 0.37).sin()).collect();
        for x in [sparse, dense, vec![], vec![0.0; 9]] {
            let v = encode_features(&x);
            let back = decode_features(&v).unwrap();
            assert_eq!(x.iter().map(|f| f.to_bits()).collect::<Vec<_>>(), back.iter().map(|f| f.to_bits()).collect::<Vec<_>>());
        }
        assert!(encode_features(&vec![0.0f32; 732])["i"].is_string());
        assert!(encode_features(&vec![1.0f32; 10])["d"].is_string());
    }

    #[test]
    fn engine_identity_is_baked_in() {
        let e = engine_identity();
        let commit = e["commit"].as_str().unwrap();
        assert!(commit == "unknown" || (commit.len() == 40 && commit.chars().all(|c| c.is_ascii_hexdigit())), "{commit}");
        assert!(e["dirty"].is_boolean() || e["dirty"].is_null());
    }

    #[test]
    fn splitmix_stream_is_fixed() {
        // Reference values of splitmix64 seeded with 0 (Vigna's published generator).
        let mut s = 0u64;
        assert_eq!(splitmix64(&mut s), 0xe220a8397b1dcdaf);
        assert_eq!(splitmix64(&mut s), 0x6e789e6aa1b965f4);
        assert_eq!(splitmix64(&mut s), 0x06c45d188009454f);
    }
}
