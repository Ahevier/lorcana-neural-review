//! The teacher (Nov 24, 2026; docs/CARDNET.md 9.2, 9.5.1 and 9.7, interface 5): deep searches that label generated
//! practice positions, treated as a fallible teacher. T36 showed why: CardNet's prior for a decisive ability play fell
//! from 18% to 6% in self-play, a 64-simulation search then never tried it, and a 1,024-simulation search found it 72%
//! of the time when it was right. Deep search gives rare plays a useful target, but it can be wrong or unsure, so the
//! teacher guarantees that the candidates are explored, measures its own uncertainty, and is checked against games
//! played to the end by an independent pilot.
//!
//! # A position
//!
//! A position is one side (A or B) of a paired scenario (crate::scenarios `Scenario`: the families of
//! scenarios/families.rs, or any other generator that makes a `Scenario`), the seat `me` to move, and two sets of its
//! moves, X and Y. The candidates are the moves of X and Y that are legal in that position (a move in both sets counts
//! in X). The pilot is either network a search can hold (az::PilotNet: the champion's AzNet, or a CardNet).
//!
//! # The searches (`teach`)
//!
//! S independent searches (`TeacherConfig::seeds`) of N simulations (`sims`). Search r starts from its own re-deal of
//! everything `me` can't see, made as az::AzPilot makes it for that network (`search_root`: the knowledge re-deal,
//! carrying `me`'s knowledge for a CardNet), and orders its moves with its own seed; both come from
//! mix64(seed ^ key ^ (r + 1) x golden), `key` being the position's pair (fnv of the scenario id), so the two sides of a
//! pair share their seeds. The root uses az.rs's opt-in minimum (`Search::run_forced`, `RootForce`): every candidate gets
//! at least M root visits (`min_visits`); the rest of the search is the plain PUCT search (cpuct, fpu; no root noise).
//! N must leave room for the minimum: N >= M x candidates + 1.
//!
//! # What is measured
//!
//! * Each candidate's Q in search r: its mean backed-up value from `me`'s side (w / n, at least M visits). Its value is
//!   the mean of its S Qs and its standard error their sample standard deviation over sqrt(S).
//! * The gap (`reliability`): in search r, d_r = (the best Q among X's candidates) - (the best Q among Y's candidates):
//!   both from the same tree, the same re-deal, so the comparison is paired. gap = mean of d_r, se = sample standard
//!   deviation of d_r / sqrt(S).
//! * The label: `Reliable` if and only if S >= 2 and |gap| > 2 se (a strict inequality: a gap of 0 is never reliable,
//!   and with every d_r equal and nonzero, se = 0 and the label is reliable); the preference is X when gap > 0, Y when
//!   gap < 0. Otherwise `Unsure`. A position where X or Y has no legal candidate has nothing to compare: `OneSided`.
//!   Then `final_label` (added after the first measurement, docs/CARDNET.md 9.2): a position whose |value target| is
//!   above `saturation` (0.9) is `Saturated` (nearly decided: consistent gaps of about 0.02 said little there); a
//!   reliable one whose |gap| is below `min_gap` (0.05) is `SmallGap`; a reliable one whose pruned policy target puts no
//!   more on the preferred set than on the other is `TargetDisagrees` (so the policy is never pushed against the label).
//!   Every label but `Reliable` is a value example only (record origin 3); reliable positions are policy and value
//!   examples (origin 2).
//!
//! # The targets
//!
//! * Policy: the root visits summed over the S searches after removing, in each search, the forced visits a move would
//!   not have earned under PUCT (`prune`, KataGo's policy target pruning, Wu 2019, "Accelerating Self-Play Learning in
//!   Go", section 3.1, adapted to a fixed minimum): c* is the most visited root move (ties: the higher Q, then the first
//!   in the root's order); every other move c with forced visits f_c > 0 (visits the minimum gave it while PUCT would
//!   have chosen another root move) loses visits one at a time, at most f_c, while PUCT with its final value would still
//!   rank it below c*: Q_c + cpuct P_c sqrt(N_root) / (1 + n - 1) < Q_c* + cpuct P_c* sqrt(N_root) / (1 + n_c*), its Q
//!   held at its final value and N_root the root's visits. A move left with one visit or none after losing some is set
//!   to 0 (KataGo prunes children reduced to a single playout). c* and moves never forced keep every visit. So a
//!   candidate PUCT would have kept visiting keeps its visits, and one only the minimum explored falls to what PUCT
//!   would have given it.
//! * Value: the mean over the S searches of the root value of the pruned visits (sum of kept visits x Q over the kept
//!   visits), from `me`'s side: the root value without the forced exploration's pull. The plain root value (forced
//!   visits included) is reported beside it as `searched_value`.
//!
//! A practice record (`practice_record`, crate::cardnet::record format 5) is the position observed from `me`'s side
//! (crate::cardnet::obs `Observer`, on a knowledge re-deal with a fixed seed: the observation reads no card `me` can't
//! see), its legal moves as CardNet reads them, the most visited first (at most az::MAX_RECORDED_MOVES), the policy
//! target as visits, `z` = `root_value` = the value target, `played` = NO_MOVE and origin 2 or 3.
//!
//! # The check (`verify`, docs/CARDNET.md 9.5.1)
//!
//! Agreeing searches show consistency, not correctness, so a fixed sample of positions is played out by an independent
//! pilot, the champion (az::AzPilot with its AzNet on both seats, `VerifyConfig`: 64 simulations, cpuct 0.75, fpu 0.2,
//! the knowledge re-deal, the value mulligan, no noise, the most visited move). Playout r starts from a knowledge
//! re-deal of the position from `me`'s side (the hidden cards drawn as `me` would believe them, carrying `me`'s
//! knowledge), plays the candidate, and lets the champion finish the game; it counts +1 when `me` wins, -1 when `me`
//! loses, 0 for a draw or at the ply limit. Every candidate is played R times, playout r with the same re-deal and the
//! same pilot seeds for every candidate (paired). The teacher's preference is compared with the paired difference of
//! the playouts of the teacher's best X candidate and best Y candidate (by mean Q): they agree when the difference has
//! the gap's sign, disagree when the opposite sign, and tie at 0. A reliable label is contradicted when the playouts
//! disagree and the difference exceeds twice its standard error.
//!
//! # Playout labels (`teach_by_playouts`, docs/CARDNET.md 9.11; planner/COUPLED_LOOP.md 5)
//!
//! For the curriculum's earlier stages (disrupt, keep, ink, dig), whose payoff comes after the opponent's turn or later,
//! beyond a search's horizon, the label comes from outcomes. It is a fallible teacher too: a continuation pilot that
//! can't yet execute a strategy undervalues its setup, so its identity is named on every label (bin cardnet_practice) and
//! its uncertainty is kept.
//!
//! * Every candidate of X and Y (as `teach` lists them) is played out R times (`PlayoutConfig::pilot.playouts`) by the
//!   continuation pilot (`playout_with`: a CardNet or an AzNet on both seats, the match settings, the knowledge re-deal,
//!   the value mulligan, no noise), from a knowledge re-deal of the position from the mover's side, to the end of the game
//!   (+1 won, -1 lost, 0 a draw or the ply limit). Playout r uses the same re-deal and pilot seeds for every candidate
//!   (paired), both sides of a pair the same seeds (`pair_key`), and other seeds than `verify`'s (`PLAYOUT_LABEL_KEY`).
//! * Each candidate's value is its mean result, with its standard error (sample sd / sqrt R). The best candidate of X and
//!   of Y is the one with the highest mean (the first on a tie); d_r is the best X candidate's result in playout r less the
//!   best Y candidate's; gap = mean d_r, se = sample sd of d_r / sqrt R. With several candidates in a set, choosing the
//!   best by mean before measuring the gap biases it towards that set.
//! * The label (`playout_verdict`): `reliability` and then `final_label`, as for the searches: reliable if and only if
//!   R >= 2, |gap| > 2 se, |gap| >= `min_gap`, and |value target| <= `saturation`; otherwise unsure, one-sided, small gap
//!   or saturated (value-only, origin 3). Saturation reads the preferred move's mean result, so a position a move wins
//!   outright is saturated as with the searches.
//! * Policy target: all its mass on the preferred set's candidates, in proportion to softmax(mean / tau) over them
//!   (`PlayoutConfig::tau`, 0.1 by default), as `PLAYOUT_TARGET_VISITS` visits; with no preference (a value-only label,
//!   never a policy example) softmax over every candidate. Moves that aren't candidates get none: the playouts said
//!   nothing about them.
//! * Value target: the mean result of the preferred move (the best candidate of the preferred set; with no preference,
//!   the better of the two sets' best). `searched_value` repeats it, `net_value` is NaN, `evals` 0.
//! * `PlayoutInfo::stable_from`: for a reliable label, the least n (at least 2) from which every label made of the first
//!   m playouts (the same best candidates, m from n to R) is reliable with the final sign and |gap| >= `min_gap`: how many
//!   playouts the label needed.
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Mutex;

