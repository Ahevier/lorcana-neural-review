//! The paired scenario suite (crates/planner/src/scenarios.rs): generates the families from the rules data, judges
//! each pair with the reference search, runs pilots on the kept pairs and on the held-out list, and reports.
//!
//! ```text
//! scenario_suite --net NET --encoder ENC --out DIR [--sims 0,64,256] [--seeds 8] [--ref-sims 4096] [--ref-seeds 6] [--cardnet NET ...]
//!                [--margin 0.01] [--max-per-family 40] [--seed 20261123] [--families counted,copy,...] [--threads N]
//!                [--cpuct 0.75] [--fpu 0.2] [--boot 2000] [--no-reference] [--no-balance] [--list]
//! ```
//!
//! `--sims` lists the champion pilots to run (0 = the network alone, no search). The pilots use the match settings:
//! cpuct 0.75, fpu 0.2, the network's own re-deal (`known`, perfect memory, for move features 2 and up), no noise,
//! the most visited move. The reference is the same network with `--ref-sims` simulations on the engine's oracle (or
//! the knowledge re-deal for the known-hand family): a diagnostic, never a pilot. Before the reference check every pair
//! is balanced (harness::balance: the mover's lore, the same on both sides, set where the network judges the positions
//! closest to even), unless `--no-balance`.
//!
//! Writes `DIR/scenarios.jsonl` (every generated pair, its reference verdict), `DIR/results-<pilot>.jsonl` (per pair,
//! per pilot), `DIR/summary.json` (generation counts, reference drops, per family and overall rates with bootstrap
//! intervals, identical-input shares) and prints a table. `--list` stops after generation.
//!
//! Combination positions (docs/CARDNET.md 9.2, 9.3, 9.7 interface 4; scenarios/combos.rs) instead of the families:
//!
//! ```text
//! scenario_suite --combos MECHANISMS.json [--split SPLIT.json] [--set train|validation|final|reported]
//!                [--kinds help,prepare,waste,lethal,disrupt,keep,ink,dig]
//!                [--per-kind 2] [--max-combinations N] --net NET --encoder ENC --out DIR [the options above]
//! ```
//!
//! generates `--per-kind` attempts per kind for every combination of the split's set (without `--split`, every
//! writer -> reader link of mechanisms.json, set `all`), and runs balancing (`harness::balance_combo`: the opponent's
//! lore too when the mover's can't even the positions out; for `lethal`, whose fact is the mover's lore in B, A's
//! alone), the reference check and the pilots on them. `summary.json` then holds `combos`: attempted, built,
//! unsupported, failed, kept and dropped counts per kind, property, combination and set, with the reasons; and per
//! pilot, rates per kind, property, combination and set (`harness::summarize_combos`). The `final` set is reserved for
//! the final claim (docs/CARDNET.md 9.3): it opens only with `--open-final`.
//!
//! **The kept list.** `DIR/kept.json` (crate::transfer `Kept`, `lorcana-transfer-kept/1`) lists the pairs the pilots ran
//! on, each with the lore its sides were balanced to, a fingerprint and its reference verdict, and the source that
//! made them; `--kept FILE` rebuilds exactly those pairs (the source from the file, no balancing, no reference check,
//! refusing a pair that changed), so later runs reuse exactly the same pairs. `--reference-held-out` keeps a held-out
//! pair (the reported set, the families' meta line) only when the reference keeps it, like the others.
//!
//! **CardNets.** `--cardnet NAME=NET` names a network's pilots (`NAME-net`, `NAME-64`, ...). `--residual both` runs a
//! parts-reader network twice, with its whole-string residual on and off (`NAME-res-on`, `NAME-res-off`;
//! docs/CARDNET.md 9.1); `on` or `off` once; without it the environment's CARDNET_RESIDUAL applies, as before.
//!
//! **Transfer** (`--transfer`; docs/CARDNET.md 9.3, crate::transfer): for every network (the champion and each CardNet
//! reading) its runs at 0 simulations (the prior) and at `--transfer-sims` (64; both must be among `--sims`) are joined
//! per pair with the teacher's labels of both sides (`--teacher own`: the network's own; or one network NET for every
//! pilot: crate::teacher `teach`, `--teacher-sims` 1,024, `--teacher-seeds` 4, `--teacher-min-visits` 64) into
//! `DIR/transfer-<network>.jsonl`: expected direction and decision, each side's prior on X, the A minus B differences
//! of value and prior, the teacher's preference and the blind spots. `DIR/transfer.json` summarizes each network
//! overall, per combination, per kind and per combination and kind (intervals by pair and by combination), and
//! `DIR/transfer.md` is the short table (printed too). bin transfer_compare compares two networks' files, bin
//! transfer_regress flags regressions over milestones.
use std::collections::BTreeMap;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::time::Instant;

