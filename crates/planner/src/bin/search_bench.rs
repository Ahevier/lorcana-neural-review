//! Speed of the turn search (crates/planner/src/search.rs) in self-play with the stand-in board
//! score (`LoreBoardScorer`, lore and board size: NOT v4's learned score, so the numbers measure
//! the search and the engine, not a bot). Both seats use v4's settings unless told otherwise.
//!
//!   search_bench [--games N] [--seed S] [--width W] [--depth D] [--max-moves M]
//!                [--no-lethal] [--no-dedupe] [--no-quiesce]
//!                [--samples K] [--vote] [--keep-looked-at] [--hide-all]
//!   search_bench --grid [--games N] [--seed S] [--positions M]
//!   search_bench --depth-units RECORDS.jsonl
//!
//! `--grid` times one search from each of the same positions under every setting of a grid:
//! re-deals per search K = 1, 4, 16 by beam width 8, 16, 32 (mean aggregation), and K = 4, 16 at
//! width 8 with the vote. The positions are those where a pilot with v4's settings searched in
//! self-play (up to M, default 160, from N games, default 8); every search there is a fresh
//! pilot with the same seed, so the settings are compared on identical work.
//!
//! Decks are sampled as planner/test_planner.py's `random_legal_deck` does (search.py
//! `random_deck`): two random inks, 60 cards drawn uniformly from four copies of each Core card
//! (data/core_pool.txt) of those inks. It reports moves, decisions, searches, nodes, nodes per
//! second, time per decision and per search, and, for each kind of free move, how many moves the
//! move and everything after it up to the next free move took (the depth unit, see search.rs).
//!
//! `--depth-units` compares the depth unit of the two engines on the same play. RECORDS holds
//! recorded games as planner/lockstep.py's `record_for` writes them (setup, initial summary, one
//! segment per free move with the position after it), each segment also carrying `py_mine` and
//! `py_mine_forced`: how many actions the Python engine took in it for the seat that made the
//! free move, and how many of those were forced. For each segment this finds the fewest moves of
//! this engine that reach the same position (`Game::summary`) and counts that seat's moves the
//! same way. Segments with a shuffle or a random choice end the game's comparison (this engine
//! would need lockstep's hints to follow them), as does a segment it cannot reproduce. Nothing is
//! chosen or learned from it.
//!
//! RECORDS can be written from a corpus (planner/runs/corpus-1/traces.jsonl: this project's engine
//! test games, not guest games) by `record_for`'s replay loop with the counts added, from the lab
//! root with `python3 -B`:
//!
//! ```text
//! from planner import fastsim; from planner.match import engine_and_cards
//! from planner.lockstep import MAIN, free_move, label, summary; from experiment_core import acting_seat
//! fastsim.enable(); E, _ = engine_and_cards()
//! for t in traces:
//!     s = E.new_game(t['decks'], t['seed'], t['start'], t['mulligans']); states, acts, n = [s], [], []
//!     for seat, i in t['moves']:
//!         legal = E.legal_actions(s); acts.append(legal[i]); n.append(len(legal))
//!         s = E.step(s, legal[i], check_legal=False); states.append(s)
//!     mains = [i for i, a in enumerate(acts) if a['kind'] in MAIN]
//!     for k, a in enumerate(mains):                    # one segment per free move
//!         b = mains[k + 1] if k + 1 < len(mains) else len(acts); seat = acting_seat(states[a])
//!         mine = [j for j in range(a, b) if acting_seat(states[j]) == seat]
//!         segment = {'turn': states[a].turn, 'seat': seat, 'action': free_move(E, states[a], acts[a]),
//!                    'random': states[b].shuffle_counter != states[a].shuffle_counter,
//!                    'after': summary(E, states[b]), 'py_actions': b - a, 'py_mine': len(mine),
//!                    'py_mine_forced': sum(n[j] == 1 for j in mine)}
//!     record = {'setup': {'decks': [[label(E, c) for c in p.deck] for p in states[0].players],
//!                         'hands': [[label(E, c) for c in p.hand] for p in states[0].players],
//!                         'starting': states[0].starting_player},
//!               'initial': summary(E, states[0]), 'segments': [...]}
//! ```

