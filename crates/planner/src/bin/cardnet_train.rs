//! Trains a CardNet on self-play records (docs/CARDNET.md 4; crate::cardnet_train).
//!
//! ```text
//! cardnet_train (--init NET.json | --new [--reader tokens|parts] [--preview] [--init-seed S]) --out NET.json [--data PATH ...]
//!               [--passes 4] [--batch 512] [--lr 1e-4] [--wd 1e-4] [--q-weight 0.5] [--value-weight 1] [--threads T]
//!               [--seed S] [--held-out-every 20] [--residual-decay 0] [--residual-drop 0] [--generation G] [--made-by TEXT]
//!               [--stats FILE] [--practice PATH ... --practice-share F]
//! cardnet_train --identity
//! ```
//!
//! `--data`: record files (crate::cardnet::record: bin az_selfplay's `obs-NN.cnr` with a CardNet, bin cardnet_reencode's)
//! or folders of them (every `.cnr` file in name order), for example the self-play folders of a window of generations.
//! Every record is checked against the network and the card token table before training. `--init`: the network to
//! train from (a CardNet file; its vocabulary must be the built-in card token table's); `--new`: a fresh network of the
//! design's sizes (`CardNetConfig::new`, version 4's move numbers, or version 5's with `--preview`) for the built-in
//! card token table, drawn from `--init-seed` (default 0), with the card reader `--reader` (docs/CARDNET.md: `tokens`,
//! section 1's, the default; `parts`, 9.1's, over the built-in parts table at the default part widths). Without `--data`,
//! `--new` writes the fresh network untrained.
//!
//! The parts reader's residual (docs/CARDNET.md 9.1; errors for a network with the token reader): `--residual-decay`,
//! E_full's own decay (each value shrinks by lr x decay x itself a step, decoupled from its gradient); `--residual-drop
//! P`, each card's whole residual left out of a batch with probability P. Both 0 by default. CARDNET_RESIDUAL (the
//! evaluation switch, crate::cardnet_pilot) does not apply to training.
//!
//! Training (crate::cardnet_train `train`): `--passes` passes over the training decisions of batches of `--batch`
//! drawn with replacement from `--seed`'s stream, Adam with `--lr` and weight decay `--wd`, value target (1 - q) z + q
//! root value; about one deal in `--held-out-every` (by pair id) held out and evaluated before training and after every
//! pass. Defaults: the P4 recipe (lr 1e-4, 4 passes, q-weight 0.5, batch 512, wd 1e-4). Deterministic for a seed and a
//! thread count. Writes `--out` (the network's header with `training`, `init`, `trained_on`, `generation`, `made_by`) and
//! its `.bin`, and the stats JSON (`--stats`, default OUT with `.stats.json`): the training record, the output's sha256.
//!
//! `--practice`: practice records (bin cardnet_practice's `practice-*.cnr`, origins 2 and 3; files or folders, as
//! `--data`), checked like the self-play records. `--practice-share F` (default 0) draws round(F x batch) examples of every
//! batch from them (crate::cardnet_train `train_mixed`: their own stream, the step count unchanged, a value-only
//! example's policy ignored, the practice held-out statistics after every pass). With a share of 0 the network trained is
//! bit for bit the one trained without `--practice`. The training record's `practice.by_file` and `practice.by_kind`
//! (docs/CARDNET.md 9.11) count the draws per practice file and per kind (a file `practice-<kind>-<property>.cnr`; older
//! files are kind "unsplit"), with the held-out statistics before and after training; each kind's `top1_reliable_end`, the
//! held-out top-1 agreement on reliable positions, is printed at the end.
use std::path::PathBuf;

use lorcana_planner::cardnet::model::{self, CardNet, CardNetConfig, ResidualOpts};
use lorcana_planner::cardnet::obs::N_SCALARS;
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_pilot;
use lorcana_planner::cardnet_train::{self, Fit, Practice, Records, TrainSettings};
use lorcana_planner::net::sha256_file;
use lorcana_planner::pycompat::J;
use lorcana_planner::record;
use serde_json::{json, Value};