use lorcana_engine::{Game, Move, Outcome, Rng};
use serde_json::{json, Value};

use crate::az::{AzConfig, AzNet, AzPilot, MulliganMode, PilotNet, Redeal, RootForce, RootStat, Search, MAX_RECORDED_MOVES};
use crate::cardnet::obs::Observer;
use crate::cardnet::record::{ObsRecord, Origin, NO_MOVE};
use crate::encode::Encoder;
use crate::scenarios::{fnv, legal, Scenario};
use crate::tasks::mix64;

/// The teacher's search settings (module notes).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct TeacherConfig {
    /// Simulations per search (N).
    pub sims: usize,
    /// Independent searches per position (S).
    pub seeds: usize,
    /// Root visits guaranteed to every candidate (M).
    pub min_visits: u32,
    pub cpuct: f32,
    pub fpu: f32,
    /// The base of every search's seed.
    pub seed: u64,
    /// The least |gap| a reliable label needs, in value units: a consistent but smaller gap is `SmallGap` (docs/CARDNET.md
    /// 9.2, after the first measurement: near-decided positions gave consistent gaps of about 0.02).
    pub min_gap: f32,
    /// A position whose |value target| is above this is nearly decided (`Saturated`): its gaps say little.
    pub saturation: f32,
}

impl Default for TeacherConfig {
    /// N 1,024, S 4, M 64 (each candidate at least the match search's 64 simulations), the match settings' cpuct 0.75
    /// and fpu 0.2.
    fn default() -> Self {
        TeacherConfig { sims: 1024, seeds: 4, min_visits: 64, cpuct: 0.75, fpu: 0.2, seed: 20_261_124, min_gap: 0.05, saturation: 0.9 }
    }
}

impl TeacherConfig {
    pub fn to_json(&self) -> Value {
        json!({"sims": self.sims, "seeds": self.seeds, "min_visits": self.min_visits, "cpuct": self.cpuct, "fpu": self.fpu, "seed": self.seed,
               "min_gap": self.min_gap, "saturation": self.saturation, "root_noise": false})
    }
}

/// The teacher's label of a position (module notes).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum Label {
    /// |gap| > 2 se with at least 2 searches: a policy and value example (origin 2).
    Reliable,
    /// Otherwise: teacher unsure, a value example only (origin 3).
    Unsure,
    /// X or Y has no legal move here, so nothing to compare: a value example only (origin 3).
    OneSided,
    /// Consistent (|gap| > 2 se) but smaller than `min_gap`: a value example only (origin 3).
    SmallGap,
    /// |value target| above `saturation`: the position is nearly decided, a value example only (origin 3).
    Saturated,
    /// Reliable, but the pruned policy target puts no more on the preferred set than on the other: a value example only
    /// (origin 3), so the policy is never pushed against the label.
    TargetDisagrees,
}

/// The number of labels (`Label::ALL`).
pub const N_LABELS: usize = 6;

impl Label {
    pub const ALL: [Label; N_LABELS] = [Label::Reliable, Label::Unsure, Label::OneSided, Label::SmallGap, Label::Saturated, Label::TargetDisagrees];

    pub fn name(self) -> &'static str {
        match self {
            Label::Reliable => "reliable",
            Label::Unsure => "unsure",
            Label::OneSided => "one_sided",
            Label::SmallGap => "small_gap",
            Label::Saturated => "saturated",
            Label::TargetDisagrees => "target_disagrees",
        }
    }

    /// The record origin of a position with this label.
    pub fn origin(self) -> Origin {
        match self {
            Label::Reliable => Origin::Practice,
            _ => Origin::PracticeValueOnly,
        }
    }
}

/// One candidate move of a taught position.
#[derive(Clone, Debug)]
pub struct Candidate {
    pub mv: Move,
    /// 0: in X, 1: in Y.
    pub set: usize,
    /// Its index in the position's legal moves.
    pub index: usize,
    /// Its Q in each search, from the mover's side.
    pub q: Vec<f32>,
    /// The mean of `q` and its standard error.
    pub mean: f32,
    pub se: f32,
    /// Its prior, averaged over the searches.
    pub prior: f32,
    /// Its root visits summed over the searches: all of them, those the minimum forced, and those the pruning kept.
    pub visits: u32,
    pub forced: u32,
    pub kept: u32,
}

