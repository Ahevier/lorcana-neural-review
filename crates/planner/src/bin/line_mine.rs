//! Nominates unexpected lines from game records (lab planner/COUPLED_LOOP.md section 8, step 1; the rules are
//! crate::lines's module notes), and replays the games that nominated them (step 3's replay).
//!
//! ```text
//! line_mine mine --records PATH [--records PATH ...] [--tasks FILE ...] --out DIR [--known FILE] [--window W]
//!                [--min-wins N] [--min-games N] [--top N] [--no-triples] [--self-pairs] [--kinds K,K,...]
//!                [--keep-forced] [--rank cond|deck] [--resamples R] [--seed S] [--max-game-ids N] [--threads T]
//!                [--limit N]
//! line_mine check --candidates FILE --records PATH [...] [--tasks FILE ...] --out FILE [--sample N] [--threads T]
//! line_mine --identity
//! ```
//!
//! Records: bin az_selfplay's game lines (`lorcana-az-game/1`: their deal is the task with their game id, so give the
//! task files with --tasks), bin eval_games' (`lorcana-rust-eval/1`) and bin selfplay's (`lorcana-rust-selfplay/1`). A
//! PATH that is a folder stands for its `games-*.jsonl` and `eval-*.jsonl` files. Read-only: records are only replayed;
//! a game whose replay fails, or ends otherwise than its record says, is counted and left out.
//!
//! `mine` writes DIR/candidates.jsonl (`lorcana-line-candidates/1`: the top pairs, then the top triples, each ranked by
//! the lower end of its lift's interval) and DIR/summary.json. `check` replays the nominating games of every candidate
//! of FILE (the first N of its `game_ids`; game ids must be unique across the records given) and writes one
//! `lorcana-line-check/1` line per candidate: per game, whether it replayed, whether the replay ended as the record
//! says, and whether the line occurs for that seat in the replay.
use std::collections::{HashMap, HashSet};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use std::time::Instant;

use lorcana_engine::{db, CardDb};
use lorcana_planner::lines::{self, Known, Rank, Result3, SeatGame, Settings, UseKind};
use lorcana_planner::record::{self, ParsedGame};
use lorcana_planner::tasks::{read_tasks, Task};
use serde_json::{json, Value};

const USAGE: &str = "line_mine mine --records PATH [...] [--tasks FILE ...] --out DIR [--known FILE] [--window W] \
[--min-wins N] [--min-games N] [--top N] [--no-triples] [--self-pairs] [--kinds K,K] [--keep-forced] [--rank cond|deck] \
[--resamples R] [--seed S] [--max-game-ids N] [--threads T] [--limit N] | line_mine check --candidates FILE --records PATH \
[...] [--tasks FILE ...] --out FILE [--sample N] [--threads T] | line_mine --identity";

fn fail(msg: &str) -> ! {
    eprintln!("line_mine: {msg}");
    std::process::exit(2)
}

/// The record files a path stands for: itself, or a folder's games-*.jsonl and eval-*.jsonl, sorted.
fn expand(paths: &[String]) -> Vec<PathBuf> {
    let mut out = Vec::new();
    for p in paths {
        let p = PathBuf::from(p);
        if p.is_dir() {
            let mut f: Vec<PathBuf> = std::fs::read_dir(&p)
                .unwrap_or_else(|e| fail(&format!("{}: {e}", p.display())))
                .filter_map(|e| e.ok().map(|e| e.path()))
                .filter(|x| {
                    let n = x.file_name().and_then(|n| n.to_str()).unwrap_or("");
                    (n.starts_with("games-") || n.starts_with("eval-")) && n.ends_with(".jsonl")
                })
                .collect();
            f.sort();
            out.extend(f);
        } else if p.is_file() {
            out.push(p);
        } else {
            fail(&format!("{}: no such file or folder", p.display()));
        }
    }
    out
}

fn read_all_tasks(files: &[String], db: &CardDb) -> HashMap<u64, Task> {
    let mut tasks = HashMap::new();
    for f in files {
        for t in read_tasks(Path::new(f), db).unwrap_or_else(|e| fail(&e)) {
            tasks.insert(t.game, t);
        }
    }
    tasks
}

/// A record line's game, its two decks' kinds, its deal, and whether the combo forcer chose some of its moves.
struct Meta {
    game: u64,
    pair: u64,
    kinds: [String; 2],
    forced: bool,
    winner: Option<u8>,
    completed: bool,
}

