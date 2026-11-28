//! transfer_compare: the paired comparison of two networks' transfer results (crate::transfer `compare`;
//! docs/CARDNET.md 9.3).
//!
//! ```text
//! transfer_compare --a TRANSFER_A.jsonl --b TRANSFER_B.jsonl [--names A,B] [--boot 2000] [--seed 20261124] [--out FILE.json]
//! ```
//!
//! The files are bin scenario_suite's `transfer-<network>.jsonl` (`--transfer`), on the same kept pairs (`--kept`). On
//! the pairs both hold, per pair A's metric less B's for expected direction, decision, the prior on X at the X side and
//! blind spots, the mean difference with its bootstrap interval by pair and by combination (2,000 resamples, a fixed
//! seed), and ABOVE / BELOW / NOT SHOWN for each; overall and per kind. Prints the overall JSON and a markdown table;
//! `--out` writes the JSON and the table beside it (`.md`).
use std::path::{Path, PathBuf};

use lorcana_planner::net::sha256_file;
use lorcana_planner::transfer;
use serde_json::json;

const USAGE: &str = "transfer_compare --a TRANSFER_A.jsonl --b TRANSFER_B.jsonl [--names A,B] [--boot 2000] [--seed 20261124] [--out FILE.json]";

fn fail(msg: &str) -> ! {
    eprintln!("transfer_compare: {msg}\n{USAGE}");
    std::process::exit(2)
}

fn main() {
    if std::env::args().nth(1).as_deref() == Some("--identity") {
        println!("{}", lorcana_planner::record::engine_identity());
        return;
    }
    let (mut a, mut b, mut out) = (None::<PathBuf>, None::<PathBuf>, None::<PathBuf>);
    let (mut boot, mut seed) = (2000usize, 20_261_124u64);
    let mut names: Option<(String, String)> = None;
    let mut args = std::env::args().skip(1);
    while let Some(x) = args.next() {
        let mut val = |n: &str| args.next().unwrap_or_else(|| fail(&format!("{n} needs a value")));
        match x.as_str() {
            "--a" => a = Some(PathBuf::from(val("--a"))),
            "--b" => b = Some(PathBuf::from(val("--b"))),
            "--out" => out = Some(PathBuf::from(val("--out"))),
            "--boot" => boot = val("--boot").parse().unwrap_or_else(|_| fail("--boot: a number")),
            "--seed" => seed = val("--seed").parse().unwrap_or_else(|_| fail("--seed: a number")),
            "--names" => {
                let v = val("--names");
                let (x, y) = v.split_once(',').unwrap_or_else(|| fail("--names A,B"));
                names = Some((x.to_string(), y.to_string()));
            }
            "-h" | "--help" => {
                println!("{USAGE}");
                return;
            }
            other => fail(&format!("unknown argument {other}")),
        }
    }
    let (a, b) = match (a, b) {
        (Some(a), Some(b)) => (a, b),
        _ => fail("--a and --b are required"),
    };
    let stem = |p: &Path| p.file_stem().map(|s| s.to_string_lossy().trim_start_matches("transfer-").to_string()).unwrap_or_default();
    let (na, nb) = names.unwrap_or_else(|| (stem(&a), stem(&b)));
    let ra = transfer::read_rows(&a).unwrap_or_else(|e| fail(&e));
    let rb = transfer::read_rows(&b).unwrap_or_else(|e| fail(&e));
    let mut v = transfer::compare(&ra, &rb, boot, seed);
    v["a"] = json!({"name": na, "file": a.display().to_string(), "sha256": sha256_file(&a).unwrap_or_default()});
    v["b"] = json!({"name": nb, "file": b.display().to_string(), "sha256": sha256_file(&b).unwrap_or_default()});
    let md = transfer::markdown_compare(&na, &nb, &v);
    if let Some(p) = &out {
        std::fs::write(p, serde_json::to_string_pretty(&v).expect("json") + "\n").unwrap_or_else(|e| fail(&format!("{}: {e}", p.display())));
        std::fs::write(p.with_extension("md"), &md).unwrap_or_else(|e| fail(&e.to_string()));
    }
    println!("{}", serde_json::to_string_pretty(&v["overall"]).expect("json"));
    print!("{md}");
}
