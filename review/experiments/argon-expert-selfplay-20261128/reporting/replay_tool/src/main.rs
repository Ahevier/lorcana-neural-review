//! Reporting only. Replays saved training games with the exact frozen referee.
use std::{collections::{HashMap,HashSet},io::{BufRead,Write},path::PathBuf};
use lorcana_engine::{db,Game,Move,Outcome,Rng,MAX_SLOTS};
use lorcana_planner::{record::{self,ParsedGame},tasks::{read_tasks,mix64},az::{AzConfig,PilotNet,Search},
 cardnet_pilot::CardNetPilot,cardnet::tokens::CardTokens,encode::Encoder};
use serde_json::{json,Value};

fn frame(g:&Game,ply:usize,viewer:u8)->Value {
 let mut board=Vec::new();
 for slot in 0..MAX_SLOTS as u8 {if let Some(card)=g.card_in(slot){
  let (s,w,l,_,_,_,_)=g.encode_character(slot);
  let (_,ready,dry,damage,_,seq)=g.encode_perm(slot);
  let (under,_)=g.encode_under(slot);
  let name=&g.db.cards[card as usize].full_name;
  board.push(json!({"slot":slot,"display_index":slot,"entity":seq,"name":name,"card":name,
   "type":format!("{:?}",g.db.cards[card as usize].ctype),"cost":g.db.cards[card as usize].cost,"player":g.owner_of(slot),"exerted":!ready,"drying":!dry,"damage":damage,"strength":s,
   "willpower":w,"lore":l,"under_count":under,"at":g.test_at(slot)}));
 }}
 let players:Vec<Value>=(0..2u8).map(|p|json!({"player":p,"lore":g.lore(p),"ink_total":g.ink_total(p),
  "ink_ready":g.ink_ready(p),"hand_count":g.hand_len(p),"deck_count":g.deck_len(p),
  "discard":g.encode_discard(p).iter().map(|&c|g.db.cards[c as usize].full_name.clone()).collect::<Vec<_>>()})).collect();
 let hand:Vec<Value>=g.encode_hand(viewer).iter().map(|&c|json!({"card":g.db.cards[c as usize].full_name,"name":g.db.cards[c as usize].full_name,"cost":g.db.cards[c as usize].cost,"inkable":g.db.cards[c as usize].inkable})).collect();
 json!({"id":format!("frame-{ply}"),"label":format!("Decision {} · turn {}",ply+1,g.encode_turn()),
  "ply":ply,"player":viewer,"active":g.active(),"actor":g.to_move(),"turn":g.encode_turn(),
  "lore":[g.lore(0),g.lore(1)],"ink":[{"total":g.ink_total(0),"ready":g.ink_ready(0)},
   {"total":g.ink_total(1),"ready":g.ink_ready(1)}],"board":board,"hand":hand,"players":players,
  "opponent_hand_count":g.hand_len(1-viewer),"note":"Exact legal replay; opposing hidden hand and deck order are redacted."})
}
fn kind_card(g:&Game,m:Move)->(&'static str,Option<String>){
 let card=|s:u8|g.card_in(s).map(|c|g.db.cards[c as usize].full_name.clone());
 match m {
  Move::Play{hand,..}=>("play",Some(g.db.cards[g.hand_card(g.to_move(),hand) as usize].full_name.clone())),
  Move::PlayRule{zone,index,..}=>("play_rule",g.zone_card(g.to_move(),zone,index).map(|c|g.db.cards[c as usize].full_name.clone())),
  Move::Activate{slot,..}=>("activate",card(slot)),Move::Quest(s)=>("quest",card(s)),
  Move::Challenge{attacker,..}=>("challenge",card(attacker)),Move::Relocate{character,..}=>("relocate",card(character)),
  Move::Ink(h)=>("ink",Some(g.db.cards[g.hand_card(g.to_move(),h) as usize].full_name.clone())),
  Move::InkDiscard(i)=>("ink",g.zone_card(g.to_move(),1,i).map(|c|g.db.cards[c as usize].full_name.clone())),
  Move::Boost(s)=>("boost",card(s)),Move::Choose(_)=>("choose",None),Move::Decline=>("decline",None),
  Move::EndTurn=>("end",None),Move::Mulligan(_)=>("mulligan",None)
 }
}
fn choice(g:&Game,pilot:&CardNetPilot,seed:u64)->Value {
 let me=g.to_move(); let mut rng=Rng::new(seed);
 let root=g.redeal_known_tracked(me,&mut rng);
 let legal=root.legal();let legal=legal.as_slice();
 let mut cfg=AzConfig::default();cfg.sims=64;cfg.cpuct=0.75;cfg.fpu=0.2;cfg.dirichlet_eps=0.;
 let mut search=Search::with_net(PilotNet::Card(pilot),pilot.encoder(),cfg,seed);
 let res=search.run_sims(&root,None,64);
 let mut top=res.visits.iter().map(|(m,n)|json!({"action":root.describe(*m),"label":root.describe(*m),
  "move_index":legal.iter().position(|x|x==m),"visits":n,"share":(*n as f64)/64.})).collect::<Vec<_>>();
 top.sort_by(|a,b|b["visits"].as_u64().cmp(&a["visits"].as_u64()));
 let best=top.first().cloned().unwrap_or(json!({}));
 json!({"action":best["action"],"label":best["label"],"move_index":best["move_index"],
  "visits":best["visits"],"share":best["share"],"value":res.value,"top_moves":top.into_iter().take(6).collect::<Vec<_>>()})
}
fn main(){
 let args:Vec<String>=std::env::args().collect();let get=|flag:&str|args.iter().position(|s|s==flag).and_then(|i|args.get(i+1)).map(PathBuf::from);
 let tasks_path=get("--tasks").expect("--tasks");let records=get("--records").expect("--records");let out=get("--out").expect("--out");
 let requests:HashSet<(u64,usize)>=get("--requests").map(|p|{
  let a:Value=serde_json::from_str(&std::fs::read_to_string(p).unwrap()).unwrap();
  a.as_array().unwrap().iter().take(30).map(|r|(r["game"].as_u64().unwrap(),r["ply"].as_u64().unwrap() as usize)).collect()
 }).unwrap_or_default();
 let db=db();let tasks=read_tasks(&tasks_path,&db).expect("read tasks");let tasks:HashMap<_,_>=tasks.into_iter().map(|t|(t.game,t)).collect();
 let enc=get("--encoder").map(|p|Encoder::try_load(&p).expect("encoder"));let tokens=CardTokens::builtin();
 let baseline=get("--baseline").map(|p|CardNetPilot::load(&p,enc.as_ref().unwrap(),&tokens).expect("baseline"));
 let candidate=get("--candidate").map(|p|CardNetPilot::load(&p,enc.as_ref().unwrap(),&tokens).expect("candidate"));
 let reader=std::io::BufReader::new(std::fs::File::open(records).unwrap());let mut writer=std::io::BufWriter::new(std::fs::File::create(out).unwrap());
 let mut count=0;
 for line in reader.lines(){let line=line.unwrap();if line.trim().is_empty(){continue;}let v:Value=serde_json::from_str(&line).unwrap();
  if count>=64 {break;}let id=v["game"].as_u64().unwrap();let t=tasks.get(&id).expect("source task");
  let names=|k:usize|t.decks[k].iter().map(|&c|db.cards[c as usize].full_name.clone()).collect::<Vec<_>>();
  let moves:Vec<u16>=v["moves"].as_array().unwrap().iter().map(|m|m.as_u64().unwrap() as u16).collect();
  let game=ParsedGame{seed:t.seed,setup:t.setup.clone(),decks:t.decks.clone(),deck_names:[names(0),names(1)],moves,
   winner:v["winner"].as_u64().map(|x|x as u8),status:v["status"].as_str().unwrap().into(),turns:v["turns"].as_u64().unwrap(),
   rows:Vec::new(),schema_id:None,json:v.clone()};
  let mut views=[Vec::new(),Vec::new()];let mut actions=Vec::new();let mut comparisons=Vec::new();
  let finalgame=record::replay(db.clone(),&game,|ply,before,mv,after|{
   if ply==0{for me in 0..2{views[me].push(frame(before,0,me as u8));}}
   for me in 0..2{views[me].push(frame(after,ply+1,me as u8));}
   let (kind,card)=kind_card(before,mv);let who=before.to_move();
   let source_entity=match mv {Move::Challenge{attacker,..}=>Some(before.encode_perm(attacker).5),_=>None};
   let from=if before.usage_clock()==after.usage_clock(){before.usage_history_len()}else{0};
   let mut history=Vec::new();after.usage_rows_from(from,&mut history);
   let events:Vec<Value>=history.iter().map(|r|json!({"kind":r.1,"player":r.2,"slot":r.3})).collect();
   let legal=before.legal();let idx=legal.as_slice().iter().position(|m|*m==mv).unwrap();
   actions.push(json!({"ply":ply,"player":who,"label":before.describe(mv),"kind":kind,"card":card,
    "source_entity":source_entity,"legal_index":idx,"legal_count":legal.len,"before_frame":ply,"after_frame":ply+1,"events":events,
    "same_turn":before.usage_clock()==after.usage_clock()}));
   if requests.contains(&(id,ply)){
    let seed=mix64(id ^ (ply as u64) ^ 0xc01ce97);
    let a=choice(before,baseline.as_ref().expect("baseline for comparisons"),seed);
    let b=choice(before,candidate.as_ref().expect("candidate for comparisons"),seed);
    let mut a2=choice(before,baseline.as_ref().unwrap(),mix64(seed));let mut b2=choice(before,candidate.as_ref().unwrap(),mix64(seed));
    a2["seed"]=json!(mix64(seed));b2["seed"]=json!(mix64(seed));
    comparisons.push(json!({"available":true,"position_ply":ply,"simulations":64,"cpuct":0.75,"fpu":0.2,
     "noise":false,"seed":seed,"baseline":a,"candidate":b,"changed":a["move_index"]!=b["move_index"],
     "repeat":{"baseline":a2,"candidate":b2},"interpretation":"Equal-budget same-position decision comparison. A changed choice is not proof of a better choice or a learned general concept."}));
   }
  }).expect("legal replay");
  let expected=game.winner;let winner=if let Outcome::Win(p)=finalgame.outcome(){Some(p)}else{None};
  assert_eq!(winner,expected,"source replay winner differs");assert_eq!(finalgame.usage_clock() as u64,game.turns,"source replay turn differs");
  let result=json!({"format":"lorcana-concept-raw-replay/1","game":id,"winner":winner,"source":v,
   "engine":record::engine_identity(),"replay_verified":true,"views":views,"actions":actions,"comparisons":comparisons});
  writeln!(writer,"{result}").unwrap();count+=1;
 }
 eprintln!("concept-replay-report: {count} exact legal replays, {} requested positions",requests.len());
}