fn parse(line: &str, tasks: &HashMap<u64, Task>, db: &Arc<CardDb>) -> Result<(ParsedGame, Meta), String> {
    let mut v: Value = serde_json::from_str(line).map_err(|e| format!("not JSON: {e}"))?;
    let kind = |k: usize| v["deck_kinds"][k].as_str().unwrap_or("").to_string();
    let meta = Meta {
        game: v["game"].as_u64().ok_or("a record without a game id")?,
        pair: v["pair"].as_u64().unwrap_or(0),
        kinds: [kind(0), kind(1)],
        forced: v["combo"]["forced"].as_bool().unwrap_or(false) || v["assisted"].as_u64().unwrap_or(0) > 0,
        winner: v["winner"].as_u64().map(|w| w as u8),
        completed: v["status"].as_str() == Some("completed"),
    };
    let game = match v["format"].as_str() {
        Some("lorcana-az-game/1") => {
            let t = tasks.get(&meta.game).ok_or_else(|| format!("game {}: no task with that game id (give --tasks)", meta.game))?;
            let mut have: Vec<Vec<u64>> = (0..2)
                .map(|k| v["deck_ids"][k].as_array().map(|a| a.iter().filter_map(|x| x.as_u64()).collect()).unwrap_or_default())
                .collect();
            for (k, h) in have.iter_mut().enumerate() {
                let mut want: Vec<u64> = t.decks[k].iter().map(|&c| u64::from(c)).collect();
                want.sort_unstable();
                h.sort_unstable();
                if !h.is_empty() && *h != want {
                    return Err(format!("game {}: deck {k} differs from its task's", meta.game));
                }
            }
            let names = |k: usize| t.decks[k].iter().map(|&c| db.cards[c as usize].full_name.clone()).collect::<Vec<_>>();
            ParsedGame { seed: t.seed, setup: t.setup.clone(), decks: t.decks.clone(), deck_names: [names(0), names(1)],
                         moves: v["moves"].as_array().map(|a| a.iter().filter_map(|m| m.as_u64()).map(|m| m as u16).collect())
                             .unwrap_or_default(),
                         winner: meta.winner, status: v["status"].as_str().unwrap_or("").to_string(),
                         turns: v["turns"].as_u64().unwrap_or(0), rows: Vec::new(), schema_id: None, json: Value::Null }
        }
        Some("lorcana-rust-eval/1") | Some(record::FORMAT) => {
            if v["format"].as_str() != Some(record::FORMAT) {
                v["format"] = json!(record::FORMAT);
                if v.get("rows").is_none() {
                    v["rows"] = json!([]);
                }
            }
            record::parse_line(&v.to_string())?
        }
        other => return Err(format!("game {}: record format {other:?}", meta.game)),
    };
    Ok((game, meta))
}

/// Both seats of one record line, replayed.
fn seat_games(file: u32, line: &str, tasks: &HashMap<u64, Task>, db: &Arc<CardDb>) -> Result<Vec<SeatGame>, String> {
    let (game, meta) = parse(line, tasks, db)?;
    let x = lines::extract(db.clone(), &game).map_err(|e| format!("game {}: {e}", meta.game))?;
    if meta.completed && x.winner != meta.winner {
        return Err(format!("game {}: the replay ends with winner {:?}, the record says {:?}", meta.game, x.winner, meta.winner));
    }
    let rows = Arc::new(x.rows);
    let mut out = Vec::new();
    let [u0, u1] = x.uses;
    let [b0, b1] = x.boards;
    for (seat, (uses, boards)) in [(u0, b0), (u1, b1)].into_iter().enumerate() {
        let result = match (meta.completed, meta.winner) {
            (true, Some(w)) if w as usize == seat => Result3::Win,
            (true, Some(_)) => Result3::Loss,
            _ => Result3::Other,
        };
        out.push(SeatGame { game: meta.game, cluster: meta.pair, seat: seat as u8, file, result, forced: meta.forced,
                            kind: meta.kinds[seat].clone(), cards: game.decks[seat].clone(), uses, boards, rows: rows.clone() });
    }
    Ok(out)
}

/// Every record line of `files` (with its file index), the first `limit`.
fn read_lines(files: &[PathBuf], limit: usize) -> Vec<(u32, String)> {
    let mut out = Vec::new();
    for (i, f) in files.iter().enumerate() {
        let text = std::fs::read_to_string(f).unwrap_or_else(|e| fail(&format!("{}: {e}", f.display())));
        for l in text.lines().filter(|l| !l.trim().is_empty()) {
            if out.len() >= limit {
                return out;
            }
            out.push((i as u32, l.to_string()));
        }
    }
    out
}

