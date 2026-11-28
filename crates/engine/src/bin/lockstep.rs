//! Checkpoint 2 of PARITY.md: play recorded games in this engine move by move and compare the
//! result with the Python engine's after every free main-phase move.
//!
//! Input (stdin): one game per line, written by `planner/lockstep.py`:
//!   {"game", "setup": {"decks": [[top card first…]×2], "hands": [[…]×2], "starting"},
//!    "initial": summary, "segments": [{"index", "turn", "seat", "action": {kind, hand, source,
//!    target}, "labels": […], "random": bool, "after": summary}, …]}
//! Output (stdout): one result line per game.
//!
//! A segment is one free move of the Python game (ink, play, quest, challenge, …, end) together
//! with every choice and triggered ability that followed it, up to the next free move. This engine
//! may split the same work into different choices, so it is not asked to copy the Python choices
//! one for one. Instead every way of finishing the segment here is tried, and the segment passes if
//! one of them ends in the same position (`Game::summary`) as the Python engine. A segment in which
//! the Python engine shuffled or chose at random compares deck, hand and discard as one collection
//! per player, and then copies the Python order into this engine.

use lorcana_engine::*;
use serde_json::{json, Value};
use std::collections::{BTreeSet, HashMap, HashSet};
use std::io::{BufRead, Write};
use std::panic::{catch_unwind, AssertUnwindSafe};

/// Positions visited per segment and candidate before giving up (reported, never silent).
const BUDGET: usize = 60_000;
/// Moves after the free move before giving up.
const DEPTH: usize = 40;
/// Distinct matching positions carried into the next segment.
/// Matching positions kept from each candidate start, and in all. Positions that differ only in
/// what the summary can't show (which character an effect went to) stay apart; a per-start
/// quota keeps one start's many matches from crowding out the others'. Of a start's matches these
/// plain quotas keep the ones that chose more of the cards Python's moves name as targets, over the
/// whole game so far (`label_score`), and the first found among equals, so with no targets named
/// they keep the first matches found, as they always did (`Quotas`). Elsa - Spirit of Winter
/// exerting up to 2 characters that were already exerted leaves a dozen positions the summary
/// can't tell apart, and only the one with Python's targets keeps the right ones from readying at
/// the start of their next turn.
const KEEP: usize = 8;
const KEEP_ALL: usize = 32;
/// Beyond those, more matching positions that offer the next segment's moves, at most `KEEP_MORE`
/// from each start, taken from the starts in turn up to `KEEP_MORE_ALL` positions in all. The
/// plain quotas could drop the one Python reached (Strange Things' "up to 2 chosen characters",
/// Donald Duck - Taxi Driver choosing himself: no target name tells them apart); these only add
/// candidates.
const KEEP_MORE: usize = 24;
const KEEP_MORE_ALL: usize = 96;
const EMPTY: u8 = 255;

/// LOCKSTEP_DEBUG=1 lists every way this engine tried to finish the diverging segment.
fn debug() -> bool {
    static ON: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *ON.get_or_init(|| std::env::var("LOCKSTEP_DEBUG").map_or(false, |v| v == "1"))
}

/// LOCKSTEP_KNOW_AUDIT=1 runs `Game::know_audit` after every move this engine makes (knowledge.rs,
/// docs/KNOWLEDGE.md: what each player knows about the hidden cards; no rule reads it) and adds
/// `"know": {"audited", "errors", "examples"}` to each game's result line: the moves audited, the
/// facts and floats the real cards contradicted (they must be 0), and the first few described.
/// Without it the output is unchanged.
fn know_audit() -> bool {
    static ON: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *ON.get_or_init(|| std::env::var("LOCKSTEP_KNOW_AUDIT").map_or(false, |v| v == "1"))
}

/// This game's knowledge audit so far (`know_audit`): moves audited, errors, the first examples.
static KNOW_AUDITED: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
static KNOW_ERRORS: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
static KNOW_EXAMPLES: std::sync::Mutex<Vec<String>> = std::sync::Mutex::new(Vec::new());

/// `Game::apply`, then the knowledge audit when LOCKSTEP_KNOW_AUDIT=1.
fn step(g: &mut Game, m: Move) {
    g.apply(m);
    if know_audit() {
        use std::sync::atomic::Ordering::Relaxed;
        KNOW_AUDITED.fetch_add(1, Relaxed);
        let problems = g.know_problems();
        if !problems.is_empty() {
            let mut ex = KNOW_EXAMPLES.lock().unwrap();
            for p in problems {
                if ex.len() < 5 {
                    ex.push(format!("after {m:?}: {p}"));
                }
            }
        }
        KNOW_ERRORS.fetch_add(g.know_audit() as u64, Relaxed);
    }
}

fn main() {
    let db = db();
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
        KNOW_AUDITED.store(0, std::sync::atomic::Ordering::Relaxed);
        KNOW_ERRORS.store(0, std::sync::atomic::Ordering::Relaxed);
        KNOW_EXAMPLES.lock().unwrap().clear();
        let result = catch_unwind(AssertUnwindSafe(|| run_game(&db, &record))).unwrap_or_else(|panic| {
            let msg = panic
                .downcast_ref::<String>()
                .cloned()
                .or_else(|| panic.downcast_ref::<&str>().map(|s| s.to_string()))
                .unwrap_or_default();
            json!({"status": "panic", "error": msg})
        });
        let mut result = result;
        result["game"] = game;
        if know_audit() {
            result["know"] = json!({
                "audited": KNOW_AUDITED.load(std::sync::atomic::Ordering::Relaxed),
                "errors": KNOW_ERRORS.load(std::sync::atomic::Ordering::Relaxed),
                "examples": KNOW_EXAMPLES.lock().map(|e| e.clone()).unwrap_or_default(),
            });
        }
        writeln!(out, "{}", result).unwrap();
        out.flush().unwrap();
    }
}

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

