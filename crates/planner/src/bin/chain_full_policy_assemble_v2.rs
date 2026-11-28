//! Audit/assembly-only recovery for JSON f64 round-trip validation.
//! Never collect, search, fit or rewrite any frozen producer/shard bytes.
//! No fitting, deck changes, selective-world filters or promotion. See the pinned
//! argon-full-policy DATA_CONTRACT.md. All action alignment uses actual Move
//! identity and explicit V6 row order, never feature aliases.
#![recursion_limit = "256"]
use std::collections::{BTreeMap, BTreeSet};
use std::fs::{File, OpenOptions};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::time::Instant;

use lorcana_engine::{db, Game, Move, Outcome, Rng};
use lorcana_planner::az::{AzConfig, PilotNet, Search};
use lorcana_planner::cardnet::record::{self as cnrecord, ObsRecord, Origin, NO_MOVE};
use lorcana_planner::cardnet::MOVE_CONTRACT_V6;
use lorcana_planner::cardnet_pilot::{self, CardNetPilot};
use lorcana_planner::cardnet_train::Records;
use lorcana_planner::net::{sha256_file, sha256_hex};
use lorcana_planner::record;
use lorcana_planner::tasks::mix64;
use serde_json::{json, Value};

const FORMAT: &str = "lorcana-full-policy-data/1";
const SHARD: &str = "lorcana-full-policy-data-shard/1";
const LABEL: &str = "lorcana-full-policy-label/1";
const G8: &str = "c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab";
const INIT: &str = "d4f76987e6f13de6ce367c686d170a34db01aaf6488036d41773ae53aedb0dc1";
const WORLD_SEED: u64 = 98_310_000_000;
const RECORDS: usize = 30_393;
const GAMES: usize = 288;
const HELD: [&str; 3] = ["Amber/Sapphire", "Amethyst/Emerald", "Ruby/Steel"];
const ORIGINAL_PRODUCER: &str = "2d8e4d16e9776a66ae16337c362e5084b0b81836e385c549a4a66191179e4171";

fn fail(s: &str) -> ! { eprintln!("chain_full_policy_data: {s}"); std::process::exit(2) }
fn need<T, E: std::fmt::Display>(x: Result<T, E>) -> T { x.unwrap_or_else(|e| fail(&e.to_string())) }
fn read(p: &Path) -> Value { need(serde_json::from_slice(&need(std::fs::read(p)))) }
fn hash(p: &Path) -> String { need(sha256_file(p)) }
fn write(p: &Path, v: &Value) { let tmp=p.with_extension("json.tmp"); need(std::fs::write(&tmp,need(serde_json::to_vec_pretty(v)))); need(std::fs::rename(tmp,p)); }
fn rows(p: &Path) -> Vec<Value> { BufReader::new(need(File::open(p))).lines().filter_map(|s| { let s=need(s); (!s.trim().is_empty()).then(||need(serde_json::from_str(&s))) }).collect() }
fn n(v: &Value, k: &str) -> usize { v[k].as_u64().and_then(|x|usize::try_from(x).ok()).unwrap_or_else(||fail(&format!("invalid {k}"))) }
fn key(v: &Value) -> (u64,u32) { (v["game"].as_u64().unwrap_or_else(||fail("missing game")),u32::try_from(n(v,"ply")).unwrap_or_else(|_|fail("invalid ply"))) }
fn indices(v: &Value) -> Vec<usize> { v.as_array().unwrap_or_else(||fail("missing index array")).iter().map(|x|x.as_u64().and_then(|i|usize::try_from(i).ok()).unwrap_or_else(||fail("invalid row index"))).collect() }
fn no_eval(p: &Path) { let p=need(p.canonicalize()); if p.ancestors().any(|a|a.join("EVAL_ONLY").exists()){fail("evaluation-only input refused");} }
fn checked(v: &Value) -> PathBuf { let p=PathBuf::from(v["path"].as_str().unwrap_or_else(||fail("manifest path missing")));no_eval(&p);if hash(&p)!=v["sha256"]{fail("immutable input hash changed");}p }
fn model(path: &Path, encoder: &Path) -> Value {
    no_eval(path);no_eval(encoder);let path=need(path.canonicalize());let encoder=need(encoder.canonicalize());
    let h=need(lorcana_planner::cardnet::model::read_header(&path));let bin=h["bin"].as_str().unwrap_or_else(||fail("checkpoint bin missing"));
    if Path::new(bin).file_name().and_then(|s|s.to_str())!=Some(bin){fail("checkpoint bin must be local filename");}
    let bp=path.with_file_name(bin);no_eval(&bp);json!({"path":path,"net":path,"header_sha256":hash(&path),"bin_sha256":hash(&bp),"encoder":encoder,"encoder_sha256":hash(&encoder)})
}
fn model_path(v: &Value) -> PathBuf { PathBuf::from(v["path"].as_str().or_else(||v["net"].as_str()).unwrap_or_else(||fail("checkpoint path absent"))) }
fn check_model(v: &Value) { let actual=model(&model_path(v),Path::new(v["encoder"].as_str().unwrap_or_else(||fail("checkpoint encoder absent"))));for k in ["header_sha256","bin_sha256","encoder_sha256"]{if actual[k]!=v[k]{fail("source model identity changed");}} }

