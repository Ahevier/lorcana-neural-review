//! Generic public effect input/record/model regression tests. Air-only execution.
use std::sync::OnceLock;
use lorcana_planner::cardnet::{*,effects::{self,Effect,Binding,WIDTH},model::*,record::{self,ObsRecord,Origin},tokens::CardTokens};
use lorcana_planner::cardnet_train::{check_record,Fit};
fn tok()->&'static CardTokens { static T:OnceLock<CardTokens>=OnceLock::new();T.get_or_init(||CardTokens::parse(&serde_json::json!({
 "format":"lorcana-card-tokens/1","graph_sha256":"synthetic-effects","vocabulary":["type=Character","test"],
 "cards":[{"id":"c0","label":"same copy","header":[0],"abilities":[[1]]}]
}).to_string()).unwrap()) }
fn net()->CardNet {let mut c=CardNetConfig::new(2,tok().len()+1,false,9182);c.vocab=tok().vocabulary.len();c.d_tok=3;c.d_card=3;c.d_ent=3;c.d_known=2;c.d_pend=2;c.d_pick=2;c.h1=4;c.h2=3;c.p=3;c.n_kinds=2;c.move_nums=1;
 let mut n=CardNet::init(c,tok()).unwrap(); for name in n.arrays(){for x in n.array_mut(name){*x=0.035;}}n}
