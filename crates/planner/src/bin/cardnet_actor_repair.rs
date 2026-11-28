//! Full shared-actor policy fitting, with only wv/bv weights frozen.
//! Actor values may change because shared features learn; runtime must use the
//! separately frozen G8 critic and opening delegate. No games are started here.
use std::ops::Range;
use std::path::{Path, PathBuf};
use std::time::Instant;

use lorcana_planner::cardnet::model::{Adam, CardNet, Layout};
use lorcana_planner::cardnet::record::ObsRecord;
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_pilot;
use lorcana_planner::cardnet_train::{self, Fit, Records};
use lorcana_planner::net::{sha256_file, sha256_hex};
use lorcana_planner::pycompat::{J, Pcg64};
use lorcana_planner::record;
use serde_json::{json, Value};

fn fail(s: &str) -> ! { eprintln!("cardnet_actor_repair: {s}"); std::process::exit(2) }

struct Opts {
    init: PathBuf, data: Vec<PathBuf>, out: PathBuf, stats: Option<PathBuf>,
    passes: f64, lr: f64, threads: usize, seed: u64, batch: usize, held_out_every: u64,
}

fn opts() -> Opts {
    let mut o = Opts { init:PathBuf::new(),data:Vec::new(),out:PathBuf::new(),stats:None,
        passes:8.0,lr:1e-4,threads:1,seed:20261127,batch:512,held_out_every:20 };
    let mut args=std::env::args().skip(1).peekable();
    while let Some(a)=args.next() {
        let mut val=||args.next().unwrap_or_else(||fail(&format!("{a} needs a value")));
        macro_rules! num {($field:ident)=>{o.$field=val().parse().unwrap_or_else(|_|fail(&format!("invalid {a}")))};}
        match a.as_str() {
            "--init"=>o.init=PathBuf::from(val()),"--out"=>o.out=PathBuf::from(val()),
            "--stats"=>o.stats=Some(PathBuf::from(val())),
            "--data"=>{o.data.push(PathBuf::from(val()));while args.peek().is_some_and(|s|!s.starts_with("--")){o.data.push(PathBuf::from(args.next().unwrap()));}},
            "--passes"=>num!(passes),"--lr"=>num!(lr),"--threads"=>num!(threads),"--seed"=>num!(seed),
            "--batch"=>num!(batch),"--held-out-every"=>num!(held_out_every),
            "--help"=>{println!("cardnet_actor_repair --init G8.json --data CNR [MORE...] --out NET.json [--passes 8 --lr 1e-4 --threads 1 --seed 20261127 --batch 512 --held-out-every 20 --stats FILE]");std::process::exit(0)},
            _=>fail(&format!("unknown argument {a}")),
        }
    }
    if o.init.as_os_str().is_empty() || o.out.as_os_str().is_empty() || o.data.is_empty() {fail("--init, --data and --out required");}
    if !o.passes.is_finite() || o.passes<=0.0 || !o.lr.is_finite() || o.lr<=0.0 || o.batch==0 || o.threads==0 || o.held_out_every==0 {fail("positive finite passes/lr and positive batch/threads/held-out-every required");}
    if o.out.exists() || o.out.with_extension("bin").exists() || o.stats.as_ref().is_some_and(|p|p.exists()) {fail("refusing to overwrite an existing output");}
    for p in &o.data {
        for parent in p.ancestors() {if parent.join("EVAL_ONLY").exists(){fail(&format!("{} is evaluator-only",p.display()));}}
    }
    o
}

fn value_ranges(net: &CardNet) -> Vec<Range<usize>> {
    ["wv", "bv"].iter().map(|name| net.layout.range(Layout::index(name).unwrap())).collect()
}

fn policy_range(net: &CardNet) -> Range<usize> {
    net.layout.range(Layout::index("um").unwrap()).start..net.layout.range(Layout::index("wp").unwrap()).end
}

