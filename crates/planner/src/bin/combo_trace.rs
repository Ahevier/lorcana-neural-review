//! Replays game records (bin eval_games `lorcana-rust-eval/1`, or self-play `lorcana-rust-selfplay/1`) and writes, per
//! game, what happened move by move, for counting how often linked cards (combo packages) met and fired. Read-only:
//! it only replays recorded moves (record::replay) and reads the engine's public accessors.
//!
//! ```text
//! combo_trace --records FILE [--records ...] [--tasks FILE ...] --out FILE [--limit N]
//! ```
//!
//! Self-play game lines (bin az_selfplay `lorcana-az-game/1`) do not hold their deal: give the task files they were
//! played from (`--tasks`), and each line's deal is taken from the task with its game id.
//!
//! One JSON line per game: the record's `game`, `pair`, `seed`, `deck_kinds`, `deck_ids`, `decks`, `a_seat`, `winner`,
//! `turns`, `status`; `hand_seen`: per seat, every card index that was ever in that seat's hand (the opening hand
//! included); `moves`: per move, `w` (the player who moved), `k` (play, play_rule, activate, quest, challenge,
//! relocate, ink, boost, end, choose, decline, mulligan), `c` (the card the move names: the hand card played, or the
//! card in the slot that activates, quests, challenges or relocates; null otherwise), `r` (the history rows this move
//! added: [event kind, player, slot, card]; rows noted in the move that also ends the turn are gone with the turn,
//! as the engine's history rule says), `b` (the board after the move: [owner, card] per permanent).
use std::collections::BTreeSet;
use std::io::{BufRead, Write};

use std::collections::HashMap;

