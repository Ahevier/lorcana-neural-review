//! Evaluation games: side A against side B on the same deals, from both seats, with one set of
//! search settings for both. Evaluation only: nothing here writes training rows, and the output
//! folder is marked so that training refuses it.
//!
//! ```text
//! eval_games --tasks TASKS.jsonl --out DIR --a KIND --b KIND [--a-net NET] [--b-net NET]
//!            [--encoder FILE] [--a-encoder FILE] [--b-encoder FILE] [--name-a NAME] [--name-b NAME]
//!            [--az-sims S] [--az-cpuct C] [--az-fpu F] [--az-keep-looked-at] [--a-mulligan M] [--b-mulligan M]
//!            [--a-mulligan-net CARDNET.json] [--b-mulligan-net CARDNET.json]
//!            [--a-value-net CARDNET.json] [--b-value-net CARDNET.json]
//!            [--workers N] [--width W] [--depth D] [--lethal-width W] [--lethal-depth D]
//!            [--quiet-budget B] [--no-lethal] [--no-dedupe] [--no-quiesce] [--samples K]
//!            [--aggregate mean|vote] [--keep-looked-at] [--hide-all] [--max-plies M] [--no-verify]
//!            [--winning-turn-nodes N] [--winning-turn-depth D] [--no-immediate-win-guard]
//! eval_games ... --check        load both sides (schemas checked), print their identities, exit
//! eval_games --identity         print the build (engine commit, dirty flag) and exit
//! ```
//!
//! KIND is `v4` (search::Pilot with scorer::V4: the encoder file and the side's network, loaded
//! with V4::load, which refuses an encoder and a network of different feature schemas),
//! `standin` (search::Pilot with search::LoreBoardScorer, the lore-and-board stand-in, NOT a
//! learned score), `random` (a uniform random choice among the legal moves) or `az` (az::AzPilot:
//! the AlphaZero-style policy-value network `--a-net`/`--b-net` with its PUCT search, `--az-sims`
//! simulations a decision, the most visited move, no exploration noise; the encoder must be the
//! network's own, and the network's header says which move features it reads, `"moves"` 1 to 5).
//! `--a-redeal`/`--b-redeal legacy|keep|known` set how an `az` side re-deals what its player can't see (az::Redeal);
//! the default is the network's (`known`, perfect memory, for move features version 2; `legacy` for version 1).
//! `--az-keep-looked-at` is `keep` for every `az` side without its own `--a-redeal`/`--b-redeal`.
//! `--a-sims`/`--b-sims S` give one `az` side its own simulations per search (default `--az-sims`, shared); for
//! matches at equal time between searches of different cost (Nov 23, 2026).
//!
//! CardNet (Nov 23, 2026): an `az` side's network file may be a CardNet (its header's format "lorcana-cardnet/3" or /2,
//! crate::cardnet_pilot; detected from the file). The side is then az::AzPilot with the CardNet observing each searched
//! copy from the mover's side, with the same match settings as an AzNet side (`--az-sims`, `--az-cpuct`, `--az-fpu`,
//! the side's simulations, mulligan, re-deals and Gumbel root); its encoder is the observer's (the champion's numbers and
//! the move codes' card rows). A CardNet side re-deals by knowledge (`known`, the default, or `oracle`); `legacy` and
//! `keep` are refused for it. Either side or both may be CardNets.
//!
//! A refused card use (Nov 24, 2026; the interaction tests' cleaner intervention, lab planner/interactions.py): a task
//! may hold `"forbid": [{"seat": S, "card": FULL NAME}, ...]` (one seat). In its games the player in seat S never makes a
//! move that uses one of those cards (crate::lines::Forbid: playing it from hand or a play permission, singing with it,
//! activating, questing, challenging, moving or boosting with it): such moves are left out of the legal moves offered to
//! that seat's pilot, and an `az` pilot's search leaves them out of every position it expands for that seat. A play the
//! engine makes during an effect is not refused, inking the card stays legal, and when every legal move would be
//! refused none is. The record holds `forbid` and `forbid_refused_decisions` (the seat's decisions at which a move was
//! left out); the recorded move indices stay those of the full legal list, so replays are unchanged.
//!
//! Opening hands: tasks with `"opening": "mulligan"` start with the mulligan decisions (2.2.2). An `az` side answers
//! them by `--a-mulligan`/`--b-mulligan` (az::MulliganMode: `keep`, the default, `value`, or
//! `value:SCREEN,FINALISTS,SAMPLES`); `v4` and `standin` sides keep, as the Python pilots do; `random` picks at random.
//!
//! # The games
//!
//! Every task (one deal and the seat that starts: bin fixed_tasks writes two per deal, `start` 0
//! and 1) is played twice: A in seat 0 and B in seat 1, then B in seat 0 and A in seat 1. A deal
//! therefore gives 4 games, in which each side plays both decks, from both seats, first and second:
//! seat, deck and first-player advantages cancel within the deal. Game id = `task.game * 2 + a_seat`.
//!
//! Both sides use the same `PlannerConfig`: there is one set of search flags and no per-side one,
//! so identical search settings hold by construction (run.json records them once). Each side's
//! pilot is seeded `tasks::mix64(2^63 + 2 * seed + side)` (side A 0, B 1), the same in both seats
//! and both starts of a deal, and disjoint from the streams that dealt the cards; the engine's
//! random stream is the task's (`setup.rng_seed`). Two copies of one checkpoint therefore make
//! different re-deals, so A-against-A (the calibration) is a real measurement of noise, not a
//! copy of each game with the seats swapped.
//!
//! # Output
//!
//! `DIR/EVAL_ONLY` (written before any game: planner/valuenet.py and planner/rust_selfplay_data.py
//! refuse a folder holding it), `DIR/run.json` (sides, settings, tasks sha256, engine),
//! `DIR/eval-NN.jsonl` (one `lorcana-rust-eval/1` line per game, per worker: the deal, which side
//! sat where, the result, the moves, `peak_slots`) and `DIR/summary.json` (wins by side, by seat,
//! draws, errors, games/hour). Unless `--no-verify`, every game is replayed from its deal and moves
//! and must end the same way. A game that panics is recorded as an error and its worker thread is
//! replaced (the engine's thread-local guards may be unbalanced after a panic; search.rs explains
//! why).
//!
//! `peak_slots` is the most permanent slots occupied at once during the game, both players
//! together: the engine keeps every permanent in play in one table of `MAX_SLOTS` (40) slots
//! (`Game::usage_slots_in_use`). It is read at the deal and after every move, so it is the peak
//! over the positions the game stopped at; a permanent that enters and leaves play within one move
//! is not seen. On an error line it is the peak over the positions reached before the panic.