/// Replays `lines` on `threads` threads: the seat-games in line order, and the failures.
fn replay_all(lines: &[(u32, String)], tasks: &HashMap<u64, Task>, db: &Arc<CardDb>, threads: usize) -> (Vec<SeatGame>, Vec<String>) {
    let next = AtomicUsize::new(0);
    let mut parts: Vec<Vec<(usize, Result<Vec<SeatGame>, String>)>> = Vec::new();
    std::thread::scope(|sc| {
        let hs: Vec<_> = (0..threads.max(1))
            .map(|_| {
                sc.spawn(|| {
                    let mut mine = Vec::new();
                    loop {
                        let i = next.fetch_add(1, Ordering::SeqCst);
                        if i >= lines.len() {
                            return mine;
                        }
                        let (f, l) = &lines[i];
                        mine.push((i, seat_games(*f, l, tasks, db)));
                    }
                })
            })
            .collect();
        for h in hs {
            parts.push(h.join().expect("a replay thread panicked"));
        }
    });
    let mut all: Vec<(usize, Result<Vec<SeatGame>, String>)> = parts.into_iter().flatten().collect();
    all.sort_by_key(|x| x.0);
    let (mut seats, mut failed) = (Vec::new(), Vec::new());
    for (_, r) in all {
        match r {
            Ok(s) => seats.extend(s),
            Err(e) => failed.push(e),
        }
    }
    (seats, failed)
}

struct Args {
    cmd: String,
    records: Vec<String>,
    tasks: Vec<String>,
    out: Option<String>,
    known: Option<String>,
    candidates: Option<String>,
    sample: usize,
    threads: usize,
    limit: usize,
    s: Settings,
}

fn parse_args() -> Args {
    let mut a = Args { cmd: String::new(), records: Vec::new(), tasks: Vec::new(), out: None, known: None, candidates: None,
                       sample: 5, threads: 4, limit: usize::MAX, s: Settings::default() };
    let mut it = std::env::args().skip(1);
    while let Some(x) = it.next() {
        let mut val = |name: &str| it.next().unwrap_or_else(|| fail(&format!("{name} needs a value\n{USAGE}")));
        fn num<T: std::str::FromStr>(name: &str, v: String) -> T {
            v.parse().unwrap_or_else(|_| fail(&format!("{name}: not a number: {v}")))
        }
        match x.as_str() {
            "mine" | "check" if a.cmd.is_empty() => a.cmd = x,
            "--identity" => {
                println!("{}", record::engine_identity());
                std::process::exit(0)
            }
            "--records" => a.records.push(val("--records")),
            "--tasks" => a.tasks.push(val("--tasks")),
            "--out" => a.out = Some(val("--out")),
            "--known" => a.known = Some(val("--known")),
            "--candidates" => a.candidates = Some(val("--candidates")),
            "--sample" => a.sample = num("--sample", val("--sample")),
            "--threads" => a.threads = num("--threads", val("--threads")),
            "--limit" => a.limit = num("--limit", val("--limit")),
            "--window" => a.s.window = num("--window", val("--window")),
            "--min-wins" => a.s.min_wins = num("--min-wins", val("--min-wins")),
            "--min-games" => a.s.min_games = num("--min-games", val("--min-games")),
            "--top" => a.s.top = num("--top", val("--top")),
            "--no-triples" => a.s.triples = false,
            "--self-pairs" => a.s.self_pairs = true,
            "--keep-forced" => a.s.keep_forced = true,
            "--kinds" => {
                a.s.kinds = val("--kinds")
                    .split(',')
                    .filter(|k| !k.is_empty())
                    .map(|k| UseKind::parse(k).unwrap_or_else(|| fail(&format!("--kinds: unknown use kind {k:?}"))))
                    .collect()
            }
            "--rank" => {
                a.s.rank = match val("--rank").as_str() {
                    "cond" => Rank::Cond,
                    "deck" => Rank::Deck,
                    v => fail(&format!("--rank cond|deck, not {v}")),
                }
            }
            "--resamples" => a.s.resamples = num("--resamples", val("--resamples")),
            "--seed" => a.s.seed = num("--seed", val("--seed")),
            "--max-game-ids" => a.s.max_game_ids = num("--max-game-ids", val("--max-game-ids")),
            "-h" | "--help" => {
                println!("{USAGE}");
                std::process::exit(0)
            }
            other => fail(&format!("unknown argument {other}\n{USAGE}")),
        }
    }
    if a.cmd.is_empty() || a.records.is_empty() || a.out.is_none() {
        fail(USAGE);
    }
    if a.s.kinds.is_empty() || a.s.min_games < a.s.min_wins {
        fail("--kinds needs at least one kind, and --min-games must be at least --min-wins");
    }
    a
}

