//! PARITY.md checkpoint 4: compare `encode::Encoder::position` with planner/encode.py
//! `Encoder.position` on recorded games, wherever this engine reaches the Python position.
//!
//! Input (stdin): one game per line, written by planner/rust_encode_parity.py. It is the record
//! planner/lockstep.py writes for crates/engine/src/bin/lockstep.rs (see that file's header), plus:
//!   "initial_features": [seat 0, seat 1]   Python's features of the opening position;
//!   per segment "features": [seat 0, seat 1] of the position after it, "hands": [[…], […]] (each
//!   hand in Python's order), "boards": [[…], […]] (each board in Python's list order).
//! Features are base64 of 732 little-endian float32 values.
//! Output (stdout): one result line per game.
//!
//! The replay is lockstep.rs's, copied here so that file stays untouched: every way of finishing a
//! segment is tried, and the positions whose `summary` equals Python's are kept as candidates (with
//! the same quotas). At each segment boundary, each candidate is encoded for both seats and compared
//! with Python's numbers bit for bit; the position matches when some candidate matches. A segment
//! in which Python shuffled or chose at random is resynced from Python's order, as lockstep.rs does,
//! except that the hand gets Python's real order (the summary sorts it): the hand's card sum is a
//! float32 sum in hand order. After every comparison the hands get Python's order, so an ordering
//! difference is counted once, in the segment that made it.

use lorcana_engine::*;
use lorcana_planner::encode::Encoder;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::io::{BufRead, Write};
use std::panic::{catch_unwind, AssertUnwindSafe};

/// lockstep.rs's search limits and candidate quotas, unchanged.
const BUDGET: usize = 60_000;
const DEPTH: usize = 40;
const KEEP: usize = 8;
const KEEP_ALL: usize = 32;
const KEEP_MORE: usize = 24;
const KEEP_MORE_ALL: usize = 96;
const EMPTY: u8 = 255;
/// This engine's positions kept per Python position inside a segment (same key). The key can't
/// tell apart positions that differ only in what the summary leaves out (which character an effect
/// went to, which of two copies of a card), so enough are kept to include the one Python reached.
const INSIDE_KEEP: usize = 64;
/// Mismatch examples kept per game, and differing features listed per example.
const EXAMPLES: usize = 4;
const EXAMPLE_FEATURES: usize = 16;

fn main() {
    let db = db();
    let enc = match std::env::var("ENCODER_TABLES") {
        Ok(path) => Encoder::load_with_db(path, db.clone()),
        Err(_) => Encoder::v4(),
    };
    // `--bench N`: also keep up to N matched positions (the first candidate at each boundary)
    // and, after the input ends, time `Encoder::position` on them.
    let args: Vec<String> = std::env::args().collect();
    let bench = args.iter().position(|a| a == "--bench").map(|i| args.get(i + 1).and_then(|n| n.parse::<usize>().ok()).unwrap_or(20_000));
    let mut kept: Vec<Game> = Vec::new();
    let stdin = std::io::stdin();
    let mut out = std::io::stdout().lock();
    for line in stdin.lock().lines() {
        let line = line.expect("stdin");
        if line.trim().is_empty() {
            continue;
        }
        let record: Value = match serde_json::from_str(&line) {
            Ok(v) => v,
            Err(e) => {
                writeln!(out, "{}", json!({"status": "bad_input", "error": e.to_string()})).unwrap();
                out.flush().unwrap();
                continue;
            }
        };
        let game = record.get("game").cloned().unwrap_or(Value::Null);
        let limit = bench.unwrap_or(0);
        let result = catch_unwind(AssertUnwindSafe(|| run_game(&db, &enc, &record, &mut kept, limit))).unwrap_or_else(|panic| {
            let msg = panic
                .downcast_ref::<String>()
                .cloned()
                .or_else(|| panic.downcast_ref::<&str>().map(|s| s.to_string()))
                .unwrap_or_default();
            json!({"status": "panic", "error": msg})
        });
        let mut result = result;
        result["game"] = game;
        writeln!(out, "{}", result).unwrap();
        out.flush().unwrap();
    }
    if bench.is_some() {
        writeln!(out, "{}", json!({"bench": time_positions(&enc, &kept)})).unwrap();
    }
}

/// `Encoder::position` on every kept position, both seats, repeated for at least two seconds.
fn time_positions(enc: &Encoder, games: &[Game]) -> Value {
    if games.is_empty() {
        return json!({"positions": 0});
    }
    let mut buf = vec![0f32; enc.dim()];
    let mut check = 0f64;
    let mut calls = 0usize;
    let started = std::time::Instant::now();
    let mut rounds = 0usize;
    while rounds == 0 || started.elapsed().as_secs_f64() < 2.0 {
        for g in games {
            for seat in 0..2u8 {
                enc.position(g, seat, &mut buf);
                check += buf[0] as f64 + buf[enc.dim() - 1] as f64;
                calls += 1;
            }
        }
        rounds += 1;
    }
    let secs = started.elapsed().as_secs_f64();
    json!({"distinct_positions": games.len() * 2, "rounds": rounds, "calls": calls, "seconds": secs,
           "positions_per_second": calls as f64 / secs, "microseconds_per_position": secs * 1e6 / calls as f64,
           "checksum": check})
}

