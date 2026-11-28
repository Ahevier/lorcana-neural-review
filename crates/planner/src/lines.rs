//! Unexpected lines (lab planner/COUPLED_LOOP.md section 8, step 1 "nominate"; bin line_mine): ordered pairs, and
//! triples, of one player's card uses close together in time, read from replayed game records and scored by how much
//! more often they occur in that player's wins than in its losses. A nominated line is a hypothesis for an intervention
//! test (lab planner/interactions.py), never a claim: a story or a co-occurrence is not proof (AGENTS.md).
//!
//! # Card uses
//! A use is (kind, card) by one player, read while a recorded game is replayed (`record::replay`):
//! * `play`: a card the player played, however it was played: the engine's "played" history rows
//!   (`Game::usage_rows_from`), attributed to the row's player. `how` says which way when the move named it (`cast`,
//!   `shift`, `duo`, `sing`, `sing_all`, `together`), `rule` for a play permission, `effect` for a play during an
//!   effect (a choice, a trigger);
//! * `activate`, `quest`, `challenge`: the move's card (the permanent whose ability is used, the quester, the
//!   attacker), attributed to the mover;
//! * `sing`: a singer ("sung" rows naming a slot); `move`: a character moved to a location ("moved" rows); `boost`: a
//!   card using Boost ("boost_used" rows).
//!
//! Inking, ending the turn, choices and mulligans are not uses. Rows noted in the move that passes the turn are gone
//! with that turn (the engine's history rule), so a play made by an end-of-turn effect is not seen.
//!
//! # Lines
//! A pair A -> B: a use A of a player, then a later use B of the same player at most `window` referee turns later (the
//! engine's turn clock counts both players' turns: 0 = the same turn, 2 = the player's next turn). A triple A -> B -> C:
//! three uses in order, C at most `window` turns after A, whose two adjacent pairs are both frequent (each at least the
//! minimum support). By default the cards of a line are distinct: a card's own sequence (played, then quested) is not a
//! line. A line counts once per seat-game (presence, not repetitions).
//!
//! # Scores
//! The unit is a seat-game (one game, one seat) won or lost; draws, errors and unfinished games are left out, and so are
//! forced games (the combo forcer chose some of their moves) unless asked. For a line, the population is the
//! seat-games in which every use of the line occurred at least once (in any order, at any distance); n_w of its W wins
//! and n_l of its L losses hold the line. lift = (n_w / W) / (n_l / L), with 0.5 added to n_w and n_l and 1 to W and L;
//! its 95% interval is Katz's log interval. Conditioning on the uses keeps a strong single card, or a player who simply
//! acts more in the games it wins, from passing as a line: the lift asks whether making the uses close together goes
//! with winning, given they were made. The deck lift (population: seat-games whose deck holds every card of the line)
//! and each use's own lift in that population are reported beside it. Seat-games of one deal share their decks and are
//! not independent: the candidates written also carry a deal-bootstrap interval (resampling deals).
//!
//! # Known packages
//! A line whose distinct cards all belong to one known package (the ontology's combo links and the rules-data state
//! links, from a `lorcana-line-known/1` file the lab writes) is not unexpected: it is counted and left out.
use std::collections::{BTreeMap, HashMap, HashSet};
use std::sync::Arc;

use lorcana_engine::{CardDb, Game, How, Move, Outcome, Rng};
use serde_json::{json, Value};

use crate::record::{self, ParsedGame};

pub const CANDIDATES_FORMAT: &str = "lorcana-line-candidates/1";
pub const SUMMARY_FORMAT: &str = "lorcana-line-mine-summary/1";
pub const KNOWN_FORMAT: &str = "lorcana-line-known/1";
pub const CHECK_FORMAT: &str = "lorcana-line-check/1";

const EMPTY: u8 = 255;
// The engine's history kinds (crates/engine/src/lab.rs EV_*; combo::event_code names them).
const EV_PLAYED: u8 = 0;
const EV_MOVED: u8 = 2;
const EV_SUNG: u8 = 11;
const EV_BOOST: u8 = 23;

/// A history kind's name (combo::event_code's names; "ev<N>" for a kind without one).
pub fn event_name(ev: u8) -> String {
    let s = match ev {
        0 => "played",
        1 => "quested",
        2 => "moved",
        3 => "under_put",
        4 => "exerted",
        5 => "readied",
        6 => "banished",
        7 => "leaves",
        8 => "draw",
        9 => "discarded",
        10 => "healed",
        11 => "sung",
        12 => "turn_start",
        13 => "turn_end",
        14 => "challenges",
        15 => "challenged",
        16 => "banish_in_challenge",
        17 => "banished_in_challenge",
        18 => "discard_entered",
        19 => "discard_left",
        20 => "gain_drop",
        21 => "inkwell_entered",
        22 => "damage_dealt",
        23 => "boost_used",
        24 => "chosen",
        25 => "support",
        27 => "damage",
        28 => "discard_batch",
        _ => return format!("ev{ev}"),
    };
    s.to_string()
}

#[repr(u8)]
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum UseKind {
    Play = 0,
    Activate = 1,
    Quest = 2,
    Challenge = 3,
    Sing = 4,
    Move = 5,
    Boost = 6,
}

pub const USE_KINDS: [UseKind; 7] =
    [UseKind::Play, UseKind::Activate, UseKind::Quest, UseKind::Challenge, UseKind::Sing, UseKind::Move, UseKind::Boost];

impl UseKind {
    pub fn name(self) -> &'static str {
        ["play", "activate", "quest", "challenge", "sing", "move", "boost"][self as usize]
    }

    pub fn parse(s: &str) -> Option<UseKind> {
        USE_KINDS.iter().copied().find(|k| k.name() == s)
    }

    fn of(code: u32) -> UseKind {
        USE_KINDS[code as usize]
    }
}

/// How a played card was played (`Use::how`); 0 for a use that is not a play.
pub const HOW_NAMES: [&str; 9] = ["-", "cast", "shift", "duo", "sing", "sing_all", "together", "rule", "effect"];
const HOW_RULE: u8 = 7;
const HOW_EFFECT: u8 = 8;

fn how_code(h: How) -> u8 {
    match h {
        How::Cast { .. } => 1,
        How::Shift { .. } => 2,
        How::Duo { .. } => 3,
        How::Sing { .. } => 4,
        How::SingAll => 5,
        How::Together => 6,
    }
}

/// One card use of one player.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Use {
    /// The index of the move it was made in (its rows were noted by that move).
    pub ply: u32,
    /// The engine's referee turn clock (`Game::usage_clock`): both players' turns count.
    pub clock: u16,
    pub kind: UseKind,
    pub card: u16,
    /// `HOW_NAMES` index.
    pub how: u8,
    /// The player's ready ink before the move.
    pub ink: u8,
    /// The player's own permanents before the move: `SeatGame::boards[board.0..board.1]`.
    pub board: (u32, u32),
}

/// One history row of a game: the move that noted it, its kind, its player and its card.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Row {
    pub ply: u32,
    pub ev: u8,
    pub player: u8,
    pub card: u16,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Result3 {
    Win,
    Loss,
    Other,
}

/// One seat of one game: its uses in order, with what the mining needs.
#[derive(Clone, Debug)]
pub struct SeatGame {
    /// The record's game id.
    pub game: u64,
    /// The deal (the record's pair id): the games of one deal share their decks.
    pub cluster: u64,
    pub seat: u8,
    /// The index of the record file it came from.
    pub file: u32,
    pub result: Result3,
    /// A forced game: the combo forcer chose some moves (planner::combo).
    pub forced: bool,
    /// The seat's deck kind in the record (e.g. "random", "package-combo", "core:L003-01").
    pub kind: String,
    /// The seat's deck, every copy (card ids of this build).
    pub cards: Vec<u16>,
    pub uses: Vec<Use>,
    pub boards: Vec<u16>,
    /// The game's history rows (shared by both seats).
    pub rows: Arc<Vec<Row>>,
}

