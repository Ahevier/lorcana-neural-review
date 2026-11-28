//! Transfer measurements (docs/CARDNET.md 9.3 transfer tests, 9.5.2 skill regressions, 9.6 the learning-chain trace):
//! what bin scenario_suite records per pair and network with `--transfer`, its summaries, the paired comparison of two
//! pilots (bin transfer_compare), the regression flags over milestones (bin transfer_regress), and the kept-pair list
//! later runs reuse (`--kept`).
//!
//! # Per pair and network (one line of `transfer-<network>.jsonl`, read back as a `Row`; `row_json`)
//!
//! * At 64 simulations, 32 seeds a side (crate::scenarios::harness `run_pair`): `expected_direction` (shift > 0: the
//!   policy's preference for X over Y moved towards X on the X side) and `decision_expected` (decision > 0: a move of X
//!   was chosen more often on the X side), as the scenario suite defines them.
//! * The prior: the network alone (0 simulations), each side's mass on X's legal moves (`prior.A.x`, `prior.B.x`; the
//!   X side's in `prior.x_side`), its preference shift (`prior.shift`), and the A minus B differences of its value and
//!   of its mass on X (`prior.value_ab`, `prior.x_ab`): the relationship the network represents.
//! * The teacher (crate::teacher `teach`: 1,024 simulations, 4 searches, every candidate at least 64 root visits) on
//!   both sides: its label, gap, standard error and value, and the A minus B difference of its values (`teach_all`).
//! * A blind spot (`blind_spot`): the teacher reliably prefers X on the X side while the network's prior on X there is
//!   under 10% (`BLIND_PRIOR`). "Reliably prefers X" (`teacher_prefers_x`): the teacher's label is `reliable` or
//!   `target_disagrees`, with a positive gap: |gap| above twice its standard error over at least 2 searches, at least
//!   `min_gap` (0.05), the position not saturated (|value| <= 0.9). The pruned visit target's direction is not asked for
//!   (`target_disagrees` counts): a move the prior starves is exactly one whose visits trail its value.
//!
//! # Intervals: by pair and by combination
//!
//! Pairs of one combination share its cards and mechanism, so they are correlated. Every rate and comparison has two
//! bootstrap intervals (95%, percentile, a fixed seed): over pairs, and over combinations (clusters: resample the
//! combinations with replacement and pool their pairs). The interval by combination needs at least `MIN_CLUSTERS` (4)
//! combinations: with k of them a share k^(1-k) of the resamples repeats one combination k times (1/2 for k = 2, 1/9
//! for 3, 1/64 for 4), so below 4 the interval's ends are single combinations' means.
//!
//! # Comparing two pilots (`compare`)
//!
//! On the pairs both files hold (the same kept pairs), per pair A's metric less B's (0/1 for expected direction,
//! decision and blind spot; the prior on X as a number), the mean, and the bootstrap of its mean over pairs and over
//! combinations (2,000 resamples, the percentile interval at 2.5% and 97.5% by linear interpolation, as numpy's
//! percentile in planner/runs/cardnet-fresh-20261123/compare_scenarios.py): ABOVE when the lower end is above 0, BELOW
//! when the upper end is below 0, NOT SHOWN otherwise, for each (NOT SHOWN with fewer than 2 pairs, or 4 combinations).
//! For blind spots ABOVE means more blind spots in A.
//!
//! # Regressions (`regressions`)
//!
//! For one arm's results in time order, at every milestone t after the first, for every group (overall and each
//! combination) and metric (expected direction, decision, the prior on X at the X side: higher is better; blind spots:
//! lower is better), the best earlier value b (the highest, or the lowest for blind spots; the earliest on a tie) is
//! compared with t's on the pairs both hold: d_i = x_t,i - x_b,i per pair, oriented so that a drop is negative. The
//! noise is the standard error of the mean of d: within a combination, sample sd / sqrt(pairs) (at least 2 pairs);
//! overall, by combination (the mean of d per combination, then sample sd / sqrt(combinations), at least
//! `MIN_CLUSTERS` combinations), since pairs of one combination are correlated. A regression is flagged when the mean drop exceeds
//! twice that standard error (a drop with no spread at all is flagged). The best earlier value is a maximum over
//! milestones, so it is biased upwards: a flag prompts a re-check, it is not a verdict.
use std::collections::BTreeMap;
use std::path::Path;

use lorcana_engine::{Game, Move, Rng};
use serde_json::{json, Value};

use crate::az::PilotNet;
use crate::encode::Encoder;
use crate::scenarios::harness::{rate_ci, PairResult};
use crate::scenarios::{fnv, legal, Scenario};
use crate::tasks::mix64;
use crate::teacher::{self, Label, Teaching, TeacherConfig};

pub const FORMAT: &str = "lorcana-transfer/1";
pub const KEPT_FORMAT: &str = "lorcana-transfer-kept/1";
pub const COMPARE_FORMAT: &str = "lorcana-transfer-compare/1";
pub const REGRESS_FORMAT: &str = "lorcana-transfer-regressions/1";

/// A blind spot's prior on X: under 10% (docs/CARDNET.md 9.3).
pub const BLIND_PRIOR: f64 = 0.10;

/// The fewest combinations an interval by combination (and the overall regression check) needs (module notes).
pub const MIN_CLUSTERS: usize = 4;

