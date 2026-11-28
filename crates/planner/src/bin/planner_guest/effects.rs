//! Choices inside an effect, and a free move's payment: what each referee option says it does,
//! what each engine choice move does when applied, and how the two are paired.
//!
//! The two engines don't split an effect into the same decisions (engine-rs lockstep.rs: "This
//! engine may split the same work into different choices"). Python's `resolve` carries the bag
//! index and the effect's first choice in one action, `skip` included; this engine asks the bag
//! order, a "may" and the target as separate steps. So a referee decision is matched against one
//! or more engine steps: at each step every engine move is applied to a copy and what it did is
//! observed (the permanents it chose, the cards that left our hand or discard, the ink drops it
//! spent, whether it declined); those observations are compared with what each referee option
//! names, and the options that still fit narrow down step by step until one is left.

use lorcana_engine::{Game, Move, Outcome, MAX_SLOTS};
use serde_json::Value;

use super::live::{discard_names, hand_names, Live};

/// What a referee option names about itself, read from its fields.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Claims {
    /// `Some(false)` for a skip or a decline, `Some(true)` for an explicit accept.
    pub accept: Option<bool>,
    /// Permanents it chooses (`target`, `to_target`, a singer, a permanent paid as a cost).
    pub targets: Vec<u32>,
    /// Cards of our hand it uses (a discard, a card paid as a cost, a card chosen from the hand).
    pub hand: Vec<String>,
    /// Cards of our discard it takes.
    pub discard: Vec<String>,
    /// The bag position it resolves (`resolve`).
    pub bag: Option<i64>,
    /// The mode it picks (`vm_branch`, `vm_choice_mode`).
    pub mode: Option<i64>,
    /// Ink drops spent, for a free move's payment variants.
    pub drops: Option<u8>,
    /// A card it takes from a zone the option doesn't name (`choice_card`).
    pub cards: Vec<String>,
    /// How many ("up to N": the referee lists each amount).
    pub amount: Option<i64>,
    /// The option's label: two options with the same claims are the same choice only when their
    /// labels match too (two copies of one card in hand).
    pub label: String,
}

fn kind(action: &Value) -> &str {
    action.get("kind").and_then(|v| v.as_str()).unwrap_or("")
}

const FREE_KINDS: [&str; 12] =
    ["ink", "play", "shift", "sing", "begin_singing", "quest", "challenge", "move", "activate", "boost", "end", "play_rule"];

/// What `action` names, with our hand and discard read from the decision's `state`.
pub fn claims(action: &Value, state: &Value, you: u8) -> Claims {
    let k = kind(action);
    let mut c = Claims { label: action.get("label").and_then(|v| v.as_str()).unwrap_or("").to_string(), ..Claims::default() };
    let flag = |key: &str| action.get(key).and_then(|v| v.as_bool()) == Some(true);
    if flag("skip") || flag("decline") || flag("decline_play") || k.ends_with("_decline") {
        c.accept = Some(false);
    } else if let Some(b) = action.get("accept").and_then(|v| v.as_bool()) {
        c.accept = Some(b);
    }
    for key in ["target", "to_target"] {
        if let Some(uid) = action.get(key).and_then(|v| v.as_u64()) {
            c.targets.push(uid as u32);
        }
    }
    if k == "choose_singer" {
        if let Some(uid) = action.get("source").and_then(|v| v.as_u64()) {
            c.targets.push(uid as u32);
        }
    }
    let me = &state["players"][you as usize];
    let hand: Vec<&str> = me.get("hand").and_then(|v| v.as_array()).map(|h| h.iter().filter_map(|x| x.as_str()).collect()).unwrap_or_default();
    let at = |i: &Value| i.as_u64().and_then(|i| hand.get(i as usize)).map(|s| s.to_string());
    if k == "discard_choice" {
        c.hand.extend(action.get("indices").and_then(|v| v.as_array()).into_iter().flatten().filter_map(at));
    }
    for cost in action.get("extra_costs").and_then(|v| v.as_array()).into_iter().flatten() {
        let values = cost.get("values").and_then(|v| v.as_array()).cloned().unwrap_or_default();
        if cost.get("kind").and_then(|v| v.as_str()) == Some("discard") {
            c.hand.extend(values.iter().filter_map(at));
        } else {
            c.targets.extend(values.iter().filter_map(|v| v.as_u64()).map(|u| u as u32));
        }
    }
    if let Some(card) = action.get("choice_card").and_then(|v| v.as_str()) {
        let zone = state["choice"].get("zone").and_then(|v| v.as_str());
        let owner = state["choice"].get("zone_owner").and_then(|v| v.as_u64()).map(|s| s as u8).unwrap_or(you);
        if owner == you && (k == "vm_recover" || zone == Some("discard")) {
            c.discard.push(card.to_string());
        } else if owner == you && zone == Some("hand") {
            c.hand.push(card.to_string());
        } else {
            c.cards.push(card.to_string());
        }
    }
    c.amount = action.get("amount").and_then(|v| v.as_i64());
    if k == "resolve" {
        c.bag = action.get("index").and_then(|v| v.as_i64());
    }
    if k == "vm_branch" || k == "vm_choice_mode" {
        c.mode = action.get("index").and_then(|v| v.as_i64());
    }
    if FREE_KINDS.contains(&k) {
        c.drops = Some(action.get("drops").and_then(|v| v.as_u64()).unwrap_or(0).min(255) as u8);
    }
    c
}

