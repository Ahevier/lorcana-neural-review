//! cardnet_reencode: stored az_selfplay games (AzNet or legacy CardNet) as CardNet training records (docs/CARDNET.md 4,
//! "Bootstrap").
//!
//! ```text
//! cardnet_reencode --selfplay DIR [--selfplay DIR ...] --tasks FILE [--tasks FILE ...] --encoder ENC.json --out DIR
//!                  [--moves-version 4|5|6] [--preview] [--combo-links FILE] [--limit GAMES] [--threads T]
//! ```
//!
//! DIR: an az_selfplay output folder (run.json, games-NN.jsonl, dec-NN.bin, mov-NN.bin). The tasks are the files the
//! games were played from (a self-play game line holds no deal). `--encoder`: the observer's (the champion's encoder:
//! the move codes' card rows and the champion's numbers).
//!
//! Each finished game with recorded decisions is replayed from its task and its moves, the game's knowledge tracking on
//! (as every dealt game has it), so an observation holds what the mover saw (perfect memory). At every recorded decision
//! it writes the mover's observation of the real game (`cardnet::obs`; it equals the observation of any re-dealt copy
//! the search ran on: only what the mover may know), and for each recorded move its `MoveObs`: the recorded `MoveCode`
//! is matched by equality to a legal move's code (`Observer::moves_of`, move features version 4, on the real game; each
//! legal move matched once, in the recorded order), which gives its actor and target entities. Records of version 1 to 3
//! are matched on the fields they hold; version 5's effect previews were made on the searched copy, so they are left out
//! of the match and kept from the record (`--preview`, which needs version 5 records, writes them). It keeps the
//! original visit counts, the search's root value and the game's result exactly as az_selfplay recorded them, and sets
//! `played` from the game's move list (the move played among the recorded moves, or NO_MOVE) and `assisted` by running
//! forced practice (crate::combo, the run's links or `--combo-links`) alongside the replay of a forced game. Nothing is
//! searched again.
//!
//! A game fails if its replay does not reach a recorded decision with the recorded mover and number of legal moves, a
//! recorded move matches no legal move, a forced move is not the move played, or a decision lies beyond the last move;
//! a failed game writes no record. The exit status is 1 if any game failed.
//!
//! Output: `DIR/obs-NN.cnr` (crate::cardnet::record, one file per input shard, in input order; records game by game in
//! the games file's order, each game's in ply order) and `DIR/run.json` (sources, counts, failures).
//!
//! Public-effects contract: every position is reconstructed by replay, never by
//! treating missing old effects as empty. Current V6 move inputs are the default;
//! `--moves-version 4|5` explicitly requests legacy move features. Legacy CardNet
//! records supply the original search targets. If old move features alias newly
//! distinct actions, that game fails rather than guessing the target assignment.
use std::collections::HashMap;
use std::io::{BufRead, BufWriter, Write};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Instant;

use lorcana_engine::{db, CardDb};
use lorcana_planner::az::{move_record_len, read_move_record, MoveCode, MOVES_V1, MOVES_V2, MOVES_V3, MOVES_V4, MOVES_V5};
use lorcana_planner::cardnet::obs::{Observer, N_SCALARS};
use lorcana_planner::cardnet::record::{self, ObsRecord, Origin, NO_MOVE};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet::{move_nums, move_nums_v6, MoveObs, MOVES_V6, ENTITY_DYN, N_ZONES};
use lorcana_planner::cardnet_pilot;
use lorcana_planner::combo;
use lorcana_planner::encode::Encoder;
use lorcana_planner::net::sha256_file;
use lorcana_planner::tasks::{read_tasks, Task};
use serde_json::{json, Value};

const DEC_LEN: usize = 32;
const USAGE: &str = "cardnet_reencode --selfplay DIR [--selfplay DIR ...] --tasks FILE [--tasks FILE ...] --encoder ENC.json --out DIR \
[--moves-version 4|5|6] [--preview] [--combo-links FILE] [--limit GAMES] [--threads T]";

