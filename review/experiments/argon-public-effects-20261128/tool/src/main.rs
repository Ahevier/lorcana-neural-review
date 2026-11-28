//! Public-effects acceptance fixture. Optional --g8 checks migration/parity/gradients without updating weights.
use std::path::PathBuf;
use lorcana_engine::{db, Dur, Game, How, KwGrant, Move, Outcome, Stat};
use lorcana_planner::{cardnet::{obs::Observer, tokens::CardTokens, MOVES_V6}, encode::Encoder};
use lorcana_planner::cardnet::record::{self, ObsRecord, Origin, NO_MOVE};
use serde_json::{json, Value};

fn checked(g: &mut Game, mv: Move, log: &mut Vec<Value>) -> Result<(), String> {
    let legal = g.legal();
    let row = legal.as_slice().iter().position(|&m| m == mv).ok_or_else(|| format!("illegal move {mv:?}"))?;
    log.push(json!({"move":format!("{mv:?}"),"description":g.describe(mv),"legal_index":row,
        "legal_count":legal.len,"actor":g.to_move(),"lore_before":[g.lore(0),g.lore(1)]}));
    g.apply(mv);
    Ok(())
}
fn settle(g: &mut Game, log: &mut Vec<Value>) -> Result<(), String> {
    for _ in 0..128 {
        if g.is_settled() { return Ok(()); }
        let legal = g.legal();
        let mv = *legal.as_slice().first().ok_or("unsettled position has no legal move")?;
        checked(g, mv, log)?;
    }
    Err("did not settle in 128 legal moves".into())
}
fn cast(g: &mut Game, card: u16, target: u8, log: &mut Vec<Value>) -> Result<(), String> {
    if !g.is_settled() || g.outcome() != Outcome::Ongoing { return Err("cast did not start at ongoing main phase".into()); }
    let mv = g.legal().as_slice().iter().copied().find(|m| matches!(m,
        Move::Play { hand, how: How::Cast { exerted:false } } if g.hand_card(0,*hand)==card)).ok_or("Olympus is not legally castable")?;
    checked(g, mv, log)?;
    let pick = Move::Choose(u16::from(target));
    if g.picked_card(pick) != g.card_in(target) { return Err("Olympus did not offer the intended character target".into()); }
    checked(g, pick, log)?;
    settle(g, log)
}
fn run(encoder: PathBuf, g8: Option<PathBuf>, report: &mut Value) -> Result<(), String> {
    let db = db();
    let find = |name: &str| db.cards.iter().position(|c|c.full_name==name).map(|i|i as u16).ok_or_else(||format!("missing {name}"));
    let olympus = find("Next Stop, Olympus")?;
    let goofy = find("Sergeant Tibbs - Courageous Cat")?;
    // A fixed tiny deck keeps the constructed fixture away from deck exhaustion. It is not
    // represented as a complete tournament deck or a replay of a completed game.
    let deck = [goofy, goofy];
    let hand = [olympus;3];
    let mut base = Game::from_setup(db.clone(), [&deck,&deck], [&hand,&[]], 0);
    base.test_main(0);
    base.test_ink(0,6);
    base.test_lore(0,18);
    let a = base.test_spawn(0,goofy,false,false).ok_or("no slot A")?;
    let b = base.test_spawn(0,goofy,false,false).ok_or("no slot B")?;
    let d = base.test_spawn(1,goofy,true,false).ok_or("no defender slot")?;
    let enc = Encoder::try_load_with_db(&encoder,db.clone())?;
    let tokens = CardTokens::builtin();
    let observer = Observer::new(&enc,&tokens);
    if observer.card_ix(olympus)==u16::MAX || observer.card_ix(goofy)==u16::MAX { return Err("fixture card lacks CardNet token row".into()); }
    report["fixture"] = json!({"kind":"constructed_rules_fixture","completed_game":false,
        "claims_tournament_deck_legality":false,"encoder":encoder,"card_ids":{"olympus":db.cards[olympus as usize].id,"goofy":db.cards[goofy as usize].id},
        "own_board":[{"slot":a,"card":"Sergeant Tibbs - Courageous Cat","type":"Character","ready":true,"dry":true},
                     {"slot":b,"card":"Sergeant Tibbs - Courageous Cat","type":"Character","ready":true,"dry":true}],
        "opponent_board":[{"slot":d,"card":"Sergeant Tibbs - Courageous Cat","type":"Character","ready":false,"dry":true}],
        "own_lore":18,"ready_ink":6,"hand":vec!["Next Stop, Olympus";3],"remaining_decks":vec![vec!["Sergeant Tibbs - Courageous Cat";2];2],
        "source_helpers":["Game::from_setup","Game::test_main","Game::test_ink","Game::test_lore","Game::test_spawn"],
        "branches":{"x":[a,b,a],"y":[a,b,b]}});
    // Same current stats, different expiry. This exercises an independent native
    // modifier family without relying on a particular named card's implementation.
    let (mut short, mut long) = (base.clone(), base.clone());
    short.test_native_buff(0,a,Stat::Strength,2,Dur::ThisTurn);
    long.test_native_buff(0,a,Stat::Strength,2,Dur::UntilYourNextStart);
    let (os,ol) = (observer.observe(&short,0),observer.observe(&long,0));
    let native_stats_same = short.test_strength(a)==long.test_strength(a);
    let native_expiry_visible = os!=ol;
    report["generic_families"] = json!({"native_stat_duration":{
        "current_stats_same":native_stats_same,"observations_distinct":native_expiry_visible}});
    if !native_stats_same || !native_expiry_visible { return Err("native stat duration disappeared from input".into()); }
    let (mut short, mut long) = (base.clone(), base.clone());
    short.test_native_grant(0,a,KwGrant::Ward,Dur::ThisTurn);
    long.test_native_grant(0,a,KwGrant::Ward,Dur::UntilYourNextStart);
    let native_keywords_same = short.test_ward(a)==long.test_ward(a);
    let native_expiry_visible = observer.observe(&short,0)!=observer.observe(&long,0);
    report["generic_families"]["native_keyword_duration"] = json!({
        "current_keywords_same":native_keywords_same,"observations_distinct":native_expiry_visible});
    if !native_keywords_same || !native_expiry_visible { return Err("native keyword duration disappeared from input".into()); }
    let (mut x,mut y) = (base.clone(),base);
    let (mut lx,mut ly) = (Vec::new(),Vec::new());
    for target in [a,b,a] { cast(&mut x,olympus,target,&mut lx)?; }
    for target in [a,b,b] { cast(&mut y,olympus,target,&mut ly)?; }
    let ox = observer.observe(&x,0);
    let oy = observer.observe(&y,0);
    let legalx = x.legal().as_slice().to_vec();
    let legaly = y.legal().as_slice().to_vec();
    let (mut mx,mut my) = (Vec::new(),Vec::new());
    observer.moves_of_version(&x,0,&legalx,MOVES_V6,&mut mx);
    observer.moves_of_version(&y,0,&legaly,MOVES_V6,&mut my);
    let obs_equal = ox==oy;
    let legal_equal = legalx==legaly;
    let moves_equal = mx.len()==my.len() && mx.iter().zip(&my).all(|(a,b)|a.1==b.1);
    report["checks"] = json!({"full_obs_equal":obs_equal,"identical_legal_rows":legal_equal,
        "all_v6_move_obs_equal":moves_equal,"v6":MOVES_V6,"no_checkpoint_loaded":true,"neural_inference":false});
    report["before_challenge"] = json!({"x":{"summary":x.summary(),"full_obs":format!("{ox:?}"),"moves":format!("{mx:?}")},
        "y":{"summary":y.summary(),"full_obs":format!("{oy:?}"),"moves":format!("{my:?}")}});
    if obs_equal { return Err("public effects repair still aliases A/B/A and A/B/B".into()); }
    if !legal_equal { return Err("read-only observation repair changed legal moves".into()); }
    // Each training record must preserve the difference, including empty versus missing state.
    let mk = |obs, moves: Vec<_>| ObsRecord { game: 0, ply: 0, mover: 0,
        legal: legalx.len() as u16, root_value: 0.0, z: 0.0, played: NO_MOVE,
        origin: Origin::SelfPlay, obs, visits: vec![1; moves.len()], moves };
    let rx = mk(ox.clone(),mx.iter().map(|x|x.1.clone()).collect());
    let ry = mk(oy.clone(),my.iter().map(|x|x.1.clone()).collect());
    let bx = record::encode(&rx);
    let by = record::encode(&ry);
    let dx = record::decode(&bx).map_err(|e|format!("record x decode: {e}"))?;
    let dy = record::decode(&by).map_err(|e|format!("record y decode: {e}"))?;
    let stable = record::encode(&dx)==bx && record::encode(&dy)==by;
    let distinct = dx.obs!=dy.obs && bx!=by;
    report["checks"]["record_format"] = json!(record::FORMAT);
    report["checks"]["record_roundtrip_stable"] = json!(stable);
    report["checks"]["record_preserves_binding_difference"] = json!(distinct);
    if !stable || !distinct { return Err("training records lost the public effect binding".into()); }
    if let Some(path)=g8 {
        use lorcana_planner::cardnet::model::{CardNet,Layout};
        let old=CardNet::load(&path)?;
        let new=old.migrate_public_effects()?;
        let (mut old_mx,mut old_my)=(Vec::new(),Vec::new());
        observer.moves_of_version(&x,0,&legalx,old.cfg.moves_version(),&mut old_mx);
        observer.moves_of_version(&y,0,&legaly,old.cfg.moves_version(),&mut old_my);
        let ax:Vec<_>=old_mx.into_iter().map(|p|p.1).collect();
        let ay:Vec<_>=old_my.into_iter().map(|p|p.1).collect();
        let examples=[(&ox,ax.as_slice()),(&oy,ay.as_slice())];
        let (ov,ol)=old.forward_batch(&tokens,&examples);
        let (nv,nl)=new.forward_batch(&tokens,&examples);
        let exact=ov==nv && ol==nl;
        let evaluator=new.evaluator(&tokens)?;
        let mut max_error=0.0_f32;
        for (i,(o,m)) in examples.iter().enumerate() {
            let (v,l)=evaluator.evaluate(o,m);
            max_error=max_error.max((v-nv[i]).abs());
            for (a,b) in l.iter().zip(&nl[i]) {max_error=max_error.max((a-b).abs());}
        }
        let mut rs=vec![mk(ox.clone(),ax),mk(oy.clone(),ay)];
        for (i,r) in rs.iter_mut().enumerate() {
            r.visits.fill(0);
            let actor=if i==0 {a}else{b};
            let index=legalx.iter().position(|m|*m==Move::Challenge{attacker:actor,defender:d}).ok_or("missing gradient fixture challenge")?;
            r.visits[index]=1;
        }
        let (_,gradient)=new.loss_and_grads(&tokens,&[&rs[0],&rs[1]],0.0,0.0);
        let norms:Vec<_>=["wfxe","wfxg"].into_iter().map(|name| {
            let ix=Layout::index(name).unwrap();
            let l1: f64=gradient[new.layout.range(ix)].iter().map(|x|f64::from(x.abs())).sum();
            (name,l1)
        }).collect();
        let active=norms.iter().any(|(_,g)|g.is_finite() && *g>1e-10);
        report["g8_migration"] = json!({"source":path,"legacy_control_effect_vocab":old.cfg.effect_vocab,
            "new_effect_vocab":new.cfg.effect_vocab,"effect_contract":lorcana_planner::cardnet::effects::CONTRACT,
            "outputs_bitwise_equal_before_learning":exact,"inference_training_max_error":max_error,
            "first_step_projection_gradient_l1":norms,"new_path_has_nonzero_gradient":active,
            "weights_updated":false,"training_campaign":false});
        if !exact || max_error>1e-5 || !active {return Err("real G8 migration/gradient/parity check failed".into());}
        report["checks"]["no_checkpoint_loaded"]=json!(false);
        report["checks"]["neural_inference"]=json!(true);
    }
    let challenge = Move::Challenge {attacker:a,defender:d};
    checked(&mut x,challenge,&mut lx)?;
    checked(&mut y,challenge,&mut ly)?;
    settle(&mut x,&mut lx)?;
    settle(&mut y,&mut ly)?;
    report["moves"] = json!({"x":lx,"y":ly});
    report["after_challenge_a"] = json!({"x":{"lore":x.lore(0),"outcome":format!("{:?}",x.outcome()),"summary":x.summary()},
        "y":{"lore":y.lore(0),"outcome":format!("{:?}",y.outcome()),"summary":y.summary()}});
    report["checks"]["challenge_rewards_differ"] = json!(x.lore(0)!=y.lore(0));
    report["checks"]["expected_lore_20_vs_19"] = json!(x.lore(0)==20 && y.lore(0)==19);
    if x.lore(0)!=20 || y.lore(0)!=19 { return Err("challenge did not produce the pinned expected 20-versus-19 lore result".into()); }
    Ok(())
}
fn main() {
    let args:Vec<String> = std::env::args().collect();
    let arg = |name:&str| args.iter().position(|s|s==name).and_then(|i|args.get(i+1)).map(PathBuf::from);
    let mut report = json!({"format":"lorcana-public-effects-acceptance/1","complete":false,"valid":false,
        "scope":"Constructed rules fixture; all actual actions checked legal; new public-effect inputs and record roundtrip; optional G8 migration/parity/gradient checks; no fitting or search."});
    let result = arg("--encoder").ok_or("--encoder required".to_string()).and_then(|e|run(e,arg("--g8"),&mut report));
    report["complete"]=json!(result.is_ok()); report["valid"]=json!(result.is_ok());
    if let Err(ref e)=result { report["error"]=json!(e); }
    let text=serde_json::to_string_pretty(&report).unwrap();
    if let Some(path)=arg("--out") { std::fs::write(path,&text).expect("write diagnostic JSON"); }
    println!("{text}");
    if result.is_err() { std::process::exit(2); }
}
