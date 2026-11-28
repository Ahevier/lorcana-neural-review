//! Evaluation-only teacher stability and replayed decision comparison.
//!
//! Every position is rebuilt from a recorded game. No puzzle, deck mutation,
//! training record or model adoption is produced. Search budgets are total
//! budgets, divided across independent knowledge-preserving hidden-world trees.
use std::fs::File;
use std::collections::{HashMap,HashSet};
use std::io::{BufRead, BufReader, BufWriter, Write};
use std::path::{Path, PathBuf};

use lorcana_engine::{db, Game, Move, Outcome, Rng};
use lorcana_planner::az::{AzConfig, AzPilot, MulliganMode};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_pilot::{CardNetPilot, CardWork};
use lorcana_planner::encode::Encoder;
use lorcana_planner::net::sha256_hex;
use lorcana_planner::record;
use lorcana_planner::tasks::{mix64, read_tasks, Task};
use lorcana_planner::winning_turn::{winning_turn, WinningTurnConfig};
use serde_json::{json, Value};

fn fail(s: &str) -> ! { eprintln!("meta_actor_probe: {s}"); std::process::exit(2) }

struct Opts {
    records: Vec<PathBuf>, tasks: Option<PathBuf>, net: PathBuf, candidate: Option<PathBuf>, encoder: PathBuf,
    out: PathBuf, games: usize, positions: usize, every: usize, repeats: usize,
    sims: usize, shallow_sims: usize, seed: u64, min_turn: u32, max_turn: u32,
    branch_playouts: usize, max_branches: usize, playout_sims: usize, max_plies: usize,
    positions_per_game: usize,
    play_cpuct: f32,
    candidate_value: Option<PathBuf>, guard_on: bool,
    only_disagreements: bool,
}

fn opts() -> Opts {
    let mut o = Opts { records: Vec::new(), tasks: None, net: PathBuf::new(), candidate: None,
        encoder: PathBuf::new(), out: PathBuf::new(), games: 16, positions: 24,
        every: 8, repeats: 4, sims: 1024, shallow_sims: 64, seed: 95500000000,
        min_turn: 3, max_turn: 24, branch_playouts: 0, max_branches: 6,
        playout_sims: 64, max_plies: 3000, positions_per_game: 1, play_cpuct:0.75, candidate_value:None,guard_on:false,only_disagreements: false };
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        let mut val = || args.next().unwrap_or_else(|| fail(&format!("{a} needs a value")));
        macro_rules! n { ($field:ident) => { o.$field = val().parse().unwrap_or_else(|_| fail(&format!("invalid {a}"))) }; }
        match a.as_str() {
            "--records" => o.records.push(PathBuf::from(val())),
            "--tasks" => o.tasks = Some(PathBuf::from(val())),
            "--net" => o.net = PathBuf::from(val()),
            "--candidate-net" => o.candidate = Some(PathBuf::from(val())),
            "--candidate-value-net" => o.candidate_value = Some(PathBuf::from(val())),
            "--guard-on" => o.guard_on=true,
            "--encoder" => o.encoder = PathBuf::from(val()),
            "--out" => o.out = PathBuf::from(val()),
            "--games" => n!(games), "--max-positions" => n!(positions),
            "--positions-per-game" => n!(positions_per_game),
            "--every" => n!(every), "--repeats" => n!(repeats),
            "--sims" => n!(sims), "--shallow-sims" => n!(shallow_sims),
            "--seed" => n!(seed), "--min-turn" => n!(min_turn), "--max-turn" => n!(max_turn),
            "--branch-playouts" => n!(branch_playouts), "--max-branches" => n!(max_branches),
            "--playout-sims" => n!(playout_sims), "--max-plies" => n!(max_plies),
            "--play-cpuct" => n!(play_cpuct),
            "--only-disagreements" => o.only_disagreements = true,
            "--help" => { println!("meta_actor_probe --records GAMES.jsonl [--records MORE.jsonl] [--tasks TASKS.jsonl] --net G8.json --encoder ENC.json --out DIR --candidate-net ACTOR.json --candidate-value-net G8.json --guard-on [--games 32 --max-positions 6 --positions-per-game 1 --every 1 --repeats 0 --only-disagreements --shallow-sims 64 --play-cpuct 0.75 --min-turn 3 --max-turn 24 --seed S] [--branch-playouts 128 --max-branches 6 --playout-sims 64 --max-plies 3000]"); std::process::exit(0) },
            _ => fail(&format!("unknown argument {a}")),
        }
    }
    if o.records.is_empty() || o.net.as_os_str().is_empty() || o.encoder.as_os_str().is_empty() || o.out.as_os_str().is_empty() {
        fail("--records, --net, --encoder and --out are required");
    }
    if o.every == 0 || o.positions == 0 || o.positions_per_game == 0 || o.games == 0 || o.sims < 4 || o.min_turn > o.max_turn {
        fail("invalid position/search budget");
    }
    if (o.only_disagreements || o.branch_playouts > 0) && o.candidate.is_none() {
        fail("candidate comparison requires --candidate-net");
    }
    if !o.play_cpuct.is_finite() || o.play_cpuct<=0.0 {fail("--play-cpuct must be positive and finite");}
    if o.candidate_value.is_some()&&o.candidate.is_none(){fail("--candidate-value-net requires --candidate-net");}
    o
}

