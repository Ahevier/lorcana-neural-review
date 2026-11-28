//! cardnet_loop: CardNet's fixed self-play-and-training phase, in Rust (docs/CARDNET.md 4 and 8).
//!
//! ```text
//! cardnet_loop --out DIR --tasks-dir DIR --encoder ENC.json (--init NET.json | --new [--preview] [--init-seed S])
//!              [--gens 16] [--workers 8] [--sims 256] [--fast-sims 64] [--full-prob 0.25] [--cpuct 1.5] [--fpu 0.2]
//!              [--alpha 1.0] [--eps 0.25] [--temp-moves 15] [--mulligan value] [--max-plies 3000] [--limit GAMES]
//!              [--no-verify] [--window 8] [--passes 4] [--batch 512] [--lr 1e-4] [--wd 1e-4] [--q-weight 0.5]
//!              [--value-weight 1] [--threads 8] [--seed 0] [--held-out-every 20] [--no-prune] [--selfplay-bin PATH]
//!              [--practice-dir DIR ... --practice-share F] [--residual-decay D] [--residual-drop P]
//! cardnet_loop --out DIR [--gens N] [--workers W] [--selfplay-bin PATH] [--practice-dir DIR ... ] [--practice-share F]
//!                                                                            resume (settings from DIR/loop.json)
//! ```
//!
//! For generations g = 1..=gens: self-play with the current network `nets/net-(g-1)` on the pre-written task file
//! `TASKS-DIR/gen-NNN/tasks.jsonl` (bin az_selfplay, the binary next to this one or `--selfplay-bin`, with the CardNet:
//! workers, simulations, playout cap, cpuct, fpu, Dirichlet noise, temperature moves, the value mulligan, `--timing`),
//! written to `DIR/gen-NNN/selfplay` (obs-NN.cnr, games, run.json, summary.json; its output in `gen-NNN/selfplay.log`).
//! When the task folder holds `combo.json` ({"links": FILE (relative to that folder, or absolute), "force": P, and
//! optionally "deck_kinds": [K, ..]}), the generation's games use forced combo practice (az_selfplay `--combo-links
//! --combo-force`, and `--combo-kinds`: only games with a deck of those kinds may be forced, as Stage P's package-deck
//! games); assisted moves are marked in the records. Then the network is trained from `nets/net-(g-1)` on the records of the last `window` generations
//! (`gen-max(1, g-window+1)` to `gen-g`) for `passes` passes (crate::cardnet_train, training seed `seed + g`, one deal in
//! `held-out-every` held out), saved as `nets/net-NNN.json` with its training record (stats in `gen-NNN/train.json`),
//! and the records of generations no later training reads (g + 1 - window and before) are deleted unless `--no-prune`
//! (their games, run and summary files stay). One line per finished generation goes to `DIR/gens.jsonl` (games,
//! decisions, seconds, games/hour, the per-decision time split, training losses, held-out losses before and after,
//! training examples/hour) and a readable line to `DIR/loop.log`.
//!
//! Defaults: the P4 recipe (docs/CARDNET.md 4: 256/64 simulations, full-prob 0.25, cpuct 1.5, lr 1e-4, window 8, 4
//! passes, q-weight 0.5; the champion loop's fpu 0.2, alpha 1.0, eps 0.25, 15 temperature moves, batch 512, wd 1e-4,
//! value mulligan) and 16 generations. `nets/net-000.json` is `--init`'s network (re-saved with its provenance) or a
//! fresh one (`--new`: the design's sizes, the built-in card token table, `--init-seed`).
//!
//! Practice (docs/CARDNET.md 9.2 and 9.7, interface 6): `--practice-dir DIR` (repeatable; bin cardnet_practice's output
//! folders, origins 2 and 3) and `--practice-share F` pass through to every generation's training (crate::cardnet_train
//! `train_mixed`: round(F x batch) practice examples in every batch, the step count unchanged, value-only positions
//! trained on their value alone). The folders are read again at each generation and are never pruned. A share of 0 (the
//! default) trains exactly as without practice.
//!
//! A practice refresh: on a resume, `--practice-dir` (repeatable) and `--practice-share` may change. The folders given
//! replace the old ones (all of them; without `--practice-dir` the old ones stay), and the share applies, for every
//! generation trained from then on: the first is the generation after the last finished one, even when its self-play is
//! already done (practice enters only the training). The share and folders are checked as for a new loop, and the new
//! folders must hold record files. loop.json keeps the history in `practice_history`: one entry per setting, with the
//! first generation it trained (`from_gen`; the loop's first setting from generation 1), its folders and share, and for
//! a refresh the record files it found with their sizes and sha256; `resumed` notes the change. Every generation's line
//! in gens.jsonl states the folders and share it trained with and the records it read (`train.practice`: `dirs`,
//! `share`, `records`..., and `by_kind`: per kind the draws and the held-out reliable positions' top-1 agreement before
//! and after training, docs/CARDNET.md 9.11; null for a generation trained without practice folders), as does its
//! training record (gen-NNN/train.json and the network's header: the files read; `practice.by_file` and
//! `practice.by_kind` in full). A loop never refreshed writes loop.json exactly as
//! before.
//!
//! Resume: run again with `--out DIR`. The settings are DIR/loop.json's; only `--gens` (to extend the phase),
//! `--workers`, `--selfplay-bin` and the practice settings (above) may change (`--workers` changes no game: every game is
//! seeded by its task). A generation is finished when its line is in gens.jsonl; the loop starts after the last one,
//! removing a partial self-play folder (no summary.json) and a network file saved without its line. A self-play error,
//! a failed replay or a diverged training stops the loop (a defect: docs/CARDNET.md 4).
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