/// The teacher's label prefers X reliably (module notes): `reliable` or `target_disagrees`, with a positive gap.
pub fn teacher_prefers_x(label: Label, gap: f32) -> bool {
    gap > 0.0 && matches!(label, Label::Reliable | Label::TargetDisagrees)
}

/// The blind-spot rule (module notes): the teacher reliably prefers X on the X side, the prior on X there is under
/// `BLIND_PRIOR`.
pub fn blind_spot(prefers_x: bool, prior_x: f64) -> bool {
    prefers_x && prior_x < BLIND_PRIOR
}

/// The rules as words, for the files.
pub fn rules() -> Value {
    json!({
        "expected_direction": "shift > 0: at the transfer simulations (64) the policy's mass on X less its mass on Y is higher on the X side than on the other (the scenario suite's definition)",
        "decision": "decision > 0: at the transfer simulations a move of X is chosen more often on the X side than on the other",
        "prior": "the network alone (0 simulations): each side's softmax mass on X's legal moves, averaged over the seeds; value_ab and x_ab are A minus B",
        "teacher_prefers_x": "crate::teacher teach on the X side: label reliable or target_disagrees (|gap| > 2 se over >= 2 searches, |gap| >= min_gap, |value| <= saturation) with gap > 0; the pruned target's direction is not required",
        "blind_spot": format!("teacher_prefers_x and the network's prior on X at the X side < {BLIND_PRIOR}"),
        "intervals": "95% bootstrap percentile intervals, by pair and by combination (resampling combinations with replacement and pooling their pairs; none with fewer than 4 combinations, where over 5% of resamples repeat one combination)",
        "compare": "per pair A - B over the pairs both files hold; bootstrap of the mean by pair and by combination (2,000 resamples, a fixed seed), 95% percentile interval by linear interpolation; ABOVE if the lower end > 0, BELOW if the upper end < 0, else NOT SHOWN (by pair: at least 2 pairs; by combination: at least 4 combinations)",
        "regression": "per group (overall, each combination) and metric: the best earlier milestone's value (max; min for blind spots; earliest on ties) against the current one on the pairs both hold; flagged when the mean paired drop exceeds twice its standard error: within a combination sample sd / sqrt(pairs) (>= 2 pairs), overall by combination (per-combination mean drops, sample sd / sqrt(combinations), >= 4 combinations); the best earlier value is a maximum over milestones, biased upwards: a flag prompts a re-check, not a verdict",
    })
}

// ------------------------------------------------------------------ the teacher on the kept pairs
/// The X and Y moves legal at `g`, once each (the teacher's candidates).
pub fn candidates(sc: &Scenario, side: usize) -> Vec<Move> {
    let ok = legal(sc.side(side));
    let mut c: Vec<Move> = Vec::new();
    for m in sc.x.iter().chain(&sc.y) {
        if ok.contains(m) && !c.contains(m) {
            c.push(*m);
        }
    }
    c
}

/// Teaches both sides of every pair (`[A of pair 0, B of pair 0, A of pair 1, ...]`) on `threads` threads. A side
/// whose candidates need more simulations than `cfg.sims` (N >= M x candidates + 1) is an error with the reason.
pub fn teach_all(scs: &[&Scenario], net: PilotNet, enc: &Encoder, cfg: &TeacherConfig, threads: usize) -> Vec<Result<Teaching, String>> {
    let jobs: Vec<(usize, usize)> = (0..scs.len()).flat_map(|i| [(i, 0), (i, 1)]).collect();
    teacher::parallel(jobs.len(), threads, |j| {
        let (i, side) = jobs[j];
        let n = candidates(scs[i], side).len();
        let need = cfg.min_visits as usize * n + 1;
        if cfg.sims < need {
            return Err(format!("{n} candidates need {need} simulations for {} root visits each", cfg.min_visits));
        }
        Ok(teacher::teach_side(scs[i], side, net, enc, cfg))
    })
}

/// One side's teaching as JSON.
pub fn teach_json(t: &Teaching, g: &Game) -> Value {
    let (on_x, top_x) = t.target_on(0);
    json!({"label": t.label.name(), "gap": t.gap, "se": t.se, "prefers": t.preference().map(|s| ["X", "Y"][s]), "value": t.value,
           "searched_value": t.searched_value, "net_value": t.net_value, "target_on_x": on_x, "target_top_in_x": top_x,
           "candidates": t.candidates.iter().map(|c| json!({"move": g.describe(c.mv), "set": (["X", "Y"][c.set]), "q_mean": c.mean, "q_se": c.se,
                                                             "prior": c.prior, "visits": c.visits, "kept": c.kept})).collect::<Vec<_>>()})
}