/// Whether the options are one choice under several ids: same label, same claims (two copies of
/// one card in hand to discard).
pub fn same_claims(options: &[Claims]) -> bool {
    options.windows(2).all(|w| {
        let norm = |c: &Claims| {
            let mut c = c.clone();
            c.hand.sort();
            c.discard.sort();
            c.targets.sort();
            c
        };
        norm(&w[0]) == norm(&w[1])
    })
}

/// What an engine move did, seen on a copy of the position it was applied to.
#[derive(Clone, Debug, Default)]
pub struct Observed {
    pub decline: bool,
    /// Permanents it chose ("chosen" events), as referee uids (`None`: one the referee hasn't seen).
    pub chosen: Vec<Option<u32>>,
    /// Permanents that left play.
    pub left: Vec<Option<u32>>,
    pub hand_out: Vec<String>,
    pub discard_out: Vec<String>,
    /// Every card that left our hand or either discard pile.
    pub moved: Vec<String>,
    pub drops: u8,
    /// The position was waiting for a free move's payment (`Pending::Drops`, `Pending::MoveDiscount`).
    pub paying: bool,
    pub ordinal: Option<u16>,
}

fn minus(a: &[String], b: &[String]) -> Vec<String> {
    let mut rest = b.to_vec();
    let mut out = Vec::new();
    for x in a {
        match rest.iter().position(|y| y == x) {
            Some(i) => {
                rest.swap_remove(i);
            }
            None => out.push(x.clone()),
        }
    }
    out
}

fn subset(a: &[String], b: &[String]) -> bool {
    minus(a, b).is_empty()
}

/// Apply `mv` to a copy of `g` (our seat `you`, uids from `live`) and say what it did.
pub fn observe(g: &Game, mv: Move, live: &Live, you: u8) -> (Game, Observed) {
    let chosen_before = g.test_chosen_this_turn();
    let hand_before = hand_names(g, you);
    let discard_before = discard_names(g, you);
    let other_before = discard_names(g, 1 - you);
    let mut after = g.clone();
    after.apply(mv);
    let chosen_after = after.test_chosen_this_turn();
    let chosen = if chosen_after.len() >= chosen_before.len() && chosen_after[..chosen_before.len()] == chosen_before[..] {
        chosen_after[chosen_before.len()..].iter().map(|(slot, _)| live.uid_of(*slot)).collect()
    } else {
        Vec::new()
    };
    let left = (0..MAX_SLOTS as u8)
        .filter(|&s| g.card_in(s).is_some() && after.card_in(s) != g.card_in(s))
        .map(|s| live.uid_of(s))
        .collect();
    let hand_out = minus(&hand_before, &hand_names(&after, you));
    let discard_out = minus(&discard_before, &discard_names(&after, you));
    let mut moved = hand_out.clone();
    moved.extend(discard_out.iter().cloned());
    moved.extend(minus(&other_before, &discard_names(&after, 1 - you)));
    let o = Observed {
        decline: mv == Move::Decline,
        chosen,
        left,
        hand_out,
        discard_out,
        moved,
        drops: g.ink_drops(you).saturating_sub(after.ink_drops(you)),
        paying: g.search_paying(),
        ordinal: match mv {
            Move::Choose(k) => Some(k),
            _ => None,
        },
    };
    (after, o)
}