use lorcana_planner::az::MulliganMode;
use lorcana_planner::cardnet::model::{self, CardNet, CardNetConfig};
use lorcana_planner::cardnet::obs::N_SCALARS;
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_pilot;
use lorcana_planner::cardnet_train::{self, Fit, Practice, Records, TrainSettings, HELD_OUT_EVERY};
use lorcana_planner::net::sha256_file;
use lorcana_planner::pycompat::J;
use lorcana_planner::record;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

const USAGE: &str = "cardnet_loop --out DIR --tasks-dir DIR --encoder ENC.json (--init NET.json | --new [--preview] [--init-seed S]) \
[--gens 16] [--workers 8] [--sims 256] [--fast-sims 64] [--full-prob 0.25] [--cpuct 1.5] [--fpu 0.2] [--alpha 1.0] [--eps 0.25] \
[--temp-moves 15] [--mulligan value] [--max-plies 3000] [--limit GAMES] [--no-verify] [--window 8] [--passes 4] [--batch 512] \
[--lr 1e-4] [--wd 1e-4] [--q-weight 0.5] [--value-weight 1] [--threads 8] [--seed 0] [--held-out-every 20] [--no-prune] \
[--selfplay-bin PATH] [--practice-dir DIR ... --practice-share F] [--residual-decay D] [--residual-drop P] | --out DIR [--gens N] [--workers W] [--selfplay-bin PATH] \
[--practice-dir DIR ...] [--practice-share F] (resume; new practice folders replace the old ones from the next generation trained)";
const LOOP_FORMAT: &str = "lorcana-cardnet-loop/1";

fn fail(msg: &str) -> ! {
    eprintln!("cardnet_loop: {msg}");
    std::process::exit(2)
}

/// The phase's settings (DIR/loop.json `settings`).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
struct Settings {
    tasks_dir: String,
    encoder: String,
    gens: usize,
    workers: usize,
    sims: usize,
    fast_sims: usize,
    full_prob: f64,
    cpuct: f64,
    fpu: f64,
    alpha: f64,
    eps: f64,
    temp_moves: usize,
    mulligan: String,
    max_plies: usize,
    limit: Option<usize>,
    verify: bool,
    window: usize,
    passes: f64,
    batch: usize,
    lr: f64,
    wd: f64,
    q_weight: f64,
    value_weight: f64,
    threads: usize,
    seed: u64,
    held_out_every: u64,
    prune: bool,
    /// Practice record folders (absolute), read at every generation's training; absent in loops made before practice.
    #[serde(default)]
    practice_dirs: Vec<String>,
    /// The share of every batch drawn from the practice records (0: none).
    #[serde(default)]
    practice_share: f64,
    /// One practice scenario in this many held out (cardnet_train::TrainSettings); absent in older loops.
    #[serde(default = "default_practice_held_out")]
    practice_held_out_every: u64,
    /// The parts reader's residual settings (docs/CARDNET.md 9.1; 0 for a token-reader network); absent in older loops.
    #[serde(default)]
    residual_decay: f64,
    #[serde(default)]
    residual_drop: f64,
}

impl Default for Settings {
    /// The P4 recipe (module notes).
    fn default() -> Self {
        Settings { tasks_dir: String::new(), encoder: String::new(), gens: 16, workers: 8, sims: 256, fast_sims: 64, full_prob: 0.25,
                   cpuct: 1.5, fpu: 0.2, alpha: 1.0, eps: 0.25, temp_moves: 15, mulligan: "value".into(), max_plies: 3000, limit: None,
                   verify: true, window: 8, passes: 4.0, batch: 512, lr: 1e-4, wd: 1e-4, q_weight: 0.5, value_weight: 1.0, threads: 8,
                   seed: 0, held_out_every: HELD_OUT_EVERY, prune: true, practice_dirs: Vec::new(), practice_share: 0.0, practice_held_out_every: HELD_OUT_EVERY,
                   residual_decay: 0.0, residual_drop: 0.0 }
    }
}

/// Options that may differ on a resume (the practice settings: a practice refresh, module notes).
const RESUMABLE: [&str; 6] = ["--gens", "--workers", "--selfplay-bin", "--practice-dir", "--practice-share", "--practice-held-out-every"];

