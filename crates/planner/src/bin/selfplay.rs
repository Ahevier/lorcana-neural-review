//! Rust self-play for the learned board score: `search::Pilot` against `search::Pilot`, on the
//! games planner/selfplay.py would play for v4's training data, recorded in
//! lorcana-rust-selfplay/1 (crate::record) for planner/rust_selfplay_data.py and valuenet.py.
//!
//! ```text
//! python3 -B -m planner.rust_selfplay_data tasks --pairs N [--offset K] --out TASKS.jsonl
//! selfplay --tasks TASKS.jsonl --out DIR [--workers N] [--games N]
//!          [--scorer standin|v4] [--encoder FILE] [--net FILE] [--features encoder|observe]
//!          [--width W] [--depth D] [--lethal-width W] [--lethal-depth D] [--quiet-budget B]
//!          [--no-lethal] [--no-dedupe] [--no-quiesce]
//!          [--samples K] [--aggregate mean|vote] [--keep-looked-at] [--hide-all]
//!          [--mid-turn-rate R] [--max-plies M] [--name NAME] [--no-verify] [--test-panic GAME@PLY]
//!          [--card-usage FILE [--no-records]]
//! python3 -B -m planner.rust_selfplay_data convert --records DIR --out planner/runs/<name>
//! ```
//!
//! `--test-panic GAME@PLY` is a test hook: it panics in that game before that ply, to exercise
//! the error record and the worker replacement.
//!
//! # Card usage
//!
//! `--card-usage FILE` also writes, for every game, one line of `lorcana-card-usage/1` to FILE
//! (crate::usage): the game's id, pair, start, seed, how it ended, the sha256 of its move indexes,
//! and per seat the cards in its deck, the cards it played from hand, the cards it played from
//! another zone, and the cards that were ever in play on its board (card indexes; `DIR/card-ids.json`
//! maps them to exact full names). `--no-records` (only with `--card-usage`) keeps the run light:
//! no game records, no training rows or features, no decision bookkeeping; the games are the
//! same (the pilots' choices don't depend on what is recorded). Unless `--no-verify`, every game
//! is replayed from its moves and the lists the moves alone show (`usage::replayed`) must lie
//! inside the tracker's (`usage::compare`); the line says what the tracker found beyond them.
//!
//! # The games
//!
//! The task file (planner/rust_selfplay_data.py `tasks`) holds, per game, what planner/selfplay.py
//! uses: its `tasks()` decks (half random piles, half random cores, from
//! `random.Random(SEED_BASE + 7,000,000 + pair)`), the game seed `SEED_BASE + pair`, two games per
//! pair with the starting player swapped (`start` 0 and 1; game id `pair * 2 + start`), and the
//! exact opening the Python engine deals (`Engine.new_game(decks, seed, start)`: both players
//! keep, as selfplay.py never mulligans). This driver deals that opening (`Game::from_setup`),
//! checks before any game starts that every deal's `Game::summary` equals the Python opening the
//! task records (planner/lockstep.py `summary`), and seeds the engine's random stream with the
//! game seed, as the Python state's `random_seed` is the
//! game seed for both games of a pair. Each seat's pilot is seeded `seed * 10 + seat`, as
//! planner/match.py seeds selfplay's pilots; the training rows are sampled from a stream seeded
//! `seed * 2 + start`. Everything about a game depends on its task and the settings, never on which
//! worker plays it or when. Python's runner limits (3,000 actions, 240 turns, wall-clock budgets)
//! become `--max-plies` (default 3,000) and the engine's own draw at round 101; there is no
//! wall-clock limit, so results do not depend on the machine's speed.
//!
//! # Pilots and scores
//!
//! Both seats play `search::Pilot` with the same settings (`PlannerConfig`, v4's by default:
//! width 8, depth 12, win check, duplicate removal, settled scores, one re-deal per search).
//! Every `PlannerConfig` field is a flag, the search agent's newer options included: `--samples K`
//! re-deals per search, `--aggregate mean|vote` across them, `--keep-looked-at`, `--hide-all`. `--scorer standin` is
//! `search::LoreBoardScorer` (lore, board and ink: a stand-in, NOT v4). `--scorer v4` is
//! `scorer::V4` (`--encoder` file + `--net`, default crates/planner/data/v4-net); it needs the real
//! encoder, and says so if crate::encode is still the placeholder. The training rows' features
//! are `--features encoder` (the encoder's, what valuenet.py trains on; the default) or `observe`
//! (`Game::observe`, the engine's numeric view: for smoke tests only).
//!
//! A decision is recorded for every search (kind "search", or "win" when the win check found the
//! line) and every greedy choice ("greedy", "greedy-after-search" when a fresh plan did not fit):
//! the line (the chosen move and the rest of the plan), the nodes searched, and the line's value
//! when the search makes it known (`search::Pilot` does not return it: it is +WIN_VALUE for a win
//! check line, and the board score of the search's recorded turn end otherwise; null when the
//! best line ends the game, no line finished the turn, or `--samples` is above 1, where the move
//! comes from aggregating several re-deals' values).
//!
//! # Workers
//!
//! `--workers N` threads (default: cores minus 2), one game at a time each, taking the next task
//! from a shared counter; each writes its own `DIR/worker-NN.jsonl`. A game that panics is
//! recorded as an error (status "error", the panic message, the moves before it) and its thread
//! is not used again: the engine's thread-local recursion guards may be unbalanced after a
//! panic, so a fresh thread takes the worker's place (and its file). With `--no-verify` unset,
//! every game is also replayed from its record (setup, seed and move indexes) and must end the
//! same way, with every row's features recomputed bit for bit.
//!
//! `DIR/run.json` holds the settings, written first; `DIR/summary.json` the totals at the end:
//! games, wins by seat and by starting player, draws, errors, games/hour, decisions/s, nodes/s.
//!
//! # Feature schema
//!
//! With encoder features, `DIR/schema.json` holds the feature schema the rows follow (the encoder
//! file's, crate::schema), written before any game, and every record names its id in
//! `features.schema_id`; planner/rust_selfplay_data.py requires both. `--scorer v4` loads through
//! V4::load, which refuses an encoder and a network of different schemas. `--identity` prints the
//! build (engine commit, dirty flag, rustc, profile) as JSON and exits.

use std::cell::{Cell, RefCell};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::mpsc;
use std::sync::Arc;
use std::time::Instant;