/// One pair's transfer line for network `label` (module notes): `run` at the transfer simulations, `prior` at 0, the
/// teacher's two sides (`teach[0]` A, `teach[1]` B; `teacher` names its network), the pair's reference verdict.
pub fn row_json(label: &str, sc: &Scenario, run: &PairResult, prior: &PairResult, teach: [&Result<Teaching, String>; 2], teacher: &str,
                reference: &Value) -> Value {
    let (xs, os) = (sc.x_side, 1 - sc.x_side);
    let mut j = run.to_json(label);
    j["kind"] = json!(sc.recipe);
    j["set"] = json!(sc.combo.as_ref().map_or_else(|| "families".to_string(), |t| t.set.clone()));
    let side0 = |k: usize| json!({"x": prior.sides[k].px, "y": prior.sides[k].py, "pref": prior.sides[k].pref, "value": prior.sides[k].value});
    j["prior"] = json!({"A": side0(0), "B": side0(1), "x_side": prior.sides[xs].px, "other_side": prior.sides[os].px, "shift": prior.shift,
                        "x_ab": prior.sides[0].px - prior.sides[1].px, "value_ab": prior.sides[0].value - prior.sides[1].value});
    let tj = |k: usize| match teach[k] {
        Ok(t) => teach_json(t, sc.side(k)),
        Err(e) => json!({"error": e}),
    };
    let tx = teach[xs].as_ref().ok();
    let prefers_x = tx.map(|t| teacher_prefers_x(t.label, t.gap));
    j["teacher"] = json!({
        "net": teacher, "A": tj(0), "B": tj(1), "prefers_x": prefers_x,
        "x_side_label": tx.map(|t| t.label.name()), "x_side_gap": tx.map(|t| t.gap),
        "value_ab": match (teach[0], teach[1]) { (Ok(a), Ok(b)) => json!(a.value - b.value), _ => Value::Null },
    });
    j["blind_spot"] = json!(prefers_x.map(|p| blind_spot(p, prior.sides[xs].px)));
    j["reference"] = reference.clone();
    j
}

// ------------------------------------------------------------------ rows
/// One pair's results for one network, as a transfer file holds them (module notes).
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Row {
    pub id: String,
    /// The combination's key (or the family's name): the cluster.
    pub family: String,
    /// The kind (help, prepare, waste, lethal) or the family's recipe.
    pub kind: String,
    pub set: String,
    pub held_out: bool,
    pub shift: f64,
    pub decision: f64,
    pub expected_direction: bool,
    pub decision_expected: bool,
    /// The prior on X at the X side and at the other side.
    pub prior_x: Option<f64>,
    pub prior_x_other: Option<f64>,
    pub prior_shift: Option<f64>,
    pub prior_x_ab: Option<f64>,
    pub value_ab: Option<f64>,
    pub teacher_prefers_x: Option<bool>,
    pub teacher_gap_x: Option<f64>,
    pub teacher_value_ab: Option<f64>,
    pub blind_spot: Option<bool>,
    /// The combination's property, side and reader mechanism (combination scenarios).
    pub prop: Option<String>,
    pub combo_side: Option<String>,
    pub reader: Option<String>,
}

fn opt_s(v: &Value) -> Option<String> {
    v.as_str().map(String::from)
}

/// The reader mechanism (`verb.quant.via`) of a combination key (planner/combo_split.py `combo_key`:
/// `wverb.wquant>prop:side>rverb.rquant.via@timing`), None for another key.
pub fn reader_of_key(key: &str) -> Option<String> {
    let (body, _) = key.split_once('@')?;
    let parts: Vec<&str> = body.split('>').collect();
    (parts.len() == 3 && parts[1].contains(':') && parts[2].split('.').count() == 3).then(|| parts[2].to_string())
}

impl Row {
    pub fn from_json(v: &Value) -> Option<Row> {
        let id = v.get("id")?.as_str()?.to_string();
        let combo = &v["combo"];
        Some(Row {
            id,
            family: v["family"].as_str().unwrap_or("").to_string(),
            kind: v["kind"].as_str().or_else(|| v["recipe"].as_str()).unwrap_or("").to_string(),
            set: v["set"].as_str().or_else(|| combo["set"].as_str()).unwrap_or("").to_string(),
            held_out: v["held_out"].as_bool().unwrap_or(false),
            shift: v["shift"].as_f64().unwrap_or(f64::NAN),
            decision: v["decision"].as_f64().unwrap_or(f64::NAN),
            expected_direction: v["expected_direction"].as_bool().unwrap_or(false),
            decision_expected: v["decision_expected"].as_bool().unwrap_or(false),
            prior_x: v["prior"]["x_side"].as_f64(),
            prior_x_other: v["prior"]["other_side"].as_f64(),
            prior_shift: v["prior"]["shift"].as_f64(),
            prior_x_ab: v["prior"]["x_ab"].as_f64(),
            value_ab: v["prior"]["value_ab"].as_f64(),
            teacher_prefers_x: v["teacher"]["prefers_x"].as_bool(),
            teacher_gap_x: v["teacher"]["x_side_gap"].as_f64(),
            teacher_value_ab: v["teacher"]["value_ab"].as_f64(),
            blind_spot: v["blind_spot"].as_bool(),
            prop: opt_s(&combo["prop"]),
            combo_side: opt_s(&combo["side"]),
            // the key's own reader part (`verb.quant.via`); the tag spells an object as `quant=..;verb=..;via=..`
            reader: v["family"].as_str().and_then(reader_of_key).or_else(|| opt_s(&combo["reader"])),
        })
    }

    /// A metric as a number (`METRICS`): 0/1 for the booleans; None when not measured.
    pub fn metric(&self, m: &str) -> Option<f64> {
        let b = |x: bool| if x { 1.0 } else { 0.0 };
        match m {
            "expected_direction" => Some(b(self.expected_direction)),
            "decision" => Some(b(self.decision_expected)),
            "blind_spot" => self.blind_spot.map(b),
            "prior_x" => self.prior_x,
            _ => None,
        }
    }
}

/// The metrics compared and watched for regressions, and whether higher is better.
pub const METRICS: [(&str, bool); 4] = [("expected_direction", true), ("decision", true), ("prior_x", true), ("blind_spot", false)];