struct Opts { stage:String,source:PathBuf,out:PathBuf,net:PathBuf,encoder:PathBuf,shard:usize,shards:usize,worlds:usize,sims:usize,seed:u64,workers:usize,seconds:u64,resume:bool,inputs:Vec<PathBuf>,producer:PathBuf,audit_report:PathBuf,allow_roundtrip:bool }
fn opts()->Opts {
    let mut o=Opts{stage:String::new(),source:PathBuf::new(),out:PathBuf::new(),net:PathBuf::new(),encoder:PathBuf::new(),shard:0,shards:16,worlds:4,sims:1024,seed:WORLD_SEED,workers:4,seconds:1500,resume:false,inputs:Vec::new(),producer:PathBuf::new(),audit_report:PathBuf::new(),allow_roundtrip:false};
    let mut it=std::env::args().skip(1);while let Some(a)=it.next(){let mut v=||it.next().unwrap_or_else(||fail("missing flag value"));match a.as_str(){
        "--stage"=>o.stage=v(),"--source"=>o.source=v().into(),"--out"=>o.out=v().into(),"--net"=>o.net=v().into(),"--encoder"=>o.encoder=v().into(),"--shard-index"=>o.shard=need(v().parse()),"--shards"=>o.shards=need(v().parse()),"--worlds"=>o.worlds=need(v().parse()),"--sims"=>o.sims=need(v().parse()),"--world-seed"=>o.seed=need(v().parse()),"--workers"=>o.workers=need(v().parse()),"--budget-seconds"=>o.seconds=need(v().parse()),"--resume"=>o.resume=true,"--shard"=>o.inputs.push(v().into()),
        "--producer"=>o.producer=v().into(),"--audit-report"=>o.audit_report=v().into(),"--allow-json-roundtrip"=>o.allow_roundtrip=true,
        "--help"=>{println!("chain_full_policy_assemble_v2 --stage audit --source R1/data/final --producer ORIGINAL_FROZEN_BINARY --shard DIR [--shard DIR ...all16] --out NEW_AUDIT_DIR\nchain_full_policy_assemble_v2 --stage assemble --source R1/data/final --producer ORIGINAL_FROZEN_BINARY --shard DIR [--shard DIR ...all16] --audit-report AUDIT/report.json --allow-json-roundtrip --out NEW_ASSEMBLY_DIR\nAssembly only after explicit approval of the complete audit; no frozen input is rewritten. Original producer SHA is fixed in source. No collection or search stage is accepted.");std::process::exit(0)},_=>fail(&format!("unknown flag {a}"))}}
    if !["audit","assemble"].contains(&o.stage.as_str())||o.source.as_os_str().is_empty()||o.out.as_os_str().is_empty()||o.producer.as_os_str().is_empty(){fail("audit/assemble stage, source, producer and new output required");}
    if o.shards!=16||o.shard>=16||o.worlds!=4||o.sims!=1024||o.seed!=WORLD_SEED||![1,4].contains(&o.workers)||o.seconds==0||o.seconds>1700{fail("recipe differs from fixed bounded plan");}
    if o.stage=="audit"&&o.allow_roundtrip{fail("audit does not enable tolerance");}o
}
fn recipe(o:&Opts)->Value {json!({"version":"full-known-world-puct/1","teacher":"originalG8 actor/value","worlds":o.worlds,"sims_per_world":o.sims,"world_seed":o.seed,"cpuct":0.75,"fpu":f64::from(0.2f32),"noise":false,"extra_redeal":false,"guard_overwrite_nonproof":false,"forced_exploration":false,"normalization":"normalize each full visit vector, then arithmetic mean in ascending world index","world_filter":"none","target_is_mixture":false,"proof":"retain whole existing certified set","hidden_world_domain":0x8f20_71ce_0000_0000u64,"search_order_domain":0xb683_9ad1_0000_0000u64})}
fn seed(game:u64,ply:u32,world:usize,domain:u64)->u64 {mix64(WORLD_SEED^domain^game.wrapping_mul(0x94d0_49bb_1331_11eb)^u64::from(ply).wrapping_mul(0x9e37_79b9_7f4a_7c15)^(world as u64+1).wrapping_mul(0xd1b5_4a32_d192_ed03))}
fn permutation(xs:&[usize],len:usize)->bool {xs.len()==len&&xs.iter().copied().collect::<BTreeSet<_>>()==(0..len).collect()}