// ------------------------------------------------------------------------------------ comparison

/// What the comparisons of one game found.
#[derive(Default)]
struct Tally {
    /// Positions compared (each segment boundary counts once per seat).
    positions: usize,
    /// Python positions inside segments that no explored position of this engine matched (by
    /// summary), so nothing was compared; counted once per seat, as `positions`.
    unmatched: usize,
    /// Equal bit for bit for some candidate as this engine left it.
    exact: usize,
    /// Of those, equal for every candidate (a single candidate, or all agreeing).
    exact_all: usize,
    /// Equal only after the candidate's hand was put in Python's order.
    exact_aligned: usize,
    mismatched: usize,
    /// Boundaries with more than one candidate, and those where the candidates' features differ.
    multi: usize,
    disagree: usize,
    /// Boundaries where no candidate had Python's hand order (same cards), and where no candidate
    /// listed the board in Python's order.
    hand_order: usize,
    board_order: usize,
    /// Positions where the game was over (v4 scores those without encoding them).
    terminal: usize,
    /// Per feature: positions where it differed (best candidate).
    by_feature: BTreeMap<usize, usize>,
    /// Where the hand order differed (first few).
    order_examples: Vec<Value>,
    /// Python positions not reached: (segment, step) of the first few.
    unmatched_at: Vec<Value>,
    /// Where candidates disagree among themselves: the features that differ between them.
    disagree_features: BTreeMap<usize, usize>,
    max_abs: f64,
    max_abs_feature: Option<usize>,
    /// For the positions equal only after aligning the hand: how far the best candidate was as
    /// this engine left it, and in which features.
    aligned_max_abs: f64,
    aligned_features: BTreeMap<usize, usize>,
    examples: Vec<Value>,
}

fn b64_value(c: u8) -> Option<u32> {
    match c {
        b'A'..=b'Z' => Some((c - b'A') as u32),
        b'a'..=b'z' => Some((c - b'a') as u32 + 26),
        b'0'..=b'9' => Some((c - b'0') as u32 + 52),
        b'+' => Some(62),
        b'/' => Some(63),
        _ => None,
    }
}

/// Standard base64 (with padding) of little-endian float32 values.
fn decode_features(v: &Value, dim: usize) -> Result<Vec<f32>, String> {
    let s = v.as_str().ok_or("features: expected a base64 string")?;
    let mut bytes = Vec::with_capacity(s.len() * 3 / 4);
    let mut acc = 0u32;
    let mut bits = 0u32;
    for c in s.bytes() {
        if c == b'=' {
            break;
        }
        let x = b64_value(c).ok_or("features: bad base64")?;
        acc = (acc << 6) | x;
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            bytes.push((acc >> bits) as u8);
            acc &= (1 << bits) - 1;
        }
    }
    if bytes.len() != dim * 4 {
        return Err(format!("features: {} bytes, expected {}", bytes.len(), dim * 4));
    }
    Ok(bytes.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect())
}

fn same_bits(a: &[f32], b: &[f32]) -> bool {
    a.iter().zip(b).all(|(x, y)| x.to_bits() == y.to_bits())
}

fn differing(a: &[f32], b: &[f32]) -> Vec<usize> {
    (0..a.len()).filter(|&i| a[i].to_bits() != b[i].to_bits()).collect()
}

/// The names of `seat`'s cards in hand, in this engine's order.
fn hand_names(g: &Game, seat: u8) -> Vec<String> {
    g.encode_hand(seat).iter().map(|c| g.db.cards[*c as usize].full_name.clone()).collect()
}

fn board_names(g: &Game, seat: u8) -> Vec<String> {
    let mut slots = [0u8; MAX_SLOTS];
    let n = g.encode_board(seat, &mut slots);
    slots[..n].iter().map(|s| g.db.cards[g.encode_perm(*s).0 as usize].full_name.clone()).collect()
}

fn names_of(v: &Value) -> Vec<String> {
    v.as_array().cloned().unwrap_or_default().iter().filter_map(|c| c.as_str().map(String::from)).collect()
}

fn sorted(mut v: Vec<String>) -> Vec<String> {
    v.sort();
    v
}

/// Give `g`'s hands Python's order (`hands`, by name) where the cards are the same.
fn align_hands(db: &CardDb, g: &mut Game, hands: &Value) {
    let summary = g.summary();
    for seat in 0..2u8 {
        let want = names_of(&hands[seat as usize]);
        let got = hand_names(g, seat);
        if want == got || sorted(want.clone()) != sorted(got) {
            continue;
        }
        let deck = cards(db, &summary["players"][seat as usize]["deck"]).unwrap_or_default();
        let hand = want.iter().filter_map(|n| card_ix(db, n).ok()).collect::<Vec<_>>();
        g.set_zone_cards(seat, &deck, &hand, None);
    }
}