fn default_practice_held_out() -> u64 {
    HELD_OUT_EVERY
}

/// The practice settings' checks, for a new loop and a refresh.
fn check_practice(s: &Settings) {
    if !(0.0..1.0).contains(&s.practice_share) {
        fail("--practice-share is a share of each batch, at least 0 and below 1");
    }
    if s.practice_share > 0.0 && s.practice_dirs.is_empty() {
        fail("--practice-share needs --practice-dir DIR (the practice records)");
    }
}

/// A practice setting as loop.json's `practice_history` keeps it: from generation `from_gen` on, `dirs` and `share`;
/// with `files`, the record files the folders held then (path, bytes, sha256).
fn practice_entry(from_gen: usize, s: &Settings, files: bool) -> Value {
    let mut e = json!({"from_gen": from_gen, "dirs": s.practice_dirs, "share": s.practice_share, "at": now()});
    if files {
        let dirs: Vec<PathBuf> = s.practice_dirs.iter().map(PathBuf::from).collect();
        let list = cardnet_train::record_files(&dirs).unwrap_or_else(|e| fail(&format!("--practice-dir: {e}")));
        e["files"] = json!(list.iter().map(|f| json!({"file": f.display().to_string(), "bytes": std::fs::metadata(f).map(|m| m.len()).unwrap_or(0),
                                                       "sha256": sha256_file(f).unwrap_or_default()})).collect::<Vec<_>>());
    }
    e
}

/// A training record's practice statistics per kind (crate::cardnet_train's `practice.by_kind`), the numbers a generation's
/// line keeps: the files, the reliable and value-only training records, the draws, and the held-out reliable positions'
/// top-1 agreement before and after training (the curriculum's advance statistic) with their policy and value losses
/// after it, and the value-only positions' value loss after it.
fn practice_kinds(p: &Value) -> Value {
    let Some(m) = p["by_kind"].as_object() else { return Value::Null };
    let row = |v: &Value| -> Value {
        let (rel, vo) = (&v["held_out_end"]["policy_and_value"], &v["held_out_end"]["value_only"]);
        json!({"files": v["files"], "train_reliable": v["train_reliable"], "train_value_only": v["train_value_only"], "drawn": v["drawn"],
               "drawn_value_only": v["drawn_value_only"], "held_out_reliable": v["held_out_reliable"], "top1_reliable_start": v["top1_reliable_start"],
               "top1_reliable_end": v["top1_reliable_end"], "reliable_policy_loss_end": rel["policy_loss"], "reliable_value_loss_end": rel["value_loss"],
               "value_only_value_loss_end": vo["value_loss"]})
    };
    Value::Object(m.iter().map(|(k, v)| (k.clone(), row(v))).collect())
}

fn now() -> f64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs_f64()).unwrap_or(0.0)
}

/// Appends a line to DIR/loop.log and prints it.
fn say(out: &Path, line: &str) {
    println!("{line}");
    if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(out.join("loop.log")) {
        let _ = writeln!(f, "[{:.0}] {line}", now());
    }
}

fn net_path(out: &Path, g: usize) -> PathBuf {
    out.join("nets").join(format!("net-{g:03}.json"))
}

fn gen_dir(out: &Path, g: usize) -> PathBuf {
    out.join(format!("gen-{g:03}"))
}

/// Removes a network file and its .bin (and stats).
fn remove_net(p: &Path) {
    for f in [p.to_path_buf(), p.with_extension("bin"), p.with_extension("stats.json")] {
        let _ = std::fs::remove_file(f);
    }
}

/// The finished generations' lines of DIR/gens.jsonl.
fn finished(out: &Path) -> Vec<Value> {
    std::fs::read_to_string(out.join("gens.jsonl"))
        .map(|t| t.lines().filter(|l| !l.trim().is_empty()).filter_map(|l| serde_json::from_str(l).ok()).collect())
        .unwrap_or_default()
}

/// Generation `g`'s forced practice from its task folder's combo.json: (links file, force, deck kinds that may be forced).
fn combo_of(task_dir: &Path) -> Result<Option<(PathBuf, f64, Vec<String>)>, String> {
    let p = task_dir.join("combo.json");
    if !p.exists() {
        return Ok(None);
    }
    let v: Value = serde_json::from_str(&std::fs::read_to_string(&p).map_err(|e| format!("{}: {e}", p.display()))?)
        .map_err(|e| format!("{}: {e}", p.display()))?;
    let links = v["links"].as_str().ok_or_else(|| format!("{}: no links", p.display()))?;
    let force = v["force"].as_f64().ok_or_else(|| format!("{}: no force", p.display()))?;
    if !(0.0..=1.0).contains(&force) {
        return Err(format!("{}: force {force}: 0 to 1", p.display()));
    }
    let kinds: Vec<String> = match &v["deck_kinds"] {
        Value::Null => Vec::new(),
        k => k.as_array().ok_or_else(|| format!("{}: deck_kinds is not a list", p.display()))?.iter()
            .map(|x| x.as_str().map(String::from).ok_or_else(|| format!("{}: a deck kind is not a string", p.display())))
            .collect::<Result<_, _>>()?,
    };
    if kinds.iter().any(|k| k.contains(',') || k.is_empty()) {
        return Err(format!("{}: a deck kind is empty or holds a comma", p.display()));
    }
    let lp = Path::new(links);
    Ok(Some((if lp.is_absolute() { lp.to_path_buf() } else { task_dir.join(lp) }, force, kinds)))
}