fn run_game(db: &std::sync::Arc<CardDb>, record: &Value) -> Value {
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
    let initial = g.summary();
    if initial != record["initial"] {
        return json!({
            "status": "diverged", "segments": segments.len(), "passed": 0,
            "at": {"segment": -1, "what": "opening position", "diff": diff(&record["initial"], &initial).1,
                   "python": trim(&record["initial"]), "rust": trim(&initial)},
        });
    }
    run_segments(db, g, &segments)
}

/// Replays the game's segments from position `g` (`run_game`).
fn run_segments(db: &std::sync::Arc<CardDb>, g: Game, segments: &[Value]) -> Value {
    let mut cands = vec![g];
    // Per candidate: how many of Python's named targets it chose so far (`label_score`).
    let mut scores = vec![0usize];
    // The first `first` candidates are those the plain quotas (`KEEP`, `KEEP_ALL`) chose; the rest
    // are the further ones (`KEEP_MORE`).
    let mut first = 1usize;
    let mut checks: Vec<Value> = Vec::new();
    let mut levels = [0usize; 4];
    let mut nodes_total = 0usize;
    let mut most_cands = 1usize;
    // Segments that matched only after allowing the bottom of a deck in another order ("put the
    // rest on the bottom in any order", where this engine may not offer every order).
    let mut bottom_fixes = 0usize;
    for (i, seg) in segments.iter().enumerate() {
        let target = &seg["after"];
        let random = seg["random"].as_bool().unwrap_or(false);
        let action = &seg["action"];
        // Both directions: the moves offered here must be the same, not just the move Python made.
        if let Some(want) = seg["options"].as_array() {
            let want: BTreeSet<String> = want.iter().filter_map(|v| v.as_str().map(String::from)).collect();
            let flags: Vec<bool> = cands.iter().map(|c| options(c) == want).collect();
            if !flags.contains(&true) {
                let got = options(&cands[0]);
                // The outcome checks made before this segment too, so a comparison of two runs
                // can see them (tools/compare_lockstep.py).
                return json!({
                    "status": "diverged", "segments": segments.len(), "passed": i,
                    "levels": levels, "nodes": nodes_total, "most_candidates": most_cands, "bottom_fixes": bottom_fixes,
                    "outcome_checks": checks,
                    "at": {
                        "segment": i, "index": seg["index"], "turn": seg["turn"], "seat": seg["seat"],
                        "what": "options", "action": action, "labels": seg["labels"],
                        "diff": want.difference(&got).map(|o| format!("python only: {o}"))
                            .chain(got.difference(&want).map(|o| format!("rust only: {o}"))).collect::<Vec<_>>(),
                        "position": trim(&cands[0].summary()),
                        // How many positions this engine could still be in, and (LOCKSTEP_DEBUG) what
                        // each of them offers differently.
                        "candidates": cands.len(),
                        "candidate_diffs": if debug() {
                            cands.iter().map(|c| {
                                let got = options(c);
                                want.difference(&got).map(|o| format!("python only: {o}"))
                                    .chain(got.difference(&want).map(|o| format!("rust only: {o}"))).collect::<Vec<_>>()
                            }).collect::<Vec<_>>()
                        } else {
                            Vec::new()
                        },
                    },
                });
            }
            first = flags[..first.min(flags.len())].iter().filter(|a| **a).count();
            scores = scores.into_iter().zip(&flags).filter(|(_, a)| **a).map(|(s, _)| s).collect();
            cands = cands.into_iter().zip(flags).filter(|(_, a)| *a).map(|(c, _)| c).collect();
        }
        // The moves Python offers at the start of the next segment. Positions the summary can't
        // tell apart differ in hidden state (which character got Rush, which two can't quest),
        // and that shows in what they offer next.
        let want_next: Option<BTreeSet<String>> = segments
            .get(i + 1)
            .and_then(|s| s["options"].as_array())
            .map(|w| w.iter().filter_map(|v| v.as_str().map(String::from)).collect());
        // The cards Python's moves in this segment name as targets. Some hidden state shows only
        // later than the next segment's moves (Elsa - Spirit of Winter's "can't ready at the start
        // of their next turn"), so the positions that chose Python's targets are kept first.
        let want_targets = label_targets(&seg["labels"]);
        // A matching position as the next segment starts from it: the hints belong to this
        // segment's random step (an unused one must not steer a shuffle or discard in a later
        // segment), and a random segment copies the Python order now (not only after the quotas),
        // so that what the position offers next is read from it.
        let prepared = |st: &Game, reordered: bool| {
            let mut st = st.clone();
            st.random_hint = None;
            st.shuffle_hint = None;
            if reordered || random {
                resync(db, &mut st, target);
            }
            let agrees = want_next.as_ref().map_or(true, |w| options(&st) == *w);
            (st, agrees)
        };
        let mut quotas: Quotas<Game> = Quotas::default();
        let mut closest: Option<(usize, Vec<String>, Value)> = None;
        let mut explored = 0usize;
        let mut exhausted = false;
        let mut stuck = 0usize;
        let mut level_used = 3usize;
        let mut first_moves: Vec<String> = Vec::new();
        let mut tried: Vec<Value> = Vec::new();
        for (ci, (c, &so_far)) in cands.iter().zip(&scores).enumerate() {
            quotas.start(ci < first);
            let (level, firsts) = first_moves_for(c, action);
            level_used = level_used.min(level);
            for m in &firsts {
                if first_moves.len() < 24 {
                    first_moves.push(describe(c, *m));
                }
            }
            let mut budget = BUDGET;
            // A shuffle's outcome can't be compared, but a card the Python engine revealed after its
            // shuffle and then used must be the one revealed here: each order of those cards is
            // tried (`shuffle_hints`).
            let hints = if random { shuffle_hints(db, c, target) } else { vec![None] };
            for (m, hint) in firsts.iter().flat_map(|m| hints.iter().map(move |h| (*m, h.clone()))) {
                let mut h = c.clone();
                let mut path = if debug() { vec![describe(c, m)] } else { Vec::new() };
                if random {
                    h.random_hint = Some(Box::new(discard_hint(db, c, target)));
                    h.shuffle_hint = hint.map(Box::new);
                }
                step(&mut h, m);
                let mut picks = Vec::new();
                settle(h, DEPTH, &mut budget, &mut stuck, &mut path, &mut picks, &mut |st: &Game, path: &[String], picks: &[u16]| {
                    explored += 1;
                    let summary = st.summary();
                    let ok = if random { same_shuffled(target, &summary) } else { *target == summary };
                    let reordered = !ok && same_but_bottom(target, &summary);
                    if ok || reordered {
                        let score = so_far + label_score(c, st, picks, &want_targets);
                        quotas.found(st.fingerprint(), score, reordered, || prepared(st, reordered));
                    } else {
                        let (score, d) = diff(target, &summary);
                        if debug() && tried.len() < 40 {
                            tried.push(json!({"moves": path, "score": score, "diff": d.clone()}));
                        }
                        if closest.as_ref().map_or(true, |(s, _, _)| score < *s) {
                            closest = Some((score, d, summary));
                        }
                    }
                });
            }
            if budget == 0 {
                exhausted = true;
            }
            nodes_total += BUDGET - budget;
            quotas.end_start();
        }
        levels[level_used] += 1;
        bottom_fixes += quotas.bottom_fixes;
        let (next, first_next) = quotas.finish();
        if next.is_empty() {
            let (score, d, rust) = closest.unwrap_or((usize::MAX, vec!["no finished position at all".into()], Value::Null));
            return json!({
                "status": "diverged", "segments": segments.len(), "passed": i,
                "levels": levels, "nodes": nodes_total, "most_candidates": most_cands, "bottom_fixes": bottom_fixes,
                "outcome_checks": checks,
                "at": {
                    "segment": i, "index": seg["index"], "turn": seg["turn"], "seat": seg["seat"],
                    "action": action, "labels": seg["labels"], "random": random,
                    "level": level_used, "first_moves": first_moves, "explored": explored,
                    "exhausted": exhausted, "stuck": stuck, "score": score, "diff": d,
                    "python": trim(target), "rust": trim(&rust), "tried": tried,
                },
            });
        }
        // Both directions inside the segment, for the segments Python sampled: every position this
        // engine reaches by the next free move must be one Python reaches, and the other way round.
        if let Some(want) = seg["outcomes"].as_array() {
            let want: HashSet<String> = want.iter().filter_map(|v| v.as_str().map(String::from)).collect();
            checks.push(outcome_check(&cands, action, &want, i, seg));
        }
        let (mut next, next_scores): (Vec<Game>, Vec<usize>) = next.into_iter().unzip();
        if random {
            for g in &mut next {
                resync(db, g, target);
            }
        }
        most_cands = most_cands.max(next.len());
        cands = next;
        scores = next_scores;
        first = first_next;
    }
    json!({"status": "ok", "segments": segments.len(), "passed": segments.len(), "levels": levels,
           "nodes": nodes_total, "most_candidates": most_cands, "bottom_fixes": bottom_fixes,
           "outcome_checks": checks})
}

