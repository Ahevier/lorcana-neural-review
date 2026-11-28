//! Read-only policy agreement diagnosis with exact prediction-tie accounting.
use std::path::{Path, PathBuf};
use lorcana_planner::cardnet::model::CardNet;
use lorcana_planner::cardnet::record::ObsRecord;
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_train::{Fit, Records};
use lorcana_planner::net::sha256_file;
use serde_json::{json, Value};

fn fail(s: &str) -> ! { eprintln!("cardnet_tie_probe: {s}"); std::process::exit(2) }

#[derive(Default)]
struct Totals {
    n: usize, tied: usize, all_tied: usize, optimistic: f64, uniform: f64, first: f64,
    uniform_teacher_set: f64, teacher_probability: f64, target_dot_policy: f64,
    target_on_prediction_max: f64, ce: f64, mean_max_count: f64,
}

fn add(t: &mut Totals, logits: &[f32], visits: &[u16]) {
    assert!(!logits.is_empty() && logits.len() == visits.len());
    let mx = logits.iter().copied().fold(logits[0], |a, b| if b > a { b } else { a });
    let mut p: Vec<f32> = logits.iter().map(|&x| (x - mx).exp()).collect();
    let total: f32 = p.iter().sum();
    for x in &mut p { *x /= total; }
    let max_p = p.iter().copied().fold(p[0], |a, b| if b > a { b } else { a });
    let predicted: Vec<usize> = p.iter().enumerate().filter(|(_, x)| **x == max_p).map(|(i, _)| i).collect();
    let max_v = *visits.iter().max().unwrap();
    let teacher = visits.iter().position(|&v| v == max_v).unwrap();
    let target_total: f32 = visits.iter().map(|&x| f32::from(x)).sum();
    assert!(target_total > 0.0);
    let optimistic = p[teacher] == max_p;
    t.n += 1; t.tied += usize::from(predicted.len() > 1); t.all_tied += usize::from(predicted.len() == p.len());
    t.optimistic += if optimistic { 1.0 } else { 0.0 }; t.uniform += if optimistic { 1.0 / predicted.len() as f64 } else { 0.0 };
    t.first += if predicted[0] == teacher { 1.0 } else { 0.0 };
    t.uniform_teacher_set += predicted.iter().filter(|&&i| visits[i] == max_v).count() as f64 / predicted.len() as f64;
    t.teacher_probability += p.iter().zip(visits).filter(|(_, v)| **v == max_v).map(|(x, _)| f64::from(*x)).sum::<f64>();
    t.mean_max_count += predicted.len() as f64;
    for (i, &v) in visits.iter().enumerate() {
        let pi = f32::from(v) / target_total;
        t.ce -= f64::from(pi) * f64::from(p[i]).max(1e-12).ln();
        t.target_dot_policy += f64::from(pi) * f64::from(p[i]);
        if p[i] == max_p { t.target_on_prediction_max += f64::from(pi); }
    }
}

fn value(t: &Totals) -> Value {
    let n = t.n as f64;
    json!({"records": t.n, "prediction_tie_records": t.tied, "all_predictions_tied_records": t.all_tied,
        "prediction_tie_fraction": t.tied as f64 / n, "mean_prediction_max_count": t.mean_max_count/n,
        "old_optimistic_top1": t.optimistic/n, "uniform_prediction_tie_expected_top1": t.uniform/n,
        "first_argmax_top1": t.first/n, "uniform_tie_expected_any_teacher_max": t.uniform_teacher_set/n,
        "policy_probability_on_teacher_max_set": t.teacher_probability/n,
        "target_dot_policy": t.target_dot_policy/n, "target_mass_on_prediction_max_set": t.target_on_prediction_max/n,
        "cross_entropy": t.ce/n})
}

fn hash(p: &Path) -> String { sha256_file(p).unwrap_or_else(|e| fail(&e.to_string())) }

