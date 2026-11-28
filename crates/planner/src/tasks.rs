//! Game tasks (`lorcana-rust-selfplay-tasks/1`): what bin selfplay and bin eval_games play.
//!
//! One JSON line per game: `pair`, `start` (0 or 1), `game` = `pair * 2 + start`, `seed`, `decks`
//! (card full names, in the order `Game::begin` takes them), `deck_kinds`, and `setup`: the exact
//! deal, `decks_top_first` and `hands` (full names) and `starting` (the seat that takes the first
//! turn), plus optionally `rng_seed` (the engine's random stream; the game seed when absent, as
//! for planner/rust_selfplay_data.py `tasks`, which deals planner/selfplay.py's games) and
//! `initial` (the Python engine's opening, which bin selfplay checks the deal against). An optional
//! top-level `opening` ("keep" when absent, or "mulligan") says whether both players keep these hands
//! or first decide what to put back from them (2.2.2; `Game::from_setup_opening`).
//!
//! # Fixed decks ([`fixed_deals`], bin fixed_tasks)
//!
//! For learning on fixed decks (deck search off): deal `k` of `deals` uses the decks of pairing
//! `pairings(n)[k % len]` (every unordered pair `i <= j`, mirrors included, in a fixed order), the
//! seed `seed_base + k` and the pair id `pair_base + k`. Both decks are shuffled by one stream,
//! `Rng::new(mix64(2 * seed))`, deck `i` then deck `j`; the first 7 cards of each are its hand, the
//! rest its deck, top first; both players keep (as planner/selfplay.py never mulligans). The engine's
//! random stream is `Rng::new(mix64(2 * seed + 1))`. Each deal is played twice, `start` 0 and 1 (the
//! seat that takes the first turn), with exactly the same cards. `mix64` (the splitmix64 output
//! function) decorrelates consecutive seeds: the engine's xorshift `Rng` seeded with `s` and `s + 1`
//! gives related first numbers, which would make neighbouring deals' shuffles alike.

use std::collections::BTreeMap;
use std::path::Path;

use lorcana_engine::{CardDb, Opening, Rng};
use serde_json::{json, Value};

use crate::record::Setup;

pub const FORMAT: &str = "lorcana-rust-selfplay-tasks/1";
pub const DECKS_FORMAT: &str = "lorcana-fixed-decks/1";
/// Cards in an opening hand.
pub const HAND: usize = 7;

/// One game to play.
#[derive(Clone, Debug)]
pub struct Task {
    pub pair: u64,
    pub start: u8,
    pub game: u64,
    pub seed: u64,
    pub decks: [Vec<u16>; 2],
    pub deck_kinds: [String; 2],
    pub setup: Setup,
    /// Cards in the decks this engine has not implemented (a driver refuses such games).
    pub unimplemented: Vec<String>,
    pub made_by: String,
    /// The Python engine's opening, as planner/lockstep.py `summary` describes it.
    pub initial: Option<Value>,
}