fn symbol()->String {effects::vocabulary().iter().find(|k| !k.starts_with("numeric:")&&!k.starts_with("family=")&&!k.starts_with("controller:")).unwrap().clone()}
fn effect(entity:u16,amount:f32)->Effect { Effect{family:"floating".into(),mine:Some(true),bindings:vec![Binding{role:"target".into(),card:0,entity}],tokens:vec![symbol()],values:vec![("once".into(),amount)]} }
fn obs()->Obs {let e=Entity{card:0,mine:true,at:NO_ENTITY,under:vec![],dyn_:[0.1;ENTITY_DYN]};Obs{scalars:vec![0.3,0.2],entities:vec![e.clone(),e],zones:Default::default(),known:vec![],pending:vec![],resolving:None,picked:vec![],effects:Some(vec![effect(0,1.0),effect(1,3.0)])}}
fn moves()->Vec<MoveObs>{(0..2).map(|e|MoveObs{kind:0,cards:[NO_CARD;MOVE_CARDS],actor:e,target:NO_ENTITY,nums:vec![0.1]}).collect()}
fn record(o:Obs)->ObsRecord{ObsRecord{game:2,ply:1,mover:0,legal:2,root_value:0.0,z:1.0,played:0,origin:Origin::SelfPlay,obs:o,moves:moves(),visits:vec![3,1]}}
#[test]fn record_preserves_exact_effects_and_legacy_absence(){
 let mut o=obs();o.effects.as_mut().unwrap()[0].values[0].1=65535.0;
 let r=record(o);let bytes=record::encode(&r);let d=record::decode(&bytes).unwrap();assert_eq!(r.obs.effects,d.obs.effects);assert_eq!(record::encode(&d),bytes);
 let mut absent=r.clone();absent.obs.effects=None;let mut empty=r.clone();empty.obs.effects=Some(vec![]);
 assert_ne!(record::encode(&absent),record::encode(&empty));assert_eq!(record::decode(&record::encode(&absent)).unwrap().obs.effects,None);
 let n=net().migrate_public_effects().unwrap();let f=Fit{cfg:&n.cfg,tokens:tok()};assert!(check_record(&r,&f).is_ok());assert!(check_record(&absent,&f).unwrap_err().contains("replay"));assert!(check_record(&empty,&f).is_ok());
}
#[test]fn unknown_meanings_or_false_entity_links_are_rejected(){
 let mut e=effect(0,1.0);e.tokens.push("invented_unknown_fact".into());assert!(effects::features(&e).is_err());
 let mut o=obs();o.effects.as_mut().unwrap()[0].bindings[0].card=1;assert!(effects::validate(o.effects.as_ref().unwrap(),&o.entities,2).is_err());
}
#[test]fn zero_projection_migration_keeps_outputs_and_has_first_step_gradients(){
 let old=net();let new=old.migrate_public_effects().unwrap();let o=obs();let m=moves();
 assert_eq!(old.forward_batch(tok(),&[(&o,&m)]),new.forward_batch(tok(),&[(&o,&m)]));
 for name in old.arrays(){if !["efx","bfx","wfxe","wfxg","wfxc"].contains(name){assert_eq!(old.array(name),new.array(name));}}
 let r=record(o);let (_,g)=new.loss_and_grads(tok(),&[&r],0.0,1.0);
 for name in ["wfxe","wfxg"]{let k=Layout::index(name).unwrap();assert!(g[new.layout.range(k)].iter().any(|x|x.abs()>1e-10),"new projection {name} has no gradient");}
}
#[test]fn target_binding_changes_identical_copy_action_logits_and_inference_matches(){
 let mut n=net().migrate_public_effects().unwrap();n.array_mut("wfxe").fill(0.12);n.array_mut("wfxg").fill(0.07);
 let a=obs();let mut b=a.clone();for e in b.effects.as_mut().unwrap(){e.bindings[0].entity=1-e.bindings[0].entity;}
 let m=moves();let(v,l)=n.forward_batch(tok(),&[(&a,&m),(&b,&m)]);assert_ne!(l[0][0],l[0][1]);assert!((l[0][0]-l[1][1]).abs()<1e-6);
 let ev=n.evaluator(tok()).unwrap();for(i,o)in [&a,&b].into_iter().enumerate(){let(x,y)=ev.evaluate(o,&m);assert!((v[i]-x).abs()<1e-5);for(p,q)in l[i].iter().zip(y){assert!((p-q).abs()<1e-5);}}
}
#[test]fn per_effect_composition_keeps_values_bound_to_their_semantics(){
 let mut n=net().migrate_public_effects().unwrap();for key in ["efx","bfx","wfxc","wfxe","wfxg"]{n.array_mut(key).fill(0.0);}
 let syms:Vec<_>=effects::vocabulary().iter().filter(|k| !k.starts_with("numeric:")&&!k.starts_with("family=")&&!k.starts_with("controller:")).take(2).cloned().collect();assert_eq!(syms.len(),2);
 let ix=|s:&str|effects::vocabulary().binary_search(&s.to_string()).unwrap();
 n.array_mut("efx")[ix(&syms[0])*WIDTH]=1.0;n.array_mut("efx")[ix(&syms[1])*WIDTH]=-1.0;n.array_mut("efx")[ix("numeric:once")*WIDTH]=1.0;
 n.array_mut("wfxg")[0]=1.0;
 let mut a=obs();let es=a.effects.as_mut().unwrap();es[0].tokens=vec![syms[0].clone()];es[0].values=vec![("once".into(),5.0)];es[1].tokens=vec![syms[1].clone()];es[1].values=vec![("once".into(),15.0)];
 let mut b=a.clone();b.effects.as_mut().unwrap()[0].values[0].1=15.0;b.effects.as_mut().unwrap()[1].values[0].1=5.0;
 let m=moves();let(v,_)=n.forward_batch(tok(),&[(&a,&m),(&b,&m)]);assert!((v[0]-v[1]).abs()>1e-8,"semantic/value pairing disappeared during pooling");
}
#[test]fn effect_arrays_and_card_binding_have_finite_difference_gradients(){
 let mut n=net().migrate_public_effects().unwrap();for key in ["efx","bfx","wfxe","wfxg","wfxc"]{n.array_mut(key).fill(0.025);}
 let mut n=n.cast::<f64>();let r=record(obs());let batch=[&r];let(_,g)=n.loss_and_grads(tok(),&batch,0.0,1.0);
 let mut indices=vec![];
 for key in ["bfx","wfxe","wfxg","wfxc"]{indices.extend(n.layout.range(Layout::index(key).unwrap()).step_by(7));}
 let base=n.layout.range(Layout::index("efx").unwrap()).start;for(row,_)in effects::features(&effect(0,1.0)).unwrap(){indices.extend((base+row*WIDTH..base+(row+1)*WIDTH).step_by(7));}
 indices.extend(n.layout.range(Layout::index("wc").unwrap()).step_by(3));
 for i in indices {let x=n.params[i];let e=1e-6;n.params[i]=x+e;let up=n.stats(tok(),&batch,0.0,1.0);n.params[i]=x-e;let dn=n.stats(tok(),&batch,0.0,1.0);n.params[i]=x;let num=((up.policy_loss+up.value_loss)-(dn.policy_loss+dn.value_loss))/(2.0*e);assert!((num-g[i]).abs()<1e-7+num.abs()*1e-4,"gradient{i}: {num} versus {}",g[i]);}
}