fn config_equal(a: &CardNet, b: &CardNet) -> bool {
    a.cfg == b.cfg && a.reader == b.reader && a.graph_sha256 == b.graph_sha256
}

fn value_head_equal(a: &CardNet, b: &CardNet) -> bool {
    config_equal(a,b) && value_ranges(a).iter().all(|r| a.params[r.clone()].iter().zip(&b.params[r.clone()]).all(|(a,b)| a.to_bits()==b.to_bits()))
}

fn value_hash(net: &CardNet) -> String {
    sha256_hex(&value_ranges(net).iter().flat_map(|r| net.params[r.clone()].iter().flat_map(|v| v.to_le_bytes())).collect::<Vec<_>>())
}

fn update_actor(net: &mut CardNet, original: &CardNet, adam: &mut Adam, grad: &mut [f32], lr: f64) {
    for range in value_ranges(net) { grad[range].fill(0.0); }
    adam.update_with(net, grad, lr, 0.0, 0.0);
    for range in value_ranges(net) { net.params[range.clone()].copy_from_slice(&original.params[range]); }
}

fn inference_bits(net: &CardNet, tokens: &CardTokens, samples: &[ObsRecord]) -> (Vec<u32>, Vec<Vec<u32>>) {
    let evaluator = net.evaluator(tokens).unwrap_or_else(|e| fail(&e));
    let mut values=Vec::new(); let mut logits=Vec::new();
    for r in samples {
        let (value, policy)=evaluator.evaluate(&r.obs,&r.moves);
        values.push(value.to_bits()); logits.push(policy.iter().map(|x|x.to_bits()).collect());
    }
    (values,logits)
}

fn expected_accuracy(logits: &[f32], visits: &[u16]) -> f64 {
    let max_visit=*visits.iter().max().unwrap();
    let max_logit=logits.iter().copied().fold(logits[0],f32::max);
    let mut probabilities:Vec<f32>=logits.iter().map(|&l|(l-max_logit).exp()).collect();
    let total:f32=probabilities.iter().sum(); for p in &mut probabilities {*p/=total;}
    let best=probabilities.iter().copied().fold(probabilities[0],f32::max);
    let ties=probabilities.iter().filter(|&&p|p==best).count();
    let accepted=probabilities.iter().zip(visits).filter(|(p,v)|**p==best && **v==max_visit).count();
    accepted as f64/ties as f64
}

fn evaluate_actor(net:&CardNet,tokens:&CardTokens,data:&Records,ids:&[usize],threads:usize)->Value {
    let mut value=cardnet_train::stats_json(cardnet_train::evaluate(net,tokens,data,ids,threads),ids.len());
    let mut accuracy=0f64;
    for chunk in ids.chunks(64) {
        let recs:Vec<_>=chunk.iter().map(|&i|data.get_trained(i)).collect();
        let batch:Vec<_>=recs.iter().map(|r|(&r.obs,r.moves.as_slice())).collect();
        let (_,logits)=net.forward_batch(tokens,&batch);
        for (record,logit) in recs.iter().zip(logits) {accuracy+=expected_accuracy(&logit,&record.visits);}
    }
    value["expected_accuracy"]=json!(accuracy/ids.len() as f64);
    value["rank_examples"]=json!(ids.len());
    value["expected_accuracy_rule"]=json!("uniform predicted-probability ties; any exact max-visit teacher action accepted");
    value
}

fn sample_ids(train:&[usize],held:&[usize])->Vec<usize> {
    let mut out=Vec::new(); for ids in [train,held] {for j in 0..ids.len().min(32) {out.push(ids[j*ids.len()/ids.len().min(32)]);}}
    out
}

fn ensure_parent(p:&Path) {if let Some(parent)=p.parent().filter(|p|!p.as_os_str().is_empty()) {std::fs::create_dir_all(parent).unwrap_or_else(|e|fail(&e.to_string()));}}