/// Reads a task file. Every card must be in `db`; game ids must be unique.
pub fn read_tasks(path: &Path, db: &CardDb) -> Result<Vec<Task>, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut out = Vec::new();
    let mut missing = BTreeMap::new();
    for (k, line) in text.lines().enumerate().filter(|(_, l)| !l.trim().is_empty()) {
        let at = format!("{}:{}", path.display(), k + 1);
        let v: Value = serde_json::from_str(line).map_err(|e| format!("{at}: {e}"))?;
        if v["format"].as_str() != Some(FORMAT) {
            return Err(format!("{at}: format {:?}, expected {FORMAT:?}", v["format"]));
        }
        let mut cards = |x: &Value| -> Result<Vec<u16>, String> {
            Ok(x.as_array()
                .ok_or_else(|| format!("{at}: expected a list of cards"))?
                .iter()
                .filter_map(|c| {
                    let name = c.as_str().unwrap_or("");
                    let id = db.get(name);
                    if id.is_none() {
                        *missing.entry(name.to_string()).or_insert(0) += 1;
                    }
                    id
                })
                .collect())
        };
        let decks = [cards(&v["decks"][0])?, cards(&v["decks"][1])?];
        let s = &v["setup"];
        let decks_top_first = [cards(&s["decks_top_first"][0])?, cards(&s["decks_top_first"][1])?];
        let hands = [cards(&s["hands"][0])?, cards(&s["hands"][1])?];
        let int = |x: &Value, what: &str| x.as_u64().ok_or_else(|| format!("{at}: no {what}"));
        let starting = int(&s["starting"], "setup.starting")? as u8;
        let start = int(&v["start"], "start")? as u8;
        let (pair, game, seed) = (int(&v["pair"], "pair")?, int(&v["game"], "game")?, int(&v["seed"], "seed")?);
        if start > 1 || starting > 1 || game != pair * 2 + u64::from(start) {
            return Err(format!("{at}: start {start}, starting {starting}, game {game} for pair {pair}"));
        }
        // The engine's random stream: the task's own, else the game seed, as the Python state's
        // random_seed is for planner/selfplay.py's games.
        let rng_seed = match &s["rng_seed"] {
            Value::Null => seed,
            x => int(x, "setup.rng_seed")?,
        };
        // The opening step (optional `opening`, "keep" when absent): "mulligan" makes each player
        // decide what to put back from these hands first (2.2.2).
        let opening = match v["opening"].as_str() {
            None | Some("keep") => Opening::Keep,
            Some("mulligan") => Opening::Mulligan,
            Some(other) => return Err(format!("{at}: opening {other:?}, expected \"keep\" or \"mulligan\"")),
        };
        let mut unimplemented: Vec<String> = decks
            .iter()
            .flatten()
            .filter(|&&c| !db.cards[c as usize].implemented)
            .map(|&c| db.cards[c as usize].full_name.clone())
            .collect();
        unimplemented.sort();
        unimplemented.dedup();
        let kind = |i: usize| v["deck_kinds"][i].as_str().unwrap_or("").to_string();
        out.push(Task {
            pair,
            start,
            game,
            seed,
            decks,
            deck_kinds: [kind(0), kind(1)],
            setup: Setup::Dealt { decks_top_first, hands, starting, rng_seed, opening },
            unimplemented,
            made_by: v["made_by"].as_str().unwrap_or("").to_string(),
            initial: Some(v["initial"].clone()).filter(|i| !i.is_null()),
        });
    }
    if !missing.is_empty() {
        return Err(format!("cards in {} missing from this build's card database: {missing:?}", path.display()));
    }
    let mut ids: Vec<u64> = out.iter().map(|t| t.game).collect();
    ids.sort_unstable();
    if ids.windows(2).any(|w| w[0] == w[1]) {
        return Err(format!("{}: a game id appears twice", path.display()));
    }
    Ok(out)
}

/// The splitmix64 output function of `x + 0x9E3779B97F4A7C15` (one step of splitmix64 seeded `x`).
pub fn mix64(x: u64) -> u64 {
    let mut z = x.wrapping_add(0x9E37_79B9_7F4A_7C15);
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    z ^ (z >> 31)
}

/// Every unordered pair of `n` decks, mirrors included: (0,0), (0,1), ..., (0,n-1), (1,1), ...
pub fn pairings(n: usize) -> Vec<(usize, usize)> {
    (0..n).flat_map(|i| (i..n).map(move |j| (i, j))).collect()
}

/// A fixed deck: a name and its 60 cards (full names).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FixedDeck {
    pub name: String,
    pub cards: Vec<String>,
}