fn main() {
    let a = parse_args();
    let db = db();
    let t0 = Instant::now();
    let files = expand(&a.records);
    if files.is_empty() {
        fail("no record files");
    }
    let tasks = read_all_tasks(&a.tasks, &db);
    let names: Vec<String> = files.iter().map(|f| f.display().to_string()).collect();
    match a.cmd.as_str() {
        "mine" => mine_cmd(&a, &db, &files, &names, &tasks, t0),
        _ => check_cmd(&a, &db, &files, &names, &tasks),
    }
}

fn mine_cmd(a: &Args, db: &Arc<CardDb>, files: &[PathBuf], names: &[String], tasks: &HashMap<u64, Task>, t0: Instant) {
    let out = PathBuf::from(a.out.as_ref().expect("checked"));
    std::fs::create_dir_all(&out).unwrap_or_else(|e| fail(&format!("{}: {e}", out.display())));
    let known = match &a.known {
        Some(k) => Known::load(Path::new(k), db).unwrap_or_else(|e| fail(&e)),
        None => Known::default(),
    };
    let lines_ = read_lines(files, a.limit);
    let (seats, failed) = replay_all(&lines_, tasks, db, a.threads);
    let replay_s = t0.elapsed().as_secs_f64();
    let (cands, st) = lines::mine(&seats, &known, &a.s);
    let mut w = std::io::BufWriter::new(std::fs::File::create(out.join("candidates.jsonl")).unwrap_or_else(|e| fail(&e.to_string())));
    for c in &cands {
        writeln!(w, "{}", lines::candidate_json(c, &seats, db, names, &a.s)).unwrap_or_else(|e| fail(&e.to_string()));
    }
    drop(w);
    let summary = json!({
        "format": lines::SUMMARY_FORMAT,
        "engine": record::engine_identity(),
        "records": names,
        "tasks": a.tasks,
        "known": a.known.as_ref().map(|k| json!({"file": k, "packages": known.ids.len(), "member_names_not_in_this_build": known.unknown_names})),
        "games_read": lines_.len(),
        "games_replayed": lines_.len() - failed.len(),
        "replay_failures": failed.len(),
        "replay_failures_first": failed.iter().take(10).collect::<Vec<_>>(),
        "counts": st.to_json(),
        "candidates": {"pairs": cands.iter().filter(|c| c.line.len() == 2).count(), "triples": cands.iter().filter(|c| c.line.len() == 3).count()},
        "settings": a.s.to_json(),
        "rules": "crates/planner/src/lines.rs module notes: uses, lines, the population lift and its Katz interval, the deck lift, the deal bootstrap, known packages left out",
        "seconds": {"replay": (replay_s * 10.0).round() / 10.0, "total": (t0.elapsed().as_secs_f64() * 10.0).round() / 10.0},
    });
    std::fs::write(out.join("summary.json"), serde_json::to_string_pretty(&summary).unwrap() + "\n").unwrap_or_else(|e| fail(&e.to_string()));
    println!("line_mine: {} games replayed ({} failed), {} seat-games counted ({} wins, {} losses), {} pair keys, {} supported ({} known); \
              {} triple keys, {} supported ({} known); {} candidates in {:.1}s",
             lines_.len() - failed.len(), failed.len(), st.seat_games, st.wins, st.losses, st.pair_keys, st.pairs_supported,
             st.pairs_known, st.triple_keys, st.triples_supported, st.triples_known, cands.len(), t0.elapsed().as_secs_f64());
}

