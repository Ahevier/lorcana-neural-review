//! Training for the AlphaZero-style network (crate::az_train; Nov 22, 2026): planner/az_train.py's command line,
//! in Rust, so the move features exist in az.rs only and training needs no Python.
//!
//! ```text
//! az_train init --encoder ENC.json --out NET.json [--h1 256 --h2 128 --p 64] [--seed S] [--moves 1|2|3|4|5]
//! az_train train --data DIR [DIR ...] --init NET.json --encoder ENC.json --out NET.json
//!          [--steps N | --passes P] [--batch 512] [--lr 1e-3] [--wd 1e-4] [--value-weight 1] [--q-weight 0]
//!          [--standardize] [--seed S] [--generation G] [--made-by TEXT] [--allow-v1-records] [--clip-positions]
//!          [--threads T]
//! az_train parity --probe PROBE.jsonl --encoder ENC.json [--net NET.json]
//! az_train split --data DIR [DIR ...] --encoder ENC.json [--clip-positions]
//! az_train grads --data DIR [DIR ...] --init NET.json --encoder ENC.json --out GRADS.json [--batch B] [--seed S]
//!          [--value-weight W] [--q-weight Q] [--standardize] [--clip-positions] [--threads T]
//! az_train --identity
//! ```
//!
//! `init` and `train` take Python's options and write the same files: the network header (`lorcana-az-net/1`, in
//! Python's json layout and key order) with, for `train`, the `training` record (steps, validation start and end,
//! running averages, seconds; plus `trainer`: this program, its build and its threads). With the same seed `train`
//! samples the same batches as Python (numpy's default_rng stream); the arithmetic agrees within float32 rounding, not
//! bit for bit (crate::az_train). `init`'s random weights are not numpy's: a fresh network differs from Python's of the
//! same seed (He-scaled hidden layers and zero output layers either way). `--threads` splits each batch into that many
//! parts (default 1); the result depends on it only through the order of the gradient sums. `init --moves` takes any
//! version 1-5 (as Python's does).
//!
//! `parity` checks a bin az_probe file: every feature vector against az.rs `move_features` (sha256 of its float32
//! bytes), and with `--net` the value and logits against this trainer's own forward pass (the network the trainer
//! computes against the network the search computes, az.rs AzNet).
//!
//! `split` and `grads` are for checks against planner/az_net.py: `split` prints the train/validation split's sizes and
//! the sha256 of each id list (little-endian u64); `grads` writes the loss statistics and gradients of the first
//! training batch `train` would draw with `--seed` (the gradients as a network file: each array's gradient in the
//! file's layout, mean and std the network's) and prints the statistics.
use std::collections::HashMap;
use std::path::{Path, PathBuf};

use lorcana_planner::az::{move_dim, move_features, MoveCode, PermCode, EXTRAS5, MOVES_V1, MOVES_V5};
use lorcana_planner::az_train::{self, forward, load_net, save_net, stats_json, Batch, Data, Net, Stepper, TrainOpts, VALIDATION_EVERY};
use lorcana_planner::encode::Encoder;
use lorcana_planner::net::{sha256_file, sha256_hex};
use lorcana_planner::pycompat::{commas, dumps_line, J, Pcg64};
use lorcana_planner::record;

const USAGE: &str = "usage:
  az_train init --encoder ENC.json --out NET.json [--h1 256 --h2 128 --p 64] [--seed S] [--moves 1|2|3|4|5]
  az_train train --data DIR [DIR ...] --init NET.json --encoder ENC.json --out NET.json [--steps N | --passes P]
           [--batch 512] [--lr 1e-3] [--wd 1e-4] [--value-weight 1] [--q-weight 0] [--standardize] [--seed S]
           [--generation G] [--made-by TEXT] [--allow-v1-records] [--clip-positions] [--threads T]
  az_train parity --probe PROBE.jsonl --encoder ENC.json [--net NET.json]
  az_train split --data DIR [DIR ...] --encoder ENC.json [--clip-positions]
  az_train grads --data DIR [DIR ...] --init NET.json --encoder ENC.json --out GRADS.json [--batch B] [--seed S]
           [--value-weight W] [--q-weight Q] [--standardize] [--clip-positions] [--threads T]
  az_train --identity";

/// A usage error (argparse's exit status 2).
fn usage(msg: &str) -> ! {
    eprintln!("{USAGE}\naz_train: error: {msg}");
    std::process::exit(2)
}