use lorcana_engine::db;
use lorcana_planner::az::{AzConfig, AzNet, PilotNet};
use lorcana_planner::cardnet::model::{self as cmodel, CardNet};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_pilot::{self, CardNetPilot};
use lorcana_planner::encode::Encoder;
use lorcana_planner::net::sha256_file;
use lorcana_planner::record;
use lorcana_planner::scenarios::combos::{self, CardNames, ComboConfig, Kind, Mechanisms, Split};
use lorcana_planner::scenarios::harness::{self, AzScenarioPilot, PairResult, Pilot, RefConfig};
use lorcana_planner::scenarios::{self, families, Catalog, Family, Scenario};
use lorcana_planner::teacher::{TeacherConfig, Teaching};
use lorcana_planner::transfer::{self, Kept, KeptPair, Row};
use serde_json::{json, Value};

const USAGE: &str = "scenario_suite --net NET --encoder ENC --out DIR [--sims 0,64,256] [--seeds 8] [--ref-sims 4096] \
[--ref-seeds 6] [--margin 0.01] [--max-per-family 40] [--seed 20261123] [--families counted,copy,state,discount,known_hand,shift] \
[--threads N] [--cpuct 0.75] [--fpu 0.2] [--boot 2000] [--no-reference] [--no-balance] [--list] \
[--combos MECHANISMS.json [--split SPLIT.json] [--set train|validation|final|reported] [--kinds help,prepare,waste,lethal,disrupt,keep,ink,dig] [--per-kind 2] \
[--max-combinations N] [--open-final]] [--kept KEPT.json] [--reference-held-out] [--cardnet [NAME=]NET ...] [--residual both|on|off] \
[--transfer [--transfer-sims 64] [--teacher own|NET] [--teacher-sims 1024] [--teacher-seeds 4] [--teacher-min-visits 64] [--no-teacher]]";

/// A CardNet pilot with its residual set explicitly (None: as `CardNetPilot::load` reads it, the environment's switch).
fn load_cardnet<'a>(path: &Path, enc: &'a Encoder, tokens: &CardTokens, residual: Option<bool>) -> CardNetPilot<'a> {
    let Some(on) = residual else { return CardNetPilot::load(path, enc, tokens).unwrap_or_else(|e| fail(&e)) };
    let mut net = CardNet::load(path).unwrap_or_else(|e| fail(&e));
    net.set_residual(on);
    let mut header = cmodel::read_header(path).unwrap_or_else(|e| fail(&e));
    if let Some(o) = header.as_object_mut() {
        o.remove("vocabulary");
        if let Some(r) = o.get_mut("reader").and_then(|r| r.as_object_mut()) {
            r.remove("vocab");
        }
    }
    CardNetPilot::new(&net, enc, tokens, header).unwrap_or_else(|e| fail(&format!("{}: {e}", path.display())))
}

/// A network the pilots run: the champion or a CardNet reading, with its tag (the pilots' labels are `TAG-net` and
/// `TAG-<sims>`) and file.
struct Network<'a> {
    tag: String,
    card: Option<CardNetPilot<'a>>,
    file: PathBuf,
}

/// `--teacher NET`: one network teaching for every pilot.
enum FixedTeacher<'a> {
    Az(AzNet),
    Card(CardNetPilot<'a>),
}

fn fail(msg: &str) -> ! {
    eprintln!("scenario_suite: {msg}\n{USAGE}");
    std::process::exit(2)
}

