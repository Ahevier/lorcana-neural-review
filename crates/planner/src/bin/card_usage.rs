//! Checks `selfplay --card-usage` lines against game records, by replaying the records' moves.
//!
//! ```text
//! card_usage --records DIR|FILE [--records ...] --usage FILE [--explain GAME] [--quiet]
//! ```
//!
//! For every game record (lorcana-rust-selfplay/1, from a selfplay run made with records and
//! `--card-usage`), with the usage line of the same game id:
//!
//! 1. the record's moves hash to the line's `moves_sha256` (the same game);
//! 2. the card-usage tracker (crate::usage::Tracker), run again over a replay of the record's
//!    moves (record::replay), gives exactly the line's lists, seat by seat;
//! 3. what the moves alone show (usage::replayed: the card each play move names, every card on a
//!    board after every move, through the engine's public accessors) lies inside those lists
//!    (usage::compare), and what the lists hold beyond it is counted.
//!
//! `--explain GAME` prints that game move by move: each move as the engine describes it, and
//! what it added to each seat's lists and to the tracker's notes.

use std::collections::{BTreeMap, BTreeSet};
use std::path::PathBuf;

use lorcana_engine::{db, CardDb, Move};
use lorcana_planner::record::{self, ParsedGame};
use lorcana_planner::usage::{self, Notes, SeatUsage, Tracker};
use serde_json::Value;

fn fail(msg: &str) -> ! {
    eprintln!("card_usage: {msg}");
    std::process::exit(2)
}

fn record_files(paths: &[PathBuf]) -> Vec<PathBuf> {
    let mut out = Vec::new();
    for p in paths {
        if p.is_dir() {
            let mut v: Vec<PathBuf> = std::fs::read_dir(p)
                .unwrap_or_else(|e| fail(&format!("{}: {e}", p.display())))
                .flatten()
                .map(|e| e.path())
                .filter(|f| f.file_name().is_some_and(|n| n.to_string_lossy().starts_with("worker-")) && f.extension().is_some_and(|x| x == "jsonl"))
                .collect();
            v.sort();
            out.extend(v);
        } else {
            out.push(p.clone());
        }
    }
    out
}

/// The tracker over a replay of `game`; with `explain`, one line per move.
fn track(db: &std::sync::Arc<CardDb>, game: &ParsedGame, explain: bool) -> Result<([SeatUsage; 2], Notes), String> {
    let mut g = game.setup.deal(db.clone(), &game.decks, game.seed);
    let mut t = Tracker::new(&g, &game.decks);
    let name = |c: u16| db.cards[c as usize].full_name.clone();
    for (ply, &i) in game.moves.iter().enumerate() {
        let legal = g.legal();
        let mv: Move = *legal.as_slice().get(i as usize).ok_or_else(|| format!("ply {ply}: move {i} of {} legal moves", legal.len))?;
        let (seats0, notes0) = (t.seats().clone(), t.notes().clone());
        let said = explain.then(|| format!("ply {ply:4} turn {:3} p{} {}", g.usage_clock(), g.to_move(), g.describe(mv)));
        t.before(&g, mv);
        g.apply(mv);
        t.after(&g);
        if let Some(said) = said {
            let mut added = Vec::new();
            for k in 0..2 {
                let (a, b) = (&seats0[k], &t.seats()[k]);
                for (what, x, y) in [("played", &a.played, &b.played), ("elsewhere", &a.played_elsewhere, &b.played_elsewhere), ("in_play", &a.in_play, &b.in_play)] {
                    for c in y.difference(x) {
                        added.push(format!("seat {k} {what} += {}", name(*c)));
                    }
                }
            }
            let (n0, n1) = (notes0.to_json(), t.notes().to_json());
            for (k, v) in n1.as_object().expect("notes").iter() {
                if *v != n0[k] {
                    added.push(format!("notes.{k}: {} -> {}", n0[k], v));
                }
            }
            println!("{said}{}", if added.is_empty() { String::new() } else { format!("   [{}]", added.join("; ")) });
            if !added.is_empty() {
                // The engine's side of it: this turn's played rows and the board.
                let mut rows = Vec::new();
                g.usage_plays_from(0, &mut rows);
                let rows: Vec<String> = rows.iter().map(|&(i, p, s, c, q)| format!("#{i} p{p} slot {s} {} seq {q}", name(c))).collect();
                let mut board = Vec::new();
                g.usage_board(&mut board);
                let board: Vec<String> = board.iter().map(|&(s, o, c, q)| format!("{s}:p{o} {} seq {q}", name(c))).collect();
                println!("        played rows this turn: {rows:?}\n        board: {board:?}; next entry {}", g.usage_next_seq());
            }
        }
    }
    Ok((t.seats().clone(), t.notes().clone()))
}