use std::cell::Cell;
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::mpsc;
use std::sync::Arc;
use std::time::Instant;

use lorcana_engine::{db, CardDb, Game, Move, Outcome, Rng};
use lorcana_planner::az::{AzConfig, AzNet, AzPilot, MulliganMode, Redeal};
use lorcana_planner::cardnet_pilot::{self, CardNetPilot};
use lorcana_planner::encode::Encoder;
use lorcana_planner::lines::Forbid;
use lorcana_planner::net::sha256_file;
use lorcana_planner::record::{self, ParsedGame, RecordWriter, Setup};
use lorcana_planner::scorer::V4;
use lorcana_planner::search::{Aggregate, LoreBoardScorer, Pilot, PlannerConfig};
use lorcana_planner::tasks::{self, read_tasks, Task};
use lorcana_planner::Scorer;
use serde_json::{json, Value};

pub const FORMAT: &str = "lorcana-rust-eval/1";
/// The marker training refuses (planner/valuenet.py EVAL_ONLY).
pub const EVAL_ONLY: &str = "EVAL_ONLY";

const USAGE: &str = "eval_games --tasks TASKS.jsonl --out DIR --a v4|standin|random|az --b v4|standin|random|az \
[--a-net NET] [--b-net NET] [--encoder FILE] [--a-encoder FILE] [--b-encoder FILE] [--name-a NAME] [--name-b NAME] \
[--az-sims S] [--az-cpuct C] [--az-fpu F] [--az-keep-looked-at] [--a-mulligan keep|value|value:S,F,N] [--b-mulligan ...] \
[--a-mulligan-net CARDNET.json] [--b-mulligan-net CARDNET.json] \
[--a-value-net CARDNET.json] [--b-value-net CARDNET.json] \
[--workers N] [--width W] [--depth D] [--lethal-width W] [--lethal-depth D] [--quiet-budget B] [--no-lethal] \
[--no-dedupe] [--no-quiesce] [--samples K] [--aggregate mean|vote] [--keep-looked-at] [--hide-all] [--max-plies M] \
[--no-verify] [--check] [--winning-turn-nodes N] [--winning-turn-depth D] [--no-immediate-win-guard] | --identity";