/// A taught position (`teach`).
#[derive(Clone, Debug)]
pub struct Teaching {
    pub me: u8,
    /// The position's legal moves (`Game::legal` order).
    pub legal: Vec<Move>,
    pub candidates: Vec<Candidate>,
    /// Per search: the best Q of X less the best Q of Y (empty when one-sided).
    pub d: Vec<f32>,
    pub gap: f32,
    pub se: f32,
    pub label: Label,
    /// Per legal move: root visits summed over the searches, as searched.
    pub visits: Vec<u32>,
    /// Per legal move: the policy target, the visits after the pruning, summed over the searches.
    pub target: Vec<u32>,
    /// The value target: the mean over the searches of the pruned visits' root value (mover's side).
    pub value: f32,
    /// The mean over the searches of the root value as searched (forced visits included).
    pub searched_value: f32,
    /// The mean over the searches of the network's value of the root.
    pub net_value: f32,
    /// Network evaluations made.
    pub evals: u64,
    /// Root moves of a search that were not among the position's legal moves (a re-deal changed the mover's moves; 0
    /// expected: a re-deal hides nothing the mover holds).
    pub unmatched: u64,
}

impl Teaching {
    /// The preferred set when the label is reliable: 0 (X) or 1 (Y).
    pub fn preference(&self) -> Option<usize> {
        (self.label == Label::Reliable).then_some(usize::from(self.gap < 0.0))
    }

    /// The policy target's share on the candidates of `set` (0 X, 1 Y), and whether its most visited move (the first in
    /// legal order on a tie) is one of them.
    pub fn target_on(&self, set: usize) -> (f32, bool) {
        let total: u64 = self.target.iter().map(|&v| u64::from(v)).sum();
        let mine: u64 = self.candidates.iter().filter(|c| c.set == set).map(|c| u64::from(self.target[c.index])).sum();
        let top = (0..self.target.len()).fold(0usize, |b, i| if self.target[i] > self.target[b] { i } else { b });
        let top_in = self.candidates.iter().any(|c| c.set == set && c.index == top);
        (if total == 0 { 0.0 } else { mine as f32 / total as f32 }, top_in)
    }

    /// The candidate of `set` (0 X, 1 Y) with the highest mean Q (the first on a tie), if any.
    pub fn best(&self, set: usize) -> Option<usize> {
        let mut best: Option<usize> = None;
        for (i, c) in self.candidates.iter().enumerate() {
            if c.set == set && best.is_none_or(|b| c.mean > self.candidates[b].mean) {
                best = Some(i);
            }
        }
        best
    }

    /// The position's teaching as JSON (moves described at `g`, the position taught).
    pub fn to_json(&self, g: &Game) -> Value {
        let mut order: Vec<usize> = (0..self.legal.len()).collect();
        order.sort_by_key(|&i| (std::cmp::Reverse(self.target[i]), i));
        json!({
            "label": self.label.name(), "gap": self.gap, "se": self.se, "d": self.d,
            "prefers": self.preference().map(|s| ["X", "Y"][s]),
            "value": self.value, "searched_value": self.searched_value, "net_value": self.net_value,
            "candidates": self.candidates.iter().map(|c| json!({"move": g.describe(c.mv), "set": (["X", "Y"][c.set]), "q_mean": c.mean, "q_se": c.se,
                                                                "q": c.q, "prior": c.prior, "visits": c.visits, "forced": c.forced, "kept": c.kept}))
                .collect::<Vec<_>>(),
            "target_top": order.iter().take(5).filter(|&&i| self.target[i] > 0)
                .map(|&i| json!({"move": g.describe(self.legal[i]), "visits": self.target[i], "searched": self.visits[i]})).collect::<Vec<_>>(),
            "legal": self.legal.len(), "evals": self.evals, "unmatched_root_moves": self.unmatched,
        })
    }
}

/// The position a teacher search starts from (module notes): a re-deal of everything `me` can't see, made as
/// az::AzPilot makes it for `net` (`Redeal::for_pilot`): the knowledge re-deal for a CardNet and a version 2 AzNet, its
/// copy carrying `me`'s knowledge when the network reads it (a CardNet, or an encoder with the card evidence block).
pub fn search_root(net: PilotNet, enc: &Encoder, g: &Game, me: u8, rng: &mut Rng) -> Game {
    let card = net.is_card();
    let tracked = card || enc.has_evidence2();
    match Redeal::for_pilot(&net) {
        Redeal::Known if tracked => g.redeal_known_tracked(me, rng),
        Redeal::Known => g.redeal_known(me, rng),
        Redeal::Legacy { keep_looked_at } => {
            let mut c = g.search_redeal_with(me, rng, keep_looked_at, false);
            if tracked {
                c.set_know_tracking(false);
            }
            c
        }
        Redeal::Oracle => {
            let mut c = g.clone();
            if tracked && !card {
                c.set_know_tracking(false);
            }
            c
        }
    }
}

/// KataGo-style policy target pruning of a forced search's root (module notes): the visits each root move keeps, in
/// `moves` order. `root_n` is the root's visits, `cpuct` the search's.
pub fn prune(moves: &[RootStat], root_n: u32, cpuct: f32) -> Vec<u32> {
    let mut kept: Vec<u32> = moves.iter().map(|m| m.n).collect();
    let q = |m: &RootStat| if m.n > 0 { m.w / m.n as f32 } else { 0.0 };
    let mut best: Option<usize> = None;
    for (i, m) in moves.iter().enumerate() {
        if m.n == 0 {
            continue;
        }
        let better = match best {
            None => true,
            Some(b) => m.n > moves[b].n || (m.n == moves[b].n && q(m) > q(&moves[b])),
        };
        if better {
            best = Some(i);
        }
    }
    let Some(b) = best else { return kept };
    let sqrt_n = (root_n.max(1) as f32).sqrt();
    let puct = |prior: f32, q: f32, n: u32| q + cpuct * prior * sqrt_n / (1.0 + n as f32);
    let star = puct(moves[b].prior, q(&moves[b]), moves[b].n);
    for (i, m) in moves.iter().enumerate() {
        if i == b || m.forced == 0 || m.n == 0 {
            continue;
        }
        let qm = q(m);
        let floor = m.n - m.forced.min(m.n);
        let mut n = m.n;
        while n > floor && puct(m.prior, qm, n - 1) < star {
            n -= 1;
        }
        if n < m.n && n <= 1 {
            n = 0;
        }
        kept[i] = n;
    }
    kept
}

/// The gap, its standard error and the label from the per-search differences `d` (module notes); `OneSided` is the
/// caller's (no `d` at all).
pub fn reliability(d: &[f32]) -> (f32, f32, Label) {
    let s = d.len();
    if s == 0 {
        return (0.0, 0.0, Label::OneSided);
    }
    let mean = d.iter().map(|&x| f64::from(x)).sum::<f64>() / s as f64;
    if s < 2 {
        return (mean as f32, f32::INFINITY, Label::Unsure);
    }
    let var = d.iter().map(|&x| (f64::from(x) - mean).powi(2)).sum::<f64>() / (s - 1) as f64;
    let se = (var / s as f64).sqrt();
    let label = if mean.abs() > 2.0 * se { Label::Reliable } else { Label::Unsure };
    (mean as f32, se as f32, label)
}