/// A failure (Python's sys.exit(message) and uncaught errors: status 1).
fn fail(msg: &str) -> ! {
    eprintln!("{msg}");
    std::process::exit(1)
}

#[derive(Clone, Copy, PartialEq)]
enum Arity {
    Flag,
    One,
    Many,
}

/// The options of one subcommand: name -> values (a flag has none; a repeated option keeps its last values).
struct Opts {
    v: HashMap<String, Vec<String>>,
}

impl Opts {
    fn parse(spec: &[(&str, Arity)], args: &[String]) -> Opts {
        let mut v = HashMap::new();
        let mut k = 0;
        while k < args.len() {
            let (name, inline) = match args[k].split_once('=') {
                Some((n, val)) if args[k].starts_with("--") => (n.to_string(), Some(val.to_string())),
                _ => (args[k].clone(), None),
            };
            let arity = spec.iter().find(|s| s.0 == name).map(|s| s.1).unwrap_or_else(|| usage(&format!("unrecognized argument {name}")));
            k += 1;
            let mut vals = Vec::new();
            match arity {
                Arity::Flag => {
                    if inline.is_some() {
                        usage(&format!("{name} takes no value"));
                    }
                }
                Arity::One => match inline {
                    Some(x) => vals.push(x),
                    None => {
                        let x = args.get(k).filter(|a| !a.starts_with("--")).unwrap_or_else(|| usage(&format!("{name} expects a value")));
                        vals.push(x.clone());
                        k += 1;
                    }
                },
                Arity::Many => {
                    if let Some(x) = inline {
                        vals.push(x);
                    }
                    while k < args.len() && !args[k].starts_with("--") {
                        vals.push(args[k].clone());
                        k += 1;
                    }
                    if vals.is_empty() {
                        usage(&format!("{name} expects at least one value"));
                    }
                }
            }
            v.insert(name, vals);
        }
        Opts { v }
    }

    fn has(&self, name: &str) -> bool {
        self.v.contains_key(name)
    }

    fn str(&self, name: &str) -> Option<String> {
        self.v.get(name).and_then(|x| x.first().cloned())
    }

    fn need(&self, name: &str) -> String {
        self.str(name).unwrap_or_else(|| usage(&format!("the following arguments are required: {name}")))
    }

    fn many(&self, name: &str) -> Vec<String> {
        self.v.get(name).cloned().unwrap_or_else(|| usage(&format!("the following arguments are required: {name}")))
    }

    fn num<T: std::str::FromStr>(&self, name: &str, default: T) -> T {
        match self.str(name) {
            None => default,
            Some(s) => s.parse().unwrap_or_else(|_| usage(&format!("argument {name}: invalid value: {s:?}"))),
        }
    }
}

fn load_encoder(path: &str) -> Encoder {
    Encoder::try_load(path).unwrap_or_else(|e| fail(&format!("az_train: {e}")))
}

fn sha256_of(path: &str) -> String {
    sha256_file(path).unwrap_or_else(|e| fail(&format!("az_train: {path}: {e}")))
}

/// A Python list of strings as Python prints it: ['a', 'b'].
fn py_list(items: &[String]) -> String {
    format!("[{}]", items.iter().map(|s| format!("'{s}'")).collect::<Vec<_>>().join(", "))
}

fn cmd_init(args: &[String]) {
    let o = Opts::parse(&[("--encoder", Arity::One), ("--out", Arity::One), ("--h1", Arity::One), ("--h2", Arity::One),
                          ("--p", Arity::One), ("--seed", Arity::One), ("--moves", Arity::One)], args);
    let (encoder, out) = (o.need("--encoder"), o.need("--out"));
    let (h1, h2, p, seed) = (o.num("--h1", 256usize), o.num("--h2", 128usize), o.num("--p", 64usize), o.num("--seed", 0u64));
    let moves: u8 = o.num("--moves", MOVES_V1);
    if !(MOVES_V1..=MOVES_V5).contains(&moves) {
        usage(&format!("argument --moves: invalid choice: {moves} (choose from 1, 2, 3, 4, 5)"));
    }
    let enc = load_encoder(&encoder);
    let net = az_train::init_net(enc.dim(), enc.card_dim(), h1, h2, p, seed, moves);
    let extra = vec![("generation".to_string(), J::Int(0)), ("encoder_sha256".to_string(), J::Str(sha256_of(&encoder)))];
    save_net(&net, Path::new(&out), enc.schema_id(), enc.card_dim(), Some(&format!("az_train init (seed {seed}): random weights")), extra)
        .unwrap_or_else(|e| fail(&format!("az_train: {e}")));
    println!("{out}: fresh network {}->{h1}->{h2}, policy {p}, move features {moves}, seed {seed}", enc.dim());
}