/// Encode every candidate for both seats and compare with Python's `features`; then give every
/// candidate Python's hand order.
fn compare(db: &CardDb, enc: &Encoder, cands: &mut [Game], features: &Value, hands: &Value, boards: &Value, at: Value, t: &mut Tally, align: bool) -> Result<(), String> {
    let dim = enc.dim();
    let want = [decode_features(&features[0], dim)?, decode_features(&features[1], dim)?];
    let mut buf = vec![0f32; dim];
    let terminal = cands.first().map_or(false, |c| c.outcome() != Outcome::Ongoing);
    if cands.len() > 1 {
        t.multi += 2;
    }
    if !cands.iter().any(|c| (0..2u8).all(|s| hand_names(c, s) == names_of(&hands[s as usize]))) {
        t.hand_order += 1;
        if t.order_examples.len() < EXAMPLES {
            t.order_examples.push(json!({"at": at, "python": hands, "rust": [hand_names(&cands[0], 0), hand_names(&cands[0], 1)]}));
        }
    }
    if !cands.iter().any(|c| (0..2u8).all(|s| board_names(c, s) == names_of(&boards[s as usize]))) {
        t.board_order += 1;
    }
    for seat in 0..2u8 {
        t.positions += 1;
        t.terminal += terminal as usize;
        // As this engine left each candidate.
        let mut got: Vec<Vec<f32>> = Vec::with_capacity(cands.len());
        for c in cands.iter() {
            enc.position(c, seat, &mut buf);
            got.push(buf.clone());
        }
        if got.len() > 1 && got.iter().any(|g| !same_bits(g, &got[0])) {
            t.disagree += 1;
            let mut seen = vec![false; dim];
            for g in &got[1..] {
                for i in differing(g, &got[0]) {
                    seen[i] = true;
                }
            }
            for (i, s) in seen.iter().enumerate() {
                if *s {
                    *t.disagree_features.entry(i).or_default() += 1;
                }
            }
        }
        if got.iter().any(|g| same_bits(g, &want[seat as usize])) {
            t.exact += 1;
            t.exact_all += got.iter().all(|g| same_bits(g, &want[seat as usize])) as usize;
            continue;
        }
        // With Python's hand order.
        let mut aligned_ok = false;
        for c in cands.iter() {
            let mut h = c.clone();
            align_hands(db, &mut h, hands);
            enc.position(&h, seat, &mut buf);
            if same_bits(&buf, &want[seat as usize]) {
                aligned_ok = true;
                break;
            }
        }
        if aligned_ok {
            t.exact_aligned += 1;
            let best = got.iter().min_by_key(|g| differing(g, &want[seat as usize]).len()).expect("a candidate");
            for i in differing(best, &want[seat as usize]) {
                *t.aligned_features.entry(i).or_default() += 1;
                t.aligned_max_abs = t.aligned_max_abs.max((best[i] as f64 - want[seat as usize][i] as f64).abs());
            }
            continue;
        }
        t.mismatched += 1;
        let best = got
            .iter()
            .min_by_key(|g| differing(g, &want[seat as usize]).len())
            .expect("at least one candidate");
        let diffs = differing(best, &want[seat as usize]);
        for &i in &diffs {
            *t.by_feature.entry(i).or_default() += 1;
            let d = (best[i] as f64 - want[seat as usize][i] as f64).abs();
            if d > t.max_abs || t.max_abs_feature.is_none() {
                t.max_abs = d;
                t.max_abs_feature = Some(i);
            }
        }
        if t.examples.len() < EXAMPLES {
            let names = enc.names();
            t.examples.push(json!({
                "at": at, "seat": seat, "candidates": cands.len(), "terminal": terminal,
                "differing": diffs.len(),
                "diffs": diffs.iter().take(EXAMPLE_FEATURES).map(|&i| json!([names[i], want[seat as usize][i], best[i]])).collect::<Vec<_>>(),
                "hand_python": hands[seat as usize], "hand_rust": hand_names(&cands[0], seat),
                "board_python": boards[seat as usize], "board_rust": board_names(&cands[0], seat),
            }));
        }
    }
    if align {
        for c in cands.iter_mut() {
            align_hands(db, c, hands);
        }
    }
    Ok(())
}

fn tally_json(t: &Tally, enc: &Encoder) -> Value {
    let names = enc.names();
    json!({
        "positions": t.positions, "unmatched": t.unmatched, "exact": t.exact, "exact_all_candidates": t.exact_all, "exact_aligned": t.exact_aligned,
        "mismatched": t.mismatched,
        "multi_candidate": t.multi, "candidates_disagree": t.disagree,
        "hand_order_differs": t.hand_order, "board_order_differs": t.board_order, "terminal": t.terminal,
        "by_feature": t.by_feature.iter().map(|(i, n)| (names[*i].clone(), json!(n))).collect::<serde_json::Map<_, _>>(),
        "max_abs_diff": t.max_abs, "max_abs_feature": t.max_abs_feature.map(|i| names[i].clone()),
        "aligned_max_abs_diff": t.aligned_max_abs,
        "aligned_features": t.aligned_features.iter().map(|(i, n)| (names[*i].clone(), json!(n))).collect::<serde_json::Map<_, _>>(),
        "examples": t.examples, "hand_order_examples": t.order_examples, "unmatched_at": t.unmatched_at,
        "disagree_features": t.disagree_features.iter().map(|(i, n)| (names[*i].clone(), json!(n))).collect::<serde_json::Map<_, _>>(),
    })
}

