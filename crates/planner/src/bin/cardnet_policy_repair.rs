//! Isolated policy-head fitting. The reader, trunk and value parameters remain
//! bitwise equal to the initialization; no shared library or network shape changes.
//! This preserves values for fixed observations, not the policy-dependent
//! opponent script used by value mulligans. Use a separately frozen opening pilot
//! when an experiment requires identical mulligan decisions.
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

fn fail(s: &str) -> ! { eprintln!("cardnet_policy_repair: {s}"); std::process::exit(2) }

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
            "--help"=>{println!("cardnet_policy_repair --init G8.json --data CNR [MORE...] --out NET.json [--passes 8 --lr 1e-4 --threads 1 --seed 20261127 --batch 512 --held-out-every 20 --stats FILE]");std::process::exit(0)},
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

/// These four contiguous arrays are the only parameters downstream of the
/// value computation. Freeze every other parameter, including shared embeddings.
fn head_range(net:&CardNet)->Range<usize> {
    let names=["um","uh","bp","wp"];
    let ranges:Vec<_>=names.iter().map(|n|net.layout.range(Layout::index(n).expect("known array"))).collect();
    assert!(ranges.windows(2).all(|x|x[0].end==x[1].start));
    ranges[0].start..ranges[3].end
}

fn frozen_equal(net:&CardNet, original:&CardNet, head:&Range<usize>)->bool {
    net.cfg==original.cfg && net.reader==original.reader && net.graph_sha256==original.graph_sha256 &&
        net.params.iter().zip(&original.params).enumerate().all(|(i,(a,b))|head.contains(&i)||a.to_bits()==b.to_bits())
}

fn frozen_hash(net:&CardNet,head:&Range<usize>)->String {
    let bytes:Vec<u8>=net.params.iter().enumerate().filter(|(i,_)|!head.contains(i)).flat_map(|(_,v)|v.to_le_bytes()).collect();
    sha256_hex(&bytes)
}

fn update_head(net:&mut CardNet,original:&CardNet,head:&Range<usize>,adam:&mut Adam,g:&mut[f32],lr:f64) {
    g[..head.start].fill(0.0);g[head.end..].fill(0.0);
    // Fresh Adam, zero decay, and zero frozen gradients avoid hidden optimizer
    // updates. Explicit restoration also guarantees bitwise equality at every step.
    adam.update_with(net,g,lr,0.0,0.0);
    net.params[..head.start].copy_from_slice(&original.params[..head.start]);
    net.params[head.end..].copy_from_slice(&original.params[head.end..]);
}

fn value_bits(net:&CardNet,tokens:&CardTokens,samples:&[ObsRecord])->Vec<u32> {
    let evaluator=net.evaluator(tokens).unwrap_or_else(|e|fail(&e));
    samples.iter().map(|r|evaluator.evaluate(&r.obs,&r.moves).0.to_bits()).collect()
}

fn sample_ids(train:&[usize],held:&[usize])->Vec<usize> {
    let mut out=Vec::new();
    for ids in [train,held] {for j in 0..ids.len().min(32){out.push(ids[j*ids.len()/ids.len().min(32)]);}}
    out
}

fn ensure_parent(p:&Path) {if let Some(parent)=p.parent().filter(|p|!p.as_os_str().is_empty()){std::fs::create_dir_all(parent).unwrap_or_else(|e|fail(&e.to_string()));}}

