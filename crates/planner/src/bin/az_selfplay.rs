//! AlphaZero-style self-play (az.rs): both seats are the same network with its PUCT search, and
//! every searched decision is recorded for training (planner/az_train.py).
//!
//! ```text
//! az_selfplay --tasks TASKS.jsonl --out DIR --net NET.json --encoder ENC.json [--workers N]
//!             [--sims S] [--fast-sims F --full-prob P] [--cpuct C] [--fpu F] [--alpha A] [--eps E] [--temp-moves T]
//!             [--redeal legacy|keep|known] [--redeals K] [--gumbel M] [--keep-looked-at] [--mulligan keep|value|value:S,F,N]
//!             [--value-net CARDNET.json] [--mulligan-net CARDNET.json] [--check]
//! The optional value network supplies every nonterminal main-search value;
//! the optional opening network supplies value mulligans and their prefixes.
//! Both require compatible CardNets, checked before games. With neither flag,
//! the historical policy/value and RNG path is unchanged. Composition hashes
//! are written to run.json, summary.json and game records when either is used.
//!             [--max-plies M] [--limit G] [--no-verify] [--made-by TEXT] [--combo-links FILE --combo-force P [--combo-kinds K,..]]
//!             [--timing] [--winning-turn-nodes N --winning-turn-depth D] [--no-immediate-win-guard]
//! az_selfplay --identity
//! ```
//!
//! `--redeal`: how the pilots re-deal what their player can't see (az::Redeal). The default is the network's: `known`
//! (Game::redeal_known, perfect memory; positions and move codes recorded from the searched copy) for move features
//! version 2, `legacy` (Game::search_redeal_with, the real game recorded) for version 1. `--keep-looked-at` is
//! `--redeal keep`. `--mulligan`: how the pilots answer the mulligan decisions of tasks with `"opening": "mulligan"`
//! (az::MulliganMode; `keep` by default). Mulligan decisions are never recorded.
//!
//! Each task (one deal and its starting seat) is played once. Seat s's pilot is seeded
//! `tasks::mix64(2^62 + 2 * seed + s)`. Exploration: Dirichlet noise (`--alpha`, `--eps`) at every
//! root, and the first `--temp-moves` searched decisions of each seat draw their move in
//! proportion to the visits; later ones take the most visited. With `--fast-sims F`, playout cap
//! randomization (az::AzPilot): a full search (`--sims`, noise, recorded) with probability
//! `--full-prob`, otherwise a fast one (F simulations, no noise, not recorded).
//!
//! `--combo-links FILE --combo-force P`: forced combo practice (planner::combo). A game is forced with probability P
//! (combo::game_forced, from its seed). In a forced game, both seats play a known link's line whenever one is available
//! (fire, replay a bounced consumer, set up a consumer); every decision is still searched and recorded as before, so
//! only the move played changes, never a training target. Each game line gets `combo`: forced or not, and the counts.
//! `--combo-kinds K1,K2` (Nov 23, 2026; docs/CARDNET.md 8, Stage P) lets only the games with a deck of one of those
//! `deck_kinds` be forced (with P of them forced, by seed); without it every game may be.
//!
//! # Output (per worker NN)
//!
//! * `games-NN.jsonl`: one line per game (`lorcana-az-game/1`): ids, deck ids, winner, status,
//!   plies, decisions, seconds, replay check, and the moves (indices into `Game::legal`).
//! * `dec-NN.bin`: one 32-byte little-endian record per searched decision of a finished game:
//!   game u64, ply u32, mover u8, z i8 (+1 the mover won, -1 lost, 0 draw), moves u16 (recorded),
//!   nnz u16 (position values), legal u16, root value f32 (the search's, mover's side), visits u32
//!   (all root visits), 4 bytes zero.
//! * `pos-NN.bin`: each decision's position (az::Search's encoder, mover's side) as its nonzero
//!   values: nnz pairs of (index u16, value f16 bits).
//! * `mov-NN.bin`: each decision's recorded moves, most visited first (az::MoveCode), in the record of
//!   the network's move-feature version (`run.json` `"moves"`, absent = 1):
//!   - version 1, 10 bytes each: kind u8, flag u8, extra u8, 0 u8, source card row i16, target card
//!     row i16, visits u16;
//!   - version 2, 24 bytes each: kind u8, flag u8, extra u8, ctx u8, src i16, dst i16, pick i16,
//!     about i16, aux i16, damage u8, willpower u8, tflags u8, nval u8, zone u8, 0 u8, visits u16,
//!     0 u16 (every field of az::MoveCode, little-endian);
//!   - versions 3, 4 and 5: az::move_record (24, 56 and 80 bytes; run.json `records.mov` spells each out). Version 5
//!     is version 4's 56 bytes, the 22 effect-preview fields (i8, lorcana_engine::PREVIEW_NAMES order), 2 zero bytes;
//!     its previews are made on the searched copy (az::move_codes, az::previews_from_copy), never on the real game.
//!
//! A game that ends at the ply limit or in an error writes its game line only. `run.json` holds
//! the settings and identities; `summary.json` the totals.
//!
//! # A CardNet (Nov 23, 2026)
//!
//! `--net` may be a CardNet file (docs/CARDNET.md; its header's format is "lorcana-cardnet/3" or /2, crate::cardnet_pilot):
//! the same games, seeds, search, playout cap, mulligans and forced practice, with the CardNet observing each searched
//! copy (`Game::redeal_known_tracked`, carrying the mover's knowledge; `--redeal known` or `oracle` only) from the
//! mover's side. `--encoder` is the observer's (the champion's numbers and the move codes' card rows). The pilot is
//! loaded once and shared by the workers. Instead of dec/pos/mov, each worker writes:
//! * `obs-NN.cnr`: crate::cardnet::record (`lorcana-cardnet-records/6`, complete public effects), one record per searched decision of a finished
//!   game, in the game's order: the observation and the recorded moves as the network reads them (most visited first,
//!   at most az::MAX_RECORDED_MOVES), the visits, the search's root value, the result `z` for the mover (filled at the
//!   end), `played` (the index among the recorded moves of the move actually played, or NO_MOVE) and `origin` (1,
//!   assisted, when forced practice chose the move played, else 0; the policy target is still the search's visits, the
//!   value target the result).
//! The game lines add `assisted` (recorded decisions whose move forced practice chose). run.json's format is
//! `lorcana-cardnet-selfplay/1` and it holds the network's format and configuration, the card token table's sha256
//! and graph sha256, and the observer's sizes (scalars, entity numbers, zones, move numbers).
//!
//! `--timing` (either network) times every decision with two or more moves and the network calls (crate::az
//! `EvalTiming`: the position or observation, the moves, the network) and adds a `timing` block to summary.json; it
//! changes no game.
use std::io::{BufWriter, Write};
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{mpsc, Arc};
use std::time::Instant;

use lorcana_engine::{db, CardDb, Outcome};
use lorcana_planner::combo;
use lorcana_planner::az::{f16_bits, move_record, AzConfig, AzNet, AzPilot, Decision, EvalTiming, MulliganMode, PilotNet, Redeal, MOVES_V2,
                          MOVES_V3, MOVES_V4, MOVES_V5};