// ------------------------------------------------------------------------------------ replay
// From crates/engine/src/bin/lockstep.rs (outcome checks and debug listings left out).

fn card_ix(db: &CardDb, label: &str) -> Result<u16, String> {
    db.get(label).ok_or_else(|| format!("card not in the Rust database: {label}"))
}

fn cards(db: &CardDb, v: &Value) -> Result<Vec<u16>, String> {
    v.as_array()
        .ok_or("expected a list of cards")?
        .iter()
        .map(|c| card_ix(db, c.as_str().unwrap_or("")))
        .collect()
}

pub fn run_game(db: &std::sync::Arc<CardDb>, enc: &Encoder, record: &Value, kept: &mut Vec<Game>, limit: usize) -> Value {
    let setup = &record["setup"];
    let (decks, hands) = match (|| -> Result<_, String> {
        let d0 = cards(db, &setup["decks"][0])?;
        let d1 = cards(db, &setup["decks"][1])?;
        let h0 = cards(db, &setup["hands"][0])?;
        let h1 = cards(db, &setup["hands"][1])?;
        Ok(([d0, d1], [h0, h1]))
    })() {
        Ok(v) => v,
        Err(e) => return json!({"status": "bad_input", "error": e}),
    };
    let starting = setup["starting"].as_u64().unwrap_or(0) as u8;
    let g = Game::from_setup(db.clone(), [&decks[0], &decks[1]], [&hands[0], &hands[1]], starting);
    let segments = record["segments"].as_array().cloned().unwrap_or_default();
    let mut tally = Tally::default();
    let mut inter_tally = Tally::default();
    let initial = g.summary();
    if initial != record["initial"] {
        return json!({
            "status": "diverged", "segments": segments.len(), "passed": 0, "encode": tally_json(&tally, enc), "inside": tally_json(&inter_tally, enc),
            "at": {"segment": -1, "what": "opening position", "diff": diff(&record["initial"], &initial).1},
        });
    }
    let mut cands = vec![g];
    let opening_hands = json!([setup["hands"][0], setup["hands"][1]]);
    if let Err(e) = compare(db, enc, &mut cands, &record["initial_features"], &opening_hands, &record["initial_boards"], json!({"segment": -1}), &mut tally, true) {
        return json!({"status": "bad_input", "error": e});
    }
    let mut first = 1usize;
    for (i, seg) in segments.iter().enumerate() {
        let target = &seg["after"];
        let random = seg["random"].as_bool().unwrap_or(false);
        let action = &seg["action"];
        let fail = |what: &str, extra: Value, tally: &Tally| {
            json!({"status": "diverged", "segments": segments.len(), "passed": i, "encode": tally_json(tally, enc), "inside": tally_json(&inter_tally, enc),
                   "at": {"segment": i, "index": seg["index"], "turn": seg["turn"], "what": what, "action": action, "detail": extra}})
        };
        if let Some(want) = seg["options"].as_array() {
            let want: BTreeSet<String> = want.iter().filter_map(|v| v.as_str().map(String::from)).collect();
            let flags: Vec<bool> = cands.iter().map(|c| options(c) == want).collect();
            if !flags.contains(&true) {
                let got = options(&cands[0]);
                let d: Vec<String> = want.difference(&got).map(|o| format!("python only: {o}"))
                    .chain(got.difference(&want).map(|o| format!("rust only: {o}"))).collect();
                return fail("options", json!(d), &tally);
            }
            first = flags[..first.min(flags.len())].iter().filter(|a| **a).count();
            cands = cands.into_iter().zip(flags).filter(|(_, a)| *a).map(|(c, _)| c).collect();
        }
        let mut next: Vec<Game> = Vec::new();
        let mut spare: Vec<Game> = Vec::new();
        let mut spare_more: Vec<Game> = Vec::new();
        let want_next: Option<BTreeSet<String>> = segments
            .get(i + 1)
            .and_then(|s| s["options"].as_array())
            .map(|w| w.iter().filter_map(|v| v.as_str().map(String::from)).collect());
        let mut seen: HashSet<u64> = HashSet::new();
        let mut seen_more: HashSet<u64> = HashSet::new();
        let mut counted = 0usize;
        let mut more: Vec<Vec<(u64, Game)>> = Vec::new();
        let mut closest: Option<(usize, Vec<String>)> = None;
        let mut stuck = 0usize;
        // Python's positions inside the segment (`--intermediate`): by summary hash, and the
        // positions this engine reaches with that summary (a few each).
        let inter: Vec<Value> = seg["inter"].as_array().cloned().unwrap_or_default();
        let mut inter_by_hash: HashMap<String, Vec<usize>> = HashMap::new();
        for (k, v) in inter.iter().enumerate() {
            if let Some(h) = v["hash"].as_str() {
                inter_by_hash.entry(h.to_string()).or_default().push(k);
            }
        }
        let mut inter_found: Vec<Vec<Game>> = vec![Vec::new(); inter.len()];
        let mut inter_seen: HashSet<(usize, u64)> = HashSet::new();
        for (ci, c) in cands.iter().enumerate() {
            let plain = ci < first;
            let (_level, firsts) = first_moves_for(c, action);
            let mut budget = BUDGET;
            let mut kept_here = 0usize;
            let mut more_here: Vec<(u64, Game)> = Vec::new();
            let hints = if random { shuffle_hints(db, c, target) } else { vec![None] };
            for (m, hint) in firsts.iter().flat_map(|m| hints.iter().map(move |h| (*m, h.clone()))) {
                let mut h = c.clone();
                if random {
                    h.random_hint = Some(Box::new(discard_hint(db, c, target)));
                    h.shuffle_hint = hint.map(Box::new);
                }
                h.apply(m);
                let mut node = |st: &Game| {
                    // A Python position inside a segment is never a free-move point (its next step
                    // resolves or chooses something), so a settled position here is not it: Python
                    // stops to "resolve" an action or ability this engine has already resolved.
                    if inter_by_hash.is_empty() || st.is_settled() {
                        return;
                    }
                    let mut text = String::new();
                    canon(&inside_key(st), &mut text);
                    if let Some(ks) = inter_by_hash.get(&fnv(&text)) {
                        for &k in ks {
                            if inter_found[k].len() < INSIDE_KEEP && inter_seen.insert((k, st.fingerprint())) {
                                inter_found[k].push(st.clone());
                            }
                        }
                    }
                };
                settle(h, DEPTH, &mut budget, &mut stuck, &mut |st: &Game| {
                    let summary = st.summary();
                    let ok = if random { same_shuffled(target, &summary) } else { *target == summary };
                    let reordered = !ok && same_but_bottom(target, &summary);
                    if ok || reordered {
                        let fp = st.fingerprint();
                        let prepared = |st: &Game| {
                            let mut st = st.clone();
                            st.random_hint = None;
                            st.shuffle_hint = None;
                            if reordered || random {
                                resync(db, &mut st, target, &seg["hands"]);
                            }
                            let agrees = want_next.as_ref().map_or(true, |w| options(&st) == *w);
                            (st, agrees)
                        };
                        if plain && kept_here < KEEP && counted < KEEP_ALL && seen.insert(fp) {
                            kept_here += 1;
                            counted += 1;
                            let (st, agrees) = prepared(st);
                            if agrees {
                                next.push(st);
                            } else if spare.len() < KEEP_ALL {
                                spare.push(st);
                            }
                        } else if !seen.contains(&fp) && more_here.len() < KEEP_MORE && seen_more.insert(fp) {
                            let (st, agrees) = prepared(st);
                            if agrees {
                                more_here.push((fp, st));
                            } else if spare_more.len() < KEEP_ALL {
                                spare_more.push(st);
                            }
                        }
                    } else {
                        let (score, d) = diff(target, &summary);
                        if closest.as_ref().map_or(true, |(s, _)| score < *s) {
                            closest = Some((score, d));
                        }
                    }
                }, &mut node);
            }
            more.push(more_here);
        }
        let mut first_next = next.len();
        let mut more: Vec<_> = more.into_iter().map(|v| v.into_iter()).collect();
        while next.len() < KEEP_MORE_ALL {
            let mut any = false;
            for it in more.iter_mut() {
                if next.len() >= KEEP_MORE_ALL {
                    break;
                }
                for (fp, st) in it.by_ref() {
                    if !seen.contains(&fp) {
                        next.push(st);
                        any = true;
                        break;
                    }
                }
            }
            if !any {
                break;
            }
        }
        if next.is_empty() {
            first_next = spare.len();
            next = spare;
            next.extend(spare_more);
        }
        if next.is_empty() {
            let (_, d) = closest.unwrap_or((usize::MAX, vec!["no finished position at all".into()]));
            return fail("position", json!(d), &tally);
        }
        if random {
            for g in &mut next {
                resync(db, g, target, &seg["hands"]);
            }
        }
        let at = json!({"segment": i, "index": seg["index"], "turn": seg["turn"], "action": action, "labels": seg["labels"]});
        if let Err(e) = compare(db, enc, &mut next, &seg["features"], &seg["hands"], &seg["boards"], at.clone(), &mut tally, true) {
            return json!({"status": "bad_input", "error": e});
        }
        for (k, v) in inter.iter().enumerate() {
            if inter_found[k].is_empty() {
                inter_tally.unmatched += 2;
                if inter_tally.unmatched_at.len() < 64 {
                    inter_tally.unmatched_at.push(json!([i, v["step"]]));
                }
                continue;
            }
            let at_k = json!({"segment": i, "step": v["step"], "turn": seg["turn"], "action": action, "labels": seg["labels"]});
            if let Err(e) = compare(db, enc, &mut inter_found[k], &v["features"], &v["hands"], &v["boards"], at_k, &mut inter_tally, false) {
                return json!({"status": "bad_input", "error": e});
            }
        }
        if kept.len() < limit {
            kept.push(next[0].clone());
        }
        cands = next;
        first = first_next;
    }
    json!({"status": "ok", "segments": segments.len(), "passed": segments.len(), "encode": tally_json(&tally, enc),
           "inside": tally_json(&inter_tally, enc)})
}