use lorcana_engine::{db, CardDb, Game, Move, Outcome};
use lorcana_planner::encode::Encoder;
use lorcana_planner::net::sha256_file;
use lorcana_planner::record::{self, Decision, Features, GameMeta, GameRecorder, RecordWriter, Seat, Setup};
use lorcana_planner::record::ParsedGame;
use lorcana_planner::scorer::V4;
use lorcana_planner::search::{Aggregate, LoreBoardScorer, Pilot, PlannerConfig, RecordKind};
use lorcana_planner::tasks::{read_tasks, Task};
use lorcana_planner::usage::{self, Comparison, Notes, Tracker};
use lorcana_planner::{Scorer, WIN_VALUE};
use serde_json::{json, Value};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum ScorerKind {
    Standin,
    V4,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum FeatureKind {
    Encoder,
    Observe,
}

#[derive(Clone, Debug)]
struct Opts {
    tasks: PathBuf,
    out: PathBuf,
    workers: usize,
    games: Option<usize>,
    scorer: ScorerKind,
    encoder: Option<PathBuf>,
    net: PathBuf,
    features: FeatureKind,
    cfg: PlannerConfig,
    mid_turn_rate: f64,
    max_plies: usize,
    name: String,
    verify: bool,
    /// Test hook: panic in game `.0` before ply `.1` (exercises the error path).
    test_panic: Option<(u64, u64)>,
    /// `--card-usage FILE`: one usage line per game there (crate::usage).
    card_usage: Option<PathBuf>,
    /// Game records with training rows in DIR/worker-NN.jsonl (off with `--no-records`).
    records: bool,
}

const USAGE: &str = "selfplay --tasks TASKS.jsonl --out DIR [--workers N] [--games N] [--scorer standin|v4] \
[--encoder FILE] [--net FILE] [--features encoder|observe] [--width W] [--depth D] [--lethal-width W] \
[--lethal-depth D] [--quiet-budget B] [--no-lethal] [--no-dedupe] [--no-quiesce] [--samples K] \
[--aggregate mean|vote] [--keep-looked-at] [--hide-all] [--mid-turn-rate R] \
[--max-plies M] [--name NAME] [--no-verify] [--test-panic GAME@PLY] [--card-usage FILE [--no-records]] | --identity";

fn fail(msg: &str) -> ! {
    eprintln!("selfplay: {msg}");
    std::process::exit(2)
}

fn parse_args() -> Opts {
    let cores = std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4);
    let mut o = Opts {
        tasks: PathBuf::new(),
        out: PathBuf::new(),
        workers: cores.saturating_sub(2).max(1),
        games: None,
        scorer: ScorerKind::Standin,
        encoder: None,
        net: Path::new(env!("CARGO_MANIFEST_DIR")).join("data/v4-net"),
        features: FeatureKind::Encoder,
        cfg: PlannerConfig::default(),
        mid_turn_rate: record::MID_TURN_RATE,
        max_plies: 3000,
        name: String::new(),
        verify: true,
        test_panic: None,
        card_usage: None,
        records: true,
    };
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        let mut val = |name: &str| args.next().unwrap_or_else(|| fail(&format!("{name} needs a value\n{USAGE}")));
        fn num<T: std::str::FromStr>(name: &str, v: String) -> T {
            v.parse().unwrap_or_else(|_| fail(&format!("{name}: not a number: {v}")))
        }
        match a.as_str() {
            "--tasks" => o.tasks = PathBuf::from(val("--tasks")),
            "--out" => o.out = PathBuf::from(val("--out")),
            "--workers" => o.workers = num("--workers", val("--workers")),
            "--games" => o.games = Some(num("--games", val("--games"))),
            "--scorer" => {
                o.scorer = match val("--scorer").as_str() {
                    "standin" => ScorerKind::Standin,
                    "v4" => ScorerKind::V4,
                    v => fail(&format!("--scorer standin|v4, not {v}")),
                }
            }
            "--encoder" => o.encoder = Some(PathBuf::from(val("--encoder"))),
            "--net" => o.net = PathBuf::from(val("--net")),
            "--features" => {
                o.features = match val("--features").as_str() {
                    "encoder" => FeatureKind::Encoder,
                    "observe" => FeatureKind::Observe,
                    v => fail(&format!("--features encoder|observe, not {v}")),
                }
            }
            "--width" => o.cfg.width = num("--width", val("--width")),
            "--depth" => o.cfg.depth = num("--depth", val("--depth")),
            "--lethal-width" => o.cfg.lethal_width = num("--lethal-width", val("--lethal-width")),
            "--lethal-depth" => o.cfg.lethal_depth = num("--lethal-depth", val("--lethal-depth")),
            "--quiet-budget" => o.cfg.quiet_budget = num("--quiet-budget", val("--quiet-budget")),
            "--no-lethal" => o.cfg.lethal = false,
            "--no-dedupe" => o.cfg.dedupe = false,
            "--no-quiesce" => o.cfg.quiesce = false,
            "--mid-turn-rate" => o.mid_turn_rate = num("--mid-turn-rate", val("--mid-turn-rate")),
            "--max-plies" => o.max_plies = num("--max-plies", val("--max-plies")),
            "--name" => o.name = val("--name"),
            "--no-verify" => o.verify = false,
            "--test-panic" => {
                let v = val("--test-panic");
                let (g, p) = v.split_once('@').unwrap_or_else(|| fail("--test-panic GAME@PLY"));
                o.test_panic = Some((num("--test-panic", g.to_string()), num("--test-panic", p.to_string())));
            }
            "--samples" => o.cfg.samples = num("--samples", val("--samples")),
            "--aggregate" => {
                o.cfg.aggregate = match val("--aggregate").as_str() {
                    "mean" => Aggregate::Mean,
                    "vote" => Aggregate::Vote,
                    v => fail(&format!("--aggregate mean|vote, not {v}")),
                }
            }
            "--keep-looked-at" => o.cfg.keep_looked_at = true,
            "--hide-all" => o.cfg.hide_all = true,
            "--card-usage" => o.card_usage = Some(PathBuf::from(val("--card-usage"))),
            "--no-records" => o.records = false,
            "-h" | "--help" => {
                println!("{USAGE}");
                std::process::exit(0)
            }
            "--identity" => {
                println!("{}", record::engine_identity());
                std::process::exit(0)
            }
            other => fail(&format!("unknown argument {other}\n{USAGE}")),
        }
    }
    if o.tasks.as_os_str().is_empty() || o.out.as_os_str().is_empty() {
        fail(USAGE);
    }
    if !(0.0..=1.0).contains(&o.mid_turn_rate) {
        fail("--mid-turn-rate is a share between 0 and 1");
    }
    if o.workers == 0 {
        fail("--workers must be at least 1");
    }
    if o.cfg.samples == 0 {
        fail("--samples must be at least 1");
    }
    if !o.records && o.card_usage.is_none() {
        fail("--no-records keeps nothing without --card-usage FILE");
    }
    if o.name.is_empty() {
        o.name = match o.scorer {
            ScorerKind::Standin => "rust-standin".into(),
            ScorerKind::V4 => "rust-v4".into(),
        };
    }
    o
}