/// The final label (module notes) from `reliability`'s label, the gap, the value target and the pruned policy target's
/// shares on X and Y: one-sided stays one-sided; a nearly decided position is `Saturated`; an unsure one stays unsure; a
/// reliable one is `SmallGap` below `min_gap`, `TargetDisagrees` when the target's share on the preferred set is not above
/// its share on the other, else reliable.
pub fn final_label(base: Label, gap: f32, value: f32, share_x: f32, share_y: f32, cfg: &TeacherConfig) -> Label {
    if base == Label::OneSided {
        return Label::OneSided;
    }
    if value.abs() > cfg.saturation {
        return Label::Saturated;
    }
    if base != Label::Reliable {
        return base;
    }
    if gap.abs() < cfg.min_gap {
        return Label::SmallGap;
    }
    let (pref, other) = if gap > 0.0 { (share_x, share_y) } else { (share_y, share_x) };
    if pref <= other {
        return Label::TargetDisagrees;
    }
    Label::Reliable
}

fn mean_se(xs: &[f32]) -> (f32, f32) {
    let n = xs.len();
    if n == 0 {
        return (f32::NAN, f32::NAN);
    }
    let mean = xs.iter().map(|&x| f64::from(x)).sum::<f64>() / n as f64;
    if n < 2 {
        return (mean as f32, f32::INFINITY);
    }
    let var = xs.iter().map(|&x| (f64::from(x) - mean).powi(2)).sum::<f64>() / (n - 1) as f64;
    (mean as f32, (var / n as f64).sqrt() as f32)
}

/// Search r's seed for the position keyed `key` (module notes).
fn search_seed(cfg: &TeacherConfig, key: u64, r: usize) -> u64 {
    mix64(cfg.seed ^ key ^ (r as u64 + 1).wrapping_mul(0x9e37_79b9_7f4a_7c15))
}

/// Teaches the position `g` (to move: `me`) with the candidate sets `x` and `y` (module notes). `key` keys its seeds
/// (`pair_key`: both sides of a pair share it).
pub fn teach(g: &Game, me: u8, x: &[Move], y: &[Move], net: PilotNet, enc: &Encoder, cfg: &TeacherConfig, key: u64) -> Teaching {
    let legal = legal(g);
    let mut candidates: Vec<Candidate> = Vec::new();
    for (set, moves) in [x, y].into_iter().enumerate() {
        for m in moves {
            if let Some(index) = legal.iter().position(|l| l == m) {
                if !candidates.iter().any(|c| c.mv == *m) {
                    candidates.push(Candidate { mv: *m, set, index, q: Vec::new(), mean: f32::NAN, se: f32::NAN, prior: 0.0, visits: 0, forced: 0,
                                                kept: 0 });
                }
            }
        }
    }
    let both = candidates.iter().any(|c| c.set == 0) && candidates.iter().any(|c| c.set == 1);
    let force = RootForce { moves: candidates.iter().map(|c| c.mv).collect(), min_visits: cfg.min_visits };
    let az = AzConfig { sims: cfg.sims, cpuct: cfg.cpuct, fpu: cfg.fpu, dirichlet_eps: 0.0, ..AzConfig::default() };
    let (mut visits, mut target) = (vec![0u32; legal.len()], vec![0u32; legal.len()]);
    let (mut d, mut values, mut searched, mut nets) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    let (mut evals, mut unmatched) = (0u64, 0u64);
    for r in 0..cfg.seeds.max(1) {
        let sr = search_seed(cfg, key, r);
        let root = search_root(net, enc, g, me, &mut Rng::new(sr));
        let mut search = Search::with_net(net, enc, az, mix64(sr ^ 0x5eed));
        let res = search.run_forced(&root, cfg.sims, &force);
        evals += search.evals;
        let kept = prune(&res.moves, res.root_n, cfg.cpuct);
        let (mut kw, mut kn) = (0f64, 0u64);
        for (m, &k) in res.moves.iter().zip(&kept) {
            match legal.iter().position(|l| *l == m.mv) {
                Some(i) => {
                    visits[i] += m.n;
                    target[i] += k;
                }
                None => unmatched += 1,
            }
            if k > 0 {
                kw += f64::from(k) * f64::from(m.w / m.n as f32);
                kn += u64::from(k);
            }
        }
        values.push(if kn > 0 { (kw / kn as f64) as f32 } else { res.value });
        searched.push(res.value);
        nets.push(res.net_value);
        let mut best = [f32::NEG_INFINITY; 2];
        for c in candidates.iter_mut() {
            if let Some((m, &k)) = res.moves.iter().zip(&kept).find(|(m, _)| m.mv == c.mv) {
                c.prior += m.prior;
                c.visits += m.n;
                c.forced += m.forced;
                c.kept += k;
                if let Some(q) = m.q() {
                    c.q.push(q);
                    best[c.set] = best[c.set].max(q);
                }
            }
        }
        if both && best[0].is_finite() && best[1].is_finite() {
            d.push(best[0] - best[1]);
        }
    }
    let s = cfg.seeds.max(1) as f32;
    for c in candidates.iter_mut() {
        (c.mean, c.se) = mean_se(&c.q);
        c.prior /= s;
    }
    let (gap, se, base) = if both { reliability(&d) } else { (0.0, 0.0, Label::OneSided) };
    let avg = |v: &[f32]| v.iter().map(|&x| f64::from(x)).sum::<f64>() as f32 / v.len().max(1) as f32;
    let value = avg(&values);
    let total: u64 = target.iter().map(|&v| u64::from(v)).sum();
    let share = |set: usize| -> f32 {
        let mine: u64 = candidates.iter().filter(|c| c.set == set).map(|c| u64::from(target[c.index])).sum();
        if total == 0 { 0.0 } else { mine as f32 / total as f32 }
    };
    let label = final_label(base, gap, value, share(0), share(1), cfg);
    Teaching { me, legal, candidates, d, gap, se, label, visits, target, value, searched_value: avg(&searched), net_value: avg(&nets),
               evals, unmatched }
}

/// The seed key of a pair: both of its sides share it.
pub fn pair_key(sc: &Scenario) -> u64 {
    fnv(&sc.id)
}

/// Teaches side `side` (0 A, 1 B) of the pair `sc`.
pub fn teach_side(sc: &Scenario, side: usize, net: PilotNet, enc: &Encoder, cfg: &TeacherConfig) -> Teaching {
    let g = sc.side(side);
    assert_eq!(g.to_move(), sc.me, "{}: the mover is to move", sc.id);
    teach(g, sc.me, &sc.x, &sc.y, net, enc, cfg, pair_key(sc))
}