fn main() {
    let mut records: Vec<PathBuf> = Vec::new();
    let mut usage_file: Option<PathBuf> = None;
    let mut explain: Option<u64> = None;
    let mut quiet = false;
    let mut args = std::env::args().skip(1);
    let usage_text = "card_usage --records DIR|FILE [--records ...] --usage FILE [--explain GAME] [--quiet]";
    while let Some(a) = args.next() {
        let mut val = || args.next().unwrap_or_else(|| fail(&format!("{a} needs a value\n{usage_text}")));
        match a.as_str() {
            "--records" => records.push(PathBuf::from(val())),
            "--usage" => usage_file = Some(PathBuf::from(val())),
            "--explain" => explain = Some(val().parse().unwrap_or_else(|_| fail("--explain GAME (a game id)"))),
            "--quiet" => quiet = true,
            "-h" | "--help" => {
                println!("{usage_text}");
                return;
            }
            other => fail(&format!("unknown argument {other}\n{usage_text}")),
        }
    }
    let usage_file = usage_file.unwrap_or_else(|| fail(usage_text));
    if records.is_empty() {
        fail(usage_text);
    }
    let db = db();
    let mut lines: BTreeMap<u64, Value> = BTreeMap::new();
    let text = std::fs::read_to_string(&usage_file).unwrap_or_else(|e| fail(&format!("{}: {e}", usage_file.display())));
    for (k, line) in text.lines().enumerate().filter(|(_, l)| !l.trim().is_empty()) {
        let v: Value = serde_json::from_str(line).unwrap_or_else(|e| fail(&format!("{}:{}: {e}", usage_file.display(), k + 1)));
        if v["format"].as_str() != Some(usage::FORMAT) {
            fail(&format!("{}:{}: format {:?}", usage_file.display(), k + 1, v["format"]));
        }
        let game = v["game"].as_u64().unwrap_or_else(|| fail("usage line without game"));
        if lines.insert(game, v).is_some() {
            fail(&format!("game {game} has two usage lines"));
        }
    }
    let (mut games, mut same, mut problems) = (0usize, 0usize, Vec::<String>::new());
    let mut beyond = [0usize; 3];
    let mut seen: BTreeSet<u64> = BTreeSet::new();
    for f in record_files(&records) {
        let text = std::fs::read_to_string(&f).unwrap_or_else(|e| fail(&format!("{}: {e}", f.display())));
        for line in text.lines().filter(|l| !l.trim().is_empty()) {
            let game = record::parse_line(line).unwrap_or_else(|e| fail(&format!("{}: {e}", f.display())));
            let id = game.json["game"].as_u64().unwrap_or_else(|| fail("record without game"));
            seen.insert(id);
            if game.status == "error" {
                continue;
            }
            games += 1;
            let at = |what: String| format!("game {id}: {what}");
            let Some(u) = lines.get(&id) else {
                problems.push(at("no usage line".into()));
                continue;
            };
            let hash = usage::moves_sha256(&game.moves);
            if u["moves_sha256"].as_str() != Some(hash.as_str()) {
                problems.push(at("the record's moves are not the usage line's game".into()));
                continue;
            }
            let line_seats: Result<Vec<SeatUsage>, String> = (0..2).map(|k| SeatUsage::from_json(&u["seats"][k])).collect();
            let line_seats = match line_seats {
                Ok(s) => s,
                Err(e) => {
                    problems.push(at(e));
                    continue;
                }
            };
            let (tracked, _) = match track(&db, &game, explain == Some(id)) {
                Ok(t) => t,
                Err(e) => {
                    problems.push(at(e));
                    continue;
                }
            };
            if tracked[..] != line_seats[..] {
                problems.push(at("the tracker over the replay gives other lists than the usage line".into()));
                continue;
            }
            match usage::replayed(db.clone(), &game).and_then(|shown| usage::compare(&tracked, &shown, &db)) {
                Ok(c) => {
                    same += 1;
                    for (k, n) in [c.beyond_played, c.beyond_played_elsewhere, c.beyond_in_play].into_iter().enumerate() {
                        if n > 0 {
                            beyond[k] += 1;
                        }
                    }
                    if !quiet && (c.beyond_played + c.beyond_played_elsewhere + c.beyond_in_play) > 0 {
                        println!("game {id}: beyond the moves: {}", c.to_json());
                    }
                }
                Err(e) => problems.push(at(e)),
            }
        }
    }
    let missing: Vec<u64> = lines.keys().filter(|g| !seen.contains(g)).copied().collect();
    println!(
        "{games} records checked against {}: {same} match the usage line and the replay; games where the lists hold more than \
         the moves show: played {}, played_elsewhere {}, in_play {}; {} usage lines without a record; {} problems",
        usage_file.display(),
        beyond[0],
        beyond[1],
        beyond[2],
        missing.len(),
        problems.len()
    );
    for p in problems.iter().take(20) {
        println!("  {p}");
    }
    if !problems.is_empty() {
        std::process::exit(1);
    }
}
