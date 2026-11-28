//! Versioned V6 participant encoding: semantic invariance, role gradients and compatibility.
use std::sync::OnceLock;
use lorcana_engine::*;
use lorcana_planner::az;
use lorcana_planner::cardnet::*;
use lorcana_planner::cardnet::model::*;
use lorcana_planner::cardnet::obs::{Observer,N_SCALARS};
use lorcana_planner::cardnet::record::{self,ObsRecord,Origin};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_pilot::{CardNetPilot,CardWork};
use lorcana_planner::encode::Encoder;
fn tokens()->&'static CardTokens{static T:OnceLock<CardTokens>=OnceLock::new();T.get_or_init(CardTokens::builtin)}
fn enc()->&'static Encoder{static E:OnceLock<Encoder>=OnceLock::new();E.get_or_init(Encoder::v4)}
fn ob()->Observer<'static>{Observer::new(enc(),tokens())}
fn card(n:&str)->u16{db().get(n).unwrap_or_else(||panic!("missing {n}"))}
fn game(hand:&[u16])->Game{let deck=vec![card("Big Nose - Lovesick Poet");30];let mut g=Game::from_setup(db(),[&deck,&deck],[hand,&[]],0);g.test_main(0);g.test_ink(0,10);g}
fn settle(g:&mut Game){for _ in 0..100{if g.is_settled(){return}let m=g.legal().as_slice()[0];g.apply(m);}panic!("did not settle")}
fn mo(g:&Game,mv:Move,v:u8)->MoveObs{let mut out=vec![];ob().moves_of_version(g,g.to_move(),&[mv],v,&mut out);out.pop().unwrap().1}
fn role(m:&MoveObs,e:usize,r:usize)->bool{m.nums[v6_numeric_nums()+e] as u8&(1<<r)!=0}

