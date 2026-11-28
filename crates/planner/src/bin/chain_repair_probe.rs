//! Fixed development-case comparison through the actual guarded composed player.
//!
//! Prepare cases before fitting; never choose them from candidate outcomes.
//! Pair labels establish preference within one pair, not a globally optimal move.
//! An outside-pair decision is explicitly untested/neutral, not called wrong.
use std::collections::{BTreeMap,BTreeSet};
use std::fs::File;
use std::io::{BufRead,BufReader,BufWriter,Write};
use std::path::{Path,PathBuf};
use std::time::Instant;

use lorcana_engine::{db,Game,Move,Outcome};
use lorcana_planner::az::{AzConfig,AzPilot,MulliganMode,Redeal};
use lorcana_planner::cardnet::record::{self as cnrecord,ObsRecord};
use lorcana_planner::cardnet_pilot::{self,CardNetPilot,CardWork};
use lorcana_planner::cardnet_train::Records;
use lorcana_planner::net::{sha256_file,sha256_hex};
use lorcana_planner::record;
use lorcana_planner::tasks::mix64;
use lorcana_planner::winning_turn::WinningTurnConfig;
use serde_json::{json,Value};

const CASE_FORMAT:&str="lorcana-repair-development-case/1";
const PREP_FORMAT:&str="lorcana-repair-development-cases/1";
const PROBE_FORMAT:&str="lorcana-repair-development-probe/1";
const CASE_SEED:u64=98_080_000_000;
const LIMIT_PER_KIND:usize=96;
const HELD:[&str;3]=["Amber/Sapphire","Amethyst/Emerald","Ruby/Steel"];
fn fail(s:&str)->!{eprintln!("chain_repair_probe: {s}");std::process::exit(2)}
fn need<T,E:std::fmt::Display>(r:Result<T,E>)->T{r.unwrap_or_else(|e|fail(&e.to_string()))}
fn hash(p:&Path)->String{need(sha256_file(p))}
fn read_json(p:&Path)->Value{need(serde_json::from_slice(&need(std::fs::read(p))))}
fn write_json(p:&Path,v:&Value){need(std::fs::write(p,need(serde_json::to_vec_pretty(v))));}
fn lines(p:&Path)->Vec<Value>{BufReader::new(need(File::open(p))).lines().filter_map(|l|{let l=need(l);(!l.trim().is_empty()).then(||need(serde_json::from_str(&l)))}).collect()}
fn no_eval(p:&Path){let p=need(p.canonicalize());if p.ancestors().any(|p|p.join("EVAL_ONLY").exists()){fail("evaluation-only input refused by development selection tool");}}
fn split(game:u64)->bool{mix64(game/2)%5==0}
fn num(v:&Value,key:&str)->u64{v[key].as_u64().unwrap_or_else(||fail(&format!("invalid {key}")))}
fn key(v:&Value)->(u64,u32){(num(v,"game"),u32::try_from(num(v,"ply")).unwrap_or_else(|_|fail("ply outside u32")))}
fn manifest_path(path:&Path)->PathBuf{PathBuf::from(format!("{}.manifest.json",path.display()))}
fn case_seed(game:u64,ply:u32)->u64{mix64(CASE_SEED^game^u64::from(ply).rotate_left(32))}
fn rank(v:&Value)->u64{let(g,p)=key(v);mix64(CASE_SEED^0x55aa_cc33^g^u64::from(p).rotate_left(27))}
fn index_list(v:&Value)->Vec<usize>{v.as_array().unwrap_or_else(||fail("expected index array")).iter().map(|x|x.as_u64().and_then(|x|usize::try_from(x).ok()).unwrap_or_else(||fail("invalid action index"))).collect()}
fn probs(l:&[f32])->Vec<f64>{let max=l.iter().copied().fold(f32::NEG_INFINITY,f32::max);let mut p:Vec<_>=l.iter().map(|&x|f64::from(x-max).exp()).collect();let z:f64=p.iter().sum();for x in &mut p{*x/=z;}p}
fn pair_score(chosen:usize,winner:usize,loser:usize)->i32{if chosen==winner{1}else if chosen==loser{-1}else{0}}
fn proof_score(chosen:usize,wins:&[usize])->i32{i32::from(wins.contains(&chosen))}
fn selected_cases(labels:Vec<Value>)->Result<Vec<Value>,String>{
    let mut keys=BTreeSet::new();let mut buckets:BTreeMap<(String,String),Vec<Value>>=BTreeMap::new();
    for v in labels{
        let(g,p)=key(&v);if !keys.insert((g,p)){return Err("duplicate label position".into());}
        if !split(g){continue;}
        let kind=v["kind"].as_str().ok_or("label kind absent")?.to_owned();
        if kind!="proof"&&kind!="verified_teacher"{continue;}
        let color=v["ink_pair"].as_str().ok_or("source ink pair absent")?.to_owned();
        if HELD.contains(&color.as_str()){return Err("held-out final pair in development selection source".into());}
        if v["validation"]!=true{return Err("label disagrees with original-deal split".into());}
        let mut v=v;v["format"]=json!(CASE_FORMAT);v["case_id"]=json!(format!("arp28-{g}-{p}"));v["case_seed"]=json!(case_seed(g,p));
        v["usage"]=json!("development checkpoint selection only; not final evaluation or training");
        buckets.entry((kind,color)).or_default().push(v);
    }
    for vs in buckets.values_mut(){vs.sort_by_key(rank);}
    let mut out=Vec::new();
    for kind in ["proof","verified_teacher"]{
        let names:Vec<_>=buckets.keys().filter(|(k,_)|k==kind).cloned().collect();let mut at=0usize;let mut count=0usize;
        loop{
            let mut any=false;
            for name in &names{if count==LIMIT_PER_KIND{break;}if let Some(v)=buckets[name].get(at){out.push(v.clone());count+=1;any=true;}}
            if !any||count==LIMIT_PER_KIND{break;}at+=1;
        }
    }
    out.sort_by_key(|v|key(v));Ok(out)
}
#[derive(Default)]struct Opts{prepare:PathBuf,cases:PathBuf,source:PathBuf,net:PathBuf,g8:PathBuf,encoder:PathBuf,out:PathBuf,resume:bool,seconds:u64,shard:usize,shards:usize}
fn opts()->Opts{
    let mut o=Opts{seconds:1600,shards:1,..Opts::default()};let mut args=std::env::args().skip(1);
    while let Some(a)=args.next(){let mut v=||args.next().unwrap_or_else(||fail("flag needs value"));match a.as_str(){
        "--prepare-cases"=>o.prepare=v().into(),"--cases"=>o.cases=v().into(),"--original-source"=>o.source=v().into(),"--net"=>o.net=v().into(),"--g8"=>o.g8=v().into(),"--encoder"=>o.encoder=v().into(),"--out"=>o.out=v().into(),"--max-seconds"=>o.seconds=need(v().parse()),"--shard-index"=>o.shard=need(v().parse()),"--shards"=>o.shards=need(v().parse()),"--resume"=>o.resume=true,
        "--help"=>{println!("chain_repair_probe --prepare-cases SOURCE_LABELS.jsonl --out CASES.jsonl\nchain_repair_probe --cases CASES.jsonl --original-source ORIGINAL_AGGREGATE --net ACTOR.json --g8 ORIGINAL_G8.json --encoder ENC.json --out NEWDIR [--max-seconds1600 --shard-index0 --shards1 --resume]\nPrepare before fitting. Up to96proof and96verifiedpair positions, original-deal development only, hash-balanced by source ink pair. Evaluate actual64sim guarded player with originalG8 critic/mulligans. Outside-pair choices are untestedneutral. No training, deck mutation, long run, gameplay gate or promotion.");std::process::exit(0)},_=>fail("unknown flag; see --help")}}
    if o.out.as_os_str().is_empty(){fail("--out required");}
    if o.prepare.as_os_str().is_empty()&&[&o.cases,&o.source,&o.net,&o.g8,&o.encoder].iter().any(|p|p.as_os_str().is_empty()){fail("evaluation inputs absent");}
    if o.seconds==0||o.seconds>1600||o.shards==0||o.shard>=o.shards{fail("invalid bounded/shard settings");}o
}
fn prepare(o:&Opts){
    no_eval(&o.prepare);let run_path=o.prepare.parent().unwrap().join("run.json");no_eval(&run_path);let run=read_json(&run_path);
    if run["format"]!="lorcana-cardnet-repair-data/1"||run["training_data"]!=true||run["move_contract"]!="role-participants/6"||run["deck_mutations"]!=false||run["deck_search"]!=false{fail("cases require assembled repair-training labels");}
    if o.out.exists()||manifest_path(&o.out).exists(){fail("refuse to replace fixed development cases");}
    let all=lines(&o.prepare);let pool=all.len();let cases=need(selected_cases(all));if cases.is_empty(){fail("no development proof/pair cases");}
    if let Some(parent)=o.out.parent(){need(std::fs::create_dir_all(parent));}
    let mut out=BufWriter::new(need(File::create(&o.out)));let mut counts:BTreeMap<String,usize>=BTreeMap::new();
    for c in &cases{need(writeln!(out,"{c}"));*counts.entry(format!("{}/{}",c["kind"].as_str().unwrap(),c["ink_pair"].as_str().unwrap())).or_default()+=1;}
    need(out.flush());
    let manifest=json!({"format":PREP_FORMAT,"complete":true,"case_file":need(o.out.canonicalize()),"case_file_sha256":hash(&o.out),"labels_file":need(o.prepare.canonicalize()),"labels_file_sha256":hash(&o.prepare),"source_run":run_path,"source_run_sha256":hash(&run_path),"original_source":run["source_original"],"actor_initialization":run["actor_initialization"],"checkpoint":run["checkpoint"],"case_seed":CASE_SEED,"max_per_kind":LIMIT_PER_KIND,"pool_records":pool,"cases":cases.len(),"counts":counts,"selection":"original-deal development only; round-robin ink-pair buckets ordered by seeded game/ply hash; no fit or candidate outcomes used","scope":"checkpoint-selection development, not final held-out evaluation","deck_mutations":false,"deck_search":false,"training_started":false,"promotion":false});
    write_json(&manifest_path(&o.out),&manifest);println!("{}",json!({"complete":true,"cases":cases.len(),"counts":counts,"case_file_sha256":hash(&o.out)}));
}
fn model_identity(net:&Path,encoder:&Path)->Value{
    no_eval(net);no_eval(encoder);let h=need(lorcana_planner::cardnet::model::read_header(net));let bin=h["bin"].as_str().unwrap_or_else(||fail("model sidecar absent"));
    if Path::new(bin).file_name().and_then(|x|x.to_str())!=Some(bin){fail("model sidecar must be local filename");}
    json!({"path":need(net.canonicalize()),"header_sha256":hash(net),"bin_sha256":hash(&net.with_file_name(bin)),"encoder":need(encoder.canonicalize()),"encoder_sha256":hash(encoder)})
}
fn source_game_files(source:&Path,run:&Value)->Vec<PathBuf>{
    let mut dirs=Vec::new();if let Some(children)=run["aggregation"]["children"].as_array(){for c in children{let p=PathBuf::from(c["directory"].as_str().unwrap());no_eval(&p);if hash(&p.join("run.json"))!=c["run_sha256"]||hash(&p.join("summary.json"))!=c["summary_sha256"]{fail("original child provenance changed");}dirs.push(p);}}else{dirs.push(source.to_path_buf());}
    let mut paths=Vec::new();for dir in dirs{let mut fs:Vec<_>=need(std::fs::read_dir(dir)).map(|e|need(e).path()).filter(|p|p.file_name().and_then(|s|s.to_str()).is_some_and(|s|s.starts_with("games-")&&s.ends_with(".jsonl"))).collect();fs.sort();paths.extend(fs);}paths
}
fn configured(cp:&'static CardNetPilot<'static>,g8:&'static CardNetPilot<'static>,seed:u64)->AzPilot<'static>{
    let cfg=AzConfig{sims:64,cpuct:0.75,fpu:0.2,dirichlet_alpha:1.0,dirichlet_eps:0.0,..AzConfig::default()};let mut p=AzPilot::card(cp,cfg,seed);
    p.noise=false;p.temp_moves=0;p.fast_sims=0;p.full_prob=1.0;p.redeal=Redeal::Known;p.redeals=1;p.mulligan=MulliganMode::VALUE;p.record=false;p.record_all_card_actions=true;p.immediate_win_guard=true;p.winning_turn_config=WinningTurnConfig{max_nodes:1024,max_depth:32};need(p.set_value_card_net(Some(g8)));need(p.set_mulligan_card_net(Some(g8)));p
}
fn raw_diagnostics(p:&[f64],case:&Value)->Value{
    let accepted=index_list(&case["acceptable_rows"]);let li=index_list(&case["legal_index"]);let legal_accepted:Vec<_>=accepted.iter().map(|&r|li[r]).collect();
    let acceptable_mass=legal_accepted.iter().map(|&i|p[i]).sum::<f64>();
    if case["kind"]=="verified_teacher"{let pair=index_list(&case["compared_rows"]);let a=li[pair[0]];let b=li[pair[1]];
        json!({"preferred_pair_conditional_probability":p[a]/(p[a]+p[b]).max(1e-300),"preferred_pair_logodds":p[a].max(1e-300).ln()-p[b].max(1e-300).ln(),"preferred_pair_order":if p[a]>p[b]{1.0}else if p[a]==p[b]{0.5}else{0.0},"preferred_probability":p[a],"other_pair_probability":p[b],"claim_scope":"preference within compared pair only; outside-pair moves untested"})
    }else{json!({"certified_set_probability_mass":acceptable_mass,"claim_scope":"known certified winning roots, not an exhaustive set of all possible winning roots"})}
}
fn evaluate_case(g:&Game,case:&Value,old:&ObsRecord,cp:&'static CardNetPilot<'static>,g8:&'static CardNetPilot<'static>,initial:&'static CardNetPilot<'static>)->Value{
    let me=g.to_move();let store=g.legal();let legal=store.as_slice();let li=index_list(&case["legal_index"]);
    if old.mover!=me||old.legal as usize!=legal.len()||li.len()!=legal.len()||li.iter().copied().collect::<BTreeSet<_>>()!=(0..legal.len()).collect(){fail("case legal/mover alignment changed");}
    let actual=num(case,"actual_played_legal_index")as usize;
    let zero=vec![1u32;legal.len()];let order:Vec<usize>=(0..legal.len()).collect();
    let make_record=|c:&CardNetPilot<'static>,row_order:&[usize]|{let mut d=c.decision(g,me,legal,row_order,&zero,old.root_value);d.ply=old.ply;d.set_played(actual,false);need(cnrecord::decode(&cnrecord::encode(&d.into_record(old.game,old.z))))};
    let expected=make_record(initial,&li);
    if sha256_hex(&cnrecord::encode(&expected))!=case["record_payload_sha256"].as_str().unwrap_or(""){fail("replayed V6 case does not match fixed canonical record");}
    if sha256_hex(&cnrecord::encode(old))!=case["source_cnr_payload_sha256"].as_str().unwrap_or(""){fail("source CNR case hash differs");}
    let own=make_record(cp,&order);let(_,canonical_logits)=cp.eval.evaluate(&own.obs,&own.moves);let canonical_p=probs(&canonical_logits);
    let mut work=CardWork::new();let mut live_logits=Vec::new();cp.evaluate(g,me,Some(legal),&mut work,&mut live_logits);let live_p=probs(&live_logits);
    let seed=num(case,"case_seed");let mut pilot=configured(cp,g8,seed);let selected=pilot.choose(g,me,legal);let original=pilot.last_immediate_win.as_ref().map_or(selected,|p|p.original_pick);
    let accepted=index_list(&case["acceptable_rows"]);let legal_accepted:Vec<_>=accepted.iter().map(|&r|li[r]).collect();
    let(score,original_score,outside,original_outside)=if case["kind"]=="verified_teacher"{let pair=index_list(&case["compared_rows"]);let a=li[pair[0]];let b=li[pair[1]];(pair_score(selected,a,b),pair_score(original,a,b),selected!=a&&selected!=b,original!=a&&original!=b)}else{(proof_score(selected,&legal_accepted),proof_score(original,&legal_accepted),false,false)};
    json!({"format":PROBE_FORMAT,"case_id":case["case_id"],"game":old.game,"ply":old.ply,"mover":me,"ink_pair":case["ink_pair"],"kind":case["kind"],"case_seed":seed,"record_payload_sha256":case["record_payload_sha256"],"source_cnr_payload_sha256":case["source_cnr_payload_sha256"],"legal":legal.len(),"selected_legal_index":selected,"selected_move":format!("{:?}",legal[selected]),"unguarded_legal_index":original,"unguarded_move":format!("{:?}",legal[original]),"acceptable_legal_indices":legal_accepted,"compared_rows":case["compared_rows"],"score":score,"unguarded_score":original_score,"outside_pair_untested_neutral":outside,"unguarded_outside_pair_untested_neutral":original_outside,"canonical_raw":raw_diagnostics(&canonical_p,case),"live_raw":raw_diagnostics(&live_p,case),"guard":pilot.last_immediate_win,"guard_check":pilot.last_winning_turn,"certified_proof_negative_label_claim":false,"gameplay_strength_claim":false})
}
fn summary(rows:&[Value],expected:usize)->Value{
    let mut kinds=serde_json::Map::new();for kind in ["proof","verified_teacher"]{let xs:Vec<_>=rows.iter().filter(|r|r["kind"]==kind).collect();let n=xs.len();let sum: i64=xs.iter().map(|r|r["score"].as_i64().unwrap()).sum();let raw:i64=xs.iter().map(|r|r["unguarded_score"].as_i64().unwrap()).sum();
        let metric=if kind=="proof"{"certified_set_probability_mass"}else{"preferred_pair_conditional_probability"};
        let canonical=xs.iter().map(|r|r["canonical_raw"][metric].as_f64().unwrap()).sum::<f64>();let live=xs.iter().map(|r|r["live_raw"][metric].as_f64().unwrap()).sum::<f64>();
        kinds.insert(kind.into(),json!({"cases":n,"mean_score":if n>0{json!(sum as f64/n as f64)}else{Value::Null},"mean_unguarded_score":if n>0{json!(raw as f64/n as f64)}else{Value::Null},"outside_pair_untested_neutral":xs.iter().filter(|r|r["outside_pair_untested_neutral"]==true).count(),"guard_overrides":xs.iter().filter(|r|r["selected_legal_index"]!=r["unguarded_legal_index"]).count(),"raw_probability_metric":metric,"canonical_raw_probability_mean":if n>0{json!(canonical/n as f64)}else{Value::Null},"live_raw_probability_mean":if n>0{json!(live/n as f64)}else{Value::Null}}));}
    json!({"format":PROBE_FORMAT,"complete":rows.len()==expected,"valid":rows.len()==expected,"expected_cases":expected,"completed_cases":rows.len(),"errors":0,"replay_failures":0,"by_kind":kinds,"mean_score":if rows.is_empty(){Value::Null}else{json!(rows.iter().map(|r|r["score"].as_i64().unwrap()as f64).sum::<f64>()/rows.len()as f64)},"mean_unguarded_score":if rows.is_empty(){Value::Null}else{json!(rows.iter().map(|r|r["unguarded_score"].as_i64().unwrap()as f64).sum::<f64>()/rows.len()as f64)},"score_semantics":"proof:membership in whole certified root set=1 else0; verifiedpair:preferred+1,nonpreferred-1,outsidepair0untested","strength_claim":false,"deck_mutations":false,"deck_search":false,"promotion":false,"automatic_long_run":false})
}
fn evaluate(o:&Opts){
    let started=Instant::now();for p in [&o.cases,&o.source,&o.net,&o.g8,&o.encoder]{no_eval(p);}
    let cm=read_json(&manifest_path(&o.cases));if cm["format"]!=PREP_FORMAT||cm["complete"]!=true||cm["case_file_sha256"]!=hash(&o.cases)||cm["case_seed"]!=CASE_SEED{fail("fixed development case manifest changed");}
    let original=read_json(&o.source.join("run.json"));let original_summary=read_json(&o.source.join("summary.json"));
    if original["training_data"]!=true||original["verify"]!=true||original_summary["valid"]!=true||original["deck_mutations"]!=false||original["deck_search"]!=false||cm["original_source"]["run_sha256"]!=hash(&o.source.join("run.json"))||cm["original_source"]["summary_sha256"]!=hash(&o.source.join("summary.json")){fail("original training source identity differs");}
    let candidate=model_identity(&o.net,&o.encoder);let g8id=model_identity(&o.g8,&o.encoder);
    if g8id["bin_sha256"]!="c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab"||g8id["bin_sha256"]!=original["checkpoint"]["bin_sha256"]{fail("original G8 identity differs");}
    let init_path=PathBuf::from(cm["actor_initialization"]["path"].as_str().or_else(||cm["actor_initialization"]["net"].as_str()).unwrap_or_else(||fail("migrated initialization path absent")));
    let init_id=model_identity(&init_path,&o.encoder);for k in ["header_sha256","bin_sha256"]{if init_id[k]!=cm["actor_initialization"][k]{fail("migrated initial checkpoint changed");}}
    let cp=need(cardnet_pilot::load_static(&o.net,&o.encoder));let g8=need(cardnet_pilot::load_static(&o.g8,&o.encoder));let initial=need(cardnet_pilot::load_static(&init_path,&o.encoder));
    if initial.moves_version()!=6||![4,6].contains(&cp.moves_version()){fail("probe expects V6 initial and oldG8/V6 candidate");}
    let all=lines(&o.cases);let cases:Vec<_>=all.into_iter().enumerate().filter_map(|(i,v)|(i%o.shards==o.shard).then_some(v)).collect();let mut case_map=BTreeMap::new();
    for c in &cases{let(g,p)=key(c);if c["format"]!=CASE_FORMAT||!split(g)||c["case_seed"]!=case_seed(g,p)||case_map.insert((g,p),c.clone()).is_some(){fail("invalid/duplicate/nondevelopment case");}}
    let identities=json!({"candidate":candidate,"g8":g8id,"initialization":init_id,"case_file_sha256":hash(&o.cases),"case_manifest_sha256":hash(&manifest_path(&o.cases)),"original_source_run_sha256":hash(&o.source.join("run.json")),"original_source_summary_sha256":hash(&o.source.join("summary.json")),"shard_index":o.shard,"shards":o.shards,"settings":{"sims":64,"cpuct":0.75,"fpu":f64::from(0.2f32),"known_worlds":1,"noise":false,"temperature_moves":0,"critic":"originalG8","mulligan":"originalG8 value:4,4,32","guard_version":"certified-winning-turn/2","guard_nodes":1024,"guard_depth":32,"per_case_seed":CASE_SEED},"engine":record::engine_identity()});
    let run_path=o.out.join("run.json");let row_path=o.out.join("cases.jsonl");let mut rows=Vec::new();let mut done=BTreeSet::new();
    if o.out.exists(){if !o.resume||!run_path.exists(){fail("refuse to overwrite existing probe output");}let old=read_json(&run_path);if old["identity"]!=identities{fail("resume model/cases/runtime identity changed");}if row_path.exists(){rows=lines(&row_path);for r in &rows{let k=key(r);if !case_map.contains_key(&k)||!done.insert(k){fail("invalid resumed case rows");}
            let c=&case_map[&k];if r["format"]!=PROBE_FORMAT||r["case_id"]!=c["case_id"]||r["case_seed"]!=c["case_seed"]||r["record_payload_sha256"]!=c["record_payload_sha256"]||r["source_cnr_payload_sha256"]!=c["source_cnr_payload_sha256"] {fail("resumed row identity changed");}}}}
    else{need(std::fs::create_dir_all(&o.out));write_json(&run_path,&json!({"format":PROBE_FORMAT,"identity":identities,"expected_cases":cases.len(),"selection_development":true,"training_started":false,"deck_mutations":false,"deck_search":false,"promotion":false,"automatic_long_run":false,"command":std::env::args().collect::<Vec<_>>() }));}
    let mut files=Vec::new();for f in original_summary["record_files"].as_array().unwrap(){let p=PathBuf::from(f["path"].as_str().unwrap());no_eval(&p);if hash(&p)!=f["sha256"]{fail("original CNR changed");}files.push(p);}
    let data=need(Records::load(&files,None,1));let mut records=BTreeMap::new();for i in 0..data.len(){let r=data.get(i);if case_map.contains_key(&(r.game,r.ply)){if records.insert((r.game,r.ply),r).is_some(){fail("duplicate original case CNR");}}}
    if records.len()!=case_map.len(){fail("missing original CNR cases");}
    let mut output=need(std::fs::OpenOptions::new().create(true).append(true).open(&row_path));let db=db();let mut visited=BTreeSet::new();let mut stop=false;
    let game_files=source_game_files(&o.source,&original);let mut game_hashes=Vec::new();
    let expected_game_files=cm["original_source"]["game_files"].as_array().unwrap_or_else(||fail("prepared original game hashes absent"));
    for path in &game_files {let path=need(path.canonicalize());let item=expected_game_files.iter().find(|v|PathBuf::from(v["path"].as_str().unwrap_or("")).canonicalize().ok().as_ref()==Some(&path)).unwrap_or_else(||fail("original game file absent from prepared manifest"));let sha=hash(&path);if item["sha256"]!=sha {fail("original game file changed");}game_hashes.push((path,sha));}
    'files:for path in game_files{for line in BufReader::new(need(File::open(&path))).lines(){let line=need(line);if line.trim().is_empty(){continue;}let parsed=need(record::parse_line(&line));let game=num(&parsed.json,"game");if !case_map.keys().any(|(g,_)|*g==game){continue;}
        let final_state=need(record::replay(db.clone(),&parsed,|ply,before,_,_|{let k=(game,ply as u32);if let Some(c)=case_map.get(&k){if !visited.insert(k){fail("duplicate selected source position");}if done.contains(&k){return;}if started.elapsed().as_secs()>=o.seconds{stop=true;return;}let row=evaluate_case(before,c,&records[&k],cp,g8,initial);need(writeln!(output,"{row}"));need(output.flush());rows.push(row);done.insert(k);eprintln!("chain_repair_probe {}/{} game{game} ply{ply}",done.len(),cases.len());}}));
        let expected=match parsed.winner{Some(w)=>Outcome::Win(w),None=>Outcome::Draw};if final_state.outcome()!=expected||final_state.summary()["turn"].as_u64()!=Some(parsed.turns){fail("original replay outcome/turn differs");}
        if stop{break 'files;}
    }}
    if !stop&&visited.len()!=case_map.len(){fail("selected cases not all found in original replay files");}
    for (name,id) in [(&o.net,&candidate),(&o.g8,&g8id),(&init_path,&init_id)]{let fresh=model_identity(name,&o.encoder);for k in ["header_sha256","bin_sha256","encoder_sha256"]{if fresh[k]!=id[k]{fail("model/encoder changed during probe");}}}
    if hash(&o.cases)!=cm["case_file_sha256"]{fail("case file changed during probe");}
    for (p,h) in &game_hashes{if hash(p)!=*h{fail("source replay file changed during probe");}}
    let mut report=summary(&rows,cases.len());report["identity"]=identities;report["wall_seconds"]=json!(started.elapsed().as_secs_f64());report["stop_reason"]=json!(if stop{"wall_budget_resume_required"}else{"complete"});write_json(&o.out.join("summary.json"),&report);println!("{}",json!({"complete":report["complete"],"completed_cases":rows.len(),"expected_cases":cases.len(),"by_kind":report["by_kind"]}));
}
fn main(){let o=opts();if o.prepare.as_os_str().is_empty(){evaluate(&o)}else{prepare(&o)}}