impl SeatGame {
    /// The distinct cards of the seat's deck, sorted.
    pub fn deck(&self) -> Vec<u16> {
        let mut d = self.cards.clone();
        d.sort_unstable();
        d.dedup();
        d
    }

    fn board(&self, u: &Use) -> &[u16] {
        &self.boards[u.board.0 as usize..u.board.1 as usize]
    }
}

/// What a replay gives: both seats' uses and boards, the game's rows, and whether the replay ended as the record did.
#[derive(Clone, Debug, Default)]
pub struct Extracted {
    pub uses: [Vec<Use>; 2],
    pub boards: [Vec<u16>; 2],
    pub rows: Vec<Row>,
    /// The replayed winner (None: no winner).
    pub winner: Option<u8>,
}

fn slot_card(board: &[(u8, u8, u16, u16)], slot: u8) -> Option<u16> {
    board.iter().find(|x| x.0 == slot).map(|x| x.2)
}

/// Replays `game` and reads every card use of both players (module notes).
pub fn extract(db: Arc<CardDb>, game: &ParsedGame) -> Result<Extracted, String> {
    let mut x = Extracted::default();
    let mut bb = Vec::new();
    let mut rows = Vec::new();
    let last = record::replay(db, game, |ply, before, mv, after| {
        let who = before.to_move();
        bb.clear();
        before.usage_board(&mut bb);
        let mut found: Vec<(u8, UseKind, u16, u8, u16)> = Vec::new();
        let clock0 = before.usage_clock();
        match mv {
            Move::Activate { slot, .. } => found.extend(slot_card(&bb, slot).map(|c| (who, UseKind::Activate, c, 0, clock0))),
            Move::Quest(s) => found.extend(slot_card(&bb, s).map(|c| (who, UseKind::Quest, c, 0, clock0))),
            Move::Challenge { attacker, .. } => found.extend(slot_card(&bb, attacker).map(|c| (who, UseKind::Challenge, c, 0, clock0))),
            _ => {}
        }
        let from = if after.usage_clock() == clock0 { before.usage_history_len() } else { 0 };
        rows.clear();
        after.usage_rows_from(from, &mut rows);
        let from_hand = match mv {
            Move::Play { hand, how } => Some((before.hand_card(who, hand), how)),
            _ => None,
        };
        let mut hand_seen = false;
        for &(_, ev, player, slot, card) in &rows {
            x.rows.push(Row { ply: ply as u32, ev, player, card });
            let (kind, how) = match ev {
                EV_PLAYED => {
                    let how = match from_hand {
                        Some((c, h)) if c == card && player == who && !hand_seen => {
                            hand_seen = true;
                            how_code(h)
                        }
                        _ if player == who && matches!(mv, Move::PlayRule { .. }) => HOW_RULE,
                        _ => HOW_EFFECT,
                    };
                    (UseKind::Play, how)
                }
                EV_SUNG if slot != EMPTY => (UseKind::Sing, 0),
                EV_MOVED => (UseKind::Move, 0),
                EV_BOOST => (UseKind::Boost, 0),
                _ => continue,
            };
            found.push((player, kind, card, how, after.usage_clock()));
        }
        for (p, kind, card, how, clock) in found {
            if p > 1 {
                continue;
            }
            let p = p as usize;
            let start = x.boards[p].len() as u32;
            x.boards[p].extend(bb.iter().filter(|b| b.1 as usize == p).map(|b| b.2));
            x.uses[p].push(Use { ply: ply as u32, clock, kind, card, how, ink: before.ink_ready(p as u8),
                                 board: (start, x.boards[p].len() as u32) });
        }
    })?;
    x.winner = match last.outcome() {
        Outcome::Win(w) => Some(w),
        _ => None,
    };
    Ok(x)
}

// ------------------------------------------------------------------ known packages
/// The known packages: a line whose distinct cards all belong to one of them is not unexpected.
#[derive(Clone, Debug, Default)]
pub struct Known {
    pub ids: Vec<String>,
    pub members: Vec<Vec<u16>>,
    by_pair: HashMap<(u16, u16), Vec<usize>>,
    /// Member names this build does not know (counted, left out).
    pub unknown_names: Vec<String>,
}

impl Known {
    pub fn from_sets(sets: Vec<(String, Vec<u16>)>) -> Known {
        let mut k = Known::default();
        for (id, mut m) in sets {
            m.sort_unstable();
            m.dedup();
            let i = k.ids.len();
            for a in 0..m.len() {
                for b in a + 1..m.len() {
                    k.by_pair.entry((m[a], m[b])).or_default().push(i);
                }
            }
            k.ids.push(id);
            k.members.push(m);
        }
        k
    }

    /// Reads a `lorcana-line-known/1` file: {"format", "packages": [{"id", "members": [full names]}]}.
    pub fn load(path: &std::path::Path, db: &CardDb) -> Result<Known, String> {
        let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
        let v: Value = serde_json::from_str(&text).map_err(|e| format!("{}: {e}", path.display()))?;
        if v["format"].as_str() != Some(KNOWN_FORMAT) {
            return Err(format!("{}: format {:?}, expected {KNOWN_FORMAT:?}", path.display(), v["format"]));
        }
        let (mut sets, mut unknown) = (Vec::new(), Vec::new());
        for p in v["packages"].as_array().ok_or("packages is not a list")? {
            let id = p["id"].as_str().ok_or("a package without an id")?.to_string();
            let mut m = Vec::new();
            for name in p["members"].as_array().ok_or("a package without members")? {
                let name = name.as_str().ok_or("a member name is not a string")?;
                match db.get(name) {
                    Some(c) => m.push(c),
                    None => unknown.push(name.to_string()),
                }
            }
            sets.push((id, m));
        }
        let mut k = Known::from_sets(sets);
        unknown.sort();
        unknown.dedup();
        k.unknown_names = unknown;
        Ok(k)
    }

    /// The first package (in file order) holding every card of `cards` (at least two distinct cards), if any.
    pub fn holding(&self, cards: &[u16]) -> Option<&str> {
        let mut c = cards.to_vec();
        c.sort_unstable();
        c.dedup();
        if c.len() < 2 {
            return None;
        }
        self.by_pair.get(&(c[0], c[1]))?.iter().find(|&&i| c.iter().all(|x| self.members[i].binary_search(x).is_ok()))
            .map(|&i| self.ids[i].as_str())
    }
}

// ------------------------------------------------------------------ statistics
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Lift {
    pub lift: f64,
    pub lo: f64,
    pub hi: f64,
}

/// (n_w / W) / (n_l / L) with 0.5 added to n_w and n_l and 1 to W and L, and its 95% Katz log interval.
pub fn katz(nw: u32, w: u32, nl: u32, l: u32) -> Lift {
    let (a, b, c, d) = (f64::from(nw) + 0.5, f64::from(w) + 1.0, f64::from(nl) + 0.5, f64::from(l) + 1.0);
    let lift = (a / b) / (c / d);
    let se = (1.0 / a - 1.0 / b + 1.0 / c - 1.0 / d).max(0.0).sqrt();
    Lift { lift, lo: lift * (-1.96 * se).exp(), hi: lift * (1.96 * se).exp() }
}

fn r4(x: f64) -> f64 {
    (x * 10_000.0).round() / 10_000.0
}

fn lift_json(l: &Lift) -> Value {
    json!({"lift": r4(l.lift), "interval": [r4(l.lo), r4(l.hi)]})
}