fn fail(msg: &str) -> ! {
    eprintln!("cardnet_reencode: {msg}");
    std::process::exit(2)
}

/// One recorded decision of a stored game.
struct Dec {
    ply: u32,
    mover: u8,
    z: f32,
    legal: u16,
    root: f32,
    moves: Vec<(MoveCode, u16)>,
    card: Option<ObsRecord>,
}

/// One input shard: a self-play folder's worker NN, with its run's record version and forced practice.
struct Shard {
    dir: PathBuf,
    nn: String,
    version: u8,
    links: Arc<Vec<combo::Link>>,
    cardnet: bool,
}

/// The decisions of one shard's files, by game, in ply order.
fn decisions(dir: &Path, nn: &str, version: u8, cardnet: bool) -> Result<HashMap<u64, Vec<Dec>>, String> {
    if cardnet {
        let mut out: HashMap<u64, Vec<Dec>> = HashMap::new();
        for r in record::read_file(dir.join(format!("obs-{nn}.cnr"))).map_err(|e|e.to_string())? {
            if r.origin.is_practice() { return Err("cannot reconstruct a practice position from a self-play trajectory".into()); }
            out.entry(r.game).or_default().push(Dec {ply:r.ply,mover:r.mover,z:r.z,legal:r.legal,
                root:r.root_value,moves:Vec::new(),card:Some(r)});
        }
        for ds in out.values_mut() { ds.sort_by_key(|d|d.ply); }
        return Ok(out);
    }
    let read = |name: String| std::fs::read(dir.join(&name)).map_err(|e| format!("{}: {e}", dir.join(name).display()));
    let dec = read(format!("dec-{nn}.bin"))?;
    let mov = read(format!("mov-{nn}.bin"))?;
    if dec.len() % DEC_LEN != 0 {
        return Err(format!("{}: dec-{nn}.bin is not whole records", dir.display()));
    }
    let ml = move_record_len(version);
    let mut out: HashMap<u64, Vec<Dec>> = HashMap::new();
    let mut mi = 0usize;
    for r in dec.chunks_exact(DEC_LEN) {
        let game = u64::from_le_bytes(r[0..8].try_into().expect("8 bytes"));
        let ply = u32::from_le_bytes(r[8..12].try_into().expect("4 bytes"));
        let n = u16::from_le_bytes([r[14], r[15]]) as usize;
        let legal = u16::from_le_bytes([r[18], r[19]]);
        let root = f32::from_le_bytes(r[20..24].try_into().expect("4 bytes"));
        if mi + n * ml > mov.len() {
            return Err(format!("{}: mov-{nn}.bin is shorter than its decisions say", dir.display()));
        }
        let moves = (0..n).map(|k| read_move_record(&mov[mi + k * ml..mi + (k + 1) * ml], version)).collect();
        mi += n * ml;
        out.entry(game).or_default().push(Dec { ply, mover: r[12], z: f32::from(r[13] as i8), legal, root, moves,card:None });
    }
    if mi != mov.len() {
        return Err(format!("{}: mov-{nn}.bin holds {} bytes, the decisions name {mi}", dir.display(), mov.len()));
    }
    for v in out.values_mut() {
        v.sort_by_key(|d| d.ply);
    }
    Ok(out)
}

/// Compare exactly the old visible move features (numbers at their recorded f16
/// precision). A v5 preview came from a sampled world, so is not a replay key.
fn same_card_move(a: &MoveObs,b: &MoveObs,version:u8)->bool {
    let n=if version==MOVES_V5 {move_nums(false)} else {a.nums.len()};
    a.kind==b.kind && a.cards==b.cards && a.actor==b.actor && a.target==b.target
        && b.nums.len()>=n && a.nums.len()>=n
        && (0..n).all(|i|record::half(a.nums[i])==record::half(b.nums[i]))
}

