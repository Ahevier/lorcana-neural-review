//! Evaluation-only immediate-winning-quest recognition on real replayed games.
//! Raw network logits only: no search, training, mutation or model adoption.
use std::collections::{HashMap,HashSet};
use std::fs::File;
use std::io::{BufRead,BufReader,BufWriter,Write};
use std::path::PathBuf;
use std::time::Instant;
use lorcana_engine::{db,Game,Move,Outcome,Rng};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_pilot::{self,CardNetPilot,CardWork};
use lorcana_planner::encode::Encoder;
use lorcana_planner::immediate_win::certified_winning_quests;
use lorcana_planner::net::{sha256_file,sha256_hex};
use lorcana_planner::record;
use lorcana_planner::tasks::{mix64,read_tasks,Task};
use serde_json::{json,Value};

fn fail(s:&str)->!{eprintln!("meta_finish_probe: {s}");std::process::exit(2)}
struct Opts{records:Vec<PathBuf>,tasks:Option<PathBuf>,net:PathBuf,candidate:PathBuf,encoder:PathBuf,out:PathBuf,games:usize,seconds:f64,seed:u64,cases:usize}
fn opts()->Opts{
    let mut o=Opts{records:Vec::new(),tasks:None,net:PathBuf::new(),candidate:PathBuf::new(),encoder:PathBuf::new(),out:PathBuf::new(),games:256,seconds:120.0,seed:95890000000,cases:6};let mut args=std::env::args().skip(1);
    while let Some(a)=args.next(){let mut val=||args.next().unwrap_or_else(||fail(&format!("{a} needs a value")));macro_rules! n{($f:ident)=>{o.$f=val().parse().unwrap_or_else(|_|fail(&format!("invalid {a}")))};}
        match a.as_str(){"--records"=>o.records.push(PathBuf::from(val())),"--tasks"=>o.tasks=Some(PathBuf::from(val())),"--net"=>o.net=PathBuf::from(val()),"--candidate-net"=>o.candidate=PathBuf::from(val()),"--encoder"=>o.encoder=PathBuf::from(val()),"--out"=>o.out=PathBuf::from(val()),"--games"=>n!(games),"--seconds"=>n!(seconds),"--seed"=>n!(seed),"--max-cases"=>n!(cases),"--help"=>{println!("meta_finish_probe --records VERIFIED_GAMES.jsonl [--records MORE...] [--tasks TASKS.jsonl] --net G8.json --candidate-net CAND.json --encoder ENC.json --out NEW_DIR [--games 256 --seconds 120 --seed 95890000000 --max-cases 6]");std::process::exit(0)},_=>fail(&format!("unknown argument {a}"))}}
    if o.records.is_empty()||[&o.net,&o.candidate,&o.encoder,&o.out].iter().any(|p|p.as_os_str().is_empty())||o.games==0||!o.seconds.is_finite()||o.seconds<=0.0{fail("required inputs and positive budgets needed");}if o.out.exists(){fail("refusing to overwrite an output directory");}o
}
fn raw(cp:&CardNetPilot,g:&Game,legal:&[Move])->(usize,Value){
    let mut work=CardWork::new();let mut logits=Vec::new();let value=cp.evaluate(g,g.to_move(),Some(legal),&mut work,&mut logits);
    if logits.len()!=legal.len()||logits.iter().any(|v|!v.is_finite()){fail("invalid raw network logits");}
    let mut pick=0;for i in 1..logits.len(){if logits[i]>logits[pick]{pick=i;}}
    let max=logits[pick];let mut probabilities:Vec<f64>=logits.iter().map(|&v|f64::from(v-max).exp()).collect();let total:f64=probabilities.iter().sum();for p in &mut probabilities{*p/=total;}
    (pick,json!({"raw_pick":pick,"raw_move":format!("{:?}",legal[pick]),"raw_label":g.describe(legal[pick]),"raw_policy":probabilities,"raw_value":value,"search_simulations":0,"guard":false}))
}
fn classify(a:bool,b:bool)->&'static str{match(a,b){(false,true)=>"improved_recognition",(true,false)=>"regressed_recognition",(true,true)=>"both_recognise",(false,false)=>"both_miss_quest"}}

