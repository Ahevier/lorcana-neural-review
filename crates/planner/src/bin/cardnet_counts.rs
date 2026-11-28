//! cardnet_counts: per reader mechanism, the experience CardNet's records hold (crate::experience; docs/CARDNET.md
//! 9.5.2 and 9.6): opportunities, attempts, the search's visit share at the opportunities, and the decisions where the
//! reader was available but its property absent, per record origin (self-play, assisted, practice, practice
//! value-only). Success and failure are "not yet measured" (crate::experience `SUCCESS_NOTE`).
//!
//! ```text
//! cardnet_counts --mechanisms MECHANISMS.json --out DIR [--split SPLIT.json] [--threads 4] PATH ...
//! ```
//!
//! Each PATH is a generation folder (its `selfplay/obs-*.cnr`), a folder of record files (`obs-*.cnr`, or any `*.cnr`,
//! practice included), or one `.cnr` file; formats 4 and 5. Writes `DIR/counts-<name>.json` per PATH (`name`: the
//! folder's name, such as gen-016, or the file's stem; `lorcana-cardnet-counts/1`) and prints the properties and the
//! mechanisms with the most opportunities. `--split` marks each mechanism's cards that no game deals (split.json
//! `excluded_cards`). The output folder may not be inside a `planner/runs` folder (the lab's runs are read-only), unless
//! `--own-run` says it is the running experiment's own folder (a pre-registered run writing its own results).
use std::collections::BTreeSet;
use std::path::{Path, PathBuf};
use std::time::Instant;

use lorcana_engine::db;
use lorcana_planner::cardnet::record;
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_pilot::tokens_sha256;
use lorcana_planner::experience::{self, Counts, MechTable};
use lorcana_planner::net::sha256_file;
use lorcana_planner::scenarios::Catalog;
use serde_json::{json, Value};

const USAGE: &str = "cardnet_counts --mechanisms MECHANISMS.json --out DIR [--split SPLIT.json] [--threads 4] [--own-run] PATH ...";

fn fail(msg: &str) -> ! {
    eprintln!("cardnet_counts: {msg}\n{USAGE}");
    std::process::exit(2)
}

/// The record files of a PATH (module notes), sorted.
fn record_files(p: &Path) -> Vec<PathBuf> {
    if p.is_file() {
        return vec![p.to_path_buf()];
    }
    let dir = if p.join("selfplay").is_dir() { p.join("selfplay") } else { p.to_path_buf() };
    let list = |pred: &dyn Fn(&str) -> bool| -> Vec<PathBuf> {
        let mut v: Vec<PathBuf> = std::fs::read_dir(&dir)
            .map(|it| it.filter_map(|e| e.ok().map(|e| e.path())).filter(|f| f.file_name().and_then(|n| n.to_str()).is_some_and(pred)).collect())
            .unwrap_or_default();
        v.sort();
        v
    };
    let obs = list(&|n: &str| n.starts_with("obs-") && n.ends_with(".cnr"));
    if obs.is_empty() {
        list(&|n: &str| n.ends_with(".cnr"))
    } else {
        obs
    }
}

/// Counts the records of `files` on `threads` threads (a file each at a time).
fn count(files: &[PathBuf], t: &MechTable, labels: &[String], threads: usize) -> Counts {
    let parts: Vec<Result<Counts, String>> = lorcana_planner::teacher::parallel(files.len(), threads, |i| {
        let mut c = Counts::default();
        let f = std::fs::File::open(&files[i]).map_err(|e| format!("{}: {e}", files[i].display()))?;
        let mut r = std::io::BufReader::new(f);
        while let Some(rec) = record::read(&mut r).map_err(|e| format!("{}: {e}", files[i].display()))? {
            c.add(t, &rec, labels);
        }
        Ok(c)
    });
    let mut all = Counts::default();
    for p in parts {
        all.merge(p.unwrap_or_else(|e| fail(&e)));
    }
    all
}

