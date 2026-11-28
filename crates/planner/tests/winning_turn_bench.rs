//! Engineering-only replay/latency probe. It never writes training records.
use std::collections::HashMap;
use std::path::Path;
use std::time::Instant;

use lorcana_engine::{db, Outcome};
use lorcana_planner::tasks::read_tasks;
use lorcana_planner::winning_turn::{winning_turn, WinningTurnConfig};
use serde_json::{json, Value};

#[test]
#[ignore = "requires explicit engineering-only source games and output path"]
fn recorded_training_prefixes_measure_bounded_solver_latency() {
    std::thread::Builder::new().stack_size(32 * 1024 * 1024).spawn(|| {
        let tasks_path = std::env::var("WINNING_TURN_BENCH_TASKS").expect("source training tasks");
        let games_path = std::env::var("WINNING_TURN_BENCH_GAMES").expect("engineering replay games");
        let out_path = std::env::var("WINNING_TURN_BENCH_OUT").expect("engineering output");
        let database = db();
        let tasks: HashMap<_, _> = read_tasks(Path::new(&tasks_path), &database).unwrap()
            .into_iter().map(|t| (t.game, t)).collect();
        let text = std::fs::read_to_string(&games_path).unwrap();
        let mut rows = Vec::new();
        for raw in text.lines().filter(|l| !l.trim().is_empty()).take(8) {
            let record: Value = serde_json::from_str(raw).unwrap();
            let id = record["game"].as_u64().unwrap();
            let task = tasks.get(&id).expect("game task available");
            let moves = record["moves"].as_array().unwrap();
            let samples: Vec<_> = (1..=4).map(|i| moves.len() * i / 5).collect();
            let mut g = task.setup.deal(database.clone(), &task.decks, task.seed);
            for (ply, pick) in moves.iter().enumerate() {
                assert_eq!(g.outcome(), Outcome::Ongoing, "replay ended early {id}:{ply}");
                let legal = g.legal();
                if samples.contains(&ply) && g.to_move() == g.active() {
                    for max_nodes in [64, 256, 1024] {
                        let before = g.winning_turn_key();
                        let before_rng = g.seed_rng().next_u64();
                        let started = Instant::now();
                        let report = winning_turn(&g, g.to_move(), legal.as_slice(), WinningTurnConfig { max_nodes, max_depth: 32 });
                        let ms = started.elapsed().as_secs_f64() * 1000.0;
                        assert_eq!(before, g.winning_turn_key(), "probe changed referee state");
                        assert_eq!(before_rng, g.seed_rng().next_u64(), "probe consumed referee RNG");
                        rows.push(json!({"game":id,"ply":ply,"turn":g.turn(),"lore":[g.lore(0),g.lore(1)],
                            "legal":legal.as_slice().len(),"max_nodes":max_nodes,"milliseconds":ms,
                            "report":report}));
                    }
                }
                g.apply(legal.as_slice()[pick.as_u64().unwrap() as usize]);
            }
        }
        assert!(!rows.is_empty());
        let out = json!({"format":"lorcana-winning-turn-latency/1", "purpose":"engineering-only; no training outputs",
            "source_tasks":tasks_path,"source_games":games_path,"rows":rows});
        std::fs::write(&out_path, serde_json::to_vec_pretty(&out).unwrap()).unwrap();
        eprintln!("wrote bounded solver latency to {out_path}");
    }).unwrap().join().unwrap();
}