// ------------------------------------------------------------------ one game
/// A scorer shared by both seats' pilots.
struct ByRef<'a, S>(&'a S);

impl<S: Scorer> Scorer for ByRef<'_, S> {
    fn value(&self, g: &Game, me: u8) -> f64 {
        self.0.value(g, me)
    }
}

#[derive(Clone, Copy, Debug, Default)]
struct GameStats {
    plies: u64,
    decisions: u64,
    searches: u64,
    nodes: u64,
    replans: u64,
    greedy: u64,
    lethal_found: u64,
    samples: u64,
    rows: u64,
    turns: u64,
    seconds: f64,
}

impl GameStats {
    fn add(&mut self, o: &GameStats) {
        self.plies += o.plies;
        self.decisions += o.decisions;
        self.searches += o.searches;
        self.nodes += o.nodes;
        self.replans += o.replans;
        self.greedy += o.greedy;
        self.lethal_found += o.lethal_found;
        self.samples += o.samples;
        self.rows += o.rows;
        self.turns += o.turns;
        self.seconds += o.seconds;
    }

    fn json(&self) -> Value {
        json!({"plies": self.plies, "decisions": self.decisions, "searches": self.searches, "nodes": self.nodes,
               "replans": self.replans, "greedy": self.greedy, "lethal_found": self.lethal_found, "redeals": self.samples, "rows": self.rows,
               "turns": self.turns, "game_seconds": self.seconds})
    }
}

/// How a finished (or failed) game went, for the summary.
#[derive(Clone, Debug)]
struct Outcomes {
    game: u64,
    status: String,
    winner: Option<u8>,
    starting: u8,
    stats: GameStats,
    verified: Option<Result<(), String>>,
    error: Option<String>,
    /// `--card-usage`: the game's usage line, its check against the replay, the tracker's notes.
    usage: Option<String>,
    usage_check: Option<Result<Comparison, String>>,
    usage_notes: Option<Notes>,
}

/// A game's `lorcana-card-usage/1` line (crate::usage).
#[allow(clippy::too_many_arguments)]
fn usage_line(
    t: &Task,
    o: &Opts,
    u: &Tracker,
    status: &str,
    winner: Option<u8>,
    turns: u64,
    plies: u64,
    starting: u8,
    moves: Option<&[u16]>,
    check: &Option<Result<Comparison, String>>,
    error: Option<&str>,
) -> String {
    let check = match check {
        None => Value::Null,
        Some(Ok(c)) => json!({"ok": true, "beyond_moves": c.to_json()}),
        Some(Err(e)) => json!({"ok": false, "why": e}),
    };
    let mut v = json!({
        "format": usage::FORMAT,
        "game": t.game, "pair": t.pair, "start": t.start, "seed": t.seed,
        "status": status, "winner": winner, "turns": turns, "plies": plies, "starting_player": starting,
        "deck_kinds": [t.deck_kinds[0], t.deck_kinds[1]],
        "pilot": o.name,
        "engine": {"commit": record::ENGINE_COMMIT, "dirty": record::ENGINE_DIRTY == "true"},
        "moves_sha256": moves.map(usage::moves_sha256),
        "seats": [u.seats()[0].to_json(), u.seats()[1].to_json()],
        "notes": u.notes().to_json(),
        "check": check,
    });
    if let Some(e) = error {
        v["error"] = json!(e);
    }
    v.to_string()
}

fn settings_json(o: &Opts, seat_seed: u64) -> Value {
    let c = &o.cfg;
    json!({"kind": "search::Pilot", "scorer": format!("{:?}", o.scorer).to_lowercase(), "width": c.width, "depth": c.depth,
           "lethal": c.lethal, "dedupe": c.dedupe, "quiesce": c.quiesce, "lethal_width": c.lethal_width,
           "lethal_depth": c.lethal_depth, "quiet_budget": c.quiet_budget, "seed": seat_seed,
           "samples": c.samples, "aggregate": format!("{:?}", c.aggregate).to_lowercase(),
           "keep_looked_at": c.keep_looked_at, "hide_all": c.hide_all, "max_plies": o.max_plies})
}