/// Every row of a transfer file (`transfer-<network>.jsonl`).
pub fn read_rows(path: &Path) -> Result<Vec<Row>, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut out = Vec::new();
    for (k, line) in text.lines().enumerate() {
        if line.trim().is_empty() {
            continue;
        }
        let v: Value = serde_json::from_str(line).map_err(|e| format!("{}:{}: {e}", path.display(), k + 1))?;
        out.push(Row::from_json(&v).ok_or_else(|| format!("{}:{}: no id", path.display(), k + 1))?);
    }
    Ok(out)
}

// ------------------------------------------------------------------ bootstraps
/// The q-th percentile (0..=100) of sorted values by linear interpolation (numpy's default).
pub fn percentile(sorted: &[f64], q: f64) -> f64 {
    if sorted.is_empty() {
        return f64::NAN;
    }
    let pos = (q / 100.0) * (sorted.len() - 1) as f64;
    let (lo, hi) = (pos.floor() as usize, pos.ceil() as usize);
    sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo as f64)
}

fn interval(mut ms: Vec<f64>) -> (f64, f64) {
    ms.retain(|x| x.is_finite());
    ms.sort_by(|a, b| a.partial_cmp(b).expect("finite"));
    (percentile(&ms, 2.5), percentile(&ms, 97.5))
}

/// The mean of `d` and the 95% percentile interval of `boot` means of pairs resampled with replacement.
pub fn bootstrap_pairs(d: &[f64], boot: usize, seed: u64) -> (f64, f64, f64) {
    if d.is_empty() {
        return (f64::NAN, f64::NAN, f64::NAN);
    }
    let n = d.len();
    let mean = d.iter().sum::<f64>() / n as f64;
    let mut rng = Rng::new(mix64(seed));
    let ms: Vec<f64> = (0..boot.max(1)).map(|_| (0..n).map(|_| d[rng.gen_index(n)]).sum::<f64>() / n as f64).collect();
    let (lo, hi) = interval(ms);
    (mean, lo, hi)
}

/// The mean of the values (pooled over clusters) and the 95% percentile interval of `boot` pooled means of clusters
/// resampled with replacement (module notes); NaN bounds with fewer than `MIN_CLUSTERS` clusters.
pub fn bootstrap_clusters(clusters: &[Vec<f64>], boot: usize, seed: u64) -> (f64, f64, f64) {
    let all: Vec<f64> = clusters.iter().flatten().copied().collect();
    if all.is_empty() {
        return (f64::NAN, f64::NAN, f64::NAN);
    }
    let mean = all.iter().sum::<f64>() / all.len() as f64;
    let k = clusters.len();
    if k < MIN_CLUSTERS {
        return (mean, f64::NAN, f64::NAN);
    }
    let mut rng = Rng::new(mix64(seed ^ 0xc1a5_7e25));
    let ms: Vec<f64> = (0..boot.max(1))
        .map(|_| {
            let (mut s, mut n) = (0f64, 0usize);
            for _ in 0..k {
                let c = &clusters[rng.gen_index(k)];
                s += c.iter().sum::<f64>();
                n += c.len();
            }
            if n == 0 { f64::NAN } else { s / n as f64 }
        })
        .collect();
    let (lo, hi) = interval(ms);
    (mean, lo, hi)
}

/// ABOVE, BELOW or NOT SHOWN (module notes; NaN bounds: NOT SHOWN).
pub fn verdict(lo: f64, hi: f64) -> &'static str {
    if lo > 0.0 {
        "ABOVE"
    } else if hi < 0.0 {
        "BELOW"
    } else {
        "NOT SHOWN"
    }
}

fn num(x: f64) -> Value {
    if x.is_finite() {
        json!(x)
    } else {
        Value::Null
    }
}

/// Values grouped by cluster (the row's combination), in cluster order.
fn by_cluster<'a>(rows: &[&'a Row], f: &dyn Fn(&Row) -> Option<f64>) -> Vec<Vec<f64>> {
    let mut m: BTreeMap<&str, Vec<f64>> = BTreeMap::new();
    for r in rows {
        if let Some(x) = f(r) {
            m.entry(r.family.as_str()).or_default().push(x);
        }
    }
    m.into_values().collect()
}

fn mean_of(xs: impl Iterator<Item = f64>) -> Value {
    let v: Vec<f64> = xs.filter(|x| x.is_finite()).collect();
    if v.is_empty() {
        Value::Null
    } else {
        json!(v.iter().sum::<f64>() / v.len() as f64)
    }
}