use std::collections::BTreeMap;
use std::time::Instant;

use lorcana_engine::{db, CardDb, Game, Move, Opening, Outcome, Rng};
use lorcana_planner::search::{Aggregate, LoreBoardScorer, Pilot, PlannerConfig};
use lorcana_planner::Scorer;

const CORE_POOL: &str = include_str!("../../../../data/core_pool.txt");

fn main() {
    let mut games = 4usize;
    let mut seed = 1u64;
    let mut max_moves = 3000usize;
    let mut cfg = PlannerConfig::default();
    let mut positions = 160usize;
    let mut want_grid = false;
    let mut games_set = false;
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        let mut num = |name: &str| -> u64 {
            args.next().and_then(|v| v.parse().ok()).unwrap_or_else(|| panic!("{name} needs a number"))
        };
        match a.as_str() {
            "--games" => {
                games = num("--games") as usize;
                games_set = true;
            }
            "--seed" => seed = num("--seed"),
            "--width" => cfg.width = num("--width") as usize,
            "--depth" => cfg.depth = num("--depth") as usize,
            "--max-moves" => max_moves = num("--max-moves") as usize,
            "--no-lethal" => cfg.lethal = false,
            "--no-dedupe" => cfg.dedupe = false,
            "--no-quiesce" => cfg.quiesce = false,
            "--samples" => cfg.samples = num("--samples") as usize,
            "--vote" => cfg.aggregate = Aggregate::Vote,
            "--keep-looked-at" => cfg.keep_looked_at = true,
            "--hide-all" => cfg.hide_all = true,
            "--positions" => positions = num("--positions") as usize,
            "--grid" => want_grid = true,
            "--depth-units" => {
                let path = args.next().expect("--depth-units needs a file");
                depth_units(&path);
                return;
            }
            other => panic!("unknown argument {other}"),
        }
    }
    if want_grid {
        grid(if games_set { games } else { 8 }, seed, positions);
        return;
    }
    let db = db();
    let pool = core_pool(&db);
    let mut rng = Rng::new(seed.wrapping_mul(0x9e37_79b9_7f4a_7c15) ^ 0x5eed);

    let mut decision_ms: Vec<f64> = Vec::new();
    let mut search_ms_total = 0.0f64;
    let mut searches = 0u64;
    let mut nodes = 0u64;
    let mut total_ms = 0.0f64;
    let mut moves_total = 0usize;
    let mut forced = 0usize;
    let mut results: Vec<String> = Vec::new();
    // Per free-move kind: segments, moves (the free move included), payment choices, forced moves.
    let mut segs: BTreeMap<&'static str, [u64; 4]> = BTreeMap::new();
    let mut turns = 0u64;
    let mut turn_moves = 0u64;
    let mut stats_sum = lorcana_planner::search::Stats::default();
    // Positions sampled from the games, for the cost of each part of a node.
    let mut samples: Vec<(Game, u8)> = Vec::new();

    for game_i in 0..games {
        let deck_a = random_deck(&db, &pool, &mut rng);
        let deck_b = random_deck(&db, &pool, &mut rng);
        let gseed = seed.wrapping_add(game_i as u64 * 7919);
        let mut g = Game::begin(db.clone(), &deck_a, &deck_b, gseed, Opening::Keep);
        let mut pilots = [
            Pilot::new(PlannerConfig { seed: gseed ^ 0xa11ce, ..cfg }, LoreBoardScorer),
            Pilot::new(PlannerConfig { seed: gseed ^ 0xb0b, ..cfg }, LoreBoardScorer),
        ];
        let mut moves = 0usize;
        let mut seg: Option<(&'static str, [u64; 4])> = None;
        let mut last_clock = (g.active(), g.turn());
        while g.outcome() == Outcome::Ongoing && moves < max_moves {
            let seat = g.to_move();
            let legal = g.legal();
            let legal = legal.as_slice();
            if legal.is_empty() {
                break;
            }
            let before = pilots[seat as usize].stats();
            let t = Instant::now();
            let i = pilots[seat as usize].choose(&g, seat, legal);
            let ms = t.elapsed().as_secs_f64() * 1e3;
            let after = pilots[seat as usize].stats();
            total_ms += ms;
            if legal.len() > 1 {
                decision_ms.push(ms);
            } else {
                forced += 1;
            }
            if after.searches > before.searches {
                searches += after.searches - before.searches;
                search_ms_total += ms;
            }
            nodes += after.nodes - before.nodes;
            let mv = legal[i];
            let paying = g.search_paying();
            // Depth-unit tally: a free move starts a segment; choices extend it.
            if let Some(kind) = free_kind(mv, &g) {
                if let Some((k, c)) = seg.take() {
                    let e = segs.entry(k).or_insert([0; 4]);
                    for j in 0..4 {
                        e[j] += c[j];
                    }
                }
                seg = Some((kind, [1, 1, 0, (legal.len() == 1) as u64]));
            } else if let Some((_, c)) = seg.as_mut() {
                c[1] += 1;
                c[2] += paying as u64;
                c[3] += (legal.len() == 1) as u64;
            }
            if legal.len() > 1 && moves % 5 == 0 && samples.len() < 400 {
                samples.push((g.clone(), seat));
            }
            g.apply(mv);
            moves += 1;
            turn_moves += 1;
            if (g.active(), g.turn()) != last_clock {
                turns += 1;
                last_clock = (g.active(), g.turn());
            }
        }
        if let Some((k, c)) = seg.take() {
            let e = segs.entry(k).or_insert([0; 4]);
            for j in 0..4 {
                e[j] += c[j];
            }
        }
        for p in &pilots {
            let s = p.stats();
            stats_sum.searches += s.searches;
            stats_sum.nodes += s.nodes;
            stats_sum.replans += s.replans;
            stats_sum.greedy += s.greedy;
            stats_sum.lethal_found += s.lethal_found;
            stats_sum.lethal_searches += s.lethal_searches;
        }
        moves_total += moves;
        let result = match g.outcome() {
            Outcome::Win(w) => format!("seat {w} won"),
            Outcome::Draw => "draw".into(),
            Outcome::Ongoing => format!("stopped at {moves} moves"),
        };
        println!(
            "game {game_i}: {result}, lore {}-{}, round {}, {moves} moves",
            g.lore(0),
            g.lore(1),
            g.turn()
        );
        results.push(result);
    }

    let costs = node_costs(&samples);
    decision_ms.sort_by(|a, b| a.partial_cmp(b).unwrap());
    let pct = |q: f64| -> f64 {
        if decision_ms.is_empty() {
            0.0
        } else {
            decision_ms[((decision_ms.len() - 1) as f64 * q).round() as usize]
        }
    };
    let decisions = decision_ms.len();
    let mean = if decisions > 0 { decision_ms.iter().sum::<f64>() / decisions as f64 } else { 0.0 };
    println!();
    println!("settings: {cfg:?}");
    println!("Game is {} bytes; one clone is a copy of that plus the turn history", std::mem::size_of::<Game>());
    println!(
        "games {games}, moves {moves_total} ({forced} forced), decisions with a choice {decisions}, turns {turns} \
         ({:.1} moves per turn)",
        turn_moves as f64 / turns.max(1) as f64
    );
    println!(
        "searches {searches}, nodes {nodes}, replans {}, greedy {}, win checks {} (wins found {})",
        stats_sum.replans, stats_sum.greedy, stats_sum.lethal_searches, stats_sum.lethal_found
    );
    println!(
        "time in choose {:.1} s; {:.0} nodes/s over all of it; {:.0} nodes/s inside searching decisions",
        total_ms / 1e3,
        nodes as f64 / (total_ms / 1e3).max(1e-9),
        nodes as f64 / (search_ms_total / 1e3).max(1e-9)
    );
    println!(
        "ms per decision: mean {mean:.2}, median {:.2}, p90 {:.2}, p99 {:.2}, max {:.2}; ms per search {:.2}; \
         nodes per search {:.0}",
        pct(0.5),
        pct(0.9),
        pct(0.99),
        pct(1.0),
        search_ms_total / searches.max(1) as f64,
        nodes as f64 / searches.max(1) as f64
    );
    println!(
        "per call, over {} sampled positions: clone {:.2} us, legal {:.2} us, apply {:.2} us, key {:.2} us, \
         signature {:.2} us, stand-in score {:.2} us",
        samples.len(),
        costs[0],
        costs[1],
        costs[2],
        costs[3],
        costs[4],
        costs[5]
    );
    println!();
    println!("moves per free move and what follows it (to the next free move):");
    println!("  {:<16} {:>8} {:>10} {:>10} {:>10}", "free move", "count", "moves/seg", "payments", "forced");
    let mut all = [0u64; 4];
    for (k, c) in &segs {
        for j in 0..4 {
            all[j] += c[j];
        }
        println!(
            "  {:<16} {:>8} {:>10.3} {:>10.3} {:>10.3}",
            k,
            c[0],
            c[1] as f64 / c[0] as f64,
            c[2] as f64 / c[0] as f64,
            c[3] as f64 / c[0] as f64
        );
    }
    println!(
        "  {:<16} {:>8} {:>10.3} {:>10.3} {:>10.3}",
        "all",
        all[0],
        all[1] as f64 / all[0].max(1) as f64,
        all[2] as f64 / all[0].max(1) as f64,
        all[3] as f64 / all[0].max(1) as f64
    );
    let seg_json: serde_json::Map<String, serde_json::Value> = segs
        .iter()
        .map(|(k, c)| (k.to_string(), serde_json::json!({"segments": c[0], "moves": c[1], "payments": c[2], "forced": c[3]})))
        .collect();
    println!();
    println!(
        "{}",
        serde_json::json!({
            "games": games, "seed": seed, "moves": moves_total, "decisions": decisions, "searches": searches,
            "nodes": nodes, "seconds": total_ms / 1e3, "search_seconds": search_ms_total / 1e3,
            "nodes_per_second": nodes as f64 / (total_ms / 1e3).max(1e-9),
            "ms_per_decision": {"mean": mean, "median": pct(0.5), "p90": pct(0.9), "p99": pct(0.99), "max": pct(1.0)},
            "ms_per_search": search_ms_total / searches.max(1) as f64,
            "us_per_call": {"clone": costs[0], "legal": costs[1], "apply": costs[2], "key": costs[3],
                            "signature": costs[4], "stand_in_score": costs[5]},
            "replans": stats_sum.replans, "greedy": stats_sum.greedy,
            "lethal_searches": stats_sum.lethal_searches, "lethal_found": stats_sum.lethal_found,
            "results": results, "segments": seg_json,
            "config": {"width": cfg.width, "depth": cfg.depth, "lethal": cfg.lethal, "dedupe": cfg.dedupe,
                       "quiesce": cfg.quiesce, "lethal_width": cfg.lethal_width, "lethal_depth": cfg.lethal_depth,
                       "quiet_budget": cfg.quiet_budget, "samples": cfg.samples,
                       "aggregate": format!("{:?}", cfg.aggregate), "keep_looked_at": cfg.keep_looked_at,
                       "hide_all": cfg.hide_all},
        })
    );
}