/// Plays task `t` with both seats' pilots over `scorer`, recording into `rec_cell` (kept outside
/// so a panic leaves the record of the moves before it), `usage_cell` (the card-usage tracker,
/// kept outside for the same reason) and `at` (where the game is). Returns the record line
/// (None with `--no-records`) and how the game went.
#[allow(clippy::too_many_arguments)]
fn play<S: Scorer>(
    t: &Task,
    o: &Opts,
    db: &Arc<CardDb>,
    scorer: &S,
    scorer_identity: &Value,
    features: &mut Features,
    features_from: &str,
    features_schema: &Option<String>,
    dim: usize,
    rec_cell: &RefCell<Option<GameRecorder>>,
    usage_cell: &RefCell<Option<Tracker>>,
    at: &Cell<(&'static str, Option<usize>)>,
) -> (Option<String>, Outcomes) {
    let started = Instant::now();
    at.set(("setup", None));
    let mut g = if o.records {
        let seat = |s: u64| Seat {
            name: o.name.clone(),
            seed: t.seed * 10 + s,
            settings: settings_json(o, t.seed * 10 + s),
            scorer: scorer_identity.clone(),
        };
        let meta = GameMeta {
            pair: t.pair,
            start: t.start,
            seed: t.seed,
            setup: t.setup.clone(),
            decks: t.decks.clone(),
            deck_kinds: t.deck_kinds.clone(),
            seats: [seat(0), seat(1)],
            features_from: features_from.to_string(),
            features_schema: features_schema.clone(),
            extra: json!({"task": t.made_by, "unimplemented_cards": t.unimplemented}),
        };
        let (rec, g) = GameRecorder::start(meta, db.clone(), dim);
        *rec_cell.borrow_mut() = Some(rec.with_mid_turn_rate(o.mid_turn_rate));
        g
    } else {
        // The deal GameRecorder::start makes.
        t.setup.deal(db.clone(), &t.decks, t.seed)
    };
    if o.card_usage.is_some() {
        *usage_cell.borrow_mut() = Some(Tracker::new(&g, &t.decks));
    }
    // The move indexes, kept here without records (the recorder keeps them otherwise).
    let mut moves: Vec<u16> = Vec::new();
    let mut pilots = [0u64, 1].map(|s| {
        let mut p = Pilot::new(PlannerConfig { seed: t.seed * 10 + s, ..o.cfg }, ByRef(scorer));
        // The pilot's records only feed the decisions' values; they never change its choices.
        p.set_record(o.records);
        p
    });
    let mut stats = GameStats::default();
    while g.outcome() == Outcome::Ongoing && (stats.plies as usize) < o.max_plies {
        let legal = g.legal();
        let legal = legal.as_slice();
        let me = g.to_move();
        let p = &mut pilots[me as usize];
        let before = p.stats();
        at.set(("choose", None));
        if o.test_panic == Some((t.game, stats.plies)) {
            panic!("--test-panic: game {} ply {}", t.game, stats.plies);
        }
        let index = p.choose(&g, me, legal);
        let after = p.stats();
        if legal.len() > 1 {
            stats.decisions += 1;
        }
        if o.records {
            let turn_end = p.take_records().into_iter().rev().find(|r| r.kind == RecordKind::TurnEnd);
            let searched = after.searches > before.searches;
            let greedy = after.greedy > before.greedy;
            if searched || greedy {
                // With several re-deals the win check counts per re-deal and the move is aggregated.
                let one = o.cfg.samples <= 1;
                let won = one && after.lethal_found > before.lethal_found;
                let kind = match (searched, greedy) {
                    (true, false) if won => "win",
                    (true, false) => "search",
                    (true, true) => "greedy-after-search",
                    _ => "greedy",
                };
                let line: Vec<Move> = if greedy { vec![legal[index]] } else { std::iter::once(legal[index]).chain(p.plan()).collect() };
                let value = match kind {
                    "win" => WIN_VALUE,
                    // search::Pilot's value() is the scorer's, NaN counted as minus infinity.
                    "search" if one => turn_end.map_or(f64::NAN, |r| {
                        let v = scorer.value(&r.game, me);
                        if v.is_nan() {
                            f64::NEG_INFINITY
                        } else {
                            v
                        }
                    }),
                    _ => f64::NAN,
                };
                let d = Decision { kind: kind.into(), line, value, nodes: after.nodes - before.nodes };
                rec_cell.borrow_mut().as_mut().expect("recorder").decision(&g, me, &d);
            }
        }
        at.set(("apply", Some(index)));
        let mv = legal[index];
        if let Some(u) = usage_cell.borrow_mut().as_mut() {
            u.before(&g, mv);
        }
        if o.records {
            rec_cell.borrow_mut().as_mut().expect("recorder").apply(&mut g, index, features);
        } else {
            g.apply(mv);
            moves.push(u16::try_from(index).expect("move index fits u16"));
        }
        if let Some(u) = usage_cell.borrow_mut().as_mut() {
            u.after(&g);
        }
        stats.plies += 1;
    }
    for p in &pilots {
        let s = p.stats();
        stats.searches += s.searches;
        stats.nodes += s.nodes;
        stats.replans += s.replans;
        stats.greedy += s.greedy;
        stats.lethal_found += s.lethal_found;
        stats.samples += s.samples;
    }
    at.set(("finish", None));
    let stopped = (g.outcome() == Outcome::Ongoing).then_some("ply_limit");
    let winner = match g.outcome() {
        Outcome::Win(w) => Some(w),
        _ => None,
    };
    let (line, status) = if o.records {
        let rec = rec_cell.borrow_mut().take().expect("recorder").finish(&g, stopped);
        stats.rows = rec.0["rows"].as_array().map_or(0, |r| r.len() as u64);
        stats.turns = rec.0["turns"].as_u64().unwrap_or(0);
        moves = rec.0["moves"].as_array().map(|m| m.iter().map(|i| i.as_u64().unwrap_or(0) as u16).collect()).unwrap_or_default();
        let status = rec.0["status"].as_str().unwrap_or("").to_string();
        (Some(rec.to_line()), status)
    } else {
        // As GameRecorder::finish names them; `turns` is its `summary()["turn"]`.
        stats.turns = u64::from(g.usage_clock());
        let status = match g.outcome() {
            Outcome::Win(_) => "completed",
            Outcome::Draw => "draw",
            Outcome::Ongoing => stopped.unwrap_or("unfinished"),
        };
        (None, status.to_string())
    };
    stats.seconds = started.elapsed().as_secs_f64();
    let verified = match (&line, o.verify) {
        (Some(line), true) => {
            at.set(("verify", None));
            Some(verify(line, db, features, dim))
        }
        _ => None,
    };
    let tracker = usage_cell.borrow_mut().take();
    let (usage, usage_check, usage_notes) = match tracker {
        None => (None, None, None),
        Some(u) => {
            let check = o.verify.then(|| {
                at.set(("verify usage", None));
                let parsed = match &line {
                    Some(line) => record::parse_line(line)?,
                    None => ParsedGame {
                        seed: t.seed,
                        setup: t.setup.clone(),
                        decks: t.decks.clone(),
                        deck_names: [0, 1].map(|k| t.decks[k].iter().map(|&c| db.cards[c as usize].full_name.clone()).collect()),
                        moves: moves.clone(),
                        winner,
                        status: status.clone(),
                        turns: stats.turns,
                        rows: Vec::new(),
                        schema_id: None,
                        json: Value::Null,
                    },
                };
                let shown = usage::replayed(db.clone(), &parsed)?;
                usage::compare(u.seats(), &shown, db)
            });
            let text = usage_line(t, o, &u, &status, winner, stats.turns, stats.plies, g.starting_player(), Some(&moves), &check, None);
            (Some(text), check, Some(u.notes().clone()))
        }
    };
    let outcome = Outcomes {
        game: t.game,
        status,
        winner,
        starting: g.starting_player(),
        stats,
        verified,
        error: None,
        usage,
        usage_check,
        usage_notes,
    };
    (line, outcome)
}

/// Replays a record line from its setup and move indexes: same end, same rows bit for bit.
fn verify(line: &str, db: &Arc<CardDb>, features: &mut Features, dim: usize) -> Result<(), String> {
    let game = record::parse_line(line)?;
    let mut want: Vec<(usize, bool, Game)> = Vec::new();
    let last = record::replay(db.clone(), &game, |ply, before, mv, after| {
        if game.rows.iter().any(|r| r.ply == ply) {
            want.push((ply, false, before.clone()));
            if mv == Move::EndTurn {
                want.push((ply, true, after.clone()));
            }
        }
    })?;
    let winner = match last.outcome() {
        Outcome::Win(w) => Some(w),
        _ => None,
    };
    if winner != game.winner || u64::from(record::python_turn(&last)) != game.turns {
        return Err(format!("replay ends with winner {winner:?} turn {}, the record says {:?} turn {}", record::python_turn(&last), game.winner, game.turns));
    }
    let mut x = vec![0.0f32; dim];
    for r in &game.rows {
        let g = &want.iter().find(|(p, e, _)| *p == r.ply && *e == r.ended).ok_or(format!("row at ply {} not replayed", r.ply))?.2;
        x.fill(0.0);
        features(g, r.seat, &mut x);
        if x.iter().map(|v| v.to_bits()).ne(r.x.iter().map(|v| v.to_bits())) {
            return Err(format!("row at ply {} (ended {}): replayed features differ", r.ply, r.ended));
        }
    }
    Ok(())
}

fn panic_message(p: &(dyn std::any::Any + Send)) -> String {
    p.downcast_ref::<String>().cloned().or_else(|| p.downcast_ref::<&str>().map(|s| s.to_string())).unwrap_or_else(|| "a panic without a message".into())
}

// ------------------------------------------------------------------ workers
enum Event {
    Played { slot: usize, outcome: Box<Outcomes> },
    /// `line`: the error record (None with `--no-records`).
    Panicked { slot: usize, line: Option<String>, outcome: Box<Outcomes> },
    Finished { slot: usize },
}

struct Shared {
    tasks: Vec<Task>,
    next: AtomicUsize,
    opts: Opts,
    db: Arc<CardDb>,
    scorer_identity: Value,
    features_from: String,
    features_schema: Option<String>,
}

fn worker_file(o: &Opts, slot: usize) -> PathBuf {
    o.out.join(format!("worker-{slot:02}.jsonl"))
}

/// What a worker scores and encodes with; loaded in the worker's own thread.
struct Tools {
    v4: Option<V4>,
    enc: Option<Encoder>,
}

fn tools(o: &Opts) -> Tools {
    let v4 = (o.scorer == ScorerKind::V4).then(|| V4::load(o.encoder.as_ref().expect("checked"), &o.net));
    let enc = (o.features == FeatureKind::Encoder && v4.is_none()).then(|| Encoder::load(o.encoder.as_ref().expect("checked")));
    Tools { v4, enc }
}

fn worker(slot: usize, shared: Arc<Shared>, tx: mpsc::Sender<Event>) {
    let o = &shared.opts;
    let mut writer = o.records.then(|| RecordWriter::append(worker_file(o, slot)).unwrap_or_else(|e| fail(&format!("worker {slot}: {e}"))));
    let tools = tools(o);
    let dim = match (o.features, &tools) {
        (FeatureKind::Observe, _) => lorcana_engine::OBS_LEN,
        (FeatureKind::Encoder, Tools { v4: Some(v4), .. }) => v4.net().inputs(),
        (FeatureKind::Encoder, Tools { enc: Some(enc), .. }) => enc.dim(),
        _ => unreachable!("an encoder is loaded for encoder features"),
    };
    let mut observe = |g: &Game, me: u8, out: &mut [f32]| out.copy_from_slice(&g.observe(me));
    let mut by_v4 = |g: &Game, me: u8, out: &mut [f32]| tools.v4.as_ref().expect("v4").features(g, me, out);
    let mut by_enc = |g: &Game, me: u8, out: &mut [f32]| tools.enc.as_ref().expect("encoder").position(g, me, out);
    loop {
        let i = shared.next.fetch_add(1, Ordering::SeqCst);
        if i >= shared.tasks.len() {
            let _ = tx.send(Event::Finished { slot });
            return;
        }
        let t = &shared.tasks[i];
        let rec_cell: RefCell<Option<GameRecorder>> = RefCell::new(None);
        let usage_cell: RefCell<Option<Tracker>> = RefCell::new(None);
        let at: Cell<(&'static str, Option<usize>)> = Cell::new(("start", None));
        let features: &mut Features = match (o.features, tools.v4.is_some()) {
            (FeatureKind::Observe, _) => &mut observe,
            (FeatureKind::Encoder, true) => &mut by_v4,
            (FeatureKind::Encoder, false) => &mut by_enc,
        };
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| match &tools.v4 {
            Some(v4) => play(t, o, &shared.db, v4, &shared.scorer_identity, features, &shared.features_from, &shared.features_schema, dim, &rec_cell, &usage_cell, &at),
            None => play(t, o, &shared.db, &LoreBoardScorer, &shared.scorer_identity, features, &shared.features_from, &shared.features_schema, dim, &rec_cell, &usage_cell, &at),
        }));
        match result {
            Ok((line, outcome)) => {
                if let (Some(w), Some(line)) = (writer.as_mut(), line) {
                    w.write_line(&line).unwrap_or_else(|e| fail(&format!("worker {slot}: {e}")));
                }
                let _ = tx.send(Event::Played { slot, outcome: Box::new(outcome) });
            }
            Err(payload) => {
                // Not one more engine call on this thread: build the record from the moves kept
                // so far, hand it over, and end the thread.
                let message = panic_message(payload.as_ref());
                let (phase, index) = at.get();
                let rec = rec_cell.borrow_mut().take();
                let tracker = usage_cell.borrow_mut().take();
                let plies = rec.as_ref().map(|r| r.plies() as u64).or(tracker.as_ref().map(|u| u.moves())).unwrap_or(0);
                let line = o.records.then(|| match rec {
                    Some(r) => r.fail(&message, phase, index).to_line(),
                    None => json!({"format": record::FORMAT, "engine": record::engine_identity(), "pair": t.pair,
                                   "start": t.start, "game": t.game, "seed": t.seed, "status": "error", "outcome": "error",
                                   "winner": null, "moves": [], "rows": [], "decisions": [],
                                   "features": {"dim": dim}, "error": {"message": message, "phase": phase, "ply": 0}})
                    .to_string(),
                });
                let starting = match &t.setup {
                    Setup::Dealt { starting, .. } => *starting,
                    Setup::Begin { .. } => 0,
                };
                let error = format!("{phase}: {message}");
                // The lists as far as the game got (no moves hash: without records the moves are lost).
                let usage = o.card_usage.as_ref().map(|_| {
                    let u = tracker.clone().unwrap_or_else(|| Tracker::empty(&t.decks));
                    usage_line(t, o, &u, "error", None, 0, plies, starting, None, &None, Some(&error))
                });
                let outcome = Outcomes {
                    game: t.game,
                    status: "error".into(),
                    winner: None,
                    starting,
                    stats: GameStats::default(),
                    verified: None,
                    error: Some(error),
                    usage,
                    usage_check: None,
                    usage_notes: tracker.map(|u| u.notes().clone()),
                };
                drop(writer);
                let _ = tx.send(Event::Panicked { slot, line, outcome: Box::new(outcome) });
                return;
            }
        }
    }
}