fn main() {
    if std::env::args().nth(1).as_deref() == Some("--identity") {
        println!("{}", lorcana_planner::record::engine_identity());
        return;
    }
    let (mut mech, mut out, mut split) = (None::<PathBuf>, None::<PathBuf>, None::<PathBuf>);
    let mut own_run = false;
    let mut threads = 4usize;
    let mut paths: Vec<PathBuf> = Vec::new();
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        let mut val = |n: &str| args.next().unwrap_or_else(|| fail(&format!("{n} needs a value")));
        match a.as_str() {
            "--mechanisms" => mech = Some(PathBuf::from(val("--mechanisms"))),
            "--out" => out = Some(PathBuf::from(val("--out"))),
            "--split" => split = Some(PathBuf::from(val("--split"))),
            "--threads" => threads = val("--threads").parse().unwrap_or_else(|_| fail("--threads: a number")),
            "--own-run" => own_run = true,
            "-h" | "--help" => {
                println!("{USAGE}");
                return;
            }
            f if f.starts_with("--") => fail(&format!("unknown argument {f}")),
            f => paths.push(PathBuf::from(f)),
        }
    }
    let (mech, out) = match (mech, out) {
        (Some(m), Some(o)) => (m, o),
        _ => fail("--mechanisms and --out are required"),
    };
    if paths.is_empty() {
        fail("no records: give a generation folder, a folder of .cnr files or a .cnr file");
    }
    std::fs::create_dir_all(&out).unwrap_or_else(|e| fail(&format!("{}: {e}", out.display())));
    let canon = out.canonicalize().unwrap_or_else(|_| out.clone());
    if !own_run && canon.components().collect::<Vec<_>>().windows(2).any(|w| w[0].as_os_str() == "planner" && w[1].as_os_str() == "runs") {
        fail(&format!("{}: the lab's planner/runs folders are read-only; write the counts elsewhere", out.display()));
    }
    let tokens = CardTokens::builtin();
    let cat = Catalog::new(db(), &tokens);
    let text = std::fs::read_to_string(&mech).unwrap_or_else(|e| fail(&format!("{}: {e}", mech.display())));
    let table = MechTable::parse(&text, &tokens, &cat).unwrap_or_else(|e| fail(&e));
    let excluded: BTreeSet<String> = match &split {
        None => BTreeSet::new(),
        Some(p) => {
            let v: Value = serde_json::from_str(&std::fs::read_to_string(p).unwrap_or_else(|e| fail(&format!("{}: {e}", p.display()))))
                .unwrap_or_else(|e| fail(&format!("{}: {e}", p.display())));
            v["excluded_cards"].as_array().into_iter().flatten().filter_map(|c| c.as_str().map(String::from)).collect()
        }
    };
    eprintln!("cardnet_counts: {} mechanisms counted from {} ({} reads not counted, {} unknown cards)", table.keys.len(), mech.display(),
              table.not_counted.values().sum::<usize>(), table.unknown_cards.len());
    for p in &paths {
        let started = Instant::now();
        let files = record_files(p);
        if files.is_empty() {
            fail(&format!("{}: no .cnr record files", p.display()));
        }
        let counts = count(&files, &table, &tokens.labels, threads);
        let name = if p.is_file() {
            p.file_stem().map(|s| s.to_string_lossy().to_string()).unwrap_or_default()
        } else {
            p.file_name().map(|s| s.to_string_lossy().to_string()).unwrap_or_else(|| "records".into())
        };
        let mut j = counts.to_json(&table, &excluded);
        let report = json!({
            "format": experience::FORMAT,
            "source": {"path": p.display().to_string(), "files": files.iter().map(|f| f.file_name().map(|n| n.to_string_lossy().to_string())).collect::<Vec<_>>(),
                       "record_format": record::FORMAT, "reads": "formats 4 and 5"},
            "mechanisms_file": {"file": mech.display().to_string(), "sha256": sha256_file(&mech).unwrap_or_default(), "format": table.format,
                           "counted_keys": table.keys.len(), "not_counted": table.not_counted, "not_counted_examples": table.not_counted_examples,
                           "unknown_cards": table.unknown_cards},
            "split": split.as_ref().map(|s| json!({"file": s.display().to_string(), "sha256": sha256_file(s).unwrap_or_default(), "excluded_cards": excluded.len()})),
            "card_tokens_sha256": tokens_sha256(),
            "definitions": experience::definitions(),
            "seconds": started.elapsed().as_secs_f64(),
        });
        for (k, v) in report.as_object().expect("an object") {
            j[k] = v.clone();
        }
        let path = out.join(format!("counts-{name}.json"));
        std::fs::write(&path, serde_json::to_string_pretty(&j).expect("json") + "\n").unwrap_or_else(|e| fail(&format!("{}: {e}", path.display())));
        // the highlights
        println!("{name}: {} records ({:?} by origin), {} truncated, {:.1}s -> {}", j["records"], j["records_by_origin"], j["truncated_records"],
                 started.elapsed().as_secs_f64(), path.display());
        let line = |label: &str, t: &Value| {
            let f = |x: &Value| x.as_f64().map_or("-".to_string(), |v| format!("{v:.3}"));
            println!("  {label:<48} opportunities {:>7}  attempts {:>6} ({})  visit share {} / pooled {}  | absent {:>7}  attempts {} ({})  visit share {}",
                     t["opportunities"], t["attempts"], f(&t["attempt_rate"]), f(&t["visit_share_mean"]), f(&t["visit_share_pooled"]),
                     t["absent"]["decisions"], t["absent"]["attempts"], f(&t["absent"]["attempt_rate"]), f(&t["absent"]["visit_share_mean"]));
        };
        for (prop, v) in j["properties"].as_object().into_iter().flatten() {
            line(&format!("property {prop}"), &v["all"]);
        }
        let mut keys: Vec<(&String, &Value)> = j["mechanisms"].as_object().map(|o| o.iter().collect()).unwrap_or_default();
        keys.sort_by(|a, b| b.1["all"]["opportunities"].as_u64().cmp(&a.1["all"]["opportunities"].as_u64()).then(a.0.cmp(b.0)));
        for (k, v) in keys.iter().take(12) {
            line(k, &v["all"]);
        }
    }
}