fn main() {
    let o=opts();let start=Instant::now();
    let tokens=CardTokens::builtin();
    let mut net=CardNet::load(&o.init).unwrap_or_else(|e|fail(&e)); if net.cfg.effect_vocab==0 {fail("legacy effect inputs are forbidden for new repair fits; migrate and replay-reencode first");}net.check_tokens(&tokens).unwrap_or_else(|e|fail(&e));
    let original=net.clone();let head=head_range(&net);let frozen_before=frozen_hash(&net,&head);
    let init_header=lorcana_planner::cardnet::model::read_header(&o.init).unwrap_or_else(|e|fail(&e));
    let fit=Fit{cfg:&net.cfg,tokens:&tokens};
    let data=Records::load(&o.data,Some(&fit),o.threads).unwrap_or_else(|e|fail(&e));
    if data.origin.iter().any(|x|x.is_practice()){fail("this isolated repair accepts self-play records only");}
    let (train,held)=data.split(o.held_out_every);
    if train.is_empty() || held.is_empty(){fail("both training and held-out deals are required");}
    let samples:Vec<ObsRecord>=sample_ids(&train,&held).iter().map(|&k|data.get(k)).collect();
    let baseline_values=value_bits(&original,&tokens,&samples);
    let before=cardnet_train::stats_json(cardnet_train::evaluate(&net,&tokens,&data,&held,o.threads),held.len());
    let per_pass=train.len() as f64/o.batch as f64;let total=((o.passes*per_pass).round() as usize).max(1);
    let n_passes=o.passes.ceil() as usize;let mut step=0usize;let mut history=Vec::new();
    let mut adam=Adam::new(&net);let mut rng=Pcg64::from_seed(o.seed);let mut draws=vec![0u64;o.batch];
    for pass in 1..=n_passes {
        let last=if pass==n_passes{total}else{((pass as f64*per_pass).round() as usize).clamp(step,total)};
        let first=step;let mut sums=[0f64;5];
        while step<last {
            rng.integers(train.len() as u64,&mut draws);
            let recs:Vec<ObsRecord>=draws.iter().map(|&i|data.get(train[i as usize])).collect();let batch:Vec<&ObsRecord>=recs.iter().collect();
            let (stats,mut grad)=net.loss_and_grads_threads(&tokens,&batch,0.0,0.0,o.threads);
            if stats.values().iter().any(|v|!v.is_finite()) || grad.iter().any(|v|!v.is_finite()) {fail("non-finite loss or gradient");}
            update_head(&mut net,&original,&head,&mut adam,&mut grad,o.lr);
            for (sum,v) in sums.iter_mut().zip(stats.values()){*sum+=v;}
            step+=1;
        }
        if !frozen_equal(&net,&original,&head){fail("a frozen parameter/configuration changed");}
        if value_bits(&net,&tokens,&samples)!=baseline_values{fail("a representative inference value changed");}
        let held_stats=cardnet_train::stats_json(cardnet_train::evaluate(&net,&tokens,&data,&held,o.threads),held.len());
        let count=step-first;let train_stats=if count==0{Value::Null}else{cardnet_train::stats_json(Some(lorcana_planner::az_train::Stats::from_values(sums.map(|v|v/count as f64))),count*o.batch)};
        let row=json!({"pass":pass,"steps":step,"train":train_stats,"held_out":held_stats,"frozen_parameters_bitwise_equal":true,"sampled_value_bits_equal":true});
        eprintln!("policy repair pass {pass}/{n_passes}: held-out CE {} top1 {}",row["held_out"]["policy_loss"],row["held_out"]["top1_agree"]);
        history.push(row);
    }
    let changed=net.params[head.clone()].iter().zip(&original.params[head.clone()]).filter(|(a,b)|a.to_bits()!=b.to_bits()).count();
    if changed==0{fail("no policy-head parameter changed");}
    let end=cardnet_train::stats_json(cardnet_train::evaluate(&net,&tokens,&data,&held,o.threads),held.len());
    let training=json!({"format":"lorcana-policy-head-repair/1","policy_arrays":["um","uh","bp","wp"],"policy_parameters":head.len(),"frozen_parameters":net.params.len()-head.len(),
        "head_parameters_changed":changed,"frozen_parameters_bitwise_equal":true,"restored_after_every_step":true,
        "frozen_sha256_before":frozen_before,"frozen_sha256_after":frozen_hash(&net,&head),"sampled_value_invariance":{"records":samples.len(),"bitwise_equal":true},
        "mulligan_invariance":"Not implied: policy-driven opponent scripts can change. Use frozen opening delegation and verify separately.",
        "passes":o.passes,"lr":o.lr,"batch":o.batch,"threads":o.threads,"seed":o.seed,"steps":step,"held_out_every":o.held_out_every,
        "weight_decay":0,"residual_decay":0,"residual_drop":0,"value_weight":0,"q_weight":0,
        "records":data.len(),"train":train.len(),"held_out":held.len(),"held_out_start":before,"held_out_end":end,"per_pass":history,"seconds":start.elapsed().as_secs_f64()});
    ensure_parent(&o.out);
    net.save(&o.out,vec![("made_by".into(),J::str("cardnet_policy_repair; isolated policy head only")),("generation".into(),J::from_value(&init_header["generation"])),
        ("init".into(),J::from_value(&json!({"file":o.init,"sha256":sha256_file(&o.init).unwrap_or_default(),"bin_sha256":init_header["bin_sha256"]}))),
        ("trained_on".into(),J::from_value(&json!(o.data))),("tokens_sha256".into(),J::str(cardnet_pilot::tokens_sha256())),("training".into(),J::from_value(&training))]).unwrap_or_else(|e|fail(&e));
    let reloaded=CardNet::load(&o.out).unwrap_or_else(|e|fail(&e));
    if !frozen_equal(&reloaded,&original,&head) || value_bits(&reloaded,&tokens,&samples)!=baseline_values{fail("saved/reloaded model failed frozen/value invariance");}
    let stats=json!({"format":"lorcana-cardnet-policy-repair/1","engine":record::engine_identity(),"command":std::env::args().collect::<Vec<_>>(),
        "init":o.init,"data":data.files.iter().map(|(p,n)|json!({"file":p,"records":n,"sha256":sha256_file(p).unwrap_or_default()})).collect::<Vec<_>>(),
        "out":o.out,"out_sha256":sha256_file(&o.out).unwrap_or_default(),"bin_sha256":sha256_file(o.out.with_extension("bin")).unwrap_or_default(),
        "save_reload_invariance":true,"training":training});
    let path=o.stats.unwrap_or_else(||o.out.with_extension("stats.json"));ensure_parent(&path);
    std::fs::write(&path,serde_json::to_vec_pretty(&stats).unwrap()).unwrap_or_else(|e|fail(&e.to_string()));
    println!("{stats}");
}