#[cfg(test)]mod tests{
    use super::*;
    fn l(game:u64,ply:u32,kind:&str,color:&str)->Value{json!({"game":game,"ply":ply,"kind":kind,"ink_pair":color,"validation":split(game)})}
    fn dev_games()->Vec<u64>{(0..10000).filter(|&g|split(g)).take(1000).collect()}
    #[test]fn cases_only_use_original_deal_development(){let mut xs=Vec::new();for g in 0..100{xs.push(l(g,7,"proof","Amber/Amethyst"));}let out=selected_cases(xs).unwrap();assert!(out.iter().all(|v|split(num(v,"game"))));}
    #[test]fn case_selection_is_order_independent_and_balanced(){let gs=dev_games();let mut xs=Vec::new();for(i,&g)in gs.iter().take(200).enumerate(){xs.push(l(g,7,"proof",if i%2==0{"Amber/Amethyst"}else{"Ruby/Sapphire"}));}let a=selected_cases(xs.clone()).unwrap();xs.reverse();let b=selected_cases(xs).unwrap();assert_eq!(a,b);assert_eq!(a.len(),96);assert_eq!(a.iter().filter(|v|v["ink_pair"]=="Amber/Amethyst").count(),48);}
    #[test]fn kind_limits_do_not_depend_on_outcomes(){let gs=dev_games();let mut xs=Vec::new();for &g in gs.iter().take(200){xs.push(l(g,7,"proof","Amber/Amethyst"));xs.push(l(g,8,"verified_teacher","Amber/Amethyst"));}let a=selected_cases(xs).unwrap();assert_eq!(a.len(),192);assert_eq!(a.iter().filter(|v|v["kind"]=="proof").count(),96);}
    #[test]fn duplicate_or_heldout_labels_fail(){let g=dev_games()[0];let v=l(g,7,"proof","Amber/Amethyst");assert!(selected_cases(vec![v.clone(),v]).is_err());assert!(selected_cases(vec![l(g,7,"proof","Ruby/Steel")]).is_err());}
    #[test]fn pair_outside_choice_is_neutral_and_untested(){assert_eq!(pair_score(0,0,1),1);assert_eq!(pair_score(1,0,1),-1);assert_eq!(pair_score(2,0,1),0);}
    #[test]fn every_certified_win_is_accepted(){assert_eq!(proof_score(3,&[1,3]),1);assert_eq!(proof_score(1,&[1,3]),1);assert_eq!(proof_score(2,&[1,3]),0);}
    #[test]fn case_seeds_stable_and_both_starts_share_split(){for p in 0..100{assert_eq!(split(2*p),split(2*p+1));assert_eq!(case_seed(2*p,17),case_seed(2*p,17));assert_ne!(case_seed(2*p,17),case_seed(2*p,18));}}
    #[test]fn incomplete_probe_cannot_report_valid(){let s=summary(&[],2);assert_eq!(s["valid"],false);assert_eq!(s["completed_cases"],0);}
}