fn fail(msg: &str) -> ! {
    eprintln!("eval_games: {msg}");
    std::process::exit(2)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Kind {
    V4,
    Standin,
    Random,
    Az,
}

#[derive(Clone, Debug)]
struct SideSpec {
    name: String,
    kind: Kind,
    encoder: Option<PathBuf>,
    net: Option<PathBuf>,
    /// How an `az` side answers its opening-hand decision (`keep` for every other kind).
    mulligan: MulliganMode,
    /// Optional frozen CardNet used only for value mulligans, with the main pilot's RNG stream.
    mulligan_net: Option<PathBuf>,
    /// Optional frozen CardNet critic for all nonterminal searched-state values.
    value_net: Option<PathBuf>,
    /// How an `az` side re-deals (None: its network's default, az::Redeal::for_net).
    redeal: Option<Redeal>,
    /// Re-deals per searched decision of an `az` side (az::AzPilot::redeals; 1 = as before).
    redeals: usize,
    /// The Gumbel root's considered moves for an `az` side (az::AzConfig::gumbel_m; 0 = PUCT, as before).
    gumbel: usize,
    /// Simulations per search of an `az` side (None: `--az-sims`, shared by both sides).
    sims: Option<usize>,
}

#[derive(Clone, Debug)]
struct Opts {
    tasks: PathBuf,
    out: PathBuf,
    sides: [SideSpec; 2],
    workers: usize,
    cfg: PlannerConfig,
    /// The search of an `az` side (both sides when both are `az`).
    az: AzConfig,
    /// `az` sides re-deal with `keep_looked_at` (az::AzPilot).
    az_keep_looked_at: bool,
    immediate_win_guard: bool,
    winning_turn: lorcana_planner::winning_turn::WinningTurnConfig,
    max_plies: usize,
    verify: bool,
    check: bool,
}

fn parse_args() -> Opts {
    let cores = std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4);
    let (mut tasks, mut out) = (PathBuf::new(), PathBuf::new());
    let mut kinds: [Option<Kind>; 2] = [None, None];
    let mut nets: [Option<PathBuf>; 2] = [None, None];
    let mut encoders: [Option<PathBuf>; 2] = [None, None];
    let mut names = [String::new(), String::new()];
    let mut mulligans = [MulliganMode::Keep; 2];
    let mut mulligan_nets: [Option<PathBuf>; 2] = [None, None];
    let mut value_nets: [Option<PathBuf>; 2] = [None, None];
    let mut redeals: [Option<Redeal>; 2] = [None, None];
    let mut redeal_counts = [1usize; 2];
    let mut gumbels = [0usize; 2];
    let mut side_sims: [Option<usize>; 2] = [None, None];
    let mut encoder: Option<PathBuf> = None;
    let mut o_workers = cores.saturating_sub(2).max(1);
    let mut cfg = PlannerConfig::default();
    let mut az = AzConfig { dirichlet_eps: 0.0, ..AzConfig::default() };
    let mut az_keep_looked_at = false;
    let mut immediate_win_guard = true;
    let mut winning_turn = lorcana_planner::winning_turn::WinningTurnConfig::default();
    let (mut max_plies, mut verify, mut check) = (3000usize, true, false);
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        let mut val = |name: &str| args.next().unwrap_or_else(|| fail(&format!("{name} needs a value\n{USAGE}")));
        fn num<T: std::str::FromStr>(name: &str, v: String) -> T {
            v.parse().unwrap_or_else(|_| fail(&format!("{name}: not a number: {v}")))
        }
        let kind = |v: String| match v.as_str() {
            "v4" => Kind::V4,
            "standin" => Kind::Standin,
            "random" => Kind::Random,
            "az" => Kind::Az,
            other => fail(&format!("a side is v4, standin, random or az, not {other}")),
        };
        match a.as_str() {
            "--tasks" => tasks = PathBuf::from(val("--tasks")),
            "--out" => out = PathBuf::from(val("--out")),
            "--a" => kinds[0] = Some(kind(val("--a"))),
            "--b" => kinds[1] = Some(kind(val("--b"))),
            "--a-net" => nets[0] = Some(PathBuf::from(val("--a-net"))),
            "--b-net" => nets[1] = Some(PathBuf::from(val("--b-net"))),
            "--encoder" => encoder = Some(PathBuf::from(val("--encoder"))),
            "--a-encoder" => encoders[0] = Some(PathBuf::from(val("--a-encoder"))),
            "--b-encoder" => encoders[1] = Some(PathBuf::from(val("--b-encoder"))),
            "--name-a" => names[0] = val("--name-a"),
            "--name-b" => names[1] = val("--name-b"),
            "--workers" => o_workers = num("--workers", val("--workers")),
            "--az-sims" => az.sims = num("--az-sims", val("--az-sims")),
            "--az-cpuct" => az.cpuct = num("--az-cpuct", val("--az-cpuct")),
            "--az-fpu" => az.fpu = num("--az-fpu", val("--az-fpu")),
            "--az-keep-looked-at" => az_keep_looked_at = true,
            "--no-immediate-win-guard" => immediate_win_guard = false,
            "--winning-turn-nodes" => winning_turn.max_nodes = num(&a, val(&a)),
            "--winning-turn-depth" => winning_turn.max_depth = num(&a, val(&a)),
            "--a-redeal" => redeals[0] = Some(Redeal::parse(&val("--a-redeal")).unwrap_or_else(|e| fail(&e))),
            "--b-redeal" => redeals[1] = Some(Redeal::parse(&val("--b-redeal")).unwrap_or_else(|e| fail(&e))),
            "--a-redeals" => redeal_counts[0] = num("--a-redeals", val("--a-redeals")),
            "--b-redeals" => redeal_counts[1] = num("--b-redeals", val("--b-redeals")),
            "--a-gumbel" => gumbels[0] = num("--a-gumbel", val("--a-gumbel")),
            "--b-gumbel" => gumbels[1] = num("--b-gumbel", val("--b-gumbel")),
            "--a-sims" => side_sims[0] = Some(num("--a-sims", val("--a-sims"))),
            "--b-sims" => side_sims[1] = Some(num("--b-sims", val("--b-sims"))),
            "--a-mulligan" => mulligans[0] = MulliganMode::parse(&val("--a-mulligan")).unwrap_or_else(|e| fail(&e)),
            "--b-mulligan" => mulligans[1] = MulliganMode::parse(&val("--b-mulligan")).unwrap_or_else(|e| fail(&e)),
            "--a-mulligan-net" => mulligan_nets[0] = Some(PathBuf::from(val("--a-mulligan-net"))),
            "--b-mulligan-net" => mulligan_nets[1] = Some(PathBuf::from(val("--b-mulligan-net"))),
            "--a-value-net" => value_nets[0] = Some(PathBuf::from(val("--a-value-net"))),
            "--b-value-net" => value_nets[1] = Some(PathBuf::from(val("--b-value-net"))),
            "--width" => cfg.width = num("--width", val("--width")),
            "--depth" => cfg.depth = num("--depth", val("--depth")),
            "--lethal-width" => cfg.lethal_width = num("--lethal-width", val("--lethal-width")),
            "--lethal-depth" => cfg.lethal_depth = num("--lethal-depth", val("--lethal-depth")),
            "--quiet-budget" => cfg.quiet_budget = num("--quiet-budget", val("--quiet-budget")),
            "--no-lethal" => cfg.lethal = false,
            "--no-dedupe" => cfg.dedupe = false,
            "--no-quiesce" => cfg.quiesce = false,
            "--samples" => cfg.samples = num("--samples", val("--samples")),
            "--aggregate" => {
                cfg.aggregate = match val("--aggregate").as_str() {
                    "mean" => Aggregate::Mean,
                    "vote" => Aggregate::Vote,
                    v => fail(&format!("--aggregate mean|vote, not {v}")),
                }
            }
            "--keep-looked-at" => cfg.keep_looked_at = true,
            "--hide-all" => cfg.hide_all = true,
            "--max-plies" => max_plies = num("--max-plies", val("--max-plies")),
            "--no-verify" => verify = false,
            "--check" => check = true,
            "--identity" => {
                println!("{}", record::engine_identity());
                std::process::exit(0)
            }
            "-h" | "--help" => {
                println!("{USAGE}");
                std::process::exit(0)
            }
            other => fail(&format!("unknown argument {other}\n{USAGE}")),
        }
    }
    let side = |k: usize| -> SideSpec {
        let label = ["--a", "--b"][k];
        let kind = kinds[k].unwrap_or_else(|| fail(&format!("{label} is required\n{USAGE}")));
        let (enc, net) = (encoders[k].clone().or_else(|| encoder.clone()), nets[k].clone());
        let learned = matches!(kind, Kind::V4 | Kind::Az);
        if learned && (enc.is_none() || net.is_none()) {
            fail(&format!("{label} {kind:?} needs {label}-net and --encoder (or {label}-encoder)"));
        }
        if !learned && nets[k].is_some() {
            fail(&format!("{label}-net is only for a v4 or az side"));
        }
        let name = if names[k].is_empty() { format!("{kind:?}").to_lowercase() } else { names[k].clone() };
        if mulligans[k] != MulliganMode::Keep && kind != Kind::Az {
            fail(&format!("{label}-mulligan is only for an az side"));
        }
        if mulligan_nets[k].is_some() && (kind != Kind::Az || mulligans[k] == MulliganMode::Keep) {
            fail(&format!("{label}-mulligan-net requires an az CardNet side with value mulligans"));
        }
        if value_nets[k].is_some() && kind != Kind::Az {
            fail(&format!("{label}-value-net requires an az CardNet actor"));
        }
        if redeals[k].is_some() && kind != Kind::Az {
            fail(&format!("{label}-redeal is only for an az side"));
        }
        if redeal_counts[k] != 1 && kind != Kind::Az {
            fail(&format!("{label}-redeals is only for an az side"));
        }
        if redeal_counts[k] == 0 {
            fail(&format!("{label}-redeals must be at least 1"));
        }
        if side_sims[k].is_some() && kind != Kind::Az {
            fail(&format!("{label}-sims is only for an az side"));
        }
        if side_sims[k] == Some(0) {
            fail(&format!("{label}-sims must be at least 1"));
        }
        if gumbels[k] != 0 && kind != Kind::Az {
            fail(&format!("{label}-gumbel is only for an az side"));
        }
        let redeal = redeals[k].or(if az_keep_looked_at { Some(Redeal::Legacy { keep_looked_at: true }) } else { None });
        SideSpec { name, kind, encoder: if learned { enc } else { None }, net, mulligan: mulligans[k], mulligan_net: mulligan_nets[k].clone(), value_net: value_nets[k].clone(), redeal, redeals: redeal_counts[k],
                   gumbel: gumbels[k], sims: side_sims[k] }
    };
    let sides = [side(0), side(1)];
    if !check && (tasks.as_os_str().is_empty() || out.as_os_str().is_empty()) {
        fail(USAGE);
    }
    if o_workers == 0 || cfg.samples == 0 || az.sims == 0 {
        fail("--workers, --samples and --az-sims must be at least 1");
    }
    Opts { tasks, out, sides, workers: o_workers, cfg, az, az_keep_looked_at, immediate_win_guard, winning_turn, max_plies, verify, check }
}

