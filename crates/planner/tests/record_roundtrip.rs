//! Self-play records, Rust writer to Python reader (crate::record ->
//! planner/rust_selfplay_data.py -> planner/valuenet.py's arrays), bit for bit.
//!
//! Six random-move games on Core cards are recorded with `Game::observe` standing in for the
//! encoder (any feature function works the same way; the real encoder lands separately), the
//! first three with stand-in "old" numbers too, game 4 dealt with `Setup::Dealt` (the self-play
//! driver's way) and the rest with `Game::begin`. The test then:
//!   1. reads every line back in Rust and replays it from its seed, decks and move indexes,
//!      checking the outcome and turn count, that the rows are exactly the ones
//!      planner/selfplay.py's rule picks (the same random stream re-run here), and that every
//!      stored feature vector equals the replayed position's, bit for bit;
//!   2. writes, from those replays, the arrays valuenet.py should end up with, and runs
//!      `python3 -B -m planner.rust_selfplay_data check`, which reads the records, compares
//!      the arrays and decisions bit for bit, converts them to rows-NNN.npz + games.jsonl and
//!      loads those with valuenet.load / load_many.
//! Step 2 needs the lab (planner/ above this checkout, or PLANNER_LAB) and python3 with numpy;
//! without them it is skipped with a note, unless PLANNER_REQUIRE_PYTHON=1. The records name their
//! feature schema (a test schema of `Game::observe`'s numbers, written beside them as schema.json),
//! which the Python reader requires.

use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::Arc;

use lorcana_engine::{db, CardDb, Game, Move, Opening, Outcome, Rng, OBS_LEN};
use lorcana_planner::record::{self, Decision, GameMeta, GameRecorder, RecordWriter, Seat, Setup};
use lorcana_planner::schema::Schema;
use serde_json::{json, Value};

/// The test's features (`Game::observe`) as a feature schema: the records name it and
/// planner/rust_selfplay_data.py checks it from the schema.json written beside them.
fn observe_schema() -> Schema {
    Schema::new((0..OBS_LEN).map(|i| format!("observe:{i}")).collect(), Value::Null, "Game::observe (record_roundtrip test)")
}

const GAMES: usize = 6;
const RATE: f64 = 0.3;

fn deck(db: &CardDb, salt: usize) -> Vec<u16> {
    let pool: Vec<u16> = include_str!("../../../data/core_pool.txt")
        .lines()
        .filter_map(|n| db.get(n.trim()))
        .filter(|&c| db.cards[c as usize].implemented)
        .collect();
    assert!(pool.len() > 200, "core pool has {} implemented cards", pool.len());
    (0..15).flat_map(|k| std::iter::repeat(pool[(salt * 131 + k * 977) % pool.len()]).take(4)).collect()
}

fn features(g: &Game, me: u8, out: &mut [f32]) {
    out.copy_from_slice(&g.observe(me));
}

/// Stand-in for planner/evaluation.py's 9 numbers (games 0-2 record them; the rest do not).
fn old_of(g: &Game, me: u8) -> [f32; 9] {
    let o = 1 - me;
    [
        f32::from(g.lore(me)),
        f32::from(g.lore(o)),
        f32::from(g.lore(me) - g.lore(o)) / 7.0,
        f32::from(g.hand_len(me)),
        f32::from(g.hand_len(o)) / 3.0,
        f32::from(g.ink_total(me)),
        f32::from(g.ink_total(o)) * 0.1,
        f32::from(g.deck_len(me)) / 60.0,
        record::python_turn(g) as f32 / 40.0,
    ]
}

const OLD_GAMES: usize = 3;

fn hex(x: &[f32]) -> String {
    x.iter().flat_map(|v| v.to_le_bytes()).map(|b| format!("{b:02x}")).collect()
}

/// record.rs's row stream: splitmix64 seeded `seed * 2 + start` (re-implemented here so the
/// test checks the rule, not the code).
struct Stream(u64);