/// A position the plain quota of the current start holds: its score, fingerprint, the position as
/// prepared for the next segment, whether it offers the next segment's moves, and whether it
/// matched only with the bottom of a deck reordered.
struct Kept<T> {
    score: usize,
    fp: u64,
    item: T,
    agrees: bool,
    reordered: bool,
}

/// The quotas of one segment: which matching positions go on to the next segment.
/// - The plain quotas (`KEEP` from each start the plain quotas chose before, `KEEP_ALL` in all):
///   the best-scored positions each start finds (`label_score`), the first found among equals. With
///   every score equal (no targets named) these are exactly the first matches found, as before.
/// - The further quota (`KEEP_MORE` from each start, `KEEP_MORE_ALL` in all): positions no plain
///   quota kept, in the order found, among them the ones a better-scored position pushed out.
/// - Of either, only positions that offer the next segment's moves, unless none does (`spare`).
/// A position found from two starts keeps the better score (`best`). A position a start found but
/// didn't keep stays open to the starts after it.
struct Quotas<T> {
    /// The plain quotas' positions that offer the next moves, and (`spare`) those that don't.
    next: Vec<(u64, T)>,
    spare: Vec<(u64, T)>,
    /// Per start, the further positions that offer the next moves, and those that don't.
    more: Vec<Vec<(u64, T)>>,
    spare_more: Vec<(u64, T)>,
    /// The plain quotas' positions so far (this start's too), and the further quota's.
    seen: HashSet<u64>,
    seen_more: HashSet<u64>,
    best: HashMap<u64, usize>,
    /// The plain quotas' positions of the earlier starts (`KEEP_ALL`).
    counted: usize,
    bottom_fixes: usize,
    /// The current start: how many its plain quota may keep, those it keeps, and its further ones.
    room: usize,
    kept: Vec<Kept<T>>,
    more_here: Vec<(u64, T)>,
}

impl<T> Default for Quotas<T> {
    fn default() -> Self {
        Quotas {
            next: Vec::new(),
            spare: Vec::new(),
            more: Vec::new(),
            spare_more: Vec::new(),
            seen: HashSet::new(),
            seen_more: HashSet::new(),
            best: HashMap::new(),
            counted: 0,
            bottom_fixes: 0,
            room: 0,
            kept: Vec::new(),
            more_here: Vec::new(),
        }
    }
}