/// What identifies a position inside a segment (planner/rust_encode_parity.py `inside`): the
/// summary, the triggered abilities waiting, and who acts.
fn inside_key(g: &Game) -> Value {
    let mut v = g.summary();
    v["bag"] = json!(g.encode_bag_len());
    v["to_act"] = json!(g.to_move());
    v
}

/// A position as canonical JSON, as planner/lockstep.py `canon` writes it
/// (`json.dumps(sort_keys=True, separators=(',', ':'), ensure_ascii=False)`).
fn canon(v: &Value, out: &mut String) {
    match v {
        Value::Object(m) => {
            let mut keys: Vec<&String> = m.keys().collect();
            keys.sort();
            out.push('{');
            for (i, k) in keys.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                out.push_str(&serde_json::to_string(k).unwrap());
                out.push(':');
                canon(&m[k.as_str()], out);
            }
            out.push('}');
        }
        Value::Array(a) => {
            out.push('[');
            for (i, x) in a.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                canon(x, out);
            }
            out.push(']');
        }
        other => out.push_str(&serde_json::to_string(other).unwrap()),
    }
}

/// FNV-1a over the canonical JSON (`fnv` in planner/lockstep.py).
fn fnv(text: &str) -> String {
    let mut h: u64 = 0xcbf29ce484222325;
    for b in text.bytes() {
        h ^= b as u64;
        h = h.wrapping_mul(0x100000001b3);
    }
    format!("{h:016x}")
}