use lorcana_planner::cardnet::obs::N_SCALARS;
use lorcana_planner::cardnet::record as cnrecord;
use lorcana_planner::cardnet::{ENTITY_DYN, MOVE_CARDS, N_ZONES};
use lorcana_planner::cardnet_pilot::{self, CardDecision, CardNetPilot};
use lorcana_planner::encode::Encoder;
use lorcana_planner::net::sha256_file;
use lorcana_planner::record::{self, ParsedGame};
use lorcana_planner::tasks::{self, read_tasks, Task};
use serde_json::{json, Value};

const USAGE: &str = "az_selfplay --tasks TASKS.jsonl --out DIR --net NET.json --encoder ENC.json [--workers N] \
[--sims S] [--fast-sims F --full-prob P] [--cpuct C] [--fpu F] [--alpha A] [--eps E] [--temp-moves T] \
[--redeal legacy|keep|known] [--redeals K] [--gumbel M] [--keep-looked-at] [--mulligan keep|value|value:S,F,N] [--max-plies M] \
[--value-net CARDNET.json] [--mulligan-net CARDNET.json] [--all-card-actions] [--check] \
[--limit G] [--no-verify] [--made-by TEXT] [--combo-links FILE --combo-force P [--combo-kinds K,..]] [--timing] [--winning-turn-nodes N --winning-turn-depth D] [--no-immediate-win-guard] | --identity";
pub const GAME_FORMAT: &str = "lorcana-az-game/1";
pub const DATA_FORMAT: &str = "lorcana-az-selfplay/1";
/// run.json's format for a CardNet's self-play (obs-NN.cnr records instead of dec/pos/mov).
pub const CARD_DATA_FORMAT: &str = "lorcana-cardnet-selfplay/1";


fn fail(msg: &str) -> ! {
    eprintln!("az_selfplay: {msg}");
    std::process::exit(2)
}

#[derive(Clone, Debug)]
struct Opts {
    tasks: PathBuf,
    out: PathBuf,
    net: PathBuf,
    encoder: PathBuf,
    value_net: Option<PathBuf>,
    mulligan_net: Option<PathBuf>,
    check: bool,
    all_card_actions: bool,
    workers: usize,
    cfg: AzConfig,
    fast_sims: usize,
    full_prob: f32,
    temp_moves: usize,
    /// None: the network's default (az::Redeal::for_net).
    redeal: Option<Redeal>,
    /// Re-deals per searched decision (az::AzPilot::redeals; 1 = as before).
    redeals: usize,
    mulligan: MulliganMode,
    max_plies: usize,
    limit: usize,
    verify: bool,
    made_by: String,
    /// Forced combo practice (planner::combo): the links file and the share of forced games.
    combo_links: Option<PathBuf>,
    combo_force: f64,
    /// Only games with a deck of these kinds may be forced (empty: every game).
    combo_kinds: Vec<String>,
    /// Time the decisions and network calls (summary.json `timing`).
    timing: bool,
    immediate_win_guard: bool,
    winning_turn: lorcana_planner::winning_turn::WinningTurnConfig,
}

fn parse_args() -> Opts {
    let cores = std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4);
    let mut o = Opts {
        tasks: PathBuf::new(),
        out: PathBuf::new(),
        net: PathBuf::new(),
        encoder: PathBuf::new(),
        value_net: None,
        mulligan_net: None,
        check: false,
        all_card_actions: false,
        workers: cores.saturating_sub(2).max(1),
        cfg: AzConfig::default(),
        fast_sims: 0,
        full_prob: 1.0,
        temp_moves: 15,
        redeal: None,
        redeals: 1,
        mulligan: MulliganMode::Keep,
        max_plies: 3000,
        limit: usize::MAX,
        verify: true,
        made_by: String::new(),
        combo_links: None,
        combo_force: 0.0,
        combo_kinds: Vec::new(),
        timing: false,
        immediate_win_guard: true,
        winning_turn: lorcana_planner::winning_turn::WinningTurnConfig::default(),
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
            "--net" => o.net = PathBuf::from(val("--net")),
            "--encoder" => o.encoder = PathBuf::from(val("--encoder")),
            "--value-net" => o.value_net = Some(PathBuf::from(val("--value-net"))),
            "--mulligan-net" => o.mulligan_net = Some(PathBuf::from(val("--mulligan-net"))),
            "--check" => o.check = true,
            "--all-card-actions" => o.all_card_actions = true,
            "--workers" => o.workers = num("--workers", val("--workers")),
            "--sims" => o.cfg.sims = num("--sims", val("--sims")),
            "--fast-sims" => o.fast_sims = num("--fast-sims", val("--fast-sims")),
            "--full-prob" => o.full_prob = num("--full-prob", val("--full-prob")),
            "--cpuct" => o.cfg.cpuct = num("--cpuct", val("--cpuct")),
            "--fpu" => o.cfg.fpu = num("--fpu", val("--fpu")),
            "--alpha" => o.cfg.dirichlet_alpha = num("--alpha", val("--alpha")),
            "--eps" => o.cfg.dirichlet_eps = num("--eps", val("--eps")),
            "--temp-moves" => o.temp_moves = num("--temp-moves", val("--temp-moves")),
            "--keep-looked-at" => o.redeal = Some(Redeal::Legacy { keep_looked_at: true }),
            "--redeal" => o.redeal = Some(Redeal::parse(&val("--redeal")).unwrap_or_else(|e| fail(&e))),
            "--redeals" => o.redeals = num("--redeals", val("--redeals")),
            "--gumbel" => o.cfg.gumbel_m = num("--gumbel", val("--gumbel")),
            "--mulligan" => o.mulligan = MulliganMode::parse(&val("--mulligan")).unwrap_or_else(|e| fail(&e)),
            "--max-plies" => o.max_plies = num("--max-plies", val("--max-plies")),
            "--limit" => o.limit = num("--limit", val("--limit")),
            "--no-verify" => o.verify = false,
            "--made-by" => o.made_by = val("--made-by"),
            "--combo-links" => o.combo_links = Some(PathBuf::from(val("--combo-links"))),
            "--combo-force" => o.combo_force = num("--combo-force", val("--combo-force")),
            "--combo-kinds" => o.combo_kinds = val("--combo-kinds").split(',').map(|k| k.trim().to_string()).filter(|k| !k.is_empty()).collect(),
            "--timing" => o.timing = true,
            "--no-immediate-win-guard" => o.immediate_win_guard = false,
            "--winning-turn-nodes" => o.winning_turn.max_nodes = num(&a, val(&a)),
            "--winning-turn-depth" => o.winning_turn.max_depth = num(&a, val(&a)),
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
    if [&o.tasks, &o.out, &o.net, &o.encoder].iter().any(|p| p.as_os_str().is_empty()) {
        fail(USAGE);
    }
    if o.workers == 0 || o.cfg.sims == 0 {
        fail("--workers and --sims must be at least 1");
    }
    if !(0.0..=1.0).contains(&o.combo_force) || (o.combo_force > 0.0 && o.combo_links.is_none()) {
        fail("--combo-force P needs 0 <= P <= 1, and --combo-links FILE when P > 0");
    }
    if o.mulligan_net.is_some() && o.mulligan == MulliganMode::Keep {
        fail("--mulligan-net requires value mulligans");
    }
    o
}