/// The game id of a practice record: the pair's key (63 bits) times 2 plus the side, so a trainer's split by pair id
/// (game / 2) keeps both sides of a pair together.
pub fn record_game(sc: &Scenario, side: usize) -> u64 {
    (pair_key(sc) & 0x3fff_ffff_ffff_ffff) * 2 + side as u64
}

/// The re-deal the record's observation is made on (a fixed seed: the observation reads no card the mover can't see).
pub const OBSERVATION_SEED: u64 = 0x1de1_7ca1;

/// The practice record of the teaching `t` of position `g` (module notes): `observer` and `preview` say how the trainee
/// CardNet reads the position and its moves.
pub fn practice_record(t: &Teaching, g: &Game, observer: &Observer, preview: bool, game: u64) -> ObsRecord {
    let seen = g.redeal_known_tracked(t.me, &mut Rng::new(OBSERVATION_SEED));
    let obs = observer.observe(&seen, t.me);
    let mut all = Vec::with_capacity(t.legal.len());
    observer.moves_of(&seen, t.me, &t.legal, preview, &mut all);
    let mut order: Vec<usize> = (0..t.legal.len()).collect();
    order.sort_by_key(|&i| (std::cmp::Reverse(t.target[i]), i));
    order.truncate(MAX_RECORDED_MOVES);
    ObsRecord {
        game,
        ply: 0,
        mover: t.me,
        legal: t.legal.len().min(usize::from(u16::MAX)) as u16,
        root_value: t.value,
        z: t.value,
        played: NO_MOVE,
        origin: t.label.origin(),
        obs,
        moves: order.iter().map(|&i| all[i].1.clone()).collect(),
        visits: order.iter().map(|&i| t.target[i].min(u32::from(u16::MAX)) as u16).collect(),
    }
}

/// harness::balance's rule with the teacher's own network: the mover's lore, the same in A and B, set to the score in
/// harness::BALANCE_LORE at which the network judges the two positions closest to even (the mean of its values of A and
/// B from the mover's side, each on `search_root`'s re-deal with a fixed seed). Returns the lore set.
pub fn balance(sc: &mut Scenario, net: PilotNet, enc: &Encoder) -> i16 {
    let me = sc.me;
    let mut search = Search::with_net(net, enc, AzConfig::default(), 0);
    let mut value = |g: &Game| -> f32 {
        let root = search_root(net, enc, g, me, &mut Rng::new(0xba1a_9ce));
        search.value_of(&root, me)
    };
    let mut best = (f32::INFINITY, sc.a.lore(me));
    for lore in crate::scenarios::harness::BALANCE_LORE {
        let (mut a, mut b) = (sc.a.clone(), sc.b.clone());
        a.test_lore(me, lore);
        b.test_lore(me, lore);
        let v = ((value(&a) + value(&b)) / 2.0).abs();
        if v < best.0 {
            best = (v, lore);
        }
    }
    sc.a.test_lore(me, best.1);
    sc.b.test_lore(me, best.1);
    best.1
}

// ------------------------------------------------------------------ the check
/// The independent pilot's settings for `verify` (module notes): the champion's match settings.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct VerifyConfig {
    /// Playouts per candidate (R).
    pub playouts: usize,
    pub sims: usize,
    pub cpuct: f32,
    pub fpu: f32,
    pub mulligan: MulliganMode,
    /// Moves played after the candidate at most; a game still going then counts 0.
    pub max_plies: usize,
    pub seed: u64,
}

impl Default for VerifyConfig {
    fn default() -> Self {
        VerifyConfig { playouts: 8, sims: 64, cpuct: 0.75, fpu: 0.2, mulligan: MulliganMode::VALUE, max_plies: 3000, seed: 20_261_124 }
    }
}

impl VerifyConfig {
    pub fn to_json(&self) -> Value {
        json!({"playouts": self.playouts, "sims": self.sims, "cpuct": self.cpuct, "fpu": self.fpu, "mulligan": self.mulligan.name(),
               "redeal": "known", "noise": false, "move": "most visited", "max_plies": self.max_plies, "seed": self.seed,
               "start": "a knowledge re-deal of the position from the mover's side, then the candidate, then the champion on both seats to the end"})
    }
}

/// Playout r's seed at the position keyed `key`: the same for every candidate (paired).
pub fn playout_seed(cfg: &VerifyConfig, key: u64, r: usize) -> u64 {
    mix64(cfg.seed ^ key.rotate_left(29) ^ (r as u64 + 1).wrapping_mul(0xd1b5_4a32_d192_ed03))
}

/// One playout (module notes): from a knowledge re-deal of `g` for `me` (seeded `seed`), `mv`, then the champion on
/// both seats to the end. The result for `me` (+1, -1, 0) and the moves played after `mv`.
pub fn playout(g: &Game, me: u8, mv: Move, net: &AzNet, enc: &Encoder, cfg: &VerifyConfig, seed: u64) -> (f32, usize) {
    playout_with(g, me, mv, PilotNet::Az(net), enc, cfg, seed)
}

/// `playout` with either network as the pilot on both seats (`enc`: an AzNet's encoder, or a CardNet's observer's):
/// the playout labels' continuation pilot (module notes, "Playout labels").
pub fn playout_with(g: &Game, me: u8, mv: Move, net: PilotNet, enc: &Encoder, cfg: &VerifyConfig, seed: u64) -> (f32, usize) {
    let mut game = g.redeal_known_tracked(me, &mut Rng::new(seed));
    game.apply(mv);
    let az = AzConfig { sims: cfg.sims, cpuct: cfg.cpuct, fpu: cfg.fpu, dirichlet_eps: 0.0, ..AzConfig::default() };
    let mut pilots = [0u64, 1].map(|s| {
        let mut p = AzPilot::with_net(net, enc, az, mix64(seed ^ (s + 1).wrapping_mul(0x94d0_49bb_1331_11eb)));
        p.mulligan = cfg.mulligan;
        p.redeal = Redeal::Known;
        p
    });
    let mut plies = 0usize;
    while game.outcome() == Outcome::Ongoing && plies < cfg.max_plies {
        let moves = game.legal();
        let moves = moves.as_slice();
        if moves.is_empty() {
            break;
        }
        let who = game.to_move();
        let i = pilots[usize::from(who & 1)].choose(&game, who, moves);
        let m = moves[i.min(moves.len() - 1)];
        game.apply(m);
        plies += 1;
    }
    let result = match game.outcome() {
        Outcome::Win(w) if w == me => 1.0,
        Outcome::Win(_) => -1.0,
        _ => 0.0,
    };
    (result, plies)
}