/// Microseconds per call of each part of a node, over `samples`: clone, legal, apply (on a clone,
/// clone time taken out), key, signature, stand-in score.
fn node_costs(samples: &[(Game, u8)]) -> [f64; 6] {
    let mut t = [0f64; 6];
    let mut n = [0u64; 6];
    let mut key = Vec::new();
    let mut sig = Vec::new();
    let mut sink = 0u64;
    for (g, seat) in samples {
        let reps = 20;
        let s = Instant::now();
        for _ in 0..reps {
            let c = g.clone();
            sink = sink.wrapping_add(c.turn() as u64);
        }
        t[0] += s.elapsed().as_secs_f64();
        n[0] += reps;
        let s = Instant::now();
        let mut legal = g.legal();
        for _ in 1..reps {
            legal = g.legal();
        }
        t[1] += s.elapsed().as_secs_f64();
        n[1] += reps;
        let per_clone = t[0] / n[0] as f64;
        for &m in legal.as_slice() {
            let s = Instant::now();
            let mut c = g.clone();
            c.apply(m);
            t[2] += s.elapsed().as_secs_f64() - per_clone;
            n[2] += 1;
            let s = Instant::now();
            c.search_key(&mut key);
            t[3] += s.elapsed().as_secs_f64();
            n[3] += 1;
            let s = Instant::now();
            c.search_signature(*seat, &mut sig);
            t[4] += s.elapsed().as_secs_f64();
            n[4] += 1;
            let s = Instant::now();
            let v = LoreBoardScorer.value(&c, *seat);
            t[5] += s.elapsed().as_secs_f64();
            n[5] += 1;
            sink = sink.wrapping_add(v as u64 + key.len() as u64 + sig.len() as u64);
        }
    }
    std::hint::black_box(sink);
    let mut out = [0f64; 6];
    for i in 0..6 {
        out[i] = 1e6 * t[i] / n[i].max(1) as f64;
    }
    out
}