fn pilot_seed(seed: u64, seat: u8) -> u64 {
    tasks::mix64((1u64 << 62) | (seed.wrapping_mul(2) & !(3u64 << 62)) | u64::from(seat))
}

/// One worker's decision records: an AzNet's positions, codes and visits (dec, pos, mov, in the record of the network's
/// move-feature version, `AzNet::moves`), or a CardNet's records (obs).
enum Records {
    Az { dec: BufWriter<std::fs::File>, pos: BufWriter<std::fs::File>, mov: BufWriter<std::fs::File>, moves: u8 },
    Card { obs: BufWriter<std::fs::File> },
}

/// The files of one worker.
struct Shard {
    records: Records,
    games: BufWriter<std::fs::File>,
}

impl Shard {
    fn create(out: &std::path::Path, slot: usize, moves: u8, card: bool) -> std::io::Result<Shard> {
        let f = |name: &str| -> std::io::Result<BufWriter<std::fs::File>> {
            Ok(BufWriter::new(std::fs::OpenOptions::new().create(true).append(true).open(out.join(format!("{name}-{slot:02}.{}",
                match name { "games" => "jsonl", "obs" => "cnr", _ => "bin" })))?))
        };
        let records = if card { Records::Card { obs: f("obs")? } } else { Records::Az { dec: f("dec")?, pos: f("pos")?, mov: f("mov")?, moves } };
        Ok(Shard { records, games: f("games")? })
    }

    fn decision(&mut self, game: u64, z: i8, d: &Decision) -> std::io::Result<()> {
        let Records::Az { dec, pos, mov, moves } = &mut self.records else { panic!("an AzNet decision in a CardNet worker's files") };
        let nz: Vec<(u16, u16)> = d.x.iter().enumerate().filter(|(_, v)| **v != 0.0).map(|(i, v)| (i as u16, f16_bits(*v))).collect();
        let mut rec = [0u8; 32];
        rec[0..8].copy_from_slice(&game.to_le_bytes());
        rec[8..12].copy_from_slice(&d.ply.to_le_bytes());
        rec[12] = d.mover;
        rec[13] = z as u8;
        rec[14..16].copy_from_slice(&(d.codes.len() as u16).to_le_bytes());
        rec[16..18].copy_from_slice(&(nz.len() as u16).to_le_bytes());
        rec[18..20].copy_from_slice(&d.legal.to_le_bytes());
        rec[20..24].copy_from_slice(&d.root_value.to_le_bytes());
        let total: u32 = d.visits.iter().map(|&v| u32::from(v)).sum();
        rec[24..28].copy_from_slice(&total.to_le_bytes());
        dec.write_all(&rec)?;
        for (i, h) in nz {
            pos.write_all(&i.to_le_bytes())?;
            pos.write_all(&h.to_le_bytes())?;
        }
        for (c, &n) in d.codes.iter().zip(&d.visits) {
            mov.write_all(&move_record(c, n, *moves))?;
        }
        Ok(())
    }

    /// A CardNet decision of game `game`, whose result for the mover is `z`.
    fn card_decision(&mut self, game: u64, z: i8, d: CardDecision) -> std::io::Result<()> {
        let Records::Card { obs } = &mut self.records else { panic!("a CardNet decision in an AzNet worker's files") };
        cnrecord::write(obs, &d.into_record(game, f32::from(z)))
    }

    fn flush(&mut self) -> std::io::Result<()> {
        match &mut self.records {
            Records::Az { dec, pos, mov, .. } => {
                dec.flush()?;
                pos.flush()?;
                mov.flush()?;
            }
            Records::Card { obs } => obs.flush()?,
        }
        self.games.flush()
    }
}

struct Shared {
    tasks: Vec<Task>,
    next: AtomicUsize,
    opts: Opts,
    db: Arc<CardDb>,
    links: Vec<combo::Link>,
    /// The CardNet pilot every worker shares (None: each worker loads its own AzNet, as before).
    card: Option<&'static CardNetPilot<'static>>,
    value_card: Option<&'static CardNetPilot<'static>>,
    mulligan_card: Option<&'static CardNetPilot<'static>>,
    delegate_identity: Option<Value>,
}

struct Done {
    status: String,
    winner: Option<u8>,
    plies: usize,
    decisions: usize,
    evals: u64,
    verify_failed: bool,
    forced: bool,
    combo: combo::Stats,
    /// Recorded decisions whose move forced practice chose (CardNet records).
    assisted: usize,
    immediate_wins: [u64; 6],
    /// With `--timing`: the network calls' times, the decisions timed and their nanoseconds, the game's seconds.
    timing: Option<(EvalTiming, [u64; 2], f64)>,
}

