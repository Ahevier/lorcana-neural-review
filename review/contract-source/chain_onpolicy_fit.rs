//! Conservative actor fitting on fresh student-visited states with separate teacher labels.
//! Original-deal development split, uniform state sampling, and predeclared preservation guards.
use std::collections::{BTreeMap,BTreeSet};
use std::path::{Path,PathBuf};
use lorcana_planner::cardnet::model::{Adam,CardNet,Example,Layout};
use lorcana_planner::cardnet::record::{ObsRecord,Origin,NO_MOVE};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_train::{Fit,Records};
use lorcana_planner::net::{sha256_file,sha256_hex};
use lorcana_planner::pycompat::{J,Pcg64};
use lorcana_planner::tasks::mix64;
use serde_json::{json,Value};

fn fail(s:&str)->!{eprintln!("chain_onpolicy_fit: {s}");std::process::exit(2)}
fn need<T,E:std::fmt::Display>(r:Result<T,E>)->T{r.unwrap_or_else(|e|fail(&e.to_string()))}
fn read_json(p:&Path)->Value{need(serde_json::from_slice(&need(std::fs::read(p))))}
fn write_json(p:&Path,v:&Value){need(std::fs::write(p,need(serde_json::to_vec_pretty(v))));}
fn no_eval(p:&Path){let p=need(p.canonicalize());for a in p.ancestors(){if a.join("EVAL_ONLY").exists(){fail("evaluation-only source refused");}}}
fn frozen(n:&CardNet)->Vec<std::ops::Range<usize>>{["wv","bv"].iter().map(|s|n.layout.range(Layout::index(s).unwrap())).collect()}
fn value_equal(a:&CardNet,b:&CardNet)->bool{frozen(a).iter().all(|r|a.params[r.clone()].iter().zip(&b.params[r.clone()]).all(|(x,y)|x.to_bits()==y.to_bits()))}
fn update(n:&mut CardNet,original:&CardNet,adam:&mut Adam,g:&mut[f32]){for r in frozen(n){g[r].fill(0.0);}adam.update_with(n,g,1e-4,0.0,0.0);for r in frozen(n){n.params[r.clone()].copy_from_slice(&original.params[r]);}}
fn probs(l:&[f32])->Vec<f64>{let mx=l.iter().copied().fold(f32::NEG_INFINITY,f32::max);let mut p:Vec<f64>=l.iter().map(|&x|f64::from(x-mx).exp()).collect();let z:f64=p.iter().sum();for x in &mut p{*x/=z;}p}
fn maxset(p:&[f64])->Vec<usize>{let m=p.iter().copied().fold(f64::NEG_INFINITY,f64::max);p.iter().enumerate().filter_map(|(i,&x)|(x==m).then_some(i)).collect()}
fn classes(r:&ObsRecord)->Vec<Vec<usize>>{let mut gs:Vec<Vec<usize>>=Vec::new();for(i,m)in r.moves.iter().enumerate(){if let Some(g)=gs.iter_mut().find(|g|r.moves[g[0]]==*m){g.push(i);}else{gs.push(vec![i]);}}gs}
fn group_mass(p:&[f64],gs:&[Vec<usize>])->Vec<f64>{gs.iter().map(|g|g.iter().map(|&i|p[i]).sum()).collect()}
fn entropy(p:&[f64])->f64{-p.iter().filter(|&&x|x>0.0).map(|&x|x*x.ln()).sum::<f64>()}
fn ce(q:&[f64],p:&[f64])->f64{-q.iter().zip(p).filter(|(q,_)|**q>0.0).map(|(&q,&p)|q*p.max(1e-300).ln()).sum::<f64>()}
fn tie_agreement(p:&[f64],accepted:&[usize])->f64{let m=maxset(p);m.iter().filter(|i|accepted.contains(i)).count()as f64/m.len()as f64}
const SPLIT_RULE:&str="validation iff mix64(game / 2) % 5 == 0; both starting-seat games of an original deal stay together";
fn split(game:u64)->bool{mix64(game/2)%5==0}
fn preserve_ok(agreement:f64,kl:f64)->bool{agreement.is_finite()&&kl.is_finite()&&agreement>=0.99-1e-12&&kl<=0.005+1e-12}
fn better(gain:f64,best_gain:f64)->bool{gain>0.0&&gain>best_gain+1e-12}
#[derive(Clone)]
struct Target{index:usize,game:u64,ply:u32,g8:Vec<f64>,target:Vec<f64>,teacher:Option<Vec<usize>>,baseline_agreement:f64,behavior_agreement:f64,reason:String}
fn target(r:&ObsRecord,p:Vec<f64>,index:usize)->Target{
    let gs=classes(r);for g in &gs{if g.iter().any(|&i|(p[i]-p[g[0]]).abs()>1e-12){fail("identical feature rows have different G8 logits");}}
    let mut reason="teacher_class_tie";let mut accepted=None;let mut row_target=p.clone();
    if r.moves.len()!=usize::from(r.legal){fail("on-policy collector must retain every legal action");}
    if r.played==NO_MOVE||usize::from(r.played)>=r.moves.len(){fail("actual student action is missing from full teacher rows");}
    let n:f64=r.visits.iter().map(|&v|f64::from(v)).sum();if n<=0.0{fail("zero teacher target");}
    let q:Vec<f64>=r.visits.iter().map(|&v|f64::from(v)/n).collect();let qc=group_mass(&q,&gs);let pc=group_mass(&p,&gs);let top=maxset(&qc);
    if gs.len()<2{reason="only_one_feature_class";}else if top.len()==1{
        let c=top[0];let alt=qc.iter().enumerate().filter(|(i,_)|*i!=c).map(|(_,x)|*x).fold(f64::NEG_INFINITY,f64::max);let gap=qc[c]-alt;
        if qc[c]<0.5{reason="teacher_mass_below_half";}else if gap<0.1-1e-12{reason="teacher_class_gap_below_tenth";}else if gs[c].contains(&usize::from(r.played)){reason="actual_student_already_in_teacher_class";}else if !maxset(&q).iter().all(|i|gs[c].contains(i)){reason="teacher_row_max_outside_winning_class";}else{
            let blend:Vec<f64>=qc.iter().zip(&pc).map(|(&q,&p)|0.95*q+0.05*p).collect();let next=blend.iter().enumerate().filter(|(i,_)|*i!=c).map(|(_,x)|*x).fold(f64::NEG_INFINITY,f64::max);
            if maxset(&blend)!=vec![c]||blend[c]-next<0.04-1e-12{fail("mixture lost teacher class margin");}
            let mut rows=vec![0.0;p.len()];for(g,&mass)in gs.iter().zip(&blend){for &i in g{rows[i]=mass/g.len()as f64;}}
            let other=rows.iter().enumerate().filter(|(i,_)|!gs[c].contains(i)).map(|(_,x)|*x).fold(f64::NEG_INFINITY,f64::max);
            if maxset(&rows).iter().any(|i|!gs[c].contains(i))||rows[gs[c][0]]<=other{reason="blended_row_max_outside_teacher_class";}else{row_target=rows;accepted=Some(gs[c].clone());reason="robust_actual_behavior_correction";}
        }
    }
    let baseline_agreement=accepted.as_ref().map_or(1.,|a|tie_agreement(&p,a));
    let behavior_set=accepted.clone().unwrap_or_else(||maxset(&p));
    let behavior_agreement=if behavior_set.contains(&usize::from(r.played)){1.0}else{0.0};
    Target{index,game:r.game,ply:r.ply,g8:p,target:row_target,teacher:accepted,baseline_agreement,behavior_agreement,reason:reason.into()}
}
fn example(r:ObsRecord,q:&[f64])->Example{Example{obs:r.obs,moves:r.moves,visits:q.iter().map(|&x|x as f32).collect(),z:r.z,q:r.root_value}}
fn assess(n:&CardNet,tokens:&CardTokens,data:&Records,pool:&[&Target])->Value{
    if pool.is_empty(){fail("empty fixed diagnostic cohort");}let eval=need(n.evaluator(tokens));
    let(mut loss,mut h,mut kl,mut agreement,mut baseline,mut behavior)=(0.,0.,0.,0.,0.,0.);let mut by_game:BTreeMap<u64,(f64,f64,usize)>=BTreeMap::new();
    for t in pool{let r=data.get(t.index);let(_,l)=eval.evaluate(&r.obs,&r.moves);let p=probs(&l);let accepted=t.teacher.clone().unwrap_or_else(||maxset(&t.g8));let a=tie_agreement(&p,&accepted);
        loss+=ce(&t.target,&p);h+=entropy(&t.target);kl+=ce(&t.g8,&p)-entropy(&t.g8);agreement+=a;baseline+=t.baseline_agreement;behavior+=t.behavior_agreement;
        let e=by_game.entry(t.game/2).or_default();e.0+=a;e.1+=t.baseline_agreement;e.2+=1;
    }
    let d=pool.len()as f64;json!({"records":pool.len(),"deal_clusters":by_game.len(),"fit_target_ce":loss/d,"fit_target_entropy":h/d,"fit_target_kl":(loss-h)/d,
        "kl_from_frozen_g8":kl/d,"row_max_agreement":agreement/d,"g8_raw_baseline_agreement":baseline/d,"actual_student_behavior_agreement":behavior/d,"gain_over_g8_raw":(agreement-baseline)/d,
        "behavior_agreement_reference":"teacher feature class for corrections; frozen G8 raw maximum set for protected anchors",
        "per_deal":by_game.iter().map(|(id,(a,b,n))|json!({"pair":id,"records":n,"agreement":a/(*n as f64),"g8_baseline":b/(*n as f64)})).collect::<Vec<_>>()})
}