/// The kind of a free main-phase move (lockstep.py `MAIN`), or None for a choice.
fn free_kind(mv: Move, g: &Game) -> Option<&'static str> {
    if g.search_open() {
        return None;
    }
    Some(match mv {
        Move::Mulligan(_) => "mulligan",
        Move::Ink(_) | Move::InkDiscard(_) => "ink",
        Move::Play { hand, how } => {
            let card = g.zone_card(g.active(), 0, hand).map(|c| g.db.cards[c as usize].ctype);
            match (how, card) {
                (lorcana_engine::How::Shift { .. } | lorcana_engine::How::Duo { .. }, _) => "shift",
                (lorcana_engine::How::Sing { .. } | lorcana_engine::How::SingAll | lorcana_engine::How::Together, _) => "sing",
                (_, Some(lorcana_engine::CType::Action)) => "play action",
                (_, Some(lorcana_engine::CType::Character)) => "play character",
                _ => "play item/loc",
            }
        }
        Move::PlayRule { .. } => "play_rule",
        Move::Quest(_) => "quest",
        Move::Challenge { .. } => "challenge",
        Move::Relocate { .. } => "move",
        Move::Activate { .. } => "activate",
        Move::Boost(_) => "boost",
        Move::EndTurn => "end",
        Move::Choose(_) | Move::Decline => return None,
    })
}