// ------------------------------------------------------------------ summaries
/// One group's rates (each with its interval by pair and by combination) and means (module notes).
pub fn group_stats(rows: &[&Row], boot: usize, seed: u64) -> Value {
    let mut j = json!({"pairs": rows.len(), "combinations": by_cluster(rows, &|_| Some(0.0)).len()});
    let rates: [(&str, &dyn Fn(&Row) -> Option<bool>); 3] = [
        ("expected_direction", &|r: &Row| Some(r.expected_direction)),
        ("decision", &|r: &Row| Some(r.decision_expected)),
        ("blind_spot", &|r: &Row| r.blind_spot),
    ];
    for (k, (name, f)) in rates.iter().enumerate() {
        let hits: Vec<bool> = rows.iter().filter_map(|r| f(r)).collect();
        let (rate, lo, hi) = rate_ci(&hits, boot, seed ^ k as u64);
        let (_, clo, chi) = bootstrap_clusters(&by_cluster(rows, &|r| f(r).map(|b| if b { 1.0 } else { 0.0 })), boot, seed ^ k as u64 ^ 0x77);
        let count = if *name == "blind_spot" { "blind_spots".to_string() } else { (*name).to_string() };
        j[count] = json!(hits.iter().filter(|&&x| x).count());
        j[format!("{name}_rate")] = num(rate);
        j[format!("{name}_ci95")] = json!([num(lo), num(hi)]);
        j[format!("{name}_ci95_combinations")] = json!([num(clo), num(chi)]);
    }
    j["teacher_read"] = json!(rows.iter().filter(|r| r.teacher_prefers_x.is_some()).count());
    j["teacher_prefers_x"] = json!(rows.iter().filter(|r| r.teacher_prefers_x == Some(true)).count());
    j["prior_under_blind"] = json!(rows.iter().filter(|r| r.prior_x.is_some_and(|p| p < BLIND_PRIOR)).count());
    j["mean_shift"] = mean_of(rows.iter().map(|r| r.shift));
    j["mean_decision"] = mean_of(rows.iter().map(|r| r.decision));
    j["prior_x_mean"] = mean_of(rows.iter().filter_map(|r| r.prior_x));
    j["prior_x_other_mean"] = mean_of(rows.iter().filter_map(|r| r.prior_x_other));
    j["prior_shift_mean"] = mean_of(rows.iter().filter_map(|r| r.prior_shift));
    j["prior_x_ab_mean"] = mean_of(rows.iter().filter_map(|r| r.prior_x_ab));
    j["value_ab_mean"] = mean_of(rows.iter().filter_map(|r| r.value_ab));
    j["value_ab_abs_mean"] = mean_of(rows.iter().filter_map(|r| r.value_ab.map(f64::abs)));
    j["teacher_value_ab_mean"] = mean_of(rows.iter().filter_map(|r| r.teacher_value_ab));
    j["teacher_gap_x_mean"] = mean_of(rows.iter().filter_map(|r| r.teacher_gap_x));
    j
}

fn grouped(rows: &[Row], key: &dyn Fn(&Row) -> String, boot: usize, seed: u64) -> Value {
    let mut g: BTreeMap<String, Vec<&Row>> = BTreeMap::new();
    for r in rows {
        g.entry(key(r)).or_default().push(r);
    }
    g.iter().map(|(k, rs)| (k.clone(), group_stats(rs, boot, seed ^ fnv(k)))).collect::<serde_json::Map<String, Value>>().into()
}

/// A network's summary: overall, per combination (family), per kind, per combination and kind, and each
/// combination's mechanism (property, side, reader) for the trace.
pub fn summarize(rows: &[Row], boot: usize, seed: u64) -> Value {
    let all: Vec<&Row> = rows.iter().collect();
    let mut mech: BTreeMap<String, Value> = BTreeMap::new();
    for r in rows {
        if let (Some(p), Some(s), Some(rd)) = (&r.prop, &r.combo_side, &r.reader) {
            mech.entry(r.family.clone()).or_insert_with(|| json!({"prop": p, "side": s, "reader": rd, "set": r.set}));
        }
    }
    json!({
        "overall": group_stats(&all, boot, seed),
        "combinations": grouped(rows, &|r| r.family.clone(), boot, seed),
        "kinds": grouped(rows, &|r| r.kind.clone(), boot, seed),
        "combination_kinds": grouped(rows, &|r| format!("{} / {}", r.family, r.kind), boot, seed),
        "mechanisms": mech,
    })
}

// ------------------------------------------------------------------ comparing two pilots
fn compare_group(a: &BTreeMap<&str, &Row>, b: &BTreeMap<&str, &Row>, ids: &[&str], boot: usize, seed: u64) -> Value {
    let mut out = serde_json::Map::new();
    out.insert("pairs".into(), json!(ids.len()));
    for (m, _) in METRICS {
        let both: Vec<(&str, f64, f64)> = ids.iter().filter_map(|id| Some((a[id].family.as_str(), a[id].metric(m)?, b[id].metric(m)?))).collect();
        let d: Vec<f64> = both.iter().map(|(_, x, y)| x - y).collect();
        let (diff, lo, hi) = bootstrap_pairs(&d, boot, seed ^ fnv(m));
        let mut cl: BTreeMap<&str, Vec<f64>> = BTreeMap::new();
        for (f, x, y) in &both {
            cl.entry(f).or_default().push(x - y);
        }
        let clusters: Vec<Vec<f64>> = cl.into_values().collect();
        let (_, clo, chi) = bootstrap_clusters(&clusters, boot, seed ^ fnv(m));
        let n = both.len();
        let mean = |f: &dyn Fn(&(&str, f64, f64)) -> f64| if n == 0 { Value::Null } else { json!(both.iter().map(f).sum::<f64>() / n as f64) };
        let mut j = json!({"pairs": n, "combinations": clusters.len(), "a": mean(&|p| p.1), "b": mean(&|p| p.2), "difference": num(diff),
                           "interval95": [num(lo), num(hi)], "verdict": if n < 2 { "NOT SHOWN" } else { verdict(lo, hi) },
                           "interval95_combinations": [num(clo), num(chi)],
                           "verdict_combinations": if clusters.len() < MIN_CLUSTERS { "NOT SHOWN" } else { verdict(clo, chi) }});
        if m != "prior_x" {
            j["count_a"] = json!(both.iter().filter(|p| p.1 > 0.5).count());
            j["count_b"] = json!(both.iter().filter(|p| p.2 > 0.5).count());
        }
        out.insert(m.into(), j);
    }
    out.into()
}