/// The check of one taught position (module notes).
#[derive(Clone, Debug)]
pub struct Verification {
    /// Per candidate (in `Teaching::candidates` order), per playout: the result for the mover.
    pub results: Vec<Vec<f32>>,
    /// Moves played over all playouts.
    pub plies: u64,
    /// The teacher's best X and best Y candidates (indexes into `Teaching::candidates`).
    pub x: usize,
    pub y: usize,
    /// The mean over playouts of (x's result - y's result), and its standard error.
    pub diff: f32,
    pub diff_se: f32,
    /// The playouts' sign agrees with the teacher's gap (None: a tie, or a gap of 0).
    pub agree: Option<bool>,
    /// The label was reliable and the playouts disagree by more than twice their standard error.
    pub contradicts: bool,
}

impl Verification {
    pub fn to_json(&self, t: &Teaching, g: &Game) -> Value {
        json!({"x": g.describe(t.candidates[self.x].mv), "y": g.describe(t.candidates[self.y].mv), "diff": self.diff, "diff_se": self.diff_se,
               "agree": self.agree, "contradicts": self.contradicts, "plies": self.plies,
               "results": t.candidates.iter().zip(&self.results).map(|(c, r)| json!({"move": g.describe(c.mv), "set": (["X", "Y"][c.set]),
                                                                                      "mean": mean_se(r).0, "results": r}))
                   .collect::<Vec<_>>()})
    }
}

/// Plays out every candidate of `t` (taught at `g`) `cfg.playouts` times with the champion `net` (module notes), on
/// `threads` threads. None when the position has nothing to compare (one-sided).
pub fn verify(g: &Game, t: &Teaching, net: &AzNet, enc: &Encoder, cfg: &VerifyConfig, key: u64, threads: usize) -> Option<Verification> {
    let (x, y) = (t.best(0)?, t.best(1)?);
    let r = cfg.playouts.max(1);
    let jobs: Vec<(usize, usize)> = (0..t.candidates.len()).flat_map(|c| (0..r).map(move |k| (c, k))).collect();
    let out = parallel(jobs.len(), threads, |j| {
        let (c, k) = jobs[j];
        playout(g, t.me, t.candidates[c].mv, net, enc, cfg, playout_seed(cfg, key, k))
    });
    let mut results = vec![vec![0f32; r]; t.candidates.len()];
    let mut plies = 0u64;
    for (&(c, k), &(res, n)) in jobs.iter().zip(&out) {
        results[c][k] = res;
        plies += n as u64;
    }
    let diffs: Vec<f32> = (0..r).map(|k| results[x][k] - results[y][k]).collect();
    let (diff, diff_se) = mean_se(&diffs);
    let diff_se = if diff_se.is_finite() { diff_se } else { f32::INFINITY };
    let agree = if diff == 0.0 || t.gap == 0.0 { None } else { Some((diff > 0.0) == (t.gap > 0.0)) };
    let contradicts = t.label == Label::Reliable && agree == Some(false) && diff.abs() > 2.0 * diff_se;
    Some(Verification { results, plies, x, y, diff, diff_se, agree, contradicts })
}

// ------------------------------------------------------------------ playout labels
/// The playout label's settings (module notes, "Playout labels"): every candidate played out `pilot.playouts` (R) times
/// by the continuation pilot with `pilot`'s settings (`playout_with`), the label's thresholds, and the policy target's
/// temperature.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct PlayoutConfig {
    pub pilot: VerifyConfig,
    /// The least |gap| a reliable label needs (value units: a difference of mean results on the [-1, 1] scale).
    pub min_gap: f32,
    /// A position whose |value target| is above this is `Saturated`.
    pub saturation: f32,
    /// The policy target's temperature: mass on the preferred set's candidates in proportion to exp(mean / tau).
    pub tau: f32,
}

impl Default for PlayoutConfig {
    /// R 64, the continuation pilot at the match settings (64 simulations, cpuct 0.75, fpu 0.2, the knowledge re-deal,
    /// the value mulligan), the search labels' min_gap and saturation, tau 0.1.
    fn default() -> Self {
        PlayoutConfig { pilot: VerifyConfig { playouts: 64, ..VerifyConfig::default() }, min_gap: 0.05, saturation: 0.9, tau: 0.1 }
    }
}

impl PlayoutConfig {
    pub fn to_json(&self) -> Value {
        json!({"playouts": self.pilot.playouts, "sims": self.pilot.sims, "cpuct": self.pilot.cpuct, "fpu": self.pilot.fpu,
               "mulligan": self.pilot.mulligan.name(), "redeal": "known", "noise": false, "move": "most visited", "max_plies": self.pilot.max_plies,
               "seed": self.pilot.seed, "min_gap": self.min_gap, "saturation": self.saturation, "tau": self.tau,
               "target_visits": PLAYOUT_TARGET_VISITS,
               "start": "a knowledge re-deal of the position from the mover's side, then the candidate, then the continuation pilot on both seats to the end"})
    }
}

/// The visits a playout label's policy target shares out (rounded).
pub const PLAYOUT_TARGET_VISITS: u32 = 1000;

/// Mixed into a position's key for its playout labels' seeds, so they differ from `verify`'s playouts of it.
pub const PLAYOUT_LABEL_KEY: u64 = 0x706c_6179_6f75_7473;

/// A playout label computed from its candidates' results (`playout_verdict`, module notes).
#[derive(Clone, Debug, PartialEq)]
pub struct PlayoutVerdict {
    /// Per candidate: the mean result and its standard error.
    pub means: Vec<f32>,
    pub ses: Vec<f32>,
    /// The best candidate of X and of Y by mean result (the first on a tie).
    pub best: [Option<usize>; 2],
    /// Per playout: the best X candidate's result less the best Y candidate's (empty when one-sided).
    pub d: Vec<f32>,
    pub gap: f32,
    pub se: f32,
    /// `reliability`'s label, and the final one (`final_label`).
    pub base: Label,
    pub label: Label,
    /// The value target: the mean result of the preferred move.
    pub value: f32,
    /// Per candidate: its share of the policy target.
    pub shares: Vec<f64>,
    /// A reliable label: the least n (at least 2) from which the label made of the first m playouts is reliable with the
    /// final sign and |gap| >= min_gap for every m from n to R. None otherwise.
    pub stable_from: Option<usize>,
}