fn role_matches(v:&Value,sims:u64)->bool{
    v["sims"].as_u64()==Some(sims)&&v["cpuct"].as_f64()==Some(0.75)&&v["fpu"].as_f64()==Some(f64::from(0.2f32))&&
    v["redeal"]=="known"&&v["hidden_worlds"]==1&&v["noise"]==false&&v["temperature_moves"]==0&&v["fast_sims"]==0&&v["full_prob"].as_f64()==Some(1.0)&&
    v["mulligan"]=="value:4,4,32"&&v["critic"]=="same frozen G8 checkpoint"&&v["opening"]=="same frozen G8 checkpoint"&&
    v["guard"]==json!({"enabled":true,"version":"certified-winning-turn/2","max_nodes":1024,"max_depth":32})&&
    v["rng_domain"].as_str().is_some_and(|s|!s.is_empty())
}
fn validate_aggregation(source:&Path,run:&Value,summary:&Value,tasks:&BTreeMap<u64,Value>){
    let agg=&run["aggregation"];if agg["format"]!="lorcana-onpolicy-source-aggregation/1"{fail("missing explicit collection aggregation identity");}
    let children=agg["children"].as_array().unwrap_or_else(||fail("aggregation children missing"));if children.is_empty(){fail("empty aggregation");}
    let mut seen_dirs=BTreeSet::new();let mut seen_games=BTreeSet::new();let mut cnrs:BTreeMap<String,Value>=BTreeMap::new();let mut games=0u64;let mut decisions=0u64;
    for child in children{
        let p=PathBuf::from(child["directory"].as_str().unwrap_or_else(||fail("child source directory missing")));no_eval(&p);let p=need(p.canonicalize());
        if p==source||!p.starts_with(source)||!seen_dirs.insert(p.clone()){fail("child is outside aggregate or duplicated");}
        let rp=p.join("run.json");let sp=p.join("summary.json");if child["run_sha256"]!=need(sha256_file(&rp))||child["summary_sha256"]!=need(sha256_file(&sp)){fail("child collection evidence changed");}
        let r=read_json(&rp);let s=read_json(&sp);
        if r["format"]!="lorcana-cardnet-onpolicy-teacher-data/1"||s["format"]!="lorcana-cardnet-onpolicy-teacher-summary/1"||s["valid"]!=true||r["training_data"]!=true||r["verify"]!=true||r["policy_updates"]!=0||r["deck_mutations"]!=false||r["deck_search"]!=false||child["command"]!=r["command"]{fail("child is not an unchanged native training collection");}
        for key in ["checkpoint","behavior","teacher"]{if r[key]!=run[key]||s[key]!=run[key]{fail("child model/teacher configuration differs from aggregate");}}
        let n=r["games"].as_u64().unwrap_or(0);if n==0||["games","expected_games","completed","verified_games"].iter().any(|k|s[*k].as_u64()!=Some(n))||["errors","unfinished","missing_games","verify_failed"].iter().any(|k|s[*k].as_u64()!=Some(0)){fail("incomplete child game verification");}
        let tp=PathBuf::from(r["tasks"].as_str().unwrap_or_else(||fail("child tasks missing")));no_eval(&tp);if r["tasks_sha256"]!=need(sha256_file(&tp)){fail("child task source changed");}
        let mut child_count=0u64;for line in need(std::fs::read_to_string(&tp)).lines().filter(|s|!s.trim().is_empty()){
            let t:Value=need(serde_json::from_str(line));let id=t["game"].as_u64().unwrap_or(u64::MAX);if tasks.get(&id)!=Some(&t)||!seen_games.insert(id){fail("child tasks overlap or differ from full immutable source tasks");}child_count+=1;
        }if child_count!=n{fail("child task/game count mismatch");}games+=n;decisions+=s["decisions"].as_u64().unwrap_or_else(||fail("child record count missing"));
        for f in s["record_files"].as_array().unwrap_or_else(||fail("child CNR manifest missing")){
            let name=f["path"].as_str().unwrap_or_else(||fail("child CNR path missing"));let fp=need(Path::new(name).canonicalize());if !fp.starts_with(&p)||f["sha256"]!=need(sha256_file(&fp))||cnrs.insert(name.into(),f.clone()).is_some(){fail("child CNR is changed, duplicated or outside its child");}
        }
    }
    let parent_cnrs:BTreeMap<String,Value>=summary["record_files"].as_array().unwrap_or_else(||fail("aggregate CNR manifest missing")).iter().map(|f|(f["path"].as_str().unwrap_or("").into(),f.clone())).collect();
    if games!=run["games"].as_u64().unwrap()||decisions!=summary["decisions"].as_u64().unwrap_or(u64::MAX)||seen_games!=tasks.keys().copied().collect()||cnrs!=parent_cnrs{fail("aggregate is not the exact disjoint child-game/CNR union");}
}
fn source_contract(source:&Path,init:&Path,net:&CardNet)->(Value,Value,Vec<PathBuf>,BTreeSet<u64>,Value){
    no_eval(source);let source=need(source.canonicalize());let run_path=source.join("run.json");let summary_path=source.join("summary.json");
    let run=read_json(&run_path);let summary=read_json(&summary_path);
    let native=run["format"]=="lorcana-cardnet-onpolicy-teacher-data/1"&&summary["format"]=="lorcana-cardnet-onpolicy-teacher-summary/1";
    let aggregate=run["format"]=="lorcana-cardnet-onpolicy-teacher-data-aggregate/1"&&summary["format"]=="lorcana-cardnet-onpolicy-teacher-summary-aggregate/1";
    if !(native||aggregate)||run["training_data"]!=true||run["policy_updates"]!=0||run["deck_mutations"]!=false||run["deck_search"]!=false||run["verify"]!=true||summary["valid"]!=true{fail("source is not a complete frozen on-policy training collection");}
    if run["cnr_format"]!=lorcana_planner::cardnet::record::FORMAT||run["max_plies"]!=3000{fail("source record format/ply budget differs");}
    let games=run["games"].as_u64().unwrap_or(0);if games==0||["games","expected_games","completed","verified_games"].iter().any(|k|summary[*k].as_u64()!=Some(games))||["errors","unfinished","missing_games","verify_failed"].iter().any(|k|summary[*k].as_u64()!=Some(0)){fail("source games or verification are incomplete");}
    if !role_matches(&run["behavior"],64)||!role_matches(&run["teacher"],1024)||run["behavior"]["rng_domain"]==run["teacher"]["rng_domain"]{fail("source behavior/teacher budgets, knowledge or guards differ");}
    let mut a=run["behavior"].clone();let mut b=run["teacher"].clone();for k in ["sims","rng_domain"]{a.as_object_mut().unwrap().remove(k);b.as_object_mut().unwrap().remove(k);}if a!=b{fail("source roles differ beyond search budget and RNG domain");}
    for k in ["checkpoint","behavior","teacher"]{if run[k]!=summary[k]{fail("source run/summary provenance differs");}}
    let checkpoint=&run["checkpoint"];let init=need(init.canonicalize());let header=read_json(&init);let bin=header["bin"].as_str().unwrap_or_else(||fail("G8 header has no sidecar"));if Path::new(bin).file_name().and_then(|s|s.to_str())!=Some(bin){fail("invalid G8 sidecar filename");}
    let encoder=PathBuf::from(checkpoint["encoder"].as_str().unwrap_or_else(||fail("source encoder missing")));let encoder=need(encoder.canonicalize());
    let baseline=json!({"path":init,"header_sha256":need(sha256_file(&init)),"bin_sha256":need(sha256_file(init.with_file_name(bin))),"encoder":encoder,"encoder_sha256":need(sha256_file(&encoder))});
    if PathBuf::from(checkpoint["net"].as_str().unwrap_or("")).canonicalize().ok().as_ref()!=Some(&init)||checkpoint["header_sha256"]!=baseline["header_sha256"]||checkpoint["bin_sha256"]!=baseline["bin_sha256"]||checkpoint["encoder_sha256"]!=baseline["encoder_sha256"]||checkpoint["graph_sha256"]!=net.graph_sha256||checkpoint["tokens_sha256"]!=lorcana_planner::cardnet_pilot::tokens_sha256(){fail("source teacher/student checkpoint differs from protected initialization");}
    let enc=need(lorcana_planner::encode::Encoder::try_load(&encoder));if checkpoint["schema_id"]!=enc.schema_id()||checkpoint["reading"]!=json!({"reader":net.reader.kind(),"residual":if net.reader.kind()=="parts"{Some("on")}else{None}}){fail("source reader/encoder differs from fitting initialization");}
    let tasks_path=PathBuf::from(run["tasks"].as_str().unwrap_or_else(||fail("source tasks path missing")));no_eval(&tasks_path);if run["tasks_sha256"]!=need(sha256_file(&tasks_path)){fail("source immutable tasks changed");}
    let mut ids=BTreeSet::new();let mut task_map=BTreeMap::new();let mut starts:BTreeMap<u64,BTreeSet<u64>>=BTreeMap::new();let mut colors=BTreeSet::new();
    for line in need(std::fs::read_to_string(&tasks_path)).lines().filter(|s|!s.trim().is_empty()){
        let t:Value=need(serde_json::from_str(line));let game=t["game"].as_u64().unwrap_or(u64::MAX);let pair=t["pair"].as_u64().unwrap_or(u64::MAX);let start=t["start"].as_u64().unwrap_or(2);
        if t["format"]!="lorcana-rust-selfplay-tasks/1"||t["deal"]["role"]!="training"||start>1||game!=pair.saturating_mul(2).saturating_add(start)||!ids.insert(game){fail("source tasks have invalid/duplicate/nontraining deal identities");}starts.entry(pair).or_default().insert(start);
        for c in t["deal"]["ink_pairs"].as_array().unwrap_or_else(||fail("source task ink pairs missing")){let c=c.as_str().unwrap_or_else(||fail("invalid source ink pair"));if ["Amber/Sapphire","Amethyst/Emerald","Ruby/Steel"].contains(&c){fail("final held-out color pair in training source");}colors.insert(c.to_string());}
        task_map.insert(game,t);
    }
    if ids.len()!=games as usize||starts.values().any(|s|*s!=BTreeSet::from([0,1]))||colors.len()!=12{fail("source tasks lack all twelve pairs or paired starts");}
    let files=summary["record_files"].as_array().unwrap_or_else(||fail("source CNR manifest missing"));let mut paths=Vec::new();let mut seen=BTreeSet::new();
    for f in files{let p=PathBuf::from(f["path"].as_str().unwrap_or_else(||fail("CNR manifest path missing")));no_eval(&p);let p=need(p.canonicalize());if !p.starts_with(&source)||!seen.insert(p.clone())||f["sha256"]!=need(sha256_file(&p))||f["records"].as_u64().is_none(){fail("invalid/changed/duplicate CNR manifest file");}paths.push(p);}
    if paths.is_empty(){fail("empty source CNR manifest");}
    if aggregate{validate_aggregation(&source,&run,&summary,&task_map);}
    let provenance=json!({"directory":source,"run_sha256":need(sha256_file(&run_path)),"summary_sha256":need(sha256_file(&summary_path)),"tasks":tasks_path,"tasks_sha256":run["tasks_sha256"],"record_files":files,"checkpoint":checkpoint,"behavior":run["behavior"],"teacher":run["teacher"],"aggregation":run["aggregation"]});
    (provenance,baseline,paths,ids,summary)
}