fn intersect(a: &[u32], b: &[u32]) -> Vec<u32> {
    let (mut i, mut j, mut out) = (0, 0, Vec::new());
    while i < a.len() && j < b.len() {
        match a[i].cmp(&b[j]) {
            std::cmp::Ordering::Less => i += 1,
            std::cmp::Ordering::Greater => j += 1,
            std::cmp::Ordering::Equal => {
                out.push(a[i]);
                i += 1;
                j += 1;
            }
        }
    }
    out
}

// ------------------------------------------------------------------ mining
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Rank {
    /// The lift given every use occurred (module notes): the default.
    Cond,
    /// The deck lift.
    Deck,
}

#[derive(Clone, Debug)]
pub struct Settings {
    /// Referee turns from a line's first use to its last (0 = one turn; 2 = the player's next turn).
    pub window: u16,
    /// Minimum seat-games won while holding the line.
    pub min_wins: u32,
    /// Minimum seat-games (won or lost) holding the line.
    pub min_games: u32,
    pub triples: bool,
    /// Lines may repeat a card.
    pub self_pairs: bool,
    /// The use kinds a line may hold.
    pub kinds: Vec<UseKind>,
    /// Count forced games too.
    pub keep_forced: bool,
    /// Candidates written per line length.
    pub top: usize,
    pub rank: Rank,
    /// Deal-bootstrap resamples for the candidates written (0: none).
    pub resamples: usize,
    pub seed: u64,
    /// Nominating game ids kept per candidate.
    pub max_game_ids: usize,
}

impl Default for Settings {
    fn default() -> Self {
        Settings { window: 2, min_wins: 5, min_games: 8, triples: true, self_pairs: false, kinds: USE_KINDS.to_vec(),
                   keep_forced: false, top: 50, rank: Rank::Cond, resamples: 1000, seed: 20_261_124, max_game_ids: 20 }
    }
}

impl Settings {
    pub fn to_json(&self) -> Value {
        json!({"window": self.window, "min_wins": self.min_wins, "min_games": self.min_games, "triples": self.triples,
               "self_pairs": self.self_pairs, "kinds": self.kinds.iter().map(|k| k.name()).collect::<Vec<_>>(),
               "keep_forced": self.keep_forced, "top": self.top,
               "rank": match self.rank { Rank::Cond => "cond", Rank::Deck => "deck" }, "resamples": self.resamples,
               "seed": self.seed, "max_game_ids": self.max_game_ids})
    }
}

/// A use's key: kind << 16 | card.
pub fn ukey(kind: UseKind, card: u16) -> u32 {
    (kind as u32) << 16 | u32::from(card)
}

pub fn ukey_kind(k: u32) -> UseKind {
    UseKind::of(k >> 16)
}

pub fn ukey_card(k: u32) -> u16 {
    (k & 0xffff) as u16
}

fn key_of(u: &Use) -> u32 {
    ukey(u.kind, u.card)
}

/// The first occurrence of `line` (use keys in order) in `uses`: indices of its uses, the last at most `window` turns
/// after the first, each later than the one before. None if it does not occur.
pub fn occurs(uses: &[Use], line: &[u32], window: u16) -> Option<Vec<usize>> {
    fn rec(uses: &[Use], line: &[u32], window: u16, from: usize, start_clock: Option<u16>, out: &mut Vec<usize>) -> bool {
        if out.len() == line.len() {
            return true;
        }
        for i in from..uses.len() {
            if let Some(c0) = start_clock {
                if uses[i].clock.saturating_sub(c0) > window {
                    return false;
                }
            }
            if key_of(&uses[i]) != line[out.len()] {
                continue;
            }
            out.push(i);
            if rec(uses, line, window, i + 1, start_clock.or(Some(uses[i].clock)), out) {
                return true;
            }
            out.pop();
        }
        false
    }
    let mut out = Vec::with_capacity(line.len());
    rec(uses, line, window, 0, None, &mut out).then_some(out)
}

/// A line written: its uses, counts and scores, and where it occurred.
#[derive(Clone, Debug)]
pub struct Candidate {
    pub line: Vec<u32>,
    pub wins: u32,
    pub losses: u32,
    /// The population (every use occurred): its wins and losses.
    pub pop: (u32, u32),
    pub lift: Lift,
    pub deck_pop: (u32, u32),
    pub deck_with: (u32, u32),
    pub deck_lift: Lift,
    /// Each use's own lift in the deck population: (use key, (wins with it, losses with it), lift).
    pub singles: Vec<(u32, (u32, u32), Lift)>,
    pub boot: Option<(f64, f64)>,
    /// Seat-games holding the line (indices into the mined seat-games), with the first occurrence's use indices.
    pub occurrences: Vec<(u32, Vec<usize>)>,
    pub rank: usize,
}

impl Candidate {
    pub fn cards(&self) -> Vec<u16> {
        let mut c: Vec<u16> = self.line.iter().map(|&k| ukey_card(k)).collect();
        c.sort_unstable();
        c.dedup();
        c
    }

    fn rank_lift(&self, r: Rank) -> &Lift {
        match r {
            Rank::Cond => &self.lift,
            Rank::Deck => &self.deck_lift,
        }
    }
}

/// What the mining counted, beside the candidates.
#[derive(Clone, Debug, Default)]
pub struct MineStats {
    pub seat_games: usize,
    pub wins: u32,
    pub losses: u32,
    pub others: u32,
    pub forced_left_out: u32,
    pub uses: u64,
    pub pair_keys: usize,
    pub pairs_supported: usize,
    pub pairs_known: usize,
    pub triple_keys: usize,
    pub triples_supported: usize,
    pub triples_known: usize,
    /// Supported lines left out as known, by package id (the first holding package), the most frequent first.
    pub known_hits: Vec<(String, u32)>,
}

impl MineStats {
    pub fn to_json(&self) -> Value {
        json!({"seat_games": self.seat_games, "wins": self.wins, "losses": self.losses,
               "others_left_out": self.others, "forced_left_out": self.forced_left_out, "uses": self.uses,
               "pair_keys": self.pair_keys, "pairs_supported": self.pairs_supported, "pairs_known": self.pairs_known,
               "triple_keys": self.triple_keys, "triples_supported": self.triples_supported,
               "triples_known": self.triples_known,
               "known_hits_top": self.known_hits.iter().take(20).map(|(i, n)| json!([i, n])).collect::<Vec<_>>()})
    }
}