enum Event {
    Played(Done),
    Finished,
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

fn worker(slot: usize, shared: Arc<Shared>, tx: mpsc::Sender<Event>) {
    let o = &shared.opts;
    // The network: each worker loads its own AzNet, as always; a CardNet pilot is loaded once and shared.
    let az: Option<(Encoder, AzNet)> = match shared.card {
        Some(_) => None,
        None => {
            let enc = Encoder::try_load(&o.encoder).unwrap_or_else(|e| fail(&e));
            let net = AzNet::load(&o.net, &enc).unwrap_or_else(|e| fail(&e));
            Some((enc, net))
        }
    };
    let (pnet, enc): (PilotNet, &Encoder) = match (&az, shared.card) {
        (Some((enc, net)), _) => (PilotNet::Az(net), enc),
        (None, Some(cp)) => (PilotNet::Card(cp), cp.encoder()),
        (None, None) => unreachable!("a network is loaded"),
    };
    let mut shard = Shard::create(&o.out, slot, pnet.moves(), pnet.is_card()).unwrap_or_else(|e| fail(&format!("worker {slot}: {e}")));
    loop {
        let i = shared.next.fetch_add(1, Ordering::SeqCst);
        if i >= shared.tasks.len().min(o.limit) {
            shard.flush().unwrap_or_else(|e| fail(&format!("worker {slot}: {e}")));
            let _ = tx.send(Event::Finished);
            return;
        }
        let t = &shared.tasks[i];
        let started = Instant::now();
        let mut moves: Vec<u16> = Vec::new();
        let mut win_audit: Vec<Value> = Vec::new();
        let mut win_checks: Vec<Value> = Vec::new();
        let forced = combo::game_forced(t.seed, o.combo_force)
            && (o.combo_kinds.is_empty() || t.deck_kinds.iter().any(|k| o.combo_kinds.contains(k)));
        let mut forcer = combo::Forcer::new(&shared.links);
        let played = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            let mut g = t.setup.deal(shared.db.clone(), &t.decks, t.seed);
            let mut pilots = [0u8, 1].map(|s| {
                let mut p = AzPilot::with_net(pnet, enc, o.cfg, pilot_seed(t.seed, s));
                p.noise = o.cfg.dirichlet_eps > 0.0;
                p.temp_moves = o.temp_moves;
                p.record = true;
                p.record_all_card_actions = o.all_card_actions;
                p.fast_sims = o.fast_sims;
                p.full_prob = o.full_prob;
                if let Some(r) = o.redeal {
                    p.redeal = r;
                }
                p.redeals = o.redeals;
                p.mulligan = o.mulligan;
                if let Some(critic) = shared.value_card {p.set_value_card_net(Some(critic)).expect("critic validated before games");}
                if let Some(opening) = shared.mulligan_card {p.set_mulligan_card_net(Some(opening)).expect("opening delegate validated before games");}
                p.set_timing(o.timing);
                p.immediate_win_guard = o.immediate_win_guard;
                p.winning_turn_config = o.winning_turn;
                p
            });
            while g.outcome() == Outcome::Ongoing && moves.len() < o.max_plies {
                let legal = g.legal();
                let legal = legal.as_slice();
                let me = g.to_move();
                let p = &mut pilots[me as usize];
                let before = p.decisions.len();
                let before_card = p.card_decisions.len();
                let k = p.choose(&g, me, legal);
                if let Some(check) = p.last_winning_turn.as_ref() {
                    win_checks.push(json!({"ply":moves.len(),"mover":me,"search":check}));
                }
                // A teaching aid must never replace a certified terminal win or
                // change its exact proof target. Other decisions retain combo practice.
                let force = if forced && p.last_immediate_win.is_none() {
                    forcer.next(&g, me, legal)
                } else { None };
                if let Some(proof) = p.last_immediate_win.as_ref() {
                    win_audit.push(json!({"ply":moves.len(),"mover":me,"proof":proof,
                        "recorded":p.decisions.len()>before || p.card_decisions.len()>before_card}));
                }
                if p.decisions.len() > before {
                    p.decisions.last_mut().expect("pushed").ply = moves.len() as u32;
                }
                let k = force.unwrap_or(k);
                if p.card_decisions.len() > before_card {
                    let d = p.card_decisions.last_mut().expect("pushed");
                    d.ply = moves.len() as u32;
                    d.set_played(k, force.is_some());
                }
                g.apply(legal[k]);
                moves.push(k as u16);
            }
            let (winner, status) = match g.outcome() {
                Outcome::Win(w) => (Some(w), "completed"),
                Outcome::Draw => (None, "draw"),
                Outcome::Ongoing => (None, "ply_limit"),
            };
            let turns = g.summary()["turn"].as_u64().unwrap_or(0);
            let evals = pilots[0].evals() + pilots[1].evals();
            let searches = [pilots[0].searches[0] + pilots[1].searches[0], pilots[0].searches[1] + pilots[1].searches[1]];
            let timing = o.timing.then(|| {
                let ((mut a, ta), (b, tb)) = (pilots[0].timing(), pilots[1].timing());
                a.add(&b);
                (a, [ta[0] + tb[0], ta[1] + tb[1]])
            });
            let [p0, p1] = pilots;
            (winner, status, turns, evals, searches, [p0.decisions, p1.decisions], [p0.card_decisions, p1.card_decisions], timing)
        }));
        let game = t.game;
        let mut base = json!({"format": GAME_FORMAT, "game": game, "pair": t.pair, "start": t.start, "seed": t.seed,
                          "deck_ids": [t.decks[0], t.decks[1]], "deck_kinds": [t.deck_kinds[0], t.deck_kinds[1]],
                          "pilot_seeds": [pilot_seed(t.seed, 0), pilot_seed(t.seed, 1)]});
        if let Some(identity) = &shared.delegate_identity {base["actor_critic"] = identity.clone();}
        if o.all_card_actions {base["all_card_actions"]=json!(true);}
        match played {
            Ok((winner, status, turns, evals, searches, decisions, card_decisions, timing)) => {
                let verified = o.verify.then(|| verify(t, &moves, &shared.db, winner, turns));
                let n_dec = decisions[0].len() + decisions[1].len() + card_decisions[0].len() + card_decisions[1].len();
                let assisted = card_decisions.iter().flatten().filter(|d| d.assisted).count();
                let keep = status != "ply_limit" && !matches!(verified, Some(Err(_)));
                let z_of = |mover: u8| -> i8 {
                    match winner {
                        Some(w) if w == mover => 1,
                        Some(_) => -1,
                        None => 0,
                    }
                };
                if keep {
                    for d in decisions.iter().flatten() {
                        let z = z_of(d.mover);
                        shard.decision(game, z, d).unwrap_or_else(|e| fail(&format!("worker {slot}: {e}")));
                    }
                    // a CardNet's records, in the game's order (seat 0's and seat 1's decisions merged by ply)
                    let [c0, c1] = card_decisions;
                    let mut cards: Vec<CardDecision> = c0.into_iter().chain(c1).collect();
                    cards.sort_by_key(|d| d.ply);
                    for d in cards {
                        let z = z_of(d.mover);
                        shard.card_decision(game, z, d).unwrap_or_else(|e| fail(&format!("worker {slot}: {e}")));
                    }
                }
                let mut v = base;
                v["status"] = json!(status);
                v["winner"] = json!(winner);
                v["turns"] = json!(turns);
                v["plies"] = json!(moves.len());
                v["decisions"] = json!(n_dec);
                v["recorded"] = json!(keep);
                v["evals"] = json!(evals);
                v["searches"] = json!({"full": searches[0], "fast": searches[1]});
                v["immediate_win_guard"] = json!({"enabled":o.immediate_win_guard,
                    "version":"certified-winning-turn/2","decisions":win_audit,"checks":win_checks,
                    "max_nodes":o.winning_turn.max_nodes,"max_depth":o.winning_turn.max_depth});
                v["seconds"] = json!(started.elapsed().as_secs_f64());
                v["verified"] = match &verified {
                    None => Value::Null,
                    Some(Ok(())) => json!(true),
                    Some(Err(e)) => json!({"failed": e}),
                };
                v["moves"] = json!(moves);
                if o.combo_force > 0.0 {
                    let mut c = forcer.stats.to_json();
                    c["forced"] = json!(forced);
                    v["combo"] = c;
                }
                if shared.card.is_some() {
                    v["assisted"] = json!(assisted);
                }
                writeln!(shard.games, "{v}").unwrap_or_else(|e| fail(&format!("worker {slot}: {e}")));
                let _ = tx.send(Event::Played(Done {
                    status: status.into(),
                    winner,
                    plies: moves.len(),
                    decisions: if keep { n_dec } else { 0 },
                    evals,
                    verify_failed: matches!(verified, Some(Err(_))),
                    forced,
                    combo: forcer.stats,
                    assisted: if keep { assisted } else { 0 },
                    immediate_wins: [win_audit.len() as u64, win_audit.iter().filter(|row|
                        row["proof"]["original_pick"] != row["proof"]["selected_pick"]).count() as u64,
                        win_checks.len() as u64,
                        win_checks.iter().map(|v|v["search"]["visited_nodes"].as_u64().unwrap_or(0)).sum(),
                        win_checks.iter().filter(|v|v["search"]["node_limited"]==true || v["search"]["depth_limited"]==true).count() as u64,
                        win_checks.iter().map(|v|v["search"]["hidden_or_unsupported_branches"].as_u64().unwrap_or(0)).sum()],
                    timing: timing.map(|(e, d)| (e, d, started.elapsed().as_secs_f64())),
                }));
            }
            Err(payload) => {
                let message = payload.downcast_ref::<String>().cloned()
                    .or_else(|| payload.downcast_ref::<&str>().map(|s| s.to_string()))
                    .unwrap_or_else(|| "a panic without a message".into());
                let mut v = base;
                v["status"] = json!("error");
                v["error"] = json!(message);
                v["plies"] = json!(moves.len());
                v["moves"] = json!(moves);
                let _ = writeln!(shard.games, "{v}");
                let _ = shard.flush();
                eprintln!("az_selfplay: game {game} ERROR {message}");
                let _ = tx.send(Event::Played(Done { status: "error".into(), winner: None, plies: moves.len(), decisions: 0,
                                                     evals: 0, verify_failed: false, forced, combo: forcer.stats, assisted: 0,
                                                     immediate_wins: [0; 6],
                                                     timing: None }));
                // Not one more engine call on this thread (eval_games explains why).
                let _ = tx.send(Event::Finished);
                return;
            }
        }
    }
}