fn spawn(slot: usize, shared: &Arc<Shared>, tx: &mpsc::Sender<Event>) -> std::thread::JoinHandle<()> {
    let (shared, tx) = (shared.clone(), tx.clone());
    std::thread::Builder::new()
        .name(format!("worker-{slot:02}"))
        .spawn(move || worker(slot, shared, tx))
        .unwrap_or_else(|e| fail(&format!("starting worker {slot}: {e}")))
}

/// Loads what a worker will load, once, so a missing encoder (or an encoder and a network of
/// different feature schemas) fails before any game starts. Returns the scorer's identity, where
/// the features come from, and their feature schema (encoder features only).
fn check_tools(o: &Opts) -> (Value, String, Option<lorcana_planner::schema::Schema>) {
    let needs_encoder = o.scorer == ScorerKind::V4 || o.features == FeatureKind::Encoder;
    let encoder = if needs_encoder {
        Some(o.encoder.clone().unwrap_or_else(|| {
            fail(&format!(
                "{} needs --encoder <the encoder's data file>{}",
                if o.scorer == ScorerKind::V4 { "--scorer v4" } else { "--features encoder (the default)" },
                if o.scorer == ScorerKind::V4 { "" } else { "; for a smoke test without the encoder, --features observe" }
            ))
        }))
    } else {
        None
    };
    let quiet = std::panic::take_hook();
    std::panic::set_hook(Box::new(|_| {}));
    let loaded = std::panic::catch_unwind(|| tools(o));
    std::panic::set_hook(quiet);
    let t = loaded.unwrap_or_else(|p| {
        fail(&format!(
            "could not load the {}: {}",
            if o.scorer == ScorerKind::V4 { "v4 scorer (encoder and network)" } else { "encoder" },
            panic_message(p.as_ref())
        ))
    });
    let enc_file = encoder.as_deref();
    let scorer_identity = match &t.v4 {
        Some(v4) => record::scorer_identity("v4", v4.net(), enc_file).unwrap_or_else(|e| fail(&e.to_string())),
        None => json!({"kind": "standin", "what": "search::LoreBoardScorer: lore, board and ink differences; NOT v4's learned score"}),
    };
    let features_from = match (o.features, enc_file) {
        (FeatureKind::Observe, _) => "Game::observe (the engine's numeric view; a stand-in, NOT v4's encoder)".to_string(),
        (FeatureKind::Encoder, Some(f)) => format!(
            "crate::encode::Encoder::position, {} (sha256 {})",
            f.display(),
            sha256_file(f).unwrap_or_else(|e| fail(&format!("{}: {e}", f.display())))
        ),
        (FeatureKind::Encoder, None) => unreachable!(),
    };
    let schema = match (o.features, &t) {
        (FeatureKind::Observe, _) => None,
        (FeatureKind::Encoder, Tools { v4: Some(v4), .. }) => Some(v4.encoder().schema()),
        (FeatureKind::Encoder, Tools { enc: Some(enc), .. }) => Some(enc.schema()),
        _ => unreachable!("an encoder is loaded for encoder features"),
    };
    (scorer_identity, features_from, schema)
}