/// Mines `seats` (module notes): the top `s.top` pairs and the top `s.top` triples by the ranking lift's lower bound.
pub fn mine(seats: &[SeatGame], known: &Known, s: &Settings) -> (Vec<Candidate>, MineStats) {
    let mut st = MineStats::default();
    let allowed: HashSet<UseKind> = s.kinds.iter().copied().collect();
    // the counted seat-games and their filtered uses
    let mut idx: Vec<u32> = Vec::new();
    let mut fuses: Vec<Vec<Use>> = vec![Vec::new(); seats.len()];
    for (i, sg) in seats.iter().enumerate() {
        if sg.result == Result3::Other {
            st.others += 1;
            continue;
        }
        if sg.forced && !s.keep_forced {
            st.forced_left_out += 1;
            continue;
        }
        fuses[i] = sg.uses.iter().copied().filter(|u| allowed.contains(&u.kind)).collect();
        st.uses += fuses[i].len() as u64;
        idx.push(i as u32);
        if sg.result == Result3::Win {
            st.wins += 1;
        } else {
            st.losses += 1;
        }
    }
    st.seat_games = idx.len();
    let won = |i: u32| seats[i as usize].result == Result3::Win;
    // inverted lists: use key -> seat-games where it occurred; card -> seat-games whose deck holds it
    let mut by_use: HashMap<u32, Vec<u32>> = HashMap::new();
    let mut by_card: HashMap<u16, Vec<u32>> = HashMap::new();
    let mut pairs: HashMap<(u32, u32), (u32, u32)> = HashMap::new();
    let mut seen_pairs: HashSet<(u32, u32)> = HashSet::new();
    for &i in &idx {
        let u = &fuses[i as usize];
        let mut keys: Vec<u32> = u.iter().map(key_of).collect();
        keys.sort_unstable();
        keys.dedup();
        for k in keys {
            by_use.entry(k).or_default().push(i);
        }
        for c in seats[i as usize].deck() {
            by_card.entry(c).or_default().push(i);
        }
        seen_pairs.clear();
        for a in 0..u.len() {
            for b in a + 1..u.len() {
                if u[b].clock.saturating_sub(u[a].clock) > s.window {
                    break;
                }
                if !s.self_pairs && u[a].card == u[b].card {
                    continue;
                }
                seen_pairs.insert((key_of(&u[a]), key_of(&u[b])));
            }
        }
        let w = won(i);
        for &p in &seen_pairs {
            let t = pairs.entry(p).or_default();
            if w {
                t.0 += 1;
            } else {
                t.1 += 1;
            }
        }
    }
    st.pair_keys = pairs.len();
    let supported = |t: &(u32, u32)| t.0 >= s.min_wins && t.0 + t.1 >= s.min_games;
    let frequent: HashSet<(u32, u32)> = pairs.iter().filter(|(_, t)| supported(t)).map(|(k, _)| *k).collect();
    st.pairs_supported = frequent.len();
    let mut known_hits: HashMap<String, u32> = HashMap::new();
    let mut lines: Vec<(Vec<u32>, (u32, u32))> = Vec::new();
    for (k, t) in &pairs {
        if !supported(t) {
            continue;
        }
        let line = vec![k.0, k.1];
        if let Some(p) = known.holding(&[ukey_card(k.0), ukey_card(k.1)]) {
            st.pairs_known += 1;
            *known_hits.entry(p.to_string()).or_default() += 1;
            continue;
        }
        lines.push((line, *t));
    }
    // triples whose adjacent pairs are both frequent
    if s.triples && !frequent.is_empty() {
        let mut triples: HashMap<(u32, u32, u32), (u32, u32)> = HashMap::new();
        let mut seen: HashSet<(u32, u32, u32)> = HashSet::new();
        for &i in &idx {
            let u = &fuses[i as usize];
            seen.clear();
            for a in 0..u.len() {
                for b in a + 1..u.len() {
                    if u[b].clock.saturating_sub(u[a].clock) > s.window {
                        break;
                    }
                    let (ka, kb) = (key_of(&u[a]), key_of(&u[b]));
                    if !frequent.contains(&(ka, kb)) {
                        continue;
                    }
                    for c in b + 1..u.len() {
                        if u[c].clock.saturating_sub(u[a].clock) > s.window {
                            break;
                        }
                        let kc = key_of(&u[c]);
                        if !s.self_pairs && (u[c].card == u[a].card || u[c].card == u[b].card) {
                            continue;
                        }
                        if frequent.contains(&(kb, kc)) {
                            seen.insert((ka, kb, kc));
                        }
                    }
                }
            }
            let w = won(i);
            for &t in &seen {
                let e = triples.entry(t).or_default();
                if w {
                    e.0 += 1;
                } else {
                    e.1 += 1;
                }
            }
        }
        st.triple_keys = triples.len();
        for (k, t) in &triples {
            if !supported(t) {
                continue;
            }
            st.triples_supported += 1;
            if let Some(p) = known.holding(&[ukey_card(k.0), ukey_card(k.1), ukey_card(k.2)]) {
                st.triples_known += 1;
                *known_hits.entry(p.to_string()).or_default() += 1;
                continue;
            }
            lines.push((vec![k.0, k.1, k.2], *t));
        }
    }
    let mut hits: Vec<(String, u32)> = known_hits.into_iter().collect();
    hits.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(&b.0)));
    st.known_hits = hits;
    // scores
    let count = |list: &[u32]| -> (u32, u32) {
        let w = list.iter().filter(|&&i| won(i)).count() as u32;
        (w, list.len() as u32 - w)
    };
    let mut cands: Vec<Candidate> = lines
        .into_iter()
        .map(|(line, (nw, nl))| {
            let mut pop = by_use.get(&line[0]).cloned().unwrap_or_default();
            for k in &line[1..] {
                pop = intersect(&pop, by_use.get(k).map(Vec::as_slice).unwrap_or(&[]));
            }
            let pop_c = count(&pop);
            let mut cards: Vec<u16> = line.iter().map(|&k| ukey_card(k)).collect();
            cards.sort_unstable();
            cards.dedup();
            let mut deck = by_card.get(&cards[0]).cloned().unwrap_or_default();
            for c in &cards[1..] {
                deck = intersect(&deck, by_card.get(c).map(Vec::as_slice).unwrap_or(&[]));
            }
            let deck_c = count(&deck);
            let deck_with = count(&intersect(&deck, &pop_with_line(&pop, &fuses, &line, s.window)));
            let singles = line
                .iter()
                .map(|&k| {
                    let with = count(&intersect(&deck, by_use.get(&k).map(Vec::as_slice).unwrap_or(&[])));
                    (k, with, katz(with.0, deck_c.0, with.1, deck_c.1))
                })
                .collect();
            Candidate { lift: katz(nw, pop_c.0, nl, pop_c.1), deck_lift: katz(deck_with.0, deck_c.0, deck_with.1, deck_c.1),
                        line, wins: nw, losses: nl, pop: pop_c, deck_pop: deck_c, deck_with, singles, boot: None,
                        occurrences: Vec::new(), rank: 0 }
        })
        .collect();
    cands.sort_by(|a, b| {
        let (la, lb) = (a.rank_lift(s.rank), b.rank_lift(s.rank));
        lb.lo.partial_cmp(&la.lo).unwrap_or(std::cmp::Ordering::Equal)
            .then(b.wins.cmp(&a.wins))
            .then(a.line.cmp(&b.line))
    });
    let mut out = Vec::new();
    for len in [2usize, 3] {
        let mut r = 0;
        for c in cands.iter().filter(|c| c.line.len() == len) {
            if r >= s.top {
                break;
            }
            r += 1;
            let mut c = c.clone();
            c.rank = r;
            let mut pop = by_use.get(&c.line[0]).cloned().unwrap_or_default();
            for k in &c.line[1..] {
                pop = intersect(&pop, by_use.get(k).map(Vec::as_slice).unwrap_or(&[]));
            }
            c.occurrences = pop.iter().filter_map(|&i| occurs(&fuses[i as usize], &c.line, s.window).map(|o| (i, o))).collect();
            if s.resamples > 0 {
                c.boot = deal_bootstrap(seats, &pop, &c.occurrences, s.resamples, s.seed ^ u64::from(c.line[0]) << 20 ^ u64::from(c.line[1]));
            }
            out.push(c);
        }
    }
    (out, st)
}

/// The seat-games of `pop` holding `line`.
fn pop_with_line(pop: &[u32], fuses: &[Vec<Use>], line: &[u32], window: u16) -> Vec<u32> {
    pop.iter().copied().filter(|&i| occurs(&fuses[i as usize], line, window).is_some()).collect()
}