// ------------------------------------------------------------------ the players
/// What a worker loaded for one side.
enum Tool {
    V4(V4),
    Standin,
    Random,
    Az(Box<(AzNet, Encoder)>),
    /// A CardNet `az` side: one pilot per process, shared by the workers (crate::cardnet_pilot `load_static`).
    Card(&'static CardNetPilot<'static>, Option<&'static CardNetPilot<'static>>, Option<&'static CardNetPilot<'static>>),
}

fn load(spec: &SideSpec) -> Result<Tool, String> {
    Ok(match spec.kind {
        Kind::V4 => Tool::V4(V4::try_load(spec.encoder.as_ref().expect("checked"), spec.net.as_ref().expect("checked"))?),
        Kind::Standin => Tool::Standin,
        Kind::Random => Tool::Random,
        Kind::Az => {
            let (net_path, enc_path) = (spec.net.as_ref().expect("checked"), spec.encoder.as_ref().expect("checked"));
            if cardnet_pilot::is_cardnet(net_path)? {
                if matches!(spec.redeal, Some(Redeal::Legacy { .. })) {
                    return Err(format!("{}: a CardNet side re-deals by knowledge (known, the default) or oracle, not {}", spec.name,
                                       spec.redeal.map_or("", |r| r.name())));
                }
                let main = cardnet_pilot::load_static(net_path, enc_path)?;
                let delegate = spec.mulligan_net.as_ref().map(|path| {
                    if !cardnet_pilot::is_cardnet(path)? {
                        return Err("a separate mulligan network must be a CardNet".to_string());
                    }
                    cardnet_pilot::load_static(path, enc_path)
                }).transpose()?;
                let critic = spec.value_net.as_ref().map(|path| {
                    if !cardnet_pilot::is_cardnet(path)? { return Err("a separate value network must be a CardNet".to_string()); }
                    cardnet_pilot::load_static(path, enc_path)
                }).transpose()?;
                // Validate before any game starts, with the same public setter
                // used by each per-game pilot.
                let mut checked = AzPilot::card(main, AzConfig::default(), 0);
                checked.set_mulligan_card_net(delegate)?;
                checked.set_value_card_net(critic)?;
                return Ok(Tool::Card(main, delegate, critic));
            }
            if spec.mulligan_net.is_some() {
                return Err("a separate mulligan network currently requires a CardNet main pilot".into());
            }
            if spec.value_net.is_some() {
                return Err("a separate value network requires a CardNet actor".into());
            }
            let enc = Encoder::try_load(enc_path)?;
            let net = AzNet::load(net_path, &enc)?;
            Tool::Az(Box::new((net, enc)))
        }
    })
}

/// A side's identity for the records: its kind, and for v4 the network and encoder files with
/// their sha256 and the feature schema both carry.
fn identity(spec: &SideSpec, tool: &Tool) -> Value {
    match tool {
        Tool::V4(v4) => {
            let enc = spec.encoder.as_ref().expect("checked");
            let mut id = record::scorer_identity("v4", v4.net(), Some(enc)).unwrap_or_else(|e| fail(&e.to_string()));
            id["net_file"] = json!(spec.net.as_ref().map(|p| p.display().to_string()));
            json!({"name": spec.name, "kind": "v4", "scorer": id})
        }
        Tool::Standin => json!({"name": spec.name, "kind": "standin",
                                "scorer": {"kind": "standin", "what": "search::LoreBoardScorer: lore, board and ink differences; NOT a learned score"}}),
        Tool::Random => json!({"name": spec.name, "kind": "random", "scorer": null,
                               "what": "a uniform random choice among the legal moves (Rng::gen_index)"}),
        Tool::Az(b) => {
            let (net, enc) = (&b.0, spec.encoder.as_ref().expect("checked"));
            let file = spec.net.as_ref().expect("checked");
            let bin = net.header["bin"].as_str().map(|s| file.with_file_name(s)).unwrap_or_else(|| file.with_extension("bin"));
            json!({"name": spec.name, "kind": "az", "mulligan": spec.mulligan.name(),
                   "redeal": spec.redeal.unwrap_or_else(|| Redeal::for_net(net)).name(), "redeals": spec.redeals, "gumbel": spec.gumbel, "sims": spec.sims,
                   "scorer": {"kind": "az", "net_file": file.display().to_string(), "net_sha256": sha256_file(file).unwrap_or_default(),
                              "bin_sha256": sha256_file(&bin).unwrap_or_default(), "encoder_file": enc.display().to_string(),
                              "encoder_sha256": sha256_file(enc).unwrap_or_default(), "schema_id": net.schema_id,
                              "moves": net.moves(),
                              "made_by": net.header.get("made_by").cloned().unwrap_or(Value::Null),
                              "what": "az::AzPilot: PUCT search over the policy-value network, most visited move, no noise"}})
        }
        Tool::Card(cp, delegate, critic) => {
            let (enc, file) = (spec.encoder.as_ref().expect("checked"), spec.net.as_ref().expect("checked"));
            let bin = cp.header["bin"].as_str().map(|s| file.with_file_name(s)).unwrap_or_else(|| file.with_extension("bin"));
            let mut id = json!({"name": spec.name, "kind": "az", "mulligan": spec.mulligan.name(),
                   "redeal": spec.redeal.unwrap_or(Redeal::Known).name(), "redeals": spec.redeals, "gumbel": spec.gumbel, "sims": spec.sims,
                   "scorer": {"kind": "cardnet", "net_format": cp.header["format"], "reading": cp.reading(), "net_file": file.display().to_string(),
                              "net_sha256": sha256_file(file).unwrap_or_default(), "bin_sha256": sha256_file(&bin).unwrap_or_default(),
                              "encoder_file": enc.display().to_string(), "encoder_sha256": sha256_file(enc).unwrap_or_default(),
                              "schema_id": cp.encoder().schema_id(), "config": cp.header["config"], "preview": cp.preview,
                              "moves": cp.moves_version(), "graph_sha256": cp.graph_sha256, "tokens_sha256": cardnet_pilot::tokens_sha256(),
                              "made_by": cp.header.get("made_by").cloned().unwrap_or(Value::Null),
                              "generation": cp.header.get("generation").cloned().unwrap_or(Value::Null),
                              "what": "az::AzPilot with a CardNet (crate::cardnet_pilot): PUCT search, each searched copy observed from the mover's side, most visited move, no noise"}});
            if let Some(delegate) = delegate {
                let file = spec.mulligan_net.as_ref().expect("loaded delegate has a file");
                id["mulligan_scorer"] = json!({"kind": "cardnet", "net_file": file.display().to_string(),
                    "net_sha256": sha256_file(file).unwrap_or_default(), "bin_sha256": delegate.header["bin_sha256"],
                    "encoder_sha256": sha256_file(enc).unwrap_or_default(), "rng": "main pilot stream, carried through unchanged",
                    "scope": "value mulligans and their greedy opponent prefixes only; main playing network unchanged"});
            }
            if let Some(critic) = critic {
                let file = spec.value_net.as_ref().expect("loaded critic has a file");
                let binary = critic.header["bin"].as_str().map(|s| file.with_file_name(s)).unwrap_or_else(|| file.with_extension("bin"));
                id["value_scorer"] = json!({"kind": "cardnet", "net_file": file.display().to_string(),
                    "net_sha256": sha256_file(file).unwrap_or_default(), "bin_sha256": sha256_file(&binary).unwrap_or_default(),
                    "encoder_sha256": sha256_file(enc).unwrap_or_default(), "schema_id": critic.encoder().schema_id(),
                    "graph_sha256": critic.graph_sha256, "moves": critic.moves_version(),
                    "scope": "all nonterminal searched-state values; actor policy retained", "extra_hidden_information": false});
            }
            id
        }
    }
}