/// The network, encoder and records `train` and `grads` read, checked as planner/az_train.py `cmd_train` checks them.
struct Inputs {
    enc: Encoder,
    net: Net<f32>,
    moves: u8,
    data: Data,
}

fn read_inputs(o: &Opts) -> Inputs {
    let (encoder, init) = (o.need("--encoder"), o.need("--init"));
    let dirs: Vec<PathBuf> = o.many("--data").iter().map(PathBuf::from).collect();
    let enc = load_encoder(&encoder);
    let nf = load_net(Path::new(&init)).unwrap_or_else(|e| fail(&format!("az_train: {e}")));
    if nf.schema_id != enc.schema_id() {
        fail(&format!("az_train: {init} has schema {}, the encoder {}", nf.schema_id, enc.schema_id()));
    }
    if nf.net.dim != enc.dim() || nf.card_dim != enc.card_dim() || nf.net.md != move_dim(enc.card_dim(), nf.moves) {
        fail(&format!("az_train: {init}: dims {}/{}/{} (move features {}) do not fit the encoder ({}/{})", nf.net.dim, nf.card_dim, nf.net.md,
                      nf.moves, enc.dim(), enc.card_dim()));
    }
    let data = Data::load(&dirs, enc.dim(), o.has("--clip-positions")).unwrap_or_else(|e| fail(&format!("az_train: {e}")));
    let old: Vec<String> = data.versions.iter().filter(|(_, v)| *v < nf.moves).map(|(d, _)| d.clone()).collect();
    if !old.is_empty() && !o.has("--allow-v1-records") {
        fail(&format!("az_train: {init} reads move features {}, but these folders recorded version 1 moves, which lack its fields: {} \
                       (--allow-v1-records reads them as empty)", nf.moves, py_list(&old)));
    }
    data.check_codes(enc.card_rows(), nf.moves).unwrap_or_else(|e| fail(&format!("az_train: {e}")));
    Inputs { enc, net: nf.net, moves: nf.moves, data }
}

const TRAIN_SPEC: [(&str, Arity); 17] = [("--data", Arity::Many), ("--init", Arity::One), ("--encoder", Arity::One), ("--out", Arity::One),
    ("--steps", Arity::One), ("--passes", Arity::One), ("--batch", Arity::One), ("--lr", Arity::One), ("--wd", Arity::One),
    ("--value-weight", Arity::One), ("--q-weight", Arity::One), ("--standardize", Arity::Flag), ("--seed", Arity::One),
    ("--generation", Arity::One), ("--made-by", Arity::One), ("--allow-v1-records", Arity::Flag), ("--clip-positions", Arity::Flag)];