/// What the engine's moves at one step look like as a whole.
#[derive(Clone, Copy, Debug)]
pub struct Level {
    /// Some move declines: the step is a yes or no (or an optional pick).
    pub declines: bool,
    /// The moves are exactly `Choose(0)`, `Choose(1)`: a two-way branch, which this engine also
    /// uses for a "may" with an alternative (`Choose(0)` does it).
    pub binary: bool,
}

impl Level {
    pub fn of(legal: &[Move]) -> Self {
        Self { declines: legal.contains(&Move::Decline), binary: legal == [Move::Choose(0), Move::Choose(1)] }
    }
}

/// Whether referee option `c` may still be what engine move `o` starts or finishes, at a step
/// shaped like `level`.
pub fn compatible(o: &Observed, c: &Claims, level: Level) -> bool {
    let declines = level.declines;
    if declines {
        if o.decline {
            return c.accept == Some(false);
        }
        if c.accept == Some(false) {
            return false;
        }
    }
    if !o.chosen.is_empty() {
        return !c.targets.is_empty() && o.chosen.iter().all(|u| u.is_some_and(|u| c.targets.contains(&u)));
    }
    if o.paying {
        return c.drops.map_or(true, |d| d == o.drops);
    }
    if !o.hand_out.is_empty() && !c.hand.is_empty() {
        return subset(&o.hand_out, &c.hand);
    }
    if !o.discard_out.is_empty() && !c.discard.is_empty() {
        return subset(&o.discard_out, &c.discard);
    }
    if !c.cards.is_empty() && !o.moved.is_empty() {
        return subset(&c.cards, &o.moved);
    }
    if !o.left.is_empty() && !c.targets.is_empty() && o.hand_out.is_empty() {
        return o.left.iter().all(|u| u.is_some_and(|u| c.targets.contains(&u)));
    }
    if declines {
        return true; // a plain yes at a yes-or-no step
    }
    match (o.ordinal, c.bag, c.mode) {
        (Some(k), Some(b), _) => b == k as i64,
        (Some(k), None, Some(m)) => m == k as i64,
        (Some(k), None, None) if level.binary && c.accept.is_some() => (k == 0) == (c.accept == Some(true)),
        _ => true,
    }
}

/// `o` was told apart by its position alone (a bag order, a mode): nothing else observed.
pub fn ordinal_only(o: &Observed, level: Level) -> bool {
    !level.declines && !o.decline && o.chosen.is_empty() && !o.paying && o.moved.is_empty() && o.left.is_empty()
        && o.ordinal.is_some()
}

/// After a step settled by position, the bag index (or else the mode) is used up.
fn consume_ordinal(c: &mut Claims) {
    if c.bag.is_some() {
        c.bag = None;
    } else {
        c.mode = None;
    }
}

/// The position is waiting for a choice of ours.
pub fn our_choice(g: &Game, you: u8) -> bool {
    g.outcome() == Outcome::Ongoing && !g.is_settled() && g.to_move() == you
}

/// From `g`, the engine steps a reply with claims `c` has already settled: each one the only legal
/// move, or the only one that fits `c` (a bag index or mode, once it has told a step apart, is used
/// up). Returns every position along the way, `g` first, and the moves between them. A caller
/// takes the earliest position that matches what the referee shows next, so steps that belong to
/// the referee's next decision are left untaken.
pub fn chain(g: &Game, live: &Live, c: &Claims, you: u8, limit: usize) -> (Vec<Game>, Vec<Move>) {
    let mut c = c.clone();
    let mut positions = vec![g.clone()];
    let mut moves = Vec::new();
    while moves.len() < limit {
        let cur = positions.last().unwrap();
        if !our_choice(cur, you) {
            break;
        }
        let legal: Vec<Move> = cur.legal().as_slice().to_vec();
        let level = Level::of(&legal);
        let mut fits: Vec<(Move, Game, Observed)> = Vec::new();
        for &mv in &legal {
            let (after, o) = observe(cur, mv, live, you);
            if legal.len() == 1 || compatible(&o, &c, level) {
                fits.push((mv, after, o));
            }
        }
        if fits.len() != 1 {
            break;
        }
        let (mv, after, o) = fits.pop().unwrap();
        if legal.len() > 1 && ordinal_only(&o, level) {
            consume_ordinal(&mut c);
        }
        moves.push(mv);
        positions.push(after);
    }
    (positions, moves)
}

