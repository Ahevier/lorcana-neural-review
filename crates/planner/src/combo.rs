//! Forced combo practice (Alex, Nov 23, 2026: "If we can force it to learn known combos, and it is able to beat a bot
//! that was not trained on known combos, then it is better, no?"; "Yes, build it").
//!
//! T29's games showed the bots almost never carried out the ontology's links: both cards were drawn in two games of
//! three, yet a link fired in about one game in 75, so self-play never showed the network what a link is worth. In a
//! forced self-play game (bin az_selfplay `--combo-links FILE --combo-force P`), a seat plays a link's line whenever one
//! is available; every decision is still searched and recorded as before, so the policy target is the search's visits
//! and the value target the game's result. Only the move played changes. A link that wins teaches the network to
//! use it; one that loses teaches it not to.
//!
//! At each of the mover's free decisions (any legal move that is not a choice or a mulligan), in this order:
//! 1. **Fire:** a legal move that plays the link's producer from hand, or activates it on the mover's board, while the
//!    consumer is on the mover's board, followed by the mover's own choices that resolve it (searched depth first, at
//!    most `NODE_BUDGET` positions), such that the link happens (`fired`). The whole line is queued and played. Choices
//!    that fall to the other player end the search of that line: the opponent is never steered.
//! 2. **Replay:** a consumer that a forced bounce returned to the mover's hand this game, if it can be played now.
//! 3. **Set up:** a consumer in the mover's hand that can be played now, not on the mover's board, whose producer is in
//!    the mover's hand or on its board.
//!
//! A link fired when, in the rows the line added to this turn's history (`Game::usage_rows_from`):
//! * operation_event: a row of the link's event on the side the consumer's listener watches (`Watch`), the consumer
//!   having been on the mover's board when the line began;
//! * ready_exert: the consumer was readied;
//! * bounce_replay: the consumer, the mover's own card, left play (it is then replayed under rule 2).
//!
//! Event codes are the engine's history kinds (crates/engine/src/lab.rs `EV_*`).
use std::collections::HashMap;
use std::path::Path;
use std::sync::Arc;

use lorcana_engine::{CardDb, Game, Move, Outcome};
use serde_json::{json, Value};

pub const LINKS_FORMAT: &str = "lorcana-combo-links/1";
pub const NODE_BUDGET: usize = 400;
const EV_READIED: u8 = 5;
const EV_LEAVES: u8 = 7;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    OperationEvent,
    ReadyExert,
    BounceReplay,
}

/// Whose event the consumer's listener hears: its player's cards, the other player's, either, or only itself.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Watch {
    Own,
    Opponent,
    Any,
    SelfCard,
}

#[derive(Clone, Debug)]
pub struct Link {
    pub producer: u16,
    pub consumer: u16,
    pub kind: Kind,
    pub event: u8,
    pub watch: Watch,
}

/// The engine's history code of a listened event name (lab.rs `event_code`'s names).
pub fn event_code(name: &str) -> Option<u8> {
    Some(match name {
        "played" => 0,
        "quested" => 1,
        "moved" => 2,
        "under_put" => 3,
        "exerted" => 4,
        "readied" | "ready_for_exert" => 5,
        "banished" => 6,
        "leaves" | "replay_on_play" => 7,
        "draw" => 8,
        "discarded" => 9,
        "healed" => 10,
        "sung" => 11,
        "challenges" => 14,
        "challenged" => 15,
        "banish_in_challenge" => 16,
        "banished_in_challenge" => 17,
        "discard_entered" => 18,
        "discard_left" => 19,
        "gain_drop" | "gain_drops" | "drop_removed" => 20,
        "inkwell_entered" => 21,
        "damage_dealt" => 22,
        "boost_used" => 23,
        "chosen" => 24,
        "damage" => 27,
        _ => return None,
    })
}

/// Reads a links file: {"format": LINKS_FORMAT, "links": [{"producer": NAME, "consumer": NAME, "kind":
/// "operation_event"|"ready_exert"|"bounce_replay", "event": NAME, "watch": "own"|"opponent"|"any"|"self"}]}. Card names
/// are this build's full names.
pub fn load_links(path: &Path, db: &Arc<CardDb>) -> Result<Vec<Link>, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let v: Value = serde_json::from_str(&text).map_err(|e| format!("{}: {e}", path.display()))?;
    if v["format"].as_str() != Some(LINKS_FORMAT) {
        return Err(format!("{}: format {:?}, expected {LINKS_FORMAT:?}", path.display(), v["format"]));
    }
    let index: HashMap<&str, u16> = db.cards.iter().enumerate().map(|(i, c)| (c.full_name.as_str(), i as u16)).collect();
    let card = |x: &Value| -> Result<u16, String> {
        let name = x.as_str().ok_or("a card name is not a string")?;
        index.get(name).copied().ok_or_else(|| format!("{}: no card named {name:?} in this build", path.display()))
    };
    let mut out = Vec::new();
    for l in v["links"].as_array().ok_or("links is not a list")? {
        let kind = match l["kind"].as_str() {
            Some("operation_event") => Kind::OperationEvent,
            Some("ready_exert") => Kind::ReadyExert,
            Some("bounce_replay") => Kind::BounceReplay,
            other => return Err(format!("link kind {other:?}")),
        };
        let watch = match l["watch"].as_str() {
            Some("own") => Watch::Own,
            Some("opponent") => Watch::Opponent,
            Some("any") | None => Watch::Any,
            Some("self") => Watch::SelfCard,
            Some(other) => return Err(format!("link watch {other:?}")),
        };
        let event = match kind {
            Kind::ReadyExert => EV_READIED,
            Kind::BounceReplay => EV_LEAVES,
            Kind::OperationEvent => {
                let name = l["event"].as_str().ok_or("an operation_event link without an event")?;
                event_code(name).ok_or_else(|| format!("unknown event {name:?}"))?
            }
        };
        out.push(Link { producer: card(&l["producer"])?, consumer: card(&l["consumer"])?, kind, event, watch });
    }
    Ok(out)
}