fn cmd_train(args: &[String]) {
    let mut spec = TRAIN_SPEC.to_vec();
    spec.push(("--threads", Arity::One));
    let o = Opts::parse(&spec, args);
    let (init, encoder, out) = (o.need("--init"), o.need("--encoder"), o.need("--out"));
    let data_args = o.many("--data");
    let (steps, passes, batch) = (o.num("--steps", 0usize), o.num("--passes", 2.0f64), o.num("--batch", 512usize));
    let opts_base = (o.num("--lr", 1e-3f64), o.num("--wd", 1e-4f64), o.num("--value-weight", 1.0f64), o.num("--q-weight", 0.0f64));
    let (seed, threads) = (o.num("--seed", 0u64), o.num("--threads", 1usize));
    let generation: Option<i64> = o.str("--generation").map(|g| g.parse().unwrap_or_else(|_| usage(&format!("argument --generation: invalid int value: {g:?}"))));
    if batch == 0 {
        usage("argument --batch: must be at least 1");
    }
    let Inputs { enc, mut net, moves, data } = read_inputs(&o);
    let usable = data.usable.iter().filter(|&&u| u).count();
    println!("az_train: {} decisions ({} usable), {} moves, {} position values from {} folder(s); move features {moves}",
             commas(data.len() as u64), commas(usable as u64), commas(data.codes.len() as u64), commas(data.pos_i.len() as u64),
             data_args.len());
    let standardize = o.has("--standardize");
    if standardize {
        let (mean, std) = data.standardization();
        net.mean = mean;
        net.std = std;
    }
    let steps = if steps > 0 { steps } else { ((passes * data.len() as f64 / batch as f64).round_ties_even() as usize).max(1) };
    let (lr, wd, value_weight, q_weight) = opts_base;
    let topts = TrainOpts { steps, batch, lr, wd, value_weight, q_weight, seed, threads };
    let rec = az_train::train(&mut net, &data, &enc, &topts, &mut |line| println!("{line}")).unwrap_or_else(|e| fail(&format!("az_train: {e}")));
    let extra = vec![
        ("generation".to_string(), generation.map_or(J::Null, J::Int)),
        ("init".to_string(), J::Str(init.clone())),
        ("init_sha256".to_string(), J::Str(sha256_of(&init))),
        ("encoder_sha256".to_string(), J::Str(sha256_of(&encoder))),
        ("trained_on".to_string(), J::Arr(data_args.iter().map(|d| J::Str(d.clone())).collect())),
        ("standardized".to_string(), J::Bool(standardize)),
        ("training".to_string(), rec.clone()),
    ];
    let made_by = o.str("--made-by").filter(|m| !m.is_empty()).unwrap_or_else(|| "az_train train".to_string());
    save_net(&net, Path::new(&out), enc.schema_id(), enc.card_dim(), Some(&made_by), extra).unwrap_or_else(|e| fail(&format!("az_train: {e}")));
    let num = |j: Option<&J>, key: &str| -> f64 {
        match j.and_then(|x| x.get(key)) {
            Some(J::Float(f)) => *f,
            Some(J::Int(i)) => *i as f64,
            _ => f64::NAN,
        }
    };
    let (s, e) = (rec.get("validation_start"), rec.get("validation_end"));
    if matches!(s, Some(J::Obj(_))) && matches!(e, Some(J::Obj(_))) {
        println!("az_train: {out}: validation value {:.4} -> {:.4}, policy {:.4} -> {:.4} ({} decisions), {:.0}s", num(s, "value_loss"),
                 num(e, "value_loss"), num(s, "policy_loss"), num(e, "policy_loss"), commas(num(e, "decisions") as u64),
                 num(Some(&rec), "seconds"));
    }
}

/// az_probe's `codes` lists (planner/az_net.py `codes_from_lists`): [kind, flag, extra, src, dst], then version 2's
/// nine fields, version 3's three, version 4's actor and target (11 each) and exposure (2), version 5's preview (22).
fn code_from_list(v: &[i64]) -> Result<MoveCode, String> {
    if ![5, 14, 17, 41, 41 + EXTRAS5].contains(&v.len()) {
        return Err(format!("codes of width {}: 5, 14, 17, 41 or {} fields", v.len(), 41 + EXTRAS5));
    }
    let mut c = MoveCode::NONE;
    (c.kind, c.flag, c.extra, c.src, c.dst) = (v[0] as u8, v[1] as u8, v[2] as u8, v[3] as i16, v[4] as i16);
    if v.len() >= 14 {
        (c.ctx, c.pick, c.about, c.aux) = (v[5] as u8, v[6] as i16, v[7] as i16, v[8] as i16);
        (c.damage, c.willpower, c.tflags, c.nval, c.zone) = (v[9] as u8, v[10] as u8, v[11] as u8, v[12] as u8, v[13] as u8);
    }
    if v.len() >= 17 {
        (c.fight, c.to_def, c.to_atk) = (v[14] as u8, v[15] as u8, v[16] as u8);
    }
    if v.len() >= 41 {
        let perm = |p: &[i64]| PermCode { flags: p[0] as u8, strength: p[1] as i8, willpower: p[2] as i8, damage: p[3] as u8, lore: p[4] as i8,
                                          under: p[5] as u8, kw: p[6] as u8, challenger: p[7] as i8, resist: p[8] as i8, singer: p[9] as i8,
                                          status: p[10] as u16 };
        c.actor = perm(&v[17..28]);
        c.target = perm(&v[28..39]);
        (c.exposed, c.exposed_free) = (v[39] as u8, v[40] as u8);
    }
    if v.len() == 41 + EXTRAS5 {
        for (k, x) in c.preview.iter_mut().enumerate() {
            *x = v[41 + k] as i8;
        }
    }
    Ok(c)
}