/// The paired comparison of two networks' rows (module notes): overall and per kind.
pub fn compare(a: &[Row], b: &[Row], boot: usize, seed: u64) -> Value {
    let am: BTreeMap<&str, &Row> = a.iter().map(|r| (r.id.as_str(), r)).collect();
    let bm: BTreeMap<&str, &Row> = b.iter().map(|r| (r.id.as_str(), r)).collect();
    let ids: Vec<&str> = am.keys().filter(|k| bm.contains_key(*k)).copied().collect();
    let mut kinds: BTreeMap<String, Vec<&str>> = BTreeMap::new();
    for id in &ids {
        kinds.entry(am[id].kind.clone()).or_default().push(id);
    }
    json!({
        "format": COMPARE_FORMAT,
        "pairs_a": a.len(), "pairs_b": b.len(), "pairs": ids.len(),
        "only_a": a.len() - ids.len(), "only_b": b.len() - ids.len(),
        "boot": boot, "seed": seed,
        "overall": compare_group(&am, &bm, &ids, boot, seed),
        "kinds": kinds.iter().map(|(k, v)| (k.clone(), compare_group(&am, &bm, v, boot, seed ^ fnv(k)))).collect::<serde_json::Map<String, Value>>(),
        "rule": rules()["compare"],
    })
}

// ------------------------------------------------------------------ regressions
fn mean_se(x: &[f64]) -> (f64, f64) {
    let n = x.len() as f64;
    let m = x.iter().sum::<f64>() / n;
    let sd = (x.iter().map(|v| (v - m).powi(2)).sum::<f64>() / (n - 1.0)).sqrt();
    (m, sd / n.sqrt())
}

/// The regression flags over one arm's milestones, in time order (module notes).
pub fn regressions(series: &[(String, Vec<Row>)]) -> Value {
    let mut flags = Vec::new();
    let (mut checks, mut not_judged) = (0usize, 0usize);
    let groups_of = |rows: &[Row]| -> BTreeMap<String, Vec<Row>> {
        let mut g: BTreeMap<String, Vec<Row>> = BTreeMap::new();
        g.insert("overall".into(), rows.to_vec());
        for r in rows {
            g.entry(r.family.clone()).or_default().push(r.clone());
        }
        g
    };
    let per: Vec<BTreeMap<String, Vec<Row>>> = series.iter().map(|(_, rows)| groups_of(rows)).collect();
    let mean = |rows: &[Row], m: &str| -> Option<f64> {
        let v: Vec<f64> = rows.iter().filter_map(|r| r.metric(m)).collect();
        (!v.is_empty()).then(|| v.iter().sum::<f64>() / v.len() as f64)
    };
    let mut names: Vec<String> = per.iter().flat_map(|g| g.keys().cloned()).collect();
    names.sort();
    names.dedup();
    let mut values: BTreeMap<String, BTreeMap<String, Vec<Value>>> = BTreeMap::new();
    for g in &names {
        for (m, higher) in METRICS {
            let vals: Vec<Option<f64>> = per.iter().map(|p| p.get(g).and_then(|rows| mean(rows, m))).collect();
            values.entry(g.clone()).or_default().insert(m.to_string(), vals.iter().map(|v| v.map_or(Value::Null, |x| json!(x))).collect());
            for t in 1..series.len() {
                let Some(cur) = vals[t] else { continue };
                let mut best: Option<(usize, f64)> = None;
                for (s, v) in vals[..t].iter().enumerate() {
                    if let Some(x) = *v {
                        if best.is_none_or(|(_, b)| if higher { x > b } else { x < b }) {
                            best = Some((s, x));
                        }
                    }
                }
                let Some((b, bv)) = best else { continue };
                checks += 1;
                let rows_t: BTreeMap<&str, &Row> = per[t][g].iter().map(|r| (r.id.as_str(), r)).collect();
                // paired differences, a drop negative, with each pair's combination
                let d: Vec<(&str, f64)> = per[b][g]
                    .iter()
                    .filter_map(|rb| {
                        let rt = rows_t.get(rb.id.as_str())?;
                        let (x, y) = (rt.metric(m)?, rb.metric(m)?);
                        Some((rb.family.as_str(), if higher { x - y } else { y - x }))
                    })
                    .collect();
                let (md, se, units) = if g == "overall" {
                    let mut cl: BTreeMap<&str, Vec<f64>> = BTreeMap::new();
                    for (f, x) in &d {
                        cl.entry(f).or_default().push(*x);
                    }
                    let means: Vec<f64> = cl.values().map(|v| v.iter().sum::<f64>() / v.len() as f64).collect();
                    if means.len() < MIN_CLUSTERS {
                        not_judged += 1;
                        continue;
                    }
                    let (_, se) = mean_se(&means);
                    (d.iter().map(|x| x.1).sum::<f64>() / d.len() as f64, se, means.len())
                } else {
                    let v: Vec<f64> = d.iter().map(|x| x.1).collect();
                    if v.len() < 2 {
                        not_judged += 1;
                        continue;
                    }
                    let (m_, se) = mean_se(&v);
                    (m_, se, v.len())
                };
                if md < 0.0 && -md > 2.0 * se {
                    flags.push(json!({"milestone": series[t].0, "group": g, "metric": m, "value": cur, "best": bv, "best_at": series[b].0,
                                      "drop": -md, "se": se, "pairs": d.len(), "units": units,
                                      "noise_by": if g == "overall" { "combination" } else { "pair" }, "higher_is_better": higher}));
                }
            }
        }
    }
    json!({
        "format": REGRESS_FORMAT,
        "milestones": series.iter().map(|(l, rows)| json!({"label": l, "pairs": rows.len()})).collect::<Vec<_>>(),
        "rule": rules()["regression"],
        "checks": checks, "not_judged": not_judged,
        "flags": flags,
        "values": values,
    })
}