/// Whether a game is a forced one: `mix64(seed + 0xC0FB0)` below `force` of the u64 range (deterministic per task).
pub fn game_forced(seed: u64, force: f64) -> bool {
    force > 0.0 && (crate::tasks::mix64(seed.wrapping_add(0xC0FB0)) as f64) < force * (u64::MAX as f64)
}

#[derive(Clone, Copy, Debug, Default)]
pub struct Stats {
    pub fire_lines: u32,
    pub fire_moves: u32,
    pub replays: u32,
    pub setups: u32,
    pub abandoned: u32,
}

impl Stats {
    pub fn to_json(&self) -> Value {
        json!({"fire_lines": self.fire_lines, "fire_moves": self.fire_moves, "replays": self.replays,
               "setups": self.setups, "abandoned": self.abandoned})
    }
}

fn is_choice(m: &Move) -> bool {
    matches!(m, Move::Choose(_) | Move::Decline)
}

fn board(g: &Game) -> Vec<(u8, u8, u16, u16)> {
    let mut b = Vec::new();
    g.usage_board(&mut b);
    b
}

/// The rows a line added since (clock, len) were read: the rows of this turn from `len` on, or every row if the turn
/// changed.
fn rows_since(h: &Game, clock: u16, len: usize) -> Vec<(usize, u8, u8, u8, u16)> {
    let mut r = Vec::new();
    h.usage_rows_from(if h.usage_clock() == clock { len } else { 0 }, &mut r);
    r
}

/// The links among `cands` that fired in `rows` for mover `me`.
fn fired(rows: &[(usize, u8, u8, u8, u16)], me: u8, cands: &[&Link]) -> Vec<usize> {
    let mut out = Vec::new();
    for (i, l) in cands.iter().enumerate() {
        let hit = rows.iter().any(|&(_, ev, player, _, card)| match l.kind {
            Kind::OperationEvent => ev == l.event && match l.watch {
                Watch::Own => player == me,
                Watch::Opponent => player != me,
                Watch::Any => true,
                Watch::SelfCard => card == l.consumer,
            },
            Kind::ReadyExert => ev == EV_READIED && card == l.consumer,
            Kind::BounceReplay => ev == EV_LEAVES && player == me && card == l.consumer,
        });
        if hit {
            out.push(i);
        }
    }
    out
}

fn search_line(h: &Game, me: u8, cands: &[&Link], clock: u16, len: usize, path: &mut Vec<Move>, budget: &mut usize)
    -> Option<(Vec<Move>, Vec<usize>)> {
    let hit = fired(&rows_since(h, clock, len), me, cands);
    if !hit.is_empty() {
        return Some((path.clone(), hit));
    }
    if *budget == 0 || h.outcome() != Outcome::Ongoing {
        return None;
    }
    let legal = h.legal();
    let ls = legal.as_slice();
    if ls.is_empty() || !ls.iter().all(is_choice) || h.to_move() != me {
        return None;
    }
    for &c in ls {
        if *budget == 0 {
            break;
        }
        *budget -= 1;
        let mut h2 = h.clone();
        h2.apply(c);
        path.push(c);
        if let Some(found) = search_line(&h2, me, cands, clock, len, path, budget) {
            return Some(found);
        }
        path.pop();
    }
    None
}

/// One game's forcing: the queued line, the replays owed, the counts.
pub struct Forcer<'a> {
    links: &'a [Link],
    queue: Vec<Move>,
    owner: u8,
    replay: [Vec<u16>; 2],
    pub stats: Stats,
}

impl<'a> Forcer<'a> {
    pub fn new(links: &'a [Link]) -> Self {
        Forcer { links, queue: Vec::new(), owner: 0, replay: [Vec::new(), Vec::new()], stats: Stats::default() }
    }

