//! ONE diagnostic repair candidate: robust original-training corrections plus frozen-G8 rehearsal.
//! No branch/evaluation output is accepted. External frozen G8 critic/opening are required at runtime.
use std::collections::BTreeMap;
use std::path::PathBuf;
use lorcana_planner::cardnet::model::{Adam,CardNet,Example,Layout};
use lorcana_planner::cardnet::record::{self,ObsRecord,Origin};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_train::{Fit,Records};
use lorcana_planner::net::{sha256_file,sha256_hex};
use lorcana_planner::pycompat::{J,Pcg64};
use serde_json::{json,Value};
fn fail(s:&str)->!{eprintln!("chain_correction_fit: {s}");std::process::exit(2)}
fn need<T,E:std::fmt::Display>(r:Result<T,E>)->T{r.unwrap_or_else(|e|fail(&e.to_string()))}
fn frozen(n:&CardNet)->Vec<std::ops::Range<usize>>{["wv","bv"].iter().map(|s|n.layout.range(Layout::index(s).unwrap())).collect()}
fn value_equal(a:&CardNet,b:&CardNet)->bool{frozen(a).iter().all(|r|a.params[r.clone()].iter().zip(&b.params[r.clone()]).all(|(x,y)|x.to_bits()==y.to_bits()))}
fn update(n:&mut CardNet,original:&CardNet,adam:&mut Adam,g:&mut[f32]){for r in frozen(n){g[r].fill(0.0);}adam.update_with(n,g,1e-4,0.0,0.0);for r in frozen(n){n.params[r.clone()].copy_from_slice(&original.params[r]);}}
fn probs(logits:&[f32])->Vec<f64>{let mx=logits.iter().copied().fold(f32::NEG_INFINITY,f32::max);let mut p:Vec<f64>=logits.iter().map(|&x|f64::from(x-mx).exp()).collect();let z:f64=p.iter().sum();for x in &mut p{*x/=z;}p}
fn maxset(p:&[f64])->Vec<usize>{let m=p.iter().copied().fold(f64::NEG_INFINITY,f64::max);p.iter().enumerate().filter_map(|(i,&v)|(v==m).then_some(i)).collect()}
fn groups(r:&ObsRecord)->Vec<Vec<usize>>{let mut out:Vec<Vec<usize>>=Vec::new();for(i,m)in r.moves.iter().enumerate(){if let Some(g)=out.iter_mut().find(|g|r.moves[g[0]]==*m){g.push(i);}else{out.push(vec![i]);}}out}
fn group_mass(p:&[f64],gs:&[Vec<usize>])->Vec<f64>{gs.iter().map(|g|g.iter().map(|&i|p[i]).sum()).collect()}
fn entropy(p:&[f64])->f64{-p.iter().filter(|&&x|x>0.0).map(|&x|x*x.ln()).sum::<f64>()}
fn ce(q:&[f64],p:&[f64])->f64{-q.iter().zip(p).filter(|(q,_)|**q>0.0).map(|(&q,&p)|q*p.max(1e-300).ln()).sum::<f64>()}
fn mix_classes(q:&[f64],p:&[f64])->Vec<f64>{q.iter().zip(p).map(|(&q,&p)|0.95*q+0.05*p).collect()}
fn uniform_rows(class:&[f64],gs:&[Vec<usize>],n:usize)->Vec<f64>{let mut out=vec![0.;n];for(g,&p)in gs.iter().zip(class){for &i in g{out[i]=p/g.len()as f64;}}out}
fn row_target_is_correction(q:&[f64],teacher:&[usize])->bool{let max=maxset(q);max.iter().all(|i|teacher.contains(i))&&q[teacher[0]]>q.iter().enumerate().filter(|(i,_)|!teacher.contains(i)).map(|(_,x)|*x).fold(f64::NEG_INFINITY,f64::max)}
struct Target{index:usize,g8:Vec<f64>,target:Vec<f64>,groups:Vec<Vec<usize>>,teacher_class:Option<usize>}
fn example(r:ObsRecord,target:&[f64])->Example{Example{obs:r.obs,moves:r.moves,visits:target.iter().map(|&p|p as f32).collect(),z:r.z,q:r.root_value}}
fn assess(n:&CardNet,tokens:&CardTokens,data:&Records,pool:&[Target])->Value{
    let eval=need(n.evaluator(tokens));let(mut fit_ce,mut fit_h,mut preserve,mut row_agree,mut class_agree,mut original_ce)=(0.,0.,0.,0.,0.,0.);
    for t in pool{let r=data.get(t.index);let(_,l)=eval.evaluate(&r.obs,&r.moves);let p=probs(&l);
        fit_ce+=ce(&t.target,&p);fit_h+=entropy(&t.target);preserve+=ce(&t.g8,&p)-entropy(&t.g8);
        let sum:f64=r.visits.iter().map(|&v|f64::from(v)).sum();let orig:Vec<f64>=r.visits.iter().map(|&v|f64::from(v)/sum).collect();original_ce+=ce(&orig,&p);
        let accepted=if let Some(c)=t.teacher_class{t.groups[c].clone()}else{maxset(&t.g8)};let pred=maxset(&p);row_agree+=pred.iter().filter(|i|accepted.contains(i)).count()as f64/pred.len()as f64;
        let pc=group_mass(&p,&t.groups);let cmax=maxset(&pc);let acceptc=if let Some(c)=t.teacher_class{vec![c]}else{maxset(&group_mass(&t.g8,&t.groups))};class_agree+=cmax.iter().filter(|i|acceptc.contains(i)).count()as f64/cmax.len()as f64;
    }
    let z=pool.len()as f64;json!({"records":pool.len(),"fit_target_ce":fit_ce/z,"fit_target_entropy":fit_h/z,"fit_target_kl":(fit_ce-fit_h)/z,"kl_from_frozen_g8":preserve/z,
        "row_max_agreement":row_agree/z,"class_max_agreement":class_agree/z,"original_row_teacher_ce":original_ce/z,
        "agreement_reference":if pool.iter().all(|t|t.teacher_class.is_some()){"selected teacher feature class"}else{"frozen G8 row/class maximum sets"}})
}
fn main(){
    let(mut init,mut out)=(PathBuf::new(),PathBuf::new());let mut inputs=Vec::new();let mut threads=2usize;let mut seed=96_430_000_000u64;
    let mut args=std::env::args().skip(1).peekable();while let Some(a)=args.next(){let mut v=||args.next().unwrap_or_else(||fail("missing argument"));match a.as_str(){
        "--init"=>init=v().into(),"--out"=>out=v().into(),"--threads"=>threads=need(v().parse()),"--seed"=>seed=need(v().parse()),
        "--data"=>{inputs.push(PathBuf::from(v()));while args.peek().is_some_and(|x|!x.starts_with("--")){inputs.push(PathBuf::from(args.next().unwrap()));}},_=>fail("expected --init G8.json --data ORIGINAL_CNR... --out NEWDIR [--threads 2 --seed S]")}}
    if init.as_os_str().is_empty()||out.as_os_str().is_empty()||inputs.is_empty()||threads==0{fail("invalid/missing arguments");}if out.exists(){fail("refuse overwrite");}
    for p in &inputs{for a in p.ancestors(){if a.join("EVAL_ONLY").exists(){fail("evaluation-only inputs refused");}}}
    let tokens=CardTokens::builtin();let mut net=need(CardNet::load(&init));need(net.check_tokens(&tokens));let original=net.clone();let init_sha=need(sha256_file(&init));
    let header=need(lorcana_planner::cardnet::model::read_header(&init));let binary=header["bin"].as_str().unwrap_or_else(||fail("missing binary filename"));if std::path::Path::new(binary).file_name().and_then(|s|s.to_str())!=Some(binary){fail("invalid binary path");}let init_bin=init.with_file_name(binary);let init_bin_sha=need(sha256_file(&init_bin));
    let data=need(Records::load(&inputs,Some(&Fit{cfg:&net.cfg,tokens:&tokens}),threads));let(train,held)=data.split(20);if train.is_empty(){fail("empty original training split");}
    let eval=need(original.evaluator(&tokens));let mut corrections=Vec::new();let mut rehearsal=Vec::new();let mut excluded:BTreeMap<String,usize>=BTreeMap::new();let mut manifest=Vec::new();
    for &index in &train{let r=data.get(index);if r.origin!=Origin::SelfPlay{fail("only original unassisted self-play source accepted");}let(_,l)=eval.evaluate(&r.obs,&r.moves);let p=probs(&l);let gs=groups(&r);
        for g in &gs{let first=p[g[0]];if g.iter().any(|&i|(p[i]-first).abs()>1e-12){fail("identical move features have differing frozen G8 probabilities");}}
        let total:f64=r.visits.iter().map(|&v|f64::from(v)).sum();let q:Vec<f64>=r.visits.iter().map(|&v|f64::from(v)/total).collect();let qc=group_mass(&q,&gs);let pc=group_mass(&p,&gs);let top=maxset(&qc);
        let mut reason="eligible";let mut winning=None;let mut mixed=p.clone();let mut info=Value::Null;
        if r.moves.len()!=usize::from(r.legal){reason="truncated";}else if gs.len()<2{reason="only_one_feature_class";}else if top.len()!=1{reason="teacher_class_tie";}else{
            let c=top[0];let other=qc.iter().enumerate().filter(|(i,_)|*i!=c).map(|(_,x)|*x).fold(f64::NEG_INFINITY,f64::max);let gap=qc[c]-other;
            if qc[c]<0.5{reason="teacher_class_mass_below_half";}else if gap<0.1-1e-12{reason="teacher_class_gap_below_tenth";}else if maxset(&pc).contains(&c){reason="g8_class_already_agrees";}else if maxset(&p).iter().any(|i|gs[c].contains(i)){reason="g8_raw_row_not_strictly_outside";}else if !maxset(&q).iter().all(|i|gs[c].contains(i)){reason="original_row_teacher_max_outside_class";}else{
                let blend=mix_classes(&qc,&pc);let alt=blend.iter().enumerate().filter(|(i,_)|*i!=c).map(|(_,x)|*x).fold(f64::NEG_INFINITY,f64::max);let margin=blend[c]-alt;
                if maxset(&blend)!=vec![c]||margin<0.04-1e-12{fail("mixed class correction violated predeclared margin guarantee");}
                let row=uniform_rows(&blend,&gs,p.len());if !row_target_is_correction(&row,&gs[c]){reason="blended_row_max_outside_teacher_class";}else{
                    winning=Some(c);mixed=row;info=json!({"game":r.game,"ply":r.ply,"index":index,"cnr_payload_sha256":sha256_hex(&record::encode(&r)),"groups":gs,"teacher_classes":qc,"g8_classes":pc,"blended_classes":blend,"blended_row_targets":mixed,"winning_class":c,"class_gap":gap,"blended_class_gap":margin});
                }
            }
        }
        let t=Target{index,g8:p,target:mixed,groups:gs,teacher_class:winning};if winning.is_some(){corrections.push(t);manifest.push(info);}else{*excluded.entry(reason.into()).or_default()+=1;rehearsal.push(t);}
    }
    if corrections.is_empty()||rehearsal.is_empty(){fail("both correction and disjoint rehearsal pools required");}
    need(std::fs::create_dir_all(&out));need(std::fs::write(out.join("CANDIDATE_ONLY"),"Unproven repair hypothesis. Cannot replace G8 without a fresh gameplay promotion gate. External frozen G8 critic/opening required.\n"));
    let recipe=json!({"format":"lorcana-conservative-correction-plan/1","init":init,"init_sha256":init_sha,"init_bin_sha256":init_bin_sha,"seed":seed,"threads":threads,
        "sources":data.files.iter().map(|(p,n)|json!({"path":p,"records":n,"sha256":need(sha256_file(p))})).collect::<Vec<_>>(),
        "original_training_records":train.len(),"excluded_heldout_records":held.len(),"correction_records":corrections.len(),"rehearsal_records":rehearsal.len(),"correction_exclusions":excluded,
        "steps":2048,"lr":0.0001,"batch":{"correction":64,"rehearsal":64},"correction_target":"0.95 original grouped visit distribution + 0.05 frozen G8 grouped probabilities; distribute each class uniformly to identical feature rows",
        "rehearsal_target":"frozen G8 original row probabilities on all other training records; disjoint from correction pool",
        "correction_rules":["complete original unassisted TRAIN record","unique teacher feature-class max; mass >= .5; gap >= .1","G8 class max disagrees; G8 raw max set wholly outside winning teacher class","all original teacher row maxima belong to winning class","blended unique class max gap >= .04","blended ROW maximum set lies wholly in teacher class with strict margin"],
        "scope":"all actor/shared parameters except frozen wv,bv; value_weight=0; no decay/drop; fresh Adam; original source only",
        "limitations":["Feature-equivalent classes are not proven semantic equivalence.","This tests one repair hypothesis, not established causality.","No held-out example, trace/branch artifact or gate result is selected, scored or trained on.","Class-uniform CE adds a constant alias entropy to grouped CE; gradients agree because equal move features yield equal row logits.","Only a fresh gameplay gate can establish improvement."]});
    need(std::fs::write(out.join("PLAN.json"),need(serde_json::to_vec_pretty(&recipe))));need(std::fs::write(out.join("correction-cohort.json"),need(serde_json::to_vec_pretty(&manifest))));
    let start=json!({"correction":assess(&net,&tokens,&data,&corrections),"rehearsal":assess(&net,&tokens,&data,&rehearsal)});
    let mut adam=Adam::new(&net);let mut crng=Pcg64::from_seed(seed);let mut rrng=Pcg64::from_seed(seed^0x632be59bd9b4e019);let mut ci=vec![0u64;64];let mut ri=vec![0u64;64];
    for step in 1..=2048{crng.integers(corrections.len()as u64,&mut ci);rrng.integers(rehearsal.len()as u64,&mut ri);let batch:Vec<_>=ci.iter().map(|&i|&corrections[i as usize]).chain(ri.iter().map(|&i|&rehearsal[i as usize])).map(|t|example(data.get(t.index),&t.target)).collect();let refs:Vec<_>=batch.iter().collect();
        let(s,mut grad)=net.loss_and_grads_threads(&tokens,&refs,0.0,0.0,threads);if s.values().iter().any(|x|!x.is_finite())||grad.iter().any(|x|!x.is_finite()){fail("nonfinite fit");}update(&mut net,&original,&mut adam,&mut grad);if !value_equal(&net,&original){fail("frozen value head changed");}if step%256==0{eprintln!("chain_correction_fit step {step}/2048 batch CE {}",s.policy_loss);}}
    let end=json!({"correction":assess(&net,&tokens,&data,&corrections),"rehearsal":assess(&net,&tokens,&data,&rehearsal)});
    let path=out.join("net.json");need(net.save(&path,vec![("made_by".into(),J::str("chain_correction_fit; unproven candidate; external G8 critic/opening required")),("recipe".into(),J::from_value(&recipe))]));let reloaded=need(CardNet::load(&path));if net.params.iter().zip(&reloaded.params).any(|(a,b)|a.to_bits()!=b.to_bits())||!value_equal(&reloaded,&original){fail("save/reload parameter mismatch");}
    if need(sha256_file(&init))!=init_sha||need(sha256_file(&init_bin))!=init_bin_sha{fail("G8 input changed");}
    let result=json!({"format":"lorcana-conservative-correction-fit/1","complete":true,"promotion":false,"external_g8_critic_and_opening_required":true,"recipe":recipe,"start":start,"end":end,"frozen_value_head_unchanged":true,"output":path,"output_sha256":need(sha256_file(&path)),"output_bin_sha256":need(sha256_file(out.join("net.bin")))});
    need(std::fs::write(out.join("result.json"),need(serde_json::to_vec_pretty(&result))));
}
#[cfg(test)]mod tests{
    use super::*;
    #[test]fn robust_mixture_keeps_teacher_class_margin(){let b=mix_classes(&[0.5,0.4,0.1],&[0.,1.,0.]);assert!(b[0]-b[1]>=0.045-1e-12);assert_eq!(maxset(&b),vec![0]);}
    #[test]fn class_mass_does_not_imply_row_correction(){let gs=vec![vec![0,1,2,3],vec![4]];let rows=uniform_rows(&[0.6,0.4],&gs,5);assert!(!row_target_is_correction(&rows,&gs[0]));assert_eq!(maxset(&rows),vec![4]);}
    #[test]fn frozen_value_head_survives_full_actor_update(){let tokens=CardTokens::builtin();let cfg=lorcana_planner::cardnet::model::CardNetConfig::new(lorcana_planner::cardnet::obs::N_SCALARS,tokens.vocabulary.len(),true,7);let mut n=need(CardNet::init_parts(cfg,&tokens));let original=n.clone();let mut adam=Adam::new(&n);let mut g=vec![0.2;n.params.len()];update(&mut n,&original,&mut adam,&mut g);assert!(value_equal(&n,&original));assert!(n.params.iter().zip(&original.params).any(|(x,y)|x.to_bits()!=y.to_bits()));}
}