/// run.json for an AzNet's self-play (as it has always been).
fn az_run(o: &Opts, enc: &Encoder, net: &AzNet, n: usize, workers: usize, links: &[combo::Link]) -> Value {
    let moves = net.moves();
    let redeal = o.redeal.unwrap_or_else(|| Redeal::for_net(net));
    let bin = net.header["bin"].as_str().map(|s| o.net.with_file_name(s)).unwrap_or_else(|| o.net.with_extension("bin"));
    json!({
        "format": DATA_FORMAT,
        "made_by": o.made_by,
        "tasks": o.tasks.display().to_string(), "tasks_sha256": sha256_file(&o.tasks).unwrap_or_default(), "games": n,
        "net": {"file": o.net.display().to_string(), "sha256": sha256_file(&o.net).unwrap_or_default(),
                "bin_sha256": sha256_file(&bin).unwrap_or_default(), "header": net.header},
        "encoder": {"file": o.encoder.display().to_string(), "sha256": sha256_file(&o.encoder).unwrap_or_default(),
                    "schema_id": enc.schema_id(), "dim": enc.dim(), "card_dim": enc.card_dim(), "card_rows": enc.card_rows()},
        "search": {"sims": o.cfg.sims, "fast_sims": o.fast_sims, "full_prob": o.full_prob, "cpuct": o.cfg.cpuct, "fpu": o.cfg.fpu, "dirichlet_alpha": o.cfg.dirichlet_alpha,
                   "dirichlet_eps": o.cfg.dirichlet_eps, "temp_moves": o.temp_moves, "max_plies": o.max_plies,
                   "redeal": redeal.name(), "redeals": o.redeals, "gumbel_m": o.cfg.gumbel_m,
                   "gumbel_policy_target": if o.cfg.gumbel_m > 0 { "softmax(logit + sigma(completed Q)) recorded as visits scaled to 60,000; Gumbel noise instead of temperature and Dirichlet" } else { "" },
                   "mulligan": o.mulligan.name(),
                   "immediate_win_guard": {"enabled":o.immediate_win_guard,"version":"certified-winning-turn/2",
                       "policy_target":"one_hot_certified_win; exact kind in per-decision proof",
                       "max_nodes":o.winning_turn.max_nodes,"max_depth":o.winning_turn.max_depth,
                       "provenance":"games-NN.jsonl immediate_win_guard.decisions keyed by game and ply"},
                   "determinization": match redeal {
                       Redeal::Known if enc.has_evidence2() => "one Game::redeal_known_tracked(me, rng) per decision (redeal_known's deal, carrying me's knowledge for the card evidence block); positions and move codes recorded from that copy".to_string(),
                       Redeal::Known => "one Game::redeal_known(me, rng) per decision; positions and move codes recorded from that copy".to_string(),
                       Redeal::Legacy { keep_looked_at } => format!("one Game::search_redeal_with(me, rng, {keep_looked_at}, false) per decision; the real game recorded"),
                       Redeal::Oracle => "no re-deal: the search runs on the real game (a diagnostic that sees every hidden card); the real game recorded".to_string(),
                   } + &if o.redeals > 1 { format!("; {} re-deals per decision, each with its own tree and sims / {} simulations, root visits summed, the first copy recorded", o.redeals, o.redeals) } else { String::new() }},
        "pilot_seeds": "seat s: mix64(2^62 + 2 * seed + s)",
        "moves": moves,
        "records": {"dec": "32 bytes: game u64, ply u32, mover u8, z i8, moves u16, nnz u16, legal u16, root_value f32, visits u32, 0 u32",
                    "pos": "nnz x (index u16, value f16)",
                    "mov": if moves >= MOVES_V5 {
                        "moves x 80 bytes (move features version 5): version 4's 56 bytes, then the effect preview: 22 i8 fields, each (after the move - before it) from the mover's side, in lorcana_engine::PREVIEW_NAMES order (lore_me, lore_opp, chars_me, chars_opp, others_me, others_opp, damage_me, damage_opp, banished_me, banished_opp, hand_me, hand_opp, ink_ready_me, inkwell_me, exerted_me, exerted_opp, deck_me, turn_ends, won, lost, choice_me, choice_opp), then 2 zero bytes; made on the searched copy, never on the real game"
                    } else if moves >= MOVES_V4 {
                        "moves x 56 bytes (move features version 4): version 3's 24 bytes, then the actor's state (flags u8, strength i8, willpower i8, damage u8, lore i8, under u8, kw u8, challenger i8, resist i8, singer i8, status u16), the target's (the same 12 bytes), exposed u8, exposed_free u8, 6 zero bytes"
                    } else if moves >= MOVES_V3 {
                        "moves x 24 bytes (move features version 3): version 2's layout with its padding used: kind u8, flag u8, extra u8, ctx u8, src i16, dst i16, pick i16, about i16, aux i16, damage u8, willpower u8, tflags u8, nval u8, zone u8, fight u8, visits u16, to_def u8, to_atk u8"
                    } else if moves >= MOVES_V2 {
                        "moves x 24 bytes (move features version 2): kind u8, flag u8, extra u8, ctx u8, src i16, dst i16, pick i16, about i16, aux i16, damage u8, willpower u8, tflags u8, nval u8, zone u8, 0 u8, visits u16, 0 u16"
                    } else {
                        "moves x (kind u8, flag u8, extra u8, 0 u8, src i16, dst i16, visits u16)"
                    },
                    "mov_version": moves},
        "verify": o.verify, "workers": workers,
        "combo": o.combo_links.as_ref().map(|f| {
            let mut c = json!({"links": f.display().to_string(), "sha256": sha256_file(f).unwrap_or_default(),
            "count": links.len(), "force": o.combo_force, "node_budget": combo::NODE_BUDGET,
            "rule": "planner::combo: in a forced game (combo::game_forced) both seats play a known link's line when one is available (fire, replay a bounced consumer, set up a consumer); every decision is still searched and recorded, only the move played changes"});
            if !o.combo_kinds.is_empty() {
                c["deck_kinds"] = json!(o.combo_kinds);
            }
            c
        }),
        "engine": record::engine_identity(),
        "command": std::env::args().collect::<Vec<_>>(),
    })
}