/// A scorer borrowed for one game.
struct ByRef<'a, S>(&'a S);

impl<S: Scorer> Scorer for ByRef<'_, S> {
    fn value(&self, g: &Game, me: u8) -> f64 {
        self.0.value(g, me)
    }
}

enum Player<'a> {
    Learned(Pilot<ByRef<'a, V4>>),
    Standin(Pilot<LoreBoardScorer>),
    Random(Rng),
    Az(Box<AzPilot<'a>>),
}

impl Player<'_> {
    fn choose(&mut self, g: &Game, me: u8, legal: &[Move]) -> usize {
        // v4 and the stand-in keep their opening hands, as the Python pilots do (planner_guest.rs).
        if matches!(self, Player::Learned(_) | Player::Standin(_)) && legal.len() > 1 && legal.iter().all(|m| matches!(m, Move::Mulligan(_))) {
            return legal.iter().position(|m| *m == Move::Mulligan(0)).unwrap_or(0);
        }
        match self {
            Player::Learned(p) => p.choose(g, me, legal),
            Player::Standin(p) => p.choose(g, me, legal),
            Player::Random(r) => r.gen_index(legal.len()),
            Player::Az(p) => p.choose(g, me, legal),
        }
    }
}

/// Side `side`'s pilot seed for a deal seeded `seed` (see the module notes).
fn pilot_seed(seed: u64, side: usize) -> u64 {
    tasks::mix64((1u64 << 63) | (seed.wrapping_mul(2) & !(1u64 << 63)) | side as u64)
}

fn player<'a>(tool: &'a Tool, cfg: &PlannerConfig, az: &AzConfig, redeal: Option<Redeal>, redeals: usize, gumbel: usize,
              sims: Option<usize>, mulligan: MulliganMode, seed: u64) -> Player<'a> {
    match tool {
        Tool::Az(b) => {
            let mut p = AzPilot::new(&b.0, &b.1, AzConfig { gumbel_m: gumbel, sims: sims.unwrap_or(az.sims), ..*az }, seed);
            p.mulligan = mulligan;
            p.redeals = redeals;
            if let Some(r) = redeal {
                p.redeal = r;
            }
            Player::Az(Box::new(p))
        }
        Tool::Card(cp, delegate, critic) => {
            let mut p = AzPilot::card(cp, AzConfig { gumbel_m: gumbel, sims: sims.unwrap_or(az.sims), ..*az }, seed);
            p.mulligan = mulligan;
            p.set_mulligan_card_net(*delegate).expect("delegate validated before games");
            p.set_value_card_net(*critic).expect("critic validated before games");
            p.redeals = redeals;
            if let Some(r) = redeal {
                p.redeal = r;
            }
            Player::Az(Box::new(p))
        }
        Tool::V4(v4) => Player::Learned(Pilot::new(PlannerConfig { seed, ..*cfg }, ByRef(v4))),
        Tool::Standin => Player::Standin(Pilot::new(PlannerConfig { seed, ..*cfg }, LoreBoardScorer)),
        Tool::Random => Player::Random(Rng::new(seed)),
    }
}

fn settings_json(o: &Opts) -> Value {
    let c = &o.cfg;
    json!({"kind": "search::Pilot (v4 and standin sides; one PlannerConfig for both)", "width": c.width, "depth": c.depth,
           "lethal": c.lethal, "dedupe": c.dedupe, "quiesce": c.quiesce, "lethal_width": c.lethal_width,
           "lethal_depth": c.lethal_depth, "quiet_budget": c.quiet_budget, "samples": c.samples,
           "aggregate": format!("{:?}", c.aggregate).to_lowercase(), "keep_looked_at": c.keep_looked_at,
           "hide_all": c.hide_all, "max_plies": o.max_plies,
           "az": {"sims": o.az.sims, "cpuct": o.az.cpuct, "fpu": o.az.fpu, "noise": false, "move": "most visited",
                  "keep_looked_at": o.az_keep_looked_at,
                  "immediate_win_guard":{"enabled":o.immediate_win_guard,"version":"certified-winning-turn/2",
                      "max_nodes":o.winning_turn.max_nodes,"max_depth":o.winning_turn.max_depth}}})
}

// ------------------------------------------------------------------ one game
#[derive(Clone, Debug)]
struct GameResult {
    game: u64,
    status: String,
    winner_side: Option<usize>,
    a_seat: u8,
    starting: u8,
    plies: u64,
    seconds: f64,
    verified: Option<Result<(), String>>,
    error: Option<String>,
}

fn starting_of(t: &Task) -> u8 {
    match &t.setup {
        Setup::Dealt { starting, .. } => *starting,
        Setup::Begin { .. } => 0,
    }
}