fn cmd_parity(args: &[String]) {
    let o = Opts::parse(&[("--probe", Arity::One), ("--net", Arity::One), ("--encoder", Arity::One)], args);
    let (probe, encoder) = (o.need("--probe"), o.need("--encoder"));
    let enc = load_encoder(&encoder);
    let nf = o.str("--net").map(|p| load_net(Path::new(&p)).unwrap_or_else(|e| fail(&format!("az_train: {e}"))));
    let (mut dv, mut dl) = (0f64, 0f64);
    let (mut n, mut vectors, mut bad) = (0usize, 0usize, 0usize);
    let mut first: Option<String> = None;
    let text = std::fs::read_to_string(&probe).unwrap_or_else(|e| fail(&format!("az_train: {probe}: {e}")));
    for line in text.lines().filter(|l| !l.trim().is_empty()) {
        let d: serde_json::Value = serde_json::from_str(line).unwrap_or_else(|e| fail(&format!("az_train: {probe}: {e}")));
        let version = d.get("moves").and_then(|m| m.as_u64()).unwrap_or(1) as u8;
        if let Some(nf) = &nf {
            if nf.moves != version {
                fail(&format!("az_train: the probe holds move features {version}, the network reads {}", nf.moves));
            }
        }
        let codes: Vec<MoveCode> = d["codes"]
            .as_array()
            .unwrap_or_else(|| fail("az_train: a probe line without codes"))
            .iter()
            .map(|c| {
                let v: Vec<i64> = c.as_array().map(|a| a.iter().filter_map(|x| x.as_i64()).collect()).unwrap_or_default();
                code_from_list(&v).unwrap_or_else(|e| fail(&format!("az_train: {e}")))
            })
            .collect();
        let mut feats = vec![0f32; move_dim(enc.card_dim(), version)];
        let mut sparse: Vec<Vec<(u32, f32)>> = Vec::with_capacity(codes.len());
        for (k, c) in codes.iter().enumerate() {
            move_features(c, &enc, version, &mut feats);
            sparse.push(feats.iter().enumerate().filter(|(_, v)| **v != 0.0).map(|(i, v)| (i as u32, *v)).collect());
            if let Some(want) = d.get("features_sha256").and_then(|h| h.as_array()).and_then(|h| h.get(k)).and_then(|h| h.as_str()) {
                vectors += 1;
                let bytes: Vec<u8> = feats.iter().flat_map(|v| v.to_le_bytes()).collect();
                if sha256_hex(&bytes) != want {
                    bad += 1;
                    if first.is_none() {
                        first = Some(format!("game {} ply {} move {k} code {c:?}: features differ from the probe's", d["game"], d["ply"]));
                    }
                }
            }
        }
        if let Some(nf) = &nf {
            let mut x: Vec<(u32, f32)> = d["x"]
                .as_array()
                .map(|a| a.iter().filter_map(|p| Some((p.get(0)?.as_u64()? as u32, p.get(1)?.as_f64()? as f32))).collect())
                .unwrap_or_default();
            x.sort_by_key(|e| e.0);
            let mut bt = Batch::<f32>::default();
            let pi = vec![1.0 / codes.len().max(1) as f32; codes.len()];
            bt.push(&x, &sparse, &pi, 0.0);
            let (values, logits) = forward(&nf.net, &bt);
            let want_v = d.get("value").and_then(|v| v.as_f64()).unwrap_or(f64::NAN);
            dv = dv.max((f64::from(values[0]) - want_v).abs());
            let want_l: Vec<f64> = d.get("logits").and_then(|l| l.as_array()).map(|a| a.iter().filter_map(|x| x.as_f64()).collect()).unwrap_or_default();
            if want_l.len() != logits.len() {
                fail(&format!("az_train: game {} ply {}: {} logits in the probe, {} codes", d["game"], d["ply"], want_l.len(), logits.len()));
            }
            for (a, b) in logits.iter().zip(&want_l) {
                dl = dl.max((f64::from(*a) - b).abs());
            }
        }
        n += 1;
    }
    let ok = (nf.is_none() || (dv < 1e-4 && dl < 1e-3)) && bad == 0;
    let mut out = vec![("decisions".to_string(), J::Int(n as i64)), ("pass".to_string(), J::Bool(ok))];
    if nf.is_some() {
        out.push(("max_value_diff".into(), J::Float(dv)));
        out.push(("max_logit_diff".into(), J::Float(dl)));
    }
    if vectors > 0 {
        out.push(("feature_vectors".into(), J::Int(vectors as i64)));
        out.push(("feature_mismatches".into(), J::Int(bad as i64)));
        out.push(("first_mismatch".into(), first.map_or(J::Null, J::Str)));
    }
    println!("{}", dumps_line(&J::Obj(out)));
    if !ok {
        std::process::exit(1);
    }
}