/// The Core cards this engine knows, by id.
fn core_pool(db: &CardDb) -> Vec<u16> {
    let mut out: Vec<u16> = CORE_POOL
        .lines()
        .map(str::trim)
        .filter(|l| !l.is_empty())
        .filter_map(|name| db.get(name))
        .filter(|&id| db.cards[id as usize].implemented && db.cards[id as usize].inks != 0)
        .collect();
    out.sort_unstable();
    out.dedup();
    out
}

/// search.py `random_deck`: two inks, 60 cards drawn without replacement from four copies of every
/// pool card whose inks are among them.
fn random_deck(db: &CardDb, pool: &[u16], rng: &mut Rng) -> Vec<u16> {
    loop {
        let a = rng.gen_index(6) as u8;
        let mut b = rng.gen_index(5) as u8;
        if b >= a {
            b += 1;
        }
        let colors = (1u8 << a) | (1u8 << b);
        let cards: Vec<u16> = pool.iter().copied().filter(|&c| db.cards[c as usize].inks & !colors == 0).collect();
        if cards.len() < 15 {
            continue;
        }
        let mut copies: Vec<u16> = cards.iter().flat_map(|&c| std::iter::repeat(c).take(4)).collect();
        rng.shuffle(&mut copies);
        copies.truncate(60);
        copies.sort_unstable();
        return copies;
    }
}