#[cfg(test)]
mod tests {
    use super::*;
    use lorcana_planner::cardnet::model::{CardNetConfig,Example};
    use lorcana_planner::cardnet::obs::{Observer,N_SCALARS};
    use lorcana_planner::cardnet::{MoveObs,MOVE_CARDS,NO_CARD,NO_ENTITY};
    #[test]
    fn policy_update_preserves_all_shared_value_bits() {
        let tokens=CardTokens::builtin();let cfg=CardNetConfig::new(N_SCALARS,tokens.vocabulary.len(),true,7);
        let mut net=CardNet::init_parts(cfg,&tokens).unwrap();net.array_mut("wv").fill(0.2);net.array_mut("bv")[0]=0.03;
        let mut obs=Observer::empty();obs.scalars.resize(N_SCALARS,0.0);
        let a=MoveObs{kind:0,cards:[NO_CARD;MOVE_CARDS],actor:NO_ENTITY,target:NO_ENTITY,nums:vec![0.0;net.cfg.move_nums]};
        let mut b=a.clone();b.kind=1;b.nums[0]=0.75;
        let moves=vec![a,b];
        let original=net.clone();let head=head_range(&net);let before=net.evaluator(&tokens).unwrap().evaluate(&obs,&moves).0.to_bits();
        let example=Example{obs:obs.clone(),moves:moves.clone(),visits:vec![1.0,0.0],z:1.0,q:0.5};
        let (_,mut grad)=net.loss_and_grads(&tokens,&[&example],0.0,0.0);let mut adam=Adam::new(&net);
        update_head(&mut net,&original,&head,&mut adam,&mut grad,0.001);
        assert!(frozen_equal(&net,&original,&head));assert!(net.params[head.clone()].iter().zip(&original.params[head.clone()]).any(|(a,b)|a.to_bits()!=b.to_bits()));
        assert_eq!(before,net.evaluator(&tokens).unwrap().evaluate(&obs,&moves).0.to_bits());
    }
    #[test]
    fn representatives_include_both_split_extremes() {
        let tr:Vec<_>=(0..64).collect();let va:Vec<_>=(100..132).collect();let ids=sample_ids(&tr,&va);
        assert_eq!(ids.len(),64);assert!(ids.contains(&0));assert!(ids.contains(&62));assert!(ids.contains(&100));assert!(ids.contains(&131));
    }
}