fn ids_sha256(ids: &[usize]) -> String {
    let bytes: Vec<u8> = ids.iter().flat_map(|&i| (i as u64).to_le_bytes()).collect();
    sha256_hex(&bytes)
}

fn cmd_split(args: &[String]) {
    let o = Opts::parse(&[("--data", Arity::Many), ("--encoder", Arity::One), ("--clip-positions", Arity::Flag)], args);
    let enc = load_encoder(&o.need("--encoder"));
    let dirs: Vec<PathBuf> = o.many("--data").iter().map(PathBuf::from).collect();
    let data = Data::load(&dirs, enc.dim(), o.has("--clip-positions")).unwrap_or_else(|e| fail(&format!("az_train: {e}")));
    let (tr, va) = data.split(VALIDATION_EVERY);
    let out = J::obj(vec![("decisions", J::Int(data.len() as i64)), ("usable", J::Int(data.usable.iter().filter(|&&u| u).count() as i64)),
                          ("train", J::Int(tr.len() as i64)), ("validation", J::Int(va.len() as i64)),
                          ("train_sha256", J::Str(ids_sha256(&tr))), ("validation_sha256", J::Str(ids_sha256(&va)))]);
    println!("{}", dumps_line(&out));
}

fn cmd_grads(args: &[String]) {
    let o = Opts::parse(&[("--data", Arity::Many), ("--init", Arity::One), ("--encoder", Arity::One), ("--out", Arity::One),
                          ("--batch", Arity::One), ("--seed", Arity::One), ("--value-weight", Arity::One), ("--q-weight", Arity::One),
                          ("--standardize", Arity::Flag), ("--clip-positions", Arity::Flag), ("--allow-v1-records", Arity::Flag),
                          ("--threads", Arity::One)], args);
    let out = o.need("--out");
    let (batch, seed, threads) = (o.num("--batch", 512usize), o.num("--seed", 0u64), o.num("--threads", 1usize));
    let (vw, qw) = (o.num("--value-weight", 1.0f64), o.num("--q-weight", 0.0f64));
    if batch == 0 {
        usage("argument --batch: must be at least 1");
    }
    let Inputs { enc, mut net, moves, data } = read_inputs(&o);
    if o.has("--standardize") {
        let (mean, std) = data.standardization();
        net.mean = mean;
        net.std = std;
    }
    let (tr, _) = data.split(VALIDATION_EVERY);
    let mut draws = vec![0u64; batch];
    Pcg64::from_seed(seed).integers(tr.len() as u64, &mut draws);
    let ids: Vec<usize> = draws.iter().map(|&d| tr[d as usize]).collect();
    let mut stepper = Stepper::new(&net, threads);
    let t0 = std::time::Instant::now();
    let stats = stepper.step(&net, &data, &ids, &enc, moves, qw, vw, true);
    let seconds = t0.elapsed().as_secs_f64();
    let mut g = stepper.grads().clone();
    g.mean = net.mean.clone();
    g.std = net.std.clone();
    let sj = stats_json(Some(stats), ids.len());
    let extra = vec![("stats".to_string(), sj.clone()), ("ids_sha256".to_string(), J::Str(ids_sha256(&ids))),
                     ("batch".to_string(), J::Int(batch as i64)), ("seed".to_string(), J::Int(seed as i64)),
                     ("value_weight".to_string(), J::Float(vw)), ("q_weight".to_string(), J::Float(qw)),
                     ("seconds".to_string(), J::Float(seconds)), ("trainer".to_string(), az_train::trainer_json(threads))];
    save_net(&g, Path::new(&out), enc.schema_id(), enc.card_dim(), Some("az_train grads: gradients of the first training batch"), extra)
        .unwrap_or_else(|e| fail(&format!("az_train: {e}")));
    println!("{}", dumps_line(&sj));
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("init") => cmd_init(&args[1..]),
        Some("train") => cmd_train(&args[1..]),
        Some("parity") => cmd_parity(&args[1..]),
        Some("split") => cmd_split(&args[1..]),
        Some("grads") => cmd_grads(&args[1..]),
        Some("--identity") => println!("{}", record::engine_identity()),
        Some("-h") | Some("--help") => println!("{USAGE}"),
        Some(other) => usage(&format!("invalid choice: {other:?} (choose from 'init', 'train', 'parity', 'split', 'grads')")),
        None => usage("the following arguments are required: cmd"),
    }
}