/// Fewest moves of this engine from `start` (a free-move point) to a position whose summary is
/// `want`, through the next free-move point: (position, counts) with counts = [moves, moves by
/// `seat`, of those forced, of those payments]. Breadth first, at most `budget` positions.
fn reach(start: &Game, want: &serde_json::Value, seat: u8, budget: usize) -> Option<(Game, [u32; 4])> {
    let mut level: Vec<(Game, [u32; 4])> = vec![(start.clone(), [0; 4])];
    let mut visited = 0usize;
    for depth in 0..40 {
        let mut next = Vec::new();
        for (g, c) in &level {
            let legal = g.legal();
            let mine = g.to_move() == seat;
            let paying = g.search_paying();
            for &m in legal.as_slice() {
                let mut child = g.clone();
                child.apply(m);
                visited += 1;
                let mut cc = *c;
                cc[0] += 1;
                if mine {
                    cc[1] += 1;
                    cc[2] += (legal.len == 1) as u32;
                    cc[3] += paying as u32;
                }
                if child.is_settled() {
                    if child.summary() == *want {
                        return Some((child, cc));
                    }
                } else if depth + 1 < 40 {
                    next.push((child, cc));
                }
                if visited > budget {
                    return None;
                }
            }
        }
        if next.is_empty() {
            return None;
        }
        level = next;
    }
    None
}