fn main() {
    if std::env::args().nth(1).as_deref() == Some("--identity") {
        println!("{}", lorcana_planner::record::engine_identity());
        return;
    }
    let mut cardnets: Vec<(Option<String>, PathBuf)> = Vec::new();
    let mut net_path: Option<PathBuf> = None;
    let mut enc_path: Option<PathBuf> = None;
    let mut out: Option<PathBuf> = None;
    let mut sims: Vec<usize> = vec![0, 64, 256];
    let mut seeds = 8usize;
    let mut rc = RefConfig::default();
    let mut max_per_family = 40usize;
    let mut seed = 20_261_123u64;
    let mut fams: Vec<Family> = Family::ALL.to_vec();
    let mut threads = std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4).saturating_sub(2).max(1);
    let (mut cpuct, mut fpu) = (0.75f32, 0.2f32);
    let mut boot = 2000usize;
    let (mut no_ref, mut list, mut no_balance) = (false, false, false);
    let (mut combos_path, mut split_path): (Option<PathBuf>, Option<PathBuf>) = (None, None);
    let mut ccfg = ComboConfig::default();
    // the transfer measurements, the kept list, the readings
    let (mut transfer_on, mut transfer_sims) = (false, 64usize);
    let mut teacher_net: Option<String> = Some("own".into());
    let mut tc = TeacherConfig::default();
    let mut kept_path: Option<PathBuf> = None;
    let (mut ref_held, mut open_final, mut source_flag) = (false, false, false);
    let mut residual: Option<&'static str> = None;
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        let mut val = |n: &str| args.next().unwrap_or_else(|| fail(&format!("{n} needs a value")));
        fn num<T: std::str::FromStr>(n: &str, v: String) -> T {
            v.parse().unwrap_or_else(|_| fail(&format!("{n}: not a number: {v}")))
        }
        match a.as_str() {
            "--net" => net_path = Some(PathBuf::from(val("--net"))),
            "--cardnet" => {
                let v = val("--cardnet");
                match v.split_once('=') {
                    Some((n, p)) if !n.is_empty() && !n.contains('/') => cardnets.push((Some(n.to_string()), PathBuf::from(p))),
                    _ => cardnets.push((None, PathBuf::from(v))),
                }
            }
            "--encoder" => enc_path = Some(PathBuf::from(val("--encoder"))),
            "--out" => out = Some(PathBuf::from(val("--out"))),
            "--sims" => sims = val("--sims").split(',').map(|s| num("--sims", s.to_string())).collect(),
            "--seeds" => seeds = num("--seeds", val("--seeds")),
            "--ref-sims" => rc.sims = num("--ref-sims", val("--ref-sims")),
            "--ref-seeds" => rc.seeds = num("--ref-seeds", val("--ref-seeds")),
            "--margin" => rc.margin = num("--margin", val("--margin")),
            "--max-per-family" => {
                source_flag = true;
                max_per_family = num("--max-per-family", val("--max-per-family"))
            }
            "--seed" => {
                source_flag = true;
                seed = num("--seed", val("--seed"))
            }
            "--families" => {
                source_flag = true;
                fams = val("--families").split(',').map(|s| Family::parse(s).unwrap_or_else(|| fail(&format!("no family {s}")))).collect()
            }
            "--threads" => threads = num("--threads", val("--threads")),
            "--cpuct" => cpuct = num("--cpuct", val("--cpuct")),
            "--fpu" => fpu = num("--fpu", val("--fpu")),
            "--boot" => boot = num("--boot", val("--boot")),
            "--no-reference" => no_ref = true,
            "--no-balance" => no_balance = true,
            "--list" => list = true,
            "--combos" => {
                source_flag = true;
                combos_path = Some(PathBuf::from(val("--combos")))
            }
            "--split" => {
                source_flag = true;
                split_path = Some(PathBuf::from(val("--split")))
            }
            "--set" => {
                source_flag = true;
                ccfg.set = Some(val("--set"))
            }
            "--kinds" => {
                source_flag = true;
                ccfg.kinds = val("--kinds").split(',').map(|s| Kind::parse(s).unwrap_or_else(|| fail(&format!("no kind {s}")))).collect()
            }
            "--per-kind" => {
                source_flag = true;
                ccfg.per_kind = num("--per-kind", val("--per-kind"))
            }
            "--max-combinations" => {
                source_flag = true;
                ccfg.max_combinations = num("--max-combinations", val("--max-combinations"))
            }
            "--open-final" => open_final = true,
            "--kept" => kept_path = Some(PathBuf::from(val("--kept"))),
            "--reference-held-out" => ref_held = true,
            "--residual" => {
                residual = Some(match val("--residual").as_str() {
                    "both" => "both",
                    "on" => "on",
                    "off" => "off",
                    other => fail(&format!("--residual {other}: both, on or off")),
                })
            }
            "--transfer" => transfer_on = true,
            "--transfer-sims" => transfer_sims = num("--transfer-sims", val("--transfer-sims")),
            "--teacher" => teacher_net = Some(val("--teacher")),
            "--no-teacher" => teacher_net = None,
            "--teacher-sims" => tc.sims = num("--teacher-sims", val("--teacher-sims")),
            "--teacher-seeds" => tc.seeds = num("--teacher-seeds", val("--teacher-seeds")),
            "--teacher-min-visits" => tc.min_visits = num("--teacher-min-visits", val("--teacher-min-visits")),
            "-h" | "--help" => {
                println!("{USAGE}");
                return;
            }
            other => fail(&format!("unknown argument {other}")),
        }
    }
    rc.cpuct = cpuct;
    rc.fpu = fpu;
    // --kept: the pairs, and the source that made them, from an earlier run's kept list
    let kept_in: Option<Kept> = kept_path.as_ref().map(|p| Kept::read(p).unwrap_or_else(|e| fail(&e)));
    if let Some(k) = &kept_in {
        if source_flag {
            fail("--kept rebuilds its own pairs from its own source: no --families, --max-per-family, --seed, --combos, --split, --set, --kinds, \
                  --per-kind or --max-combinations with it");
        }
        let src = &k.source;
        let file = |v: &Value| -> PathBuf {
            let p = PathBuf::from(v["file"].as_str().unwrap_or_else(|| fail("the kept list's source names no file")));
            let (want, got) = (v["sha256"].as_str().unwrap_or(""), sha256_file(&p).unwrap_or_else(|e| fail(&format!("{}: {e}", p.display()))));
            if got != want {
                fail(&format!("{} changed since the kept list was made (sha256 {got}, the list's {want})", p.display()));
            }
            p
        };
        seed = src["seed"].as_u64().unwrap_or_else(|| fail("the kept list's source has no seed"));
        match src["kind"].as_str() {
            Some("combos") => {
                combos_path = Some(file(&src["mechanisms"]));
                split_path = (!src["split"].is_null()).then(|| file(&src["split"]));
                ccfg.set = src["set"].as_str().map(String::from);
                ccfg.kinds = src["kinds"].as_array().into_iter().flatten().map(|k| k.as_str().and_then(Kind::parse).unwrap_or_else(|| fail("a kind"))).collect();
                ccfg.per_kind = src["per_kind"].as_u64().unwrap_or_else(|| fail("no per_kind")) as usize;
                ccfg.max_combinations = src["max_combinations"].as_u64().unwrap_or(0) as usize;
            }
            Some("families") => {
                fams = src["families"].as_array().into_iter().flatten().map(|f| f.as_str().and_then(Family::parse).unwrap_or_else(|| fail("a family"))).collect();
                max_per_family = src["max_per_family"].as_u64().unwrap_or_else(|| fail("no max_per_family")) as usize;
            }
            other => fail(&format!("the kept list's source is of kind {other:?}")),
        }
    }
    if combos_path.is_some() && ccfg.set.as_deref().is_some_and(|s| combos::norm(s) == "final") && !open_final {
        fail("the final set is reserved for the final claim (docs/CARDNET.md 9.3): pass --open-final to open it");
    }
    if transfer_on && !(sims.contains(&0) && sims.contains(&transfer_sims)) {
        fail(&format!("--transfer joins the runs at 0 and at {transfer_sims} simulations: list both in --sims"));
    }
    if transfer_on && (tc.sims == 0 || tc.seeds == 0) {
        fail("--teacher-sims and --teacher-seeds must be positive");
    }
    tc.cpuct = cpuct;
    tc.fpu = fpu;
    tc.seed = seed;
    let source_json = match &combos_path {
        Some(mp) => json!({"kind": "combos", "mechanisms": {"file": mp.display().to_string(), "sha256": sha256_file(mp).unwrap_or_default()},
                           "split": split_path.as_ref().map(|p| json!({"file": p.display().to_string(), "sha256": sha256_file(p).unwrap_or_default()})),
                           "set": ccfg.set, "kinds": ccfg.kinds.iter().map(|k| k.name()).collect::<Vec<_>>(), "per_kind": ccfg.per_kind,
                           "max_combinations": ccfg.max_combinations, "seed": seed}),
        None => json!({"kind": "families", "families": fams.iter().map(|f| f.name()).collect::<Vec<_>>(), "max_per_family": max_per_family,
                       "seed": seed, "held_out_line": true}),
    };
    let started = Instant::now();
    let tokens = CardTokens::builtin();
    let cat = Catalog::new(db(), &tokens);
    let mut combo_report: Option<combos::ComboReport> = None;
    let mut combo_inputs = Value::Null;
    let (mut scs, gen_stats) = if let Some(mp) = &combos_path {
        ccfg.seed = seed;
        let names = CardNames::new(&tokens);
        let mechs = Mechanisms::load(mp, &names).unwrap_or_else(|e| fail(&e));
        let split = match &split_path {
            Some(p) => Split::load(p, &names).unwrap_or_else(|e| fail(&e)),
            None => Split::derive(&mechs),
        };
        if let Some(s) = &ccfg.set {
            if !split.combinations.iter().any(|c| combos::norm(&c.set) == combos::norm(s)) {
                fail(&format!("no combination in set {s} (sets: {:?})", split.sets()));
            }
        }
        let (scs, report) = combos::generate(&cat, &mechs, &split, &ccfg);
        eprintln!("generated {} combination pairs from {} combinations in {:.1}s (mechanisms.json: {} abilities, {} unresolved card names; split: \
                   {} combinations, sets {:?})", scs.len(), report.combinations, started.elapsed().as_secs_f64(), mechs.abilities.len(),
                  mechs.unresolved.len(), split.combinations.len(), split.sets());
        for l in report.lines() {
            eprintln!("{l}");
        }
        combo_inputs = json!({
            "mechanisms": {"file": mp.display().to_string(), "sha256": sha256_file(mp).unwrap_or_default(), "format": mechs.format,
                           "abilities": mechs.abilities.len(), "unresolved": mechs.unresolved},
            "split": split_path.as_ref().map_or_else(|| json!({"derived": split.format}), |p| json!({"file": p.display().to_string(),
                "sha256": sha256_file(p).unwrap_or_default(), "format": split.format, "combinations": split.combinations.len(),
                "sets": split.sets(), "excluded_cards": split.excluded_cards.len(), "unresolved": split.unresolved})),
            "set": ccfg.set, "kinds": ccfg.kinds.iter().map(|k| k.name()).collect::<Vec<_>>(), "per_kind": ccfg.per_kind,
            "max_combinations": ccfg.max_combinations, "seed": ccfg.seed,
        });
        combo_report = Some(report);
        (scs, Vec::new())
    } else {
        let (mut scs, gen_stats) = scenarios::generate(&cat, &fams, max_per_family, seed);
        let held = families::held_out(&cat, seed);
        let n_main = scs.len();
        scs.extend(held);
        eprintln!("generated {} pairs ({} held out) from {} Core cards in {:.1}s", scs.len(), scs.len() - n_main, cat.cards.len(),
                  started.elapsed().as_secs_f64());
        for (f, st) in &gen_stats {
            eprintln!("  {:<11} matched {:>4}  built {:>4}  sampled {:>4}  rejected {:?}", f.name(), st.matched, st.built, st.sampled, st.examples);
        }
        (scs, gen_stats)
    };
    if list {
        for s in &scs {
            println!("{}", s.to_json());
        }
        if let Some(r) = &combo_report {
            println!("{}", json!({"combos": r.to_json()}));
        }
        return;
    }
    let (net_path, enc_path, out) = match (net_path, enc_path, out) {
        (Some(n), Some(e), Some(o)) => (n, e, o),
        _ => fail("--net, --encoder and --out are required"),
    };
    std::fs::create_dir_all(&out).unwrap_or_else(|e| fail(&format!("{}: {e}", out.display())));
    let enc = Encoder::try_load(&enc_path).unwrap_or_else(|e| fail(&e));
    let net = AzNet::load(&net_path, &enc).unwrap_or_else(|e| fail(&e));
    let generated = scs.len();
    if let Some(k) = &kept_in {
        // exactly the listed pairs, at the lore they were balanced to
        let mut by_id: BTreeMap<String, Scenario> = scs.drain(..).map(|s| (s.id.clone(), s)).collect();
        for p in &k.pairs {
            let mut s = by_id.remove(&p.id).unwrap_or_else(|| fail(&format!("kept pair {} was not generated: another engine, catalog or source?", p.id)));
            p.restore(&mut s).unwrap_or_else(|e| fail(&e));
            scs.push(s);
        }
        eprintln!("kept list {}: {} pairs rebuilt of {generated} generated", kept_path.as_ref().map_or(String::new(), |p| p.display().to_string()), scs.len());
    } else if !no_balance {
        for sc in scs.iter_mut() {
            // a combination pair: the opponent's lore too when needed, and a lethal pair's fact (the mover's lore in
            // B) kept (harness::balance_combo)
            if sc.combo.is_some() {
                harness::balance_combo(sc, &net, &enc);
            } else {
                harness::balance(sc, &net, &enc);
            }
        }
    }

    // the reference
    let t0 = Instant::now();
    let verdicts: Vec<Option<harness::RefVerdict>> = if no_ref || kept_in.is_some() {
        vec![None; scs.len()]
    } else {
        harness::reference_all(&scs, &net, &enc, &rc, threads).into_iter().map(Some).collect()
    };
    let ref_seconds = t0.elapsed().as_secs_f64();
    eprintln!("reference: {} pairs in {ref_seconds:.1}s", scs.len());
    // each pair's reference verdict as JSON (a kept list's, with --kept)
    let ref_json: Vec<Value> = match &kept_in {
        Some(k) => k.pairs.iter().map(|p| p.reference.clone()).collect(),
        None => verdicts.iter().map(|v| v.as_ref().map_or(Value::Null, |v| v.to_json())).collect(),
    };
    {
        let mut f = std::fs::File::create(out.join("scenarios.jsonl")).expect("scenarios.jsonl");
        for (s, v) in scs.iter().zip(&ref_json) {
            let mut j = s.to_json();
            j["reference"] = v.clone();
            writeln!(f, "{j}").expect("write");
        }
    }
    // a held-out pair is kept whatever the reference says, unless --reference-held-out
    let kept_idx: Vec<usize> =
        (0..scs.len()).filter(|&i| (scs[i].held_out && !ref_held) || verdicts[i].as_ref().is_none_or(|v| v.keep)).collect();
    let kept: Vec<&Scenario> = kept_idx.iter().map(|&i| &scs[i]).collect();
    let kept_list = Kept {
        source: source_json.clone(),
        balance: match (&kept_in, no_balance) {
            (Some(k), _) => k.balance.clone(),
            (None, true) => json!("none (--no-balance)"),
            (None, false) => json!({"net": {"file": net_path.display().to_string(), "sha256": sha256_file(&net_path).unwrap_or_default()},
                                    "rule": "harness::balance (families) or harness::balance_combo (combinations)"}),
        },
        reference: match (&kept_in, no_ref) {
            (Some(k), _) => k.reference.clone(),
            (None, true) => Value::Null,
            (None, false) => json!({"net": {"file": net_path.display().to_string(), "sha256": sha256_file(&net_path).unwrap_or_default()},
                                    "sims": rc.sims, "seeds": rc.seeds, "cpuct": rc.cpuct, "fpu": rc.fpu, "margin": rc.margin,
                                    "sight": "oracle (known re-deal for known_hand)", "held_out_judged": ref_held}),
        },
        generated: kept_in.as_ref().map_or(generated, |k| k.generated),
        pairs: kept_idx.iter().map(|&i| KeptPair::of(&scs[i], ref_json[i].clone())).collect(),
        dropped: match &kept_in {
            Some(k) => k.dropped.clone(),
            None => (0..scs.len())
                .filter(|i| !kept_idx.contains(i))
                .map(|i| json!({"id": scs[i].id, "family": scs[i].family_name(), "kind": scs[i].recipe,
                                "reason": verdicts[i].as_ref().map_or(String::new(), |v| v.reason.clone())}))
                .collect(),
        },
    };
    std::fs::write(out.join("kept.json"), serde_json::to_string_pretty(&kept_list.to_json()).expect("json") + "\n").expect("kept.json");
    if let Some(r) = combo_report.as_mut() {
        if !no_ref && kept_in.is_none() {
            let keep: Vec<bool> = verdicts.iter().map(|v| v.as_ref().is_some_and(|v| v.keep)).collect();
            r.add_verdicts(&scs, &keep);
            eprintln!("after the reference check:");
            for l in r.lines() {
                eprintln!("{l}");
            }
        }
    }
    let combos_mode = combo_report.is_some();
    let summarize = |rs: &[harness::PairResult]| if combos_mode { harness::summarize_combos(rs, boot, seed) } else { harness::summarize(rs, boot, seed) };
    let mut gen = serde_json::Map::new();
    for (f, st) in &gen_stats {
        let mine: Vec<(&Scenario, &Option<harness::RefVerdict>)> =
            scs.iter().zip(&verdicts).filter(|(s, _)| s.family == *f && !s.held_out).collect();
        let mut reasons = std::collections::BTreeMap::<String, usize>::new();
        for (_, v) in &mine {
            if let Some(v) = v {
                if !v.keep {
                    let key = if v.reason.contains("within its margin") {
                        "the reference's shift is within its margin".to_string()
                    } else {
                        v.reason.split(" on side").next().unwrap_or(&v.reason).to_string()
                    };
                    *reasons.entry(key).or_default() += 1;
                }
            }
        }
        let kept_n = mine.iter().filter(|(_, v)| v.as_ref().is_none_or(|v| v.keep)).count();
        let mut j = st.to_json();
        j["kept"] = json!(kept_n);
        j["dropped_by_reference"] = json!(mine.len() - kept_n);
        j["drop_reasons"] = json!(reasons);
        gen.insert(f.name().into(), j);
    }

    // the pilots
    let mut pilots_json = serde_json::Map::new();
    let mut table: Vec<(String, Value)> = Vec::new();
    // every network's results per simulations, for --transfer
    let mut runs: BTreeMap<String, BTreeMap<usize, Vec<PairResult>>> = BTreeMap::new();
    for &s in &sims {
        let label = if s == 0 { "champion-net".to_string() } else { format!("champion-{s}") };
        let cfg = AzConfig { sims: s, cpuct, fpu, dirichlet_eps: 0.0, ..AzConfig::default() };
        let make = || -> Box<dyn Pilot + '_> { Box::new(AzScenarioPilot::new(&net, &enc, cfg, &label)) };
        let t = Instant::now();
        let results = harness::run_all(&kept, &make, seeds, seed ^ 0x5eed_5eed, threads);
        let secs = t.elapsed().as_secs_f64();
        let mut f = std::fs::File::create(out.join(format!("results-{label}.jsonl"))).expect("results");
        for r in &results {
            writeln!(f, "{}", r.to_json(&label)).expect("write");
        }
        let mut sum = summarize(&results);
        sum["seconds"] = json!(secs);
        sum["settings"] = json!({"sims": s, "cpuct": cpuct, "fpu": fpu, "redeal": "known (the network's default)", "noise": false,
                                 "seeds_per_side": seeds});
        eprintln!("{label}: {} pairs in {secs:.1}s", results.len());
        table.push((label.clone(), sum.clone()));
        pilots_json.insert(label.clone(), sum);
        runs.entry("champion".into()).or_default().insert(s, results);
    }
    // CardNet pilots (docs/CARDNET.md section 6), at the same simulations, on the same kept pairs: each network once, a
    // parts-reader network twice with --residual both (its residual on and off)
    let mut networks: Vec<Network> = Vec::new();
    for (k, (name, path)) in cardnets.iter().enumerate() {
        let tag = name.clone().unwrap_or_else(|| if cardnets.len() == 1 { "cardnet".to_string() } else { format!("cardnet{k}") });
        let readings: Vec<Option<bool>> = match residual {
            None => vec![None],
            Some(r) => {
                let parts = load_cardnet(path, &enc, &tokens, None).reader == "parts";
                match (r, parts) {
                    (_, false) => vec![None],
                    ("both", true) => vec![Some(true), Some(false)],
                    ("on", true) => vec![Some(true)],
                    _ => vec![Some(false)],
                }
            }
        };
        for on in readings {
            let t = match on {
                None => tag.clone(),
                Some(true) => format!("{tag}-res-on"),
                Some(false) => format!("{tag}-res-off"),
            };
            networks.push(Network { tag: t, card: Some(load_cardnet(path, &enc, &tokens, on)), file: path.clone() });
        }
    }
    {
        let mut seen = std::collections::BTreeSet::from(["champion".to_string()]);
        for n in &networks {
            if !seen.insert(n.tag.clone()) {
                fail(&format!("two networks named {}: name them (--cardnet NAME=NET)", n.tag));
            }
        }
    }
    for nw in &networks {
        let cp = nw.card.as_ref().expect("a CardNet");
        for &s in &sims {
            let tag = nw.tag.clone();
            let label = if s == 0 { format!("{tag}-net") } else { format!("{tag}-{s}") };
            let cfg = AzConfig { sims: s, cpuct, fpu, dirichlet_eps: 0.0, ..AzConfig::default() };
            let make = || -> Box<dyn Pilot + '_> { Box::new(harness::CardScenarioPilot::new(cp, cfg, &label)) };
            let t = Instant::now();
            let results = harness::run_all(&kept, &make, seeds, seed ^ 0x5eed_5eed, threads);
            let secs = t.elapsed().as_secs_f64();
            let mut f = std::fs::File::create(out.join(format!("results-{label}.jsonl"))).expect("results");
            for r in &results {
                writeln!(f, "{}", r.to_json(&label)).expect("write");
            }
            let mut sum = summarize(&results);
            sum["seconds"] = json!(secs);
            sum["settings"] = json!({"sims": s, "cpuct": cpuct, "fpu": fpu, "redeal": "known, knowledge-tracked (CardNet)",
                                     "noise": false, "seeds_per_side": seeds, "reading": cp.reading(), "net": nw.file.display().to_string(),
                                     "net_sha256": sha256_file(&nw.file).unwrap_or_default()});
            eprintln!("{label}: {} pairs in {secs:.1}s", results.len());
            table.push((label.clone(), sum.clone()));
            pilots_json.insert(label.clone(), sum);
            runs.entry(tag).or_default().insert(s, results);
        }
    }

    // the transfer measurements (docs/CARDNET.md 9.3; crate::transfer)
    let mut transfer_json = Value::Null;
    if transfer_on {
        let fixed: Option<(String, FixedTeacher)> = match teacher_net.as_deref() {
            None | Some("own") => None,
            Some(p) => {
                let path = PathBuf::from(p);
                let t = if cardnet_pilot::is_cardnet(&path).unwrap_or_else(|e| fail(&e)) {
                    FixedTeacher::Card(load_cardnet(&path, &enc, &tokens, None))
                } else {
                    FixedTeacher::Az(AzNet::load(&path, &enc).unwrap_or_else(|e| fail(&e)))
                };
                Some((p.to_string(), t))
            }
        };
        let kept_refs: Vec<&Value> = kept_idx.iter().map(|&i| &ref_json[i]).collect();
        let mut nets_json = serde_json::Map::new();
        let mut ttable: Vec<(String, Value)> = Vec::new();
        let champion = Network { tag: "champion".into(), card: None, file: net_path.clone() };
        for nw in std::iter::once(&champion).chain(networks.iter()) {
            let t0 = Instant::now();
            let (tnet, tenc, tname): (Option<PilotNet>, &Encoder, String) = match (&fixed, &nw.card) {
                (Some((n, FixedTeacher::Card(tcp))), _) => (Some(PilotNet::Card(tcp)), tcp.encoder(), n.clone()),
                (Some((n, FixedTeacher::Az(a))), _) => (Some(PilotNet::Az(a)), &enc, n.clone()),
                (None, _) if teacher_net.is_none() => (None, &enc, "none".into()),
                (None, None) => (Some(PilotNet::Az(&net)), &enc, "own".into()),
                (None, Some(cp)) => (Some(PilotNet::Card(cp)), cp.encoder(), "own".into()),
            };
            let taught: Vec<Result<Teaching, String>> = match tnet {
                Some(n) => transfer::teach_all(&kept, n, tenc, &tc, threads),
                None => (0..2 * kept.len()).map(|_| Err("no teacher (--no-teacher)".to_string())).collect(),
            };
            let (prior, run) = (&runs[&nw.tag][&0], &runs[&nw.tag][&transfer_sims]);
            let mut f = std::fs::File::create(out.join(format!("transfer-{}.jsonl", nw.tag))).expect("transfer");
            let mut rows = Vec::new();
            for (i, sc) in kept.iter().enumerate() {
                let j = transfer::row_json(&nw.tag, sc, &run[i], &prior[i], [&taught[2 * i], &taught[2 * i + 1]], &tname, kept_refs[i]);
                writeln!(f, "{j}").expect("write");
                rows.push(Row::from_json(&j).expect("a row"));
            }
            let mut sum = transfer::summarize(&rows, boot, seed);
            sum["network"] = json!({"file": nw.file.display().to_string(), "sha256": sha256_file(&nw.file).unwrap_or_default(),
                                    "reading": nw.card.as_ref().map_or_else(|| json!({"kind": "aznet"}), |c| c.reading())});
            sum["teacher"] = json!({"net": tname, "seconds": t0.elapsed().as_secs_f64()});
            let o = &sum["overall"];
            eprintln!("transfer {}: {} pairs, expected direction {:.3}, decision {:.3}, blind spots {}/{} ({:.1}s teaching)", nw.tag, o["pairs"],
                      o["expected_direction_rate"].as_f64().unwrap_or(f64::NAN), o["decision_rate"].as_f64().unwrap_or(f64::NAN), o["blind_spots"],
                      o["teacher_read"], t0.elapsed().as_secs_f64());
            ttable.push((nw.tag.clone(), sum.clone()));
            nets_json.insert(nw.tag.clone(), sum);
        }
        let set = ccfg.set.clone().unwrap_or_else(|| if combos_path.is_some() { "all".into() } else { "families".into() });
        let md = transfer::markdown(&format!("Transfer: {set} ({} pairs kept of {})", kept.len(), kept_list.generated), &ttable);
        transfer_json = json!({
            "format": transfer::FORMAT, "set": set, "source": source_json, "kept": {"file": "kept.json", "pairs": kept.len(), "generated": kept_list.generated},
            "settings": {"transfer_sims": transfer_sims, "seeds_per_side": seeds, "prior_sims": 0, "cpuct": cpuct, "fpu": fpu, "boot": boot, "seed": seed,
                         "teacher": {"net": teacher_net, "config": tc.to_json()}},
            "rules": transfer::rules(), "networks": nets_json,
        });
        std::fs::write(out.join("transfer.json"), serde_json::to_string_pretty(&transfer_json).expect("json") + "\n").expect("transfer.json");
        std::fs::write(out.join("transfer.md"), &md).expect("transfer.md");
        print!("{md}");
    }
    let mut summary = json!({
        "format": "lorcana-scenario-suite/1",
        "engine": record::engine_identity(),
        "net": {"file": net_path.display().to_string(), "sha256": sha256_file(&net_path).unwrap_or_default()},
        "encoder": {"file": enc_path.display().to_string(), "sha256": sha256_file(&enc_path).unwrap_or_default()},
        "seed": seed, "max_per_family": max_per_family, "card_tokens_graph_sha256": tokens.graph_sha256,
        "balanced": !no_balance,
        "reference": if no_ref { Value::Null } else { json!({"sims": rc.sims, "seeds": rc.seeds, "cpuct": rc.cpuct, "fpu": rc.fpu, "margin": rc.margin,
                                                              "sight": "oracle (known re-deal for known_hand)", "seconds": ref_seconds,
                                                              "note": "the champion network with many simulations: a diagnostic reference, never a pilot"}) },
        "generation": gen,
        "held_out": scs.iter().zip(&verdicts).filter(|(s, _)| s.held_out)
            .map(|(s, v)| json!({"id": s.id, "reference": v.as_ref().map(|v| v.to_json())})).collect::<Vec<_>>(),
        "pilots": pilots_json,
        "seconds": started.elapsed().as_secs_f64(),
    });
    summary["kept"] = json!({"file": "kept.json", "from": kept_path.as_ref().map(|p| p.display().to_string()), "pairs": kept.len(),
                             "generated": kept_list.generated, "held_out_judged_by_reference": ref_held, "source": source_json});
    if transfer_on {
        summary["transfer"] = json!({"file": "transfer.json", "networks": transfer_json["networks"].as_object().map(|o| o.keys().cloned().collect::<Vec<_>>())});
    }
    if let Some(r) = &combo_report {
        summary["combos"] = json!({"inputs": combo_inputs, "generation": r.to_json(),
                                   "note": "combination positions (docs/CARDNET.md 9.7 interface 4): `generation` counts every attempt per kind, \
                                            property, combination and set; `kept` and `dropped` are the reference check's verdicts on the built pairs"});
    }
    std::fs::write(out.join("summary.json"), serde_json::to_string_pretty(&summary).expect("json")).expect("summary.json");
    // the table
    println!("{:<14} {:<11} {:>5}  {:>22}  {:>22}  {:>9} {:>9}", "pilot", "family", "pairs", "expected direction", "decision", "same pos", "same in");
    for (label, sum) in &table {
        let row = |name: &str, g: &Value| {
            let ci = |k: &str| format!("[{:.2},{:.2}]", g[k][0].as_f64().unwrap_or(f64::NAN), g[k][1].as_f64().unwrap_or(f64::NAN));
            let sh = |k: &str| g[k].as_f64().map_or("-".to_string(), |x| format!("{x:.2}"));
            println!("{:<14} {:<11} {:>5}  {:>6.2} {:>15}  {:>6.2} {:>15}  {:>9} {:>9}", label, name, g["pairs"], g["expected_direction_rate"].as_f64().unwrap_or(f64::NAN),
                     ci("expected_direction_ci95"), g["decision_rate"].as_f64().unwrap_or(f64::NAN), ci("decision_ci95"), sh("same_position_share"),
                     sh("same_inputs_share"));
        };
        for f in Family::ALL {
            if let Some(g) = sum["families"].get(f.name()) {
                row(f.name(), g);
            }
        }
        for (k, g) in sum["kinds"].as_object().into_iter().flatten() {
            row(k, g);
        }
        for (p, g) in sum["properties"].as_object().into_iter().flatten() {
            row(&format!("prop {p}"), g);
        }
        row("overall", &sum["overall"]);
        for h in sum["reported"]["pairs"].as_array().into_iter().flatten() {
            println!("{:<14} reported {}: shift {:.3}, decision {:.2}", label, h["id"].as_str().unwrap_or(""), h["shift"].as_f64().unwrap_or(f64::NAN),
                     h["decision"].as_f64().unwrap_or(f64::NAN));
        }
        for h in sum["held_out"]["pairs"].as_array().into_iter().flatten() {
            println!("{:<14} held-out {}: shift {:.3}, decision {:.2}", label, h["id"].as_str().unwrap_or(""), h["shift"].as_f64().unwrap_or(f64::NAN),
                     h["decision"].as_f64().unwrap_or(f64::NAN));
        }
    }
    eprintln!("wrote {} in {:.1}s", out.display(), started.elapsed().as_secs_f64());
}