/// run.json for a CardNet's self-play: the network's format, configuration and files, the card token table, the
/// observer's sizes, and the records.
fn card_run(o: &Opts, cp: &CardNetPilot, n: usize, workers: usize, links: &[combo::Link]) -> Value {
    let enc = cp.encoder();
    let redeal = o.redeal.unwrap_or(Redeal::Known);
    let bin = cp.header["bin"].as_str().map(|s| o.net.with_file_name(s)).unwrap_or_else(|| o.net.with_extension("bin"));
    let tokens = cardnet_pilot::TOKENS_JSON;
    json!({
        "format": CARD_DATA_FORMAT,
        "made_by": o.made_by,
        "tasks": o.tasks.display().to_string(), "tasks_sha256": sha256_file(&o.tasks).unwrap_or_default(), "games": n,
        "net": {"format": cp.header["format"], "reading": cp.reading(), "file": o.net.display().to_string(),
                "sha256": sha256_file(&o.net).unwrap_or_default(), "bin_sha256": sha256_file(&bin).unwrap_or_default(),
                "config": cp.header["config"], "preview": cp.preview, "graph_sha256": cp.graph_sha256, "header": cp.header},
        "tokens": {"file": "crates/planner/data/card-tokens.json (built in)", "sha256": cardnet_pilot::tokens_sha256(),
                   "bytes": tokens.len(), "graph_sha256": cp.graph_sha256, "cards": cp.eval.n_cards(), "vocabulary": cp.cfg.vocab},
        "observer": {"scalars": N_SCALARS, "entity_numbers": ENTITY_DYN, "zones": N_ZONES, "move_cards": MOVE_CARDS,
                     "move_numbers": cp.cfg.move_nums, "move_kinds": cp.cfg.n_kinds,
                     "effect_contract": lorcana_planner::cardnet::effects::CONTRACT,
                     "effect_vocabulary_sha256": lorcana_planner::cardnet::effects::vocabulary_sha256()},
        "encoder": {"file": o.encoder.display().to_string(), "sha256": sha256_file(&o.encoder).unwrap_or_default(),
                    "schema_id": enc.schema_id(), "dim": enc.dim(), "card_dim": enc.card_dim(), "card_rows": enc.card_rows()},
        "search": {"sims": o.cfg.sims, "fast_sims": o.fast_sims, "full_prob": o.full_prob, "cpuct": o.cfg.cpuct, "fpu": o.cfg.fpu, "dirichlet_alpha": o.cfg.dirichlet_alpha,
                   "dirichlet_eps": o.cfg.dirichlet_eps, "temp_moves": o.temp_moves, "max_plies": o.max_plies,
                   "redeal": redeal.name(), "redeals": o.redeals, "gumbel_m": o.cfg.gumbel_m,
                   "gumbel_policy_target": if o.cfg.gumbel_m > 0 { "softmax(logit + sigma(completed Q)) recorded as visits scaled to 60,000; Gumbel noise instead of temperature and Dirichlet" } else { "" },
                   "mulligan": o.mulligan.name(),
                   "immediate_win_guard": {"enabled":o.immediate_win_guard,"version":"certified-winning-turn/2",
                       "policy_target":"one_hot_certified_win; exact kind in per-decision proof",
                       "max_nodes":o.winning_turn.max_nodes,"max_depth":o.winning_turn.max_depth,
                       "provenance":"games-NN.jsonl immediate_win_guard.decisions keyed by game and ply"},
                   "determinization": match redeal {
                       Redeal::Oracle => "no re-deal: the search runs on the real game (a diagnostic that sees every hidden card); the real game observed and recorded".to_string(),
                       _ => "one Game::redeal_known_tracked(me, rng) per decision (redeal_known's deal, carrying me's knowledge for the observation's hidden zones); observations and moves recorded from that copy".to_string(),
                   } + &if o.redeals > 1 { format!("; {} re-deals per decision, each with its own tree and sims / {} simulations, root visits summed, the first copy recorded", o.redeals, o.redeals) } else { String::new() },
                   "network": "crate::cardnet_pilot: each expanded position observed from the mover's side (cardnet::obs Observer), every legal move's MoveObs in Game::legal order, CardNetEval; priors by softmax, values the mover's"},
        "pilot_seeds": "seat s: mix64(2^62 + 2 * seed + s)",
        "moves": cp.moves_version(),
        "records": {"obs": "obs-NN.cnr: crate::cardnet::record (`format`), one record per searched decision of a finished game, in ply order: game, ply, mover, legal, root_value (the search's, mover's side), z (+1 the mover won, -1 lost, 0), played (the move played among the recorded moves, or 65535), origin (0 self-play, 1 assisted: forced practice chose the move played), the observation, the recorded moves (most visited first, at most 64) and their visits",
                    "format": cnrecord::FORMAT},
        "verify": o.verify, "workers": workers,
        "combo": o.combo_links.as_ref().map(|f| json!({"links": f.display().to_string(), "sha256": sha256_file(f).unwrap_or_default(),
            "count": links.len(), "force": o.combo_force, "node_budget": combo::NODE_BUDGET, "deck_kinds": o.combo_kinds,
            "rule": "planner::combo: in a forced game (combo::game_forced; with deck_kinds, only games with a deck of those kinds) both seats play a known link's line when one is available (fire, replay a bounced consumer, set up a consumer); every decision is still searched and recorded, only the move played changes; a record whose move the line chose is marked assisted"})),
        "engine": record::engine_identity(),
        "command": std::env::args().collect::<Vec<_>>(),
    })
}