fn hash(path: &Path) -> String { sha256_hex(&std::fs::read(path).unwrap_or_else(|e| fail(&e.to_string()))) }

fn softmax(xs: &[f32]) -> Vec<f64> {
    let m = xs.iter().copied().fold(f32::NEG_INFINITY, f32::max);
    let mut ys: Vec<f64> = xs.iter().map(|x| f64::from(*x - m).exp()).collect();
    let total: f64 = ys.iter().sum();
    for y in &mut ys { *y /= total; }
    ys
}

fn argmax(xs: &[f64]) -> usize {
    xs.iter().enumerate().max_by(|a, b| a.1.total_cmp(b.1).then_with(|| b.0.cmp(&a.0))).map_or(0, |(i, _)| i)
}

fn tv(a: &[f64], b: &[f64]) -> f64 { a.iter().zip(b).map(|(a,b)| (a-b).abs()).sum::<f64>() / 2.0 }

fn interval(xs: &[f64], comparisons: usize) -> [f64; 2] {
    if xs.is_empty() { return [-1.0, 1.0]; }
    let m = xs.iter().sum::<f64>() / xs.len() as f64;
    // Differences are in [-1, 1]. Unlike the plug-in normal interval, this
    // finite-sample bound remains nonzero when every sampled outcome agrees.
    // A union bound protects the predeclared maximum number of branch cases.
    let alpha = 0.05 / comparisons.max(1) as f64;
    let radius = (2.0 * (2.0 / alpha).ln() / xs.len() as f64).sqrt();
    [(m-radius).max(-1.0), (m+radius).min(1.0)]
}

fn pilot<'a>(cp: &'a CardNetPilot<'a>, sims: usize, worlds: usize, noisy: bool, cpuct:f32, seed: u64, guard:bool,
             value:Option<&'a CardNetPilot<'a>>,opening:Option<&'a CardNetPilot<'a>>) -> AzPilot<'a> {
    let cfg = AzConfig { sims, cpuct, fpu: 0.2, dirichlet_alpha: 1.0,
        dirichlet_eps: if noisy { 0.25 } else { 0.0 }, ..AzConfig::default() };
    let mut p = AzPilot::card(cp, cfg, seed);
    p.redeals = worlds; p.noise = noisy; p.record = true; p.temp_moves = 0;
    p.immediate_win_guard = guard; p.mulligan = MulliganMode::VALUE;
    p.set_value_card_net(value).unwrap_or_else(|e|fail(&e));p.set_mulligan_card_net(opening).unwrap_or_else(|e|fail(&e));
    p
}