use lorcana_engine::{db, Move};
use lorcana_planner::record::{self, ParsedGame};
use lorcana_planner::tasks::{read_tasks, Task};
use serde_json::{json, Value};

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let (mut files, mut out, mut limit, mut task_files) = (Vec::new(), None, usize::MAX, Vec::new());
    let mut i = 0;
    while i < args.len() {
        let val = || args.get(i + 1).cloned().unwrap_or_else(|| { eprintln!("combo_trace: {} needs a value", args[i]); std::process::exit(2) });
        match args[i].as_str() {
            "--records" => files.push(val()),
            "--tasks" => task_files.push(val()),
            "--out" => out = Some(val()),
            "--limit" => limit = val().parse().unwrap_or_else(|_| { eprintln!("combo_trace: --limit N"); std::process::exit(2) }),
            other => { eprintln!("combo_trace: unknown argument {other}"); std::process::exit(2) }
        }
        i += 2;
    }
    let out = out.unwrap_or_else(|| { eprintln!("combo_trace: --out FILE is required"); std::process::exit(2) });
    let db = db();
    let mut tasks: HashMap<u64, Task> = HashMap::new();
    for f in &task_files {
        for t in read_tasks(std::path::Path::new(f), &db).unwrap_or_else(|e| { eprintln!("combo_trace: {e}"); std::process::exit(2) }) {
            tasks.insert(t.game, t);
        }
    }
    let mut w = std::io::BufWriter::new(std::fs::File::create(&out).expect("combo_trace: --out"));
    let (mut n, mut failed) = (0usize, 0usize);
    'files: for f in &files {
        let rd = std::io::BufReader::new(std::fs::File::open(f).expect("combo_trace: --records"));
        for line in rd.lines() {
            let line = line.expect("combo_trace: read");
            if line.trim().is_empty() {
                continue;
            }
            if n >= limit {
                break 'files;
            }
            let mut v: Value = serde_json::from_str(&line).expect("combo_trace: a record is not JSON");
            if v["format"].as_str() == Some("lorcana-rust-eval/1") {
                v["format"] = json!(record::FORMAT);
                if v.get("rows").is_none() {
                    v["rows"] = json!([]);
                }
            }
            let game = if v["format"].as_str() == Some("lorcana-az-game/1") {
                let Some(t) = v["game"].as_u64().and_then(|id| tasks.get(&id)) else {
                    failed += 1;
                    eprintln!("{f}: game {}: no task with that game id (give --tasks)", v["game"]);
                    continue;
                };
                let names = |k: usize| t.decks[k].iter().map(|&c| db.cards[c as usize].full_name.clone()).collect::<Vec<_>>();
                v["decks"] = json!([names(0), names(1)]);
                ParsedGame { seed: t.seed, setup: t.setup.clone(), decks: t.decks.clone(), deck_names: [names(0), names(1)],
                             moves: v["moves"].as_array().map(|a| a.iter().filter_map(|m| m.as_u64()).map(|m| m as u16).collect())
                                 .unwrap_or_default(),
                             winner: v["winner"].as_u64().map(|x| x as u8), status: v["status"].as_str().unwrap_or("").to_string(),
                             turns: v["turns"].as_u64().unwrap_or(0), rows: Vec::new(), schema_id: None, json: v.clone() }
            } else {
                match record::parse_line(&v.to_string()) {
                    Ok(g) => g,
                    Err(e) => {
                        failed += 1;
                        eprintln!("{f}: {e}");
                        continue;
                    }
                }
            };
            let mut moves = Vec::new();
            let mut seen = [BTreeSet::new(), BTreeSet::new()];
            let res = record::replay(db.clone(), &game, |_ply, before, mv, after| {
                for p in 0..2u8 {
                    for k in 0..before.hand_len(p) {
                        seen[p as usize].insert(before.hand_card(p, k));
                    }
                    for k in 0..after.hand_len(p) {
                        seen[p as usize].insert(after.hand_card(p, k));
                    }
                }
                let who = before.to_move();
                let mut board_before = Vec::new();
                before.usage_board(&mut board_before);
                let slot_card = |s: u8| board_before.iter().find(|x| x.0 == s).map(|x| x.2);
                let (kind, card) = match mv {
                    Move::Play { hand, .. } => ("play", Some(before.hand_card(who, hand))),
                    Move::PlayRule { .. } => ("play_rule", None),
                    Move::Activate { slot, .. } => ("activate", slot_card(slot)),
                    Move::Quest(s) => ("quest", slot_card(s)),
                    Move::Challenge { attacker, .. } => ("challenge", slot_card(attacker)),
                    Move::Relocate { character, .. } => ("relocate", slot_card(character)),
                    Move::Ink(_) | Move::InkDiscard(_) => ("ink", None),
                    Move::Boost(_) => ("boost", None),
                    Move::EndTurn => ("end", None),
                    Move::Choose(_) => ("choose", None),
                    Move::Decline => ("decline", None),
                    Move::Mulligan(_) => ("mulligan", None),
                };
                let from = if after.usage_clock() == before.usage_clock() { before.usage_history_len() } else { 0 };
                let mut rows = Vec::new();
                after.usage_rows_from(from, &mut rows);
                let mut board = Vec::new();
                after.usage_board(&mut board);
                moves.push(json!({"w": who, "k": kind, "c": card,
                    "r": rows.iter().map(|r| json!([r.1, r.2, r.3, r.4])).collect::<Vec<_>>(),
                    "b": board.iter().map(|b| json!([b.1, b.2])).collect::<Vec<_>>()}));
            });
            if let Err(e) = res {
                failed += 1;
                eprintln!("{f}: game {}: {e}", v["game"]);
                continue;
            }
            let rec = json!({"game": v["game"], "pair": v["pair"], "seed": v["seed"], "deck_kinds": v["deck_kinds"],
                "deck_ids": v["deck_ids"], "decks": v["decks"], "a_seat": v["a_seat"], "winner": v["winner"], "turns": v["turns"],
                "status": v["status"], "combo": v["combo"],
                "hand_seen": [seen[0].iter().collect::<Vec<_>>(), seen[1].iter().collect::<Vec<_>>()],
                "moves": moves});
            writeln!(w, "{rec}").expect("combo_trace: write");
            n += 1;
        }
    }
    eprintln!("combo_trace: {n} games written, {failed} could not be replayed");
}