fn shuffle_hints(db: &CardDb, g: &Game, target: &Value) -> Vec<Option<[Vec<u16>; 2]>> {
    let now = g.summary();
    let name = |v: &str| v.split('|').next().unwrap_or("").to_string();
    let mut per: [Vec<u16>; 2] = [Vec::new(), Vec::new()];
    for seat in 0..2 {
        let (w, n) = (&target["players"][seat], &now["players"][seat]);
        let strip = |v: &Value| Value::Array(v.as_array().cloned().unwrap_or_default().iter().filter_map(|c| c.as_str()).map(|c| Value::from(name(c))).collect());
        let (board_gain, _) = multiset_diff(&strip(&w["board"]), &strip(&n["board"]));
        let (discard_gain, discard_lost) = multiset_diff(&w["discard"], &n["discard"]);
        let (_, hand_lost) = multiset_diff(&w["hand"], &n["hand"]);
        let mut from_elsewhere: Vec<String> = hand_lost.into_iter().chain(discard_lost).collect();
        for c in board_gain.into_iter().chain(discard_gain) {
            if let Some(k) = from_elsewhere.iter().position(|x| *x == c) {
                from_elsewhere.swap_remove(k);
                continue;
            }
            if let Ok(ix) = card_ix(db, &c) {
                per[seat].push(ix);
            }
        }
    }
    if per[0].is_empty() && per[1].is_empty() {
        return vec![None];
    }
    let rotations = |v: &Vec<u16>| -> Vec<Vec<u16>> {
        (0..v.len().clamp(1, 4)).map(|r| v.iter().cycle().skip(r).take(v.len()).copied().collect()).collect()
    };
    let mut out = Vec::new();
    for a in rotations(&per[0]) {
        for b in rotations(&per[1]) {
            out.push(Some([a.clone(), b]));
        }
    }
    out
}

fn discard_hint(db: &CardDb, g: &Game, target: &Value) -> [Vec<u16>; 2] {
    let now = g.summary();
    let mut out = [Vec::new(), Vec::new()];
    for seat in 0..2 {
        let mut want: Vec<&str> = target["players"][seat]["discard"].as_array().map(|a| a.iter().filter_map(|v| v.as_str()).collect()).unwrap_or_default();
        for c in now["players"][seat]["discard"].as_array().into_iter().flatten().filter_map(|v| v.as_str()) {
            if let Some(pos) = want.iter().position(|w| *w == c) {
                want.swap_remove(pos);
            }
        }
        out[seat] = want.iter().filter_map(|l| card_ix(db, l).ok()).collect();
    }
    out
}

fn settle(g: Game, depth: usize, budget: &mut usize, stuck: &mut usize, visit: &mut dyn FnMut(&Game), node: &mut dyn FnMut(&Game)) {
    node(&g);
    if g.is_settled() {
        visit(&g);
        return;
    }
    if depth == 0 || *budget == 0 {
        if *budget > 0 {
            *stuck += 1;
        }
        return;
    }
    let moves = g.legal();
    if moves.as_slice().is_empty() {
        *stuck += 1;
        return;
    }
    for &m in moves.as_slice() {
        if *budget == 0 {
            return;
        }
        *budget -= 1;
        let mut h = g.clone();
        h.apply(m);
        settle(h, depth - 1, budget, stuck, visit, node);
    }
}