fn check_cmd(a: &Args, db: &Arc<CardDb>, files: &[PathBuf], names: &[String], tasks: &HashMap<u64, Task>) {
    let cfile = a.candidates.as_ref().unwrap_or_else(|| fail("check needs --candidates FILE"));
    let text = std::fs::read_to_string(cfile).unwrap_or_else(|e| fail(&format!("{cfile}: {e}")));
    let cands: Vec<Value> = text.lines().filter(|l| !l.trim().is_empty())
        .map(|l| serde_json::from_str(l).unwrap_or_else(|e| fail(&format!("{cfile}: {e}"))))
        .collect();
    let mut wanted: HashSet<u64> = HashSet::new();
    for c in &cands {
        for g in c["game_ids"].as_array().map(|x| x.iter().take(a.sample).collect::<Vec<_>>()).unwrap_or_default() {
            if let Some(id) = g["game"].as_u64() {
                wanted.insert(id);
            }
        }
    }
    // the record lines of the wanted games
    let mut found: HashMap<u64, (u32, String)> = HashMap::new();
    for (i, f) in files.iter().enumerate() {
        let text = std::fs::read_to_string(f).unwrap_or_else(|e| fail(&format!("{}: {e}", f.display())));
        for l in text.lines().filter(|l| !l.trim().is_empty()) {
            let id = serde_json::from_str::<Value>(l).ok().and_then(|v| v["game"].as_u64());
            if let Some(id) = id.filter(|id| wanted.contains(id)) {
                found.entry(id).or_insert((i as u32, l.to_string()));
            }
        }
    }
    let out = PathBuf::from(a.out.as_ref().expect("checked"));
    let mut w = std::io::BufWriter::new(std::fs::File::create(&out).unwrap_or_else(|e| fail(&format!("{}: {e}", out.display()))));
    let mut cache: HashMap<u64, Result<Vec<SeatGame>, String>> = HashMap::new();
    for c in &cands {
        let window = c["window"].as_u64().unwrap_or(u64::from(a.s.window)) as u16;
        let kinds: Vec<UseKind> = c["kinds"].as_array()
            .map(|k| k.iter().filter_map(|x| x.as_str().and_then(UseKind::parse)).collect())
            .unwrap_or_else(|| a.s.kinds.clone());
        let line: Vec<u32> = c["steps"].as_array().unwrap_or(&Vec::new()).iter()
            .filter_map(|s| Some(lines::ukey(UseKind::parse(s["use"].as_str()?)?, s["card_id"].as_u64()? as u16)))
            .collect();
        let mut checked = Vec::new();
        for g in c["game_ids"].as_array().map(|x| x.iter().take(a.sample).collect::<Vec<_>>()).unwrap_or_default() {
            let (Some(id), Some(seat)) = (g["game"].as_u64(), g["seat"].as_u64()) else { continue };
            let Some((fi, l)) = found.get(&id) else {
                checked.push(json!({"game": id, "seat": seat, "replayed": false, "error": "the game is not in the records given"}));
                continue;
            };
            let r = cache.entry(id).or_insert_with(|| seat_games(*fi, l, tasks, db));
            match r {
                Err(e) => checked.push(json!({"game": id, "seat": seat, "file": names[*fi as usize], "replayed": false, "error": e})),
                Ok(sgs) => {
                    let sg = &sgs[seat as usize];
                    let uses: Vec<lines::Use> = sg.uses.iter().copied().filter(|u| kinds.contains(&u.kind)).collect();
                    let occ = lines::occurs(&uses, &line, window);
                    checked.push(json!({"game": id, "seat": seat, "file": names[*fi as usize], "replayed": true,
                                        "outcome_matches": true, "won": sg.result == Result3::Win,
                                        "line_found": occ.is_some(),
                                        "plies": occ.map(|o| o.iter().map(|&k| uses[k].ply).collect::<Vec<_>>())}));
                }
            }
        }
        let n = checked.len();
        let ok = |k: &str| checked.iter().filter(|x| x[k].as_bool() == Some(true)).count();
        let (rep, found_n) = (ok("replayed"), ok("line_found"));
        writeln!(w, "{}", json!({"format": lines::CHECK_FORMAT, "id": c["id"], "description": c["description"], "games": n,
                                 "replayed": rep, "line_found": found_n, "all_ok": n > 0 && rep == n && found_n == n,
                                 "checked": checked, "engine": record::engine_identity(),
                                 "what": "each nominating game replayed from its deal and moves (crate::record::replay): replayed = the replay \
                                          ran and ended with the record's winner; line_found = the line's uses occur in order within its \
                                          window for that seat"}))
            .unwrap_or_else(|e| fail(&e.to_string()));
    }
    println!("line_mine check: {} candidates, {} games replayed", cands.len(), cache.len());
}