#[allow(clippy::too_many_arguments)]
fn base_record(t: &Task, a_seat: u8, db: &CardDb, sides: &[Value; 2], settings: &Value, forbid: Option<&Forbid>) -> Value {
    let names = |d: &Vec<u16>| -> Vec<String> { d.iter().map(|&c| db.cards[c as usize].full_name.clone()).collect() };
    let seats = if a_seat == 0 { ["a", "b"] } else { ["b", "a"] };
    let forbid = forbid.map(|f| f.cards.iter().map(|&c| json!({"seat": f.seat, "card": db.cards[c as usize].full_name})).collect::<Vec<_>>());
    json!({
        "forbid": forbid,
        "format": FORMAT,
        "engine": record::engine_identity(),
        "game": t.game * 2 + u64::from(a_seat), "pair": t.pair, "start": t.start, "seed": t.seed,
        "task_game": t.game, "a_seat": a_seat, "seats": seats,
        "pilot_seeds": {"a": pilot_seed(t.seed, 0), "b": pilot_seed(t.seed, 1)},
        "sides": {"a": sides[0], "b": sides[1]}, "settings": settings,
        "decks": [names(&t.decks[0]), names(&t.decks[1])], "deck_ids": [t.decks[0], t.decks[1]],
        "deck_kinds": [t.deck_kinds[0], t.deck_kinds[1]],
        "setup": t.setup.to_json(db, t.seed), "opening": t.setup.opening_name(), "starting_player": starting_of(t),
    })
}

/// Plays task `t` with side A in seat `a_seat`; `moves` and `peak` (the most permanent slots in use
/// so far) are kept outside so a panic leaves what came before it. Returns the record line and how
/// it went.
#[allow(clippy::too_many_arguments)]
fn play(t: &Task, a_seat: u8, o: &Opts, db: &Arc<CardDb>, tools: &[Tool; 2], sides: &[Value; 2], settings: &Value,
        forbid: Option<&Forbid>, moves: &std::cell::RefCell<Vec<u16>>, peak: &Cell<usize>, at: &Cell<&'static str>)
        -> (String, GameResult) {
    let started = Instant::now();
    at.set("setup");
    let mut g = t.setup.deal(db.clone(), &t.decks, t.seed);
    peak.set(g.usage_slots_in_use());
    // Seat s is played by side (s == a_seat ? A : B).
    let side_of = |seat: u8| if seat == a_seat { 0usize } else { 1 };
    let mut players = [0u8, 1].map(|seat| {
        let side = side_of(seat);
        player(&tools[side], &o.cfg, &o.az, o.sides[side].redeal, o.sides[side].redeals, o.sides[side].gumbel, o.sides[side].sims, o.sides[side].mulligan, pilot_seed(t.seed, side))
    });
    for p in &mut players {
        if let Player::Az(p) = p {
            p.immediate_win_guard = o.immediate_win_guard;
            p.winning_turn_config = o.winning_turn;
        }
    }
    if let Some(f) = forbid {
        if let Player::Az(p) = &mut players[f.seat as usize] {
            p.set_forbid(Some(f.clone()));
        }
    }
    let mut refused = 0u64;
    moves.borrow_mut().clear();
    while g.outcome() == Outcome::Ongoing && moves.borrow().len() < o.max_plies {
        let legal = g.legal();
        let full = legal.as_slice();
        let me = g.to_move();
        // a refused card use: the seat's pilot is offered the other moves; the record keeps the full list's index
        let kept = forbid.and_then(|f| f.filter(&g, full));
        refused += u64::from(kept.is_some());
        let offered = kept.as_deref().unwrap_or(full);
        at.set("choose");
        let i = players[me as usize].choose(&g, me, offered);
        at.set("apply");
        let mv = *offered.get(i).unwrap_or_else(|| panic!("a player chose move {i} of {}", offered.len()));
        let i = full.iter().position(|m| *m == mv).expect("an offered move is legal");
        g.apply(mv);
        moves.borrow_mut().push(u16::try_from(i).expect("move index fits u16"));
        peak.set(peak.get().max(g.usage_slots_in_use()));
    }
    at.set("finish");
    let (outcome, winner, status) = match g.outcome() {
        Outcome::Win(w) => ("win", Some(w), "completed"),
        Outcome::Draw => ("draw", None, "draw"),
        Outcome::Ongoing => ("ongoing", None, "ply_limit"),
    };
    let winner_side = winner.map(side_of);
    let mut v = base_record(t, a_seat, db, sides, settings, forbid);
    if forbid.is_some() {
        v["forbid_refused_decisions"] = json!(refused);
    }
    let mv = moves.borrow().clone();
    v["status"] = json!(status);
    v["outcome"] = json!(outcome);
    v["winner"] = json!(winner);
    v["winner_side"] = json!(winner_side.map(|s| ["a", "b"][s]));
    v["turns"] = g.summary()["turn"].clone();
    v["rounds"] = json!(g.turn());
    v["plies"] = json!(mv.len());
    v["peak_slots"] = json!(peak.get());
    v["seconds"] = json!(started.elapsed().as_secs_f64());
    let verified = o.verify.then(|| {
        at.set("verify");
        verify(t, &mv, db, winner, v["turns"].as_u64().unwrap_or(0))
    });
    v["verified"] = match &verified {
        None => Value::Null,
        Some(Ok(())) => json!(true),
        Some(Err(e)) => json!({"failed": e}),
    };
    v["moves"] = json!(mv);
    let r = GameResult {
        game: t.game * 2 + u64::from(a_seat),
        status: status.into(),
        winner_side,
        a_seat,
        starting: g.starting_player(),
        plies: mv.len() as u64,
        seconds: started.elapsed().as_secs_f64(),
        verified,
        error: None,
    };
    (v.to_string(), r)
}

/// Replays the deal and the moves: the same winner and turn count.
fn verify(t: &Task, moves: &[u16], db: &Arc<CardDb>, winner: Option<u8>, turns: u64) -> Result<(), String> {
    let parsed = ParsedGame {
        seed: t.seed,
        setup: t.setup.clone(),
        decks: t.decks.clone(),
        deck_names: [0, 1].map(|k| t.decks[k].iter().map(|&c| db.cards[c as usize].full_name.clone()).collect()),
        moves: moves.to_vec(),
        winner,
        status: String::new(),
        turns,
        rows: Vec::new(),
        schema_id: None,
        json: Value::Null,
    };
    let last = record::replay(db.clone(), &parsed, |_, _, _, _| {})?;
    let w = match last.outcome() {
        Outcome::Win(w) => Some(w),
        _ => None,
    };
    if w != winner || last.summary()["turn"].as_u64().unwrap_or(0) != turns {
        return Err(format!("replay ends with winner {w:?} turn {}, the game had {winner:?} turn {turns}", last.summary()["turn"]));
    }
    Ok(())
}

/// Each task's `forbid` (module notes), in the order of `tasks`: one seat, cards by full name.
fn read_forbids(path: &std::path::Path, tasks: &[Task], db: &CardDb) -> Result<Vec<Option<Forbid>>, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut by_game = std::collections::HashMap::new();
    for line in text.lines().filter(|l| l.contains("\"forbid\"")) {
        let v: Value = serde_json::from_str(line).map_err(|e| e.to_string())?;
        let Some(list) = v["forbid"].as_array() else { continue };
        let game = v["game"].as_u64().ok_or("a task without a game id")?;
        let mut f = Forbid::default();
        for (k, x) in list.iter().enumerate() {
            let seat = x["seat"].as_u64().filter(|&s| s <= 1).ok_or_else(|| format!("game {game}: forbid seat is 0 or 1"))? as u8;
            let name = x["card"].as_str().ok_or_else(|| format!("game {game}: forbid card is a full name"))?;
            let card = db.get(name).ok_or_else(|| format!("game {game}: forbid card {name:?} is not in this build"))?;
            if k > 0 && seat != f.seat {
                return Err(format!("game {game}: a task's forbid names one seat"));
            }
            f.seat = seat;
            f.cards.push(card);
        }
        if !f.cards.is_empty() {
            by_game.insert(game, f);
        }
    }
    Ok(tasks.iter().map(|t| by_game.remove(&t.game)).collect())
}