/// Whether a recorded code of move features `version` is the code `real` a legal move has on the real game: the fields
/// the version records, version 5's previews (made on the searched copy) left out.
fn same(rec: &MoveCode, real: &MoveCode, version: u8) -> bool {
    let v1 = rec.kind == real.kind && rec.flag == real.flag && rec.extra == real.extra && rec.src == real.src && rec.dst == real.dst;
    if version < MOVES_V2 || !v1 {
        return v1;
    }
    let v2 = rec.ctx == real.ctx && rec.pick == real.pick && rec.about == real.about && rec.aux == real.aux && rec.damage == real.damage
        && rec.willpower == real.willpower && rec.tflags == real.tflags && rec.nval == real.nval && rec.zone == real.zone;
    if version < MOVES_V3 || !v2 {
        return v2;
    }
    let v3 = rec.fight == real.fight && rec.to_def == real.to_def && rec.to_atk == real.to_atk;
    if version < MOVES_V4 || !v3 {
        return v3;
    }
    rec.actor == real.actor && rec.target == real.target && rec.exposed == real.exposed && rec.exposed_free == real.exposed_free
}

#[derive(Default)]
struct Counts {
    games: usize,
    failed: usize,
    skipped: usize,
    decisions: usize,
    assisted: usize,
    played_none: usize,
    failures: Vec<String>,
}

