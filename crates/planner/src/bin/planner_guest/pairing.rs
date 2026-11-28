//! Free moves: pair the engine's legal moves with the referee's actions by canonical key.
//!
//! The keys are the self-check's (`kind|index|source|target|exerted`, board slots written as
//! referee uids, `lorcana_guest::planner_hook`), plus a key for plays by permission (`play_rule`),
//! which the self-check leaves out (`Canon::engine_ext`, `planner_hook::referee_ext`). Several
//! referee actions can share a key: the ways to pay for one move (ink drops, an extra cost, a move
//! discount), which this engine asks for in a later step, or the abilities of one card. Each
//! engine move gets the group of referee actions it stands for; the payment is chosen afterwards
//! (effects.rs).

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};

use lorcana_engine::{Game, Move};
use lorcana_guest::planner_hook::{self, Canon};
use serde_json::{json, Value};

/// The engine's legal moves at a position that the referee also offers.
pub struct Paired {
    pub moves: Vec<Move>,
    /// For each move, the referee actions (indices into the decision's `actions`) it stands for:
    /// one, or the variants of one move that differ only in how it is paid.
    pub groups: Vec<Vec<usize>>,
    /// All engine legal moves, and those without a key (choices, mulligan).
    pub engine_total: usize,
    pub engine_keyless: usize,
    /// Keyed engine moves that no referee action shares a key with.
    pub engine_unoffered: usize,
    /// Referee actions with a key, and those in some move's group.
    pub referee_keyed: usize,
    pub referee_reached: usize,
    pub referee_unkeyed: usize,
    /// Keys several engine moves or several referee actions share, and how many of them no rule
    /// below settles cleanly.
    pub collisions: Vec<Value>,
    pub ambiguous: usize,
    /// What no chooser can pick here.
    pub unpaired: Vec<Value>,
}

impl Paired {
    /// Every engine move is offered and every keyed referee action is reached: the position the
    /// moves came from offers exactly what the referee does.
    pub fn complete(&self) -> bool {
        self.engine_unoffered == 0 && self.referee_reached == self.referee_keyed
    }
}

pub fn action_id(action: &Value) -> Option<i64> {
    action.get("id").and_then(|v| v.as_i64())
}

pub fn action_kind(action: &Value) -> &str {
    action.get("kind").and_then(|v| v.as_str()).unwrap_or("")
}

/// Pair the legal moves of `game` (board uids from `uid_to_slot`) with `actions`. `exerted_uids`
/// is `planner_hook::referee_exerted` of their message.
pub fn pair(game: &Game, uid_to_slot: &HashMap<u32, u8>, actions: &[Value], exerted_uids: &HashSet<u32>) -> Paired {
    let canon = Canon::new(uid_to_slot);
    let mut offered: BTreeMap<String, Vec<(usize, String)>> = BTreeMap::new();
    let mut referee_keyed = 0usize;
    let mut unpaired = Vec::new();
    for (i, action) in actions.iter().enumerate() {
        if let Some((key, _)) = planner_hook::referee_ext(action, game, exerted_uids) {
            referee_keyed += 1;
            offered.entry(key).or_default().push((i, variant(action)));
        } else {
            unpaired.push(json!({"side": "referee", "id": action_id(action), "kind": action_kind(action),
                                 "label": action.get("label")}));
        }
    }
    let referee_unkeyed = unpaired.len();
    let legal: Vec<Move> = game.legal().as_slice().to_vec();
    let keys: Vec<Option<String>> = legal.iter().map(|&mv| canon.engine_ext(mv, game).map(|(key, _)| key)).collect();
    let mut per_key: BTreeMap<&str, Vec<usize>> = BTreeMap::new();
    for (i, key) in keys.iter().enumerate() {
        if let Some(key) = key {
            per_key.entry(key.as_str()).or_default().push(i);
        }
    }
    let mut assigned: Vec<Option<Vec<usize>>> = vec![None; legal.len()];
    let mut collisions = Vec::new();
    let mut ambiguous = 0usize;
    let mut reached = BTreeSet::new();
    for (key, idxs) in &per_key {
        let Some(rs) = offered.get(*key) else { continue };
        let (groups, clear) = assign(idxs.len(), rs);
        for (n, &i) in idxs.iter().enumerate() {
            reached.extend(groups[n].iter().copied());
            assigned[i] = Some(groups[n].clone());
        }
        if idxs.len() > 1 || rs.len() > 1 {
            ambiguous += usize::from(!clear);
            collisions.push(json!({
                "key": key,
                "engine": idxs.iter().map(|&i| game.describe(legal[i])).collect::<Vec<_>>(),
                "referee": rs.iter().map(|(i, v)| json!({"id": action_id(&actions[*i]), "variant": v})).collect::<Vec<_>>(),
                "groups": groups.iter().map(|g| g.iter().map(|&i| action_id(&actions[i])).collect::<Vec<_>>()).collect::<Vec<_>>(),
                "clear": clear,
            }));
        }
    }
    let mut moves = Vec::new();
    let mut groups = Vec::new();
    let mut engine_unoffered = 0usize;
    for (i, &mv) in legal.iter().enumerate() {
        match assigned[i].take() {
            Some(group) => {
                moves.push(mv);
                groups.push(group);
            }
            None => {
                engine_unoffered += usize::from(keys[i].is_some());
                let why = if keys[i].is_some() { "no referee action has its key" } else { "no canonical key" };
                unpaired.push(json!({"side": "engine", "move": game.describe(mv), "why": why}));
            }
        }
    }
    Paired {
        engine_total: legal.len(),
        engine_keyless: keys.iter().filter(|k| k.is_none()).count(),
        engine_unoffered,
        referee_keyed,
        referee_reached: reached.len(),
        referee_unkeyed,
        moves,
        groups,
        collisions,
        ambiguous,
        unpaired,
    }
}