impl Stream {
    fn unit(&mut self) -> f64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        ((z ^ (z >> 31)) >> 11) as f64 / (1u64 << 53) as f64
    }
}

/// Plays and records game `i`; returns what the Python side must read for it.
fn play(db: &Arc<CardDb>, i: usize, writer: &mut RecordWriter) -> Value {
    let seat = |s: usize| Seat {
        name: format!("rand{}", (i + s) % 3),
        seed: (100 * i + s) as u64,
        settings: json!({"kind": "random", "game": i}),
        scorer: Value::Null,
    };
    let decks = [deck(db, i), deck(db, i + 7)];
    // Game 4 is dealt as the self-play driver deals (Game::from_setup); the rest by Game::begin.
    let setup = if i == 4 {
        let mut rng = Rng::new(4444);
        let mut deal = |d: &Vec<u16>| {
            let mut d = d.clone();
            rng.shuffle(&mut d);
            (d[7..].to_vec(), d[..7].to_vec())
        };
        let ((d0, h0), (d1, h1)) = (deal(&decks[0]), deal(&decks[1]));
        Setup::Dealt { decks_top_first: [d0, d1], hands: [h0, h1], starting: 1, rng_seed: 99, opening: Opening::Keep }
    } else {
        Setup::Begin { opening: if i % 3 == 2 { Opening::Mulligan } else { Opening::Keep } }
    };
    let meta = GameMeta {
        pair: 5000 + (i / 2) as u64,
        start: (i % 2) as u8,
        seed: 77_000 + i as u64,
        setup,
        decks,
        deck_kinds: ["test".into(), "test".into()],
        seats: [seat(0), seat(1)],
        features_from: "Game::observe (record_roundtrip test)".into(),
        features_schema: Some(observe_schema().id),
        extra: json!({"test": "record_roundtrip"}),
    };
    let (rec, mut g) = GameRecorder::start(meta, db.clone(), OBS_LEN);
    let mut rec = rec.with_mid_turn_rate(RATE);
    if i < OLD_GAMES {
        rec = rec.with_old_features(Box::new(old_of));
    }
    let limit = if i == GAMES - 1 { 30 } else { 4000 }; // the last game is stopped early
    let mut rng = Rng::new(900 + i as u64);
    let mut decisions = Vec::new();
    while g.outcome() == Outcome::Ongoing && rec.plies() < limit {
        let legal = g.legal();
        let index = rng.gen_index(legal.len);
        let mv = legal.as_slice()[index];
        if g.is_settled() && g.to_move() == 0 {
            // Stand-in for a search report: awkward values, so the text round trip is tested.
            let ply = rec.plies();
            let d = Decision { kind: "search".into(), line: vec![mv, Move::EndTurn], value: (ply as f64 * 0.1).sin() / 3.0, nodes: ply as u64 * 13 + 1 };
            let mut want = json!({"ply": ply, "seat": 0, "kind": "search", "line": [format!("{mv:?}"), "EndTurn"],
                                  "value_bits": format!("{:016x}", d.value.to_bits()), "nodes": d.nodes});
            if ply % 4 == 0 {
                rec.decision_with_features(&g, 0, &d, &mut features);
                want["x"] = json!(hex(&g.observe(0)));
            } else {
                rec.decision(&g, 0, &d);
            }
            decisions.push(want);
        }
        rec.apply(&mut g, index, &mut features);
    }
    let stopped = (g.outcome() == Outcome::Ongoing).then_some("ply_limit");
    let r = rec.finish(&g, stopped);
    writer.write(&r).unwrap();
    let v = &r.0;
    assert_eq!(v["turns"].as_u64().unwrap(), u64::from(record::python_turn(&g)), "turn numbering");
    json!({
        "game": v["game"], "pair": v["pair"], "start": v["start"], "seed": v["seed"], "status": v["status"],
        "winner": v["winner"], "turns": v["turns"], "plies": v["plies"], "starting_player": v["starting_player"],
        "moves": v["moves"], "decisions": decisions,
    })
}