/// summary.json's `timing` (`--timing`): the decisions with two or more moves (searches and mulligans) timed in every
/// worker, and where their time went: the network calls' position or observation, moves and network, and the rest of the
/// decision (re-deals, the tree, the engine's moves and legal moves: "engine and search"); per decision, per network
/// call, and the games' other time (the driver, forced practice, the replay check).
fn timing_json(done: &[Done]) -> Value {
    let mut e = EvalTiming::default();
    let (mut decisions, mut ns, mut games, mut game_seconds) = (0u64, 0u64, 0usize, 0f64);
    for d in done {
        if let Some((t, td, secs)) = &d.timing {
            e.add(t);
            decisions += td[0];
            ns += td[1];
            games += 1;
            game_seconds += secs;
        }
    }
    let rest = ns.saturating_sub(e.observe_ns + e.moves_ns + e.eval_ns);
    let s = |x: u64| x as f64 / 1e9;
    let per = |x: u64, n: u64| if n > 0 { x as f64 / 1e3 / n as f64 } else { 0.0 };
    let share = |x: u64| if ns > 0 { x as f64 / ns as f64 } else { 0.0 };
    json!({
        "what": "worker time summed over the workers; observe = the encoder's position (AzNet) or the observation (CardNet), moves = the move codes (AzNet) or every legal move's MoveObs (CardNet), eval = the network, engine_and_search = the rest of each decision",
        "games": games, "decisions": decisions, "network_calls": e.calls,
        "seconds": {"decisions": s(ns), "observe": s(e.observe_ns), "moves": s(e.moves_ns), "eval": s(e.eval_ns), "engine_and_search": s(rest),
                    "games": game_seconds, "outside_decisions": (game_seconds - s(ns)).max(0.0)},
        "per_decision_us": {"total": per(ns, decisions), "observe": per(e.observe_ns, decisions), "moves": per(e.moves_ns, decisions),
                            "eval": per(e.eval_ns, decisions), "engine_and_search": per(rest, decisions)},
        "per_call_us": {"observe": per(e.observe_ns, e.calls), "moves": per(e.moves_ns, e.calls), "eval": per(e.eval_ns, e.calls)},
        "shares": {"observe": share(e.observe_ns), "moves": share(e.moves_ns), "eval": share(e.eval_ns), "engine_and_search": share(rest)},
    })
}

fn composition_file(path: &std::path::Path, encoder: &std::path::Path, scope: &str) -> Value {
    let header: Value = serde_json::from_slice(&std::fs::read(path).unwrap_or_else(|e| fail(&e.to_string()))).unwrap_or_else(|e| fail(&e.to_string()));
    let sidecar = header["bin"].as_str().unwrap_or_else(|| fail("composition network has no binary sidecar"));
    if std::path::Path::new(sidecar).file_name().and_then(|s|s.to_str()) != Some(sidecar) {fail("composition sidecar must be a basename");}
    json!({"file":path.display().to_string(),"sha256":sha256_file(path).unwrap_or_else(|e|fail(&e.to_string())),
        "bin_sha256":sha256_file(path.with_file_name(sidecar)).unwrap_or_else(|e|fail(&e.to_string())),
        "encoder_sha256":sha256_file(encoder).unwrap_or_else(|e|fail(&e.to_string())),
        "graph_sha256":header["graph_sha256"],"config":header["config"],"scope":scope})
}

fn composition_identity(o:&Opts)->Option<Value>{
    if o.value_net.is_none()&&o.mulligan_net.is_none(){return None;}
    Some(json!({"policy_net":composition_file(&o.net,&o.encoder,"policy priors at every searched state"),
        "value_net":o.value_net.as_ref().map(|p|composition_file(p,&o.encoder,"all nonterminal main-search values, same knowledge-safe searched state as actor")),
        "mulligan_net":o.mulligan_net.as_ref().map(|p|composition_file(p,&o.encoder,"value mulligans and their greedy opponent prefixes only"))}))
}

fn load_composition_delegate(path:Option<&PathBuf>,encoder:&PathBuf,main:Option<&'static CardNetPilot<'static>>)->Option<&'static CardNetPilot<'static>>{
    path.map(|p|{
        if main.is_none(){fail("--value-net/--mulligan-net require a CardNet policy");}
        if !cardnet_pilot::is_cardnet(p).unwrap_or_else(|e|fail(&e)){fail("value/opening delegates must be CardNets");}
        cardnet_pilot::load_static(p,encoder).unwrap_or_else(|e|fail(&e))
    })
}