fn main() {
    let o=opts(); let started=Instant::now(); let tokens=CardTokens::builtin();
    let mut net=CardNet::load(&o.init).unwrap_or_else(|e|fail(&e)); if net.cfg.effect_vocab==0 {fail("legacy effect inputs are forbidden for new repair fits; migrate and replay-reencode first");} net.check_tokens(&tokens).unwrap_or_else(|e|fail(&e));
    let init_header=lorcana_planner::cardnet::model::read_header(&o.init).unwrap_or_else(|e|fail(&e));
    let init_hash=sha256_file(&o.init).unwrap();
    let sidecar=init_header["bin"].as_str().unwrap_or_else(||fail("init lacks a sidecar"));
    if Path::new(sidecar).file_name().and_then(|x|x.to_str())!=Some(sidecar) {fail("invalid initialization sidecar");}
    let init_binary=o.init.with_file_name(sidecar); let init_binary_hash=sha256_file(&init_binary).unwrap();
    let original=net.clone(); let frozen_before=value_hash(&net);
    let fit=Fit{cfg:&net.cfg,tokens:&tokens};
    let data=Records::load(&o.data,Some(&fit),o.threads).unwrap_or_else(|e|fail(&e));
    if data.origin.iter().any(|x|x.is_practice()) {fail("actor fitting accepts completed self-play records only");}
    let (train,held)=data.split(o.held_out_every);
    if train.is_empty() || held.is_empty() {fail("both train and held-out deal splits are required");}
    let samples:Vec<ObsRecord>=sample_ids(&train,&held).iter().map(|&i|data.get(i)).collect();
    let before=evaluate_actor(&net,&tokens,&data,&held,o.threads);
    let per_pass=train.len() as f64/o.batch as f64; let total=((o.passes*per_pass).round() as usize).max(1);
    let count_passes=o.passes.ceil() as usize; let mut step=0usize; let mut history=Vec::new();
    let mut adam=Adam::new(&net); let mut rng=Pcg64::from_seed(o.seed); let mut draws=vec![0u64;o.batch];
    for pass in 1..=count_passes {
        let last=if pass==count_passes {total} else {((pass as f64*per_pass).round() as usize).clamp(step,total)};
        let first=step; let mut sums=[0f64;5];
        while step<last {
            rng.integers(train.len() as u64,&mut draws);
            let recs:Vec<ObsRecord>=draws.iter().map(|&i|data.get(train[i as usize])).collect(); let batch:Vec<_>=recs.iter().collect();
            let (stats,mut grad)=net.loss_and_grads_threads(&tokens,&batch,0.0,0.0,o.threads);
            if stats.values().iter().any(|v|!v.is_finite()) || grad.iter().any(|v|!v.is_finite()) {fail("non-finite loss or gradient");}
            update_actor(&mut net,&original,&mut adam,&mut grad,o.lr);
            for (sum,v) in sums.iter_mut().zip(stats.values()) {*sum+=v;} step+=1;
        }
        if !value_head_equal(&net,&original) {fail("value-head weights or configuration changed");}
        let held_stats=evaluate_actor(&net,&tokens,&data,&held,o.threads); let n=step-first;
        let train_stats=if n==0 {Value::Null} else {cardnet_train::stats_json(Some(lorcana_planner::az_train::Stats::from_values(sums.map(|v|v/n as f64))),n*o.batch)};
        eprintln!("actor pass {pass}/{count_passes}: CE {} expected accuracy {}",held_stats["policy_loss"],held_stats["expected_accuracy"]);
        history.push(json!({"pass":pass,"steps":step,"train":train_stats,"held_out":held_stats,"value_head_weights_bitwise_equal":true}));
    }
    let policy=policy_range(&net); let frozen=value_ranges(&net);
    let actor_changed=net.params.iter().zip(&original.params).enumerate().filter(|(i,(a,b))|!frozen.iter().any(|r|r.contains(i)) && a.to_bits()!=b.to_bits()).count();
    let shared_changed=net.params.iter().zip(&original.params).enumerate().filter(|(i,(a,b))|!policy.contains(i) && !frozen.iter().any(|r|r.contains(i)) && a.to_bits()!=b.to_bits()).count();
    if actor_changed==0 || shared_changed==0 {fail("the actor's shared representations did not change");}
    let after=evaluate_actor(&net,&tokens,&data,&held,o.threads);
    let training=json!({"format":"lorcana-full-shared-actor-policy-repair/1","objective":"ordinary cross entropy; value_weight0",
        "trainable_scope":"all policy/shared parameters except wv and bv","value_arrays":["wv","bv"],
        "value_head_weights_bitwise_equal":true,"value_head_sha256_before":frozen_before,"value_head_sha256_after":value_hash(&net),
        "config_unchanged":config_equal(&net,&original),"actor_parameters_changed":actor_changed,"shared_parameters_changed":shared_changed,
        "actor_value_invariance":false,"external_frozen_critic_required":true,
        "value_interpretation":"Actor values may change as shared features learn; they must not be used by the runtime. Use the separately frozen original G8 critic and opening delegate.",
        "passes":o.passes,"lr":o.lr,"batch":o.batch,"threads":o.threads,"seed":o.seed,"steps":step,"held_out_every":o.held_out_every,
        "weight_decay":0,"residual_decay":0,"residual_drop":0,"value_weight":0,"q_weight":0,
        "records":data.len(),"train":train.len(),"held_out":held.len(),"held_out_start":before,"held_out_end":after,
        "per_pass":history,"seconds":started.elapsed().as_secs_f64()});
    let (value_bits,policy_bits)=inference_bits(&net,&tokens,&samples);
    ensure_parent(&o.out);
    net.save(&o.out,vec![("made_by".into(),J::str("cardnet_actor_repair; external frozen critic required")),
        ("generation".into(),J::from_value(&init_header["generation"])),
        ("init".into(),J::from_value(&json!({"file":o.init,"sha256":init_hash,"bin_sha256":init_binary_hash}))),
        ("trained_on".into(),J::from_value(&json!(o.data))),("tokens_sha256".into(),J::str(cardnet_pilot::tokens_sha256())),
        ("training".into(),J::from_value(&training))]).unwrap_or_else(|e|fail(&e));
    let reloaded=CardNet::load(&o.out).unwrap_or_else(|e|fail(&e));
    let (reloaded_values,reloaded_policy)=inference_bits(&reloaded,&tokens,&samples);
    if !value_head_equal(&reloaded,&original) || value_bits!=reloaded_values || policy_bits!=reloaded_policy {fail("save/reload actor parity failed");}
    if sha256_file(&o.init).unwrap()!=init_hash || sha256_file(&init_binary).unwrap()!=init_binary_hash {fail("original G8 critic input changed");}
    let stats=json!({"format":"lorcana-cardnet-actor-repair/1","engine":record::engine_identity(),"command":std::env::args().collect::<Vec<_>>(),
        "init":o.init,"init_sha256":init_hash,"init_bin_sha256":init_binary_hash,"init_unchanged":true,
        "data":data.files.iter().map(|(p,n)|json!({"file":p,"records":n,"sha256":sha256_file(p).unwrap_or_default()})).collect::<Vec<_>>(),
        "out":o.out,"out_sha256":sha256_file(&o.out).unwrap_or_default(),"bin_sha256":sha256_file(o.out.with_extension("bin")).unwrap_or_default(),
        "save_reload_policy_bits_equal":true,"save_reload_actor_value_bits_equal":true,"sampled_parity_records":samples.len(),"training":training});
    let path=o.stats.unwrap_or_else(||o.out.with_extension("stats.json")); ensure_parent(&path);
    std::fs::write(path,serde_json::to_vec_pretty(&stats).unwrap()).unwrap(); println!("{stats}");
}