/// Re-encodes one shard into `out` (at most `limit` games); the counts.
fn shard(s: &Shard, tasks: &HashMap<u64, Task>, db: &Arc<CardDb>, observer: &Observer, version: u8, out: &Path, limit: usize) -> Result<Counts, String> {
    let preview=version==MOVES_V5;
    let mut decs = decisions(&s.dir, &s.nn, s.version,s.cardnet)?;
    let games_path = s.dir.join(format!("games-{}.jsonl", s.nn));
    let f = std::io::BufReader::new(std::fs::File::open(&games_path).map_err(|e| format!("{}: {e}", games_path.display()))?);
    let mut w = BufWriter::new(std::fs::File::create(out).map_err(|e| format!("{}: {e}", out.display()))?);
    let mut c = Counts::default();
    let mut real: Vec<(MoveCode, lorcana_planner::cardnet::MoveObs)> = Vec::new();
    for line in f.lines() {
        let line = line.map_err(|e| format!("{}: {e}", games_path.display()))?;
        if line.trim().is_empty() {
            continue;
        }
        if c.games + c.failed >= limit {
            break;
        }
        let v: Value = serde_json::from_str(&line).map_err(|e| format!("{}: {e}", games_path.display()))?;
        let Some(id) = v["game"].as_u64() else { continue };
        let Some(ds) = decs.remove(&id) else {
            c.skipped += 1; // a game with no recorded decision (unfinished, errored, or nothing searched)
            continue;
        };
        let fail_game = |why: String, c: &mut Counts| {
            c.failed += 1;
            if c.failures.len() < 50 {
                c.failures.push(format!("{}: game {id}: {why}", games_path.display()));
            }
        };
        let Some(t) = tasks.get(&id) else {
            fail_game("no task with that game id (give --tasks)".into(), &mut c);
            continue;
        };
        if v["decisions"].as_u64().is_some_and(|n| n as usize != ds.len()) {
            fail_game(format!("the game line says {} decisions, the records hold {}", v["decisions"], ds.len()), &mut c);
            continue;
        }
        let moves: Vec<u16> = v["moves"].as_array().map(|a| a.iter().filter_map(|m| m.as_u64()).map(|m| m as u16).collect()).unwrap_or_default();
        let forced = v["combo"]["forced"].as_bool().unwrap_or(false);
        if forced && s.links.is_empty() {
            fail_game("a forced game, and no links to replay its forced practice (give --combo-links)".into(), &mut c);
            continue;
        }
        let mut forcer = combo::Forcer::new(&s.links);
        let mut g = t.setup.deal(db.clone(), &t.decks, t.seed);
        if !g.know_tracking() {
            return Err("a dealt game without knowledge tracking (the engine's constructors start it on)".into());
        }
        let mut recs: Vec<ObsRecord> = Vec::with_capacity(ds.len());
        let mut di = 0usize;
        let mut bad: Option<String> = None;
        'plies: for (ply, &k) in moves.iter().enumerate() {
            let legal = g.legal();
            let legal = legal.as_slice();
            let me = g.to_move();
            let force = if forced { forcer.next(&g, me, legal) } else { None };
            if let Some(f) = force {
                if f != usize::from(k) {
                    bad = Some(format!("ply {ply}: forced practice plays move {f}, the game played {k}"));
                    break;
                }
            }
            while di < ds.len() && ds[di].ply as usize == ply {
                let d = &ds[di];
                if me != d.mover || legal.len() != usize::from(d.legal) {
                    bad = Some(format!("ply {ply}: the record's mover {} and {} legal moves, the game's {me} and {}", d.mover, d.legal, legal.len()));
                    break 'plies;
                }
                observer.moves_of_version(&g, me, legal,version,&mut real);
                let mut used = vec![false; legal.len()];
                let mut matched = Vec::with_capacity(d.moves.len());
                if let Some(old)=&d.card {
                    let mut old_real=Vec::new();
                    observer.moves_of_version(&g,me,legal,s.version,&mut old_real);
                    for (old_index,rec) in old.moves.iter().enumerate() {
                        let candidates: Vec<_>=(0..legal.len()).filter(|&j|!used[j] && same_card_move(rec,&old_real[j].1,s.version)).collect();
                        let preferred=if usize::from(old.played)==old_index { candidates.iter().find(|&&j|j==usize::from(k)) }else{None};
                        let Some(&j)=preferred.or_else(||candidates.first()) else {
                            bad=Some(format!("ply {ply}: legacy CardNet move has no exact replay match"));break 'plies;
                        };
                        // An old collision may hide newly distinct actions. Never guess
                        // which target the old search labelled; a fresh collection is needed.
                        if candidates.iter().any(|&i|real[i].1!=real[j].1) {
                            bad=Some(format!("ply {ply}: ambiguous legacy move aliases newly distinct actions; recollect targets"));break 'plies;
                        }
                        used[j]=true;matched.push(j);
                    }
                } else { for (rec, _) in &d.moves {
                    let Some(j) = (0..legal.len()).find(|&j| !used[j] && same(rec, &real[j].0, s.version)) else {
                        bad = Some(format!("ply {ply}: the recorded move {rec:?} is no legal move's code"));
                        break 'plies;
                    };
                    used[j] = true;
                    matched.push(j);
                } }
                let mobs = if let Some(old)=&d.card {
                    matched.iter().enumerate().map(|(i,&j)| {
                        let mut m=real[j].1.clone();
                        if preview {m.nums[move_nums(false)..].copy_from_slice(&old.moves[i].nums[move_nums(false)..]);}
                        m
                    }).collect()
                } else { d
                    .moves
                    .iter()
                    .zip(&matched)
                    .map(|((rec, _), &j)| {
                        // the policy's view: version 5's previews from the record (the searched copy's), else the real
                        // game's code (equal to the record's on the fields it holds); entities from the legal move
                        let mut m = if preview { observer.move_obs(rec, true) } else { real[j].1.clone() };
                        m.actor = real[j].1.actor;
                        m.target = real[j].1.target;
                        m
                    })
                    .collect() };
                let played = matched.iter().position(|&j| j == usize::from(k)).map_or(NO_MOVE, |p| p as u16);
                c.played_none += usize::from(played == NO_MOVE);
                recs.push(ObsRecord {
                    game: id,
                    ply: d.ply,
                    mover: d.mover,
                    legal: d.legal,
                    root_value: d.root,
                    z: d.z,
                    played,
                    origin: d.card.as_ref().map_or_else(||Origin::of_selfplay(force.is_some()),|r|r.origin),
                    obs: observer.observe(&g, me),
                    moves: mobs,
                    visits: d.card.as_ref().map_or_else(||d.moves.iter().map(|&(_, n)| n).collect(),|r|r.visits.clone()),
                });
                di += 1;
            }
            let Some(&mv) = legal.get(usize::from(k)) else {
                bad = Some(format!("ply {ply}: move {k} of {} legal moves", legal.len()));
                break;
            };
            g.apply(mv);
        }
        if bad.is_none() && di != ds.len() {
            bad = Some(format!("{} recorded decisions after the last move", ds.len() - di));
        }
        if let Some(why) = bad {
            fail_game(why, &mut c);
            continue;
        }
        for r in &recs {
            record::write(&mut w, r).map_err(|e| format!("{}: {e}", out.display()))?;
        }
        c.games += 1;
        c.decisions += recs.len();
        c.assisted += recs.iter().filter(|r| r.assisted()).count();
    }
    w.flush().map_err(|e| format!("{}: {e}", out.display()))?;
    Ok(c)
}