const USAGE: &str = "cardnet_train (--init NET.json | --new [--reader tokens|parts] [--preview] [--init-seed S]) --out NET.json \
[--data PATH ...] [--passes 4] [--batch 512] [--lr 1e-4] [--wd 1e-4] [--q-weight 0.5] [--value-weight 1] [--threads T] [--seed S] \
[--held-out-every 20] [--residual-decay 0] [--residual-drop 0] [--generation G] [--made-by TEXT] [--stats FILE] \
[--practice PATH ... --practice-share F] | --identity";

fn fail(msg: &str) -> ! {
    eprintln!("cardnet_train: {msg}");
    std::process::exit(2)
}

fn main() {
    let mut args = std::env::args().skip(1).peekable();
    let (mut init, mut new, mut preview, mut init_seed, mut out, mut stats) = (None::<PathBuf>, false, false, 0u64, None::<PathBuf>, None::<PathBuf>);
    let (mut data, mut generation, mut made_by) = (Vec::<PathBuf>::new(), None::<i64>, String::new());
    let (mut reader, mut residual) = (None::<String>, ResidualOpts::default());
    let (mut practice, mut practice_share) = (Vec::<PathBuf>::new(), 0f64);
    let mut s = TrainSettings { threads: std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4).saturating_sub(2).max(1),
                                ..TrainSettings::default() };
    while let Some(a) = args.next() {
        let mut val = |name: &str| args.next().unwrap_or_else(|| fail(&format!("{name} needs a value\n{USAGE}")));
        fn num<T: std::str::FromStr>(name: &str, v: String) -> T {
            v.parse().unwrap_or_else(|_| fail(&format!("{name}: not a number: {v}")))
        }
        match a.as_str() {
            "--init" => init = Some(PathBuf::from(val("--init"))),
            "--new" => new = true,
            "--preview" => preview = true,
            "--init-seed" => init_seed = num("--init-seed", val("--init-seed")),
            "--out" => out = Some(PathBuf::from(val("--out"))),
            "--stats" => stats = Some(PathBuf::from(val("--stats"))),
            "--data" => {
                data.push(PathBuf::from(val("--data")));
                while args.peek().is_some_and(|x| !x.starts_with("--")) {
                    data.push(PathBuf::from(args.next().expect("peeked")));
                }
            }
            "--practice" => {
                practice.push(PathBuf::from(val("--practice")));
                while args.peek().is_some_and(|x| !x.starts_with("--")) {
                    practice.push(PathBuf::from(args.next().expect("peeked")));
                }
            }
            "--practice-share" => practice_share = num("--practice-share", val("--practice-share")),
            "--practice-held-out-every" => s.practice_held_out_every = num("--practice-held-out-every", val("--practice-held-out-every")),
            "--passes" => s.passes = num("--passes", val("--passes")),
            "--batch" => s.batch = num("--batch", val("--batch")),
            "--lr" => s.lr = num("--lr", val("--lr")),
            "--wd" => s.wd = num("--wd", val("--wd")),
            "--q-weight" => s.q_weight = num("--q-weight", val("--q-weight")),
            "--value-weight" => s.value_weight = num("--value-weight", val("--value-weight")),
            "--threads" => s.threads = num("--threads", val("--threads")),
            "--seed" => s.seed = num("--seed", val("--seed")),
            "--held-out-every" => s.held_out_every = num("--held-out-every", val("--held-out-every")),
            "--reader" => reader = Some(val("--reader")),
            "--residual-decay" => residual.decay = num("--residual-decay", val("--residual-decay")),
            "--residual-drop" => residual.drop = num("--residual-drop", val("--residual-drop")),
            "--generation" => generation = Some(num("--generation", val("--generation"))),
            "--made-by" => made_by = val("--made-by"),
            "--identity" => {
                println!("{}", record::engine_identity());
                return;
            }
            "-h" | "--help" => {
                println!("{USAGE}");
                return;
            }
            other => fail(&format!("unknown argument {other}\n{USAGE}")),
        }
    }
    let out = out.unwrap_or_else(|| fail(&format!("--out NET.json is required\n{USAGE}")));
    if init.is_some() == new {
        fail(&format!("give exactly one of --init NET.json and --new\n{USAGE}"));
    }
    if preview && !new {
        fail("--preview is for --new (a network's file says whether it reads the preview)");
    }
    if reader.is_some() && !new {
        fail("--reader is for --new (a network's file says which reader it has)");
    }
    let parts = match reader.as_deref() {
        None | Some("tokens") => false,
        Some("parts") => true,
        Some(r) => fail(&format!("--reader {r}: tokens or parts")),
    };
    if std::env::var(lorcana_planner::cardnet_pilot::RESIDUAL_ENV).is_ok_and(|v| v == "off") {
        eprintln!("cardnet_train: {}=off switches the residual off for evaluation only; training reads it as usual",
                  lorcana_planner::cardnet_pilot::RESIDUAL_ENV);
    }
    if data.is_empty() && !new {
        fail("--data PATH is required to train (without it, --new writes a fresh network)");
    }
    if s.batch == 0 || s.threads == 0 || !(s.passes > 0.0) {
        fail("--batch, --threads and --passes must be positive");
    }
    if !(0.0..1.0).contains(&practice_share) {
        fail("--practice-share is a share of each batch, at least 0 and below 1");
    }
    if practice_share > 0.0 && practice.is_empty() {
        fail("--practice-share needs --practice PATH (the practice records)");
    }
    if !practice.is_empty() && data.is_empty() {
        fail("--practice mixes into training: give --data PATH as well");
    }
    let tokens = CardTokens::builtin();
    let (mut net, init_what): (CardNet, Value) = match &init {
        Some(p) => {
            let net = CardNet::load(p).unwrap_or_else(|e| fail(&e));
            net.check_tokens(&tokens).unwrap_or_else(|e| fail(&format!("{}: {e}", p.display())));
            // where the earlier network came from, as its header says (not its whole training record)
            let h = model::read_header(p).unwrap_or(Value::Null);
            (net, json!({"file": p.display().to_string(), "sha256": sha256_file(p).unwrap_or_default(),
                         "generation": h.get("generation").cloned().unwrap_or(Value::Null),
                         "made_by": h.get("made_by").cloned().unwrap_or(Value::Null)}))
        }
        None => {
            let cfg = CardNetConfig::new(N_SCALARS, tokens.vocabulary.len(), preview, init_seed);
            let net = if parts { CardNet::init_parts(cfg, &tokens) } else { CardNet::init(cfg, &tokens) }.unwrap_or_else(|e| fail(&e));
            let kind = net.reader.kind();
            (net, json!({"new": true, "seed": init_seed, "preview": preview, "reader": kind}))
        }
    };
    // New training always consumes the generic effects contract. Loading G8 here
    // is a function-preserving migration, not permission to silently ignore new inputs.
    net=net.migrate_public_effects().unwrap_or_else(|e|fail(&e));
    residual.check(&net.reader).unwrap_or_else(|e| fail(&e));
    let mut extra: Vec<(String, J)> = Vec::new();
    if let Some(parent) = out.parent().filter(|p| !p.as_os_str().is_empty()) {
        std::fs::create_dir_all(parent).unwrap_or_else(|e| fail(&format!("{}: {e}", parent.display())));
    }
    let training = if data.is_empty() {
        println!("cardnet_train: a fresh network ({} parameters, {} reader), not trained", net.params.len(), net.reader.kind());
        Value::Null
    } else {
        let t0 = std::time::Instant::now();
        let fit = Fit { cfg: &net.cfg, tokens: &tokens };
        let records = Records::load(&data, Some(&fit), s.threads).unwrap_or_else(|e| fail(&e));
        let usable = records.usable.iter().filter(|&&u| u).count();
        println!("cardnet_train: {} records ({usable} usable, {:.0} MB) from {} file(s), read and checked in {:.1}s; {} parameters ({} reader), {} threads",
                 records.len(), records.bytes() as f64 / 1e6, records.files.len(), t0.elapsed().as_secs_f64(), net.params.len(), net.reader.kind(),
                 s.threads);
        let practice_records = (!practice.is_empty()).then(|| {
            let p = Records::load(&practice, Some(&fit), s.threads).unwrap_or_else(|e| fail(&format!("--practice: {e}")));
            let o = p.origins(&(0..p.len()).collect::<Vec<_>>());
            println!("cardnet_train: {} practice records ({} reliable, {} value-only) from {} file(s), {:.0} MB; share {practice_share}",
                     p.len(), o[2], o[3], p.files.len(), p.bytes() as f64 / 1e6);
            p
        });
        let mix = practice_records.as_ref().map(|data| Practice { data, share: practice_share });
        cardnet_train::train_full(&mut net, &tokens, &records, mix.as_ref(), &s, &residual, &mut |line| println!("{line}")).unwrap_or_else(|e| fail(&e))
    };
    extra.push(("made_by".into(), J::str(if made_by.is_empty() { "cardnet_train".to_string() } else { made_by })));
    extra.push(("generation".into(), generation.map_or(J::Null, J::Int)));
    extra.push(("init".into(), J::from_value(&init_what)));
    extra.push(("trained_on".into(), J::Arr(data.iter().map(|d| J::str(d.display().to_string())).collect())));
    if !practice.is_empty() {
        extra.push(("practice".into(), J::from_value(&json!({"paths": practice.iter().map(|d| d.display().to_string()).collect::<Vec<_>>(),
                                                               "share": practice_share}))));
    }
    extra.push(("tokens_sha256".into(), J::str(cardnet_pilot::tokens_sha256())));
    if let model::Reader::Parts(p) = &net.reader {
        extra.push(("parts_sha256".into(), J::str(p.parts_sha256.clone())));
    }
    extra.push(("training".into(), J::from_value(&training)));
    net.save(&out, extra).unwrap_or_else(|e| fail(&e));
    let stats_path = stats.unwrap_or_else(|| out.with_extension("stats.json"));
    let st = json!({
        "format": "lorcana-cardnet-train/1",
        "out": out.display().to_string(), "out_sha256": sha256_file(&out).unwrap_or_default(),
        "bin_sha256": sha256_file(out.with_extension("bin")).unwrap_or_default(),
        "init": init_what, "data": data.iter().map(|d| d.display().to_string()).collect::<Vec<_>>(),
        "practice": practice.iter().map(|d| d.display().to_string()).collect::<Vec<_>>(), "practice_share": practice_share,
        "config": {"d_tok": net.cfg.d_tok, "d_card": net.cfg.d_card, "d_ent": net.cfg.d_ent, "d_known": net.cfg.d_known, "d_pend": net.cfg.d_pend,
                   "h1": net.cfg.h1, "h2": net.cfg.h2, "p": net.cfg.p, "n_scalars": net.cfg.n_scalars, "move_nums": net.cfg.move_nums,
                   "vocab": net.cfg.vocab, "parameters": net.params.len(), "reader": net.reader.kind()},
        "tokens_sha256": cardnet_pilot::tokens_sha256(),
        "training": training,
        "engine": record::engine_identity(),
        "command": std::env::args().collect::<Vec<_>>(),
    });
    std::fs::write(&stats_path, serde_json::to_string_pretty(&st).expect("json") + "\n").unwrap_or_else(|e| fail(&format!("{}: {e}", stats_path.display())));
    if let (Some(a), Some(b)) = (st["training"]["held_out_start"].as_object(), st["training"]["held_out_end"].as_object()) {
        println!("cardnet_train: {}: held out value {:.4} -> {:.4}, policy {:.4} -> {:.4}; {:.0} training examples/hour",
                 out.display(), a["value_loss"].as_f64().unwrap_or(f64::NAN), b["value_loss"].as_f64().unwrap_or(f64::NAN),
                 a["policy_loss"].as_f64().unwrap_or(f64::NAN), b["policy_loss"].as_f64().unwrap_or(f64::NAN),
                 st["training"]["examples_per_hour"].as_f64().unwrap_or(0.0));
    } else {
        println!("cardnet_train: wrote {}", out.display());
    }
    // the practice records per kind (crate::cardnet_train `practice.by_kind`): draws, and the held-out reliable positions'
    // top-1 agreement, the curriculum's advance statistic
    for (kind, v) in st["training"]["practice"]["by_kind"].as_object().into_iter().flatten() {
        let top1 = |k: &str| v[k].as_f64().map_or("-".to_string(), |x| format!("{x:.3}"));
        println!("cardnet_train: practice {kind:<9} drawn {:>7} (value-only {:>7}); held-out reliable {:>4}: top-1 {} -> {}", v["drawn"], v["drawn_value_only"],
                 v["held_out_reliable"], top1("top1_reliable_start"), top1("top1_reliable_end"));
    }
}