/// The referee actions for each of `m` engine moves (engine order) that share one key with the
/// referee actions `rs` (index, variant; list order), and whether the split is clear-cut:
/// - one engine move stands for all of them: they are ways to pay for the same move (ink drops,
///   an extra cost, a move discount), chosen afterwards, or one Sing Together that the engine
///   lists per group of singers;
/// - otherwise, if they fall into exactly `m` variants (an activated ability's text: two
///   abilities of one card), the k-th engine move takes the k-th variant's actions;
/// - otherwise, if there are exactly `m` actions, the k-th takes the k-th;
/// - otherwise (not clear-cut) the k-th takes the k-th variant, the last one for the rest.
pub fn assign(m: usize, rs: &[(usize, String)]) -> (Vec<Vec<usize>>, bool) {
    let all: Vec<usize> = rs.iter().map(|(i, _)| *i).collect();
    if m == 1 {
        return (vec![all], true);
    }
    let mut variants: Vec<(&str, Vec<usize>)> = Vec::new();
    for (i, v) in rs {
        match variants.iter_mut().find(|(g, _)| g == v) {
            Some((_, members)) => members.push(*i),
            None => variants.push((v.as_str(), vec![*i])),
        }
    }
    if variants.len() == m {
        return (variants.into_iter().map(|(_, members)| members).collect(), true);
    }
    if rs.len() == m {
        return (all.iter().map(|&i| vec![i]).collect(), true);
    }
    if variants.len() == 1 {
        return (vec![all; m], true);
    }
    ((0..m).map(|k| variants[k.min(variants.len() - 1)].1.clone()).collect(), false)
}

/// What tells apart referee actions that share a key: an activated ability's text (the label's
/// first two ` · ` parts, "Use Card · ABILITY …"); for any other kind only the payment or extra
/// cost differs, so all of them are one variant (the label's first part).
pub fn variant(action: &Value) -> String {
    let label = action.get("label").and_then(|v| v.as_str()).unwrap_or("");
    let parts = if action_kind(action) == "activate" { 2 } else { 1 };
    label.split(" \u{b7} ").take(parts).collect::<Vec<_>>().join(" \u{b7} ")
}

