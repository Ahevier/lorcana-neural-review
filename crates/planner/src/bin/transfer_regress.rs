//! transfer_regress: skill-regression flags over one arm's milestones (crate::transfer `regressions`; docs/CARDNET.md
//! 9.5.2: "earlier-learned skills are re-checked at every milestone against their best earlier reading").
//!
//! ```text
//! transfer_regress TRANSFER_1.jsonl TRANSFER_2.jsonl ... [--labels gen-04,gen-08,...] [--out FILE.json]
//! ```
//!
//! The files are one network line's bin scenario_suite `transfer-<network>.jsonl` (`--transfer`) in time order, on the
//! same kept pairs (`--kept`). For every group (overall and each combination) and metric (expected direction,
//! decision, the prior on X at the X side, blind spots), a milestone's value is flagged when it fell below the best
//! earlier value by more than twice the paired drop's standard error (by pair within a combination, by combination
//! overall; the rule is in crate::transfer and in the output). Prints the flags as markdown; `--out` writes the JSON
//! (the flags, every group's values per milestone) and the markdown beside it.
use std::path::PathBuf;

use lorcana_planner::net::sha256_file;
use lorcana_planner::transfer::{self, Row};
use serde_json::json;

const USAGE: &str = "transfer_regress TRANSFER_1.jsonl TRANSFER_2.jsonl ... [--labels L1,L2,...] [--out FILE.json]";

fn fail(msg: &str) -> ! {
    eprintln!("transfer_regress: {msg}\n{USAGE}");
    std::process::exit(2)
}

fn main() {
    if std::env::args().nth(1).as_deref() == Some("--identity") {
        println!("{}", lorcana_planner::record::engine_identity());
        return;
    }
    let mut files: Vec<PathBuf> = Vec::new();
    let mut labels: Option<Vec<String>> = None;
    let mut out: Option<PathBuf> = None;
    let mut args = std::env::args().skip(1);
    while let Some(x) = args.next() {
        match x.as_str() {
            "--labels" => labels = Some(args.next().unwrap_or_else(|| fail("--labels needs a value")).split(',').map(String::from).collect()),
            "--out" => out = Some(PathBuf::from(args.next().unwrap_or_else(|| fail("--out needs a value")))),
            "-h" | "--help" => {
                println!("{USAGE}");
                return;
            }
            f if f.starts_with("--") => fail(&format!("unknown argument {f}")),
            f => files.push(PathBuf::from(f)),
        }
    }
    if files.len() < 2 {
        fail("at least two transfer files, in time order");
    }
    let labels = labels.unwrap_or_else(|| files.iter().map(|f| f.display().to_string()).collect());
    if labels.len() != files.len() {
        fail("--labels: one label per file");
    }
    let series: Vec<(String, Vec<Row>)> =
        files.iter().zip(&labels).map(|(f, l)| (l.clone(), transfer::read_rows(f).unwrap_or_else(|e| fail(&e)))).collect();
    let mut v = transfer::regressions(&series);
    v["files"] = json!(files.iter().map(|f| json!({"file": f.display().to_string(), "sha256": sha256_file(f).unwrap_or_default()})).collect::<Vec<_>>());
    let md = transfer::markdown_regressions(&v);
    if let Some(p) = &out {
        std::fs::write(p, serde_json::to_string_pretty(&v).expect("json") + "\n").unwrap_or_else(|e| fail(&format!("{}: {e}", p.display())));
        std::fs::write(p.with_extension("md"), &md).unwrap_or_else(|e| fail(&e.to_string()));
    }
    print!("{md}");
}