/// The playout label (module notes, "Playout labels") from `results` (per candidate, per playout: the mover's result,
/// playout r paired across the candidates) and `sets` (per candidate: 0 X, 1 Y).
pub fn playout_verdict(results: &[Vec<f32>], sets: &[usize], cfg: &PlayoutConfig) -> PlayoutVerdict {
    let n = results.len();
    let stats: Vec<(f32, f32)> = results.iter().map(|r| mean_se(r)).collect();
    let best = |set: usize| -> Option<usize> {
        let mut b: Option<usize> = None;
        for c in 0..n {
            if sets[c] == set && b.is_none_or(|k| stats[c].0 > stats[k].0) {
                b = Some(c);
            }
        }
        b
    };
    let (bx, by) = (best(0), best(1));
    let d: Vec<f32> = match (bx, by) {
        (Some(x), Some(y)) => results[x].iter().zip(&results[y]).map(|(a, b)| a - b).collect(),
        _ => Vec::new(),
    };
    let (gap, se, base) = if bx.is_some() && by.is_some() { reliability(&d) } else { (0.0, 0.0, Label::OneSided) };
    let pref = (base == Label::Reliable).then_some(usize::from(gap < 0.0));
    // the preferred move: the best of the preferred set; without a preference, the better of the two sets' best
    let top = match (pref, bx, by) {
        (Some(0), x, _) => x,
        (Some(_), _, y) => y,
        (None, Some(x), Some(y)) => Some(if stats[y].0 > stats[x].0 { y } else { x }),
        (None, x, y) => x.or(y),
    };
    let value = top.map_or(0.0, |c| stats[c].0);
    // the policy target: softmax(mean / tau) over the preferred set's candidates (no preference: every candidate)
    let pool: Vec<usize> = (0..n).filter(|&c| pref.is_none_or(|p| sets[c] == p)).collect();
    let mx = pool.iter().map(|&c| f64::from(stats[c].0)).fold(f64::NEG_INFINITY, f64::max);
    let tau = f64::from(cfg.tau.max(1e-6));
    let mut shares = vec![0f64; n];
    for &c in &pool {
        shares[c] = ((f64::from(stats[c].0) - mx) / tau).exp();
    }
    let total: f64 = shares.iter().sum();
    if total > 0.0 {
        shares.iter_mut().for_each(|x| *x /= total);
    }
    let on = |set: usize| (0..n).filter(|&c| sets[c] == set).map(|c| shares[c]).sum::<f64>() as f32;
    let tc = TeacherConfig { min_gap: cfg.min_gap, saturation: cfg.saturation, ..TeacherConfig::default() };
    let label = final_label(base, gap, value, on(0), on(1), &tc);
    let stable_from = (label == Label::Reliable).then(|| {
        let ok = |m: usize| {
            let (g, _, l) = reliability(&d[..m]);
            l == Label::Reliable && (g > 0.0) == (gap > 0.0) && g.abs() >= cfg.min_gap
        };
        let mut from = d.len();
        while from > 2 && ok(from - 1) {
            from -= 1;
        }
        from
    });
    PlayoutVerdict { means: stats.iter().map(|s| s.0).collect(), ses: stats.iter().map(|s| s.1).collect(), best: [bx, by], d, gap, se, base, label,
                     value, shares, stable_from }
}

/// What a playout label adds to its `Teaching`: the playouts per candidate, the moves played over all of them, the best
/// candidates and `stable_from`.
#[derive(Clone, Debug)]
pub struct PlayoutInfo {
    pub playouts: usize,
    pub plies: u64,
    pub best: [Option<usize>; 2],
    pub stable_from: Option<usize>,
}

impl PlayoutInfo {
    pub fn to_json(&self) -> Value {
        json!({"playouts": self.playouts, "plies": self.plies, "stable_from": self.stable_from})
    }
}

/// Labels the position `g` (to move: `me`) with the candidate sets `x` and `y` by playouts (module notes, "Playout
/// labels"): every candidate played out `cfg.pilot.playouts` times by `pilot` on both seats, playout r with the same
/// seeds for every candidate (`playout_seed` of `key` ^ `PLAYOUT_LABEL_KEY`), on `threads` threads. The `Teaching` holds
/// the results as each candidate's `q`, the per-playout differences as `d`, the playouts per candidate as its visits,
/// the policy target, and the value target (also `searched_value`); `net_value` is NaN and `evals` 0 (no search).
#[allow(clippy::too_many_arguments)]
pub fn teach_by_playouts(g: &Game, me: u8, x: &[Move], y: &[Move], pilot: PilotNet, enc: &Encoder, cfg: &PlayoutConfig, key: u64, threads: usize)
                         -> (Teaching, PlayoutInfo) {
    let legal = legal(g);
    let mut candidates: Vec<Candidate> = Vec::new();
    for (set, moves) in [x, y].into_iter().enumerate() {
        for m in moves {
            if let Some(index) = legal.iter().position(|l| l == m) {
                if !candidates.iter().any(|c| c.mv == *m) {
                    candidates.push(Candidate { mv: *m, set, index, q: Vec::new(), mean: f32::NAN, se: f32::NAN, prior: 0.0, visits: 0, forced: 0,
                                                kept: 0 });
                }
            }
        }
    }
    let r = cfg.pilot.playouts.max(1);
    let jobs: Vec<(usize, usize)> = (0..candidates.len()).flat_map(|c| (0..r).map(move |k| (c, k))).collect();
    let out = parallel(jobs.len(), threads, |j| {
        let (c, k) = jobs[j];
        playout_with(g, me, candidates[c].mv, pilot, enc, &cfg.pilot, playout_seed(&cfg.pilot, key ^ PLAYOUT_LABEL_KEY, k))
    });
    let mut results = vec![vec![0f32; r]; candidates.len()];
    let mut plies = 0u64;
    for (&(c, k), &(res, n)) in jobs.iter().zip(&out) {
        results[c][k] = res;
        plies += n as u64;
    }
    let sets: Vec<usize> = candidates.iter().map(|c| c.set).collect();
    let v = playout_verdict(&results, &sets, cfg);
    let (mut visits, mut target) = (vec![0u32; legal.len()], vec![0u32; legal.len()]);
    for (c, cand) in candidates.iter_mut().enumerate() {
        cand.q = results[c].clone();
        (cand.mean, cand.se) = (v.means[c], v.ses[c]);
        cand.visits = r as u32;
        cand.kept = (v.shares[c] * f64::from(PLAYOUT_TARGET_VISITS)).round() as u32;
        visits[cand.index] = cand.visits;
        target[cand.index] = cand.kept;
    }
    let t = Teaching { me, legal, candidates, d: v.d.clone(), gap: v.gap, se: v.se, label: v.label, visits, target, value: v.value,
                       searched_value: v.value, net_value: f32::NAN, evals: 0, unmatched: 0 };
    (t, PlayoutInfo { playouts: r, plies, best: v.best, stable_from: v.stable_from })
}

/// Labels side `side` (0 A, 1 B) of the pair `sc` by playouts; both sides share the seeds (`pair_key`).
pub fn teach_side_by_playouts(sc: &Scenario, side: usize, pilot: PilotNet, enc: &Encoder, cfg: &PlayoutConfig, threads: usize)
                              -> (Teaching, PlayoutInfo) {
    let g = sc.side(side);
    assert_eq!(g.to_move(), sc.me, "{}: the mover is to move", sc.id);
    teach_by_playouts(g, sc.me, &sc.x, &sc.y, pilot, enc, cfg, pair_key(sc), threads)
}