fn decision<'a>(cp: &'a CardNetPilot<'a>, g: &Game, legal: &[Move], o:&Opts, seed: u64,
                value:Option<&'a CardNetPilot<'a>>,opening:Option<&'a CardNetPilot<'a>>) -> Value {
    let me = g.to_move();
    let copy = g.redeal_known_tracked(me, &mut Rng::new(seed));
    let mut work = CardWork::new(); let mut logits = Vec::new();
    let actor_value = cp.evaluate(&copy, me, Some(legal), &mut work, &mut logits);
    let raw_value=if let Some(critic)=value{let mut w=CardWork::new();let mut unused=Vec::new();critic.evaluate(&copy,me,Some(legal),&mut w,&mut unused)}else{actor_value};
    let probs = softmax(&logits); let raw = argmax(&probs);
    let mut p = pilot(cp, o.shallow_sims, 1, false, o.play_cpuct, seed,o.guard_on,value,opening);
    let shallow = p.choose(g, me, legal);
    json!({"raw_policy": probs, "raw_pick": raw, "raw_move": format!("{:?}", legal[raw]),
           "raw_label": g.describe(legal[raw]), "raw_value": raw_value,"raw_actor_value":actor_value,
           "value_delegate_bin_sha256":value.map(|v|v.header["bin_sha256"].clone()),"opening_delegate_bin_sha256":opening.map(|v|v.header["bin_sha256"].clone()),
           "shallow_pick": shallow, "shallow_move": format!("{:?}", legal[shallow]), "shallow_label":g.describe(legal[shallow]),
           "shallow_sims": o.shallow_sims, "shallow_cpuct":o.play_cpuct, "guard": o.guard_on,
           "winning_turn_nodes":1024,"winning_turn_depth":32})
}

fn teach(cp: &CardNetPilot, g: &Game, legal: &[Move], o: &Opts, worlds: usize, noisy: bool, base: u64) -> Value {
    let mut rows = Vec::new(); let mut distributions = Vec::new();
    let mut mean = vec![0.0; legal.len()]; let mut picks = vec![0usize; legal.len()];
    for repeat in 0..o.repeats {
        let seed = mix64(base ^ (repeat as u64 + 1).wrapping_mul(0x9e3779b97f4a7c15));
        let mut p = pilot(cp, o.sims, worlds, noisy, 1.5, seed,o.guard_on,None,Some(cp));
        let pick = p.choose(g, g.to_move(), legal);
        let d = p.card_decisions.last().unwrap_or_else(|| fail("search did not record a decision"));
        let mut probs = vec![0.0; legal.len()];
        let total: f64 = d.visits.iter().map(|&v| f64::from(v)).sum();
        for (&i, &n) in d.legal_index.iter().zip(&d.visits) { probs[usize::from(i)] = f64::from(n) / total; }
        for (m, p) in mean.iter_mut().zip(&probs) { *m += p / o.repeats as f64; }
        picks[pick] += 1;
        rows.push(json!({"seed": seed, "pick": pick, "move": format!("{:?}", legal[pick]),
                         "probabilities": probs, "root_value": d.root_value,
                         "retained_legal": d.moves.len(), "total_legal": legal.len()}));
        distributions.push(probs);
    }
    let mut distances = Vec::new();
    for a in 0..distributions.len() { for b in a+1..distributions.len() { distances.push(tv(&distributions[a], &distributions[b])); } }
    json!({"runs": rows, "mean_policy": mean, "worlds": worlds, "total_sims": o.sims,
        "root_noise": noisy, "modal_pick_share": if o.repeats==0 { 0.0 } else { *picks.iter().max().unwrap() as f64 / o.repeats as f64 },
        "pairwise_tv": if distances.is_empty() { None } else { Some(distances.iter().sum::<f64>() / distances.len() as f64) }})
}

fn outcome(g: &Game, me: u8) -> Option<f64> {
    match g.outcome() { Outcome::Win(w) => Some(if w == me {1.0} else {0.0}), Outcome::Draw => Some(0.5), Outcome::Ongoing => None }
}

