//! Bounded full-policy V6 actor fitting from unchanged source trajectories.
//!
//! Full teacher policies, not guarded student choices or carrier CNR visits,
//! supply nonproof targets. Every nonproof state has four original-G8 1024-sim
//! known-world policies. Certified wins remain a set. All finite scheduled
//! archives are development candidates; CE and baseline KL do not select them.
use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};
use std::time::Instant;

use lorcana_planner::cardnet::model::{Adam, CardNet, Example, Layout};
use lorcana_planner::cardnet::record::{self, ObsRecord, Origin, NO_MOVE};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_train::{Fit, Records};
use lorcana_planner::net::{sha256_file, sha256_hex};
use lorcana_planner::pycompat::{J, Pcg64};
use lorcana_planner::tasks::mix64;
use serde_json::{json, Value};

const LABEL_FORMAT: &str = "lorcana-full-policy-label/1";
const RUN_FORMAT: &str = "lorcana-full-policy-data/1";
const SUMMARY_FORMAT: &str = "lorcana-full-policy-data/1";
const MOVE_CONTRACT: &str = "role-participants/6";
const G8_BIN_SHA256:&str="c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab";
const CHECKPOINTS: [usize; 6] = [32, 64, 128, 256, 512, 1024];
const MAX_STEPS: usize = 1024;
const DEFAULT_STEPS: usize = 1024;
const DEFAULT_SECONDS: u64 = 1600;
const BATCH: usize = 128;
const LEARNING_RATE: f64 = 1e-4;
const SPLIT_RULE: &str = "validation iff mix64(game / 2) % 5 == 0; both starts of a source deal stay together";