/// Reads `{"format": "lorcana-fixed-decks/1", "decks": [{"name", "cards": [full names]}, ...]}`.
pub fn read_decks(path: &Path) -> Result<Vec<FixedDeck>, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let v: Value = serde_json::from_str(&text).map_err(|e| format!("{}: {e}", path.display()))?;
    if v["format"].as_str() != Some(DECKS_FORMAT) {
        return Err(format!("{}: format {:?}, expected {DECKS_FORMAT:?}", path.display(), v["format"]));
    }
    let decks = v["decks"].as_array().ok_or_else(|| format!("{}: no decks", path.display()))?;
    decks
        .iter()
        .map(|d| {
            let name = d["name"].as_str().ok_or("a deck without a name")?.to_string();
            let cards = d["cards"]
                .as_array()
                .ok_or_else(|| format!("deck {name}: no cards"))?
                .iter()
                .map(|c| c.as_str().map(String::from).ok_or_else(|| format!("deck {name}: a card is not a name")))
                .collect::<Result<Vec<_>, _>>()?;
            Ok(FixedDeck { name, cards })
        })
        .collect()
}

/// The task lines of `deals` deals on fixed decks (see the module notes), two games per deal.
/// Refuses unknown or unimplemented cards and decks without room for a hand.
pub fn fixed_deals(db: &CardDb, decks: &[FixedDeck], seed_base: u64, pair_base: u64, deals: u64, made_by: &str) -> Result<Vec<Value>, String> {
    if decks.is_empty() {
        return Err("no decks".into());
    }
    let mut problems = Vec::new();
    for d in decks {
        if d.cards.len() <= HAND {
            problems.push(format!("deck {} has {} cards", d.name, d.cards.len()));
        }
        for c in &d.cards {
            match db.get(c) {
                None => problems.push(format!("deck {}: {c:?} is not in this build's card database", d.name)),
                Some(i) if !db.cards[i as usize].implemented => problems.push(format!("deck {}: {c:?} is not implemented", d.name)),
                Some(_) => {}
            }
        }
    }
    if !problems.is_empty() {
        problems.dedup();
        return Err(problems.join("; "));
    }
    let pairs = pairings(decks.len());
    let mut out = Vec::with_capacity(2 * deals as usize);
    for k in 0..deals {
        let (i, j) = pairs[(k % pairs.len() as u64) as usize];
        let seed = seed_base.checked_add(k).ok_or("seed overflow")?;
        let pair = pair_base.checked_add(k).ok_or("pair id overflow")?;
        let mut rng = Rng::new(mix64(seed.wrapping_mul(2)));
        let mut deal = |d: &FixedDeck| {
            let mut c = d.cards.clone();
            rng.shuffle(&mut c);
            (c[HAND..].to_vec(), c[..HAND].to_vec())
        };
        let ((d0, h0), (d1, h1)) = (deal(&decks[i]), deal(&decks[j]));
        let rng_seed = mix64(seed.wrapping_mul(2).wrapping_add(1));
        for start in 0..2u64 {
            out.push(json!({
                "format": FORMAT, "pair": pair, "start": start, "game": pair * 2 + start, "seed": seed,
                "decks": [decks[i].cards, decks[j].cards],
                "deck_kinds": [format!("fixed:{}", decks[i].name), format!("fixed:{}", decks[j].name)],
                "setup": {"decks_top_first": [d0, d1], "hands": [h0, h1], "starting": start, "rng_seed": rng_seed},
                "deal": {"index": k, "pairing": [i, j], "decks": [decks[i].name, decks[j].name]},
                "made_by": made_by,
            }));
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pairings_cover_every_unordered_pair_once() {
        assert_eq!(pairings(1), vec![(0, 0)]);
        assert_eq!(pairings(3), vec![(0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2)]);
        assert_eq!(pairings(4).len(), 10);
    }

    #[test]
    fn mix64_is_splitmix64() {
        // splitmix64 seeded 0: first output 0xe220a8397b1dcdaf (Vigna's reference), as record.rs pins.
        assert_eq!(mix64(0), 0xe220a8397b1dcdaf);
        assert_ne!(mix64(1) >> 32, mix64(2) >> 32);
    }
}