fn depth_units(path: &str) {
    let db = db();
    let text = std::fs::read_to_string(path).unwrap_or_else(|e| panic!("reading {path}: {e}"));
    let ids = |v: &serde_json::Value| -> Option<Vec<u16>> {
        v.as_array()?.iter().map(|c| db.get(c.as_str()?)).collect()
    };
    // Per free-move kind: segments, Python moves (mine), Python forced, Rust moves (mine), Rust
    // forced, Rust payments, segments where Python took more / fewer.
    let mut by_kind: BTreeMap<String, [u64; 8]> = BTreeMap::new();
    let mut turns: Vec<(u32, u32)> = Vec::new();
    let (mut games, mut opened, mut stopped_random, mut stopped_unmatched, mut stopped_budget) = (0, 0, 0, 0, 0);
    let mut diff_hist: BTreeMap<i64, u64> = BTreeMap::new();
    for line in text.lines().filter(|l| !l.trim().is_empty()) {
        games += 1;
        let rec: serde_json::Value = serde_json::from_str(line).expect("record");
        let setup = &rec["setup"];
        let (Some(d0), Some(d1), Some(h0), Some(h1)) =
            (ids(&setup["decks"][0]), ids(&setup["decks"][1]), ids(&setup["hands"][0]), ids(&setup["hands"][1]))
        else {
            continue;
        };
        let starting = setup["starting"].as_u64().unwrap_or(0) as u8;
        let mut g = Game::from_setup(db.clone(), [&d0, &d1], [&h0, &h1], starting);
        if g.summary() != rec["initial"] {
            continue;
        }
        opened += 1;
        let mut turn_key = None;
        let mut turn_tot = (0u32, 0u32);
        for seg in rec["segments"].as_array().into_iter().flatten() {
            if seg["random"].as_bool().unwrap_or(false) {
                stopped_random += 1;
                break;
            }
            let seat = seg["seat"].as_u64().unwrap_or(0) as u8;
            let py = seg["py_mine"].as_u64().unwrap_or(0);
            let py_forced = seg["py_mine_forced"].as_u64().unwrap_or(0);
            let Some((next, c)) = reach(&g, &seg["after"], seat, 20_000) else {
                // Tell a budget stop from a real mismatch only roughly: both end the comparison.
                if seg["py_actions"].as_u64().unwrap_or(0) > 6 {
                    stopped_budget += 1;
                } else {
                    stopped_unmatched += 1;
                }
                break;
            };
            let kind = seg["action"]["kind"].as_str().unwrap_or("?").to_string();
            let e = by_kind.entry(kind).or_insert([0; 8]);
            e[0] += 1;
            e[1] += py;
            e[2] += py_forced;
            e[3] += c[1] as u64;
            e[4] += c[2] as u64;
            e[5] += c[3] as u64;
            e[6] += (py > c[1] as u64) as u64;
            e[7] += (py < c[1] as u64) as u64;
            *diff_hist.entry(py as i64 - c[1] as i64).or_insert(0) += 1;
            let key = (seg["turn"].as_u64().unwrap_or(0), seat);
            if turn_key != Some(key) {
                if turn_key.is_some() {
                    turns.push(turn_tot);
                }
                turn_key = Some(key);
                turn_tot = (0, 0);
            }
            turn_tot.0 += py as u32;
            turn_tot.1 += c[1];
            g = next;
        }
        if turn_key.is_some() {
            turns.push(turn_tot);
        }
    }
    println!(
        "games {games}, opened {opened}; comparisons ended by a random segment {stopped_random}, \
         by an unreproduced segment {stopped_unmatched}, by the search budget {stopped_budget}"
    );
    println!("moves of the seat that made the free move, per segment (Python actions vs this engine's moves):");
    println!(
        "  {:<14} {:>8} {:>9} {:>9} {:>9} {:>9} {:>9} {:>8} {:>8}",
        "free move", "segments", "python", "py forced", "rust", "rs forced", "payments", "py more", "py fewer"
    );
    let mut all = [0u64; 8];
    for (k, e) in &by_kind {
        for j in 0..8 {
            all[j] += e[j];
        }
        let n = e[0] as f64;
        println!(
            "  {:<14} {:>8} {:>9.3} {:>9.3} {:>9.3} {:>9.3} {:>9.3} {:>8} {:>8}",
            k,
            e[0],
            e[1] as f64 / n,
            e[2] as f64 / n,
            e[3] as f64 / n,
            e[4] as f64 / n,
            e[5] as f64 / n,
            e[6],
            e[7]
        );
    }
    let n = all[0].max(1) as f64;
    println!(
        "  {:<14} {:>8} {:>9.3} {:>9.3} {:>9.3} {:>9.3} {:>9.3} {:>8} {:>8}",
        "all",
        all[0],
        all[1] as f64 / n,
        all[2] as f64 / n,
        all[3] as f64 / n,
        all[4] as f64 / n,
        all[5] as f64 / n,
        all[6],
        all[7]
    );
    println!("python minus rust, per segment: {diff_hist:?}");
    let over = |d: u32, f: fn(&(u32, u32)) -> u32| turns.iter().filter(|t| f(t) > d).count();
    let tn = turns.len().max(1) as f64;
    let (py_sum, rs_sum): (u64, u64) = turns.iter().fold((0, 0), |a, t| (a.0 + t.0 as u64, a.1 + t.1 as u64));
    println!(
        "turns {} (complete or cut by the end of a comparison): mean per turn python {:.2}, rust {:.2}; \
         turns longer than 12: python {:.1}%, rust {:.1}%; longer than 10: python {:.1}%, rust {:.1}%",
        turns.len(),
        py_sum as f64 / tn,
        rs_sum as f64 / tn,
        100.0 * over(12, |t| t.0) as f64 / tn,
        100.0 * over(12, |t| t.1) as f64 / tn,
        100.0 * over(10, |t| t.0) as f64 / tn,
        100.0 * over(10, |t| t.1) as f64 / tn
    );
}