// ------------------------------------------------------------------ the kept list
/// One kept pair (`Kept`): its id, combination (or family) and kind, the lore its sides were balanced to (A, B: the
/// mover's and the opponent's), its fingerprint after balancing, and its reference verdict.
#[derive(Clone, Debug, PartialEq)]
pub struct KeptPair {
    pub id: String,
    pub family: String,
    pub kind: String,
    pub lore: [(i16, i16); 2],
    pub fingerprint: String,
    pub reference: Value,
}

impl KeptPair {
    /// `sc` as kept, after balancing, with its reference verdict.
    pub fn of(sc: &Scenario, reference: Value) -> KeptPair {
        KeptPair {
            id: sc.id.clone(),
            family: sc.family_name(),
            kind: sc.recipe.clone(),
            lore: [(sc.a.lore(sc.me), sc.a.lore(1 - sc.me)), (sc.b.lore(sc.me), sc.b.lore(1 - sc.me))],
            fingerprint: fingerprint(sc),
            reference,
        }
    }

    /// Sets `sc` (generated afresh, unbalanced) to this pair's lore and checks its fingerprint.
    pub fn restore(&self, sc: &mut Scenario) -> Result<(), String> {
        let me = sc.me;
        sc.a.test_lore(me, self.lore[0].0);
        sc.a.test_lore(1 - me, self.lore[0].1);
        sc.b.test_lore(me, self.lore[1].0);
        sc.b.test_lore(1 - me, self.lore[1].1);
        let fp = fingerprint(sc);
        if fp != self.fingerprint {
            return Err(format!("kept pair {} differs from the kept list's (fingerprint {fp}, the list's {})", self.id, self.fingerprint));
        }
        Ok(())
    }
}

/// The kept-pair list (`kept.json`, `lorcana-transfer-kept/1`): the scenario source and the settings that made it,
/// and the pairs the pilots ran on; `--kept FILE` rebuilds exactly these pairs.
#[derive(Clone, Debug, PartialEq)]
pub struct Kept {
    pub source: Value,
    pub balance: Value,
    pub reference: Value,
    pub generated: usize,
    pub pairs: Vec<KeptPair>,
    pub dropped: Vec<Value>,
}

impl Kept {
    pub fn to_json(&self) -> Value {
        json!({
            "format": KEPT_FORMAT, "source": self.source, "balance": self.balance, "reference": self.reference,
            "generated": self.generated, "kept": self.pairs.len(),
            "pairs": self.pairs.iter().map(|p| json!({"id": p.id, "family": p.family, "kind": p.kind,
                                                        "lore": {"A": [p.lore[0].0, p.lore[0].1], "B": [p.lore[1].0, p.lore[1].1]},
                                                        "fingerprint": p.fingerprint, "reference": p.reference})).collect::<Vec<_>>(),
            "dropped": self.dropped,
        })
    }

    pub fn from_json(v: &Value) -> Result<Kept, String> {
        if v["format"].as_str() != Some(KEPT_FORMAT) {
            return Err(format!("not a {KEPT_FORMAT} file (format {})", v["format"]));
        }
        let lore = |x: &Value| -> Result<(i16, i16), String> {
            let a = x.as_array().filter(|a| a.len() == 2).ok_or("a side's lore is [mover, opponent]")?;
            let n = |k: usize| a[k].as_i64().map(|v| v as i16).ok_or("lore is a number");
            Ok((n(0)?, n(1)?))
        };
        let pairs = v["pairs"]
            .as_array()
            .ok_or("no pairs")?
            .iter()
            .map(|p| -> Result<KeptPair, String> {
                Ok(KeptPair {
                    id: p["id"].as_str().ok_or("a pair without an id")?.to_string(),
                    family: p["family"].as_str().unwrap_or("").to_string(),
                    kind: p["kind"].as_str().unwrap_or("").to_string(),
                    lore: [lore(&p["lore"]["A"])?, lore(&p["lore"]["B"])?],
                    fingerprint: p["fingerprint"].as_str().unwrap_or("").to_string(),
                    reference: p["reference"].clone(),
                })
            })
            .collect::<Result<Vec<_>, String>>()?;
        Ok(Kept {
            source: v["source"].clone(),
            balance: v["balance"].clone(),
            reference: v["reference"].clone(),
            generated: v["generated"].as_u64().unwrap_or(0) as usize,
            pairs,
            dropped: v["dropped"].as_array().cloned().unwrap_or_default(),
        })
    }

    pub fn read(path: &Path) -> Result<Kept, String> {
        let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
        let v: Value = serde_json::from_str(&text).map_err(|e| format!("{}: {e}", path.display()))?;
        Kept::from_json(&v).map_err(|e| format!("{}: {e}", path.display()))
    }
}