fn panic_message(p: &(dyn std::any::Any + Send)) -> String {
    p.downcast_ref::<String>().cloned().or_else(|| p.downcast_ref::<&str>().map(|s| s.to_string())).unwrap_or_else(|| "a panic without a message".into())
}

// ------------------------------------------------------------------ workers
enum Event {
    Played { slot: usize, result: Box<GameResult> },
    Panicked { slot: usize, line: String, result: Box<GameResult> },
    Finished { slot: usize },
}

struct Shared {
    jobs: Vec<(usize, u8)>,
    tasks: Vec<Task>,
    /// Each task's refused card use (its `forbid`), if any.
    forbids: Vec<Option<Forbid>>,
    next: AtomicUsize,
    opts: Opts,
    db: Arc<CardDb>,
    sides: [Value; 2],
    settings: Value,
}

fn worker_file(o: &Opts, slot: usize) -> PathBuf {
    o.out.join(format!("eval-{slot:02}.jsonl"))
}

fn worker(slot: usize, shared: Arc<Shared>, tx: mpsc::Sender<Event>) {
    let o = &shared.opts;
    let mut writer = RecordWriter::append(worker_file(o, slot)).unwrap_or_else(|e| fail(&format!("worker {slot}: {e}")));
    let tools = [load(&o.sides[0]), load(&o.sides[1])].map(|t| t.unwrap_or_else(|e| fail(&e)));
    loop {
        let i = shared.next.fetch_add(1, Ordering::SeqCst);
        if i >= shared.jobs.len() {
            let _ = tx.send(Event::Finished { slot });
            return;
        }
        let (ti, a_seat) = shared.jobs[i];
        let t = &shared.tasks[ti];
        let moves = std::cell::RefCell::new(Vec::new());
        let peak = Cell::new(0usize);
        let at: Cell<&'static str> = Cell::new("start");
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            play(t, a_seat, o, &shared.db, &tools, &shared.sides, &shared.settings, shared.forbids[ti].as_ref(), &moves, &peak, &at)
        }));
        match result {
            Ok((line, r)) => {
                writer.write_line(&line).unwrap_or_else(|e| fail(&format!("worker {slot}: {e}")));
                let _ = tx.send(Event::Played { slot, result: Box::new(r) });
            }
            Err(payload) => {
                // Not one more engine call on this thread: record the error and end the thread.
                let message = panic_message(payload.as_ref());
                let mv = moves.borrow().clone();
                let mut v = base_record(t, a_seat, &shared.db, &shared.sides, &shared.settings, shared.forbids[ti].as_ref());
                v["status"] = json!("error");
                v["outcome"] = json!("error");
                v["winner"] = Value::Null;
                v["winner_side"] = Value::Null;
                v["plies"] = json!(mv.len());
                v["peak_slots"] = json!(peak.get());
                v["moves"] = json!(mv);
                v["error"] = json!({"message": message, "phase": at.get(), "ply": mv.len()});
                let r = GameResult {
                    game: t.game * 2 + u64::from(a_seat),
                    status: "error".into(),
                    winner_side: None,
                    a_seat,
                    starting: starting_of(t),
                    plies: mv.len() as u64,
                    seconds: 0.0,
                    verified: None,
                    error: Some(format!("{}: {message}", at.get())),
                };
                drop(writer);
                let _ = tx.send(Event::Panicked { slot, line: v.to_string(), result: Box::new(r) });
                return;
            }
        }
    }
}