fn main() {
    let (mut data, mut nets, mut out) = (Vec::<PathBuf>::new(), Vec::<(String, PathBuf)>::new(), PathBuf::new());
    let mut args = std::env::args().skip(1).peekable();
    while let Some(arg) = args.next() {
        let mut next = || args.next().unwrap_or_else(|| fail(&format!("{arg} needs a value")));
        match arg.as_str() {
            "--data" => { data.push(PathBuf::from(next())); while args.peek().is_some_and(|x| !x.starts_with("--")) { data.push(PathBuf::from(args.next().unwrap())); } }
            "--net" => { let s = next(); let (label, path) = s.split_once('=').unwrap_or_else(|| fail("--net LABEL=PATH")); nets.push((label.to_string(), PathBuf::from(path))); }
            "--out" => out = PathBuf::from(next()),
            "--help" => { println!("cardnet_tie_probe --data CNR_OR_DIR [MORE...] --net LABEL=MODEL [--net LABEL=MODEL ...] --out NEW_SUMMARY.json"); std::process::exit(0); }
            _ => fail(&format!("unknown argument {arg}")),
        }
    }
    if data.is_empty() || nets.is_empty() || out.as_os_str().is_empty() || out.exists() { fail("data, networks and a new output path are required"); }
    let tokens = CardTokens::builtin();
    let first = CardNet::load(&nets[0].1).unwrap_or_else(|e| fail(&e));
    let records = Records::load(&data, Some(&Fit { cfg: &first.cfg, tokens: &tokens }), 1).unwrap_or_else(|e| fail(&e));
    let (_, ids) = records.split(20);
    if ids.is_empty() { fail("empty held-out split"); }
    let mut results = serde_json::Map::new();
    for (label, path) in nets {
        let net = CardNet::load(&path).unwrap_or_else(|e| fail(&e)); net.check_tokens(&tokens).unwrap_or_else(|e| fail(&e));
        if net.cfg != first.cfg { fail("network configurations differ"); }
        let cached = net.evaluator(&tokens).unwrap_or_else(|e| fail(&e));
        let (mut reference, mut runtime) = (Totals::default(), Totals::default());
        let (mut arithmetic_max, mut arithmetic_different) = (0f32, 0usize);
        for chunk in ids.chunks(64) {
            let samples: Vec<ObsRecord> = chunk.iter().map(|&i| records.get_trained(i)).collect();
            let batch: Vec<_> = samples.iter().map(|r| (&r.obs, r.moves.as_slice())).collect();
            let (_, logits) = net.forward_batch(&tokens, &batch);
            for (r, reference_logits) in samples.iter().zip(logits) {
                let (_, runtime_logits) = cached.evaluate(&r.obs, &r.moves);
                add(&mut reference, &reference_logits, &r.visits);
                add(&mut runtime, &runtime_logits, &r.visits);
                let difference = reference_logits.iter().zip(&runtime_logits).map(|(a, b)| (a-b).abs()).fold(0f32, f32::max);
                arithmetic_max = arithmetic_max.max(difference);
                arithmetic_different += usize::from(difference != 0.0);
            }
        }
        results.insert(label.clone(), json!({"net": path, "net_sha256": hash(&path), "reference_f32": value(&reference),
            "cached_runtime": value(&runtime), "arithmetic_max_logit_difference": arithmetic_max,
            "arithmetic_different_records": arithmetic_different}));
        eprintln!("tie probe {label}: optimistic {:.4}, uniform-tie {:.4}, reference ties {} / {}", reference.optimistic/reference.n as f64, reference.uniform/reference.n as f64, reference.tied, reference.n);
    }
    let result = json!({"format": "lorcana-cardnet-tie-diagnostic/1", "games_played": 0, "held_out_every": 20,
        "held_out_records": ids.len(), "source_records": records.len(), "models": results,
        "sources": records.files.iter().map(|(p, n)| json!({"file": p, "records": n, "sha256": hash(p)})).collect::<Vec<_>>(),
        "meaning": "Optimistic top1 gives full credit whenever the first teacher-best move ties for maximum predicted probability. Uniform prediction-tie expectation removes that full-credit convention. Deterministic-first can remain biased because CNR moves are stored teacher-best-first. None establishes game strength."});
    if let Some(parent) = out.parent() { std::fs::create_dir_all(parent).unwrap_or_else(|e| fail(&e.to_string())); }
    std::fs::write(out, serde_json::to_vec_pretty(&result).unwrap()).unwrap();
    println!("{result}");
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn flat_prediction_is_not_perfect_agreement() {
        let mut t = Totals::default(); add(&mut t, &[0., 0., 0.], &[0, 10, 0]);
        assert_eq!(t.optimistic, 1.); assert!((t.uniform - 1./3.).abs() < 1e-12); assert_eq!(t.first, 0.);
    }
    #[test]
    fn unique_predictions_match_the_old_score() {
        let mut t = Totals::default(); add(&mut t, &[0., 1.], &[0, 10]);
        assert_eq!(t.optimistic, 1.); assert_eq!(t.uniform, 1.); assert_eq!(t.tied, 0);
    }
}