fn main() {
    let o = parse_args();
    // A CardNet file (its header's format, crate::cardnet_pilot) is loaded once here and shared by the workers; an
    // AzNet is loaded here for its identity and by each worker, as before.
    let card = match cardnet_pilot::is_cardnet(&o.net) {
        Ok(true) => Some(cardnet_pilot::load_static(&o.net, &o.encoder).unwrap_or_else(|e| fail(&e))),
        Ok(false) => None,
        Err(e) => fail(&e),
    };
    if card.is_some() && matches!(o.redeal, Some(Redeal::Legacy { .. })) {
        fail("a CardNet re-deals by knowledge: --redeal known (the default) or oracle");
    }
    if o.all_card_actions && card.is_none(){fail("--all-card-actions requires a CardNet policy; legacy AzNet recording stays capped at64");}
    let value_card=load_composition_delegate(o.value_net.as_ref(),&o.encoder,card);
    let mulligan_card=load_composition_delegate(o.mulligan_net.as_ref(),&o.encoder,card);
    if value_card.is_some()||mulligan_card.is_some(){
        let mut validator=AzPilot::card(card.expect("delegate loader requires CardNet"),o.cfg,0);
        validator.set_value_card_net(value_card).unwrap_or_else(|e|fail(&e));
        validator.set_mulligan_card_net(mulligan_card).unwrap_or_else(|e|fail(&e));
    }
    let delegate_identity=composition_identity(&o);
    let az: Option<(Encoder, AzNet)> = match card {
        Some(_) => None,
        None => {
            let enc = Encoder::try_load(&o.encoder).unwrap_or_else(|e| fail(&e));
            let net = AzNet::load(&o.net, &enc).unwrap_or_else(|e| fail(&e));
            Some((enc, net))
        }
    };
    if o.check {
        let mut check=json!({"check":true,"compatible":true,"policy_net":composition_file(&o.net,&o.encoder,"policy priors"),"actor_critic":delegate_identity,"games_played":0});
        if o.all_card_actions{check["all_card_actions"]=json!(true);}
        println!("{check}");
        return;
    }
    let db = db();
    let links = match &o.combo_links {
        Some(f) => combo::load_links(f, &db).unwrap_or_else(|e| fail(&e)),
        None => Vec::new(),
    };
    let tasks = read_tasks(&o.tasks, &db).unwrap_or_else(|e| fail(&e));
    let unimplemented: Vec<&String> = tasks.iter().flat_map(|t| &t.unimplemented).collect();
    if !unimplemented.is_empty() {
        fail(&format!("the tasks hold cards this engine has not implemented: {unimplemented:?}"));
    }
    let n = tasks.len().min(o.limit);
    if n == 0 {
        fail("no games to play");
    }
    if std::fs::read_dir(&o.out).map(|mut d| d.next().is_some()).unwrap_or(false) {
        fail(&format!("{} is not empty; self-play is written to a new folder", o.out.display()));
    }
    std::fs::create_dir_all(&o.out).unwrap_or_else(|e| fail(&format!("{}: {e}", o.out.display())));
    let workers = o.workers.min(n);
    let mut run = match (&az, card) {
        (Some((enc, net)), _) => az_run(&o, enc, net, n, workers, &links),
        (None, Some(cp)) => card_run(&o, cp, n, workers, &links),
        (None, None) => unreachable!("a network is loaded"),
    };
    if let Some(identity)=&delegate_identity{
        run["actor_critic"]=identity.clone();run["policy_net"]=identity["policy_net"].clone();
        run["value_net"]=identity["value_net"].clone();run["mulligan_net"]=identity["mulligan_net"].clone();
    }
    if o.all_card_actions {
        run["records"]["all_card_actions"]=json!(true);
        run["records"]["action_limit"]=Value::Null;
        run["records"]["obs"]=json!("obs-NN.cnr: CNR/6 public-effects extension and variable-length moves, every legal CardNet action retained, visit-sorted with stable legal-index alignment; no64-action truncation");
    }
    std::fs::write(o.out.join("run.json"), serde_json::to_string_pretty(&run).unwrap() + "\n").unwrap_or_else(|e| fail(&e.to_string()));
    drop(az);
    println!("az_selfplay: {n} games, {workers} worker(s), {} sims{}, engine {}{}", o.cfg.sims, if card.is_some() { ", CardNet" } else { "" },
             &record::ENGINE_COMMIT[..record::ENGINE_COMMIT.len().min(12)], if record::ENGINE_DIRTY == "true" { " (dirty)" } else { "" });
    let shared = Arc::new(Shared { tasks, next: AtomicUsize::new(0), opts: o.clone(), db, links, card, value_card, mulligan_card, delegate_identity:delegate_identity.clone() });
    let (tx, rx) = mpsc::channel();
    let t0 = Instant::now();
    let mut handles: Vec<std::thread::JoinHandle<()>> = (0..workers)
        .map(|slot| {
            let (s, tx) = (shared.clone(), tx.clone());
            std::thread::Builder::new().name(format!("az-{slot:02}")).spawn(move || worker(slot, s, tx))
                .unwrap_or_else(|e| fail(&format!("starting worker {slot}: {e}")))
        })
        .collect();
    drop(tx);
    let mut done: Vec<Done> = Vec::with_capacity(n);
    let mut live = workers;
    let every = (n / 10).max(1);
    while live > 0 {
        match rx.recv() {
            Ok(Event::Played(d)) => {
                done.push(d);
                if done.len() % every == 0 {
                    println!("  {}/{n} games  [{:.0} games/hour]", done.len(), done.len() as f64 * 3600.0 / t0.elapsed().as_secs_f64());
                }
            }
            Ok(Event::Finished) => live -= 1,
            Err(_) => break,
        }
    }
    for h in handles.drain(..) {
        let _ = h.join();
    }
    let wall = t0.elapsed().as_secs_f64();
    let count = |f: &dyn Fn(&Done) -> bool| done.iter().filter(|d| f(d)).count();
    let decisions: usize = done.iter().map(|d| d.decisions).sum();
    let evals: u64 = done.iter().map(|d| d.evals).sum();
    let mut summary = json!({
        "format": "lorcana-az-selfplay-summary/1",
        "games": done.len(),
        "completed": count(&|d| d.status == "completed"), "draws": count(&|d| d.status == "draw"),
        "ply_limit": count(&|d| d.status == "ply_limit"), "errors": count(&|d| d.status == "error"),
        "seat0_wins": count(&|d| d.winner == Some(0)), "seat1_wins": count(&|d| d.winner == Some(1)),
        "verify_failed": count(&|d| d.verify_failed),
        "decisions_recorded": decisions,
        "network_evals": evals,
        "immediate_win_guard": {"enabled":o.immediate_win_guard,"version":"certified-winning-turn/2",
            "available":done.iter().map(|d| d.immediate_wins[0]).sum::<u64>(),
            "overrides":done.iter().map(|d| d.immediate_wins[1]).sum::<u64>(),
            "turn_searches":done.iter().map(|d| d.immediate_wins[2]).sum::<u64>(),
            "turn_nodes":done.iter().map(|d| d.immediate_wins[3]).sum::<u64>(),
            "turn_budget_exhaustions":done.iter().map(|d| d.immediate_wins[4]).sum::<u64>(),
            "turn_unsupported_branches":done.iter().map(|d| d.immediate_wins[5]).sum::<u64>(),
            "max_nodes":o.winning_turn.max_nodes,"max_depth":o.winning_turn.max_depth},
        "mean_plies": done.iter().map(|d| d.plies as f64).sum::<f64>() / done.len().max(1) as f64,
        "wall_seconds": wall,
        "games_per_hour": done.len() as f64 * 3600.0 / wall.max(1e-9),
        "evals_per_second": evals as f64 / wall.max(1e-9),
        "combo": {"forced_games": count(&|d| d.forced),
                  "fire_lines": done.iter().map(|d| d.combo.fire_lines as u64).sum::<u64>(),
                  "fire_moves": done.iter().map(|d| d.combo.fire_moves as u64).sum::<u64>(),
                  "replays": done.iter().map(|d| d.combo.replays as u64).sum::<u64>(),
                  "setups": done.iter().map(|d| d.combo.setups as u64).sum::<u64>(),
                  "abandoned": done.iter().map(|d| d.combo.abandoned as u64).sum::<u64>()},
    });
    if card.is_some() {
        summary["records"] = json!("obs-NN.cnr (crate::cardnet::record)");
        summary["assisted_decisions"] = json!(done.iter().map(|d| d.assisted).sum::<usize>());
    }
    if let Some(identity)=&delegate_identity{
        summary["actor_critic"]=identity.clone();summary["policy_net"]=identity["policy_net"].clone();
        summary["value_net"]=identity["value_net"].clone();summary["mulligan_net"]=identity["mulligan_net"].clone();
    }
    if o.all_card_actions {summary["all_card_actions"]=json!(true);}
    if o.timing {
        summary["timing"] = timing_json(&done);
        let t = &summary["timing"]["per_decision_us"];
        println!("timing per decision (microseconds): total {:.0} = observation {:.0} + moves {:.0} + network {:.0} + engine and search {:.0}",
                 t["total"].as_f64().unwrap_or(0.0), t["observe"].as_f64().unwrap_or(0.0), t["moves"].as_f64().unwrap_or(0.0),
                 t["eval"].as_f64().unwrap_or(0.0), t["engine_and_search"].as_f64().unwrap_or(0.0));
    }
    std::fs::write(o.out.join("summary.json"), serde_json::to_string_pretty(&summary).unwrap() + "\n").unwrap_or_else(|e| fail(&e.to_string()));
    println!("done: {} games in {wall:.1}s ({:.0} games/hour, {:.0} evals/s): {} completed, {} draws, {} at the ply limit, {} errors, \
              {} replay failures; {decisions} decisions recorded", done.len(), summary["games_per_hour"].as_f64().unwrap_or(0.0),
             summary["evals_per_second"].as_f64().unwrap_or(0.0), summary["completed"], summary["draws"], summary["ply_limit"],
             summary["errors"], summary["verify_failed"]);
    if summary["verify_failed"].as_u64().unwrap_or(0) > 0 {
        std::process::exit(1);
    }
}