fn fail(s: &str) -> ! { eprintln!("chain_full_policy_fit: {s}"); std::process::exit(2) }
fn need<T, E: std::fmt::Display>(r: Result<T, E>) -> T { r.unwrap_or_else(|e| fail(&e.to_string())) }
fn read_json(p: &Path) -> Value { need(serde_json::from_slice(&need(std::fs::read(p)))) }
fn write_json(p: &Path, v: &Value) { need(std::fs::write(p, need(serde_json::to_vec_pretty(v)))); }
fn no_eval(p: &Path) {
    let p = need(p.canonicalize());
    if p.ancestors().any(|a| a.join("EVAL_ONLY").exists()) { fail("evaluation-only source refused"); }
}
fn split(game: u64) -> bool { mix64(game / 2) % 5 == 0 }
fn frozen(n: &CardNet) -> Vec<std::ops::Range<usize>> {
    ["wv", "bv"].iter().map(|s| n.layout.range(Layout::index(s).unwrap())).collect()
}
fn value_equal(a: &CardNet, b: &CardNet) -> bool {
    frozen(a).iter().all(|r| a.params[r.clone()].iter().zip(&b.params[r.clone()]).all(|(x,y)| x.to_bits() == y.to_bits()))
}
fn update(n: &mut CardNet, original: &CardNet, adam: &mut Adam, g: &mut [f32]) {
    for r in frozen(n) { g[r].fill(0.0); }
    adam.update_with(n, g, LEARNING_RATE, 0.0, 0.0);
    for r in frozen(n) { n.params[r.clone()].copy_from_slice(&original.params[r]); }
}
fn probs(l: &[f32]) -> Vec<f64> {
    let mx = l.iter().copied().fold(f32::NEG_INFINITY, f32::max);
    let mut p: Vec<f64> = l.iter().map(|&x| f64::from(x - mx).exp()).collect();
    let z: f64 = p.iter().sum();
    for v in &mut p { *v /= z; }
    p
}
fn maxset(p: &[f64]) -> Vec<usize> {
    let mx = p.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    p.iter().enumerate().filter_map(|(i,&v)| (v == mx).then_some(i)).collect()
}
fn entropy(p: &[f64]) -> f64 { -p.iter().filter(|&&x| x > 0.0).map(|&x| x * x.ln()).sum::<f64>() }
fn ce(q: &[f64], p: &[f64]) -> f64 {
    -q.iter().zip(p).filter(|(q,_)| **q > 0.0).map(|(&q,&p)| q * p.max(1e-300).ln()).sum::<f64>()
}
fn mass(p: &[f64], rows: &[usize]) -> f64 { rows.iter().map(|&i| p[i]).sum() }
fn tie_agreement(p: &[f64], accepted: &[usize]) -> f64 {
    let tops = maxset(p);
    tops.iter().filter(|i| accepted.contains(i)).count() as f64 / tops.len() as f64
}
fn classes(r: &ObsRecord) -> Vec<Vec<usize>> {
    let mut out: Vec<Vec<usize>> = Vec::new();
    for (i,m) in r.moves.iter().enumerate() {
        if let Some(g) = out.iter_mut().find(|g| r.moves[g[0]] == *m) { g.push(i); }
        else { out.push(vec![i]); }
    }
    out
}
/// Equal input rows force equal logits. This is the representable CE projection,
/// not proof that the corresponding engine actions have identical consequences.
#[cfg(test)]
fn project_tied_rows(q: &[f64], groups: &[Vec<usize>]) -> Vec<f64> {
    let mut out = q.to_vec();
    for g in groups {
        let share = g.iter().map(|&i| q[i]).sum::<f64>() / g.len() as f64;
        for &i in g { out[i] = share; }
    }
    out
}
fn valid_probs(v: &Value, n: usize, name: &str) -> Result<Vec<f64>, String> {
    let a = v.as_array().ok_or_else(|| format!("{name} is not an array"))?;
    if a.len() != n { return Err(format!("{name} width {} differs from {n} rows", a.len())); }
    let q: Vec<f64> = a.iter().map(|x| x.as_f64().ok_or_else(|| format!("{name} contains a nonnumber"))).collect::<Result<_,_>>()?;
    if q.iter().any(|x| !x.is_finite() || *x < 0.0) || (q.iter().sum::<f64>() - 1.0).abs() > 1e-6 {
        return Err(format!("{name} must be finite, nonnegative and normalized"));
    }
    Ok(q)
}
fn row_set(v: &Value, n: usize, name: &str, nonempty: bool) -> Result<Vec<usize>, String> {
    let mut rows = v.as_array().ok_or_else(|| format!("{name} is not an array"))?.iter()
        .map(|x| x.as_u64().and_then(|x| usize::try_from(x).ok()).ok_or_else(|| format!("{name} contains an invalid row")))
        .collect::<Result<Vec<_>,_>>()?;
    let len = rows.len(); rows.sort_unstable(); rows.dedup();
    if rows.len() != len || rows.iter().any(|&i| i >= n) || (nonempty && rows.is_empty()) {
        return Err(format!("{name} contains duplicate/out-of-range rows or is empty"));
    }
    Ok(rows)
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Kind { Proof, Teacher }
impl Kind {
    fn name(self) -> &'static str { match self { Self::Proof => "proof", Self::Teacher => "full_teacher" } }
}
#[derive(Clone)]
struct Label {
    kind: Kind,
    accepted: Vec<usize>,
    teacher: Option<Vec<f64>>,
    compared: Option<[usize;2]>,
    legal_index: Vec<usize>,
    actual_played_legal: usize,
    student_original_legal: Option<usize>,
    evidence: Value,
}
fn full_teacher_policy(v:&Value, n:usize)->Result<Vec<f64>,String> {
    let q=valid_probs(&v["teacher_target"],n,"teacher_target")?;
    let worlds=v["teacher_worlds"].as_array().ok_or("teacher_worlds missing")?;
    if worlds.len()!=4 {return Err("full teacher must contain exactly four worlds".into());}
    let mut average=vec![0.0;n];let mut seeds=BTreeSet::new();let mut orders=BTreeSet::new();
    for (world,w) in worlds.iter().enumerate() {
        let seed=w["world_seed"].as_u64().ok_or("teacher world seed absent")?;
        let order=w["order_seed"].as_u64().ok_or("teacher order seed absent")?;
        if !seeds.insert(seed)||!orders.insert(order) {return Err("duplicate teacher world/order seed".into());}
        if w["root_sims"]!=1024 {return Err("teacher search budget differs from 1024".into());}
        if w["world"].as_u64()!=Some(world as u64) || w["knowledge_invariance"]!=true || !w["root_value"].as_f64().is_some_and(|x|x.is_finite() && (-1.0..=1.0).contains(&x)) {return Err("teacher world provenance/knowledge check invalid".into());}
        let permutation=row_set(&w["world_legal_index"],n,"world_legal_index",true)?;
        if permutation!=(0..n).collect::<Vec<_>>() {return Err("teacher world legal mapping is not a full permutation".into());}
        let visits=w["visits"].as_array().ok_or("full teacher visits absent")?;
        if visits.len()!=n {return Err("teacher visits width differs from full legal rows".into());}
        let vv:Vec<u64>=visits.iter().map(|x|x.as_u64().ok_or("invalid teacher visit count")).collect::<Result<_,_>>()?;
        let z=vv.iter().try_fold(0u64,|a,&b|a.checked_add(b)).ok_or("teacher visit overflow")?;
        if z!=1023 || w["root_visits"].as_u64()!=Some(z) {return Err("teacher1024 requires exactly1023 root-edge visits matching recorded total".into());}
        let policy=valid_probs(&w["policy"],n,"world policy")?;
        for i in 0..n {let pi=vv[i]as f64/z as f64;if (pi-policy[i]).abs()>1e-6 {return Err("world policy differs from visits".into());}average[i]+=pi/4.0;}
    }
    if q.iter().zip(&average).any(|(a,b)|(a-b).abs()>1e-6) {return Err("teacher target differs from mean normalized full-world visit policies".into());}
    if !v["target"].is_null() && valid_probs(&v["target"],n,"target")?.iter().zip(&q).any(|(a,b)|(a-b).abs()>1e-6) {return Err("optional target must be PURE teacher, not a preblended target".into());}
    Ok(q)
}
fn parse_label(r: &ObsRecord, v: &Value) -> Result<Label, String> {
    if v["format"] != LABEL_FORMAT { return Err("semantic label format differs".into()); }
    if v["game"].as_u64() != Some(r.game) || v["ply"].as_u64() != Some(u64::from(r.ply)) || v["mover"].as_u64()!=Some(u64::from(r.mover)) {
        return Err("label game/ply does not match record".into());
    }
    let encoded_sha = sha256_hex(&record::encode(r));
    if v["record_payload_sha256"].as_str() != Some(encoded_sha.as_str()) { return Err("label payload hash does not match canonical record".into()); }
    let n = r.moves.len();
    if n != usize::from(r.legal) || r.played == NO_MOVE || usize::from(r.played) >= n {
        return Err("semantic fitting requires complete legal rows and actual played row".into());
    }
    let li = v["legal_index"].as_array().ok_or("missing legal_index permutation")?.iter()
        .map(|x| x.as_u64().and_then(|x| usize::try_from(x).ok()).ok_or("invalid legal_index"))
        .collect::<Result<Vec<_>,_>>()?;
    if li.len() != n || li.iter().copied().collect::<BTreeSet<_>>() != (0..n).collect() { return Err("legal_index is not a full permutation".into()); }
    let actual = v["actual_played_legal_index"].as_u64().and_then(|x| usize::try_from(x).ok()).ok_or("actual played legal index missing")?;
    if li[usize::from(r.played)] != actual { return Err("label changes actual trajectory action".into()); }
    let original = if v["student_original_legal_index"].is_null() { None }
        else { Some(v["student_original_legal_index"].as_u64().and_then(|x| usize::try_from(x).ok()).filter(|&x| x < n).ok_or("invalid preguard index")?) };
    let kind = match v["kind"].as_str() { Some("proof") => Kind::Proof, Some("full_teacher") => Kind::Teacher, _ => return Err("unknown full-policy label kind".into()) };
    let teacher=if kind==Kind::Teacher {Some(full_teacher_policy(v,n)?)} else {None};
    let accepted=if kind==Kind::Proof {row_set(&v["acceptable_rows"],n,"acceptable_rows",true)?} else {maxset(teacher.as_ref().unwrap())};
    let compared=None;
    if kind == Kind::Proof {
        let wins = row_set(&v["winning_legal_indices"], n, "winning_legal_indices", true)?;
        let mapped: BTreeSet<_> = accepted.iter().map(|&i| li[i]).collect();
        if mapped != wins.into_iter().collect() { return Err("proof acceptable set differs from all certified winning legal indices".into()); }
        if original.is_none() { return Err("proof label must retain unguarded student index".into()); }
    }
    Ok(Label { kind, accepted, teacher, compared, legal_index: li, actual_played_legal: actual, student_original_legal: original, evidence: json!({"former_kind":v["former_kind"],"teacher_worlds":v["teacher_worlds"],"certificate":v["verification"]}) })
}
#[derive(Clone)]
struct Target {
    index: usize,
    game: u64,
    ply: u32,
    kind: Kind,
    baseline: Vec<f64>,
    target: Vec<f64>,
    accepted: Vec<usize>,
    baseline_agreement: f64,
    baseline_mass: f64,
    raw_search_agrees: bool,
    alias_crosses_accepted: bool,
    compared: Option<[usize;2]>,
    student_original_legal: Option<usize>,
    actual_played_legal: usize,
}
fn target(r: &ObsRecord, p: Vec<f64>, l: &Label, index: usize) -> Target {
    let groups = classes(r);
    let q = match l.kind {
        Kind::Teacher => l.teacher.as_ref().expect("validated full teacher").iter().zip(&p).map(|(&q,&p)|0.95*q+0.05*p).collect(),
        Kind::Proof => {
            // Keep relative baseline preferences among ALL certified wins. An
            // alternative certified winner is never a negative label merely
            // because the teacher happened to choose another winner.
            let z = mass(&p, &l.accepted);
            let mut q = vec![0.0; p.len()];
            for &i in &l.accepted { q[i] = if z > 0.0 { p[i] / z } else { 1.0 / l.accepted.len() as f64 }; }
            q
        }
    };
    // Keep target support and outside-pair mass exact. If encoded rows tie,
    // ordinary CE already sums their gradients; no explicit target projection
    // is needed and none may invent certified winners among colliding aliases.
    let alias_crosses_accepted = !l.accepted.is_empty() && groups.iter().any(|g| g.iter().any(|i| l.accepted.contains(i)) && g.iter().any(|i| !l.accepted.contains(i)));
    let accepted = l.accepted.clone();
    let baseline_agreement = tie_agreement(&p, &accepted);
    let baseline_mass = mass(&p, &accepted);
    let raw_search_agrees = maxset(&p).iter().any(|&i| l.legal_index[i] == l.actual_played_legal);
    Target { index, game: r.game, ply: r.ply, kind: l.kind, baseline: p, target: q, accepted,
        baseline_agreement, baseline_mass, raw_search_agrees, alias_crosses_accepted,
        compared: l.compared, student_original_legal: l.student_original_legal, actual_played_legal: l.actual_played_legal }
}
fn example(r: ObsRecord, q: &[f64]) -> Example {
    Example { obs: r.obs, moves: r.moves, visits: q.iter().map(|&x| x as f32).collect(), z: r.z, q: r.root_value }
}
fn assess(n: &CardNet, tokens: &CardTokens, data: &Records, pool: &[&Target]) -> Value {
    if pool.is_empty() { return json!({"records":0,"empty":true,"fit_target_ce":Value::Null,"kl_from_initial_v6":Value::Null,"row_max_agreement":Value::Null}); }
    let eval = need(n.evaluator(tokens));
    let (mut loss,mut ent,mut kl,mut agreement,mut agreement0,mut accepted_mass,mut mass0) = (0.,0.,0.,0.,0.,0.,0.);
    let mut by_deal: BTreeMap<u64,(f64,f64,usize)> = BTreeMap::new();
    let (mut pair_count,mut pair_cond,mut pair_cond0,mut pair_logodds,mut pair_logodds0,mut pair_order,mut pair_order0)=(0usize,0.,0.,0.,0.,0.,0.);
    for t in pool {
        let r = data.get(t.index); let (_,l) = eval.evaluate(&r.obs,&r.moves); let p = probs(&l);
        let a = tie_agreement(&p,&t.accepted);
        loss += ce(&t.target,&p); ent += entropy(&t.target);
        kl += ce(&t.baseline,&p)-entropy(&t.baseline);
        agreement += a; agreement0 += t.baseline_agreement;
        accepted_mass += mass(&p,&t.accepted); mass0 += t.baseline_mass;
        if let Some([a,b])=t.compared {
            pair_count+=1;
            pair_cond += p[a]/(p[a]+p[b]).max(1e-300);
            pair_cond0 += t.baseline[a]/(t.baseline[a]+t.baseline[b]).max(1e-300);
            pair_logodds += p[a].max(1e-300).ln()-p[b].max(1e-300).ln();
            pair_logodds0 += t.baseline[a].max(1e-300).ln()-t.baseline[b].max(1e-300).ln();
            pair_order += if p[a]>p[b] {1.0} else if p[a]==p[b] {0.5} else {0.0};
            pair_order0 += if t.baseline[a]>t.baseline[b] {1.0} else if t.baseline[a]==t.baseline[b] {0.5} else {0.0};
        }
        let e = by_deal.entry(t.game/2).or_default(); e.0 += a; e.1 += t.baseline_agreement; e.2 += 1;
    }
    let count = pool.len() as f64;
    json!({"records":pool.len(),"deal_clusters":by_deal.len(),"fit_target_ce":loss/count,"fit_target_entropy":ent/count,"fit_target_kl":(loss-ent)/count,
        "kl_from_initial_v6":kl/count,"row_max_agreement":agreement/count,"initial_v6_row_agreement":agreement0/count,
        "row_agreement_gain":(agreement-agreement0)/count,"accepted_probability_mass":accepted_mass/count,"initial_accepted_probability_mass":mass0/count,
        "accepted_probability_mass_gain":(accepted_mass-mass0)/count,
        "pairwise_records":pair_count,
        "pairwise_preferred_conditional_probability":if pair_count>0 {json!(pair_cond/pair_count as f64)}else{Value::Null},
        "pairwise_initial_conditional_probability":if pair_count>0 {json!(pair_cond0/pair_count as f64)}else{Value::Null},
        "pairwise_conditional_probability_gain":if pair_count>0 {json!((pair_cond-pair_cond0)/pair_count as f64)}else{Value::Null},
        "pairwise_logodds":if pair_count>0 {json!(pair_logodds/pair_count as f64)}else{Value::Null},
        "pairwise_initial_logodds":if pair_count>0 {json!(pair_logodds0/pair_count as f64)}else{Value::Null},
        "pairwise_order_agreement":if pair_count>0 {json!(pair_order/pair_count as f64)}else{Value::Null},
        "pairwise_initial_order_agreement":if pair_count>0 {json!(pair_order0/pair_count as f64)}else{Value::Null},
        "accepted_set_scope":"proof=all certified wins; full_teacher=max-probability rows of full soft teacher target, diagnostic only",
        "selection_role":"diagnostic only; neither loss, probability gain nor raw top1 establishes deployed playing strength",
        "per_deal":by_deal.iter().map(|(id,(a,b,n))|json!({"pair":id,"records":n,"agreement":a/(*n as f64),"initial_v6_agreement":b/(*n as f64)})).collect::<Vec<_>>()})
}
fn assess_kinds(n: &CardNet,tokens: &CardTokens,data: &Records,pool: &[Target]) -> Value {
    let kinds = [Kind::Proof,Kind::Teacher]; let mut out = serde_json::Map::new();
    for kind in kinds { let rows: Vec<_> = pool.iter().filter(|t| t.kind == kind).collect(); out.insert(kind.name().into(),assess(n,tokens,data,&rows)); }
    Value::Object(out)
}
fn finite_metrics(v:&Value)->bool {
    match v {Value::Number(x)=>x.as_f64().is_some_and(|x|x.is_finite()),Value::Array(xs)=>xs.iter().all(finite_metrics),Value::Object(xs)=>{let assessed=xs.contains_key("fit_target_ce") && xs.get("records").and_then(|n|n.as_u64()).unwrap_or(0)>0;(!assessed || ["fit_target_ce","kl_from_initial_v6","row_max_agreement"].iter().all(|k|xs.get(*k).and_then(|x|x.as_f64()).is_some_and(|x|x.is_finite()))) && xs.values().all(finite_metrics)},_=>true}
}
fn file_identity(path: &Path) -> Value {
    let path = need(path.canonicalize()); let h = read_json(&path);
    let bin = h["bin"].as_str().unwrap_or_else(||fail("model sidecar missing"));
    if Path::new(bin).file_name().and_then(|s|s.to_str()) != Some(bin) { fail("unsafe model sidecar filename"); }
    json!({"path":path,"header_sha256":need(sha256_file(&path)),"bin_sha256":need(sha256_file(path.with_file_name(bin)))})
}
fn archive_snapshot(net: &CardNet,out: &Path,snapshot: &Value,recipe: &Value) -> Value {
    let step = snapshot["step"].as_u64().unwrap();
    let dir = out.join("snapshots").join(format!("step-{step:04}"));
    if dir.exists() { fail("refuse to overwrite snapshot"); }
    need(std::fs::create_dir_all(&dir)); let path = dir.join("net.json");
    need(net.save(&path,vec![("made_by".into(),J::str("chain_full_policy_fit; snapshot only; external G8 critic/opening required")),("recipe".into(),J::from_value(recipe)),("validation_snapshot".into(),J::from_value(snapshot))]));
    let loaded = need(CardNet::load(&path));
    if net.params.iter().zip(&loaded.params).any(|(a,b)|a.to_bits()!=b.to_bits()) { fail("snapshot reload mismatch"); }
    let mut identity = file_identity(&path); identity["step"] = json!(step); identity
}
struct Source {
    provenance: Value,
    files: Vec<PathBuf>,
    games: BTreeSet<u64>,
    labels: BTreeMap<(u64,u32),Value>,
    immutable: Vec<(PathBuf,String)>,
    expected_records: usize,
}
fn source_contract(source: &Path,labels: &Path,init: &Path,net: &CardNet) -> Source {
    no_eval(source); no_eval(labels); no_eval(init);
    let source = need(source.canonicalize()); let labels = need(labels.canonicalize());
    let rp = source.join("run.json"); let sp = source.join("summary.json");
    let run = read_json(&rp); let summary = read_json(&sp);
    if run["format"] != RUN_FORMAT || summary["format"] != SUMMARY_FORMAT || run["complete"]!=true || summary["complete"]!=true || run["training_data"] != true || run["policy_updates"] != 0 || run["verify"] != true || summary["valid"] != true || run["deck_mutations"] != false || run["deck_search"] != false {
        fail("source is not a completed full-policy V6 training dataset");
    }
    if run["move_contract"] != MOVE_CONTRACT || run["cnr_format"] != record::FORMAT || net.cfg.moves_version() != 6 { fail("source/initialization move contract differs"); }
    let identity = file_identity(init);let init_header=read_json(init);
    if run["checkpoint"]["bin_sha256"]!=G8_BIN_SHA256 || init_header["migration"]["bin_sha256"]!=run["checkpoint"]["bin_sha256"] || init_header["migration"]["header_sha256"]!=run["checkpoint"]["header_sha256"] {
        fail("migrated actor/source lineage is not the accepted frozen G8 checkpoint");
    }
    for k in ["header_sha256","bin_sha256"] { if run["actor_initialization"][k] != identity[k] { fail("source uses another migrated actor initialization"); } }
    let ngames = run["games"].as_u64().unwrap_or(0);
    if ngames == 0 || ["games","expected_games","completed","verified_games"].iter().any(|k|summary[*k].as_u64()!=Some(ngames)) || ["errors","unfinished","missing_games","verify_failed"].iter().any(|k|summary[*k].as_u64()!=Some(0)) {
        fail("source game verification is incomplete");
    }
    let tp = PathBuf::from(run["tasks"].as_str().unwrap_or_else(||fail("source task path missing"))); no_eval(&tp);
    if run["tasks_sha256"] != need(sha256_file(&tp)) { fail("source task hash differs"); }
    let mut games = BTreeSet::new(); let mut starts: BTreeMap<u64,BTreeSet<u64>> = BTreeMap::new(); let mut colors = BTreeSet::new();
    for line in need(std::fs::read_to_string(&tp)).lines().filter(|x|!x.trim().is_empty()) {
        let t: Value = need(serde_json::from_str(line)); let game = t["game"].as_u64().unwrap_or(u64::MAX); let pair=t["pair"].as_u64().unwrap_or(u64::MAX); let start=t["start"].as_u64().unwrap_or(2);
        if t["format"] != "lorcana-rust-selfplay-tasks/1" || t["deal"]["role"] != "training" || start>1 || game!=pair.saturating_mul(2).saturating_add(start) || !games.insert(game) { fail("invalid/duplicate source training task"); }
        starts.entry(pair).or_default().insert(start);
        for c in t["deal"]["ink_pairs"].as_array().unwrap_or_else(||fail("source ink-pair metadata absent")) {
            let c=c.as_str().unwrap_or_else(||fail("invalid source ink pair"));
            if ["Amber/Sapphire","Amethyst/Emerald","Ruby/Steel"].contains(&c) { fail("held-out final ink pair present in training"); }
            colors.insert(c.to_owned());
        }
    }
    if games.len()!=ngames as usize || starts.values().any(|s|*s!=BTreeSet::from([0,1])) || colors.len()!=12 { fail("source lacks all12 paired training colors"); }
    let mut immutable = vec![(rp.clone(),need(sha256_file(&rp))),(sp.clone(),need(sha256_file(&sp))),(tp.clone(),need(sha256_file(&tp))),(labels.clone(),need(sha256_file(&labels)))];
    // Full-policy labels reuse the EXACT first repair CNR and original source;
    // carrier visits are not targets and no rewritten/fabricated record is accepted.
    let sd=&run["source_data"];let original_dir=PathBuf::from(sd["directory"].as_str().unwrap_or_else(||fail("source_data directory missing")));
    let original_run_path=original_dir.join("run.json");let original_summary_path=original_dir.join("summary.json");
    for (p,k) in [(&original_run_path,"run_sha256"),(&original_summary_path,"summary_sha256")] {
        let h=need(sha256_file(p));if sd[k]!=h {fail("original V6 data metadata changed");}immutable.push((p.clone(),h));
    }
    let original_run=read_json(&original_run_path);let original_summary=read_json(&original_summary_path);
    if original_run["source_original"]!=run["source_original"] || original_summary["record_files"]!=summary["record_files"] || original_run["actor_initialization"]!=run["actor_initialization"] || original_run["checkpoint"]!=run["checkpoint"] {fail("full-policy source changed original trajectories, records, checkpoint or initialization");}
    let ol=&original_summary["labels_file"];let olp=PathBuf::from(ol["path"].as_str().unwrap_or_else(||fail("original label path missing")));let olsha=need(sha256_file(&olp));
    if ol["sha256"]!=olsha || sd["labels_sha256"]!=olsha {fail("original semantic label hash differs");}immutable.push((olp,olsha));
    let shards=run["shard_inputs"].as_array().unwrap_or_else(||fail("teacher shard inputs missing"));
    if shards.len()!=16 {fail("full teacher data requires every one of16 shards");}
    let mut shard_dirs=BTreeSet::new();
    for sh in shards {
        let d=PathBuf::from(sh["directory"].as_str().unwrap_or_else(||fail("shard directory missing")));
        if !shard_dirs.insert(need(d.canonicalize())) {fail("duplicate teacher shard directory");}
        for (p,h) in [(d.join("PLAN.json"),sh["plan_sha256"].as_str()),(d.join("summary.json"),sh["summary_sha256"].as_str()),(PathBuf::from(sh["labels_file"]["path"].as_str().unwrap_or_else(||fail("shard labels missing"))),sh["labels_file"]["sha256"].as_str())] {
            let hash=need(sha256_file(&p));if Some(hash.as_str())!=h {fail("teacher shard evidence changed");}immutable.push((p,hash));
        }
    }
    let tr=&run["teacher_recipe"];
    if tr["version"]!="full-known-world-puct/1" || tr["noise"]!=false || tr["target_is_mixture"]!=false || tr["world_filter"]!="none" || tr["worlds"]!=4 || tr["sims_per_world"]!=1024 || tr["world_seed"]!=98_310_000_000u64 {fail("full teacher recipe differs from fixed four-world G8-1024 plan");}
    let mut files=Vec::new(); let mut seen=BTreeSet::new(); let mut total=0usize;
    for f in summary["record_files"].as_array().unwrap_or_else(||fail("source CNR manifest absent")) {
        let p=need(PathBuf::from(f["path"].as_str().unwrap_or_else(||fail("record path missing"))).canonicalize()); no_eval(&p);
        let hash=need(sha256_file(&p)); let count=f["records"].as_u64().unwrap_or_else(||fail("record count missing")) as usize;
        if !seen.insert(p.clone()) || f["sha256"]!=hash { fail("source CNR changed/duplicated"); }
        total+=count; immutable.push((p.clone(),hash)); files.push(p);
    }
    if total!=30393 || files.is_empty() || summary["decisions"].as_u64()!=Some(total as u64) { fail("source CNR record total differs"); }
    let label_info=&summary["labels_file"];
    if PathBuf::from(label_info["path"].as_str().unwrap_or_else(||fail("label manifest absent"))).canonicalize().ok().as_ref()!=Some(&labels) || label_info["sha256"]!=need(sha256_file(&labels)) || label_info["records"].as_u64()!=Some(total as u64) { fail("semantic label file identity/count differs"); }
    let mut label_map=BTreeMap::new();
    for line in need(std::fs::read_to_string(&labels)).lines().filter(|x|!x.trim().is_empty()) {
        let v:Value=need(serde_json::from_str(line)); let game=v["game"].as_u64().unwrap_or(u64::MAX); let ply=v["ply"].as_u64().and_then(|p|u32::try_from(p).ok()).unwrap_or(u32::MAX);
        if !games.contains(&game) || label_map.insert((game,ply),v).is_some() { fail("unknown/duplicate semantic label position"); }
    }
    if label_map.len()!=total { fail("semantic labels do not cover exactly every record"); }
    let provenance=json!({"directory":source,"run_sha256":need(sha256_file(&rp)),"summary_sha256":need(sha256_file(&sp)),"tasks":tp,"tasks_sha256":run["tasks_sha256"],"record_files":summary["record_files"],"labels_file":label_info,"checkpoint":run["checkpoint"],"actor_initialization":run["actor_initialization"],"source_original":run["source_original"],"source_data":run["source_data"],"shard_inputs":run["shard_inputs"],"teacher_recipe":run["teacher_recipe"]});
    Source {provenance,files,games,labels:label_map,immutable,expected_records:total}
}
fn verify_unchanged(source:&Source,init:&Path,identity:&Value) {
    let current=file_identity(init);
    if current["header_sha256"]!=identity["header_sha256"] || current["bin_sha256"]!=identity["bin_sha256"] {fail("migrated initialization changed");}
    for (p,hash) in &source.immutable {if need(sha256_file(p))!=*hash {fail("frozen data/labels changed during fit");}}
}
fn cohort_counts(train:&[Target],dev:&[Target])->Value {
    let mut out=serde_json::Map::new();
    for (name,pool) in [("training",train),("validation",dev)] {
        for kind in [Kind::Proof,Kind::Teacher] {out.insert(format!("{name}/{}",kind.name()),json!(pool.iter().filter(|t|t.kind==kind).count()));}
    }
    Value::Object(out)
}
fn no_training_reason(train:&[Target],dev:&[Target])->Option<&'static str> {
    if train.is_empty() {Some("no training records")}
    else if dev.is_empty() {Some("no development records")}
    else {None}
}
fn main() {
    let started=Instant::now();
    let(mut init,mut source,mut labels,mut out)=(PathBuf::new(),PathBuf::new(),PathBuf::new(),PathBuf::new());
    let mut threads=2usize; let mut seed=98_320_000_000u64; let mut max_steps=DEFAULT_STEPS; let mut max_seconds=DEFAULT_SECONDS; let mut args=std::env::args().skip(1);
    while let Some(a)=args.next() {let v=args.next().unwrap_or_else(||fail("missing option value"));match a.as_str(){"--init"=>init=v.into(),"--source"=>source=v.into(),"--labels"=>labels=v.into(),"--out"=>out=v.into(),"--threads"=>threads=need(v.parse()),"--seed"=>seed=need(v.parse()),"--max-steps"=>max_steps=need(v.parse()),"--max-seconds"=>max_seconds=need(v.parse()),_=>fail("expected --init MIGRATED_V6.json --source COMPLETED_REPAIR_DATA --labels labels.jsonl --out NEWDIR [--threads2 --seedS --max-steps1024 --max-seconds1600]")}}
    if [&init,&source,&labels,&out].iter().any(|p|p.as_os_str().is_empty()) || threads!=2 || !CHECKPOINTS.contains(&max_steps) || max_steps>MAX_STEPS || max_seconds==0 || max_seconds>1600 {fail("missing path/invalid threads, step schedule or wall budget");}
    if out.exists() {fail("refuse to overwrite output");}
    let tokens=CardTokens::builtin(); let mut net=need(CardNet::load(&init)); if net.cfg.effect_vocab==0 {fail("legacy effect inputs are forbidden for new repair fits; migrate and replay-reencode first");} need(net.check_tokens(&tokens)); let original=net.clone(); let identity=file_identity(&init);
    let src=source_contract(&source,&labels,&init,&net); let data=need(Records::load(&src.files,Some(&Fit{cfg:&net.cfg,tokens:&tokens}),threads));
    if data.len()!=src.expected_records {fail("native record loader total differs from manifest");}
    let eval=need(original.evaluator(&tokens)); let mut train=Vec::new(); let mut dev=Vec::new(); let mut keys=BTreeSet::new(); let mut manifest=Vec::new();
    for i in 0..data.len() {
        let r=data.get(i);
        if r.origin!=Origin::SelfPlay || !data.usable[i] || !src.games.contains(&r.game) || !keys.insert((r.game,r.ply)) {fail("assisted/unusable/unknown/duplicate source record");}
        let l=need(parse_label(&r,src.labels.get(&(r.game,r.ply)).unwrap_or_else(||fail("record label missing"))));
        let(_,logits)=eval.evaluate(&r.obs,&r.moves); let t=target(&r,probs(&logits),&l,i); let validation=split(r.game);
        manifest.push(json!({"index":i,"game":r.game,"ply":r.ply,"validation":validation,"kind":t.kind.name(),"accepted_rows":t.accepted,"alias_crosses_accepted_set":t.alias_crosses_accepted,"student_original_legal_index":t.student_original_legal,"actual_played_legal_index":t.actual_played_legal,"raw_initialization_matches_guarded_student":t.raw_search_agrees,"record_payload_sha256":sha256_hex(&record::encode(&r)),"verification":l.evidence}));
        if validation {dev.push(t);} else {train.push(t);}
    }
    let counts=cohort_counts(&train,&dev);
    need(std::fs::create_dir_all(&out)); need(std::fs::write(out.join("CANDIDATE_ONLY"),"Snapshots only. No promotion or long run. External G8 critic and mulligan model are required; select with composed-search development evidence and fresh game gates.\n"));
    let recipe=json!({"format":"lorcana-full-policy-actor-fit-plan/1","implementation_version":1,"source":src.provenance,"initialization":identity,"baseline_reference":"migrated V6 initialization; intentionally not asserted identical to historical V4 G8 policy","move_contract":MOVE_CONTRACT,"split_rule":SPLIT_RULE,"seed":seed,"threads":threads,"steps_maximum":max_steps,"wall_budget_seconds":max_seconds,"wall_budget_behavior":"cooperative: stop only at archived scheduled boundaries; wrapper owns hard deadline; estimate each next interval before starting it","batch":BATCH,"learning_rate":LEARNING_RATE,"checkpoints":CHECKPOINTS.iter().copied().filter(|&s|s<=max_steps).collect::<Vec<_>>(),
        "sampling":"uniform ALL training-state records with replacement; no correction/proof oversampling",
        "targets":{"proof":"initial V6 probabilities conditioned on ALL certified winning rows","full_teacher":".95 mean of four normalized full G8-1024 visit policies + .05 initial V6, mixed exactly once; guarded student agreement does not filter labels","representation_aliases":"targets are not projected; ordinary CE sums tied-logit gradients without asserting semantic equivalence"},
        "preservation_rule":{"cohort":"none: every nonproof state has full soft teacher guidance","baseline_kl_diagnostic_only":true,"raw_top1_retention_stops_training":false,"stop_at_first_kl_breach":false,"admissibility":"every finite reached scheduled snapshot"},
        "selection":"NONE IN FITTER: archive every reached snapshot, list admissible snapshots for separately pinned composed64 development comparison; do not select or claim strength from CE/raw agreement",
        "scope":"all actor/shared parameters except frozen wv,bv; fresh Adam; no value loss/decay/residual changes; external frozen historical G8 critic and opening required","cohort_counts":counts,"deck_mutations":false,"deck_search":false,"promotion":false,"automatic_long_run":false});
    write_json(&out.join("PLAN.json"),&recipe); write_json(&out.join("cohort-manifest.json"),&json!(manifest));
    let start=json!({"training":assess_kinds(&net,&tokens,&data,&train),"validation":assess_kinds(&net,&tokens,&data,&dev)});
    if let Some(reason)=no_training_reason(&train,&dev) {
        verify_unchanged(&src,&init,&identity);
        write_json(&out.join("result.json"),&json!({"format":"lorcana-full-policy-actor-fit/1","implementation_version":1,"complete":true,"snapshots_exported":false,"exported":false,"selected_checkpoint":Value::Null,"promotion":false,"automatic_long_run":false,"optimizer_steps":0,"training_started":false,"stop_reason":reason,"recipe":recipe,"start":start,"cohort_counts":counts,"snapshots":[],"admissible_snapshots":[]}));return;
    }
    let mut adam=Adam::new(&net); let mut rng=Pcg64::from_seed(seed); let mut draws=vec![0u64;BATCH]; let mut snapshots=Vec::new(); let mut admissible=Vec::new(); let mut stop="maximum_steps";
    let mut draw_counts:BTreeMap<String,u64>=BTreeMap::new();let mut record_draws=vec![0u64;train.len()];
    let mut training_seconds=0.0; let mut completed_steps=0usize; let mut last_assess_seconds=0.0;
    for step in 1..=max_steps {
        if step==1 && started.elapsed().as_secs_f64()>=max_seconds as f64 {stop="wall_budget_before_training";break;}
        if step>1 && CHECKPOINTS.contains(&(step-1)) {
            let next=CHECKPOINTS.iter().copied().find(|&x|x>=step).unwrap_or(max_steps).min(max_steps);
            let estimate=training_seconds/completed_steps.max(1)as f64*(next-step+1)as f64+last_assess_seconds+10.0;
            if started.elapsed().as_secs_f64()+estimate>max_seconds as f64 {stop="wall_budget_before_next_checkpoint";break;}
        }
        let batch_started=Instant::now();
        rng.integers(train.len() as u64,&mut draws);
        for &i in &draws {*draw_counts.entry(train[i as usize].kind.name().to_owned()).or_default()+=1;record_draws[i as usize]+=1;}
        let batch:Vec<_>=draws.iter().map(|&i|{let t=&train[i as usize];example(data.get(t.index),&t.target)}).collect();
        let refs:Vec<_>=batch.iter().collect(); let(s,mut g)=net.loss_and_grads_threads(&tokens,&refs,0.0,0.0,threads);
        if s.values().iter().any(|x|!x.is_finite()) || g.iter().any(|x|!x.is_finite()) {write_json(&out.join("failure.json"),&json!({"step":step,"reason":"nonfinite_loss_or_gradient","previous_archived_step":snapshots.last().and_then(|x:&Value|x["step"].as_u64())}));stop="nonfinite_loss_or_gradient";break;}
        update(&mut net,&original,&mut adam,&mut g); if net.params.iter().any(|x|!x.is_finite()) {write_json(&out.join("failure.json"),&json!({"step":step,"reason":"nonfinite_parameters"}));stop="nonfinite_parameters";break;} if !value_equal(&net,&original) {fail("frozen value arrays changed");}
        training_seconds+=batch_started.elapsed().as_secs_f64();completed_steps=step;
        if CHECKPOINTS.contains(&step) {
            let assess_started=Instant::now();
            let validation=assess_kinds(&net,&tokens,&data,&dev); let ok=net.params.iter().all(|x|x.is_finite()) && finite_metrics(&validation);
            let mut snap=json!({"step":step,"admissible":ok,"validation":validation,"raw_metrics_are_not_gameplay_evidence":true,"training_draws_by_kind":draw_counts,"training_draws_total":completed_steps*BATCH});
            let weights=archive_snapshot(&net,&out,&snap,&recipe);snap["weights"]=weights.clone();
            if ok {admissible.push(weights);} snapshots.push(snap);write_json(&out.join("snapshots.json"),&json!(snapshots));
            eprintln!("chain_full_policy_fit step{step}: finite_snapshot_admissible={ok}");
            last_assess_seconds=assess_started.elapsed().as_secs_f64();
            if !ok {stop="nonfinite_snapshot_metrics";break;}
            if started.elapsed().as_secs_f64()>=max_seconds as f64 {stop="wall_budget_reached_at_checkpoint";break;}
        }
    }
    verify_unchanged(&src,&init,&identity);
    write_json(&out.join("result.json"),&json!({"format":"lorcana-full-policy-actor-fit/1","implementation_version":1,"complete":!stop.starts_with("nonfinite"),"snapshots_exported":!snapshots.is_empty(),"exported":false,"selected_checkpoint":Value::Null,"promotion":false,"automatic_long_run":false,"external_g8_critic_and_opening_required":true,"frozen_value_head_unchanged":value_equal(&net,&original),"optimizer_steps":snapshots.last().and_then(|s|s["step"].as_u64()).unwrap_or(0),"training_started":completed_steps>0,"wall_seconds":started.elapsed().as_secs_f64(),"stop_reason":stop,"recipe":recipe,"start":start,"cohort_counts":counts,"snapshots":snapshots,"admissible_snapshots":admissible,"training_draws_by_kind":draw_counts,"training_draws_total":completed_steps*BATCH,"training_record_draws":{"records":record_draws.len(),"never_drawn":record_draws.iter().filter(|&&n|n==0).count(),"maximum":record_draws.iter().copied().max().unwrap_or(0),"mean":completed_steps as f64*BATCH as f64/train.len()as f64},"selection_pending":"separate composed64 development comparison; no gameplay strength inferred here"}));
}