fn spawn(slot: usize, shared: &Arc<Shared>, tx: &mpsc::Sender<Event>) -> std::thread::JoinHandle<()> {
    let (shared, tx) = (shared.clone(), tx.clone());
    std::thread::Builder::new()
        .name(format!("eval-{slot:02}"))
        .spawn(move || worker(slot, shared, tx))
        .unwrap_or_else(|e| fail(&format!("starting worker {slot}: {e}")))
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
    // Load both sides once here, so a missing file or a schema mismatch fails before any game.
    let tools = [load(&o.sides[0]), load(&o.sides[1])].map(|t| t.unwrap_or_else(|e| fail(&e)));
    let sides = [identity(&o.sides[0], &tools[0]), identity(&o.sides[1], &tools[1])];
    drop(tools);
    if o.check {
        println!("{}", json!({"a": sides[0], "b": sides[1], "engine": record::engine_identity(), "settings": settings_json(&o)}));
        return;
    }
    let db = db();
    let tasks = read_tasks(&o.tasks, &db).unwrap_or_else(|e| fail(&e));
    if tasks.is_empty() {
        fail("no games to play");
    }
    let forbids = read_forbids(&o.tasks, &tasks, &db).unwrap_or_else(|e| fail(&e));
    let unimplemented: Vec<&String> = tasks.iter().flat_map(|t| &t.unimplemented).collect();
    if !unimplemented.is_empty() {
        fail(&format!("the tasks hold cards this engine has not implemented: {unimplemented:?}"));
    }
    let taken = std::fs::read_dir(&o.out).map(|mut d| d.next().is_some()).unwrap_or(false);
    if taken {
        fail(&format!("{} is not empty; evaluations are written to a new folder", o.out.display()));
    }
    std::fs::create_dir_all(&o.out).unwrap_or_else(|e| fail(&format!("{}: {e}", o.out.display())));
    std::fs::write(
        o.out.join(EVAL_ONLY),
        "Evaluation games (bin eval_games). They never train a network: planner/valuenet.py and \
         planner/rust_selfplay_data.py refuse this folder.\n",
    )
    .unwrap_or_else(|e| fail(&e.to_string()));
    let settings = settings_json(&o);
    let jobs: Vec<(usize, u8)> = (0..tasks.len()).flat_map(|i| [(i, 0u8), (i, 1u8)]).collect();
    let n = jobs.len();
    let workers = o.workers.min(n);
    let run = json!({
        "format": "lorcana-rust-eval-run/1",
        "eval_only": true,
        "tasks": o.tasks.display().to_string(),
        "tasks_sha256": sha256_file(&o.tasks).unwrap_or_default(),
        "deals": tasks.iter().map(|t| t.pair).collect::<std::collections::BTreeSet<_>>().len(),
        "games": n,
        "design": "every task played twice: side A in seat 0, then in seat 1; with bin fixed_tasks' two tasks per deal (start 0 and 1), 4 games per deal",
        "sides": {"a": sides[0], "b": sides[1]},
        "settings": settings,
        "identical_search_settings": true,
        "pilot_seeds": "side A: mix64(2^63 + 2 * seed), side B: mix64(2^63 + 2 * seed + 1)",
        "verify": o.verify,
        "tasks_with_forbid": forbids.iter().filter(|f| f.is_some()).count(),
        "workers": workers,
        "engine": record::engine_identity(),
        "command": std::env::args().collect::<Vec<_>>(),
    });
    std::fs::write(o.out.join("run.json"), serde_json::to_string_pretty(&run).unwrap() + "\n").unwrap_or_else(|e| fail(&e.to_string()));
    println!(
        "eval_games: {n} games ({} tasks), A {} vs B {}, {workers} worker(s), width {} depth {}, engine {}{}",
        tasks.len(),
        o.sides[0].name,
        o.sides[1].name,
        o.cfg.width,
        o.cfg.depth,
        &record::ENGINE_COMMIT[..record::ENGINE_COMMIT.len().min(12)],
        if record::ENGINE_DIRTY == "true" { " (dirty)" } else { "" }
    );
    let shared = Arc::new(Shared { jobs, tasks, forbids, next: AtomicUsize::new(0), opts: o.clone(), db, sides, settings });
    let (tx, rx) = mpsc::channel();
    let t0 = Instant::now();
    let mut handles: Vec<Option<std::thread::JoinHandle<()>>> = (0..workers).map(|s| Some(spawn(s, &shared, &tx))).collect();
    let (mut live, mut replaced) = (workers, 0usize);
    let mut results: Vec<GameResult> = Vec::with_capacity(n);
    let mut per_worker = vec![0usize; workers];
    let every = (n / 10).max(1);
    while live > 0 {
        match rx.recv().expect("a worker is still running") {
            Event::Played { slot, result } => {
                per_worker[slot] += 1;
                results.push(*result);
                if results.len() % every == 0 {
                    println!("  {}/{n} games  [{:.0} games/hour]", results.len(), rate(results.len() as f64 * 3600.0, t0.elapsed().as_secs_f64()));
                }
            }
            Event::Panicked { slot, line, result } => {
                if let Some(h) = handles[slot].take() {
                    let _ = h.join();
                }
                let mut w = RecordWriter::append(worker_file(&o, slot)).unwrap_or_else(|e| fail(&e.to_string()));
                w.write_line(&line).unwrap_or_else(|e| fail(&e.to_string()));
                eprintln!("eval_games: game {} ERROR {}", result.game, result.error.as_deref().unwrap_or(""));
                per_worker[slot] += 1;
                results.push(*result);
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
    let count = |f: &dyn Fn(&GameResult) -> bool| results.iter().filter(|r| f(r)).count();
    let wins = [count(&|r| r.winner_side == Some(0)), count(&|r| r.winner_side == Some(1))];
    let draws = count(&|r| r.status == "draw");
    let errors = count(&|r| r.status == "error");
    let unfinished = count(&|r| r.status == "ply_limit");
    let decided = (wins[0] + wins[1] + draws) as f64;
    let verify_failed: Vec<Value> = results
        .iter()
        .filter_map(|r| match &r.verified {
            Some(Err(e)) => Some(json!({"game": r.game, "why": e})),
            _ => None,
        })
        .collect();
    let summary = json!({
        "format": "lorcana-rust-eval-summary/1",
        "eval_only": true,
        "games": results.len(),
        "a": shared.opts.sides[0].name, "b": shared.opts.sides[1].name,
        "wins": {"a": wins[0], "b": wins[1]},
        "draws": draws, "errors": errors, "unfinished": unfinished,
        "a_score": if decided > 0.0 { (wins[0] as f64 + 0.5 * draws as f64) / decided } else { f64::NAN },
        "a_wins_by_seat": [count(&|r| r.winner_side == Some(0) && r.a_seat == 0), count(&|r| r.winner_side == Some(0) && r.a_seat == 1)],
        "starter_wins": count(&|r| r.winner_side.is_some() && (r.winner_side == Some(0)) == (r.a_seat == r.starting)),
        "replaced_workers": replaced,
        "games_per_worker": per_worker,
        "wall_seconds": wall,
        "games_per_hour": rate(results.len() as f64 * 3600.0, wall),
        "per_worker_second": {"games_per_hour": rate(results.len() as f64 * 3600.0, results.iter().map(|r| r.seconds).sum::<f64>())},
        "mean_plies": if results.is_empty() { 0.0 } else { results.iter().map(|r| r.plies as f64).sum::<f64>() / results.len() as f64 },
        "verify": {"checked": count(&|r| r.verified.is_some()), "failed": verify_failed},
        "definitions": {"a_score": "(A wins + draws / 2) / (games won, lost or drawn); errors and unfinished games excluded",
                        "starter_wins": "games won by the side that took the first turn"},
        "engine": record::engine_identity(),
        "run": "run.json",
    });
    std::fs::write(o.out.join("summary.json"), serde_json::to_string_pretty(&summary).unwrap() + "\n").unwrap_or_else(|e| fail(&e.to_string()));
    println!(
        "done: {} games in {wall:.1}s ({:.0} games/hour): A {} {} - {} B {}, {draws} draws, {errors} errors, {unfinished} unfinished; replay {}",
        results.len(),
        rate(results.len() as f64 * 3600.0, wall),
        shared.opts.sides[0].name,
        wins[0],
        wins[1],
        shared.opts.sides[1].name,
        if verify_failed.is_empty() { "ok" } else { "FAILED" }
    );
    if !verify_failed.is_empty() {
        std::process::exit(1);
    }
}