/// `f(i)` for every i < n on `threads` threads, the results in order.
pub fn parallel<T: Send, F: Fn(usize) -> T + Sync>(n: usize, threads: usize, f: F) -> Vec<T> {
    let next = AtomicUsize::new(0);
    let out: Mutex<Vec<(usize, T)>> = Mutex::new(Vec::with_capacity(n));
    std::thread::scope(|s| {
        for _ in 0..threads.max(1).min(n.max(1)) {
            s.spawn(|| loop {
                let i = next.fetch_add(1, Ordering::Relaxed);
                if i >= n {
                    break;
                }
                let r = f(i);
                out.lock().expect("results").push((i, r));
            });
        }
    });
    let mut v = out.into_inner().expect("results");
    v.sort_by_key(|x| x.0);
    v.into_iter().map(|x| x.1).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use lorcana_engine::How;

    fn stat(k: u8, prior: f32, n: u32, q: f32, forced: u32) -> RootStat {
        RootStat { mv: Move::Play { hand: k, how: How::Cast { exerted: false } }, prior, n, w: q * n as f32, forced }
    }

    #[test]
    fn the_label_needs_a_gap_beyond_twice_its_standard_error() {
        // gap 0.1, se of [0.08, 0.12, 0.1, 0.1] = 0.0082: reliable
        let (gap, se, l) = reliability(&[0.08, 0.12, 0.1, 0.1]);
        assert!((gap - 0.1).abs() < 1e-6 && se > 0.0 && se < 0.05);
        assert_eq!(l, Label::Reliable);
        // the same gap with noise: [0.3, -0.1, 0.25, -0.05], sd sqrt(0.125 / 3), se 0.1021: |0.1| <= 0.204, unsure
        let (gap, se, l) = reliability(&[0.3, -0.1, 0.25, -0.05]);
        assert!((gap - 0.1).abs() < 1e-6 && (se - 0.10206).abs() < 1e-4, "{gap} {se}");
        assert_eq!(l, Label::Unsure);
        // a negative gap is reliable too (the preference is Y)
        assert_eq!(reliability(&[-0.2, -0.21, -0.19]).2, Label::Reliable);
        // every search the same nonzero difference: se 0, reliable; all zero: unsure
        assert_eq!(reliability(&[0.05, 0.05]).2, Label::Reliable);
        assert_eq!(reliability(&[0.0, 0.0, 0.0]).2, Label::Unsure);
        // one search can't measure its own error
        assert_eq!(reliability(&[0.9]).2, Label::Unsure);
        assert_eq!(reliability(&[]).2, Label::OneSided);
        // the final label's filters, in order
        let c = TeacherConfig::default();
        assert_eq!(final_label(Label::OneSided, 0.0, 0.95, 0.0, 0.0, &c), Label::OneSided);
        assert_eq!(final_label(Label::Reliable, 0.3, 0.95, 0.9, 0.1, &c), Label::Saturated);
        assert_eq!(final_label(Label::Unsure, 0.3, 0.2, 0.9, 0.1, &c), Label::Unsure);
        assert_eq!(final_label(Label::Reliable, 0.02, 0.2, 0.9, 0.1, &c), Label::SmallGap);
        assert_eq!(final_label(Label::Reliable, 0.3, 0.2, 0.1, 0.9, &c), Label::TargetDisagrees);
        assert_eq!(final_label(Label::Reliable, -0.3, 0.2, 0.1, 0.9, &c), Label::Reliable);
        assert_eq!(final_label(Label::Reliable, 0.3, -0.5, 0.6, 0.4, &c), Label::Reliable);
        assert_eq!(final_label(Label::Reliable, 0.3, 0.2, 0.5, 0.5, &c), Label::TargetDisagrees);
    }

    #[test]
    fn pruning_removes_only_unearned_forced_visits() {
        let puct = |root_n: u32, p: f32, q: f32, n: u32| q + 0.75 * p * (root_n as f32).sqrt() / (1.0 + n as f32);
        // c* = move 0 (600 visits, Q 0.3; PUCT 0.3 + 0.75 x 0.5 x 32 / 601 = 0.31997).
        // Move 1: a low prior and a bad Q, 64 visits all forced: PUCT would have given it none, it falls to 0.
        // Move 2: forced 10 of its 300, Q 0.31: PUCT(2; n - 1) = 0.31 + 7.2 / n stays above c*'s for every n <= 300, so
        //   PUCT wanted each of those visits: it keeps 300.
        // Move 3: forced 10 of its 300, Q 0.29: still below c* at 290 visits (0.29 + 7.2 / 290 = 0.3148), so all 10 go.
        // Move 4: never forced: untouched.
        let moves = vec![stat(0, 0.5, 600, 0.3, 0), stat(1, 0.02, 64, -0.6, 64), stat(2, 0.3, 300, 0.31, 10), stat(3, 0.3, 300, 0.29, 10),
                         stat(4, 0.18, 59, 0.1, 0)];
        assert_eq!(prune(&moves, 1024, 0.75), vec![600, 0, 300, 290, 59]);
        // A forced move with a fair Q keeps the visits PUCT would have given it: c* (0.6, 800 visits, Q 0.2) has PUCT
        // 0.21652 at 865 root visits; move 1 (0.05, Q 0.15) ranks below it from n = 16 on (0.15 + 1.1029 / 17 = 0.21488)
        // and above it at 15 (0.21893): of its 64 visits (60 forced) it keeps 16.
        let moves = vec![stat(0, 0.6, 800, 0.2, 0), stat(1, 0.05, 64, 0.15, 60)];
        let kept = prune(&moves, 865, 0.75);
        assert_eq!(kept, vec![800, 16]);
        let star = puct(865, 0.6, 0.2, 800);
        assert!(puct(865, 0.05, 0.15, 16) < star && puct(865, 0.05, 0.15, 15) >= star);
        // The same move with only 40 of its visits forced can't go below 24.
        let moves = vec![stat(0, 0.6, 800, 0.2, 0), stat(1, 0.05, 64, 0.15, 40)];
        assert_eq!(prune(&moves, 865, 0.75), vec![800, 24]);
        // Reduced to one visit: pruned outright (KataGo).
        let moves = vec![stat(0, 0.6, 800, 0.2, 0), stat(1, 0.001, 5, 0.1, 4)];
        assert_eq!(prune(&moves, 806, 0.75), vec![800, 0]);
        // Nothing forced: nothing pruned.
        let moves = vec![stat(0, 0.6, 500, 0.2, 0), stat(1, 0.4, 300, 0.1, 0)];
        assert_eq!(prune(&moves, 801, 0.75), vec![500, 300]);
    }

    #[test]
    fn pruning_keeps_the_most_visited_move_even_when_forced() {
        let moves = vec![stat(0, 0.01, 700, 0.5, 64), stat(1, 0.99, 300, -0.2, 0)];
        let kept = prune(&moves, 1001, 0.75);
        assert_eq!(kept, vec![700, 300]);
    }
}