impl<T> Quotas<T> {
    /// The next candidate start; `plain` when the plain quotas chose it (the first `first`).
    fn start(&mut self, plain: bool) {
        self.room = if plain { KEEP.min(KEEP_ALL.saturating_sub(self.counted)) } else { 0 };
    }

    /// A matching position (fingerprint `fp`) the current start reached with `score`; `prepare`
    /// makes it the next segment's start and says whether it offers the next segment's moves.
    fn found(&mut self, fp: u64, score: usize, reordered: bool, prepare: impl FnOnce() -> (T, bool)) {
        let best = self.best.entry(fp).or_insert(score);
        *best = (*best).max(score);
        if self.seen.contains(&fp) {
            return;
        }
        let mut prepare = Some(prepare);
        let mut let_go: Option<(u64, T, bool)> = None;
        if self.kept.len() < self.room {
            let (item, agrees) = (prepare.take().unwrap())();
            self.seen.insert(fp);
            self.kept.push(Kept { score, fp, item, agrees, reordered });
            return;
        }
        if !self.kept.is_empty() {
            // The worst held: the lowest score, the last found among equals.
            let w = (0..self.kept.len()).rev().min_by_key(|&k| self.kept[k].score).unwrap_or(0);
            if score > self.kept[w].score {
                let old = self.kept.remove(w);
                self.seen.remove(&old.fp);
                let (item, agrees) = (prepare.take().unwrap())();
                self.seen.insert(fp);
                self.kept.push(Kept { score, fp, item, agrees, reordered });
                let_go = Some((old.fp, old.item, old.agrees));
            }
        }
        // The further quota takes what the plain quota let go, or else this position.
        let (fp, item) = match let_go {
            Some((old_fp, item, agrees)) => (old_fp, Some((item, agrees))),
            None => (fp, None),
        };
        if self.more_here.len() < KEEP_MORE && self.seen_more.insert(fp) {
            let (item, agrees) = match item {
                Some(x) => x,
                None => match prepare.take() {
                    Some(p) => p(),
                    None => return,
                },
            };
            if agrees {
                self.more_here.push((fp, item));
            } else if self.spare_more.len() < KEEP_ALL {
                self.spare_more.push((fp, item));
            }
        }
    }

    /// The current start is done: its plain quota's positions join the others, in the order found.
    fn end_start(&mut self) {
        self.counted += self.kept.len();
        for k in std::mem::take(&mut self.kept) {
            self.bottom_fixes += k.reordered as usize;
            if k.agrees {
                self.next.push((k.fp, k.item));
            } else if self.spare.len() < KEEP_ALL {
                self.spare.push((k.fp, k.item));
            }
        }
        self.more.push(std::mem::take(&mut self.more_here));
    }

    /// The next segment's candidates with their scores, and how many of them (the first ones) the
    /// plain quotas chose. Best score first within the plain ones and within the further ones
    /// (the order found among equals); the further ones are taken one from each start in turn,
    /// skipping any a later start's plain quota took. If none offers the next segment's moves, the
    /// ones that don't (so that the next segment reports the moves they differ in).
    fn finish(self) -> (Vec<(T, usize)>, usize) {
        let Quotas { mut next, mut spare, more, mut spare_more, seen, best, .. } = self;
        let score = |fp: &u64| best.get(fp).copied().unwrap_or(0);
        next.sort_by(|a, b| score(&b.0).cmp(&score(&a.0)));
        let mut first = next.len();
        let mut more: Vec<_> = more
            .into_iter()
            .map(|mut v| {
                v.sort_by(|a, b| score(&b.0).cmp(&score(&a.0)));
                v.into_iter()
            })
            .collect();
        let mut further: Vec<(u64, T)> = Vec::new();
        while next.len() + further.len() < KEEP_MORE_ALL {
            let mut any = false;
            for it in more.iter_mut() {
                if next.len() + further.len() >= KEEP_MORE_ALL {
                    break;
                }
                for (fp, item) in it.by_ref() {
                    if !seen.contains(&fp) {
                        further.push((fp, item));
                        any = true;
                        break;
                    }
                }
            }
            if !any {
                break;
            }
        }
        further.sort_by(|a, b| score(&b.0).cmp(&score(&a.0)));
        next.extend(further);
        if next.is_empty() {
            spare.sort_by(|a, b| score(&b.0).cmp(&score(&a.0)));
            spare_more.sort_by(|a, b| score(&b.0).cmp(&score(&a.0)));
            first = spare.len();
            next = spare;
            next.extend(spare_more);
        }
        (next.into_iter().map(|(fp, item)| (item, score(&fp))).collect(), first)
    }
}

/// The cards Python's moves in a segment name as targets (`target:` in planner/lockstep.py
/// `describe`, followed only by its `accept`/`indices`/`effect`/`method`/`amount`/`exerted`
/// fields), lower case.
fn label_targets(labels: &Value) -> Vec<String> {
    let mut out = Vec::new();
    for label in labels.as_array().into_iter().flatten().filter_map(|v| v.as_str()) {
        for part in label.split(" target:").skip(1) {
            let end = [" accept:", " indices:", " effect:", " method:", " amount:", " exerted:"]
                .iter()
                .filter_map(|key| part.find(key))
                .min()
                .unwrap_or(part.len());
            out.push(part[..end].to_lowercase());
        }
    }
    out
}