#[test]fn production_decision_and_live_observation_share_complete_effects(){
 use lorcana_engine::{db,Game,How,Move,Rng};
 use lorcana_planner::{cardnet::obs::{Observer,N_SCALARS},cardnet_pilot::CardNetPilot,encode::Encoder};
 let db=db();let c=|s:&str|db.get(s).unwrap();let tibbs=c("Sergeant Tibbs - Courageous Cat");let song=c("Next Stop, Olympus");
 let deck=vec![tibbs;4];
 let mut g=Game::from_setup(db.clone(),[&deck,&deck],[&[song],&[]],0);g.test_main(0);g.test_ink(0,2);
 let target=g.test_spawn(0,tibbs,false,false).unwrap();
 let mv=g.legal().as_slice().iter().copied().find(|m|matches!(m,Move::Play{hand:0,how:How::Cast{exerted:false}})).unwrap();g.apply(mv);
 let choose=Move::Choose(target.into());assert!(g.legal().as_slice().contains(&choose));g.apply(choose);
 for _ in 0..100{if g.is_settled(){break;}let mv=g.legal().as_slice()[0];g.apply(mv);}
 assert!(g.is_settled());let tokens=CardTokens::builtin();let encoder=Encoder::v4();let observer=Observer::new(&encoder,&tokens);
 let live=observer.observe(&g,0);assert!(live.effects.as_ref().unwrap().iter().any(|e|e.family=="floating"));
 let mut cfg=CardNetConfig::new(N_SCALARS,tokens.vocabulary.len(),false,17);cfg.d_tok=3;cfg.d_card=3;cfg.d_ent=3;cfg.d_known=2;cfg.d_pend=2;cfg.d_pick=2;cfg.h1=4;cfg.h2=3;cfg.p=3;
 let n=CardNet::init(cfg,&tokens).unwrap();let pilot=CardNetPilot::new(&n,&encoder,&tokens,serde_json::Value::Null).unwrap();
 assert_eq!(pilot.reading()["effect_inputs"],"legacy-control");
 let legal=g.legal();let order:Vec<_>=(0..legal.len as usize).collect();let visits=vec![1;order.len()];
 let mut decision=pilot.decision(&g,0,legal.as_slice(),&order,&visits,0.0);decision.set_played(0,false);
 assert_eq!(decision.obs,live);let record=decision.into_record(73,1.0);
 let saved=record::decode(&record::encode(&record)).unwrap();assert_eq!(saved.obs.effects,live.effects);
 for seed in 0..8{let h=g.redeal_known_tracked(0,&mut Rng::new(seed));assert_eq!(observer.observe(&h,0),live,"private redeal changed public effects");}
}

/// Root invokes this only on the Air with the immutable accepted checkpoint path.
#[test]#[ignore]fn accepted_g8_migration_preserves_outputs_and_new_projection_learns(){
 use lorcana_planner::{cardnet::obs::Observer,encode::Encoder};
 let path=std::env::var("CARDNET_EFFECT_G8").expect("G8 path required");let old=CardNet::load(std::path::Path::new(&path)).unwrap();let new=old.migrate_public_effects().unwrap();
 let tokens=CardTokens::builtin();let encoder=Encoder::v4();let observer=Observer::new(&encoder,&tokens);
 let db=lorcana_engine::db();let c=db.get("Sergeant Tibbs - Courageous Cat").unwrap();let deck=[c;3];let mut g=lorcana_engine::Game::from_setup(db,[&deck,&deck],[&[],&[]],0);g.test_main(0);g.test_spawn(0,c,false,false);g.test_spawn(0,c,false,false);
 let mut o=observer.observe(&g,0);let card=o.entities[0].card;let mut e=effect(0,1.0);e.bindings[0].card=card;let mut f=e.clone();f.bindings[0].entity=1;f.values[0].1=3.0;o.effects=Some(vec![e,f]);
 let legal=g.legal();let mut encoded=vec![];observer.moves_of_version(&g,0,legal.as_slice(),old.cfg.moves_version(),&mut encoded);let moves:Vec<_>=encoded.into_iter().map(|x|x.1).collect();
 let a=old.evaluator(&tokens).unwrap().evaluate(&o,&moves);let b=new.evaluator(&tokens).unwrap().evaluate(&o,&moves);assert_eq!(a,b,"zero projection changed acceptedG8 output");
 let pick=legal.as_slice().iter().position(|m|matches!(m,lorcana_engine::Move::Quest(0))).expect("quest available");
 let mut visits=vec![1;moves.len()];visits[pick]=100;
 let r=ObsRecord{game:9,ply:1,mover:0,legal:moves.len() as u16,root_value:0.0,z:1.0,played:pick as u16,origin:Origin::SelfPlay,obs:o,moves,visits};
 let(_,grads)=new.loss_and_grads(&tokens,&[&r],0.0,1.0);
 for k in ["wfxe","wfxg"]{assert!(grads[new.layout.range(Layout::index(k).unwrap())].iter().any(|x|x.abs()>1e-12),"{k} cannot learn through acceptedG8");}
}
