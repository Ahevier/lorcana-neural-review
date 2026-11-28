//! Bounded, fail-closed search for a win before this player's turn ends.
//!
//! The rules engine supplies audited transitions. A hidden draw, an unsupported
//! instruction or an opponent-controlled choice does not become a lucky winning
//! sample: it stops that branch. Only an actual terminal `Win(me)` reached by
//! audited player-controlled moves is a certificate. Running out of a budget is
//! reported as such, never as proof that no winning line exists.
use lorcana_engine::{Game, Move, Outcome};
use serde::Serialize;
use std::collections::{HashMap, VecDeque};

#[derive(Clone, Copy, Debug)]
pub struct WinningTurnConfig {
    /// Maximum attempted successor transitions, including rejected transitions.
    pub max_nodes: usize,
    /// Maximum player decisions in a line. Targets and payments count too.
    pub max_depth: usize,
}

impl Default for WinningTurnConfig {
    fn default() -> Self {
        Self { max_nodes: 1024, max_depth: 32 }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum WinningTurnStatus {
    ProvenWin,
    NoProof,
    NodeLimit,
    DepthLimit,
    Unsupported,
    Ineligible,
}

#[derive(Clone, Debug, Serialize)]
pub struct WinningTurnReport {
    pub status: WinningTurnStatus,
    /// Indices in the caller's legal move list, not indices in a re-dealt list.
    /// The bounded search returns the first fully proved root and its witness.
    pub winning_indices: Vec<usize>,
    /// An audit witness. This is not an executable cached plan: every real
    /// decision is checked again against the current game and legal moves.
    pub sequence: Vec<String>,
    /// Typed witness for a caller that re-verifies and follows the remaining
    /// suffix. Serialized audits use `sequence` above instead.
    #[serde(skip)]
    pub witness: Vec<Move>,
    pub visited_nodes: usize,
    pub hidden_or_unsupported_branches: usize,
    pub node_limited: bool,
    pub depth_limited: bool,
}

impl WinningTurnReport {
    pub fn proven(&self) -> bool { self.status == WinningTurnStatus::ProvenWin }

    fn empty() -> Self {
        Self {
            status: WinningTurnStatus::NoProof,
            winning_indices: Vec::new(),
            sequence: Vec::new(),
            witness: Vec::new(),
            visited_nodes: 0,
            hidden_or_unsupported_branches: 0,
            node_limited: false,
            depth_limited: false,
        }
    }
}

struct Search {
    me: u8,
    active: u8,
    turn: u16,
    config: WinningTurnConfig,
    report: WinningTurnReport,
}

struct Child {
    game: Box<Game>,
    root_index: usize,
    path: Vec<Move>,
}

/// Find one certified winning line using only this player's legitimate knowledge.
///
/// There is no pilot RNG, model, sampling vote or heuristic value in the proof.
/// Move ordering only decides where the finite budget is spent. An exhausted or
/// blocked search makes no claim about the existence of other winning lines.
pub fn winning_turn(g: &Game, me: u8, legal: &[Move], config: WinningTurnConfig) -> WinningTurnReport {
    let mut s = Search { me, active: g.active(), turn: g.turn(), config, report: WinningTurnReport::empty() };
    if me > 1 || g.outcome() != Outcome::Ongoing || g.to_move() != me || legal.is_empty() {
        s.report.status = WinningTurnStatus::Ineligible;
        return s.report;
    }
    if config.max_nodes == 0 {
        s.report.node_limited = true;
        s.report.status = WinningTurnStatus::NodeLimit;
        return s.report;
    }
    if config.max_depth == 0 {
        s.report.depth_limited = true;
        s.report.status = WinningTurnStatus::DepthLimit;
        return s.report;
    }
    let Some(base) = g.winning_turn_start(me) else {
        s.report.hidden_or_unsupported_branches = 1;
        s.report.status = WinningTurnStatus::Unsupported;
        return s.report;
    };
    let Some(actual) = base.winning_turn_legal(me) else {
        s.report.hidden_or_unsupported_branches = 1;
        s.report.status = WinningTurnStatus::Unsupported;
        return s.report;
    };
    // Preserve caller indices; discard forged, stale and opening moves.
    let mut roots: Vec<(Move, usize)> = legal.iter().copied().enumerate()
        .filter(|(_, mv)| candidate(*mv) && actual.as_slice().contains(mv))
        .map(|(i, mv)| (mv, i)).collect();
    roots.sort_by_key(|&(mv, _)| move_order(mv));
    let found = s.quest_sweep(&base, &roots).or_else(|| s.explore(base, roots));
    if let Some((root_index, line)) = found {
        s.report.status = WinningTurnStatus::ProvenWin;
        s.report.winning_indices = vec![root_index];
        s.report.sequence = line.iter().map(|m| format!("{m:?}")).collect();
        s.report.witness = line;
    } else {
        s.report.status = if s.report.node_limited {
            WinningTurnStatus::NodeLimit
        } else if s.report.depth_limited {
            WinningTurnStatus::DepthLimit
        } else if s.report.hidden_or_unsupported_branches > 0 {
            WinningTurnStatus::Unsupported
        } else {
            WinningTurnStatus::NoProof
        };
    }
    s.report
}

impl Search {
    /// A cheap certificate for the common long line consisting only of quests
    /// and unambiguous administrative choices. Each quest must strictly increase
    /// lore after its complete resolution. This fast path cannot choose a
    /// reversible setup detour on every replan, and its work shares the BFS cap.
    fn quest_sweep(&mut self, base: &Game, roots: &[(Move, usize)]) -> Option<(usize, Vec<Move>)> {
        let mut g = base.clone();
        let mut line = Vec::new();
        let mut root_index = usize::MAX;
        while line.len() < self.config.max_depth && self.report.visited_nodes < self.config.max_nodes {
            let Some(actual) = g.winning_turn_legal(self.me) else {
                self.report.hidden_or_unsupported_branches += 1;
                return None;
            };
            let choices: Vec<(Move, usize)> = if line.is_empty() {
                roots.to_vec()
            } else {
                actual.as_slice().iter().copied().map(|m| (m, root_index)).collect()
            };
            let pick = if g.is_settled() {
                choices.iter().copied().filter_map(|(mv, index)| {
                    if let Move::Quest(slot) = mv {
                        let lore = g.encode_lore(slot);
                        (lore > 0).then_some((mv, index, lore))
                    } else { None }
                }).max_by_key(|&(_, _, lore)| lore).map(|(mv, index, _)| (mv, index))
            } else if actual.as_slice().len() == 1 {
                choices.iter().copied().find(|&(mv, _)| mv == actual.as_slice()[0] && candidate(mv))
            } else { None };
            let Some((mv, index)) = pick else { return None };
            let old_lore = g.lore(self.me);
            self.report.visited_nodes += 1;
            let Some(after) = g.winning_turn_apply(self.me, mv) else {
                self.report.hidden_or_unsupported_branches += 1;
                return None;
            };
            if root_index == usize::MAX { root_index = index; }
            line.push(mv);
            if after.outcome() == Outcome::Win(self.me) {
                return Some((root_index, line));
            }
            if after.outcome() != Outcome::Ongoing || after.to_move() != self.me || after.active() != self.active || after.turn() != self.turn {
                return None;
            }
            if matches!(mv, Move::Quest(_)) && after.lore(self.me) <= old_lore {
                return None;
            }
            g = after;
        }
        None
    }

    fn explore(&mut self, base: Game, roots: Vec<(Move, usize)>) -> Option<(usize, Vec<Move>)> {
        // Breadth first: a successful witness has the fewest player decisions
        // in the audited graph. Replanning therefore cannot prefer a reversible
        // detour to the shorter certified finish that was already available.
        let mut seen: HashMap<String, usize> = HashMap::new();
        seen.insert(base.winning_turn_key(), 0);
        let mut queue = VecDeque::new();
        queue.push_back(Child { game: Box::new(base), root_index: usize::MAX, path: Vec::new() });
        while let Some(node) = queue.pop_front() {
            if node.path.len() >= self.config.max_depth {
                self.report.depth_limited = true;
                continue;
            }
            let moves = if node.path.is_empty() {
                roots.clone()
            } else {
                let Some(legal) = node.game.winning_turn_legal(self.me) else {
                    self.report.hidden_or_unsupported_branches += 1;
                    continue;
                };
                let mut next: Vec<_> = legal.as_slice().iter().copied().filter(|m| candidate(*m))
                    .map(|mv| (mv, node.root_index)).collect();
                next.sort_by_key(|&(mv, _)| move_order(mv));
                next
            };
            for (mv, root_index) in moves {
                if self.report.visited_nodes >= self.config.max_nodes {
                    self.report.node_limited = true;
                    return None;
                }
                self.report.visited_nodes += 1;
                let Some(after) = node.game.winning_turn_apply(self.me, mv) else {
                    self.report.hidden_or_unsupported_branches += 1;
                    continue;
                };
                let mut line = node.path.clone();
                line.push(mv);
                if after.outcome() == Outcome::Win(self.me) {
                    return Some((root_index, line));
                }
                if after.outcome() != Outcome::Ongoing {
                    continue;
                }
                // Never assume the opponent cooperates or cross into a later turn.
                if after.to_move() != self.me || after.active() != self.active || after.turn() != self.turn {
                    self.report.hidden_or_unsupported_branches += 1;
                    continue;
                }
                let key = after.winning_turn_key();
                let depth = line.len();
                if seen.get(&key).map_or(false, |&old| old <= depth) {
                    continue;
                }
                seen.insert(key, depth);
                queue.push_back(Child { game: Box::new(after), root_index, path: line });
            }
        }
        None
    }
}

fn candidate(mv: Move) -> bool {
    !matches!(mv, Move::Mulligan(_))
}

fn move_order(mv: Move) -> u8 {
    match mv {
        Move::Quest(_) => 0,
        Move::Activate { .. } => 1,
        Move::PlayRule { .. } => 2,
        Move::Play { .. } => 3,
        Move::Challenge { .. } => 4,
        Move::Choose(_) => 5,
        Move::Decline => 6,
        Move::Ink(_) | Move::InkDiscard(_) => 7,
        Move::Relocate { .. } => 8,
        Move::Boost(_) => 9,
        // The engine accepts an EndTurn only if its end-step effects still
        // resolve on this player's current turn. Passing to the next player
        // blocks the branch, rather than inventing a cooperative continuation.
        Move::EndTurn => 10,
        Move::Mulligan(_) => 255,
    }
}