    /// The index in `legal` of the move to force at this decision, or None to play the pilot's choice.
    pub fn next(&mut self, g: &Game, me: u8, legal: &[Move]) -> Option<usize> {
        if !self.queue.is_empty() {
            if self.owner == me {
                let mv = self.queue.remove(0);
                if let Some(k) = legal.iter().position(|&m| m == mv) {
                    self.stats.fire_moves += 1;
                    return Some(k);
                }
            }
            self.queue.clear();
            self.stats.abandoned += 1;
        }
        if legal.len() <= 1 || legal.iter().all(|m| is_choice(m) || matches!(m, Move::Mulligan(_))) {
            return None;
        }
        let b = board(g);
        let mine: Vec<u16> = b.iter().filter(|x| x.1 == me).map(|x| x.2).collect();
        let named = |m: &Move| -> Option<u16> {
            match *m {
                Move::Play { hand, .. } => Some(g.hand_card(me, hand)),
                Move::Activate { slot, .. } => b.iter().find(|x| x.0 == slot && x.1 == me).map(|x| x.2),
                _ => None,
            }
        };
        // 1. fire
        for (k, m) in legal.iter().enumerate() {
            let Some(p) = named(m) else { continue };
            let cands: Vec<&Link> = self.links.iter().filter(|l| l.producer == p && mine.contains(&l.consumer)).collect();
            if cands.is_empty() {
                continue;
            }
            let (clock, len) = (g.usage_clock(), g.usage_history_len());
            let mut h = g.clone();
            h.apply(*m);
            let mut path = vec![*m];
            let mut budget = NODE_BUDGET;
            if let Some((line, hit)) = search_line(&h, me, &cands, clock, len, &mut path, &mut budget) {
                for i in hit {
                    if cands[i].kind == Kind::BounceReplay && !self.replay[me as usize].contains(&cands[i].consumer) {
                        self.replay[me as usize].push(cands[i].consumer);
                    }
                }
                self.stats.fire_lines += 1;
                self.stats.fire_moves += 1;
                self.queue = line[1..].to_vec();
                self.owner = me;
                return Some(k);
            }
        }
        // 2. replay a consumer a forced bounce returned to hand
        let owed = self.replay[me as usize].clone();
        for c in owed {
            if let Some(k) = legal.iter().position(|m| matches!(m, Move::Play { .. }) && named(m) == Some(c)) {
                self.replay[me as usize].retain(|&x| x != c);
                self.stats.replays += 1;
                return Some(k);
            }
        }
        // 3. set up a consumer whose producer is at hand
        let hand: Vec<u16> = (0..g.hand_len(me)).map(|i| g.hand_card(me, i)).collect();
        for (k, m) in legal.iter().enumerate() {
            if !matches!(m, Move::Play { .. }) {
                continue;
            }
            let Some(c) = named(m) else { continue };
            if mine.contains(&c) {
                continue;
            }
            if self.links.iter().any(|l| l.consumer == c && (hand.contains(&l.producer) || mine.contains(&l.producer))) {
                self.stats.setups += 1;
                return Some(k);
            }
        }
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn event_codes_match_the_engine_history_kinds() {
        // crates/engine/src/lab.rs EV_*: the codes combo_trace exports and this module reads
        for (name, code) in [("played", 0), ("under_put", 3), ("exerted", 4), ("readied", 5), ("banished", 6), ("leaves", 7),
                             ("discarded", 9), ("healed", 10), ("chosen", 24), ("damage", 27)] {
            assert_eq!(event_code(name), Some(code), "{name}");
        }
        assert_eq!(event_code("no such event"), None);
    }

    #[test]
    fn forced_games_are_deterministic_and_about_the_asked_share() {
        assert!(!game_forced(12345, 0.0));
        assert!(game_forced(12345, 1.0));
        let n = (0..20_000u64).filter(|s| game_forced(6_800_000_000 + s, 0.5)).count();
        assert!((9_400..10_600).contains(&n), "{n} of 20000 forced at 0.5");
        assert_eq!(game_forced(777, 0.5), game_forced(777, 0.5));
    }

    #[test]
    fn links_files_are_checked() {
        let db = lorcana_engine::db();
        let dir = std::env::temp_dir().join(format!("combo-links-test-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let name = |i: usize| db.cards[i].full_name.clone();
        let good = dir.join("good.json");
        std::fs::write(&good, json!({"format": LINKS_FORMAT, "links": [
            {"producer": name(10), "consumer": name(20), "kind": "operation_event", "event": "banished", "watch": "own"},
            {"producer": name(11), "consumer": name(21), "kind": "bounce_replay", "event": "replay_on_play"}]}).to_string()).unwrap();
        let links = load_links(&good, &db).unwrap();
        assert_eq!((links[0].producer, links[0].consumer, links[0].event, links[0].watch), (10, 20, 6, Watch::Own));
        assert_eq!((links[1].kind, links[1].event, links[1].watch), (Kind::BounceReplay, EV_LEAVES, Watch::Any));
        let bad = dir.join("bad.json");
        std::fs::write(&bad, json!({"format": LINKS_FORMAT, "links": [
            {"producer": "No Such Card", "consumer": name(20), "kind": "ready_exert"}]}).to_string()).unwrap();
        assert!(load_links(&bad, &db).is_err());
        std::fs::write(&bad, json!({"format": "other", "links": []}).to_string()).unwrap();
        assert!(load_links(&bad, &db).is_err());
        let _ = std::fs::remove_dir_all(&dir);
    }
}