/// The lift's 95% percentile interval over `resamples` resamples of the deals (clusters) of the population `pop`.
pub fn deal_bootstrap(seats: &[SeatGame], pop: &[u32], occ: &[(u32, Vec<usize>)], resamples: usize, seed: u64)
    -> Option<(f64, f64)> {
    let holding: HashSet<u32> = occ.iter().map(|o| o.0).collect();
    // per deal: [wins with, wins, losses with, losses]
    let mut by: BTreeMap<u64, [u32; 4]> = BTreeMap::new();
    for &i in pop {
        let sg = &seats[i as usize];
        let e = by.entry(sg.cluster).or_default();
        let h = holding.contains(&i) as u32;
        if sg.result == Result3::Win {
            e[0] += h;
            e[1] += 1;
        } else {
            e[2] += h;
            e[3] += 1;
        }
    }
    let deals: Vec<[u32; 4]> = by.into_values().collect();
    if deals.len() < 2 {
        return None;
    }
    let mut rng = Rng::new(seed | 1);
    let mut v: Vec<f64> = (0..resamples)
        .map(|_| {
            let mut t = [0u32; 4];
            for _ in 0..deals.len() {
                let d = deals[rng.gen_index(deals.len())];
                for k in 0..4 {
                    t[k] += d[k];
                }
            }
            katz(t[0], t[1], t[2], t[3]).lift
        })
        .collect();
    v.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    let q = |p: f64| v[((p * (v.len() - 1) as f64).round() as usize).min(v.len() - 1)];
    Some((q(0.025), q(0.975)))
}

// ------------------------------------------------------------------ output
/// A candidate as a `lorcana-line-candidates/1` line: its uses, cards, counts, lifts, nominating games, example decks and
/// the preconditions observed at its first occurrence in each nominating game (a win).
pub fn candidate_json(c: &Candidate, seats: &[SeatGame], db: &CardDb, files: &[String], s: &Settings) -> Value {
    let name = |card: u16| db.cards.get(card as usize).map(|d| d.full_name.clone()).unwrap_or_default();
    let letters = ["A", "B", "C"];
    let steps: Vec<Value> = c.line.iter().enumerate()
        .map(|(i, &k)| json!({"step": letters[i], "use": ukey_kind(k).name(), "card_id": ukey_card(k), "card": name(ukey_card(k))}))
        .collect();
    let desc = c.line.iter().map(|&k| format!("{} {}", ukey_kind(k).name(), name(ukey_card(k)))).collect::<Vec<_>>().join(" -> ");
    let id = {
        let text = c.line.iter().map(|&k| format!("{}:{}", ukey_kind(k).name(), name(ukey_card(k)))).collect::<Vec<_>>().join(">");
        format!("line-{}", &crate::net::sha256_hex(text.as_bytes())[..12])
    };
    // nominating games (wins) and the other occurrences
    let wins_occ: Vec<&(u32, Vec<usize>)> = c.occurrences.iter().filter(|o| seats[o.0 as usize].result == Result3::Win).collect();
    let loss_occ: Vec<&(u32, Vec<usize>)> = c.occurrences.iter().filter(|o| seats[o.0 as usize].result == Result3::Loss).collect();
    let game_ref = |i: u32, occ: &[usize]| {
        let sg = &seats[i as usize];
        let u: Vec<&Use> = sg.uses.iter().filter(|u| s.kinds.contains(&u.kind)).collect();
        json!({"game": sg.game, "seat": sg.seat, "deal": sg.cluster, "file": files.get(sg.file as usize), "deck_kind": sg.kind,
               "plies": occ.iter().map(|&k| u[k].ply).collect::<Vec<_>>()})
    };
    // preconditions over the nominating games' first occurrences
    let line_cards: Vec<u16> = c.line.iter().map(|&k| ukey_card(k)).collect();
    let (mut gaps, mut how, mut kinds) = (BTreeMap::new(), BTreeMap::new(), BTreeMap::new());
    let (mut earlier_on_board, mut later_on_board) = (0u32, 0u32);
    let mut ink = vec![0f64; c.line.len()];
    let mut clocks = Vec::new();
    let mut events: HashMap<(String, String, String), u32> = HashMap::new();
    for (i, occ) in &wins_occ {
        let sg = &seats[*i as usize];
        let u: Vec<&Use> = sg.uses.iter().filter(|u| s.kinds.contains(&u.kind)).collect();
        let first = u[occ[0]];
        let last = u[*occ.last().unwrap()];
        *gaps.entry(last.clock.saturating_sub(first.clock).to_string()).or_insert(0u32) += 1;
        clocks.push(first.clock);
        for (j, &o) in occ.iter().enumerate() {
            ink[j] += f64::from(u[o].ink);
            if u[o].kind == UseKind::Play {
                *how.entry(format!("{} ({})", letters[j], HOW_NAMES[u[o].how as usize])).or_insert(0u32) += 1;
            }
        }
        // the first use's card in play when the last was made, and the last's card in play when the first was made
        if sg.board(last).contains(&first.card) {
            earlier_on_board += 1;
        }
        if sg.board(first).contains(&last.card) {
            later_on_board += 1;
        }
        *kinds.entry(sg.kind.clone()).or_insert(0u32) += 1;
        let mut here = HashSet::new();
        for r in sg.rows.iter().filter(|r| r.ply >= first.ply && r.ply <= last.ply) {
            if let Some(j) = line_cards.iter().position(|&x| x == r.card) {
                let side = if r.player == sg.seat { "own" } else { "opponent" };
                here.insert((event_name(r.ev), letters[j].to_string(), side.to_string()));
            }
        }
        for e in here {
            *events.entry(e).or_default() += 1;
        }
    }
    let n = wins_occ.len().max(1) as f64;
    let mut ev: Vec<((String, String, String), u32)> = events.into_iter().collect();
    ev.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(&b.0)));
    clocks.sort_unstable();
    // example decks: distinct decks of nominating games, the most common deck kind first
    let mut decks: Vec<Value> = Vec::new();
    let mut seen_decks: HashSet<Vec<u16>> = HashSet::new();
    let mut order: Vec<&&(u32, Vec<usize>)> = wins_occ.iter().collect();
    order.sort_by_key(|o| std::cmp::Reverse(kinds.get(&seats[o.0 as usize].kind).copied().unwrap_or(0)));
    for o in order {
        if decks.len() >= 3 {
            break;
        }
        let sg = &seats[o.0 as usize];
        let mut d = sg.cards.clone();
        d.sort_unstable();
        if !seen_decks.insert(d.clone()) {
            continue;
        }
        let mut counts: BTreeMap<u16, u32> = BTreeMap::new();
        for x in d {
            *counts.entry(x).or_default() += 1;
        }
        decks.push(json!({"game": sg.game, "seat": sg.seat, "deck_kind": sg.kind,
                          "cards": counts.iter().map(|(&k, &v)| json!({"id": k, "name": name(k), "count": v})).collect::<Vec<_>>()}));
    }
    let singles: Vec<Value> = c.singles.iter()
        .map(|(k, (w, l), lift)| json!({"use": ukey_kind(*k).name(), "card": name(ukey_card(*k)), "wins_with": w,
                                        "losses_with": l, "lift": r4(lift.lift), "interval": [r4(lift.lo), r4(lift.hi)]}))
        .collect();
    let wr = |w: u32, l: u32| if w + l > 0 { Some(r4(f64::from(w) / f64::from(w + l))) } else { None };
    json!({
        "format": CANDIDATES_FORMAT,
        "id": id,
        "kind": if c.line.len() == 2 { "pair" } else { "triple" },
        "rank": c.rank,
        "description": desc,
        "steps": steps,
        "cards": c.cards().iter().map(|&x| json!({"id": x, "name": name(x)})).collect::<Vec<_>>(),
        "known": false,
        "counts": {"wins": c.wins, "losses": c.losses, "population_wins": c.pop.0, "population_losses": c.pop.1,
                   "population": "seat-games in which every use of the line occurred at least once",
                   "deck_population_wins": c.deck_pop.0, "deck_population_losses": c.deck_pop.1,
                   "deck_wins_with": c.deck_with.0, "deck_losses_with": c.deck_with.1},
        "lift": r4(c.lift.lift),
        "interval": [r4(c.lift.lo), r4(c.lift.hi)],
        "interval_method": "Katz 95% log interval, 0.5 added to the line counts and 1 to the population counts; seat-games treated as independent",
        "interval_deal_bootstrap": c.boot.map(|(a, b)| json!([r4(a), r4(b)])),
        "win_rate_with": wr(c.wins, c.losses),
        "win_rate_without": wr(c.pop.0 - c.wins, c.pop.1 - c.losses),
        "deck_lift": lift_json(&c.deck_lift),
        "singles": singles,
        "game_ids": wins_occ.iter().take(s.max_game_ids).map(|o| game_ref(o.0, &o.1)).collect::<Vec<_>>(),
        "loss_game_ids": loss_occ.iter().take(5).map(|o| game_ref(o.0, &o.1)).collect::<Vec<_>>(),
        "occurrences": {"wins": wins_occ.len(), "losses": loss_occ.len()},
        "preconditions": {
            "over": "the first occurrence in each nominating game (a seat-game won while holding the line)",
            "games": wins_occ.len(),
            "turns_from_first_to_last_use": gaps,
            "first_card_in_play_at_last_use": earlier_on_board,
            "last_card_in_play_at_first_use": later_on_board,
            "how_played": how,
            "ready_ink_mean": ink.iter().map(|x| r4(x / n)).collect::<Vec<_>>(),
            "turn_clock_of_first_use": if clocks.is_empty() { Value::Null } else {
                json!({"min": clocks[0], "median": clocks[clocks.len() / 2], "max": clocks[clocks.len() - 1]}) },
            "deck_kinds": kinds,
            "events_between": ev.iter().take(12).map(|((e, card, side), k)| json!({"event": e, "card": card, "side": side, "games": k})).collect::<Vec<_>>(),
            "events_note": "history rows noted from the first use's move to the last use's move whose card is one of the line's (A, B, C as in steps); side: the row's player is the line's player (own) or not"
        },
        "example_decks": decks,
        "window": s.window,
        "self_pairs": s.self_pairs,
        "kinds": s.kinds.iter().map(|k| k.name()).collect::<Vec<_>>(),
    })
}