fn main(){
    let start=Instant::now();let o=opts();std::fs::create_dir_all(&o.out).unwrap_or_else(|e|fail(&e.to_string()));std::fs::write(o.out.join("EVAL_ONLY"),"Raw winning-quest recognition only; never train or adopt.\n").unwrap();
    let enc=Encoder::try_load(&o.encoder).unwrap_or_else(|e|fail(&e));let tokens=CardTokens::builtin();let baseline=CardNetPilot::load(&o.net,&enc,&tokens).unwrap_or_else(|e|fail(&e));let candidate=CardNetPilot::load(&o.candidate,&enc,&tokens).unwrap_or_else(|e|fail(&e));let db=db();
    let mut tasks=HashMap::<(u64,u8),(Task,Value)>::new();if let Some(path)=&o.tasks{let raw:Vec<Value>=std::fs::read_to_string(path).unwrap_or_else(|e|fail(&e.to_string())).lines().filter(|l|!l.trim().is_empty()).map(|l|serde_json::from_str(l).unwrap_or_else(|e|fail(&e.to_string()))).collect();for(t,v)in read_tasks(path,&db).unwrap_or_else(|e|fail(&e)).into_iter().zip(raw){tasks.insert((t.pair,t.start),(t,v));}}
    let mut positions=BufWriter::new(File::create(o.out.join("positions.jsonl")).unwrap());let mut cases=BufWriter::new(File::create(o.out.join("cases.jsonl")).unwrap());
    let(mut games,mut complete,mut decisions,mut opportunities,mut before_hits,mut after_hits,mut improved,mut regressed,mut exported)=(0usize,0usize,0usize,0usize,0usize,0usize,0usize,0usize,0usize);let mut per_game=Vec::new();let mut seen=HashSet::new();let mut stopped="input_exhausted";
    'files:for file in &o.records{let reader=BufReader::new(File::open(file).unwrap_or_else(|e|fail(&e.to_string())));for(line_number,line)in reader.lines().enumerate(){
        if games>=o.games{stopped="game_budget";break 'files;}if start.elapsed().as_secs_f64()>=o.seconds{stopped="time_budget";break 'files;}
        let line=line.unwrap_or_else(|e|fail(&e.to_string()));if line.trim().is_empty(){continue;}let original:Value=serde_json::from_str(&line).unwrap_or_else(|e|fail(&e.to_string()));
        if original["status"].as_str()!=Some("completed")||original["verified"].as_bool()!=Some(true){fail("only completed verified source games are accepted");}
        let game=original["game"].as_u64().unwrap_or_else(||fail("source game id missing"));if !seen.insert(game){fail("duplicate source game");}let pair=original["pair"].as_u64().unwrap_or_else(||fail("source pair missing"));let which=original["start"].as_u64().filter(|&x|x<2).unwrap_or_else(||fail("source start missing"))as u8;
        let matched=tasks.get(&(pair,which));if let Some((t,_))=matched{if original["seed"].as_u64()!=Some(t.seed)||original["task_game"].as_u64().is_some_and(|g|g!=t.game){fail("source/task identity mismatch");}}
        let mut normalized=original.clone();normalized["format"]=json!(record::FORMAT);normalized["rows"]=json!([]);
        if normalized["opening"].is_null()||normalized["decks"].is_null()||normalized["setup"].is_null(){let(t,_)=matched.unwrap_or_else(||fail("minimal self-play source requires --tasks"));if normalized["opening"].is_null(){normalized["opening"]=json!(t.setup.opening_name());}if normalized["decks"].is_null(){normalized["decks"]=json!(t.decks.iter().map(|d|d.iter().map(|&c|db.cards[c as usize].full_name.clone()).collect::<Vec<_>>()).collect::<Vec<_>>());}if normalized["setup"].is_null(){normalized["setup"]=t.setup.to_json(&db,t.seed);}}
        let parsed=record::parse_line(&normalized.to_string()).unwrap_or_else(|e|fail(&e));let last=record::replay(db.clone(),&parsed,|_,_,_,_|{}).unwrap_or_else(|e|fail(&e));if let Some(w)=parsed.winner{if last.outcome()!=Outcome::Win(w){fail("replay winner mismatch");}}
        let mut g=parsed.setup.deal(db.clone(),&parsed.decks,parsed.seed);games+=1;let(mut opportunities_game,mut before_game,mut after_game)=(0usize,0usize,0usize);let mut game_complete=true;
        for(ply,&observed)in parsed.moves.iter().enumerate(){if start.elapsed().as_secs_f64()>=o.seconds{stopped="time_budget";game_complete=false;break;}
            let legal_store=g.legal();let legal=legal_store.as_slice();let actual=*legal.get(usize::from(observed)).unwrap_or_else(||fail("source move is not legal"));decisions+=1;let winning=certified_winning_quests(&g,g.to_move(),legal);
            if !winning.is_empty(){
                let seed=mix64(o.seed^parsed.seed^(ply as u64).wrapping_mul(0x9e3779b97f4a7c15));let copy=g.redeal_known_tracked(g.to_move(),&mut Rng::new(seed));if copy.legal().as_slice()!=legal{fail("knowledge re-deal changed root legality");}
                let(a,before)=raw(&baseline,&copy,legal);let(b,after)=raw(&candidate,&copy,legal);let ahit=winning.contains(&a);let bhit=winning.contains(&b);opportunities+=1;opportunities_game+=1;before_hits+=usize::from(ahit);after_hits+=usize::from(bhit);before_game+=usize::from(ahit);after_game+=usize::from(bhit);improved+=usize::from(!ahit&&bhit);regressed+=usize::from(ahit&&!bhit);
                let row=json!({"format":"lorcana-meta-finish-recognition/1","scope":"RAW_NETWORK_NO_SEARCH","claim":"immediate_quest_recognition_only","source_file":file,"source_line":line_number+1,"source_line_sha256":sha256_hex(line.as_bytes()),"source_record":normalized,"source_task":matched.map(|(_,v)|v),"game":game,"task_game":matched.map(|(t,_)|t.game).or_else(||original["task_game"].as_u64()),"pair":pair,"ply":ply,"turn":record::python_turn(&g),"mover":g.to_move(),"seed":seed,
                    "baseline":before,"candidate":after,"baseline_bin_sha256":baseline.header["bin_sha256"],"candidate_bin_sha256":candidate.header["bin_sha256"],"recognition_change":classify(ahit,bhit),
                    "certificate":{"kind":"public_immediate_quest","winning_indices":winning,"winning_actions":winning.iter().map(|&i|json!({"index":i,"move":format!("{:?}",legal[i]),"label":g.describe(legal[i])})).collect::<Vec<_>>(),"baseline_hit":ahit,"candidate_hit":bhit,"candidate_selected_certified_win":bhit,"baseline_action_is_end_turn":matches!(legal[a],Move::EndTurn)},
                    "limitations":["Raw logits only; 64-simulation search or a win guard may already recover this finish.","Missing the certified quest does not prove that the baseline action loses or cannot win another way.","No opponent-loss certificate is inferred after a potentially hidden end-turn draw."]});
                writeln!(positions,"{row}").unwrap();if !ahit&&bhit&&exported<o.cases{writeln!(cases,"{row}").unwrap();cases.flush().unwrap();exported+=1;}
            }
            g.apply(actual);
        }
        if game_complete{complete+=1;}per_game.push(json!({"game":game,"complete_scan":game_complete,"opportunities":opportunities_game,"baseline_hits":before_game,"candidate_hits":after_game}));
        if !game_complete{break 'files;}
    }}
    positions.flush().unwrap();cases.flush().unwrap();
    let summary=json!({"format":"lorcana-meta-finish-recognition-summary/1","evaluation_only":true,"scope":"RAW_NETWORK_NO_SEARCH","engine":lorcana_planner::record::engine_identity(),"records":o.records.iter().map(|p|json!({"file":p,"sha256":sha256_file(p).unwrap_or_default()})).collect::<Vec<_>>(),"tasks":o.tasks.as_ref().map(|p|json!({"file":p,"sha256":sha256_file(p).unwrap_or_default()})),
        "baseline":{"header":o.net,"header_sha256":sha256_file(&o.net).unwrap_or_default(),"bin_sha256":baseline.header["bin_sha256"]},"candidate":{"header":o.candidate,"header_sha256":sha256_file(&o.candidate).unwrap_or_default(),"bin_sha256":candidate.header["bin_sha256"]},"encoder_sha256":sha256_file(&o.encoder).unwrap_or_default(),"tokens_sha256":cardnet_pilot::tokens_sha256(),
        "games_replayed":games,"games_completely_scanned":complete,"positions_scanned":decisions,"certified_quest_opportunities":opportunities,"baseline_hits":before_hits,"candidate_hits":after_hits,"improved_recognition":improved,"regressed_recognition":regressed,"exported_cases":exported,"per_game":per_game,"seconds":start.elapsed().as_secs_f64(),"stopped":stopped,"settings":{"games":o.games,"seconds":o.seconds,"seed":o.seed,"max_cases":o.cases,"search_simulations":0,"guard":false},
        "selection_rule":"Scan every position of each verified source game in file order; export the first at most N baseline-miss/candidate-hit positions, with all counts and regressions retained.",
        "limitations":["An exact certificate applies to the selected finishing quest, not to a win-rate difference between entire pilots.","No claim that a different baseline action is losing, including non-quest ability finishes.","Observed counts concern this saved game sample, not an independent population accuracy estimate."]});
    std::fs::write(o.out.join("summary.json"),serde_json::to_vec_pretty(&summary).unwrap()).unwrap();println!("{summary}");
}

#[cfg(test)]mod tests{use super::*;#[test]fn equal_hit_status_never_counts_as_learning(){assert_eq!(classify(true,true),"both_recognise");assert_eq!(classify(false,false),"both_miss_quest");assert_eq!(classify(false,true),"improved_recognition");assert_eq!(classify(true,false),"regressed_recognition");}}