/// How many of `want` (Python's targets) this engine chose on the way from `start` to `end`:
/// the single targets picked (`picks`), and the cards its record of this turn's choices
/// (Python's history `chosen` rows, kept for group choices) gained since `start`. A segment
/// that ends the turn counts what the next turn chose.
fn label_score(start: &Game, end: &Game, picks: &[u16], want: &[String]) -> usize {
    if want.is_empty() {
        return 0;
    }
    let now = end.test_chosen_this_turn();
    let same_turn = start.turn() == end.turn() && start.active() == end.active();
    let skip = if same_turn { start.test_chosen_this_turn().len().min(now.len()) } else { 0 };
    let mut left: Vec<&String> = want.iter().collect();
    let mut hits = 0;
    for card in now[skip..].iter().map(|(_, c)| c).chain(picks) {
        let name = end.db.cards[*card as usize].full_name.to_lowercase();
        if let Some(i) = left.iter().position(|w| **w == name) {
            left.swap_remove(i);
            hits += 1;
        }
    }
    hits
}

/// Per player, the cards a shuffle in this segment may have brought to the top of the deck in the
/// Python engine: those its board and discard gained that didn't come from its hand or discard
/// (a card revealed after a shuffle and played: Let's Get Dangerous, Prophetic Vision), board
/// first. When a player has several, every rotation of the list is a variant (two reveals in a row,
/// Prophetic Vision playing another).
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

/// Per player, the cards that Python's discard gained in this segment: a random discard in the
/// Rust engine picks these first, so it follows the outcome of Python's random draw.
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

/// A position as canonical JSON, the way planner/lockstep.py writes it for its outcome hashes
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

/// Every position this engine can reach from the segment's start with the same first move, compared
/// with Python's (hashes in `want`). With several candidate starts (positions Python's summary can't
/// tell apart), the check passes if any of them reaches exactly Python's positions; otherwise the
/// closest is reported. Skipped when the first move only matched loosely or a search ran out.
fn outcome_check(cands: &[Game], action: &Value, want: &HashSet<String>, i: usize, seg: &Value) -> Value {
    let head = json!({"segment": i, "index": seg["index"], "turn": seg["turn"], "action": action});
    let skip = |why: &str| {
        let mut v = head.clone();
        v["skipped"] = json!(why);
        v
    };
    let mut best: Option<(usize, HashMap<String, (Value, Vec<String>)>)> = None;
    for c in cands {
        let (level, firsts) = first_moves_for(c, action);
        if level != 0 {
            return skip("first move matched loosely");
        }
        let firsts = outcome_firsts(c, action, firsts);
        let mut budget = BUDGET;
        let mut stuck = 0usize;
        let mut got: HashMap<String, (Value, Vec<String>)> = HashMap::new();
        for m in firsts {
            let mut h = c.clone();
            let mut path = if debug() { vec![describe(c, m)] } else { Vec::new() };
            step(&mut h, m);
            settle(h, DEPTH, &mut budget, &mut stuck, &mut path, &mut Vec::new(), &mut |st: &Game, p: &[String], _: &[u16]| {
                let s = st.summary();
                let mut t = String::new();
                canon(&s, &mut t);
                got.entry(fnv(&t)).or_insert_with(|| (s, p.to_vec()));
            });
        }
        if budget == 0 || stuck > 0 {
            return skip(if budget == 0 { "search budget" } else { "dead ends" });
        }
        let miss = got.keys().filter(|k| !want.contains(*k)).count() + want.iter().filter(|k| !got.contains_key(*k)).count();
        if best.as_ref().map_or(true, |(b, _)| miss < *b) {
            best = Some((miss, got));
        }
        if miss == 0 {
            break;
        }
    }
    let Some((_, got)) = best else { return skip("no candidate position") };
    let mut rust_only: Vec<&String> = got.keys().filter(|k| !want.contains(*k)).collect();
    rust_only.sort();
    let python_only = want.iter().filter(|k| !got.contains_key(*k)).count();
    let mut v = head;
    v["labels"] = seg["labels"].clone();
    v["candidates"] = json!(cands.len());
    v["rust"] = json!(got.len());
    v["python"] = json!(want.len());
    v["rust_only"] = json!(rust_only.len());
    v["python_only"] = json!(python_only);
    v["examples"] = json!(rust_only
        .iter()
        .take(2)
        .map(|k| json!({"position": trim(&got[*k].0), "moves": got[*k].1}))
        .collect::<Vec<_>>());
    v
}

/// The first moves an outcome check starts from, as planner/lockstep.py `outcome_set` picks them:
/// every move offered with the same `option` as Python's move. A song's `option` leaves out who
/// sings, so Python's set holds the positions of every singer (and of singing it together); this
/// side takes all of them too instead of only the recorded singer (`first_moves_for`). Every other
/// move keeps the strict reading, which is one `option`.
fn outcome_firsts(g: &Game, action: &Value, strict: Vec<Move>) -> Vec<Move> {
    if !matches!(action["kind"].as_str(), Some("sing" | "begin_singing")) {
        return strict;
    }
    let Some(&first) = strict.first() else { return strict };
    let want = option(g, first);
    g.legal().as_slice().iter().copied().filter(|m| option(g, *m) == want).collect()
}

/// Every way to finish the current segment: follow all legal moves until a free main-phase move
/// (or the end of the game) is reached. `picks` holds the cards picked as single targets on the
/// way (`Game::picked_card`).
fn settle(
    g: Game,
    depth: usize,
    budget: &mut usize,
    stuck: &mut usize,
    path: &mut Vec<String>,
    picks: &mut Vec<u16>,
    visit: &mut dyn FnMut(&Game, &[String], &[u16]),
) {
    if g.is_settled() {
        visit(&g, path, picks);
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
        if debug() {
            path.push(describe(&g, m));
        }
        let picked = g.picked_card(m);
        if let Some(card) = picked {
            picks.push(card);
        }
        step(&mut h, m);
        settle(h, depth - 1, budget, stuck, path, picks, visit);
        if picked.is_some() {
            picks.pop();
        }
        if debug() {
            path.pop();
        }
    }
}