/// A scenario's fingerprint: fnv-1a of its description (its positions as the mover sees them, its moves), as hex.
pub fn fingerprint(sc: &Scenario) -> String {
    format!("{:016x}", fnv(&sc.to_json().to_string()))
}

// ------------------------------------------------------------------ markdown
fn pct(v: &Value) -> String {
    v.as_f64().map_or("-".into(), |x| format!("{:.0}%", 100.0 * x))
}

fn ci(v: &Value) -> String {
    match (v[0].as_f64(), v[1].as_f64()) {
        (Some(a), Some(b)) => format!("[{:.0}, {:.0}]", 100.0 * a, 100.0 * b),
        _ => "-".into(),
    }
}

fn f3(v: &Value) -> String {
    v.as_f64().map_or("-".into(), |x| format!("{x:+.3}"))
}

fn stat_row(name: &str, g: &Value) -> String {
    format!("| {name} | {} / {} | {} {} {} | {} {} {} | {}/{} | {} | {} | {} |", g["pairs"], g["combinations"], pct(&g["expected_direction_rate"]),
            ci(&g["expected_direction_ci95"]), ci(&g["expected_direction_ci95_combinations"]), pct(&g["decision_rate"]), ci(&g["decision_ci95"]),
            ci(&g["decision_ci95_combinations"]), g["blind_spots"], g["teacher_read"], pct(&g["prior_x_mean"]), f3(&g["value_ab_mean"]),
            f3(&g["prior_x_ab_mean"]))
}

const HEAD: &str = "| network | pairs / combinations | expected direction [by pair] [by combination] | decision [by pair] [by combination] | blind spots / taught | prior on X (X side) | value A-B | prior on X A-B |\n|---|---|---|---|---|---|---|---|";

/// The short markdown table of a run: overall per network, then per combination and per kind.
pub fn markdown(title: &str, nets: &[(String, Value)]) -> String {
    let mut s = format!("# {title}\n\nRates at the transfer simulations (64), with 95% intervals by pair and by combination; prior: the network \
                         alone; blind spot: the teacher reliably prefers X on the X side while the prior on X there is under {:.0}%.\n\n\
                         ## Overall\n\n{HEAD}\n", 100.0 * BLIND_PRIOR);
    for (p, sum) in nets {
        s += &stat_row(p, &sum["overall"]);
        s.push('\n');
    }
    for (section, key) in [("Per combination", "combinations"), ("Per kind", "kinds")] {
        s += &format!("\n## {section}\n\n{}\n", HEAD.replacen("| network |", "| group / network |", 1));
        let mut groups: Vec<String> = nets.iter().flat_map(|(_, sum)| sum[key].as_object().map(|o| o.keys().cloned().collect::<Vec<_>>()).unwrap_or_default()).collect();
        groups.sort();
        groups.dedup();
        for g in groups {
            for (p, sum) in nets {
                if let Some(v) = sum[key].get(&g) {
                    s += &stat_row(&format!("`{g}` / {p}"), v);
                    s.push('\n');
                }
            }
        }
    }
    s
}

/// A comparison as markdown.
pub fn markdown_compare(a: &str, b: &str, v: &Value) -> String {
    let mut s = format!("| metric | pairs / combinations | {a} | {b} | A - B | by pair: 95% interval, verdict | by combination: 95% interval, verdict |\n\
                         |---|---|---|---|---|---|---|\n");
    let n3 = |x: &Value| x.as_f64().map_or("-".into(), |x| format!("{x:.3}"));
    let row = |name: &str, g: &Value| -> String {
        format!("| {name} | {} / {} | {} | {} | {} | [{}, {}] {} | [{}, {}] {} |\n", g["pairs"], g["combinations"], n3(&g["a"]), n3(&g["b"]),
                n3(&g["difference"]), n3(&g["interval95"][0]), n3(&g["interval95"][1]), g["verdict"].as_str().unwrap_or(""),
                n3(&g["interval95_combinations"][0]), n3(&g["interval95_combinations"][1]), g["verdict_combinations"].as_str().unwrap_or(""))
    };
    for (m, _) in METRICS {
        s += &row(m, &v["overall"][m]);
    }
    for (k, g) in v["kinds"].as_object().into_iter().flatten() {
        for (m, _) in METRICS {
            s += &row(&format!("{k}: {m}"), &g[m]);
        }
    }
    s
}

/// The regression flags as markdown.
pub fn markdown_regressions(v: &Value) -> String {
    let flags = v["flags"].as_array().cloned().unwrap_or_default();
    let mut s = format!("{} checks, {} flags ({} not judged: too few common pairs or combinations).\n\n", v["checks"], flags.len(), v["not_judged"]);
    if !flags.is_empty() {
        s += "| milestone | group | metric | value | best earlier | at | drop | se | noise by |\n|---|---|---|---|---|---|---|---|---|\n";
        for f in &flags {
            let n = |k: &str| f[k].as_f64().map_or("-".into(), |x| format!("{x:.3}"));
            s += &format!("| {} | `{}` | {} | {} | {} | {} | {} | {} | {} ({}) |\n", f["milestone"].as_str().unwrap_or(""), f["group"].as_str().unwrap_or(""),
                          f["metric"].as_str().unwrap_or(""), n("value"), n("best"), f["best_at"].as_str().unwrap_or(""), n("drop"), n("se"),
                          f["noise_by"].as_str().unwrap_or(""), f["units"]);
        }
    }
    s
}