#[cfg(test)]
mod tests {
    use super::*;
    use lorcana_planner::cardnet::{MoveObs,MOVE_CARDS,NO_CARD,NO_ENTITY};
    fn sample()->ObsRecord {
        let m=|x|MoveObs{kind:1,cards:[NO_CARD;MOVE_CARDS],actor:NO_ENTITY,target:NO_ENTITY,nums:vec![x]};
        ObsRecord{game:42,ply:7,mover:0,legal:2,root_value:0.0,z:1.0,played:0,origin:Origin::SelfPlay,obs:lorcana_planner::cardnet::obs::Observer::empty(),moves:vec![m(1.0),m(2.0)],visits:vec![1,1]}
    }
    fn label(r:&ObsRecord,kind:&str,accepted:Value)->Value {
        json!({"format":LABEL_FORMAT,"game":r.game,"ply":r.ply,"mover":r.mover,"record_payload_sha256":sha256_hex(&record::encode(r)),"kind":kind,"former_kind":"anchor","legal_index":[0,1],"actual_played_legal_index":usize::from(r.played),"student_original_legal_index":1,"acceptable_rows":accepted,"winning_legal_indices":accepted,
          "teacher_target":[0.75,0.25],"teacher_worlds":(0..4).map(|s|{let a=if s==3 {765u32}else{768u32};json!({"world":s,"world_seed":s,"order_seed":100+s,"root_sims":1024,"root_visits":1023,"visits":[a,1023-a],"policy":[f64::from(a)/1023.0,f64::from(1023-a)/1023.0],"root_value":0.2,"world_legal_index":[0,1],"knowledge_invariance":true})}).collect::<Vec<_>>()})
    }
    #[test]fn split_groups_both_starts() {for p in 0..10000 {assert_eq!(split(2*p),split(2*p+1));assert_eq!(split(2*p),mix64(p)%5==0);}}
    #[test]fn all_nonproof_rows_get_full_teacher_even_if_actual_student_agrees() {
        let r=sample();let l=parse_label(&r,&label(&r,"full_teacher",json!([]))).unwrap();let t=target(&r,vec![0.4,0.6],&l,0);
        assert_eq!(t.kind,Kind::Teacher);assert!((t.target[0]-0.7325).abs()<1e-12);assert!((t.target[1]-0.2675).abs()<1e-12);assert_eq!(r.played,0);
    }
    #[test]fn correct_raw_prior_can_still_sharpen_without_changing_argmax() {
        let r=sample();let l=parse_label(&r,&label(&r,"full_teacher",json!([]))).unwrap();let t=target(&r,vec![0.6,0.4],&l,0);assert_eq!(t.baseline_agreement,1.0);assert!(t.target[0]>0.6);
    }
    #[test]fn mixture_is_applied_exactly_once() {
        let r=sample();let mut v=label(&r,"full_teacher",json!([]));v["target"]=json!([0.7325,0.2675]);assert!(parse_label(&r,&v).is_err());v["target"]=json!([0.75,0.25]);assert!(parse_label(&r,&v).is_ok());
    }
    #[test]fn teacher_averages_every_world_without_agreement_filter() {
        let r=sample();let mut v=label(&r,"full_teacher",json!([]));v["teacher_worlds"][0]["visits"]=json!([1023,0]);v["teacher_worlds"][0]["policy"]=json!([1.0,0.0]);let q=3324.0/4092.0;v["teacher_target"]=json!([q,1.0-q]);assert!(parse_label(&r,&v).is_ok());
        v["teacher_target"]=json!([0.75,0.25]);assert!(parse_label(&r,&v).is_err());
    }
    #[test]fn advertised1024_search_requires1023_full_root_edge_visits() {
        let r=sample();let mut v=label(&r,"full_teacher",json!([]));v["teacher_worlds"][0]["visits"]=json!([512,0]);v["teacher_worlds"][0]["root_visits"]=json!(512);v["teacher_worlds"][0]["policy"]=json!([1.0,0.0]);assert!(parse_label(&r,&v).is_err());
    }
    #[test]fn all_certified_winners_remain_accepted() {
        let r=sample();let l=parse_label(&r,&label(&r,"proof",json!([0,1]))).unwrap();let t=target(&r,vec![0.4,0.6],&l,0);assert_eq!(t.target,vec![0.4,0.6]);assert_eq!(t.accepted,vec![0,1]);assert_eq!(tie_agreement(&[0.1,0.9],&t.accepted),1.0);
    }
    #[test]fn incomplete_certified_set_fails_closed() {
        let r=sample();let mut v=label(&r,"proof",json!([0]));v["winning_legal_indices"]=json!([0,1]);assert!(parse_label(&r,&v).is_err());
    }
    #[test]fn malformed_or_incomplete_teacher_worlds_fail_closed() {
        let r=sample();for field in ["teacher_target","teacher_worlds"] {let mut v=label(&r,"full_teacher",json!([]));v[field]=Value::Null;assert!(parse_label(&r,&v).is_err());}
        let mut v=label(&r,"full_teacher",json!([]));v["teacher_worlds"][1]["world_seed"]=json!(0);assert!(parse_label(&r,&v).is_err());
        let mut v=label(&r,"full_teacher",json!([]));v["teacher_worlds"][0]["root_sims"]=json!(64);assert!(parse_label(&r,&v).is_err());
        let mut v=label(&r,"full_teacher",json!([]));v["teacher_worlds"][0]["root_visits"]=json!(999);assert!(parse_label(&r,&v).is_err());
        let mut v=label(&r,"full_teacher",json!([]));v["teacher_target"]=json!([0.7,0.4]);assert!(parse_label(&r,&v).is_err());
    }
    #[test]fn carrier_visits_are_not_teacher_targets() {
        let mut r=sample();r.visits=vec![65535,1];let l=parse_label(&r,&label(&r,"full_teacher",json!([]))).unwrap();assert_eq!(l.teacher,Some(vec![0.75,0.25]));
    }
    #[test]fn hash_full_permutation_and_actual_trajectory_action_are_bound() {
        let r=sample();for (key,value) in [("record_payload_sha256",json!("changed")),("legal_index",json!([0,0])),("actual_played_legal_index",json!(1)),("kind",json!("anchor"))] {let mut v=label(&r,"full_teacher",json!([]));v[key]=value;assert!(parse_label(&r,&v).is_err());}
    }
    #[test]fn high_baseline_kl_and_raw_top1_changes_are_diagnostic_only() {
        assert!(finite_metrics(&json!({"full_teacher":{"records":100,"row_max_agreement":0.01,"kl_from_initial_v6":10.0}})));assert_eq!(CHECKPOINTS,[32,64,128,256,512,1024]);assert_eq!(MAX_STEPS,1024);
    }
    #[test]fn proof_support_does_not_expand_to_feature_aliases() {
        let mut r=sample();r.moves[1]=r.moves[0].clone();let l=parse_label(&r,&label(&r,"proof",json!([0]))).unwrap();let t=target(&r,vec![0.5,0.5],&l,0);assert_eq!(t.target,vec![1.0,0.0]);assert!(t.alias_crosses_accepted);
    }
    #[test]fn no_training_with_empty_split_reports_without_selection() {assert_eq!(no_training_reason(&[],&[]),Some("no training records"));}
    #[test]fn uniform_all_state_sampling_has_no_cohort_subpool() {
        let kinds=[Kind::Teacher,Kind::Teacher,Kind::Proof];let mut rng=Pcg64::from_seed(77);let mut draws=vec![0u64;128];rng.integers(kinds.len()as u64,&mut draws);assert!(draws.iter().all(|&i|i<3));assert!(kinds.iter().all(|k|draws.iter().any(|&i|kinds[i as usize]==*k)));
        let mut same=Pcg64::from_seed(77);let mut again=vec![0u64;128];same.integers(3,&mut again);assert_eq!(draws,again);
    }
    #[test]fn archive_and_frozen_value_heads_keep_existing_model_contract() {
        let tokens=CardTokens::builtin();let cfg=lorcana_planner::cardnet::model::CardNetConfig::new(lorcana_planner::cardnet::obs::N_SCALARS,tokens.vocabulary.len(),false,7);let mut n=CardNet::init_parts(cfg,&tokens).unwrap();let original=n.clone();let mut adam=Adam::new(&n);let mut g=vec![0.1;n.params.len()];update(&mut n,&original,&mut adam,&mut g);assert!(value_equal(&n,&original));assert!(n.params.iter().zip(&original.params).any(|(a,b)|a.to_bits()!=b.to_bits()));
        let dir=std::env::temp_dir().join(format!("full-policy-fit-test-{}",std::process::id()));if dir.exists(){std::fs::remove_dir_all(&dir).unwrap();}std::fs::create_dir_all(&dir).unwrap();let id=archive_snapshot(&n,&dir,&json!({"step":32,"admissible":true}),&json!({}));assert!(Path::new(id["path"].as_str().unwrap()).exists());assert!(!dir.join("net.json").exists());std::fs::remove_dir_all(dir).unwrap();
    }
}