struct Source { run:Value, identity:Value, labels:Vec<Value>, files:Vec<PathBuf>, games:Vec<PathBuf> }
fn source(path:&Path)->Source {
    no_eval(path);let run=read(&path.join("run.json"));let summary=read(&path.join("summary.json"));
    if run["format"]!="lorcana-cardnet-repair-data/1"||run["complete"]!=true||run["training_data"]!=true||run["verify"]!=true||run["policy_updates"]!=0||run["deck_mutations"]!=false||run["deck_search"]!=false||run["move_contract"]!=MOVE_CONTRACT_V6||run["cnr_format"]!=cnrecord::FORMAT||summary["complete"]!=true||summary["valid"]!=true||n(&run,"records")!=RECORDS||n(&run,"games")!=GAMES||n(&summary,"records")!=RECORDS {fail("source is not the original complete verified V6 carrier data");}
    for k in ["errors","unfinished","missing_games","verify_failed"]{if summary[k]!=0{fail("source has incomplete verification");}}
    if run["checkpoint"]["bin_sha256"]!=G8||run["actor_initialization"]["bin_sha256"]!=INIT{fail("source lineage differs from fixed original G8/V6 initialization");}
    for k in ["checkpoint","actor_initialization"]{check_model(&run[k]);}
    if summary["record_files"]!=run["record_files"]||summary["labels_file"]!=run["labels_file"]{fail("source manifests disagree");}
    let files=run["record_files"].as_array().unwrap_or_else(||fail("source records missing")).iter().map(checked).collect();let label_path=checked(&run["labels_file"]);let labels=rows(&label_path);
    if labels.len()!=RECORDS||n(&run["labels_file"],"records")!=RECORDS{fail("source label count differs");}
    let mut seen=BTreeSet::new();for v in &labels{let(g,_)=key(v);if !seen.insert(key(v))||v["format"]!="lorcana-cardnet-semantic-label/1"||v["validation"]!=json!(mix64(g/2)%5==0)||HELD.contains(&v["ink_pair"].as_str().unwrap_or(""))||![Some("proof"),Some("anchor"),Some("verified_teacher")].contains(&v["kind"].as_str()){fail("invalid original source semantic label");}}
    let old=&run["source_original"];let original=PathBuf::from(old["directory"].as_str().unwrap_or_else(||fail("original directory missing")));no_eval(&original);
    if hash(&original.join("run.json"))!=old["run_sha256"]||hash(&original.join("summary.json"))!=old["summary_sha256"]{fail("transitive original metadata changed");}
    let task=Path::new(old["tasks"].as_str().unwrap_or_else(||fail("original task path missing")));no_eval(task);if hash(task)!=old["tasks_sha256"]{fail("original task identities changed");}
    let games=old["game_files"].as_array().unwrap_or_else(||fail("original games missing")).iter().map(checked).collect::<Vec<_>>();
    if games.is_empty(){fail("no original trajectory files");}
    let identity=json!({"directory":need(path.canonicalize()),"run_sha256":hash(&path.join("run.json")),"summary_sha256":hash(&path.join("summary.json")),"labels_file":run["labels_file"],"labels_sha256":hash(&label_path),"record_files":run["record_files"]});
    Source{run,identity,labels,files,games}
}
fn normalized(visits:&[u32])->Result<Vec<f64>,String>{let sum:u64=visits.iter().map(|&v|u64::from(v)).sum();if sum==0{return Err("teacher has no root visits".into());}Ok(visits.iter().map(|&v|f64::from(v)/sum as f64).collect())}
fn mean_policies(xs:&[Vec<f64>])->Result<Vec<f64>,String>{let len=xs.first().ok_or("no worlds")?.len();if len==0||xs.iter().any(|v|v.len()!=len||v.iter().any(|x|!x.is_finite()||*x<0.0)||(v.iter().sum::<f64>()-1.0).abs()>1e-8){return Err("invalid full teacher distributions".into());}let mut out=vec![0.;len];for v in xs{for(i,x)in v.iter().enumerate(){out[i]+=x/xs.len()as f64;}}Ok(out)}
fn map_visits(legal:&[Move],order:&[usize],visits:&[(Move,u32)])->Result<Vec<u32>,String>{
    if !permutation(order,legal.len())||visits.len()!=legal.len(){return Err("incomplete root action set".into());}
    let mut out=Vec::with_capacity(order.len());for &i in order{let xs:Vec<_>=visits.iter().filter(|(mv,_)|*mv==legal[i]).collect();if xs.len()!=1||legal.iter().filter(|&&m|m==legal[i]).count()!=1{return Err("actual Move mapping is missing or nonunique".into());}out.push(xs[0].1);}Ok(out)
}
fn canonical_record(cp:&CardNetPilot,g:&Game,old:&ObsRecord,order:&[usize],actual:usize)->ObsRecord{
    let legal=g.legal();let mut d=cp.decision(g,g.to_move(),legal.as_slice(),order,&vec![1u32;order.len()],old.root_value);d.ply=old.ply;d.set_played(actual,false);need(cnrecord::decode(&cnrecord::encode(&d.into_record(old.game,old.z))))
}
fn validate_record(g:&Game,old:&ObsRecord,label:&Value,initial:&CardNetPilot)->Vec<usize>{
    let l=g.legal();let order=indices(&label["legal_index"]);let actual=n(label,"actual_played_legal_index");
    if old.origin!=Origin::SelfPlay||old.played==NO_MOVE||old.mover!=g.to_move()||old.legal as usize!=l.len||!permutation(&order,l.len)||actual>=l.len||order.get(usize::from(old.played))!=Some(&actual)||sha256_hex(&cnrecord::encode(old))!=label["record_payload_sha256"].as_str().unwrap_or(""){fail("source V6 record/played/legal identity differs");}
    let new=canonical_record(initial,g,old,&order,actual);if cnrecord::encode(&new)!=cnrecord::encode(old){fail("replayed explicit V6 row mapping/payload differs");}order
}
fn teach(g:&Game,old:&ObsRecord,label:&Value,cp:&CardNetPilot,initial:&CardNetPilot,o:&Opts)->Value{
    let order=validate_record(g,old,label,initial);let l=g.legal();let legal=l.as_slice();let mut result=label.clone();result["former_kind"]=label["kind"].clone();result["format"]=json!(LABEL);
    result["legal_moves_debug"]=json!(order.iter().map(|&i|format!("{:?}",legal[i])).collect::<Vec<_>>());
    if label["kind"]=="proof"{let wins=indices(&label["winning_legal_indices"]);let accepted=indices(&label["acceptable_rows"]);let mapped: BTreeSet<_>=accepted.iter().map(|&r|*order.get(r).unwrap_or_else(||fail("proof row out of range"))).collect();if wins.is_empty()||wins.iter().copied().collect::<BTreeSet<_>>()!=mapped||wins.iter().any(|&i|i>=legal.len()){fail("whole proof certificate mapping differs");}result["proof_target_scope"]=json!("Unchanged whole source certified winning set; no certificate is discarded or treated as a losing alternative.");return result;}
    let worlds=lorcana_planner::teacher::parallel(o.worlds,o.workers,|world|{
        let ws=seed(old.game,old.ply,world,0x8f20_71ce_0000_0000);let os=seed(old.game,old.ply,world,0xb683_9ad1_0000_0000);
        let root=g.redeal_known_tracked(g.to_move(),&mut Rng::new(ws));let wl=root.legal();let world_legal=wl.as_slice();
        let world_order:Vec<usize>=order.iter().map(|&i|{let found:Vec<_>=world_legal.iter().enumerate().filter(|(_,m)|**m==legal[i]).map(|(j,_)|j).collect();if found.len()!=1{fail("knowledge redeal changed root legal Move identities");}found[0]}).collect();
        if !permutation(&world_order,world_legal.len()){fail("knowledge redeal root actions are not a full bijection");}
        let actual=n(label,"actual_played_legal_index");let world_actual=world_legal.iter().position(|m|*m==legal[actual]).unwrap();
        let fresh=canonical_record(initial,&root,old,&world_order,world_actual);if fresh.obs!=old.obs||fresh.moves!=old.moves||fresh.played!=old.played{fail("root observation or V6 action features depend on unknown card arrangement");}
        let cfg=AzConfig{sims:o.sims,cpuct:0.75,fpu:0.2,dirichlet_alpha:1.,dirichlet_eps:0.,..AzConfig::default()};
        let mut search=Search::with_net(PilotNet::Card(cp),cp.encoder(),cfg,os);need(search.set_value_card_net(Some(cp)));let sr=search.run(&root,None);
        let visits=need(map_visits(legal,&order,&sr.visits));let p=need(normalized(&visits));let total:u64=visits.iter().map(|&n|u64::from(n)).sum();
        if total!=o.sims as u64-1||!sr.value.is_finite(){fail("teacher root budget/value differs from declared ordinary search");}
        json!({"world":world,"world_seed":ws,"order_seed":os,"root_sims":o.sims,"root_visits":total,"visits":visits,"policy":p,"root_value":sr.value,"world_legal_index":world_order,"knowledge_invariance":true})
    });
    let policies:Vec<Vec<f64>>=worlds.iter().map(|v|v["policy"].as_array().unwrap().iter().map(|x|x.as_f64().unwrap()).collect()).collect();let mean=need(mean_policies(&policies));
    let tops:Vec<usize>=policies.iter().map(|p|p.iter().enumerate().max_by(|a,b|a.1.total_cmp(b.1).then_with(||b.0.cmp(&a.0))).unwrap().0).collect();
    let l1:Vec<f64>=policies.iter().map(|p|p.iter().zip(&mean).map(|(a,b)|(a-b).abs()).sum()).collect();
    result["kind"]=json!("full_teacher");result["target_kind"]=json!("full_legal_visit_distribution");result["teacher_target"]=json!(mean);result["target"]=result["teacher_target"].clone();result["acceptable_rows"]=json!([]);
    result["former_verification"]=label["verification"].clone();result["verification"]=json!({"status":"all_four_fresh_worlds_retained","world_filter":"none","knowledge_invariance_checks":o.worlds,"global_optimality_claim":false});result["teacher_worlds"]=json!(worlds);
    result["teacher_disagreement"]=json!({"top_rows":tops,"distinct_top_rows":tops.iter().copied().collect::<BTreeSet<_>>().len(),"l1_to_mean":l1,"mean_entropy":mean.iter().filter(|&&p|p>0.).map(|p|-p*p.ln()).sum::<f64>()});result
}
fn validate_label(v:&Value,original:&Value,ordinal:usize,recipe:&Value)->Result<(),String>{
    if v["format"]!=LABEL||key(v)!=key(original)||v["source_ordinal"]!=json!(ordinal)||v["record_payload_sha256"]!=original["record_payload_sha256"]||v["former_kind"]!=original["kind"]||v["actual_played_legal_index"]!=original["actual_played_legal_index"]||v["legal_index"]!=original["legal_index"]{return Err("resumed label identity/provenance changed".into());}
    for(k,value)in original.as_object().ok_or("source label is not an object")?{if !["format","kind","target","acceptable_rows","verification","target_kind"].contains(&k.as_str())&&v[k]!=*value{return Err(format!("source field {k} changed"));}}
    if original["kind"]=="proof"{if v["kind"]!="proof"||v["acceptable_rows"]!=original["acceptable_rows"]||v["winning_legal_indices"]!=original["winning_legal_indices"]{return Err("proof set changed".into());}return Ok(());}
    if v["kind"]!="full_teacher"||v["target_kind"]!="full_legal_visit_distribution"||v["former_verification"]!=original["verification"]||v["acceptable_rows"]!=json!([]){return Err("nonproof lacks full teacher target/provenance".into());}
    let len=indices(&original["legal_index"]).len();let worlds=v["teacher_worlds"].as_array().ok_or("missing teacher worlds")?;if worlds.len()!=4{return Err("incomplete world evidence".into());}
    let(g,p)=key(v);let mut policies=Vec::new();for(i,w)in worlds.iter().enumerate(){
        if w["world"]!=json!(i)||w["world_seed"]!=json!(seed(g,p,i,0x8f20_71ce_0000_0000))||w["order_seed"]!=json!(seed(g,p,i,0xb683_9ad1_0000_0000))||w["root_sims"]!=recipe["sims_per_world"]||w["knowledge_invariance"]!=true{return Err("world recipe/seed differs".into());}
        let visits:Vec<u32>=w["visits"].as_array().ok_or("missing full visits")?.iter().map(|x|x.as_u64().and_then(|n|u32::try_from(n).ok()).ok_or("invalid visit count")).collect::<Result<_,_>>()?;
        if visits.len()!=len||visits.iter().map(|&v|u64::from(v)).sum::<u64>()!=1023||w["root_visits"]!=1023{return Err("wrong full root visit budget/width".into());}
        let expected=normalized(&visits)?;let saved:Vec<f64>=w["policy"].as_array().ok_or("missing normalized world policy")?.iter().map(|x|x.as_f64().ok_or("invalid policy scalar")).collect::<Result<_,_>>()?;
        if saved!=expected||!permutation(&indices(&w["world_legal_index"]),len){return Err("world policy/order differs from actual visits".into());}policies.push(expected);
    }
    let target=mean_policies(&policies)?;let saved:Vec<f64>=v["teacher_target"].as_array().ok_or("missing full teacher vector")?.iter().map(|x|x.as_f64().ok_or("invalid teacher scalar")).collect::<Result<_,_>>()?;
    if saved!=target||v["target"]!=v["teacher_target"]{return Err("mean teacher target differs from all four retained worlds".into());}Ok(())
}
fn collect(o:&Opts){
    let started=Instant::now();let s=source(&o.source);let id=model(&o.net,&o.encoder);if id!=s.run["checkpoint"]{fail("supplied teacher differs from original G8 source identity");}
    let initial_path=model_path(&s.run["actor_initialization"]);let cp=need(cardnet_pilot::load_static(&o.net,&o.encoder));let initial=need(cardnet_pilot::load_static(&initial_path,&o.encoder));
    if cp.moves_version()!=4||initial.moves_version()!=6||cp.graph_sha256!=initial.graph_sha256{fail("wrong original/migrated action contract");}
    let recipe=recipe(o);let plan=json!({"format":SHARD,"source_data":s.identity,"source_original":s.run["source_original"],"checkpoint":id,"actor_initialization":s.run["actor_initialization"],"teacher_recipe":recipe,"producer_binary_sha256":hash(&need(std::env::current_exe())),"shard_index":o.shard,"shards":o.shards,"workers":o.workers,"source_records":RECORDS,"assignment":"original CNR/label ordinal modulo16","cnr_format":cnrecord::FORMAT,"move_contract":MOVE_CONTRACT_V6,"engine":record::engine_identity(),"policy_updates":0,"deck_mutations":false,"deck_search":false,"promotion":false});
    if o.out.exists(){if !o.resume||read(&o.out.join("PLAN.json"))!=plan{fail("resume requires identical immutable source/teacher/shard/runtime plan");}}else{need(std::fs::create_dir_all(&o.out));write(&o.out.join("PLAN.json"),&plan);}
    let data=need(Records::load(&s.files,None,1));if data.len()!=RECORDS{fail("source CNR count changed");}
    let mut selected=BTreeMap::new();for(i,label)in s.labels.iter().enumerate(){let r=data.get(i);if key(label)!=(r.game,r.ply)||sha256_hex(&cnrecord::encode(&r))!=label["record_payload_sha256"]{fail("source label/CNR ordinal or payload differs");}if i%o.shards==o.shard{selected.insert(key(label),i);}}
    let path=o.out.join("labels.jsonl");let mut done=BTreeSet::new();let mut counts:BTreeMap<String,usize>=BTreeMap::new();
    if path.exists(){for v in rows(&path){let k=key(&v);let ordinal=*selected.get(&k).unwrap_or_else(||fail("resumed label outside fixed shard"));if !done.insert(k){fail("duplicate resumed label");}need(validate_label(&v,&s.labels[ordinal],ordinal,&recipe));*counts.entry(format!("{}/{}",if v["validation"]==true{"validation"}else{"training"},v["kind"].as_str().unwrap())).or_default()+=1;}}
    let mut writer=need(OpenOptions::new().create(true).append(true).open(&path));let mut seen=BTreeSet::new();let mut games=BTreeSet::new();let database=db();let mut stop=false;
    'files:for game_file in &s.games{for line in BufReader::new(need(File::open(game_file))).lines(){let line=need(line);if line.trim().is_empty(){continue;}let parsed=need(record::parse_line(&line));let game=parsed.json["game"].as_u64().unwrap_or_else(||fail("game identity missing"));if !games.insert(game){fail("duplicate original game");}
        let end=need(record::replay(database.clone(),&parsed,|ply,before,mv,_|{let k=(game,ply as u32);if let Some(&ordinal)=selected.get(&k){if !seen.insert(k){fail("duplicate replayed original record");}if done.contains(&k)||stop{return;}if started.elapsed().as_secs()>=o.seconds{stop=true;return;}
            let old=data.get(ordinal);let label=&s.labels[ordinal];let legal=before.legal();let actual=n(label,"actual_played_legal_index");if legal.as_slice().get(actual)!=Some(&mv)||label["mover"]!=json!(before.to_move())||label["source_game_file"].as_str()!=game_file.to_str(){fail("actual original action/source game differs");}
            let expected=match parsed.winner{Some(w)if w==old.mover=>1.,Some(_)=>-1.,None=>0.};if old.z!=expected{fail("recorded game outcome sign differs");}
            let mut v=teach(before,&old,label,cp,initial,o);v["source_ordinal"]=json!(ordinal);need(validate_label(&v,label,ordinal,&recipe));need(writeln!(writer,"{v}"));need(writer.flush());done.insert(k);*counts.entry(format!("{}/{}",if v["validation"]==true{"validation"}else{"training"},v["kind"].as_str().unwrap())).or_default()+=1;
            if done.len()%16==0{eprintln!("chain_full_policy_data shard{} {}/{}",o.shard,done.len(),selected.len());}
        }}));
        let expected=match parsed.winner{Some(w)=>Outcome::Win(w),None=>Outcome::Draw};if end.outcome()!=expected||end.summary()["turn"].as_u64()!=Some(parsed.turns){fail("original full-game outcome/turn replay changed");}if stop{break 'files;}
    }}
    if !stop&&(seen.len()!=selected.len()||games.len()!=GAMES){fail("source replay did not cover all fixed shard identities/games");}
    let current=source(&o.source);if current.identity!=s.identity||model(&o.net,&o.encoder)!=id{fail("source/teacher changed while labeling");}
    let complete=done.len()==selected.len();let report=json!({"format":SHARD,"complete":complete,"valid":true,"plan_sha256":hash(&o.out.join("PLAN.json")),"source_data":s.identity,"teacher_recipe":recipe,"shard_index":o.shard,"shards":o.shards,"expected_records":selected.len(),"records":done.len(),"counts":counts,"labels_file":{"path":need(path.canonicalize()),"sha256":hash(&path),"records":done.len()},"errors":0,"replay_failures":0,"knowledge_failures":0,"stop_reason":if complete{"complete"}else{"wall_budget_resume_required"},"wall_seconds":started.elapsed().as_secs_f64(),"policy_updates":0,"deck_mutations":false,"deck_search":false,"promotion":false});write(&o.out.join("summary.json"),&report);println!("{report}");
}
#[derive(Default)]struct FloatStats{samples:u64,unequal:u64,f32_unequal:u64,normalized_f32_unequal:u64,max_ulp:u64,max_abs:f64,first:Option<Value>,worst:Option<Value>}
impl FloatStats{
    fn compare(&mut self,saved:f64,expected:f64,where_:Value)->Result<(),String>{
        if !saved.is_finite()||!expected.is_finite(){return Err("nonfinite floating-point evidence".into());}
        self.samples+=1;if saved==expected{return Ok(());}self.unequal+=1;
        let ulp=if saved.is_sign_negative()!=expected.is_sign_negative(){u64::MAX}else{saved.to_bits().abs_diff(expected.to_bits())};let abs=(saved-expected).abs();
        let item=json!({"where":where_,"saved":saved,"recomputed":expected,"saved_bits":format!("{:016x}",saved.to_bits()),"recomputed_bits":format!("{:016x}",expected.to_bits()),"ulp":ulp,"abs_delta":abs,"f32_identical":(saved as f32).to_bits()==(expected as f32).to_bits()});
        if self.first.is_none(){self.first=Some(item.clone());}if ulp>self.max_ulp{self.max_ulp=ulp;self.worst=Some(item);}self.max_abs=self.max_abs.max(abs);if(saved as f32).to_bits()!=(expected as f32).to_bits(){self.f32_unequal+=1;}Ok(())
    }
    fn vector(&mut self,saved:&[f64],expected:&[f64],where_:Value)->Result<(),String>{
        if saved.len()!=expected.len()||saved.iter().any(|x|!x.is_finite()||*x<0.){return Err("floating policy width/nonnegativity differs".into());}
        let a=saved.iter().sum::<f64>();let b=expected.iter().sum::<f64>();if(a-1.).abs()>1e-8||(b-1.).abs()>1e-8{return Err("policy is not normalized".into());}
        for(i,(&x,&y))in saved.iter().zip(expected).enumerate(){self.compare(x,y,json!({"context":where_,"row":i}))?;if((x/a)as f32).to_bits()!=((y/b)as f32).to_bits(){self.normalized_f32_unequal+=1;}}Ok(())
    }
    fn report(&self)->Value{json!({"scalars":self.samples,"unequal_f64":self.unequal,"unequal_f32":self.f32_unequal,"unequal_normalized_f32":self.normalized_f32_unequal,"max_ulp":self.max_ulp,"max_absolute_delta":self.max_abs,"first_difference":self.first,"greatest_ulp_difference":self.worst})}
    fn compatible(&self)->bool{self.max_ulp<=4&&self.f32_unequal==0&&self.normalized_f32_unequal==0}
}
#[derive(Default)]struct Audit{world:FloatStats,target:FloatStats,source:FloatStats,proof:usize,full:usize,worlds:usize}
impl Audit{fn compatible(&self)->bool{self.world.compatible()&&self.target.compatible()&&self.source.compatible()}}
fn numeric_array(v:&Value)->Result<Vec<f64>,String>{v.as_array().ok_or("numeric array missing")?.iter().map(|x|x.as_f64().filter(|x|x.is_finite()).ok_or("nonfinite/non-numeric array scalar".into())).collect()}
fn source_preserved(saved:&Value,original:&Value,stats:&mut FloatStats,context:&Value,path:&str)->Result<(),String>{
    if saved==original{return Ok(());}
    match(saved,original){
        (Value::Number(a),Value::Number(b))if a.is_f64()&&b.is_f64()=>stats.compare(a.as_f64().unwrap(),b.as_f64().unwrap(),json!({"context":context,"source_field":path})),
        (Value::Array(a),Value::Array(b))if a.len()==b.len()=>{for(i,(a,b))in a.iter().zip(b).enumerate(){source_preserved(a,b,stats,context,&format!("{path}[{i}]"))?;}Ok(())},
        (Value::Object(a),Value::Object(b))if a.len()==b.len()=>{for(k,b)in b{source_preserved(a.get(k).ok_or("source object field missing")?,b,stats,context,&format!("{path}.{k}"))?;}Ok(())},
        _=>Err(format!("strict original source field changed: {path}")),
    }
}
fn audit_label(v:&Value,original:&Value,ordinal:usize,recipe:&Value,audit:&mut Audit)->Result<(),String>{
    let context=json!({"game":original["game"],"ply":original["ply"],"ordinal":ordinal});
    if v["format"]!=LABEL||key(v)!=key(original)||v["source_ordinal"]!=json!(ordinal)||v["record_payload_sha256"]!=original["record_payload_sha256"]||v["former_kind"]!=original["kind"]||v["actual_played_legal_index"]!=original["actual_played_legal_index"]||v["legal_index"]!=original["legal_index"]{return Err("label identity/provenance changed".into());}
    for(k,value)in original.as_object().ok_or("source label is not an object")?{if !["format","kind","target","acceptable_rows","verification","target_kind"].contains(&k.as_str()){source_preserved(&v[k],value,&mut audit.source,&context,k)?;}}
    if original["kind"]=="proof"{if v["kind"]!="proof"||v["acceptable_rows"]!=original["acceptable_rows"]||v["winning_legal_indices"]!=original["winning_legal_indices"]{return Err("whole certified proof set changed".into());}audit.proof+=1;return Ok(());}
    if v["kind"]!="full_teacher"||v["target_kind"]!="full_legal_visit_distribution"||v["acceptable_rows"]!=json!([]){return Err("nonproof lacks complete teacher target".into());}
    source_preserved(&v["former_verification"],&original["verification"],&mut audit.source,&context,"former_verification")?;
    let len=indices(&original["legal_index"]).len();let worlds=v["teacher_worlds"].as_array().ok_or("world evidence missing")?;if worlds.len()!=4{return Err("not exactly four worlds".into());}
    let(g,p)=key(v);let mut expected_policies=Vec::new();for(i,w)in worlds.iter().enumerate(){
        if w["world"]!=json!(i)||w["world_seed"]!=json!(seed(g,p,i,0x8f20_71ce_0000_0000))||w["order_seed"]!=json!(seed(g,p,i,0xb683_9ad1_0000_0000))||w["root_sims"]!=recipe["sims_per_world"]||w["knowledge_invariance"]!=true{return Err("fixed world recipe/seed changed".into());}
        let visits:Vec<u32>=w["visits"].as_array().ok_or("visits missing")?.iter().map(|x|x.as_u64().and_then(|x|u32::try_from(x).ok()).ok_or("invalid integer visit")).collect::<Result<_,_>>()?;
        if visits.len()!=len||visits.iter().map(|&x|u64::from(x)).sum::<u64>()!=1023||w["root_visits"]!=1023||!permutation(&indices(&w["world_legal_index"]),len){return Err("integer visit budget/width or exact legal permutation changed".into());}
        let expected=normalized(&visits)?;audit.world.vector(&numeric_array(&w["policy"])?,&expected,json!({"case":context,"world":i}))?;expected_policies.push(expected);audit.worlds+=1;
    }
    let expected=mean_policies(&expected_policies)?;audit.target.vector(&numeric_array(&v["teacher_target"])?,&expected,context.clone())?;
    audit.target.vector(&numeric_array(&v["target"])?,&expected,json!({"case":context,"field":"target_alias"}))?;audit.full+=1;Ok(())
}
fn audit_or_assemble(o:&Opts){
    if o.out.exists(){fail("refuse to overwrite any prior audit/assembly output");}no_eval(&o.producer);if hash(&o.producer)!=ORIGINAL_PRODUCER{fail("original frozen producer path/hash differs");}
    let s=source(&o.source);let recipe=recipe(o);let mut audit=Audit::default();let mut by_ordinal=BTreeMap::new();let mut shards=BTreeSet::new();let mut inputs=Vec::new();let mut common:Option<Value>=None;
    for dir in &o.inputs{no_eval(dir);let plan=read(&dir.join("PLAN.json"));let report=read(&dir.join("summary.json"));let i=n(&plan,"shard_index");
        if plan["format"]!=SHARD||report["format"]!=SHARD||report["complete"]!=true||report["valid"]!=true||report["plan_sha256"]!=hash(&dir.join("PLAN.json"))||plan["source_data"]!=s.identity||plan["teacher_recipe"]!=recipe||plan["producer_binary_sha256"]!=ORIGINAL_PRODUCER||plan["shards"]!=16||i>=16||!shards.insert(i){fail("incomplete/changed/overlapping shard manifest");}
        for k in ["errors","replay_failures","knowledge_failures"]{if report[k]!=0{fail("shard reports verification failure");}}
        let mut base=plan.clone();base.as_object_mut().unwrap().remove("shard_index");if common.as_ref().is_some_and(|v|*v!=base){fail("shards differ beyond ordinal assignment");}common=Some(base);
        let path=checked(&report["labels_file"]);let mut count=0;for line in BufReader::new(need(File::open(&path))).lines(){let raw=need(line);if raw.trim().is_empty(){continue;}let v:Value=need(serde_json::from_str(&raw));let ordinal=n(&v,"source_ordinal");
            if ordinal>=RECORDS||ordinal%16!=i||by_ordinal.contains_key(&ordinal){fail("overlapping/out-of-shard source record ordinal");}
            audit_label(&v,&s.labels[ordinal],ordinal,&recipe,&mut audit).unwrap_or_else(|e|fail(&format!("game{} ply{} ordinal{ordinal}: {e}",v["game"],v["ply"])));if o.stage=="audit"{by_ordinal.insert(ordinal,(String::new(),Value::Null));}else{by_ordinal.insert(ordinal,(raw,v));}count+=1;
        }
        let expected=(0..RECORDS).filter(|x|x%16==i).count();if count!=expected||n(&report,"records")!=expected||n(&report,"expected_records")!=expected{fail("shard does not contain every assigned source row");}
        inputs.push(json!({"directory":need(dir.canonicalize()),"plan_sha256":hash(&dir.join("PLAN.json")),"summary_sha256":hash(&dir.join("summary.json")),"labels_file":report["labels_file"]}));
    }
    if shards.len()!=16||by_ordinal.len()!=RECORDS||audit.proof+audit.full!=RECORDS{fail("all16 complete disjoint shards/30393 records required");}inputs.sort_by(|a,b|a["directory"].as_str().cmp(&b["directory"].as_str()));
    let compatibility=json!({"format":"lorcana-full-policy-json-audit/1","complete":true,"valid":true,"records":RECORDS,"proof_records":audit.proof,"full_teacher_records":audit.full,"worlds":audit.worlds,"source_data":s.identity,"shard_inputs":inputs,"teacher_recipe":recipe,"original_producer":{"path":need(o.producer.canonicalize()),"sha256":ORIGINAL_PRODUCER},"auditor_binary_sha256":hash(&need(std::env::current_exe())),"strict_structural_checks_passed":true,"integer_visits_budgets_and_permutations_intact":true,"world_policy_differences":audit.world.report(),"mean_target_differences":audit.target.report(),"source_float_differences":audit.source.report(),"within_four_ulps_and_identical_f32":audit.compatible(),"rule":"For finite normalized vectors, each serialized scalar is within4ULP of exact integer-visit recomputation, with identical direct and re-normalized f32. Source identifiers, integers, hashes, proof sets and permutations remain strict.","input_rewritten":false,"learning_executed":false});
    if o.stage=="audit"{need(std::fs::create_dir_all(&o.out));write(&o.out.join("report.json"),&compatibility);println!("{compatibility}");return;}
    if !o.allow_roundtrip||o.audit_report.as_os_str().is_empty(){fail("assembly requires explicit --allow-json-roundtrip and complete pinned --audit-report after evidence review");}
    let approved=read(&o.audit_report);for k in ["format","complete","valid","records","proof_records","full_teacher_records","worlds","source_data","shard_inputs","teacher_recipe","original_producer","auditor_binary_sha256","strict_structural_checks_passed","integer_visits_budgets_and_permutations_intact","within_four_ulps_and_identical_f32"]{if approved[k]!=compatibility[k]{fail(&format!("approved numerical audit differs: {k}"));}}
    // Audit diagnostic decimals themselves pass through the same JSON parser.
    // Bind their exact integer/bit-string evidence rather than reintroducing the
    // f64 equality defect while checking a serialization diagnosis.
    for group in ["world_policy_differences","mean_target_differences","source_float_differences"]{
        for k in ["scalars","unequal_f64","unequal_f32","unequal_normalized_f32","max_ulp"]{if approved[group][k]!=compatibility[group][k]{fail("approved numerical audit counts differ");}}
        for sample in ["first_difference","greatest_ulp_difference"]{for k in ["where","saved_bits","recomputed_bits","ulp","f32_identical"]{if approved[group][sample][k]!=compatibility[group][sample][k]{fail("approved numerical audit exact-bit evidence differs");}}}
    }
    if !audit.compatible(){fail("numerical audit does not justify unchanged f32 teacher targets");}
    need(std::fs::create_dir_all(&o.out));let path=o.out.join("labels.jsonl");let mut writer=need(File::create(&path));let mut counts:BTreeMap<String,usize>=BTreeMap::new();for(_,(raw,v))in by_ordinal{need(writeln!(writer,"{raw}"));*counts.entry(format!("{}/{}",if v["validation"]==true{"validation"}else{"training"},v["kind"].as_str().unwrap())).or_default()+=1;}need(writer.flush());
    let labels=json!({"path":need(path.canonicalize()),"sha256":hash(&path),"records":RECORDS});let run=json!({"format":FORMAT,"implementation_version":2,"complete":true,"valid":true,"training_data":true,"verify":true,"records":RECORDS,"decisions":RECORDS,"games":GAMES,"expected_games":GAMES,"completed":GAMES,"verified_games":GAMES,"source_data":s.identity,"source_original":s.run["source_original"],"tasks":s.run["tasks"],"tasks_sha256":s.run["tasks_sha256"],"checkpoint":s.run["checkpoint"],"actor_initialization":s.run["actor_initialization"],"record_files":s.run["record_files"],"labels_file":labels,"teacher_recipe":recipe,"shard_inputs":inputs,"counts":counts,"cnr_format":cnrecord::FORMAT,"move_contract":MOVE_CONTRACT_V6,"move_version":6,"split_rule":"validation iff mix64(game/2)%5==0; original paired starts together","carrier_visits":"Unchanged original carriers; assembled labels preserve each original source JSONL line verbatim.","numerical_audit":{"path":need(o.audit_report.canonicalize()),"sha256":hash(&o.audit_report)},"original_producer":{"path":need(o.producer.canonicalize()),"sha256":ORIGINAL_PRODUCER},"assembler_binary_sha256":hash(&need(std::env::current_exe())),"errors":0,"unfinished":0,"missing_games":0,"verify_failed":0,"replay_failures":0,"knowledge_failures":0,"policy_updates":0,"deck_mutations":false,"deck_search":false,"promotion":false,"automatic_long_run":false});write(&o.out.join("run.json"),&run);write(&o.out.join("summary.json"),&run);println!("{}",json!({"complete":true,"records":RECORDS,"counts":counts,"format":FORMAT}));
}
fn legacy_assemble(o:&Opts){
    if o.out.exists(){fail("assembly output already exists");}let s=source(&o.source);let recipe=recipe(o);let mut by_ordinal=BTreeMap::new();let mut shard_ids=BTreeSet::new();let mut inputs=Vec::new();let mut common:Option<Value>=None;
    for dir in &o.inputs{no_eval(dir);let p=read(&dir.join("PLAN.json"));let report=read(&dir.join("summary.json"));let i=n(&p,"shard_index");if p["format"]!=SHARD||report["format"]!=SHARD||report["complete"]!=true||report["valid"]!=true||report["plan_sha256"]!=hash(&dir.join("PLAN.json"))||p["source_data"]!=s.identity||p["teacher_recipe"]!=recipe||p["producer_binary_sha256"]!=hash(&need(std::env::current_exe()))||p["shards"]!=16||i>=16||!shard_ids.insert(i){fail("incomplete, changed or overlapping full-policy shard");}
        for k in ["errors","replay_failures","knowledge_failures"]{if report[k]!=0{fail("shard reports failed verification");}}
        let mut base=p.clone();base.as_object_mut().unwrap().remove("shard_index");if common.as_ref().is_some_and(|v|*v!=base){fail("shard plans differ beyond assignment");}common=Some(base);
        let path=checked(&report["labels_file"]);let values=rows(&path);let expected=(0..RECORDS).filter(|x|x%16==i).count();if values.len()!=expected||n(&report,"records")!=expected||n(&report,"expected_records")!=expected{fail("shard record count incomplete");}
        for v in values{let ordinal=n(&v,"source_ordinal");if ordinal>=RECORDS||ordinal%16!=i||by_ordinal.contains_key(&ordinal){fail("shard ordinal overlaps or escapes assignment");}need(validate_label(&v,&s.labels[ordinal],ordinal,&recipe));by_ordinal.insert(ordinal,v);}
        inputs.push(json!({"directory":need(dir.canonicalize()),"plan_sha256":hash(&dir.join("PLAN.json")),"summary_sha256":hash(&dir.join("summary.json")),"labels_file":report["labels_file"]}));
    }
    if shard_ids.len()!=16||by_ordinal.len()!=RECORDS{fail("all16 disjoint complete shards and every original record are required");}
    need(std::fs::create_dir_all(&o.out));let path=o.out.join("labels.jsonl");let mut writer=need(File::create(&path));let mut counts:BTreeMap<String,usize>=BTreeMap::new();for(_,v)in by_ordinal{*counts.entry(format!("{}/{}",if v["validation"]==true{"validation"}else{"training"},v["kind"].as_str().unwrap())).or_default()+=1;need(writeln!(writer,"{v}"));}need(writer.flush());
    let labels=json!({"path":need(path.canonicalize()),"sha256":hash(&path),"records":RECORDS});let run=json!({"format":FORMAT,"complete":true,"valid":true,"training_data":true,"verify":true,"records":RECORDS,"decisions":RECORDS,"games":GAMES,"expected_games":GAMES,"completed":GAMES,"verified_games":GAMES,"source_data":s.identity,"source_original":s.run["source_original"],"tasks":s.run["tasks"],"tasks_sha256":s.run["tasks_sha256"],"checkpoint":s.run["checkpoint"],"actor_initialization":s.run["actor_initialization"],"record_files":s.run["record_files"],"labels_file":labels,"teacher_recipe":recipe,"shard_inputs":inputs,"counts":counts,"cnr_format":cnrecord::FORMAT,"move_contract":MOVE_CONTRACT_V6,"move_version":6,"split_rule":"validation iff mix64(game/2)%5==0; original paired starts together","carrier_visits":"Unchanged original carrier records; labels are authoritative, never carrier visits.","errors":0,"unfinished":0,"missing_games":0,"verify_failed":0,"replay_failures":0,"knowledge_failures":0,"policy_updates":0,"deck_mutations":false,"deck_search":false,"promotion":false,"automatic_long_run":false});write(&o.out.join("run.json"),&run);write(&o.out.join("summary.json"),&run);println!("{}",json!({"complete":true,"records":RECORDS,"counts":counts,"format":FORMAT}));
}
fn main(){let o=opts();audit_or_assemble(&o)}