/// A move offered at a free-move point, as both engines list them (`option` in planner/lockstep.py):
/// kind|hand card|source card|target card, lower case. Songs are listed once per song, whoever sings.
fn option(g: &Game, m: Move) -> String {
    let (k, h, s, t) = parts(g, m);
    let low = |c: Option<u16>| name(g, c).map(|n| n.to_lowercase()).unwrap_or_default();
    if let Move::PlayRule { zone, .. } = m {
        // planner/lockstep.py names the zone the card is played from in the source field.
        let zone = match zone {
            0 => "hand",
            1 => "discard",
            _ => "under",
        };
        return format!("play_rule|{}|{}|{}", low(h), zone, low(t));
    }
    if let Move::InkDiscard(_) = m {
        // So does an ink from the discard (planner/lockstep.py `free_move`, zone "discard").
        return format!("ink|{}|discard|", low(h));
    }
    match k {
        "sing" | "sing_together" => format!("sing|{}||", low(h)),
        // planner/lockstep.py lists a variant Shift once per card, whichever bases it takes.
        "shift_variant" => format!("shift_variant|{}||", low(h)),
        _ => format!("{k}|{}|{}|{}", low(h), low(s), low(t)),
    }
}

fn options(g: &Game) -> BTreeSet<String> {
    let mut out = BTreeSet::new();
    for m in g.legal().as_slice() {
        out.insert(option(g, *m));
        // planner/lockstep.py lists a two-base Shift through a permission once per stack order,
        // each naming its first base (shift_rules.py `variant_shift_targets`); this engine's one
        // move takes both orders (8.10.8.3: "Stack the two cards under the Duo Shift card in any
        // order"), so it stands for the option naming its other base too.
        if let Move::PlayRule { zone, index, how: How::Duo { a, b }, perm, cost } = *m {
            out.insert(option(g, Move::PlayRule { zone, index, how: How::Duo { a: b, b: a }, perm, cost }));
        }
    }
    out
}