/// The lab whose planner/*.py reads the records: PLANNER_LAB if set (a private copy of the lab's
/// Python tree, say), else the first folder above this checkout that has planner/valuenet.py.
fn lab_root() -> Option<PathBuf> {
    if let Ok(lab) = std::env::var("PLANNER_LAB") {
        return Some(PathBuf::from(lab));
    }
    let mut dir = Path::new(env!("CARGO_MANIFEST_DIR")).to_path_buf();
    loop {
        if dir.join("planner/valuenet.py").is_file() && dir.join("planner/rust_selfplay_data.py").is_file() {
            return Some(dir);
        }
        if !dir.pop() {
            return None;
        }
    }
}

#[test]
fn records_round_trip_to_python_training_arrays() {
    let db = db();
    let dir = Path::new(env!("CARGO_TARGET_TMPDIR")).join("record_roundtrip");
    std::fs::create_dir_all(&dir).unwrap();
    let records = dir.join("records.jsonl");
    let _ = std::fs::remove_file(dir.join("schema.json"));
    observe_schema().write(dir.join("schema.json")).unwrap();
    let mut writer = RecordWriter::create(&records).unwrap();
    let expected_games: Vec<Value> = (0..GAMES).map(|i| play(&db, i, &mut writer)).collect();
    assert_eq!(writer.games(), GAMES as u64);
    assert_eq!(expected_games[4]["starting_player"], 1, "the dealt game starts with the seat it names");
    drop(writer);

    // 1. Rust read-back and replay.
    let text = std::fs::read_to_string(&records).unwrap();
    let (mut xs, mut ys, mut ends, mut ids) = (Vec::<f32>::new(), Vec::<i8>::new(), Vec::<i8>::new(), Vec::<i64>::new());
    let mut olds = Vec::<f32>::new();
    let (mut n_rows, mut n_ended, mut n_mid, mut statuses) = (0, 0, 0, Vec::new());
    for (line, want) in text.lines().zip(&expected_games) {
        let game = record::parse_line(line).unwrap();
        assert_eq!(game.schema_id.as_deref(), Some(observe_schema().id.as_str()), "every record names its features' schema");
        let v = &game.json;
        assert_eq!(v["engine"]["commit"].as_str().unwrap(), record::ENGINE_COMMIT);
        let mut stream = Stream(game.seed.wrapping_mul(2).wrapping_add(v["start"].as_u64().unwrap()));
        let mut picked = Vec::new(); // (ply, seat, ended, features, old) as the rule takes them
        let has_old = (v["game"].as_u64().unwrap() as usize - 10_000) < OLD_GAMES;
        let old = |g: &Game, me: u8| if has_old { old_of(g, me) } else { [0.0; 9] };
        let last = record::replay(db.clone(), &game, |ply, before, mv, after| {
            let quiet = before.outcome() == Outcome::Ongoing && before.is_settled();
            let me = before.active();
            if quiet && mv != Move::EndTurn && stream.unit() < RATE {
                picked.push((ply, me, false, before.observe(me), old(before, me)));
            }
            if mv == Move::EndTurn && after.outcome() == Outcome::Ongoing {
                picked.push((ply, me, true, after.observe(me), old(after, me)));
            }
        })
        .unwrap();
        for (r, p) in v["rows"].as_array().unwrap().iter().zip(&picked) {
            assert_eq!(r.get("old").is_some(), has_old);
            if let Some(text) = r["old"].as_str() {
                let b = record::unbase64(text).unwrap();
                let got: Vec<u32> = b.chunks_exact(4).map(|c| u32::from_le_bytes(c.try_into().unwrap())).collect();
                assert_eq!(got, p.4.iter().map(|f| f.to_bits()).collect::<Vec<_>>());
            }
        }
        assert_eq!(last.outcome() != Outcome::Ongoing, game.status != "ply_limit");
        assert_eq!(game.winner, match last.outcome() { Outcome::Win(w) => Some(w), _ => None });
        assert_eq!(game.turns, u64::from(record::python_turn(&last)));
        assert_eq!(game.rows.len(), picked.len(), "rows taken");
        for (r, (ply, seat, ended, x, _)) in game.rows.iter().zip(&picked) {
            assert_eq!((r.ply, r.seat, r.ended), (*ply, *seat, *ended));
            assert_eq!(r.x.iter().map(|f| f.to_bits()).collect::<Vec<_>>(), x.iter().map(|f| f.to_bits()).collect::<Vec<_>>());
        }
        n_ended += picked.iter().filter(|p| p.2).count();
        n_mid += picked.iter().filter(|p| !p.2).count();
        statuses.push(game.status.clone());
        if let (Some(w), "completed") = (game.winner, game.status.as_str()) {
            for (_, seat, ended, x, o) in &picked {
                xs.extend_from_slice(x);
                olds.extend_from_slice(o);
                ys.push(i8::from(*seat == w));
                ends.push(i8::from(*ended));
                ids.push(want["game"].as_i64().unwrap());
                n_rows += 1;
            }
        }
    }
    println!("{GAMES} games {statuses:?}: {n_ended} turn-end rows, {n_mid} mid-turn rows, {n_rows} training rows");
    assert!(statuses.iter().filter(|s| *s == "completed").count() >= 3, "{statuses:?}");
    assert!(statuses.contains(&"ply_limit".to_string()));
    assert!(n_mid > 0 && n_ended > 0);

    // 2. The arrays valuenet.py must get, then the Python reader.
    let bytes = |v: &[u8]| v.to_vec();
    std::fs::write(dir.join("expected-X.f32"), xs.iter().flat_map(|v| v.to_le_bytes()).collect::<Vec<u8>>()).unwrap();
    std::fs::write(dir.join("expected-y.i8"), bytes(&ys.iter().map(|&v| v as u8).collect::<Vec<u8>>())).unwrap();
    std::fs::write(dir.join("expected-ended.i8"), bytes(&ends.iter().map(|&v| v as u8).collect::<Vec<u8>>())).unwrap();
    std::fs::write(dir.join("expected-game.i64"), ids.iter().flat_map(|v| v.to_le_bytes()).collect::<Vec<u8>>()).unwrap();
    std::fs::write(dir.join("expected-old.f32"), olds.iter().flat_map(|v| v.to_le_bytes()).collect::<Vec<u8>>()).unwrap();
    std::fs::write(dir.join("expected.json"), json!({"dim": OBS_LEN, "games": expected_games}).to_string()).unwrap();

    let Some(lab) = lab_root() else {
        assert!(std::env::var("PLANNER_REQUIRE_PYTHON").is_err(), "no lab (planner/valuenet.py) above this checkout");
        println!("skipped the Python half: no lab (planner/valuenet.py) above this checkout");
        return;
    };
    let out = Command::new("python3")
        .args(["-B", "-m", "planner.rust_selfplay_data", "check", "--records"])
        .arg(&records)
        .arg("--expected")
        .arg(&dir)
        .current_dir(&lab)
        .output();
    match out {
        Err(e) => {
            assert!(std::env::var("PLANNER_REQUIRE_PYTHON").is_err(), "python3: {e}");
            println!("skipped the Python half: python3 did not start ({e})");
        }
        Ok(out) => {
            let say = format!("{}{}", String::from_utf8_lossy(&out.stdout), String::from_utf8_lossy(&out.stderr));
            println!("{}", say.trim());
            assert!(out.status.success(), "planner/rust_selfplay_data.py check failed:\n{say}");
        }
    }
}