#[cfg(test)]mod tests{
    use super::*;
    #[test]fn four_world_means_keep_disagreement_and_normalize_each_world(){let a=normalized(&[9,1,0]).unwrap();let b=normalized(&[0,0,100]).unwrap();let mean=mean_policies(&[a.clone(),a,b.clone(),b]).unwrap();assert_eq!(mean,vec![0.45,0.05,0.5]);}
    #[test]fn no_empty_nonfinite_or_negative_teacher_vectors(){assert!(normalized(&[0,0]).is_err());assert!(mean_policies(&[]).is_err());assert!(mean_policies(&[vec![f64::NAN,0.]]).is_err());assert!(mean_policies(&[vec![-0.1,1.1]]).is_err());assert!(mean_policies(&[vec![0.2,0.3]]).is_err());}
    #[test]fn exact_moves_map_into_nontrivial_v6_row_order_without_aliases(){let legal=[Move::Quest(2),Move::Quest(7)];let v=[(legal[1],9),(legal[0],4)];assert_eq!(map_visits(&legal,&[1,0],&v).unwrap(),vec![9,4]);assert!(map_visits(&legal,&[1,1],&v).is_err());assert!(map_visits(&legal,&[0,1],&v[..1]).is_err());assert!(map_visits(&legal,&[0,1],&[(legal[0],4),(legal[0],9)]).is_err());}
    #[test]fn ordinal_shards_cover_every_source_record_exactly_once(){let mut seen=BTreeSet::new();for shard in 0..16{for i in(0..RECORDS).filter(|i|i%16==shard){assert!(seen.insert(i));}}assert_eq!(seen.len(),RECORDS);}
    #[test]fn world_domains_are_new_fixed_and_disjoint(){let mut seen=BTreeSet::new();for i in 0..4{assert!(seen.insert(seed(12,7,i,0x8f20_71ce_0000_0000)));assert!(seen.insert(seed(12,7,i,0xb683_9ad1_0000_0000)));}assert_eq!(seed(12,7,0,1),seed(12,7,0,1));assert_ne!(seed(12,7,0,1),seed(12,8,0,1));}
    #[test]fn scoped_workers_keep_world_order_and_identical_arithmetic(){let f=|i|vec![i as f64/4.,1.-i as f64/4.];let a=lorcana_planner::teacher::parallel(4,1,f);let b=lorcana_planner::teacher::parallel(4,4,f);assert_eq!(a,b);assert_eq!(mean_policies(&a),mean_policies(&b));}
    #[test]fn proof_acceptance_is_the_whole_original_set(){let original=json!({"game":12,"ply":7,"kind":"proof","record_payload_sha256":"a","legal_index":[0,1,2],"actual_played_legal_index":2,"acceptable_rows":[1,2],"winning_legal_indices":[1,2]});let mut v=original.clone();v["format"]=json!(LABEL);v["former_kind"]=json!("proof");v["source_ordinal"]=json!(0);assert!(validate_label(&v,&original,0,&Value::Null).is_ok());v["acceptable_rows"]=json!([1]);assert!(validate_label(&v,&original,0,&Value::Null).is_err());}
    #[test]fn json_roundtrip_reproduces_the_exact_comparison_defect_but_keeps_f32_targets(){
        let mut stats=FloatStats::default();for n in 1..1023{let expected=f64::from(n)/1023.;let raw=serde_json::to_string(&json!(expected)).unwrap();let parsed:Value=serde_json::from_str(&raw).unwrap();stats.compare(parsed.as_f64().unwrap(),expected,json!({"n":n})).unwrap();}
        assert!(stats.unequal>0,"this locked serde parser should reproduce the actual assembly defect");assert!(stats.max_ulp<=4);assert_eq!(stats.f32_unequal,0);assert!(stats.compatible());
    }
    #[test]fn serialized_four_world_mean_is_checked_without_changing_its_bytes(){
        let ps=vec![normalized(&[900,120,3]).unwrap(),normalized(&[1,1021,1]).unwrap(),normalized(&[511,510,2]).unwrap(),normalized(&[1,2,1020]).unwrap()];let expected=mean_policies(&ps).unwrap();let raw=serde_json::to_string(&expected).unwrap();let saved:Vec<f64>=serde_json::from_str(&raw).unwrap();let mut stats=FloatStats::default();stats.vector(&saved,&expected,json!({"kind":"mean"})).unwrap();assert!(stats.compatible());assert_eq!(raw,serde_json::to_string(&expected).unwrap());
    }
    #[test]fn substantive_policy_changes_are_not_json_compatibility(){let mut stats=FloatStats::default();stats.vector(&[0.51,0.49],&[0.5,0.5],json!(null)).unwrap();assert!(!stats.compatible());assert!(stats.f32_unequal>0);}
    #[test]fn source_strings_and_integers_remain_exact(){let mut stats=FloatStats::default();assert!(source_preserved(&json!({"hash":"changed"}),&json!({"hash":"original"}),&mut stats,&Value::Null,"source").is_err());assert!(source_preserved(&json!(1022),&json!(1023),&mut stats,&Value::Null,"visits").is_err());}
}