/// How a referee decision maps onto engine steps.
pub enum Projection {
    /// The referee option, and the engine moves taken for it (each one reported to the chooser).
    Paired { option: usize, path: Vec<Move>, levels: usize },
    Fallback { reason: &'static str, detail: String },
}

/// Narrow the referee's `options` (indices into `claims`) down to one by walking engine steps from
/// `live.game`: at a step where the engine moves tell the remaining options apart, `pick` chooses
/// among the moves that fit some option; a step that tells nothing apart is taken when it is the
/// only move. `pick(g, legal)` returns an index into `legal` and is called for every move taken,
/// a lone one included.
pub fn project(
    live: &Live,
    claims: &[Claims],
    mut options: Vec<usize>,
    you: u8,
    revealed: bool,
    limit: usize,
    pick: &mut dyn FnMut(&Game, &[Move]) -> usize,
) -> Projection {
    let mut claims: Vec<Claims> = claims.to_vec();
    let mut g = live.game.clone();
    let mut path = Vec::new();
    for level in 0..limit {
        let rest: Vec<Claims> = options.iter().map(|&i| claims[i].clone()).collect();
        if options.len() == 1 || same_claims(&rest) {
            return Projection::Paired { option: options[0], path, levels: level };
        }
        if !our_choice(&g, you) {
            // "Up to N": the referee lists each amount, this engine applies the whole amount.
            if let Some(option) = largest_amount(&claims, &options) {
                return Projection::Paired { option, path, levels: level };
            }
            return Projection::Fallback {
                reason: "engine finished first",
                detail: format!("{} referee options still open", options.len()),
            };
        }
        let legal: Vec<Move> = g.legal().as_slice().to_vec();
        let lvl = Level::of(&legal);
        let mut moves = Vec::new();
        let mut fits: Vec<Vec<usize>> = Vec::new();
        let mut positions = Vec::new();
        let mut seen = Vec::new();
        for &mv in &legal {
            let (after, o) = observe(&g, mv, live, you);
            let f: Vec<usize> = options.iter().copied().filter(|&i| compatible(&o, &claims[i], lvl)).collect();
            if !f.is_empty() {
                moves.push(mv);
                fits.push(f);
                positions.push(after);
                seen.push(o);
            }
        }
        if moves.is_empty() {
            return Projection::Fallback {
                reason: if revealed { "cards revealed from a hidden zone" } else { "no engine choice fits" },
                detail: format!("{} engine moves, {} referee options", legal.len(), options.len()),
            };
        }
        let informative = fits.iter().any(|f| f.len() < options.len());
        if !informative && moves.len() > 1 {
            return Projection::Fallback {
                reason: if revealed { "cards revealed from a hidden zone" } else { "choice structure differs" },
                detail: format!("{} engine moves fit all {} referee options", moves.len(), options.len()),
            };
        }
        let k = if moves.len() == 1 { 0 } else { pick(&g, &moves) };
        let k = if k < moves.len() { k } else { 0 };
        if moves.len() == 1 {
            pick(&g, &moves);
        }
        options = fits.swap_remove(k);
        g = positions.swap_remove(k);
        path.push(moves[k]);
        if ordinal_only(&seen[k], lvl) {
            for &i in &options {
                consume_ordinal(&mut claims[i]);
            }
        }
    }
    Projection::Fallback { reason: "too many steps", detail: format!("{limit} engine steps") }
}

/// Among `options` that differ only in their amount, the one with the largest.
fn largest_amount(claims: &[Claims], options: &[usize]) -> Option<usize> {
    let plain = |i: usize| Claims { amount: None, label: String::new(), ..claims[i].clone() };
    let first = plain(*options.first()?);
    if options.iter().any(|&i| plain(i) != first || claims[i].amount.is_none()) {
        return None;
    }
    options.iter().copied().max_by_key(|&i| claims[i].amount)
}

/// The engine steps for a free move's payment and extra costs, after the move itself: for the
/// referee `variants` of the move (indices into `claims`). Uses `project` from the position after
/// the move; with a single variant nothing is walked.
pub fn payment(
    after_move: &Live,
    claims: &[Claims],
    variants: Vec<usize>,
    you: u8,
    pick: &mut dyn FnMut(&Game, &[Move]) -> usize,
) -> Projection {
    project(after_move, claims, variants, you, false, 6, pick)
}
