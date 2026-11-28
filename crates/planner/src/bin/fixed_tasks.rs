//! Task files for games on fixed decks (crate::tasks::fixed_deals): the deals of the learning
//! pipeline's self-play rounds and of its evaluations (planner/rust_learning.py).
//!
//! ```text
//! fixed_tasks --decks DECKS.json --seed-base S --pair-base P --deals N --out TASKS.jsonl [--made-by TEXT]
//! fixed_tasks --identity
//! ```
//!
//! DECKS.json is `{"format": "lorcana-fixed-decks/1", "decks": [{"name", "cards": [full names]}]}`.
//! Deal `k` (0..N) is seed `S + k`, pair id `P + k`, on the decks of pairing `k` (every unordered
//! pair of decks, mirrors included, in turn), played twice: `start` 0 and 1. The output must not
//! exist yet. Prints `{"games", "deals", "seeds": [lo, hi), "pairs": [lo, hi), "sha256"}`.

use std::path::PathBuf;

use lorcana_planner::net::sha256_hex;
use lorcana_planner::record;
use lorcana_planner::tasks;
use serde_json::json;

const USAGE: &str =
    "fixed_tasks --decks DECKS.json --seed-base S --pair-base P --deals N --out TASKS.jsonl [--made-by TEXT] | --identity";

fn fail(msg: &str) -> ! {
    eprintln!("fixed_tasks: {msg}");
    std::process::exit(2)
}

fn main() {
    let (mut decks, mut out, mut seed_base, mut pair_base, mut deals) = (None, None, None, None, None);
    let mut made_by = String::from("bin fixed_tasks");
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        let mut val = |name: &str| args.next().unwrap_or_else(|| fail(&format!("{name} needs a value\n{USAGE}")));
        let num = |name: &str, v: String| -> u64 { v.parse().unwrap_or_else(|_| fail(&format!("{name}: not a number: {v}"))) };
        match a.as_str() {
            "--decks" => decks = Some(PathBuf::from(val("--decks"))),
            "--out" => out = Some(PathBuf::from(val("--out"))),
            "--seed-base" => seed_base = Some(num("--seed-base", val("--seed-base"))),
            "--pair-base" => pair_base = Some(num("--pair-base", val("--pair-base"))),
            "--deals" => deals = Some(num("--deals", val("--deals"))),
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
    let (Some(decks), Some(out), Some(seed_base), Some(pair_base), Some(deals)) = (decks, out, seed_base, pair_base, deals) else {
        fail(USAGE)
    };
    if deals == 0 {
        fail("--deals must be at least 1");
    }
    if out.exists() {
        fail(&format!("{} already exists; tasks are written once", out.display()));
    }
    let db = lorcana_engine::db();
    let list = tasks::read_decks(&decks).unwrap_or_else(|e| fail(&e));
    let lines = tasks::fixed_deals(&db, &list, seed_base, pair_base, deals, &made_by).unwrap_or_else(|e| fail(&e));
    let text: String = lines.iter().map(|l| l.to_string() + "\n").collect();
    if let Some(dir) = out.parent().filter(|d| !d.as_os_str().is_empty()) {
        std::fs::create_dir_all(dir).unwrap_or_else(|e| fail(&format!("{}: {e}", dir.display())));
    }
    std::fs::write(&out, &text).unwrap_or_else(|e| fail(&format!("{}: {e}", out.display())));
    println!(
        "{}",
        json!({"games": lines.len(), "deals": deals, "seeds": [seed_base, seed_base + deals],
               "pairs": [pair_base, pair_base + deals], "decks": list.len(), "sha256": sha256_hex(text.as_bytes()),
               "out": out.display().to_string()})
    );
}