fn option(g: &Game, m: Move) -> String {
    let (k, h, s, t) = parts(g, m);
    let low = |c: Option<u16>| name(g, c).map(|n| n.to_lowercase()).unwrap_or_default();
    if let Move::PlayRule { zone, .. } = m {
        let zone = match zone {
            0 => "hand",
            1 => "discard",
            _ => "under",
        };
        return format!("play_rule|{}|{}|{}", low(h), zone, low(t));
    }
    if let Move::InkDiscard(_) = m {
        return format!("ink|{}|discard|", low(h));
    }
    match k {
        "sing" | "sing_together" => format!("sing|{}||", low(h)),
        "shift_variant" => format!("shift_variant|{}||", low(h)),
        _ => format!("{k}|{}|{}|{}", low(h), low(s), low(t)),
    }
}

fn options(g: &Game) -> BTreeSet<String> {
    g.legal().as_slice().iter().map(|m| option(g, *m)).collect()
}

fn parts(g: &Game, m: Move) -> (&'static str, Option<u16>, Option<u16>, Option<u16>) {
    let me = g.to_move();
    match m {
        Move::Ink(h) => ("ink", Some(g.hand_card(me, h)), None, None),
        Move::InkDiscard(i) => ("ink", g.zone_card(me, 1, i), None, None),
        Move::Play { hand, how } => {
            let c = Some(g.hand_card(me, hand));
            let variant = g.db.cards[g.hand_card(me, hand) as usize].kw.shift_variant;
            match how {
                How::Cast { .. } => ("play", c, None, None),
                How::Shift { onto, .. } if variant => ("shift_variant", c, None, g.card_in(onto)),
                How::Shift { onto, .. } => ("shift", c, None, g.card_in(onto)),
                How::Duo { a, .. } if variant => ("shift_variant", c, None, g.card_in(a)),
                How::Duo { .. } => ("play", c, None, None),
                How::Sing { a, b, c: third } if b == EMPTY && third == EMPTY => ("sing", c, g.card_in(a), None),
                How::Sing { .. } | How::SingAll | How::Together => ("sing_together", c, None, None),
            }
        }
        Move::Quest(s) => ("quest", None, g.card_in(s), None),
        Move::Challenge { attacker, defender } => ("challenge", None, g.card_in(attacker), g.card_in(defender)),
        Move::Relocate { character, location } => ("move", None, g.card_in(character), g.card_in(location)),
        Move::Activate { slot, .. } => ("activate", None, g.card_in(slot), None),
        Move::Boost(s) => ("boost", None, g.card_in(s), None),
        Move::PlayRule { zone, index, how, perm, .. } => {
            let onto = if let How::Shift { onto, .. } = how { g.card_in(onto) } else { None };
            ("play_rule", g.play_rule_card(me, zone, index, perm), None, onto)
        }
        Move::EndTurn => ("end", None, None, None),
        Move::Mulligan(_) => ("mulligan", None, None, None),
        Move::Choose(_) => ("choose", None, None, None),
        Move::Decline => ("decline", None, None, None),
    }
}

fn name(g: &Game, c: Option<u16>) -> Option<&str> {
    c.map(|c| g.db.cards[c as usize].full_name.as_str())
}

fn same_card(g: &Game, c: Option<u16>, want: &Value) -> bool {
    match (want.as_str(), name(g, c)) {
        (None, _) => true,
        (Some(w), Some(n)) => w.eq_ignore_ascii_case(n),
        (Some(_), None) => false,
    }
}

fn first_moves_for(g: &Game, action: &Value) -> (usize, Vec<Move>) {
    let all: Vec<Move> = g.legal().as_slice().to_vec();
    let kind = action["kind"].as_str().unwrap_or("");
    let kinds: &[&str] = match kind {
        "sing" | "begin_singing" => &["sing", "sing_together"],
        "ink" => &["ink"],
        "play" => &["play"],
        "shift" => &["shift"],
        "shift_variant" => &["shift_variant"],
        "quest" => &["quest"],
        "challenge" => &["challenge"],
        "move" => &["move"],
        "activate" => &["activate"],
        "boost" => &["boost"],
        "play_rule" => &["play_rule"],
        "end" => &["end"],
        _ => &[],
    };
    let kind_ok = |m: &Move| kinds.contains(&parts(g, *m).0);
    let strict: Vec<Move> = all
        .iter()
        .copied()
        .filter(|m| {
            let (_, h, s, t) = parts(g, *m);
            kind_ok(m) && same_card(g, h, &action["hand"]) && same_card(g, s, &action["source"]) && same_card(g, t, &action["target"])
        })
        .collect();
    if !strict.is_empty() {
        return (0, strict);
    }
    let by_hand: Vec<Move> = all.iter().copied().filter(|m| kind_ok(m) && same_card(g, parts(g, *m).1, &action["hand"])).collect();
    if !by_hand.is_empty() {
        return (1, by_hand);
    }
    let by_kind: Vec<Move> = all.iter().copied().filter(|m| kind_ok(m)).collect();
    if !by_kind.is_empty() {
        return (2, by_kind);
    }
    (3, all)
}