/// `--grid`: one search from each of the same positions under each setting of the grid.
fn grid(games: usize, seed: u64, positions: usize) {
    let db = db();
    let pool = core_pool(&db);
    let mut rng = Rng::new(seed.wrapping_mul(0x9e37_79b9_7f4a_7c15) ^ 0x5eed);
    let mut roots: Vec<(Game, u8)> = Vec::new();
    let mut played = 0usize;
    'games: for game_i in 0..games {
        played += 1;
        let deck_a = random_deck(&db, &pool, &mut rng);
        let deck_b = random_deck(&db, &pool, &mut rng);
        let gseed = seed.wrapping_add(game_i as u64 * 7919);
        let mut g = Game::begin(db.clone(), &deck_a, &deck_b, gseed, Opening::Keep);
        let cfg = PlannerConfig::default();
        let mut pilots = [
            Pilot::new(PlannerConfig { seed: gseed ^ 0xa11ce, ..cfg }, LoreBoardScorer),
            Pilot::new(PlannerConfig { seed: gseed ^ 0xb0b, ..cfg }, LoreBoardScorer),
        ];
        let mut moves = 0;
        while g.outcome() == Outcome::Ongoing && moves < 3000 {
            let seat = g.to_move();
            let legal = g.legal();
            if legal.len == 0 {
                break;
            }
            let before = pilots[seat as usize].stats().searches;
            let probe = g.clone();
            let i = pilots[seat as usize].choose(&g, seat, legal.as_slice());
            if pilots[seat as usize].stats().searches > before {
                roots.push((probe, seat));
                if roots.len() >= positions {
                    break 'games;
                }
            }
            g.apply(legal.as_slice()[i]);
            moves += 1;
        }
    }
    println!("{} positions where a pilot with v4's settings searched, from {played} self-play games (seed {seed})", roots.len());
    println!("stand-in score (LoreBoardScorer); one fresh pilot (seed 7) per search; times in ms per search");
    println!();
    println!("| samples | width | aggregate | ms mean | ms median | ms p90 | ms max | nodes/search | nodes/s |");
    println!("|--------:|------:|-----------|--------:|----------:|-------:|-------:|-------------:|--------:|");
    let mut settings: Vec<(usize, usize, Aggregate)> = Vec::new();
    for k in [1usize, 4, 16] {
        for w in [8usize, 16, 32] {
            settings.push((k, w, Aggregate::Mean));
        }
    }
    settings.push((4, 8, Aggregate::Vote));
    settings.push((16, 8, Aggregate::Vote));
    let mut rows = Vec::new();
    for (k, w, agg) in settings {
        let mut ms: Vec<f64> = Vec::with_capacity(roots.len());
        let mut nodes = 0u64;
        for (pos, seat) in &roots {
            let cfg = PlannerConfig { samples: k, width: w, aggregate: agg, seed: 7, ..PlannerConfig::default() };
            let mut pilot = Pilot::new(cfg, LoreBoardScorer);
            let t = Instant::now();
            let plan = pilot.search(pos, *seat);
            ms.push(t.elapsed().as_secs_f64() * 1e3);
            std::hint::black_box(plan);
            nodes += pilot.stats().nodes;
        }
        let total: f64 = ms.iter().sum();
        ms.sort_by(|a, b| a.partial_cmp(b).unwrap());
        let q = |f: f64| if ms.is_empty() { 0.0 } else { ms[((ms.len() - 1) as f64 * f).round() as usize] };
        let n = ms.len().max(1) as f64;
        let agg_name = if k == 1 { "-" } else if agg == Aggregate::Vote { "vote" } else { "mean" };
        println!(
            "| {k:>7} | {w:>5} | {agg_name:<9} | {:>7.2} | {:>9.2} | {:>6.2} | {:>6.1} | {:>12.0} | {:>7.0} |",
            total / n,
            q(0.5),
            q(0.9),
            q(1.0),
            nodes as f64 / n,
            nodes as f64 / (total / 1e3).max(1e-9)
        );
        rows.push(serde_json::json!({"samples": k, "width": w, "aggregate": agg_name, "ms_mean": total / n,
            "ms_median": q(0.5), "ms_p90": q(0.9), "ms_max": q(1.0), "nodes_per_search": nodes as f64 / n,
            "nodes_per_second": nodes as f64 / (total / 1e3).max(1e-9)}));
    }
    println!();
    println!("{}", serde_json::json!({"positions": roots.len(), "games": played, "seed": seed, "grid": rows}));
}