// ------------------------------------------------------------------ refusing a card's use (the cleaner intervention)
/// A refused card use (bin eval_games, a task's `forbid`): `seat` may not use any card of `cards` as a move names it:
/// play it from hand or through a play permission from hand or discard, sing with it, or activate, quest, challenge,
/// move or boost with it. A play the engine makes during an effect (a choice, a trigger) and a play from under an item
/// are not refused, and inking the card stays legal. When every legal move would be refused, none is.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Forbid {
    pub seat: u8,
    pub cards: Vec<u16>,
}

impl Forbid {
    /// Whether `m`, a legal move of the player to move at `g`, uses a refused card.
    pub fn refuses(&self, g: &Game, m: Move, board: &[(u8, u8, u16, u16)]) -> bool {
        let me = g.to_move();
        if me != self.seat {
            return false;
        }
        let hit = |c: Option<u16>| c.is_some_and(|c| self.cards.contains(&c));
        match m {
            Move::Play { hand, how } => {
                hit(Some(g.hand_card(me, hand)))
                    || matches!(how, How::Sing { a, b, c } if [a, b, c].iter().any(|&s| s != EMPTY && hit(slot_card(board, s))))
            }
            Move::PlayRule { zone, index, .. } if zone <= 1 => hit(g.zone_card(me, zone, index)),
            Move::Activate { slot, .. } | Move::Quest(slot) | Move::Boost(slot) => hit(slot_card(board, slot)),
            Move::Challenge { attacker, .. } => hit(slot_card(board, attacker)),
            Move::Relocate { character, .. } => hit(slot_card(board, character)),
            _ => false,
        }
    }