fn same_shuffled(want: &Value, got: &Value) -> bool {
    if want["turn"] != got["turn"] || want["active"] != got["active"] || want["winner"] != got["winner"] {
        return false;
    }
    for seat in 0..2 {
        let (w, g) = (&want["players"][seat], &got["players"][seat]);
        for key in ["lore", "ink", "ready_ink", "drops", "inked", "inkwell", "board"] {
            if w[key] != g[key] {
                return false;
            }
        }
        for key in ["deck", "hand", "discard"] {
            if w[key].as_array().map(|a| a.len()) != g[key].as_array().map(|a| a.len()) {
                return false;
            }
        }
        if pooled(w) != pooled(g) {
            return false;
        }
    }
    true
}

fn same_but_bottom(want: &Value, got: &Value) -> bool {
    if want["turn"] != got["turn"] || want["active"] != got["active"] || want["winner"] != got["winner"] {
        return false;
    }
    let mut any = false;
    for seat in 0..2 {
        let (w, g) = (&want["players"][seat], &got["players"][seat]);
        for key in ["lore", "ink", "ready_ink", "drops", "inked", "inkwell", "board", "hand", "discard"] {
            if w[key] != g[key] {
                return false;
            }
        }
        let (a, b) = (w["deck"].as_array().cloned().unwrap_or_default(), g["deck"].as_array().cloned().unwrap_or_default());
        if a.len() != b.len() {
            return false;
        }
        let first = match a.iter().zip(b.iter()).position(|(x, y)| x != y) {
            Some(i) => i,
            None => continue,
        };
        if a.len() - first > 10 {
            return false;
        }
        let mut x: Vec<String> = a[first..].iter().filter_map(|v| v.as_str().map(String::from)).collect();
        let mut y: Vec<String> = b[first..].iter().filter_map(|v| v.as_str().map(String::from)).collect();
        x.sort();
        y.sort();
        if x != y {
            return false;
        }
        any = true;
    }
    any
}

fn pooled(p: &Value) -> Vec<String> {
    let mut v: Vec<String> = ["deck", "hand", "discard"]
        .iter()
        .flat_map(|k| p[*k].as_array().cloned().unwrap_or_default())
        .filter_map(|c| c.as_str().map(String::from))
        .collect();
    v.sort();
    v
}

/// lockstep.rs's `resync`, with the hands in Python's order (`hands`) instead of the summary's
/// sorted lists when the record carries them.
fn resync(db: &CardDb, g: &mut Game, want: &Value, hands: &Value) {
    for seat in 0..2u8 {
        let p = &want["players"][seat as usize];
        let get = |v: &Value| cards(db, v).unwrap_or_default();
        let hand = if hands[seat as usize].is_array() { get(&hands[seat as usize]) } else { get(&p["hand"]) };
        let (deck, discard) = (get(&p["deck"]), get(&p["discard"]));
        g.set_zone_cards(seat, &deck, &hand, Some(&discard));
    }
}

fn diff(want: &Value, got: &Value) -> (usize, Vec<String>) {
    let mut score = 0;
    let mut out = Vec::new();
    for key in ["turn", "active", "winner"] {
        if want[key] != got[key] {
            score += 5;
            out.push(format!("{key}: python {} / rust {}", want[key], got[key]));
        }
    }
    for seat in 0..2 {
        let (w, g) = (&want["players"][seat], &got["players"][seat]);
        for key in ["lore", "ink", "ready_ink", "drops", "inked"] {
            if w[key] != g[key] {
                score += 1;
                out.push(format!("p{seat}.{key}: python {} / rust {}", w[key], g[key]));
            }
        }
        for key in ["hand", "discard", "inkwell", "board"] {
            let (only_w, only_g) = multiset_diff(&w[key], &g[key]);
            if !only_w.is_empty() || !only_g.is_empty() {
                score += only_w.len() + only_g.len();
                out.push(format!("p{seat}.{key}: python only {only_w:?} / rust only {only_g:?}"));
            }
        }
        if w["deck"] != g["deck"] {
            let (a, b) = (w["deck"].as_array().cloned().unwrap_or_default(), g["deck"].as_array().cloned().unwrap_or_default());
            score += 1 + a.len().abs_diff(b.len());
            out.push(format!("p{seat}.deck: sizes python {} / rust {}", a.len(), b.len()));
        }
    }
    (score, out)
}

fn multiset_diff(a: &Value, b: &Value) -> (Vec<String>, Vec<String>) {
    let mut x: Vec<String> = a.as_array().cloned().unwrap_or_default().iter().filter_map(|v| v.as_str().map(String::from)).collect();
    let mut y: Vec<String> = b.as_array().cloned().unwrap_or_default().iter().filter_map(|v| v.as_str().map(String::from)).collect();
    x.sort();
    y.sort();
    let (mut i, mut j) = (0, 0);
    let (mut only_x, mut only_y) = (Vec::new(), Vec::new());
    while i < x.len() || j < y.len() {
        if j == y.len() || (i < x.len() && x[i] < y[j]) {
            only_x.push(x[i].clone());
            i += 1;
        } else if i == x.len() || y[j] < x[i] {
            only_y.push(y[j].clone());
            j += 1;
        } else {
            i += 1;
            j += 1;
        }
    }
    (only_x, only_y)
}