fn main(){
    let(mut init,mut source,mut out)=(PathBuf::new(),PathBuf::new(),PathBuf::new());let mut threads=2usize;let mut seed=96_450_000_000u64;let mut args=std::env::args().skip(1);
    while let Some(a)=args.next(){let v=args.next().unwrap_or_else(||fail("missing option value"));match a.as_str(){"--init"=>init=v.into(),"--source"=>source=v.into(),"--out"=>out=v.into(),"--threads"=>threads=need(v.parse()),"--seed"=>seed=need(v.parse()),_=>fail("expected --init G8.json --source COMPLETED_COLLECTION --out NEWDIR [--threads 2 --seed S]")}}
    if init.as_os_str().is_empty()||source.as_os_str().is_empty()||out.as_os_str().is_empty()||threads==0{fail("missing input/invalid threads");}if out.exists(){fail("refuse to overwrite output");}
    let tokens=CardTokens::builtin();let mut net=need(CardNet::load(&init));need(net.check_tokens(&tokens));let original=net.clone();
    let(provenance,baseline,files,task_games,summary)=source_contract(&source,&init,&net);
    let data=need(Records::load(&files,Some(&Fit{cfg:&net.cfg,tokens:&tokens}),threads));
    if summary["decisions"].as_u64()!=Some(data.len()as u64)||data.files.len()!=files.len(){fail("CNR record totals differ from verified collection");}
    for(p,n)in &data.files{let wanted=summary["record_files"].as_array().unwrap().iter().find(|f|f["path"].as_str()==p.to_str()).unwrap_or_else(||fail("unmanifested CNR file"));if wanted["records"].as_u64()!=Some(*n as u64){fail("CNR per-file count mismatch");}}
    let eval=need(original.evaluator(&tokens));let mut train=Vec::new();let mut validation=Vec::new();let mut keys=BTreeSet::new();let mut counts:BTreeMap<String,usize>=BTreeMap::new();let mut cohort_manifest=Vec::new();
    for index in 0..data.len(){let r=data.get(index);if r.origin!=Origin::SelfPlay||!data.usable[index]||!task_games.contains(&r.game)||!keys.insert((r.game,r.ply)){fail("source has assisted/practice/unusable/unknown/duplicate records");}
        let(_,l)=eval.evaluate(&r.obs,&r.moves);let t=target(&r,probs(&l),index);let dev=split(r.game);let key=format!("{}/{}",if dev{"validation"}else{"training"},t.reason);*counts.entry(key).or_default()+=1;
        cohort_manifest.push(json!({"index":index,"game":r.game,"ply":r.ply,"validation":dev,"correction":t.teacher.is_some(),"reason":t.reason,"payload_sha256":sha256_hex(&lorcana_planner::cardnet::record::encode(&r))}));
        if dev{validation.push(t);}else{train.push(t);}
    }
    let vc:Vec<_>=validation.iter().filter(|t|t.teacher.is_some()).collect();let va:Vec<_>=validation.iter().filter(|t|t.teacher.is_none()).collect();let tc:Vec<_>=train.iter().filter(|t|t.teacher.is_some()).collect();let ta:Vec<_>=train.iter().filter(|t|t.teacher.is_none()).collect();
    if [vc.len(),va.len(),tc.len(),ta.len()].contains(&0){fail("training and development both require nonempty correction/protected-anchor cohorts");}
    need(std::fs::create_dir_all(&out));need(std::fs::write(out.join("CANDIDATE_ONLY"),"Training-development-selected candidate only. Never promote without fresh independent gameplay evidence.\n"));
    let recipe=json!({"format":"lorcana-onpolicy-preserved-actor-plan/1","source":provenance,"baseline":baseline,"split_rule":SPLIT_RULE,"seed":seed,"threads":threads,"steps_maximum":2048,"batch":128,"learning_rate":0.0001,"sampling":"uniform over ALL training-state records with replacement; no correction oversampling",
        "checkpoints":[64,128,256,512,1024,2048],"protected_validation_rule":{"minimum_tie_aware_g8_row_max_agreement":0.99,"maximum_mean_kl_from_g8":0.005,"stop_at_first_breach":true},
        "selection":"Highest positive validation correction row agreement gain over frozen G8 raw baseline among admissible snapshots; ties earliest. Preserve earlier admissible snapshots after a later breach. No CE-based selection.",
        "correction":"Actual STUDENT64 played row outside unique robust TEACHER1024 feature class; class mass>=.5/gap>=.1; original teacher row max in class; .95 teacher+.05 G8 class mixture; uniform identical-feature rows; resulting row maxima must prefer teacher class",
        "elsewhere":"frozen G8 soft row distribution","scope":"all actor/shared parameters except frozen wv,bv; external G8 critic/opening; fresh Adam; no value loss/decay/drop","counts":counts,
        "limits":["Feature-equivalent classes are not guaranteed semantic equivalence.","Development selection and teacher agreement do not establish stronger gameplay.","New training contains no prior gate, branch or EVAL_ONLY artifacts.","No held-out final color pair is trained."]});
    write_json(&out.join("PLAN.json"),&recipe);write_json(&out.join("cohort-manifest.json"),&json!(cohort_manifest));
    let start=json!({"training":{"correction":assess(&net,&tokens,&data,&tc),"protected_anchor":assess(&net,&tokens,&data,&ta)},"validation":{"correction":assess(&net,&tokens,&data,&vc),"protected_anchor":assess(&net,&tokens,&data,&va)}});
    let mut snapshots=Vec::new();let mut best_net=None;let mut best_snapshot=None;let mut best_gain=0.0;let mut adam=Adam::new(&net);let mut rng=Pcg64::from_seed(seed);let mut draws=vec![0u64;128];let mut stop_reason="maximum_steps";
    for step in 1..=2048{rng.integers(train.len()as u64,&mut draws);let batch:Vec<_>=draws.iter().map(|&i|{let t=&train[i as usize];example(data.get(t.index),&t.target)}).collect();let refs:Vec<_>=batch.iter().collect();let(s,mut g)=net.loss_and_grads_threads(&tokens,&refs,0.0,0.0,threads);
        if s.values().iter().any(|x|!x.is_finite())||g.iter().any(|x|!x.is_finite()){fail("nonfinite fit loss/gradient");}update(&mut net,&original,&mut adam,&mut g);if !value_equal(&net,&original){fail("G8 value head changed");}
        if [64,128,256,512,1024,2048].contains(&step){let c=assess(&net,&tokens,&data,&vc);let a=assess(&net,&tokens,&data,&va);let admissible=preserve_ok(a["row_max_agreement"].as_f64().unwrap(),a["kl_from_frozen_g8"].as_f64().unwrap());let gain=c["gain_over_g8_raw"].as_f64().unwrap();
            let snapshot=json!({"step":step,"admissible":admissible,"gain_over_g8_raw":gain,"validation":{"correction":c,"protected_anchor":a}});snapshots.push(snapshot.clone());write_json(&out.join("snapshots.json"),&json!(snapshots));eprintln!("chain_onpolicy_fit step {step}: admissible={admissible} correction gain={gain}");
            if !admissible{stop_reason="first_preservation_breach";break;}if better(gain,best_gain){best_gain=gain;best_net=Some(net.clone());best_snapshot=Some(snapshot);}
        }
    }
    let mut checkpoint=Value::Null;let mut selected_training=Value::Null;
    if let Some(chosen)=best_net{if !value_equal(&chosen,&original){fail("selected value head changed");}let path=out.join("net.json");let step=best_snapshot.as_ref().unwrap()["step"].clone();
        selected_training=json!({"correction":assess(&chosen,&tokens,&data,&tc),"protected_anchor":assess(&chosen,&tokens,&data,&ta)});
        need(chosen.save(&path,vec![("made_by".into(),J::str("chain_onpolicy_fit; development-selected; external frozen G8 critic/opening required")),("recipe".into(),J::from_value(&recipe)),("selected_snapshot".into(),J::from_value(best_snapshot.as_ref().unwrap()))]));
        let reloaded=need(CardNet::load(&path));if chosen.params.iter().zip(&reloaded.params).any(|(a,b)|a.to_bits()!=b.to_bits())||!value_equal(&reloaded,&original){fail("selected save/reload mismatch");}
        checkpoint=json!({"path":path,"header_sha256":need(sha256_file(&path)),"bin_sha256":need(sha256_file(out.join("net.bin"))),"step":step});
    }
    let init_header=read_json(&init);let init_binary=init.with_file_name(init_header["bin"].as_str().unwrap());
    if need(sha256_file(&init))!=baseline["header_sha256"].as_str().unwrap()||need(sha256_file(&init_binary))!=baseline["bin_sha256"].as_str().unwrap(){fail("G8 initialization changed during fit");}
    for f in provenance["record_files"].as_array().unwrap(){let p=Path::new(f["path"].as_str().unwrap());if f["sha256"]!=need(sha256_file(p)){fail("source CNR changed during fit");}}
    let result=json!({"format":"lorcana-onpolicy-preserved-actor-fit/1","complete":true,"exported":!checkpoint.is_null(),"promotion":false,"frozen_value_head_unchanged":true,"external_g8_critic_and_opening_required":true,
        "baseline":baseline,"source":provenance,"split_rule":SPLIT_RULE,"recipe":recipe,"start":start,"selected_snapshot":best_snapshot,"checkpoint":checkpoint,"snapshots":snapshots,"stop_reason":stop_reason,"selected_training":selected_training});
    write_json(&out.join("result.json"),&result);
}