/// (kind, hand card, source card, target card) of a move, named as in `planner/lockstep.py`.
fn parts(g: &Game, m: Move) -> (&'static str, Option<u16>, Option<u16>, Option<u16>) {
    let me = g.to_move();
    match m {
        Move::Ink(h) => ("ink", Some(g.hand_card(me, h)), None, None),
        Move::InkDiscard(i) => ("ink", g.zone_card(me, 1, i), None, None),
        Move::Play { hand, how } => {
            let c = Some(g.hand_card(me, hand));
            // A `shift_mode` static's Shift is Python's kind `shift_variant` (shift_rules.py).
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
            // A Shift names its base; a two-base Shift its first (`options` adds the other).
            let onto = match how {
                How::Shift { onto, .. } | How::Duo { a: onto, .. } => g.card_in(onto),
                _ => None,
            };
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

fn describe(g: &Game, m: Move) -> String {
    let (k, h, s, t) = parts(g, m);
    let mut out = format!("{m:?} = {k}");
    for (tag, c) in [("hand", h), ("source", s), ("target", t)] {
        if let Some(n) = name(g, c) {
            out.push_str(&format!(" {tag}:{n}"));
        }
    }
    out
}

fn same_card(g: &Game, c: Option<u16>, want: &Value) -> bool {
    match (want.as_str(), name(g, c)) {
        (None, _) => true,
        (Some(w), Some(n)) => w.eq_ignore_ascii_case(n),
        (Some(_), None) => false,
    }
}

/// The moves that can stand for the Python free move, from the strictest reading to the loosest:
/// 0 kind and every named card agree, 1 kind and the hand card, 2 kind only, 3 any move.
fn first_moves_for(g: &Game, action: &Value) -> (usize, Vec<Move>) {
    let all: Vec<Move> = g.legal().as_slice().to_vec();
    let kind = action["kind"].as_str().unwrap_or("");
    let kinds: &[&str] = match kind {
        "sing" | "begin_singing" => &["sing", "sing_together"],
        "ink" => &["ink"],
        "play" => &["play"],
        "shift" => &["shift"],
        // A shift_mode static (planner/lockstep.py), labelled from `Keywords::shift_variant`.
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
            kind_ok(m)
                && same_card(g, h, &action["hand"])
                && same_card(g, s, &action["source"])
                && same_card(g, t, &action["target"])
        })
        .collect();
    if !strict.is_empty() {
        return (0, strict);
    }
    let by_hand: Vec<Move> = all
        .iter()
        .copied()
        .filter(|m| kind_ok(m) && same_card(g, parts(g, *m).1, &action["hand"]))
        .collect();
    if !by_hand.is_empty() {
        return (1, by_hand);
    }
    let by_kind: Vec<Move> = all.iter().copied().filter(|m| kind_ok(m)).collect();
    if !by_kind.is_empty() {
        return (2, by_kind);
    }
    (3, all)
}

/// Equal except that each player's deck, hand and discard are compared as one collection.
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

/// Equal except that the last few cards of a deck are in another order.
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

/// Copy the Python engine's deck order, hand and discard into this engine after a random step.
fn resync(db: &CardDb, g: &mut Game, want: &Value) {
    for seat in 0..2u8 {
        let p = &want["players"][seat as usize];
        let get = |k: &str| cards(db, &p[k]).unwrap_or_default();
        let (deck, hand, discard) = (get("deck"), get("hand"), get("discard"));
        g.set_zone_cards(seat, &deck, &hand, Some(&discard));
    }
}

/// How far apart two summaries are, and a readable list of what differs.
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
            let first = a.iter().zip(b.iter()).position(|(x, y)| x != y).unwrap_or(a.len().min(b.len()));
            score += 1 + a.len().abs_diff(b.len());
            out.push(format!(
                "p{seat}.deck: sizes python {} / rust {}; first difference at position {first}: python {:?} / rust {:?}",
                a.len(),
                b.len(),
                a.get(first).and_then(|v| v.as_str()),
                b.get(first).and_then(|v| v.as_str())
            ));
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

/// A summary without the long deck lists, for reports.
fn trim(v: &Value) -> Value {
    let mut v = v.clone();
    if let Some(players) = v.get_mut("players").and_then(|p| p.as_array_mut()) {
        for p in players {
            let deck = p["deck"].as_array().cloned().unwrap_or_default();
            p["deck_size"] = json!(deck.len());
            p["deck"] = json!(deck.iter().take(5).collect::<Vec<_>>());
        }
    }
    v
}

#[cfg(test)]
mod tests {
    use super::*;

    fn card(db: &CardDb, name: &str) -> u16 {
        db.get(name).unwrap_or_else(|| panic!("no card {name}"))
    }

    fn singers(g: &Game, moves: &[Move]) -> BTreeSet<String> {
        moves.iter().filter_map(|m| name(g, parts(g, *m).2).map(String::from)).collect()
    }

    /// Two characters can sing Someone Will Lose His Head. Python's outcome set for the song
    /// (`outcome_set`, by `option`, which leaves out the singer) starts from both, so the outcome
    /// check does too; replaying the segment (`first_moves_for`) still takes the recorded singer,
    /// and a move other than a song keeps that strict reading in the outcome check as well.
    #[test]
    fn a_song_outcome_check_starts_from_every_singer() {
        let db = db();
        let song = card(&db, "Someone Will Lose His Head");
        let abu = card(&db, "Abu - Mischievous Monkey");
        let mushu = card(&db, "Mushu - Braggin' Dragon");
        let deck = vec![card(&db, "Hen Wen's Visions"); 40];
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
        g.test_spawn(0, abu, false, false).unwrap();
        g.test_spawn(0, mushu, false, false).unwrap();
        let sing = json!({"kind": "sing", "hand": "Someone Will Lose His Head",
                          "source": "Mushu - Braggin' Dragon", "target": null});
        let (level, strict) = first_moves_for(&g, &sing);
        assert_eq!(level, 0);
        assert_eq!(singers(&g, &strict), BTreeSet::from(["Mushu - Braggin' Dragon".to_string()]), "the recorded singer");
        let all = outcome_firsts(&g, &sing, strict);
        assert_eq!(
            singers(&g, &all),
            BTreeSet::from(["Abu - Mischievous Monkey".to_string(), "Mushu - Braggin' Dragon".to_string()]),
            "every singer, as Python's outcome set"
        );
        assert!(all.iter().all(|m| option(&g, *m) == "sing|someone will lose his head||"));
        let quest = json!({"kind": "quest", "hand": null, "source": "Mushu - Braggin' Dragon", "target": null});
        let (level, strict) = first_moves_for(&g, &quest);
        assert_eq!(level, 0);
        assert_eq!(strict.len(), 1, "Mushu's quest only");
        assert_eq!(outcome_firsts(&g, &quest, strict.clone()), strict);
    }

    /// A two-base Shift through a permission (The Horned King - Merciless Master's CAULDRON'S
    /// POWER: Mickey Mouse & Minnie Mouse - Adventuring Duo's Duo Shift from the discard; known
    /// issue A49). planner/lockstep.py lists it once per stack order, each naming its first base
    /// (shift_rules.py `variant_shift_targets`); this engine's one `How::Duo` move stands for both,
    /// so `options` names both bases.
    #[test]
    fn a_two_base_shift_through_a_permission_is_listed_once_per_base() {
        let db = db();
        let deck = vec![card(&db, "Hen Wen's Visions"); 40];
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_spawn(0, card(&db, "The Horned King - Merciless Master"), true, false).unwrap();
        g.test_spawn(0, card(&db, "Mickey Mouse - True Friend"), false, false).unwrap();
        g.test_spawn(0, card(&db, "Minnie Mouse - Spinning Skater"), false, false).unwrap();
        g.test_discard(0, card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo"));
        let rules: Vec<Move> = g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::PlayRule { .. })).collect();
        assert!(matches!(rules[..], [Move::PlayRule { how: How::Duo { .. }, .. }]), "one move: {rules:?}");
        let listed: BTreeSet<String> = options(&g).into_iter().filter(|o| o.starts_with("play_rule|")).collect();
        assert_eq!(
            listed,
            BTreeSet::from([
                "play_rule|mickey mouse & minnie mouse - adventuring duo|discard|mickey mouse - true friend".to_string(),
                "play_rule|mickey mouse & minnie mouse - adventuring duo|discard|minnie mouse - spinning skater".to_string(),
            ])
        );
    }

    /// The plain quota of a start keeps `KEEP` of its matching positions, the best-scored and the
    /// first found among equals, so with no targets named exactly the first ones, as before. The
    /// others go on to the further quota and stay open to the next start: they used to be marked
    /// seen as soon as they were found, so a later start could keep neither them nor the next best.
    /// A position found from two starts keeps the better score.
    #[test]
    fn a_position_found_but_not_kept_stays_open_to_the_next_start() {
        let mut q: Quotas<u64> = Quotas::default();
        // The first start finds positions 1 to 10, all alike: it keeps 1 to 8.
        q.start(true);
        for fp in 1..=10u64 {
            q.found(fp, 0, false, || (fp, true));
        }
        q.end_start();
        // The next finds 3 (kept already, here with a better score), 9 and 10, which it keeps.
        q.start(true);
        for (fp, score) in [(3u64, 7usize), (9, 0), (10, 0)] {
            q.found(fp, score, false, || (fp, true));
        }
        q.end_start();
        // One whose positions were all kept already keeps nothing more.
        q.start(true);
        for fp in [1u64, 2] {
            q.found(fp, 0, false, || (fp, true));
        }
        q.end_start();
        let (next, first) = q.finish();
        assert_eq!(first, 10, "all ten by the plain quotas");
        assert_eq!(next.iter().map(|(fp, _)| *fp).collect::<Vec<_>>(), vec![3, 1, 2, 4, 5, 6, 7, 8, 9, 10]);
        assert_eq!(next[0], (3, 7), "the better score, first");
    }

    /// A better-scored position takes the place of the worst one held (the last found among
    /// equals), which goes on to the further quota; a position no better than the worst goes there
    /// itself. Positions that don't offer the next segment's moves are returned only when none does.
    #[test]
    fn a_better_score_pushes_the_last_alike_position_to_the_further_quota() {
        let mut q: Quotas<u64> = Quotas::default();
        q.start(true);
        for fp in 1..=8u64 {
            q.found(fp, 0, false, || (fp, true));
        }
        q.found(9, 1, false, || (9, true));
        q.found(10, 0, false, || (10, true));
        q.end_start();
        let (next, first) = q.finish();
        assert_eq!(first, KEEP);
        assert_eq!(next.iter().map(|(fp, _)| *fp).collect::<Vec<_>>(), vec![9, 1, 2, 3, 4, 5, 6, 7, 8, 10]);
        let mut q: Quotas<u64> = Quotas::default();
        q.start(true);
        q.found(1, 0, false, || (1, false));
        q.found(2, 1, false, || (2, false));
        q.end_start();
        let (next, first) = q.finish();
        assert_eq!((next, first), (vec![(2, 1), (1, 0)], 2), "none offers the next moves: the spares");
    }

    /// Elsa - Spirit of Winter: "exert up to 2 chosen characters. They can't ready at the start
    /// of their next turn." Chosen among characters already exerted, many choices leave the same
    /// summary (rule 3.2.1.1 shows the difference only at that player's next Ready step). With
    /// nine of them, the choice Python made (its `vm_choose target:` labels) was past the 8
    /// look-alike positions kept per start, and the replay diverged two segments later, at the
    /// 'end' that starts that turn (corpus-r1/c00236 and nine more games). Positions are now
    /// ranked by how many of Python's targets they chose, so that one is kept.
    #[test]
    fn look_alike_positions_keep_the_one_with_pythons_targets() {
        assert_eq!(
            label_targets(&json!(["p1 resolve from:Julieta's Arepas target:Daisy Duck - Trendy Traveler amount:2",
                                  "p0 vm_choose target:Lumpy - Hunny Druid", "p0 end"])),
            vec!["daisy duck - trendy traveler".to_string(), "lumpy - hunny druid".to_string()]
        );
        let db = db();
        let elsa = card(&db, "Elsa - Spirit of Winter");
        let deck = vec![card(&db, "Hen Wen's Visions"); 40];
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[elsa], &[]], 0);
        g.test_main(0);
        g.test_ink(0, 8);
        let exerted = [
            "Abigail & Amelia - Gossiping Geese", "Abuelita - Loving Grandmother", "Aurora - Regal Princess",
            "Bagheera - Cautious Explorer", "Baloo - Laid-Back Bear", "Big Nose - Lovesick Poet",
            "Black Heron - Real Bad Egg", "Buzz Lightyear - Space Ranger", "Captain Hook - Concerned Captain",
        ];
        let mut last = 0u8;
        for n in exerted {
            last = g.test_spawn(0, card(&db, n), true, false).unwrap();
        }
        let cetus = g.test_spawn(1, card(&db, "Cetus - Mighty Serpent"), false, false).unwrap();
        let start = g.clone();
        // Python's game: Elsa chooses Captain Hook (the last of them) and Cetus, then both players
        // pass the turn.
        let play = g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Play { how: How::Cast { .. }, .. })).unwrap();
        g.apply(play);
        let mut picks = vec![last, cetus];
        while !g.is_settled() {
            let moves = g.legal();
            let m = moves
                .as_slice()
                .iter()
                .copied()
                .find(|m| matches!(m, Move::Choose(s) if picks.first() == Some(&(*s as u8))))
                .unwrap_or(moves.as_slice()[0]);
            if matches!(m, Move::Choose(s) if picks.first() == Some(&(s as u8))) {
                picks.remove(0);
            }
            g.apply(m);
        }
        assert!(picks.is_empty(), "Elsa chose both");
        let mut segs = vec![json!({"index": 0, "turn": 1, "seat": 0, "random": false, "after": g.summary(),
            "action": {"kind": "play", "hand": "Elsa - Spirit of Winter", "source": null, "target": null},
            "labels": ["p0 play hand:Elsa - Spirit of Winter exerted:False", "p0 resolve from:Elsa - Spirit of Winter",
                       "p0 vm_choose target:Captain Hook - Concerned Captain", "p0 vm_choose target:Cetus - Mighty Serpent"]})];
        for seat in [0, 1] {
            g.apply(Move::EndTurn);
            while !g.is_settled() {
                let m = g.legal().as_slice()[0];
                g.apply(m);
            }
            segs.push(json!({"index": segs.len(), "turn": 1, "seat": seat, "random": false, "after": g.summary(),
                "action": {"kind": "end", "hand": null, "source": null, "target": null}, "labels": [format!("p{seat} end")]}));
        }
        assert!(g.test_exerted(last) && !g.test_exerted(last - 1), "Captain Hook alone stays exerted at his Ready step");
        let result = run_segments(&db, start, &segs);
        assert_eq!(result["status"], "ok", "{result}");
        assert_eq!(result["passed"], 3);
    }
}