#[test]fn duo_second_base_dynamic_identity_is_linked_and_legacy_is_unchanged(){
 let mut g=game(&[card("Sulley & Boo - Scare Buddies")]);
 let a=g.test_spawn(0,card("Sulley - Strategic Scarer"),false,false).unwrap();
 let b=g.test_spawn(0,card("Boo - Human Child"),false,false).unwrap();
 let c=g.test_spawn(0,card("Boo - Human Child"),false,false).unwrap();g.test_damage(b,1);g.test_damage(c,2);
 let m1=Move::Play{hand:0,how:How::Duo{a,b}};let m2=Move::Play{hand:0,how:How::Duo{a,b:c}};
 assert!(g.legal().as_slice().contains(&m1)&&g.legal().as_slice().contains(&m2));
 assert_eq!(mo(&g,m1,4),mo(&g,m2,4),"reproduce old missing-second-base collision");
 let x=mo(&g,m1,6);let y=mo(&g,m2,6);assert_ne!(x,y);
 let ix=ob().entity_index(&g,0);assert!(role(&x,ix[b as usize] as usize,2));assert!(!role(&x,ix[c as usize] as usize,2));
 assert!(role(&y,ix[c as usize] as usize,2));assert_eq!(x.nums.len(),move_nums_v6());
}
#[test]fn arbitrary_list_indices_are_removed_but_actual_modes_remain(){
 let g=game(&[]);let observer=ob();let ix=observer.entity_index(&g,0);
 let mut a=az::move_code(&g,0,enc(),Move::Choose(0));a.kind=17;a.ctx=choice::CTX_HAND_DISCARD;a.extra=0;
 let mut b=a;b.extra=1;
 let mut x=observer.move_obs(&a,false);let mut y=observer.move_obs(&b,false);assert_ne!(x,y);
 observer.augment_move_v6(&g,Move::Choose(0),&a,&ix,&mut x);observer.augment_move_v6(&g,Move::Choose(1),&b,&ix,&mut y);assert_eq!(x,y);
 a.ctx=choice::CTX_CHOOSE_ONE;b.ctx=choice::CTX_CHOOSE_ONE;
 let mut x=observer.move_obs(&a,false);let mut y=observer.move_obs(&b,false);
 observer.augment_move_v6(&g,Move::Choose(0),&a,&ix,&mut x);observer.augment_move_v6(&g,Move::Choose(1),&b,&ix,&mut y);assert_ne!(x,y);
}
#[test]fn singers_already_selected_stay_visible_and_next_singer_is_distinct(){
 let mut g=game(&[card("Remember Me")]);
 let mut ss=vec![];for _ in 0..4{ss.push(g.test_spawn(0,card("Sulley - Strategic Scarer"),false,false).unwrap());}
 let m=Move::Play{hand:0,how:How::Together};assert!(g.legal().as_slice().contains(&m));g.apply(m);
 let first=g.legal().as_slice().iter().copied().find(|m|matches!(m,Move::Choose(_))).unwrap();g.apply(first);
 let Move::Choose(s)=first else{unreachable!()};let next=g.legal().as_slice().iter().copied().find(|m|matches!(m,Move::Choose(_))).unwrap();
 let m=mo(&g,next,6);let ix=ob().entity_index(&g,0);assert!(role(&m,ix[s as usize] as usize,4));
 let Move::Choose(n)=next else{unreachable!()};assert!(role(&m,ix[n as usize] as usize,3));assert_ne!(s,n);
}
#[test]fn permission_exerted_and_under_origin_have_explicit_features(){
 let mut g=game(&[]);let item=g.test_spawn(0,card("The Black Cauldron"),false,false).unwrap();g.test_discard(0,card("Big Nose - Lovesick Poet"));
 let first=g.legal().as_slice().iter().copied().find(|m|matches!(m,Move::Activate{slot,..} if *slot==item)).unwrap();g.apply(first);settle(&mut g);g.test_ready(item);
 let last=g.legal().as_slice().iter().copied().filter(|m|matches!(m,Move::Activate{slot,..}if *slot==item)).last().unwrap();g.apply(last);settle(&mut g);
 let play=g.legal().as_slice().iter().copied().find(|m|matches!(m,Move::PlayRule{zone:2,..})).unwrap();let x=mo(&g,play,6);let ix=ob().entity_index(&g,0);assert!(role(&x,ix[item as usize] as usize,0));
 assert_eq!(x.nums[move_nums(false)+9],1.0);
 let mut h=game(&[]);h.test_discard(0,card("Big Nose - Lovesick Poet"));let remember=card("Remember Me");assert!((0..4).any(|a|h.load_play_permission(0,remember,a,None,&[])));
 let play=h.legal().as_slice().iter().copied().find(|m|matches!(m,Move::PlayRule{zone:1,..})).unwrap();let y=mo(&h,play,6);assert_eq!(y.nums[move_nums(false)+11],1.0);
}
fn config(v6:bool)->CardNetConfig{let mut c=CardNetConfig::new(2,tokens().vocabulary.len(),false,991);c.d_tok=3;c.d_card=3;c.d_ent=2;c.d_known=2;c.d_pend=2;c.d_pick=2;c.h1=4;c.h2=3;c.p=3;if v6{c.move_nums=move_nums_v6()}c}
fn entity(d:f32)->Entity{let mut e=Entity{card:0,mine:true,at:NO_ENTITY,under:vec![],dyn_:[0.0;ENTITY_DYN]};e.dyn_[0]=1.0;e.dyn_[6]=d;e}
fn obs()->Obs{Obs{scalars:vec![0.2,0.1],entities:vec![entity(0.1),entity(0.5)],zones:std::array::from_fn(|_|vec![]),known:vec![],pending:vec![],resolving:None,picked:vec![], effects: None }}
fn m()->MoveObs{MoveObs{kind:3,cards:[NO_CARD;MOVE_CARDS],actor:NO_ENTITY,target:NO_ENTITY,nums:vec![0.0;move_nums_v6()]}}
fn small(v6:bool)->CardNet{let mut n=CardNet::init(config(v6),tokens()).unwrap();for name in n.arrays(){for x in n.array_mut(name){*x=0.03;}}n}
#[test]fn role_links_not_numeric_entity_positions_and_inference_match_training(){
 let net=small(true);let mut a=m();let mut b=m();a.nums[v6_numeric_nums()]=4.0;b.nums[v6_numeric_nums()+1]=4.0;let o=obs();
 let ms=[a.clone(),b.clone()];let (vs,ls)=net.forward_batch(tokens(),&[(&o,ms.as_slice())]);let(v,l)=(vs[0],ls[0].clone());assert_ne!(l[0],l[1],"same static cards but differently damaged selected copies");
 let ev=net.evaluator(tokens()).unwrap();let (u,q)=ev.evaluate(&o,&[a.clone(),b.clone()]);assert!((v-u).abs()<1e-5);for(x,y)in l.iter().zip(q){assert!((x-y).abs()<1e-5);}
 let mut perm=o.clone();perm.entities.swap(0,1);a.nums.swap(v6_numeric_nums(),v6_numeric_nums()+1);b.nums.swap(v6_numeric_nums(),v6_numeric_nums()+1);
 let(u,q)=ev.evaluate(&perm,&[a,b]);assert!((u-v).abs()<1e-5);for(x,y)in l.iter().zip(q){assert!((x-y).abs()<1e-5);}
}
#[test]fn all_role_blocks_and_entity_path_have_finite_difference_gradients(){
 let mut net=small(true).cast::<f64>();let o=obs();let mut moves=vec![m()];for r in 0..V6_ROLES{let mut z=m();z.nums[v6_numeric_nums()+(r%2)]=(1u8<<r)as f32;moves.push(z);}
 let ex=Example{obs:o,moves,visits:(1..=9).map(|x|x as f32).collect(),z:0.0,q:0.0};let batch=[&ex];let(_,g)=net.loss_and_grads(tokens(),&batch,0.0,0.0);
 let um=net.layout.range(Layout::index("um").unwrap());let mp=net.cfg.move_parts();let role_start=um.start+mp.roles*net.cfg.p;
 for r in 0..V6_ROLES{assert!(g[role_start+r*net.cfg.d_ent*net.cfg.p..role_start+(r+1)*net.cfg.d_ent*net.cfg.p].iter().any(|x|x.abs()>1e-10));}
 let mut indices:Vec<usize>=(role_start..um.end).collect();indices.extend(net.layout.range(Layout::index("we").unwrap()));
 for i in indices{let old=net.params[i];let eps=1e-6;net.params[i]=old+eps;let up=net.stats(tokens(),&batch,0.0,0.0).policy_loss;net.params[i]=old-eps;let down=net.stats(tokens(),&batch,0.0,0.0).policy_loss;net.params[i]=old;let numeric=(up-down)/(2.0*eps);assert!((numeric-g[i]).abs()<1e-7+numeric.abs()*1e-4,"gradient{i}: {numeric} vs {}",g[i]);}
}
#[test]fn migration_preserves_old_arrays_value_and_actor_target_columns(){
 let old=small(false);let new=old.migrate_moves_v6().unwrap();assert_eq!(new.cfg.moves_version(),6);
 for name in old.arrays(){if *name!="um"{assert_eq!(old.array(name),new.array(name));}}
 let a=old.cfg.move_parts();let b=new.cfg.move_parts();let p=old.cfg.p;let x=old.array("um");let y=new.array("um");assert_eq!(&x[..a.actor*p],&y[..a.actor*p]);
 assert!(y[a.actor*p..b.actor*p].iter().all(|x|*x==0.0));assert_eq!(&x[a.actor*p..],&y[b.actor*p..b.roles*p]);assert!(y[b.roles*p..].iter().all(|x|*x==0.0));
 let mut legacy=m();legacy.nums.truncate(move_nums(false));legacy.actor=0;legacy.target=1;let mut updated=legacy.clone();updated.nums.resize(move_nums_v6(),0.0);
 let (v,l)=old.evaluator(tokens()).unwrap().evaluate(&obs(),&[legacy]);let(u,q)=new.evaluator(tokens()).unwrap().evaluate(&obs(),&[updated]);assert_eq!(v.to_bits(),u.to_bits());assert_eq!(l,q);
}
#[test]fn v6_wire_roundtrip_masks_and_validation_fail_closed(){
 let mut x=m();x.nums[v6_numeric_nums()]=255.0;let r=ObsRecord{game:8,ply:3,mover:0,legal:1,root_value:0.0,z:1.0,played:0,origin:Origin::SelfPlay,obs:obs(),moves:vec![x],visits:vec![5]};let decoded=record::decode(&record::encode(&r)).unwrap();assert_eq!(record::encode(&r),record::encode(&decoded));assert_eq!(decoded.moves[0].nums[v6_numeric_nums()],255.0);
 let mut x=r.moves[0].clone();assert!(check_v6_roles(&x,2).is_ok());x.nums[v6_numeric_nums()+3]=1.0;assert!(check_v6_roles(&x,2).is_err());x.nums[v6_numeric_nums()+3]=0.0;x.nums[v6_numeric_nums()]=256.0;assert!(check_v6_roles(&x,2).is_err());x.nums[v6_numeric_nums()]=1.5;assert!(check_v6_roles(&x,2).is_err());x.nums[v6_numeric_nums()]=f32::NAN;assert!(check_v6_roles(&x,2).is_err());
}
#[test]fn v6_moves_and_observations_are_invariant_to_unknown_redeals(){
 let mut g=game(&[card("Sulley & Boo - Scare Buddies")]);g.test_spawn(0,card("Sulley - Strategic Scarer"),false,false);g.test_spawn(0,card("Boo - Human Child"),false,false);
 let moves=g.legal();let mut a=vec![];ob().moves_of_version(&g,0,moves.as_slice(),6,&mut a);let before=ob().observe(&g,0);
 for seed in 0..8{let h=g.redeal_known_tracked(0,&mut Rng::new(seed));let mut b=vec![];ob().moves_of_version(&h,0,moves.as_slice(),6,&mut b);assert_eq!(a,b);assert_eq!(before,ob().observe(&h,0));}
}