#[cfg(test)]
mod tests {
    use super::*;
    use lorcana_planner::cardnet::model::{CardNetConfig,Example};
    use lorcana_planner::cardnet::obs::{Observer,N_SCALARS};
    use lorcana_planner::cardnet::{MoveObs,MOVE_CARDS,NO_CARD,NO_ENTITY};
    fn fixture()->(CardTokens,CardNet,Example) {
        let tokens=CardTokens::builtin(); let mut net=CardNet::init_parts(CardNetConfig::new(N_SCALARS,tokens.vocabulary.len(),true,7),&tokens).unwrap();
        net.array_mut("wp").fill(0.2); net.array_mut("wv").fill(0.2); net.array_mut("bv")[0]=0.03;
        let mut obs=Observer::empty(); obs.scalars.resize(N_SCALARS,0.0);
        let first=tokens.header.iter().position(|h|!h.is_empty()).unwrap() as u16; obs.zones[0].push(first);
        let a=MoveObs{kind:0,cards:[first,NO_CARD,NO_CARD,NO_CARD,NO_CARD],actor:NO_ENTITY,target:NO_ENTITY,nums:vec![0.;net.cfg.move_nums]};
        let mut b=a.clone(); b.kind=1; b.cards=[NO_CARD;MOVE_CARDS]; b.nums[0]=0.75;
        let ex=Example{obs,moves:vec![a,b],visits:vec![1.,0.],z:1.,q:0.5}; (tokens,net,ex)
    }
    #[test]
    fn actor_updates_shared_card_encoder_but_preserves_value_head_weights() {
        let (tokens,mut net,ex)=fixture(); let original=net.clone();
        let (_,mut grad)=net.loss_and_grads_threads(&tokens,&[&ex],0.,0.,1);
        let encoder=net.layout.range(Layout::index("wc").unwrap());
        assert!(grad[encoder.clone()].iter().any(|&g|g!=0.),"shared card encoder must receive policy gradients");
        let mut adam=Adam::new(&net); update_actor(&mut net,&original,&mut adam,&mut grad,0.001);
        assert!(value_head_equal(&net,&original));
        assert!(net.params[encoder.clone()].iter().zip(&original.params[encoder]).any(|(a,b)|a.to_bits()!=b.to_bits()));
    }
    #[test]
    fn actor_save_reload_preserves_policy_and_actor_value_bits() {
        let (tokens,mut net,ex)=fixture(); let original=net.clone();
        let (_,mut grad)=net.loss_and_grads_threads(&tokens,&[&ex],0.,0.,1);
        let mut adam=Adam::new(&net); update_actor(&mut net,&original,&mut adam,&mut grad,0.001);
        let dir=std::env::temp_dir().join(format!("lorcana-actor-save-{}",std::process::id()));
        std::fs::create_dir_all(&dir).unwrap(); let path=dir.join("net.json"); net.save(&path,vec![]).unwrap();
        let reloaded=CardNet::load(&path).unwrap();
        let a=net.evaluator(&tokens).unwrap().evaluate(&ex.obs,&ex.moves);
        let b=reloaded.evaluator(&tokens).unwrap().evaluate(&ex.obs,&ex.moves);
        assert_eq!(a.0.to_bits(),b.0.to_bits());
        assert_eq!(a.1.iter().map(|v|v.to_bits()).collect::<Vec<_>>(),b.1.iter().map(|v|v.to_bits()).collect::<Vec<_>>());
        std::fs::remove_dir_all(dir).unwrap();
    }
    #[test]
    fn actor_accuracy_accepts_teacher_ties_without_full_prediction_tie_credit() {
        assert_eq!(expected_accuracy(&[0.,0.],&[9,1]),0.5);
        assert_eq!(expected_accuracy(&[0.,0.],&[9,9]),1.0);
    }
}