/// Writes `nets/net-000.json`: `--init`'s network re-saved with where it came from, or a fresh one.
fn initial_net(out: &Path, init: &Option<PathBuf>, new: bool, preview: bool, init_seed: u64, tokens: &CardTokens) -> Value {
    let path = net_path(out, 0);
    std::fs::create_dir_all(path.parent().expect("nets/")).unwrap_or_else(|e| fail(&e.to_string()));
    let (net, what) = match (init, new) {
        (Some(p), false) => {
            let net = CardNet::load(p).unwrap_or_else(|e| fail(&e));
            net.check_tokens(tokens).unwrap_or_else(|e| fail(&format!("{}: {e}", p.display())));
            let h = model::read_header(p).unwrap_or(Value::Null);
            (net, json!({"file": p.display().to_string(), "sha256": sha256_file(p).unwrap_or_default(),
                         "generation": h.get("generation").cloned().unwrap_or(Value::Null), "made_by": h.get("made_by").cloned().unwrap_or(Value::Null)}))
        }
        (None, true) => {
            let net = CardNet::init(CardNetConfig::new(N_SCALARS, tokens.vocabulary.len(), preview, init_seed), tokens).unwrap_or_else(|e| fail(&e));
            (net, json!({"new": true, "seed": init_seed, "preview": preview}))
        }
        _ => fail(&format!("a new loop needs exactly one of --init NET.json and --new\n{USAGE}")),
    };
    let net=net.migrate_public_effects().unwrap_or_else(|e|fail(&e));
    let extra = vec![("made_by".to_string(), J::str("cardnet_loop: the phase's initial network")), ("generation".to_string(), J::Int(0)),
                     ("init".to_string(), J::from_value(&what)), ("tokens_sha256".to_string(), J::str(cardnet_pilot::tokens_sha256()))];
    net.save(&path, extra).unwrap_or_else(|e| fail(&e));
    what
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.iter().any(|a| a == "-h" || a == "--help") {
        println!("{USAGE}");
        return;
    }
    if args.first().map(String::as_str) == Some("--identity") {
        println!("{}", record::engine_identity());
        return;
    }
    // (option, value): flags have none
    let flags = ["--new", "--preview", "--no-verify", "--no-prune"];
    let mut given: Vec<(String, Option<String>)> = Vec::new();
    let mut i = 0;
    while i < args.len() {
        let a = args[i].clone();
        if !a.starts_with("--") {
            fail(&format!("unexpected argument {a}\n{USAGE}"));
        }
        if flags.contains(&a.as_str()) {
            given.push((a, None));
            i += 1;
        } else {
            let v = args.get(i + 1).cloned().unwrap_or_else(|| fail(&format!("{a} needs a value\n{USAGE}")));
            given.push((a, Some(v)));
            i += 2;
        }
    }
    let get = |name: &str| given.iter().rev().find(|(k, _)| k == name).map(|(_, v)| v.clone().unwrap_or_default());
    let has = |name: &str| given.iter().any(|(k, _)| k == name);
    let out = PathBuf::from(get("--out").unwrap_or_else(|| fail(&format!("--out DIR is required\n{USAGE}"))));
    let loop_json = out.join("loop.json");
    let resuming = loop_json.exists();
    let mut s = if resuming {
        let v: Value = serde_json::from_str(&std::fs::read_to_string(&loop_json).unwrap_or_else(|e| fail(&format!("{}: {e}", loop_json.display()))))
            .unwrap_or_else(|e| fail(&format!("{}: {e}", loop_json.display())));
        if v["format"].as_str() != Some(LOOP_FORMAT) {
            fail(&format!("{}: not a {LOOP_FORMAT} file", loop_json.display()));
        }
        serde_json::from_value::<Settings>(v["settings"].clone()).unwrap_or_else(|e| fail(&format!("{}: settings: {e}", loop_json.display())))
    } else {
        Settings::default()
    };
    let stored = s.clone();
    fn num<T: std::str::FromStr>(name: &str, v: &str) -> T {
        v.parse().unwrap_or_else(|_| fail(&format!("{name}: not a number: {v}")))
    }
    let (mut init, mut init_seed, mut selfplay_bin) = (None::<PathBuf>, 0u64, None::<PathBuf>);
    // the practice folders given (absolute, each once): they replace the stored ones
    let mut practice_dirs: Vec<String> = Vec::new();
    for (k, v) in &given {
        let v = v.clone().unwrap_or_default();
        match k.as_str() {
            "--out" => {}
            "--tasks-dir" => s.tasks_dir = std::fs::canonicalize(&v).unwrap_or_else(|e| fail(&format!("--tasks-dir {v}: {e}"))).display().to_string(),
            "--encoder" => s.encoder = std::fs::canonicalize(&v).unwrap_or_else(|e| fail(&format!("--encoder {v}: {e}"))).display().to_string(),
            "--init" => init = Some(PathBuf::from(v)),
            "--new" | "--preview" => {}
            "--init-seed" => init_seed = num(k, &v),
            "--gens" => s.gens = num(k, &v),
            "--workers" => s.workers = num(k, &v),
            "--sims" => s.sims = num(k, &v),
            "--fast-sims" => s.fast_sims = num(k, &v),
            "--full-prob" => s.full_prob = num(k, &v),
            "--cpuct" => s.cpuct = num(k, &v),
            "--fpu" => s.fpu = num(k, &v),
            "--alpha" => s.alpha = num(k, &v),
            "--eps" => s.eps = num(k, &v),
            "--temp-moves" => s.temp_moves = num(k, &v),
            "--mulligan" => s.mulligan = v,
            "--max-plies" => s.max_plies = num(k, &v),
            "--limit" => s.limit = Some(num(k, &v)),
            "--no-verify" => s.verify = false,
            "--window" => s.window = num(k, &v),
            "--passes" => s.passes = num(k, &v),
            "--batch" => s.batch = num(k, &v),
            "--lr" => s.lr = num(k, &v),
            "--wd" => s.wd = num(k, &v),
            "--q-weight" => s.q_weight = num(k, &v),
            "--value-weight" => s.value_weight = num(k, &v),
            "--threads" => s.threads = num(k, &v),
            "--seed" => s.seed = num(k, &v),
            "--held-out-every" => s.held_out_every = num(k, &v),
            "--no-prune" => s.prune = false,
            "--practice-dir" => {
                let d = std::fs::canonicalize(&v).unwrap_or_else(|e| fail(&format!("--practice-dir {v}: {e}"))).display().to_string();
                if !practice_dirs.contains(&d) {
                    practice_dirs.push(d);
                }
            }
            "--practice-share" => s.practice_share = num(k, &v),
            "--practice-held-out-every" => s.practice_held_out_every = num(k, &v),
            "--residual-decay" => s.residual_decay = num(k, &v),
            "--residual-drop" => s.residual_drop = num(k, &v),
            "--selfplay-bin" => selfplay_bin = Some(PathBuf::from(v)),
            other => fail(&format!("unknown option {other}\n{USAGE}")),
        }
    }
    if !practice_dirs.is_empty() {
        s.practice_dirs = practice_dirs;
    }
    let tokens = CardTokens::builtin();
    // a practice refresh (resume only): new folders or a new share for every generation trained from now on
    let practice_changed = resuming && (s.practice_dirs != stored.practice_dirs || s.practice_share != stored.practice_share);
    if resuming {
        if has("--init") || has("--new") || has("--preview") || has("--init-seed") {
            fail(&format!("{} already holds a loop; its first network is {}", out.display(), net_path(&out, 0).display()));
        }
        let changed: Vec<&str> = given.iter().map(|(k, _)| k.as_str()).filter(|k| *k != "--out" && !RESUMABLE.contains(k)).collect();
        let mut probe = s.clone();
        (probe.gens, probe.workers) = (stored.gens, stored.workers);
        (probe.practice_dirs, probe.practice_share) = (stored.practice_dirs.clone(), stored.practice_share);
        probe.practice_held_out_every = stored.practice_held_out_every;
        if probe != stored {
            fail(&format!("on a resume only --gens, --workers, --selfplay-bin, --practice-dir, --practice-share and --practice-held-out-every may change; these differ from {}: \
                           {changed:?}", loop_json.display()));
        }
        if practice_changed {
            check_practice(&s);
            let dirs: Vec<PathBuf> = s.practice_dirs.iter().map(PathBuf::from).collect();
            cardnet_train::record_files(&dirs).unwrap_or_else(|e| fail(&format!("--practice-dir: {e}")));
        }
    } else {
        if s.tasks_dir.is_empty() || s.encoder.is_empty() {
            fail(&format!("a new loop needs --tasks-dir and --encoder\n{USAGE}"));
        }
        if s.window == 0 || s.workers == 0 || s.threads == 0 || s.batch == 0 || s.sims == 0 || !(s.passes > 0.0) {
            fail("--window, --workers, --threads, --batch, --sims and --passes must be positive");
        }
        check_practice(&s);
        MulliganMode::parse(&s.mulligan).unwrap_or_else(|e| fail(&e));
        if !cardnet_pilot::is_cardnet(Path::new(&s.encoder)).map(|c| !c).unwrap_or(true) {
            fail("--encoder is the observer's encoder file, not a network");
        }
        std::fs::create_dir_all(&out).unwrap_or_else(|e| fail(&format!("{}: {e}", out.display())));
        if std::fs::read_dir(&out).map(|d| d.count() > 0).unwrap_or(false) {
            fail(&format!("{} is not empty and holds no loop.json; a new loop is written to a new folder", out.display()));
        }
    }
    let selfplay_bin = selfplay_bin.unwrap_or_else(|| {
        std::env::current_exe().map(|e| e.with_file_name("az_selfplay")).unwrap_or_else(|e| fail(&format!("this program's path: {e}")))
    });
    if !selfplay_bin.exists() {
        fail(&format!("{}: no az_selfplay binary (give --selfplay-bin)", selfplay_bin.display()));
    }
    if !resuming {
        let what = initial_net(&out, &init, has("--new"), has("--preview"), init_seed, &tokens);
        let lj = json!({"format": LOOP_FORMAT, "settings": s, "initial_net": what, "created": now(),
                        "recipe": "docs/CARDNET.md 4: the P4 recipe unless the settings say otherwise",
                        "tokens_sha256": cardnet_pilot::tokens_sha256(), "encoder_sha256": sha256_file(&s.encoder).unwrap_or_default(),
                        "engine": record::engine_identity(), "command": std::env::args().collect::<Vec<_>>()});
        std::fs::write(&loop_json, serde_json::to_string_pretty(&lj).expect("json") + "\n").unwrap_or_else(|e| fail(&e.to_string()));
    }
    // where to start
    let lines = finished(&out);
    let last = lines.iter().filter_map(|l| l["gen"].as_u64()).max().unwrap_or(0) as usize;
    if resuming && (s.gens != stored.gens || s.workers != stored.workers || practice_changed) {
        // the stored settings follow the resumable changes; a practice refresh starts with the next generation trained
        let mut v: Value = serde_json::from_str(&std::fs::read_to_string(&loop_json).expect("read before")).expect("parsed before");
        v["settings"] = json!(s);
        let mut note = json!({"at": now(), "gens": s.gens, "workers": s.workers});
        if practice_changed {
            note["practice"] = json!({"from_gen": last + 1, "dirs": s.practice_dirs, "share": s.practice_share,
                                      "was": {"dirs": stored.practice_dirs, "share": stored.practice_share}});
            let mut history = v["practice_history"].as_array().cloned().unwrap_or_default();
            if history.is_empty() {
                // the loop's first setting, from generation 1 (its files as they were are not known)
                let mut first = practice_entry(1, &stored, false);
                first["at"] = v["created"].clone();
                history.push(first);
            }
            history.push(practice_entry(last + 1, &s, true));
            v["practice_history"] = json!(history);
            say(&out, &format!("practice refresh: from generation {} on, share {} of {:?} (was share {} of {:?})", last + 1, s.practice_share,
                               s.practice_dirs, stored.practice_share, stored.practice_dirs));
        }
        v["resumed"] = json!(v["resumed"].as_array().cloned().unwrap_or_default().into_iter().chain([note]).collect::<Vec<_>>());
        std::fs::write(&loop_json, serde_json::to_string_pretty(&v).expect("json") + "\n").unwrap_or_else(|e| fail(&e.to_string()));
    }
    if last > 0 && !net_path(&out, last).exists() {
        fail(&format!("generation {last} is logged as finished but {} is missing", net_path(&out, last).display()));
    }
    if !net_path(&out, 0).exists() {
        fail(&format!("{} is missing", net_path(&out, 0).display()));
    }
    say(&out, &format!("cardnet_loop: {} generations{}, {} done; {} workers, {}/{} simulations (full {}), window {}, {} passes, lr {}, q-weight {}, \
                        engine {}{}", s.gens, if resuming { " (resumed)" } else { "" }, last, s.workers, s.sims, s.fast_sims, s.full_prob, s.window,
                       s.passes, s.lr, s.q_weight, &record::ENGINE_COMMIT[..record::ENGINE_COMMIT.len().min(12)],
                       if record::ENGINE_DIRTY == "true" { " (dirty)" } else { "" }));
    let tasks_dir = PathBuf::from(&s.tasks_dir);
    for g in (last + 1)..=s.gens {
        let gd = gen_dir(&out, g);
        let tdir = tasks_dir.join(format!("gen-{g:03}"));
        let tasks = tdir.join("tasks.jsonl");
        if !tasks.exists() {
            fail(&format!("generation {g}: no task file {}", tasks.display()));
        }
        let combo = combo_of(&tdir).unwrap_or_else(|e| fail(&e));
        let (prev, next) = (net_path(&out, g - 1), net_path(&out, g));
        if next.exists() {
            say(&out, &format!("gen {g}: {} was saved without its log line; training again", next.display()));
            remove_net(&next);
        }
        std::fs::create_dir_all(&gd).unwrap_or_else(|e| fail(&format!("{}: {e}", gd.display())));
        let sp = gd.join("selfplay");
        // ---- self-play
        if !sp.join("summary.json").exists() {
            if sp.exists() {
                say(&out, &format!("gen {g}: removing the partial self-play {}", sp.display()));
                std::fs::remove_dir_all(&sp).unwrap_or_else(|e| fail(&format!("{}: {e}", sp.display())));
            }
            let mut cmd = Command::new(&selfplay_bin);
            cmd.arg("--tasks").arg(&tasks).arg("--out").arg(&sp).arg("--net").arg(&prev).arg("--encoder").arg(&s.encoder);
            for (k, v) in [("--workers", s.workers.to_string()), ("--sims", s.sims.to_string()), ("--fast-sims", s.fast_sims.to_string()),
                           ("--full-prob", s.full_prob.to_string()), ("--cpuct", s.cpuct.to_string()), ("--fpu", s.fpu.to_string()),
                           ("--alpha", s.alpha.to_string()), ("--eps", s.eps.to_string()), ("--temp-moves", s.temp_moves.to_string()),
                           ("--mulligan", s.mulligan.clone()), ("--max-plies", s.max_plies.to_string()),
                           ("--made-by", format!("cardnet_loop generation {g}"))] {
                cmd.arg(k).arg(v);
            }
            if let Some(l) = s.limit {
                cmd.arg("--limit").arg(l.to_string());
            }
            if !s.verify {
                cmd.arg("--no-verify");
            }
            if let Some((links, force, kinds)) = &combo {
                cmd.arg("--combo-links").arg(links).arg("--combo-force").arg(force.to_string());
                if !kinds.is_empty() {
                    cmd.arg("--combo-kinds").arg(kinds.join(","));
                }
            }
            cmd.arg("--timing");
            let log = std::fs::File::create(gd.join("selfplay.log")).unwrap_or_else(|e| fail(&e.to_string()));
            let log2 = log.try_clone().unwrap_or_else(|e| fail(&e.to_string()));
            say(&out, &format!("gen {g}: self-play with {} on {}", prev.display(), tasks.display()));
            let status = cmd.stdout(log).stderr(log2).status().unwrap_or_else(|e| fail(&format!("{}: {e}", selfplay_bin.display())));
            if !status.success() {
                fail(&format!("gen {g}: az_selfplay failed ({status}); see {}", gd.join("selfplay.log").display()));
            }
        }
        let sum: Value = serde_json::from_str(&std::fs::read_to_string(sp.join("summary.json")).unwrap_or_else(|e| fail(&e.to_string())))
            .unwrap_or_else(|e| fail(&format!("{}: {e}", sp.join("summary.json").display())));
        let (errors, replays) = (sum["errors"].as_u64().unwrap_or(0), sum["verify_failed"].as_u64().unwrap_or(0));
        if errors > 0 || replays > 0 {
            fail(&format!("gen {g}: self-play had {errors} errors and {replays} failed replays (a defect: the loop stops); see {}", sp.display()));
        }
        say(&out, &format!("gen {g}: {} games, {} decisions, {:.0}s ({:.0} games/hour)", sum["games"], sum["decisions_recorded"],
                           sum["wall_seconds"].as_f64().unwrap_or(0.0), sum["games_per_hour"].as_f64().unwrap_or(0.0)));
        // ---- training on the window
        let first = g.saturating_sub(s.window - 1).max(1);
        let window: Vec<PathBuf> = (first..=g).map(|k| gen_dir(&out, k).join("selfplay")).collect();
        let t0 = Instant::now();
        let mut net = CardNet::load(&prev).and_then(|n|n.migrate_public_effects()).unwrap_or_else(|e| fail(&e));
        let fit = Fit { cfg: &net.cfg, tokens: &tokens };
        let records = Records::load(&window, Some(&fit), s.threads).unwrap_or_else(|e| fail(&format!("gen {g}: {e}")));
        let practice_dirs: Vec<PathBuf> = s.practice_dirs.iter().map(PathBuf::from).collect();
        let practice = (!practice_dirs.is_empty())
            .then(|| Records::load(&practice_dirs, Some(&fit), s.threads).unwrap_or_else(|e| fail(&format!("gen {g}: practice: {e}"))));
        let ts = TrainSettings { allow_legacy_effects:false, passes: s.passes, batch: s.batch, lr: s.lr, wd: s.wd, value_weight: s.value_weight, q_weight: s.q_weight,
                                 seed: s.seed.wrapping_add(g as u64), threads: s.threads, held_out_every: s.held_out_every,
                                 practice_held_out_every: s.practice_held_out_every };
        say(&out, &format!("gen {g}: training {} on {} records of generations {first}-{g} ({:.0} MB){}", prev.display(), records.len(),
                           records.bytes() as f64 / 1e6,
                           practice.as_ref().map_or(String::new(), |p| format!(", practice share {} of {} practice records", s.practice_share, p.len()))));
        let mix = practice.as_ref().map(|data| Practice { data, share: s.practice_share });
        let rec = cardnet_train::train_full(&mut net, &tokens, &records, mix.as_ref(), &ts,
                                            &model::ResidualOpts { decay: s.residual_decay, drop: s.residual_drop }, &mut |line| say(&out, &format!("gen {g}: {}", line.trim_start())))
            .unwrap_or_else(|e| fail(&format!("gen {g}: training failed: {e}")));
        drop(mix);
        drop(practice);
        drop(records);
        let extra = vec![("made_by".to_string(), J::str(format!("cardnet_loop generation {g}"))), ("generation".to_string(), J::Int(g as i64)),
                         ("init".to_string(), J::from_value(&json!({"file": prev.display().to_string(), "sha256": sha256_file(&prev).unwrap_or_default(), "generation": g - 1}))),
                         ("trained_on".to_string(), J::Arr(window.iter().map(|w| J::str(w.display().to_string())).collect())),
                         ("tokens_sha256".to_string(), J::str(cardnet_pilot::tokens_sha256())), ("training".to_string(), J::from_value(&rec))];
        net.save(&next, extra).unwrap_or_else(|e| fail(&e));
        let train_secs = t0.elapsed().as_secs_f64();
        std::fs::write(gd.join("train.json"), serde_json::to_string_pretty(&json!({"net": next.display().to_string(),
            "net_sha256": sha256_file(&next).unwrap_or_default(), "training": rec, "seconds": train_secs})).expect("json") + "\n")
            .unwrap_or_else(|e| fail(&e.to_string()));
        // ---- prune the records no later training reads
        let mut pruned = Vec::new();
        if s.prune {
            for k in 1..=(g + 1).saturating_sub(s.window) {
                let d = gen_dir(&out, k).join("selfplay");
                let files: Vec<PathBuf> = std::fs::read_dir(&d).map(|it| it.filter_map(|e| e.ok().map(|e| e.path()))
                    .filter(|p| p.extension().is_some_and(|x| x == "cnr")).collect()).unwrap_or_default();
                if !files.is_empty() {
                    for f in files {
                        let _ = std::fs::remove_file(f);
                    }
                    pruned.push(k);
                }
            }
        }
        let last_pass = rec["per_pass"].as_array().and_then(|p| p.last()).cloned().unwrap_or(Value::Null);
        let line = json!({
            "gen": g, "net": next.display().to_string(), "net_sha256": sha256_file(&next).unwrap_or_default(), "init": prev.display().to_string(),
            "tasks": tasks.display().to_string(), "tasks_sha256": sha256_file(&tasks).unwrap_or_default(),
            "combo": combo.as_ref().map(|(l, f, k)| json!({"links": l.display().to_string(), "force": f, "deck_kinds": k})),
            "selfplay": {"games": sum["games"], "completed": sum["completed"], "draws": sum["draws"], "ply_limit": sum["ply_limit"],
                         "errors": sum["errors"], "decisions": sum["decisions_recorded"], "assisted": sum["assisted_decisions"],
                         "seconds": sum["wall_seconds"], "games_per_hour": sum["games_per_hour"], "mean_plies": sum["mean_plies"],
                         "timing_per_decision_us": sum["timing"]["per_decision_us"]},
            "train": {"window": [first, g], "records": rec["records"]["decisions"], "train": rec["records"]["train"],
                      "held_out": rec["records"]["held_out"], "steps": rec["steps"], "seed": ts.seed, "seconds": train_secs,
                      "train_seconds": rec["train_seconds"], "examples_per_hour": rec["examples_per_hour"],
                      "last_pass": last_pass["train"], "held_out_start": rec["held_out_start"], "held_out_end": rec["held_out_end"],
                      "practice": rec.get("practice").map(|p| json!({"dirs": s.practice_dirs, "share": p["share"], "records": p["records"],
                          "train": p["train"], "held_out": p["held_out"], "drawn": p["drawn"], "drawn_value_only": p["drawn_value_only"],
                          "held_out_start": p["held_out_start"], "held_out_end": p["held_out_end"], "by_kind": practice_kinds(p)}))},
            "pruned": pruned, "finished_at": now(),
        });
        let mut f = std::fs::OpenOptions::new().create(true).append(true).open(out.join("gens.jsonl")).unwrap_or_else(|e| fail(&e.to_string()));
        writeln!(f, "{line}").unwrap_or_else(|e| fail(&e.to_string()));
        let ho = &rec["held_out_end"];
        let held = if ho.is_null() {
            "no held-out decisions".to_string()
        } else {
            format!("held out value {:.4} policy {:.4}", ho["value_loss"].as_f64().unwrap_or(f64::NAN), ho["policy_loss"].as_f64().unwrap_or(f64::NAN))
        };
        say(&out, &format!("gen {g}: done: {} saved in {train_secs:.0}s ({:.0} training examples/hour); {held}{}",
                           next.display(), rec["examples_per_hour"].as_f64().unwrap_or(0.0),
                           if pruned.is_empty() { String::new() } else { format!("; pruned the records of generations {pruned:?}") }));
    }
    say(&out, &format!("cardnet_loop: {} generations finished", s.gens.max(last)));
}