fn rate(n: f64, secs: f64) -> f64 {
    if secs > 0.0 {
        n / secs
    } else {
        0.0
    }
}

fn main() {
    let o = parse_args();
    let db = db();
    let mut tasks = read_tasks(&o.tasks, &db).unwrap_or_else(|e| fail(&e));
    if let Some(n) = o.games {
        tasks.truncate(n);
    }
    if tasks.is_empty() {
        fail("no games to play");
    }
    let unimplemented: Vec<&Task> = tasks.iter().filter(|t| !t.unimplemented.is_empty()).collect();
    if !unimplemented.is_empty() {
        let cards: std::collections::BTreeSet<&String> = unimplemented.iter().flat_map(|t| &t.unimplemented).collect();
        fail(&format!(
            "{} of {} games hold cards this engine has not implemented ({:?}); refusing to train on games \
             whose effects would be missing",
            unimplemented.len(),
            tasks.len(),
            cards
        ));
    }
    // Every deal must reproduce the Python engine's opening (Game::summary mirrors
    // planner/lockstep.py's summary, as the lockstep comparison uses it).
    let mut differ = Vec::new();
    for t in &tasks {
        if let Some(want) = &t.initial {
            if t.setup.deal(db.clone(), &t.decks, t.seed).summary() != *want {
                differ.push(t.game);
            }
        }
    }
    if !differ.is_empty() {
        fail(&format!("{} of {} deals differ from the Python opening the task records (games {:?})", differ.len(), tasks.len(), &differ[..differ.len().min(10)]));
    }
    let unchecked = tasks.iter().filter(|t| t.initial.is_none()).count();
    if unchecked > 0 {
        eprintln!("selfplay: note: {unchecked} tasks carry no Python opening to check the deal against");
    }
    let (scorer_identity, features_from, schema) = check_tools(&o);
    let taken = std::fs::read_dir(&o.out)
        .map(|d| d.flatten().any(|e| e.file_name().to_string_lossy().starts_with("worker-") || e.file_name() == "summary.json"))
        .unwrap_or(false);
    if taken {
        fail(&format!("{} already holds a run; use an empty folder", o.out.display()));
    }
    std::fs::create_dir_all(&o.out).unwrap_or_else(|e| fail(&format!("{}: {e}", o.out.display())));
    // The feature schema the rows follow, beside the records (planner/rust_selfplay_data.py needs it).
    if let Some(s) = &schema {
        s.write(o.out.join("schema.json")).unwrap_or_else(|e| fail(&e));
    }
    let features_schema = schema.as_ref().map(|s| s.id.clone());
    // --card-usage: one line per game, written here as games end; the card index map beside the run.
    let mut usage_out = o.card_usage.as_ref().map(|f| {
        if std::fs::metadata(f).map(|m| m.len() > 0).unwrap_or(false) {
            fail(&format!("{} already holds card-usage lines; use a new file", f.display()));
        }
        if let Some(dir) = f.parent().filter(|d| !d.as_os_str().is_empty()) {
            std::fs::create_dir_all(dir).unwrap_or_else(|e| fail(&format!("{}: {e}", dir.display())));
        }
        std::fs::write(o.out.join("card-ids.json"), serde_json::to_string(&usage::card_ids_json(&db)).unwrap() + "\n")
            .unwrap_or_else(|e| fail(&e.to_string()));
        RecordWriter::create(f).unwrap_or_else(|e| fail(&format!("{}: {e}", f.display())))
    });
    let workers = o.workers.min(tasks.len());
    let run = json!({
        "format": "lorcana-rust-selfplay-run/1",
        "tasks": o.tasks.display().to_string(),
        "tasks_sha256": sha256_file(&o.tasks).unwrap_or_default(),
        "games": tasks.len(),
        "first_game": tasks[0].game,
        "workers": workers,
        "pilot": settings_json(&o, 0),
        "pilot_seeds": "game seed * 10 + seat",
        "scorer": scorer_identity,
        "features": {"kind": format!("{:?}", o.features).to_lowercase(), "from": features_from,
                     "schema_id": features_schema, "schema": features_schema.as_ref().map(|_| "schema.json")},
        "mid_turn_rate": o.mid_turn_rate,
        "verify": o.verify,
        "name": o.name,
        "records": o.records,
        "card_usage": o.card_usage.as_ref().map(|f| json!({"file": f.display().to_string(), "format": usage::FORMAT,
                                                           "card_ids": "card-ids.json"})),
        "engine": record::engine_identity(),
        "command": std::env::args().collect::<Vec<_>>(),
    });
    std::fs::write(o.out.join("run.json"), serde_json::to_string_pretty(&run).unwrap() + "\n")
        .unwrap_or_else(|e| fail(&e.to_string()));
    let n = tasks.len();
    println!(
        "selfplay: {n} games ({} to {}), {workers} worker(s), scorer {:?}, features {:?}, width {} depth {}, engine {}{}",
        tasks[0].game,
        tasks[n - 1].game,
        o.scorer,
        o.features,
        o.cfg.width,
        o.cfg.depth,
        &record::ENGINE_COMMIT[..record::ENGINE_COMMIT.len().min(12)],
        if record::ENGINE_DIRTY == "true" { " (dirty)" } else { "" }
    );
    let shared = Arc::new(Shared { tasks, next: AtomicUsize::new(0), opts: o.clone(), db, scorer_identity, features_from, features_schema });
    let (tx, rx) = mpsc::channel();
    let t0 = Instant::now();
    let mut handles: Vec<Option<std::thread::JoinHandle<()>>> = (0..workers).map(|s| Some(spawn(s, &shared, &tx))).collect();
    let (mut live, mut done, mut replaced) = (workers, 0usize, 0usize);
    let mut per_worker = vec![0usize; workers];
    let mut results: Vec<Outcomes> = Vec::with_capacity(n);
    let every = if n <= 100 { 1 } else { (n / 40).max(1) };
    let report = |r: &Outcomes, done: usize, t0: &Instant| {
        if done % every == 0 || done == n {
            let secs = t0.elapsed().as_secs_f64();
            println!(
                "  {done}/{n} game {} {} winner {:?} (starter {}), {} turns, {} plies, {} searches, {} nodes, {:.2}s{}{}  [{:.0} games/hour]",
                r.game,
                r.status,
                r.winner,
                r.starting,
                r.stats.turns,
                r.stats.plies,
                r.stats.searches,
                r.stats.nodes,
                r.stats.seconds,
                match (&r.verified, &r.usage_check) {
                    (Some(Err(_)), _) => ", REPLAY FAILED",
                    (_, Some(Err(_))) => ", USAGE CHECK FAILED",
                    (Some(Ok(())), Some(Ok(_))) => ", replay ok, usage ok",
                    (Some(Ok(())), _) => ", replay ok",
                    (None, Some(Ok(_))) => ", usage ok",
                    _ => "",
                },
                r.error.as_deref().map(|e| format!(", ERROR {e}")).unwrap_or_default(),
                rate(done as f64 * 3600.0, secs)
            );
        }
    };
    while live > 0 {
        match rx.recv().expect("a worker is still running") {
            Event::Played { slot, outcome } => {
                if let (Some(w), Some(line)) = (usage_out.as_mut(), outcome.usage.as_ref()) {
                    w.write_line(line).unwrap_or_else(|e| fail(&e.to_string()));
                }
                done += 1;
                per_worker[slot] += 1;
                report(&outcome, done, &t0);
                results.push(*outcome);
            }
            Event::Panicked { slot, line, outcome } => {
                if let Some(h) = handles[slot].take() {
                    let _ = h.join();
                }
                if let Some(line) = line {
                    let mut w = RecordWriter::append(worker_file(&o, slot)).unwrap_or_else(|e| fail(&e.to_string()));
                    w.write_line(&line).unwrap_or_else(|e| fail(&e.to_string()));
                }
                if let (Some(w), Some(line)) = (usage_out.as_mut(), outcome.usage.as_ref()) {
                    w.write_line(line).unwrap_or_else(|e| fail(&e.to_string()));
                }
                done += 1;
                per_worker[slot] += 1;
                report(&outcome, done, &t0);
                results.push(*outcome);
                replaced += 1;
                handles[slot] = Some(spawn(slot, &shared, &tx));
            }
            Event::Finished { slot } => {
                if let Some(h) = handles[slot].take() {
                    let _ = h.join();
                }
                live -= 1;
            }
        }
    }
    let wall = t0.elapsed().as_secs_f64();
    results.sort_by_key(|r| r.game);
    let mut tot = GameStats::default();
    for r in &results {
        tot.add(&r.stats);
    }
    let count = |f: &dyn Fn(&Outcomes) -> bool| results.iter().filter(|r| f(r)).count();
    let completed = count(&|r| r.status == "completed");
    let by_seat = [count(&|r| r.winner == Some(0)), count(&|r| r.winner == Some(1))];
    let starter = count(&|r| r.winner.is_some() && r.winner == Some(r.starting));
    let verify_failed: Vec<Value> = results
        .iter()
        .filter_map(|r| match &r.verified {
            Some(Err(e)) => Some(json!({"game": r.game, "why": e})),
            _ => None,
        })
        .collect();
    let errors: Vec<Value> = results.iter().filter_map(|r| r.error.as_ref().map(|e| json!({"game": r.game, "error": e}))).collect();
    let usage_failed: Vec<Value> = results
        .iter()
        .filter_map(|r| match &r.usage_check {
            Some(Err(e)) => Some(json!({"game": r.game, "why": e})),
            _ => None,
        })
        .collect();
    let card_usage = o.card_usage.as_ref().map(|f| {
        let checks: Vec<&Comparison> = results.iter().filter_map(|r| r.usage_check.as_ref().and_then(|c| c.as_ref().ok())).collect();
        let notes: Vec<&Notes> = results.iter().filter_map(|r| r.usage_notes.as_ref()).collect();
        let games_with = |f: &dyn Fn(&Comparison) -> u32| checks.iter().filter(|c| f(c) > 0).count();
        let sum = |f: &dyn Fn(&Notes) -> u64| notes.iter().map(|n| f(n)).sum::<u64>();
        json!({
            "file": f.display().to_string(),
            "lines": results.iter().filter(|r| r.usage.is_some()).count(),
            "card_ids": "card-ids.json",
            "checked": results.iter().filter(|r| r.usage_check.is_some()).count(),
            "check_failed": usage_failed,
            "games_beyond_moves": {"played": games_with(&|c| c.beyond_played), "played_elsewhere": games_with(&|c| c.beyond_played_elsewhere),
                                   "in_play": games_with(&|c| c.beyond_in_play)},
            "notes_total": {
                "effect_plays_from_hand": sum(&|n| u64::from(n.effect_plays_from_hand)),
                "effect_plays_elsewhere": sum(&|n| u64::from(n.effect_plays_elsewhere)),
                "sung_together": sum(&|n| u64::from(n.sung_together)),
                "unseen_entries": sum(&|n| n.unseen_entries.len() as u64),
                "unknown_entries": sum(&|n| u64::from(n.unknown_entries)),
                "moves_without_row": sum(&|n| u64::from(n.moves_without_row)),
                "history_resets": sum(&|n| u64::from(n.history_resets)),
            },
            "games_with_unseen": notes.iter().filter(|n| n.anything_unseen()).count(),
            "definitions": {
                "check": "usage::replayed (the moves replayed, public accessors only) must lie inside the tracker's lists; usage::compare",
                "games_beyond_moves": "games where the tracker lists more than the moves alone show (plays made by effects, Sing Together, permanents in and out of play within one move)",
                "notes_total": "crate::usage::Notes, summed over games",
            },
        })
    });
    let summary = json!({
        "format": "lorcana-rust-selfplay-summary/1",
        "out": o.out.display().to_string(),
        "games": results.len(),
        "completed": completed,
        "wins_by_seat": by_seat,
        "wins_by_starting_player": {"starter": starter, "other": completed - starter},
        "draws": count(&|r| r.status == "draw"),
        "errors": errors.len(),
        "unfinished": count(&|r| r.status != "completed" && r.status != "draw" && r.status != "error"),
        "workers": workers,
        "games_per_worker": per_worker,
        "replaced_workers": replaced,
        "wall_seconds": wall,
        "games_per_hour": rate(results.len() as f64 * 3600.0, wall),
        "decisions_per_second": rate(tot.decisions as f64, wall),
        "searches_per_second": rate(tot.searches as f64, wall),
        "nodes_per_second": rate(tot.nodes as f64, wall),
        "plies_per_second": rate(tot.plies as f64, wall),
        "per_worker_second": {
            "games_per_hour": rate(results.len() as f64 * 3600.0, tot.seconds),
            "decisions": rate(tot.decisions as f64, tot.seconds),
            "nodes": rate(tot.nodes as f64, tot.seconds),
        },
        "totals": tot.json(),
        "mean_turns": if results.is_empty() { 0.0 } else { tot.turns as f64 / results.len() as f64 },
        "verify": {"checked": count(&|r| r.verified.is_some()), "failed": verify_failed},
        "card_usage": card_usage,
        "error_list": errors,
        "definitions": {
            "decisions": "pilot choices with two or more legal moves",
            "redeals": "re-deals searched (search::Stats.samples: one per search unless --samples is more)",
            "nodes": "moves the searches applied (search::Stats.nodes; greedy choices are not counted, as in Python)",
            "rates": "over the run's wall-clock seconds; per_worker_second divides by the summed game seconds",
            "wins_by_starting_player": "completed games won by the player who took the first turn, and by the other",
        },
        "engine": record::engine_identity(),
        "run": "run.json",
    });
    std::fs::write(o.out.join("summary.json"), serde_json::to_string_pretty(&summary).unwrap() + "\n")
        .unwrap_or_else(|e| fail(&e.to_string()));
    println!(
        "done: {} games in {wall:.1}s ({:.0} games/hour, {:.0} decisions/s, {:.0} nodes/s): {completed} completed (seat 0 {} / seat 1 {}; \
         starter {} / other {}), {} draws, {} errors, {} unfinished; replay {}{}; {}",
        results.len(),
        rate(results.len() as f64 * 3600.0, wall),
        rate(tot.decisions as f64, wall),
        rate(tot.nodes as f64, wall),
        by_seat[0],
        by_seat[1],
        starter,
        completed - starter,
        summary["draws"],
        errors.len(),
        summary["unfinished"],
        if verify_failed.is_empty() { "ok" } else { "FAILED" },
        match (&o.card_usage, o.verify) {
            (None, _) => String::new(),
            (Some(f), false) => format!("; card usage in {} (unchecked)", f.display()),
            (Some(f), true) => format!("; card usage in {} (check {})", f.display(), if usage_failed.is_empty() { "ok" } else { "FAILED" }),
        },
        o.out.join("summary.json").display()
    );
    if !verify_failed.is_empty() || !usage_failed.is_empty() {
        std::process::exit(1);
    }
}