#[cfg(test)]mod tests{
    use super::*;
    use lorcana_planner::cardnet::{MoveObs,MOVE_CARDS,NO_CARD,NO_ENTITY};
    fn sample()->ObsRecord{let m=|x|MoveObs{kind:1,cards:[NO_CARD;MOVE_CARDS],actor:NO_ENTITY,target:NO_ENTITY,nums:vec![x]};ObsRecord{game:42,ply:7,mover:0,legal:2,root_value:0.,z:1.,played:1,origin:Origin::SelfPlay,obs:lorcana_planner::cardnet::obs::Observer::empty(),moves:vec![m(1.),m(2.)],visits:vec![90,10]}}
    #[test]fn split_is_documented_mix64_and_keeps_paired_starts(){for p in 0..10000{assert_eq!(split(2*p),mix64(p)%5==0);assert_eq!(split(2*p),split(2*p+1));}}
    #[test]fn actual_behavior_disagreement_can_exist_despite_good_raw_prior(){let t=target(&sample(),vec![0.6,0.4],0);assert_eq!(t.teacher,Some(vec![0]));assert_eq!(t.baseline_agreement,1.);assert_eq!(t.behavior_agreement,0.);}
    #[test]fn already_correct_student_action_is_rehearsal(){let mut r=sample();r.played=0;let p=vec![0.4,0.6];let t=target(&r,p.clone(),0);assert!(t.teacher.is_none());assert_eq!(t.target,p);}
    #[test]fn alias_class_mass_cannot_fake_a_row_correction(){let mut r=sample();r.moves=vec![r.moves[0].clone();4];r.moves.push(sample().moves[1].clone());r.visits=vec![150,150,150,150,400];r.played=4;r.legal=5;let t=target(&r,vec![0.1,0.1,0.1,0.1,0.6],0);assert!(t.teacher.is_none());assert_eq!(t.reason,"teacher_row_max_outside_winning_class");}
    #[test]fn preservation_checks_ranking_and_kl_and_selection_is_not_ce(){assert!(preserve_ok(0.99,0.005));assert!(!preserve_ok(0.989,0.001));assert!(!preserve_ok(1.,0.006));assert!(!better(0.,0.));assert!(!better(0.1,0.1));assert!(better(0.11,0.1));}
    #[test]fn value_head_is_frozen_while_actor_changes(){let tokens=CardTokens::builtin();let cfg=lorcana_planner::cardnet::model::CardNetConfig::new(lorcana_planner::cardnet::obs::N_SCALARS,tokens.vocabulary.len(),true,7);let mut net=need(CardNet::init_parts(cfg,&tokens));let original=net.clone();let mut adam=Adam::new(&net);let mut g=vec![0.1;net.params.len()];update(&mut net,&original,&mut adam,&mut g);assert!(value_equal(&net,&original));assert!(net.params.iter().zip(&original.params).any(|(a,b)|a.to_bits()!=b.to_bits()));}
    #[test]fn native_role_guard_and_sampling_metadata_must_match(){let mut v=json!({"sims":64,"cpuct":0.75,"fpu":f64::from(0.2f32),"redeal":"known","hidden_worlds":1,"noise":false,"temperature_moves":0,"fast_sims":0,"full_prob":1.0,"mulligan":"value:4,4,32","critic":"same frozen G8 checkpoint","opening":"same frozen G8 checkpoint","rng_domain":"student","guard":{"enabled":true,"version":"certified-winning-turn/2","max_nodes":1024,"max_depth":32}});assert!(role_matches(&v,64));assert!(!role_matches(&v,1024));v["guard"]["enabled"]=json!(false);assert!(!role_matches(&v,64));}
}