fn main() {
    let mut args = std::env::args().skip(1);
    let (mut dirs, mut task_files, mut enc, mut out) = (Vec::<PathBuf>::new(), Vec::<PathBuf>::new(), None::<PathBuf>, None::<PathBuf>);
    let (mut preview, mut limit, mut links_override) = (false, usize::MAX, None::<PathBuf>);
    let mut output_version=None::<u8>;
    let mut threads = std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4).saturating_sub(2).max(1);
    while let Some(a) = args.next() {
        let mut val = |name: &str| args.next().unwrap_or_else(|| fail(&format!("{name} needs a value\n{USAGE}")));
        match a.as_str() {
            "--selfplay" => dirs.push(PathBuf::from(val("--selfplay"))),
            "--tasks" => task_files.push(PathBuf::from(val("--tasks"))),
            "--encoder" => enc = Some(PathBuf::from(val("--encoder"))),
            "--out" => out = Some(PathBuf::from(val("--out"))),
            "--combo-links" => links_override = Some(PathBuf::from(val("--combo-links"))),
            "--limit" => limit = val("--limit").parse().unwrap_or_else(|_| fail("--limit GAMES")),
            "--threads" => threads = val("--threads").parse().unwrap_or_else(|_| fail("--threads T")),
            "--preview" => preview = true,
            "--moves-version" => output_version=Some(val("--moves-version").parse().unwrap_or_else(|_|fail("--moves-version 4|5|6"))),
            "-h" | "--help" => {
                println!("{USAGE}");
                return;
            }
            other => fail(&format!("unknown argument {other}\n{USAGE}")),
        }
    }
    let output_version=output_version.unwrap_or(if preview {MOVES_V5} else {MOVES_V6});
    if ![MOVES_V4,MOVES_V5,MOVES_V6].contains(&output_version) || (preview && output_version!=MOVES_V5) {
        fail("output move version must be 4,5 or6; --preview requires5");
    }
    preview=output_version==MOVES_V5;
    let enc_path = enc.unwrap_or_else(|| fail(&format!("--encoder ENC.json is required\n{USAGE}")));
    let out = out.unwrap_or_else(|| fail(&format!("--out DIR is required\n{USAGE}")));
    if dirs.is_empty() || task_files.is_empty() {
        fail(&format!("--selfplay DIR and --tasks FILE are required\n{USAGE}"));
    }
    if std::fs::read_dir(&out).map(|mut d| d.next().is_some()).unwrap_or(false) {
        fail(&format!("{} is not empty; records are written to a new folder", out.display()));
    }
    let t0 = Instant::now();
    let db = db();
    let encoder = Encoder::try_load_with_db(&enc_path, db.clone()).unwrap_or_else(|e| fail(&e));
    let tokens = CardTokens::builtin();
    let observer = Observer::new(&encoder, &tokens);
    let mut tasks: HashMap<u64, Task> = HashMap::new();
    for f in &task_files {
        for t in read_tasks(f, &db).unwrap_or_else(|e| fail(&e)) {
            tasks.insert(t.game, t);
        }
    }
    // the input shards, with each run's record version and forced practice
    let mut shards: Vec<Shard> = Vec::new();
    let mut runs = Vec::new();
    for dir in &dirs {
        let run: Value = serde_json::from_slice(&std::fs::read(dir.join("run.json")).unwrap_or_else(|e| fail(&format!("{}: {e}", dir.display()))))
            .unwrap_or_else(|e| fail(&format!("{}: {e}", dir.display())));
        let cardnet=match run["format"].as_str() {
            Some("lorcana-az-selfplay/1")=>false,
            Some("lorcana-cardnet-selfplay/1")=>true,
            _=>fail(&format!("{}: unsupported self-play format {:?}",dir.display(),run["format"])),
        };
        let version = run["records"]["mov_version"].as_u64().or_else(|| run["moves"].as_u64()).unwrap_or(1) as u8;
        if !(MOVES_V1..=if cardnet {MOVES_V6}else{MOVES_V5}).contains(&version) {
            fail(&format!("{}: move records version {version}", dir.display()));
        }
        if preview && version != MOVES_V5 {
            fail(&format!("{}: --preview needs version 5 records (their effect previews); these are version {version}", dir.display()));
        }
        let links = match (&links_override, run["combo"]["links"].as_str()) {
            (Some(f), _) => combo::load_links(f, &db).unwrap_or_else(|e| fail(&e)),
            (None, Some(f)) if run["combo"]["force"].as_f64().unwrap_or(0.0) > 0.0 => combo::load_links(Path::new(f), &db)
                .unwrap_or_else(|e| fail(&format!("{e} (the run's links; give --combo-links)"))),
            _ => Vec::new(),
        };
        let links = Arc::new(links);
        let mut nns: Vec<String> = std::fs::read_dir(dir)
            .unwrap_or_else(|e| fail(&format!("{}: {e}", dir.display())))
            .filter_map(|e| {
                let n = e.ok()?.file_name().into_string().ok()?;
                Some(n.strip_prefix("games-")?.strip_suffix(".jsonl")?.to_string())
            })
            .collect();
        nns.sort();
        runs.push(json!({"dir": dir.display().to_string(), "records_version": version, "cardnet":cardnet,"shards": nns.len(), "links": links.len(),
                         "net_sha256": run["net"]["sha256"], "made_by": run["made_by"]}));
        shards.extend(nns.into_iter().map(|nn| Shard { dir: dir.clone(), nn, version, links: links.clone(),cardnet }));
    }
    std::fs::create_dir_all(&out).unwrap_or_else(|e| fail(&format!("{}: {e}", out.display())));
    let outs: Vec<PathBuf> = (0..shards.len()).map(|i| out.join(format!("obs-{i:02}.cnr"))).collect();
    // shards in parallel, unless a game limit asks for them in order
    let threads = if limit == usize::MAX { threads.max(1).min(shards.len().max(1)) } else { 1 };
    let mut results: Vec<Option<Result<Counts, String>>> = (0..shards.len()).map(|_| None).collect();
    let mut left = limit;
    if threads == 1 {
        for (i, s) in shards.iter().enumerate() {
            let r = shard(s, &tasks, &db, &observer, output_version, &outs[i], left);
            if let Ok(c) = &r {
                left = left.saturating_sub(c.games + c.failed);
            }
            results[i] = Some(r);
        }
    } else {
        std::thread::scope(|sc| {
            let handles: Vec<_> = (0..threads)
                .map(|t| {
                    let (shards, tasks, db, observer, outs) = (&shards, &tasks, &db, &observer, &outs);
                    sc.spawn(move || {
                        (t..shards.len()).step_by(threads).map(|i| (i, shard(&shards[i], tasks, db, observer, output_version, &outs[i], usize::MAX))).collect::<Vec<_>>()
                    })
                })
                .collect();
            for h in handles {
                for (i, r) in h.join().expect("a shard panicked") {
                    results[i] = Some(r);
                }
            }
        });
    }
    let mut total = Counts::default();
    let mut per_shard = Vec::new();
    for (i, r) in results.into_iter().enumerate() {
        let c = r.expect("every shard ran").unwrap_or_else(|e| fail(&e));
        per_shard.push(json!({"shard": format!("{}/games-{}.jsonl", shards[i].dir.display(), shards[i].nn), "out": outs[i].display().to_string(),
                              "games": c.games, "failed": c.failed, "skipped": c.skipped, "decisions": c.decisions, "assisted": c.assisted}));
        total.games += c.games;
        total.failed += c.failed;
        total.skipped += c.skipped;
        total.decisions += c.decisions;
        total.assisted += c.assisted;
        total.played_none += c.played_none;
        total.failures.extend(c.failures);
    }
    let seconds = t0.elapsed().as_secs_f64();
    let run = json!({
        "format": "lorcana-cardnet-reencode/2",
        "sources": runs,
        "tasks": task_files.iter().map(|f| json!({"file": f.display().to_string(), "sha256": sha256_file(f).unwrap_or_default()})).collect::<Vec<_>>(),
        "encoder": {"file": enc_path.display().to_string(), "sha256": sha256_file(&enc_path).unwrap_or_default(), "schema_id": encoder.schema_id()},
        "tokens_sha256": cardnet_pilot::tokens_sha256(),
        "observer": {"scalars": N_SCALARS, "entity_numbers": ENTITY_DYN, "zones": N_ZONES,
            "move_numbers":if output_version==MOVES_V6 {move_nums_v6()}else{move_nums(preview)}, "moves_version":output_version,
            "preview": preview,"effect_contract":lorcana_planner::cardnet::effects::CONTRACT,
            "effect_vocabulary_sha256":lorcana_planner::cardnet::effects::vocabulary_sha256()},
        "records": {"format": record::FORMAT, "files": "obs-NN.cnr, one per input shard, in input order"},
        "rule": "replay original tasks and moves with knowledge tracking; reconstruct generic public effects from state, retain visits/root/result, match legacy moves at recorded precision; reject ambiguous old aliases that hide newly distinct actions; current V6 move inputs by default; legacy V4/V5 explicit only",
        "games": total.games, "failed": total.failed, "skipped_without_decisions": total.skipped, "decisions": total.decisions,
        "assisted": total.assisted, "played_not_recorded": total.played_none,
        "failures": total.failures,
        "per_shard": per_shard,
        "seconds": seconds, "threads": threads, "limit": if limit == usize::MAX { Value::Null } else { json!(limit) },
        "engine": lorcana_planner::record::engine_identity(),
        "command": std::env::args().collect::<Vec<_>>(),
    });
    std::fs::write(out.join("run.json"), serde_json::to_string_pretty(&run).expect("json") + "\n").unwrap_or_else(|e| fail(&e.to_string()));
    for f in &total.failures {
        eprintln!("{f}");
    }
    println!("cardnet_reencode: {} games, {} decisions ({} assisted, {} with the move played not recorded) in {seconds:.1}s; {} games failed, {} had no decisions",
             total.games, total.decisions, total.assisted, total.played_none, total.failed, total.skipped);
    if total.failed > 0 {
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use lorcana_planner::cardnet::{MOVE_CARDS,NO_CARD,NO_ENTITY};
    fn mv()->MoveObs {MoveObs{kind:0,cards:[NO_CARD;MOVE_CARDS],actor:NO_ENTITY,target:NO_ENTITY,nums:vec![0.1;move_nums(false)]}}
    #[test]
    fn replay_matches_recorded_precision_without_erasing_target_identity() {
        let a=mv();let mut b=a.clone();b.nums[0]=record::half(b.nums[0]);
        assert!(same_card_move(&a,&b,MOVES_V4));
        b.target=0;assert!(!same_card_move(&a,&b,MOVES_V4));
    }
    #[test]
    fn sampled_v5_preview_is_not_used_as_replay_identity() {
        let mut a=mv();a.nums.resize(move_nums(true),0.0);let mut b=a.clone();
        *b.nums.last_mut().unwrap()=1.0;
        assert!(same_card_move(&a,&b,MOVES_V5));
        assert!(!same_card_move(&a,&b,MOVES_V4));
    }
}