    /// `legal` without the refused moves when `g`'s player to move is the refused seat; None when nothing changes (another
    /// player moves, no move is refused, or every move would be).
    pub fn filter(&self, g: &Game, legal: &[Move]) -> Option<Vec<Move>> {
        if g.to_move() != self.seat || legal.iter().all(|m| matches!(m, Move::Mulligan(_))) {
            return None;
        }
        let mut board = Vec::new();
        g.usage_board(&mut board);
        let kept: Vec<Move> = legal.iter().copied().filter(|&m| !self.refuses(g, m, &board)).collect();
        (kept.len() != legal.len() && !kept.is_empty()).then_some(kept)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn u(ply: u32, clock: u16, kind: UseKind, card: u16) -> Use {
        Use { ply, clock, kind, card, how: 0, ink: 0, board: (0, 0) }
    }

    fn sg(i: u64, result: Result3, uses: Vec<Use>, deck: &[u16]) -> SeatGame {
        SeatGame { game: i, cluster: i / 2, seat: (i % 2) as u8, file: 0, result, forced: false, kind: "random".into(),
                   cards: deck.to_vec(), uses, boards: Vec::new(), rows: Arc::new(Vec::new()) }
    }

    #[test]
    fn event_names_match_combo_codes() {
        for (code, name) in [(0u8, "played"), (3, "under_put"), (5, "readied"), (7, "leaves"), (11, "sung"), (23, "boost_used"),
                             (27, "damage")] {
            assert_eq!(event_name(code), name);
            assert_eq!(crate::combo::event_code(name), Some(code), "{name}");
        }
        assert_eq!(event_name(26), "ev26");
    }

    #[test]
    fn use_keys_round_trip() {
        for k in USE_KINDS {
            assert_eq!(UseKind::parse(k.name()), Some(k));
            let key = ukey(k, 2345);
            assert_eq!((ukey_kind(key), ukey_card(key)), (k, 2345));
        }
        assert_eq!(UseKind::parse("ink"), None);
    }

    #[test]
    fn occurrences_respect_order_and_window() {
        let uses = vec![u(0, 1, UseKind::Play, 10), u(1, 1, UseKind::Play, 20), u(5, 3, UseKind::Quest, 30), u(9, 5, UseKind::Play, 40)];
        let a = ukey(UseKind::Play, 10);
        assert_eq!(occurs(&uses, &[a, ukey(UseKind::Play, 20)], 0), Some(vec![0, 1]));
        assert_eq!(occurs(&uses, &[a, ukey(UseKind::Quest, 30)], 2), Some(vec![0, 2]));
        assert_eq!(occurs(&uses, &[a, ukey(UseKind::Quest, 30)], 1), None, "2 turns apart, window 1");
        assert_eq!(occurs(&uses, &[ukey(UseKind::Play, 20), a], 9), None, "order matters");
        assert_eq!(occurs(&uses, &[a, ukey(UseKind::Play, 20), ukey(UseKind::Quest, 30)], 2), Some(vec![0, 1, 2]));
        assert_eq!(occurs(&uses, &[a, ukey(UseKind::Play, 20), ukey(UseKind::Play, 40)], 2), None, "the last use is 4 turns after the first");
        // a later first use can still complete the line
        let uses = vec![u(0, 1, UseKind::Play, 10), u(4, 5, UseKind::Play, 10), u(5, 5, UseKind::Play, 20)];
        assert_eq!(occurs(&uses, &[a, ukey(UseKind::Play, 20)], 0), Some(vec![1, 2]));
    }

    #[test]
    fn katz_lift_and_interval() {
        let l = katz(30, 100, 10, 100);
        assert!((l.lift - (30.5 / 101.0) / (10.5 / 101.0)).abs() < 1e-12);
        assert!(l.lo < l.lift && l.lift < l.hi && l.lo > 1.0);
        let even = katz(20, 100, 20, 100);
        assert!((even.lift - 1.0).abs() < 1e-12 && even.lo < 1.0 && even.hi > 1.0);
        let none = katz(0, 0, 0, 0);
        assert!(none.lift.is_finite() && none.lo.is_finite());
    }

    #[test]
    fn known_packages_hold_every_card() {
        let k = Known::from_sets(vec![("pk1".into(), vec![1, 2]), ("pk3".into(), vec![5, 6, 7])]);
        assert_eq!(k.holding(&[2, 1]), Some("pk1"));
        assert_eq!(k.holding(&[5, 7]), Some("pk3"));
        assert_eq!(k.holding(&[5, 6, 7]), Some("pk3"));
        assert_eq!(k.holding(&[1, 2, 5]), None, "no one package holds all three");
        assert_eq!(k.holding(&[1, 1]), None, "one card is not a package");
        assert_eq!(k.holding(&[1, 3]), None);
    }

    #[test]
    fn known_files_are_read_by_name() {
        let db = lorcana_engine::db();
        let dir = std::env::temp_dir().join(format!("line-known-test-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let f = dir.join("known.json");
        std::fs::write(&f, json!({"format": KNOWN_FORMAT, "packages": [
            {"id": "a", "members": [db.cards[10].full_name, db.cards[20].full_name]},
            {"id": "b", "members": [db.cards[11].full_name, "No Such Card"]}]}).to_string()).unwrap();
        let k = Known::load(&f, &db).unwrap();
        assert_eq!(k.holding(&[20, 10]), Some("a"));
        assert_eq!(k.unknown_names, vec!["No Such Card".to_string()]);
        std::fs::write(&f, json!({"format": "other", "packages": []}).to_string()).unwrap();
        assert!(Known::load(&f, &db).is_err());
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// Synthetic records: the line play 10 -> play 20 in the same turn wins 20 of 24 seat-games that use both cards
    /// (losing ones use them a turn apart); a strong single card 50 and a known pair 10 -> 30 must not pass as lines.
    fn synthetic() -> Vec<SeatGame> {
        let mut v = Vec::new();
        let deck = [10, 20, 30, 40, 50, 60];
        for i in 0..24u64 {
            let together = i < 20;
            let result = if together { Result3::Win } else { Result3::Loss };
            let b_clock = if together { 3 } else { 9 };
            v.push(sg(i, result, vec![u(0, 3, UseKind::Play, 10), u(1, b_clock, UseKind::Play, 20), u(2, 11, UseKind::Quest, 60)], &deck));
        }
        for i in 24..48u64 {
            // wins and losses alike use 10 then 20 far apart; the card 50 is in every win and no loss
            let won = i % 2 == 0;
            let mut uses = vec![u(0, 1, UseKind::Play, 10), u(1, 7, UseKind::Play, 20), u(2, 9, UseKind::Play, 30)];
            if won {
                uses.insert(1, u(1, 1, UseKind::Play, 50));
                uses.push(u(3, 11, UseKind::Quest, 60));
            } else {
                uses.push(u(3, 11, UseKind::Quest, 60));
            }
            uses.insert(0, u(0, 9, UseKind::Play, 10));
            uses.sort_by_key(|x| (x.clock, x.ply));
            v.push(sg(i, if won { Result3::Win } else { Result3::Loss }, uses, &deck));
        }
        v.push(sg(99, Result3::Other, vec![u(0, 1, UseKind::Play, 10), u(1, 1, UseKind::Play, 20)], &deck));
        v
    }

    #[test]
    fn mining_scores_lines_and_filters_known_ones() {
        let seats = synthetic();
        let known = Known::from_sets(vec![("pk".into(), vec![10, 30])]);
        let s = Settings { window: 0, min_wins: 5, min_games: 8, triples: false, resamples: 200, ..Settings::default() };
        let (cands, st) = mine(&seats, &known, &s);
        assert_eq!(st.seat_games, 48);
        assert_eq!(st.others, 1);
        let line = [ukey(UseKind::Play, 10), ukey(UseKind::Play, 20)];
        let top = cands.iter().find(|c| c.line == line).expect("the line is nominated");
        assert_eq!(top.rank, 1);
        assert_eq!((top.wins, top.losses), (20, 0));
        // its population: every seat-game used both cards: 20 + 12 wins, 4 + 12 losses
        assert_eq!(top.pop, (32, 16));
        assert!(top.lift.lo > 1.0, "{:?}", top.lift);
        assert_eq!(top.occurrences.len(), 20);
        assert!(top.boot.is_some());
        // the strong single card 50 goes with winning, but 50 -> anything within the turn has no losing contrast
        // inside its population (every seat-game that played 50 won): its conditional lift's interval spans 1
        for c in cands.iter().filter(|c| c.line.iter().any(|&k| ukey_card(k) == 50)) {
            assert!(c.lift.lo < 1.0, "a single strong card is not a line: {:?}", c);
        }
        // the known pair is counted and left out
        assert!(cands.iter().all(|c| c.cards() != vec![10, 30]));
        assert!(st.pairs_known >= 1);
        assert_eq!(st.known_hits[0].0, "pk");
    }

    #[test]
    fn support_window_self_pairs_and_forced_games() {
        let mut seats = synthetic();
        // fewer than min_wins nominating wins: nothing written
        let s = Settings { window: 0, min_wins: 21, min_games: 8, triples: false, resamples: 0, ..Settings::default() };
        let (cands, _) = mine(&seats, &Known::default(), &s);
        assert!(cands.iter().all(|c| c.wins >= 21));
        assert!(cands.is_empty());
        // forced games are left out unless asked
        for x in seats.iter_mut().take(20) {
            x.forced = true;
        }
        let s = Settings { window: 0, triples: false, resamples: 0, ..Settings::default() };
        let (cands, st) = mine(&seats, &Known::default(), &s);
        assert_eq!(st.forced_left_out, 20);
        assert!(cands.iter().all(|c| c.line != vec![ukey(UseKind::Play, 10), ukey(UseKind::Play, 20)]));
        let (cands, _) = mine(&seats, &Known::default(), &Settings { keep_forced: true, ..s.clone() });
        assert!(cands.iter().any(|c| c.line == vec![ukey(UseKind::Play, 10), ukey(UseKind::Play, 20)]));
        // self pairs only when asked
        let same: Vec<SeatGame> = (0..20u64)
            .map(|i| sg(i, if i < 14 { Result3::Win } else { Result3::Loss },
                        vec![u(0, 1, UseKind::Play, 10), u(1, 1, UseKind::Quest, 10)], &[10]))
            .collect();
        let s = Settings { window: 0, triples: false, resamples: 0, min_wins: 1, min_games: 1, ..Settings::default() };
        assert!(mine(&same, &Known::default(), &s).0.is_empty());
        assert_eq!(mine(&same, &Known::default(), &Settings { self_pairs: true, ..s }).0.len(), 1);
    }

    #[test]
    fn triples_need_frequent_adjacent_pairs() {
        let mut seats = Vec::new();
        for i in 0..30u64 {
            let won = i < 20;
            let mut uses = vec![u(0, 1, UseKind::Play, 10), u(1, 1, UseKind::Activate, 20), u(2, 1, UseKind::Challenge, 30)];
            if !won {
                uses[2].clock = 5;     // the losses play the third use later
            }
            seats.push(sg(i, if won { Result3::Win } else { Result3::Loss }, uses, &[10, 20, 30]));
        }
        let s = Settings { window: 0, min_wins: 5, min_games: 8, resamples: 0, ..Settings::default() };
        let (cands, st) = mine(&seats, &Known::default(), &s);
        let t = cands.iter().find(|c| c.line.len() == 3).expect("a triple");
        assert_eq!(t.line, vec![ukey(UseKind::Play, 10), ukey(UseKind::Activate, 20), ukey(UseKind::Challenge, 30)]);
        assert_eq!((t.wins, t.losses), (20, 0));
        assert!(st.triple_keys >= 1);
        // a known package holding all three cards removes the triple (and its pairs)
        let known = Known::from_sets(vec![("pk".into(), vec![10, 20, 30])]);
        let (cands, st) = mine(&seats, &known, &s);
        assert!(cands.is_empty());
        assert_eq!(st.triples_known, 1);
        // without triples
        let (cands, _) = mine(&seats, &Known::default(), &Settings { triples: false, ..s });
        assert!(cands.iter().all(|c| c.line.len() == 2));
    }

    #[test]
    fn deal_bootstrap_resamples_deals() {
        let seats = synthetic();
        let pop: Vec<u32> = (0..48).collect();
        let occ: Vec<(u32, Vec<usize>)> = (0..20).map(|i| (i, vec![0, 1])).collect();
        let (lo, hi) = deal_bootstrap(&seats, &pop, &occ, 400, 7).unwrap();
        assert!(lo <= hi && lo > 1.0, "{lo} {hi}");
        assert_eq!(deal_bootstrap(&seats, &pop[..1], &occ, 400, 7), None, "one deal cannot be resampled");
    }

    #[test]
    fn candidate_lines_name_cards_and_games() {
        let db = lorcana_engine::db();
        let seats = synthetic();
        let s = Settings { window: 0, triples: false, resamples: 0, ..Settings::default() };
        let (cands, _) = mine(&seats, &Known::default(), &s);
        let v = candidate_json(&cands[0], &seats, &db, &["records.jsonl".to_string()], &s);
        assert_eq!(v["format"], CANDIDATES_FORMAT);
        assert_eq!(v["kind"], "pair");
        assert_eq!(v["steps"][0]["card"], db.cards[10].full_name.as_str());
        assert!(v["id"].as_str().unwrap().starts_with("line-"));
        assert_eq!(v["game_ids"].as_array().unwrap().len(), 20);
        assert_eq!(v["game_ids"][0]["file"], "records.jsonl");
        assert_eq!(v["game_ids"][0]["plies"], json!([0, 1]), "the line's uses at their plies");
        assert_eq!(v["preconditions"]["games"], 20);
        assert_eq!(v["preconditions"]["turns_from_first_to_last_use"]["0"], 20);
        assert_eq!(v["example_decks"].as_array().unwrap().len(), 1, "one distinct deck");
        assert_eq!(v["counts"]["wins"], 20);
    }

    /// A real deal replayed: every use is the seat's own, in move order, and the replay ends as the moves say.
    #[test]
    fn extract_reads_uses_from_a_replayed_game() {
        let db = lorcana_engine::db();
        let names: Vec<String> = db.cards.iter().filter(|c| c.implemented).take(400).map(|c| c.full_name.clone()).collect();
        let ids: Vec<u16> = names.iter().filter_map(|n| db.get(n)).collect();
        let decks = [ids[..60].to_vec(), ids[60..120].to_vec()];
        let mut g = record::Setup::Begin { opening: lorcana_engine::Opening::Keep }.deal(db.clone(), &decks, 42);
        let mut rng = Rng::new(9);
        let mut moves = Vec::new();
        while g.outcome() == Outcome::Ongoing && moves.len() < 400 {
            let legal = g.legal();
            let ls = legal.as_slice();
            // prefer anything but ending the turn, so the game has uses
            let pick = ls.iter().position(|m| !matches!(m, Move::EndTurn | Move::Ink(_))).filter(|_| rng.gen_index(3) > 0)
                .unwrap_or_else(|| rng.gen_index(ls.len()));
            moves.push(pick as u16);
            g.apply(ls[pick]);
        }
        let parsed = ParsedGame { seed: 42, setup: record::Setup::Begin { opening: lorcana_engine::Opening::Keep },
                                  decks: decks.clone(), deck_names: [0, 1].map(|k| decks[k].iter().map(|&c| db.cards[c as usize].full_name.clone()).collect()),
                                  moves, winner: None, status: String::new(), turns: 0, rows: Vec::new(), schema_id: None, json: Value::Null };
        let x = extract(db.clone(), &parsed).unwrap();
        assert!(x.uses[0].len() + x.uses[1].len() > 0, "a game with moves has uses");
        for p in 0..2 {
            let deck: HashSet<u16> = decks[p].iter().copied().collect();
            assert!(x.uses[p].windows(2).all(|w| w[0].ply <= w[1].ply && w[0].clock <= w[1].clock));
            for use_ in &x.uses[p] {
                assert!(deck.contains(&use_.card), "seat {p} used a card of its own deck");
                assert!(use_.board.0 <= use_.board.1 && use_.board.1 as usize <= x.boards[p].len());
            }
        }
        assert!(x.uses.iter().flatten().any(|u| u.kind == UseKind::Play && u.how == 1), "a card cast from hand");
        assert_eq!(x.winner, match g.outcome() { Outcome::Win(w) => Some(w), _ => None });
    }

    #[test]
    fn forbid_refuses_the_cards_moves_only() {
        let db = lorcana_engine::db();
        // a position whose first player can play several different cards: the refused one is gone, the rest stay
        let names: Vec<u16> = db.cards.iter().enumerate().filter(|(_, c)| c.implemented).map(|(i, _)| i as u16).take(200).collect();
        let decks = [names[..60].to_vec(), names[60..120].to_vec()];
        let mut g = record::Setup::Begin { opening: lorcana_engine::Opening::Keep }.deal(db.clone(), &decks, 7);
        // ink until some card can be played
        let mut guard = 0;
        let playable = loop {
            let legal = g.legal();
            let ls = legal.as_slice().to_vec();
            let me = g.to_move();
            let plays: Vec<u16> = ls.iter().filter_map(|m| match m { Move::Play { hand, .. } => Some(g.hand_card(me, *hand)), _ => None }).collect();
            if !plays.is_empty() || guard > 60 {
                break plays;
            }
            let m = ls.iter().copied().find(|m| matches!(m, Move::Ink(_))).unwrap_or_else(|| ls[ls.len() - 1]);
            g.apply(m);
            guard += 1;
        };
        assert!(!playable.is_empty(), "some card becomes playable");
        let me = g.to_move();
        let card = playable[0];
        let legal = g.legal();
        let ls = legal.as_slice();
        let f = Forbid { seat: me, cards: vec![card] };
        let kept = f.filter(&g, ls).expect("a refused play changes the list");
        assert!(kept.iter().all(|m| !matches!(m, Move::Play { hand, .. } if g.hand_card(me, *hand) == card)));
        assert!(kept.iter().any(|m| matches!(m, Move::EndTurn)), "other moves stay");
        assert_eq!(kept.len(), ls.len() - ls.iter().filter(|m| matches!(m, Move::Play { hand, .. } if g.hand_card(me, *hand) == card)).count());
        // the other seat is not refused, and a card not at hand changes nothing
        assert_eq!(Forbid { seat: 1 - me, cards: vec![card] }.filter(&g, ls), None);
        assert_eq!(Forbid { seat: me, cards: vec![u16::MAX] }.filter(&g, ls), None);
        // when every move would be refused, nothing is
        let only = [ls.iter().copied().find(|m| matches!(m, Move::Play { hand, .. } if g.hand_card(me, *hand) == card)).unwrap()];
        assert_eq!(f.filter(&g, &only), None);
    }
}