/// Where the rebuilt position's counts differ from the referee's `state`: deck, hand, inkwell,
/// ready ink and lore per seat. The rebuild deals hidden zones from the decklist remainder and
/// never reads `deck_size`, so a card it can't place shows up here.
pub fn zone_size_diffs(game: &Game, state: &Value) -> Vec<Value> {
    let mut out = Vec::new();
    let Some(players) = state.get("players").and_then(|p| p.as_array()) else {
        return out;
    };
    for (seat, player) in players.iter().take(2).enumerate() {
        let seat_u = seat as u8;
        let referee = |key: &str| player.get(key).and_then(|v| v.as_i64());
        let ours = [
            ("deck_size", game.deck_len(seat_u) as i64),
            ("hand_size", game.hand_len(seat_u) as i64),
            ("ink", game.ink_total(seat_u) as i64),
            ("ready_ink", game.ink_ready(seat_u) as i64),
            ("lore", game.lore(seat_u) as i64),
        ];
        for (key, value) in ours {
            if let Some(theirs) = referee(key) {
                if theirs != value {
                    out.push(json!({"seat": seat, "field": key, "referee": theirs, "rebuilt": value}));
                }
            }
        }
    }
    out
}

/// Cards a rebuilt position holds more copies of than the decklist has: `from_visible` takes a
/// public deck top out of the pool only after dealing the hidden zones, so when its last copies
/// went to an inkwell or the hidden hand the card is there and on the deck too. Counted over hand,
/// deck, discard, inkwell and cards in play (cards under a permanent are not named).
pub fn deck_top_duplicates(game: &Game, state: &Value, decks: &[HashMap<String, usize>; 2]) -> Vec<Value> {
    let summary = game.summary();
    let mut out = Vec::new();
    for seat in 0..2usize {
        let Some(top) = state["players"][seat].get("public_deck_top").and_then(|v| v.as_str()) else { continue };
        let p = &summary["players"][seat];
        let count = |zone: &str| p[zone].as_array().map(|a| a.iter().filter(|x| x.as_str() == Some(top)).count()).unwrap_or(0);
        let board = p["board"]
            .as_array()
            .map(|a| a.iter().filter(|x| x.as_str().is_some_and(|s| s.split('|').next() == Some(top))).count())
            .unwrap_or(0);
        let copies = count("hand") + count("deck") + count("discard") + count("inkwell") + board;
        let listed = decks[seat].get(top).copied().unwrap_or(0);
        if copies > listed {
            out.push(json!({"seat": seat, "card": top, "copies": copies, "decklist": listed}));
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rs(rows: &[(usize, &str)]) -> Vec<(usize, String)> {
        rows.iter().map(|(i, v)| (*i, v.to_string())).collect()
    }

    #[test]
    fn one_engine_move_stands_for_every_way_to_pay() {
        // "Play X" with ready ink, then with 1 ink drop: one engine move, paid in a later step.
        assert_eq!(assign(1, &rs(&[(4, "Play X"), (5, "Play X")])), (vec![vec![4, 5]], true));
    }

    #[test]
    fn two_abilities_of_one_card_pair_by_ability() {
        let actions = rs(&[(2, "Use Card \u{b7} A"), (3, "Use Card \u{b7} A"), (4, "Use Card \u{b7} B")]);
        assert_eq!(assign(2, &actions), (vec![vec![2, 3], vec![4]], true));
        // Same text twice (one ability granted twice): one action each, in order.
        assert_eq!(assign(2, &rs(&[(6, "Use Card \u{b7} A"), (7, "Use Card \u{b7} A")])), (vec![vec![6], vec![7]], true));
    }

    #[test]
    fn singer_groups_share_the_one_sing_together_action() {
        assert_eq!(assign(3, &rs(&[(9, "Sing Together: Song")])), (vec![vec![9]; 3], true));
    }

    #[test]
    fn an_unclear_share_is_reported() {
        let actions = rs(&[(1, "Use C \u{b7} A"), (2, "Use C \u{b7} A"), (3, "Use C \u{b7} B"), (4, "Use C \u{b7} B")]);
        assert_eq!(assign(3, &actions), (vec![vec![1, 2], vec![3, 4], vec![3, 4]], false));
    }

    #[test]
    fn variants_ignore_payment_suffixes() {
        let act = |label: &str| json!({"kind": "activate", "label": label});
        assert_eq!(variant(&act("Use Lantern \u{b7} BIRTHDAY LIGHTS You pay 1 less \u{b7} spend 1 ink drops")),
                   "Use Lantern \u{b7} BIRTHDAY LIGHTS You pay 1 less");
        let play = json!({"kind": "play", "label": "Play Elsa - Snow Queen \u{b7} spend 2 ink drops"});
        assert_eq!(variant(&play), "Play Elsa - Snow Queen");
    }
}
