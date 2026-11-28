//! Checks `Game::challenge_preview` (the engine's preview of a challenge's damage step, read by move features
//! version 3) against challenges as they really resolve.
//!
//! ```text
//! challenge_check --tasks TASKS.jsonl [--games N] [--seed S] [--challenge-share 0.7]
//! ```
//!
//! Plays the first N tasks with random legal moves, picking a challenge whenever one is legal with probability
//! `--challenge-share` (to see many). At every challenge it takes, it records the preview, plays the challenge,
//! answers any choices at random until the challenging player is back to a main-phase decision (its legal moves hold
//! End turn), and compares: was each combatant banished (left play), and, if it stayed, how much damage it took. The
//! preview leaves out triggered abilities and replacement effects, so some disagreement is expected; this measures
//! how much. Prints one JSON object.

use lorcana_engine::{db, Move, Outcome, Rng};
use lorcana_planner::tasks::read_tasks;
use serde_json::json;
use std::path::PathBuf;

fn main() {
    let mut tasks: Option<PathBuf> = None;
    let (mut games, mut seed, mut share) = (400usize, 1u64, 0.7f64);
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        let mut val = || args.next().unwrap_or_else(|| panic!("{a} needs a value"));
        match a.as_str() {
            "--tasks" => tasks = Some(PathBuf::from(val())),
            "--games" => games = val().parse().expect("--games"),
            "--seed" => seed = val().parse().expect("--seed"),
            "--challenge-share" => share = val().parse().expect("--challenge-share"),
            _ => panic!("challenge_check: unknown argument {a}"),
        }
    }
    let db = db();
    let tasks = read_tasks(&tasks.expect("--tasks"), &db).unwrap_or_else(|e| panic!("{e}"));
    // [predicted][actual] for the defender's and the attacker's banishment; damage agreement where it stayed.
    let (mut def_cm, mut atk_cm) = ([[0u64; 2]; 2], [[0u64; 2]; 2]);
    let (mut dmg_same, mut dmg_diff, mut both_right, mut n, mut unresolved) = (0u64, 0u64, 0u64, 0u64, 0u64);
    let mut examples = Vec::new();
    for (i, t) in tasks.iter().take(games).enumerate() {
        let mut g = t.setup.deal(db.clone(), &t.decks, t.seed);
        let mut rng = Rng::new(seed.wrapping_mul(1_000_003).wrapping_add(i as u64));
        let mut steps = 0;
        while g.outcome() == Outcome::Ongoing && steps < 3000 {
            steps += 1;
            let legal = g.legal();
            let moves = legal.as_slice();
            if moves.is_empty() {
                break;
            }
            let challenges: Vec<Move> = moves.iter().copied().filter(|m| matches!(m, Move::Challenge { .. })).collect();
            let pick = if !challenges.is_empty() && (rng.gen_index(1000) as f64) < share * 1000.0 {
                challenges[rng.gen_index(challenges.len())]
            } else {
                moves[rng.gen_index(moves.len())]
            };
            let Move::Challenge { attacker, defender } = pick else {
                g.apply(pick);
                continue;
            };
            let (to_def, to_atk, def_b, atk_b) = g.challenge_preview(attacker, defender);
            let (_, _, _, dmg_d0, _, seq_d) = g.encode_perm(defender);
            let (_, _, _, dmg_a0, _, seq_a) = g.encode_perm(attacker);
            let mover = g.to_move();
            g.apply(pick);
            // Resolve: answer choices at random until the challenging player is back to a main-phase decision.
            let mut k = 0;
            let resolved = loop {
                if g.outcome() != Outcome::Ongoing {
                    break true;
                }
                let l = g.legal();
                let s = l.as_slice();
                if g.to_move() == mover && s.iter().any(|m| matches!(m, Move::EndTurn)) {
                    break true;
                }
                if s.is_empty() || k >= 400 {
                    break false;
                }
                g.apply(s[rng.gen_index(s.len())]);
                k += 1;
                steps += 1;
            };
            if !resolved || g.outcome() != Outcome::Ongoing {
                unresolved += 1; // a game that ended in the challenge (lore, or decked) is left out
                continue;
            }
            let stays = |slot: u8, seq: u16| g.slot_owner(slot).is_some() && g.encode_perm(slot).5 == seq;
            let (def_stays, atk_stays) = (stays(defender, seq_d), stays(attacker, seq_a));
            n += 1;
            def_cm[def_b as usize][!def_stays as usize] += 1;
            atk_cm[atk_b as usize][!atk_stays as usize] += 1;
            if def_b == !def_stays && atk_b == !atk_stays {
                both_right += 1;
            } else if examples.len() < 12 {
                examples.push(json!({"task": t.game, "attacker": attacker, "defender": defender,
                                      "preview": [to_def, to_atk, def_b, atk_b], "left_play": [!def_stays, !atk_stays]}));
            }
            for (stays, slot, before, predicted) in [(def_stays, defender, dmg_d0, to_def), (atk_stays, attacker, dmg_a0, to_atk)] {
                if stays {
                    let taken = g.encode_perm(slot).3.saturating_sub(before);
                    if taken == predicted { dmg_same += 1 } else { dmg_diff += 1 }
                }
            }
        }
    }
    let rate = |a: u64, b: u64| if b == 0 { 0.0 } else { a as f64 / b as f64 };
    println!("{}", json!({
        "challenges": n, "left_out_game_ended_or_unresolved": unresolved,
        "both_banish_predictions_right": both_right, "both_right_rate": rate(both_right, n),
        "defender_banished_predicted_x_actual": def_cm, "attacker_banished_predicted_x_actual": atk_cm,
        "damage_taken_matches_preview": dmg_same, "damage_taken_differs": dmg_diff,
        "damage_match_rate": rate(dmg_same, dmg_same + dmg_diff), "examples": examples,
    }));
}