fn continuation(cp: &CardNetPilot, root: &Game, root_index: usize, me: u8, seed: u64, o: &Opts) -> Option<f64> {
    let mut g = root.clone(); let legal = g.legal();
    let first = *legal.as_slice().get(root_index)?; g.apply(first);
    let mut a = pilot(cp, o.playout_sims, 1, false, o.play_cpuct, mix64(seed ^ 0xa01),o.guard_on,Some(cp),Some(cp));
    let mut b = pilot(cp, o.playout_sims, 1, false, o.play_cpuct, mix64(seed ^ 0xb02),o.guard_on,Some(cp),Some(cp));
    a.record = false; b.record = false;
    for _ in 0..o.max_plies {
        if let Some(score) = outcome(&g, me) { return Some(score); }
        let moves = g.legal(); let who = g.to_move();
        let k = if who == 0 { a.choose(&g, who, moves.as_slice()) } else { b.choose(&g, who, moves.as_slice()) };
        g.apply(moves.as_slice()[k]);
    }
    outcome(&g, me)
}

fn branches(cp: &CardNetPilot, g: &Game, a: usize, b: usize, o: &Opts, base: u64, sha: &str) -> Value {
    let me = g.to_move(); let mut rows = Vec::new(); let mut differences = Vec::new();
    let mut baseline = 0.0; let mut candidate = 0.0; let mut errors = 0usize;
    for i in 0..o.branch_playouts {
        let seed = mix64(base ^ (i as u64+1).wrapping_mul(0x94d049bb133111eb));
        let root = g.redeal_known_tracked(me, &mut Rng::new(seed));
        // Re-dealing cannot alter the mover's legal root actions; refuse to compare if it does.
        if root.legal().as_slice() != g.legal().as_slice() { fail("knowledge re-deal changed legal root actions"); }
        let x = continuation(cp, &root, a, me, seed, o); let y = continuation(cp, &root, b, me, seed, o);
        match (x,y) { (Some(x),Some(y)) => { baseline += x; candidate += y; differences.push(y-x); }, _ => { errors+=1; } }
        rows.push(json!({"seed":seed,"baseline_result":x,"candidate_result":y}));
    }
    let n = differences.len();
    json!({"kind":"paired_continuations","paired":true,"valid": errors==0 && n==o.branch_playouts,
        "games_each": n,"paired_deals":n,"errors_or_unfinished":errors,
        "baseline_score": if n==0 {0.0} else {baseline/n as f64}, "candidate_score":if n==0 {0.0} else {candidate/n as f64},
        "difference":if n==0 {0.0} else {(candidate-baseline)/n as f64},"interval95":interval(&differences,o.max_branches),
        "interval_method":"Hoeffding bound for paired differences in [-1,1], union bound over predeclared max_branches",
        "family_alpha":0.05,"max_comparisons":o.max_branches,
        "method":"hoeffding_paired_familywise","familywise_alpha":0.05,
        "max_branches":o.max_branches,"alpha_per_comparison":0.05/o.max_branches.max(1) as f64,
        "root_seed_schedule":"mix64(case_seed xor (playout_index+1)*0x94d049bb133111eb), same hidden-world and pilot seeds for both alternatives",
        "continuation_checkpoint_sha":sha,"continuation_value_checkpoint_sha":sha,"continuation_opening_checkpoint_sha":sha,
        "continuation_sims":o.playout_sims,"continuation_cpuct":o.play_cpuct,"guard":o.guard_on,"winning_turn_nodes":1024,"winning_turn_depth":32,
        "baseline_index":a,"candidate_index":b,"results":rows,
        "selection_rule":format!("First N shallow disagreements among every {} eligible decisions in deterministic source-file and ply order, before continuation outcomes.",o.every)})
}

fn main() {
    let o = opts();
    if o.out.exists() { fail("output directory already exists; refuse to overwrite evidence"); }
    std::fs::create_dir_all(&o.out).unwrap_or_else(|e| fail(&e.to_string()));
    std::fs::write(o.out.join("EVAL_ONLY"), "Teacher diagnosis and changed-decision evaluation only. Never train or adopt.\n").unwrap();
    let enc = Encoder::try_load(&o.encoder).unwrap_or_else(|e| fail(&e));
    let tokens = CardTokens::builtin();
    let cp = CardNetPilot::load(&o.net, &enc, &tokens).unwrap_or_else(|e| fail(&e));
    let cand = o.candidate.as_ref().map(|p| CardNetPilot::load(p, &enc, &tokens).unwrap_or_else(|e| fail(&e)));
    let critic=o.candidate_value.as_ref().map(|p|CardNetPilot::load(p,&enc,&tokens).unwrap_or_else(|e|fail(&e)));
    let net_sha = cp.header["bin_sha256"].as_str().unwrap_or("").to_string();
    let db = db();
    let mut task_map = HashMap::<(u64,u8),(Task,Value)>::new();
    if let Some(path)=&o.tasks {
        let raw:Vec<Value>=std::fs::read_to_string(path).unwrap_or_else(|e|fail(&e.to_string())).lines().filter(|l|!l.trim().is_empty()).map(|l|serde_json::from_str(l).unwrap_or_else(|e|fail(&e.to_string()))).collect();
        let tasks=read_tasks(path,&db).unwrap_or_else(|e|fail(&e));
        for (task,value) in tasks.into_iter().zip(raw) {task_map.insert((task.pair,task.start),(task,value));}
    }
    let mut w = BufWriter::new(File::create(o.out.join("probe.jsonl")).unwrap());
    let (mut games,mut eligible,mut count,mut branches_done) = (0usize,0usize,0usize,0usize);
    let mut tv_old = Vec::new(); let mut tv_new = Vec::new(); let mut agreements_old = Vec::new(); let mut agreements_new = Vec::new();
    let mut disagreements = 0usize;
    let mut source_games=HashSet::new();
    'files: for file in &o.records {
        let reader = BufReader::new(File::open(file).unwrap_or_else(|e| fail(&e.to_string())));
        for (source_line,line) in reader.lines().enumerate() {
            let line = line.unwrap_or_else(|e| fail(&e.to_string())); if line.trim().is_empty() {continue;}
            if games >= o.games || count >= o.positions {break 'files;}
            let original: Value = serde_json::from_str(&line).unwrap_or_else(|e| fail(&e.to_string()));
            if original["status"].as_str()!=Some("completed") {continue;}
            let source_game=original["game"].as_u64().unwrap_or_else(||fail("source game identity missing"));
            if !source_games.insert(source_game){fail("duplicate source game would violate one-case-per-game sampling");}
            let pair=original["pair"].as_u64().unwrap_or_else(||fail("source record has no pair"));
            let start=original["start"].as_u64().filter(|&s|s<2).unwrap_or_else(||fail("source record has invalid start")) as u8;
            let matched=task_map.get(&(pair,start));
            if let Some((task,_))=matched {
                if original["seed"].as_u64()!=Some(task.seed) {fail("source/task seed mismatch");}
                if let Some(game)=original["task_game"].as_u64() {if game!=task.game {fail("source/task game mismatch");}}
            }
            let mut normalized = original.clone(); normalized["format"] = json!(record::FORMAT); normalized["rows"] = json!([]);
            if normalized["opening"].is_null() || normalized["decks"].is_null() || normalized["setup"].is_null() {
                let (task,_)=matched.unwrap_or_else(||fail("minimal self-play record needs matching immutable --tasks input"));
                if normalized["opening"].is_null(){normalized["opening"]=json!(task.setup.opening_name());}
                if normalized["decks"].is_null(){normalized["decks"]=json!(task.decks.iter().map(|deck|deck.iter().map(|&c|db.cards[c as usize].full_name.clone()).collect::<Vec<_>>()).collect::<Vec<_>>());}
                if normalized["setup"].is_null(){normalized["setup"]=task.setup.to_json(&db,task.seed);}
            }
            let parsed = record::parse_line(&normalized.to_string()).unwrap_or_else(|e| fail(&format!("{}:{}: {e}",file.display(),source_line+1)));
            // Validate complete replay before collecting any case from this game.
            let final_game = record::replay(db.clone(), &parsed, |_,_,_,_| {}).unwrap_or_else(|e| fail(&e));
            if let Some(win) = parsed.winner {if final_game.outcome()!=Outcome::Win(win) {fail("full replay winner differs");}}
            let mut g = parsed.setup.deal(db.clone(), &parsed.decks, parsed.seed);
            games += 1;
            let mut game_positions=0usize;
            for (ply,&original_index) in parsed.moves.iter().enumerate() {
                if count >= o.positions {break 'files;}
                if game_positions>=o.positions_per_game {break;}
                let legal_store = g.legal(); let legal=legal_store.as_slice();
                let actual = *legal.get(usize::from(original_index)).unwrap_or_else(|| fail("invalid source move"));
                let turn = record::python_turn(&g);
                if legal.len()>1 && !legal.iter().all(|m| matches!(m,Move::Mulligan(_))) && turn>=o.min_turn && turn<=o.max_turn {
                    let selected=eligible%o.every==0; eligible+=1;
                    if selected {
                        let key=mix64(o.seed ^ parsed.seed ^ (ply as u64).wrapping_mul(0x9e3779b97f4a7c15));
                        let before=decision(&cp,&g,legal,&o,key,Some(&cp),Some(&cp));
                        let after=cand.as_ref().map(|c| decision(c,&g,legal,&o,key,critic.as_ref(),Some(&cp)));
                        let changed=after.as_ref().map_or(false,|a|a["shallow_pick"]!=before["shallow_pick"]);
                        if changed {disagreements+=1;}
                        if !o.only_disagreements || changed {
                            let old=teach(&cp,&g,legal,&o,1,true,key);
                            let new=teach(&cp,&g,legal,&o,4,false,key);
                            if let Some(v)=old["pairwise_tv"].as_f64(){tv_old.push(v);}
                            if let Some(v)=new["pairwise_tv"].as_f64(){tv_new.push(v);}
                            agreements_old.push(old["modal_pick_share"].as_f64().unwrap());agreements_new.push(new["modal_pick_share"].as_f64().unwrap());
                            let proof=winning_turn(&g,g.to_move(),legal,WinningTurnConfig::default());
                            let branch=if changed && o.branch_playouts>0 && branches_done<o.max_branches {
                                branches_done+=1;
                                branches(&cp,&g,before["shallow_pick"].as_u64().unwrap() as usize,after.as_ref().unwrap()["shallow_pick"].as_u64().unwrap() as usize,&o,key,&net_sha)
                            }else{Value::Null};
                            let row=json!({"format":"lorcana-meta-teacher-probe/1","source_file":file,"source_line":source_line+1,
                                "source_line_sha256":sha256_hex(line.as_bytes()),"game":original["game"],"task_game":matched.map(|(t,_)|t.game).or_else(||original["task_game"].as_u64()),
                                "pair":original["pair"],"ply":ply,"turn":turn,"mover":g.to_move(),"seed":key,
                                "source_record":normalized,"source_task":matched.map(|(_,v)|v),
                                "source_move":original_index,"source_move_debug":format!("{actual:?}"),
                                "legal_moves":legal.iter().enumerate().map(|(i,m)|json!({"index":i,"move":format!("{m:?}"),"label":g.describe(*m)})).collect::<Vec<_>>(),
                                "baseline":before,"candidate":after,"shallow_disagreement":changed,
                                "baseline_bin_sha256":net_sha,
                                "candidate_bin_sha256":cand.as_ref().map(|c|c.header["bin_sha256"].clone()),
                                "teacher":{"single_noisy":old,"multi_clean":new},"winning_turn":proof,"branches":branch});
                            writeln!(w,"{row}").unwrap();w.flush().unwrap();count+=1;game_positions+=1;
                            eprintln!("meta_teacher_probe: case {count}, game {} ply {ply}, changed {changed}, branches {branches_done}",original["game"]);
                        }
                    }
                }
                g.apply(actual);
            }
        }
    }
    let mean=|xs:&[f64]|if xs.is_empty(){0.0}else{xs.iter().sum::<f64>()/xs.len() as f64};
    let summary=json!({"format":"lorcana-meta-teacher-probe-summary/1","evaluation_only":true,"actor_critic_runtime":true,"engine":record::engine_identity(),
        "records":o.records.iter().map(|p|json!({"path":p,"sha256":hash(p)})).collect::<Vec<_>>(),
        "tasks":o.tasks.as_ref().map(|p|json!({"path":p,"sha256":hash(p)})),
        "baseline":{"header":o.net,"header_sha256":hash(&o.net),"bin_sha256":net_sha,"graph_sha256":cp.graph_sha256},
        "candidate":o.candidate.as_ref().map(|p|json!({"header":p,"header_sha256":hash(p)})),
        "candidate_value":o.candidate_value.as_ref().map(|p|json!({"header":p,"header_sha256":hash(p),"bin_sha256":critic.as_ref().map(|c|c.header["bin_sha256"].clone())})),
        "encoder_sha256":hash(&o.encoder),"tokens_sha256":lorcana_planner::cardnet_pilot::tokens_sha256(),
        "games_replayed":games,"eligible_decisions":eligible,"positions":count,"shallow_disagreements":disagreements,"branch_cases":branches_done,
        "settings":{"sims_total":o.sims,"repeats":o.repeats,"shallow_sims":o.shallow_sims,"every":o.every,"seed":o.seed,
            "teacher_cpuct":1.5,"play_cpuct":o.play_cpuct,
            "min_turn":o.min_turn,"max_turn":o.max_turn,"branch_playouts":o.branch_playouts,"max_branches":o.max_branches,
            "positions_per_game":if o.positions_per_game==usize::MAX {None}else{Some(o.positions_per_game)},
            "playout_sims":o.playout_sims,"max_plies":o.max_plies,"guard":o.guard_on,"winning_turn_nodes":1024,"winning_turn_depth":32,"only_disagreements":o.only_disagreements},
        "teacher_stability_measured":o.repeats>=2,
        "single_noisy":{"mean_pairwise_tv":if tv_old.is_empty(){None}else{Some(mean(&tv_old))},"mean_modal_pick_share":mean(&agreements_old)},
        "multi_clean":{"mean_pairwise_tv":if tv_new.is_empty(){None}else{Some(mean(&tv_new))},"mean_modal_pick_share":mean(&agreements_new)},
        "limitations":["Stability is not correctness or playing strength.","The two teacher recipes differ in both hidden-world count and exploration noise; this is a bundled correction, not factor attribution.","Continuation scores concern a fixed fallible G8 continuation pilot, not perfect play.","Position selection uses file/ply order and shallow disagreements, never rollout outcome.","Public win proof reports one certified line; failure to match it is not proof that another action loses.","No training records or adopted model are produced."]});
    std::fs::write(o.out.join("summary.json"),serde_json::to_vec_pretty(&summary).unwrap()).unwrap();
    println!("{summary}");
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn tv_is_symmetric_and_bounded() { let a=[0.2,0.8];let b=[0.7,0.3];assert!((tv(&a,&b)-0.5).abs()<1e-12);assert_eq!(tv(&a,&a),0.0);assert_eq!(tv(&a,&b),tv(&b,&a)); }
    #[test] fn paired_interval_is_finite_sample_and_family_adjusted() { let i=interval(&[0.0,0.0,0.0],6);assert!(i[0]<0.0&&i[1]>0.0);let i=interval(&vec![1.0;32],6);assert!(i[0]<1.0&&i[0]>0.0);assert_eq!(i[1],1.0);assert!(interval(&vec![1.0;32],6)[0]<interval(&vec![1.0;32],1)[0]);assert_eq!(interval(&[],6),[-1.0,1.0]); }
    #[test] fn softmax_and_argmax_preserve_move_order() { let p=softmax(&[1.0,3.0,1.0]);assert!((p.iter().sum::<f64>()-1.0).abs()<1e-12);assert_eq!(argmax(&p),1);assert_eq!(argmax(&[0.5,0.5]),0); }
}
