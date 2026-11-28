//! Running a pilot on the scenarios (scenarios.rs module notes).
//!
//! A pilot is anything that implements `Pilot`: at a position, for the seat to move and its legal moves, it gives the
//! move it chooses, its value of the position and its policy over the legal moves. The champion's AZ pilot is
//! `AzScenarioPilot`; CardNet plugs in by implementing the same trait (and `inputs`, what its learned evaluator reads,
//! for the identical-inputs check).
//!
//! # What is measured, per pair
//!
//! On each side (A and B), over `seeds` runs of a stochastic pilot (the same seeds on both sides):
//! * `pref` = the policy's mass on X less its mass on Y (moves illegal on that side have no mass);
//! * `in_x` = how often the chosen move is in X.
//!
//! `shift` = pref on the X side less pref on the other side: the pilot's preference moved in the expected direction
//! when it is positive. `decision` = in_x on the X side less in_x on the other side: its choices did, when positive.
//! `same_position` / `same_inputs`: the pilot's evaluator reads bit-identical numbers for the two positions (the
//! position alone / the position and the features of every move of X and Y). A pair the evaluator cannot tell apart
//! can still be decided differently by a search, which plays the real rules forward.
//!
//! # The reference
//!
//! `reference` judges each pair with a strong search used as a diagnostic, never as a pilot: the champion network with
//! many simulations, on the engine's oracle (no re-deal: every card where it really is), or for a pair whose positions
//! hold the same cards and differ only in what the mover knows, on the knowledge re-deal averaged over re-deals. Every
//! move of X and Y is made, and the position after it is searched; a set's value is its best move's. A pair is kept
//! when the reference prefers X on the X side, prefers Y on the other side for a flip pair, and the difference of the
//! two preferences exceeds the margin.
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Mutex;

use lorcana_engine::{Game, Move, Outcome, Rng};
use serde_json::{json, Value};

use super::*;
use crate::az::{move_codes, move_dim, move_features, AzConfig, AzNet, Redeal, Scratch, Search};
use crate::encode::Encoder;
use crate::tasks::mix64;

/// One decision of a pilot.
#[derive(Clone, Debug)]
pub struct Decision {
    /// Index into the legal moves.
    pub chosen: usize,
    /// The pilot's value of the position, from the mover's side, in [-1, 1].
    pub value: f32,
    /// One probability per legal move (a search's visit shares, a network's softmax).
    pub policy: Vec<f32>,
}

/// What a pilot's learned evaluator reads at a decision: the position's numbers and, for each asked move, its
/// numbers (empty for a move that isn't legal there).
#[derive(Clone, Debug, PartialEq)]
pub struct Inputs {
    pub position: Vec<f32>,
    pub moves: Vec<Vec<f32>>,
}

/// A pilot the suite can run. CardNet implements this.
pub trait Pilot {
    fn name(&self) -> String;
    /// One decision at `g` for `me` among `legal` (`g.legal()`); `seed` makes a stochastic pilot reproducible.
    fn decide(&mut self, g: &Game, me: u8, legal: &[Move], seed: u64) -> Decision;
    /// What the learned evaluator reads at this decision for the position and for each of `moves` (see `Inputs`).
    /// None when the pilot can't say (then the identical-inputs share is not reported).
    fn inputs(&self, _g: &Game, _me: u8, _legal: &[Move], _moves: &[Move]) -> Option<Inputs> {
        None
    }
    /// Draws anything at random (then it is run with several seeds).
    fn stochastic(&self) -> bool {
        true
    }
}

/// The champion's pilot (az::AzPilot's decision, made visible): a re-deal of what the mover can't see (`redeal`), then
/// `cfg.sims` PUCT simulations, the most visited move (ties at random), the visit shares as its policy and the root's
/// mean value. With `cfg.sims` 0, the network alone: its softmax policy, its value, its highest logit.
pub struct AzScenarioPilot<'a> {
    pub net: &'a AzNet,
    pub enc: &'a Encoder,
    pub cfg: AzConfig,
    pub redeal: Redeal,
    pub label: String,
}

impl<'a> AzScenarioPilot<'a> {
    pub fn new(net: &'a AzNet, enc: &'a Encoder, cfg: AzConfig, label: &str) -> Self {
        AzScenarioPilot { net, enc, cfg, redeal: Redeal::for_net(net), label: label.to_string() }
    }

    /// The position the search starts from, as az::AzPilot makes it.
    fn root(&self, g: &Game, me: u8, rng: &mut Rng) -> Game {
        let tracked = self.enc.has_evidence2();
        match self.redeal {
            Redeal::Known if tracked => g.redeal_known_tracked(me, rng),
            Redeal::Known => g.redeal_known(me, rng),
            Redeal::Oracle => {
                let mut c = g.clone();
                if tracked {
                    c.set_know_tracking(false);
                }
                c
            }
            Redeal::Legacy { keep_looked_at } => {
                let mut c = g.search_redeal_with(me, rng, keep_looked_at, false);
                if tracked {
                    c.set_know_tracking(false);
                }
                c
            }
        }
    }
}

fn softmax(logits: &[f32]) -> Vec<f32> {
    let top = logits.iter().cloned().fold(f32::NEG_INFINITY, f32::max);
    let e: Vec<f32> = logits.iter().map(|l| (l - top).exp()).collect();
    let s: f32 = e.iter().sum();
    e.iter().map(|x| x / s).collect()
}

impl Pilot for AzScenarioPilot<'_> {
    fn name(&self) -> String {
        self.label.clone()
    }

    fn decide(&mut self, g: &Game, me: u8, legal: &[Move], seed: u64) -> Decision {
        let mut rng = Rng::new(mix64(seed));
        let root = self.root(g, me, &mut rng);
        if self.cfg.sims == 0 {
            let mut x = vec![0f32; self.enc.dim()];
            self.enc.position(&root, me, &mut x);
            let mut codes = Vec::new();
            move_codes(&root, me, self.enc, legal, self.net.moves(), &mut codes);
            let (mut s, mut logits) = (Scratch::default(), Vec::new());
            let value = self.net.eval(&x, &codes, &mut s, &mut logits);
            let policy = softmax(&logits);
            let chosen = (0..legal.len()).fold(0, |b, i| if logits[i] > logits[b] { i } else { b });
            return Decision { chosen, value, policy };
        }
        let mut search = Search::new(self.net, self.enc, self.cfg, mix64(seed ^ 0x6a09_e667_f3bc_c909));
        let res = search.run_sims(&root, None, self.cfg.sims);
        let visits: Vec<u32> = legal.iter().map(|m| res.visits.iter().find(|(v, _)| v == m).map_or(0, |(_, n)| *n)).collect();
        let total: u32 = visits.iter().sum();
        let policy: Vec<f32> = if total == 0 {
            vec![1.0 / legal.len() as f32; legal.len()]
        } else {
            visits.iter().map(|&n| n as f32 / total as f32).collect()
        };
        let top = *visits.iter().max().unwrap_or(&0);
        let tied: Vec<usize> = (0..legal.len()).filter(|&i| visits[i] == top).collect();
        let chosen = tied[rng.gen_index(tied.len())];
        Decision { chosen, value: res.value, policy }
    }

    fn inputs(&self, g: &Game, me: u8, legal: &[Move], moves: &[Move]) -> Option<Inputs> {
        // a fixed re-deal: the encoder reads no card the mover can't see (the re-deal changes none it reads)
        let mut rng = Rng::new(0x1de1_7ca1);
        let root = self.root(g, me, &mut rng);
        let mut x = vec![0f32; self.enc.dim()];
        self.enc.position(&root, me, &mut x);
        let mut codes = Vec::new();
        move_codes(&root, me, self.enc, legal, self.net.moves(), &mut codes);
        let md = move_dim(self.enc.card_dim(), self.net.moves());
        let feats = moves
            .iter()
            .map(|m| match legal.iter().position(|l| l == m) {
                Some(i) => {
                    let mut f = vec![0f32; md];
                    move_features(&codes[i], self.enc, self.net.moves(), &mut f);
                    f
                }
                None => Vec::new(),
            })
            .collect();
        Some(Inputs { position: x, moves: feats })
    }

    fn stochastic(&self) -> bool {
        // every decision starts from a re-deal (and the deck-aware library block reads the re-dealt deck, which mixes the
        // mover's deck with its inkwell cards it never saw), and the search orders moves at random
        true
    }
}

/// A CardNet pilot for the suite (docs/CARDNET.md section 6): the same search as `AzScenarioPilot` at the match
/// settings, on the knowledge-tracked re-deal CardNet always searches (`Game::redeal_known_tracked`), or (0
/// simulations) the network alone.
pub struct CardScenarioPilot<'a> {
    pub pilot: &'a crate::cardnet_pilot::CardNetPilot<'a>,
    pub cfg: AzConfig,
    pub label: String,
}

impl<'a> CardScenarioPilot<'a> {
    pub fn new(pilot: &'a crate::cardnet_pilot::CardNetPilot<'a>, cfg: AzConfig, label: &str) -> Self {
        CardScenarioPilot { pilot, cfg, label: label.to_string() }
    }
}

/// An observation as numbers, for the suite's identical-inputs share only (equal numbers iff equal observations).
fn obs_numbers(o: &crate::cardnet::Obs) -> Vec<f32> {
    let mut v: Vec<f32> = o.scalars.clone();
    v.push(o.entities.len() as f32);
    for e in &o.entities {
        v.extend([f32::from(e.card), f32::from(u8::from(e.mine)), f32::from(e.at), e.under.len() as f32]);
        v.extend(e.under.iter().map(|&c| f32::from(c)));
        v.extend_from_slice(&e.dyn_);
    }
    for z in &o.zones {
        v.push(z.len() as f32);
        v.extend(z.iter().map(|&c| f32::from(c)));
    }
    v.push(o.known.len() as f32);
    for k in &o.known {
        v.extend([f32::from(k.card), f32::from(u8::from(k.mine)), f32::from(k.zones), f32::from(k.position), f32::from(k.entity)]);
    }
    let pend = |v: &mut Vec<f32>, x: &crate::cardnet::Pending| {
        v.extend([f32::from(x.card), f32::from(x.ability), f32::from(u8::from(x.mine)), f32::from(x.source), f32::from(x.subject),
                  f32::from(x.subject_entity), f32::from(x.keyword)]);
    };
    v.push(o.pending.len() as f32);
    for x in &o.pending {
        pend(&mut v, x);
    }
    match &o.resolving {
        Some(x) => {
            v.push(1.0);
            pend(&mut v, x);
        }
        None => v.push(0.0),
    }
    v.push(o.picked.len() as f32);
    for p in &o.picked {
        v.extend([f32::from(p.order), f32::from(p.role), f32::from(p.card), f32::from(p.entity)]);
    }
    v
}

fn move_numbers(m: &crate::cardnet::MoveObs) -> Vec<f32> {
    let mut v = vec![f32::from(m.kind)];
    v.extend(m.cards.iter().map(|&c| f32::from(c)));
    v.extend([f32::from(m.actor), f32::from(m.target)]);
    v.extend_from_slice(&m.nums);
    v
}

impl Pilot for CardScenarioPilot<'_> {
    fn name(&self) -> String {
        self.label.clone()
    }

    fn decide(&mut self, g: &Game, me: u8, legal: &[Move], seed: u64) -> Decision {
        let mut rng = Rng::new(mix64(seed));
        let root = g.redeal_known_tracked(me, &mut rng);
        if self.cfg.sims == 0 {
            let mut w = crate::cardnet_pilot::CardWork::new();
            let mut logits = Vec::new();
            let value = self.pilot.evaluate(&root, me, Some(legal), &mut w, &mut logits);
            let policy = softmax(&logits);
            let chosen = (0..legal.len()).fold(0, |b, i| if logits[i] > logits[b] { i } else { b });
            return Decision { chosen, value, policy };
        }
        let net = crate::az::PilotNet::Card(self.pilot);
        let mut search = Search::with_net(net, self.pilot.encoder(), self.cfg, mix64(seed ^ 0x6a09_e667_f3bc_c909));
        let res = search.run_sims(&root, None, self.cfg.sims);
        let visits: Vec<u32> = legal.iter().map(|m| res.visits.iter().find(|(v, _)| v == m).map_or(0, |(_, n)| *n)).collect();
        let total: u32 = visits.iter().sum();
        let policy: Vec<f32> = if total == 0 {
            vec![1.0 / legal.len() as f32; legal.len()]
        } else {
            visits.iter().map(|&n| n as f32 / total as f32).collect()
        };
        let top = *visits.iter().max().unwrap_or(&0);
        let tied: Vec<usize> = (0..legal.len()).filter(|&i| visits[i] == top).collect();
        let chosen = tied[rng.gen_index(tied.len())];
        Decision { chosen, value: res.value, policy }
    }

    fn inputs(&self, g: &Game, me: u8, legal: &[Move], moves: &[Move]) -> Option<Inputs> {
        // a fixed re-deal: the observation reads no card the mover can't see (its invariance test)
        let mut rng = Rng::new(0x1de1_7ca1);
        let root = g.redeal_known_tracked(me, &mut rng);
        let mut w = crate::cardnet_pilot::CardWork::new();
        let mut logits = Vec::new();
        self.pilot.evaluate(&root, me, Some(legal), &mut w, &mut logits);
        let feats = moves
            .iter()
            .map(|m| match legal.iter().position(|l| l == m) {
                Some(i) => move_numbers(&w.moves[i]),
                None => Vec::new(),
            })
            .collect();
        Some(Inputs { position: obs_numbers(&w.obs), moves: feats })
    }

    fn stochastic(&self) -> bool {
        true
    }
}

fn same_bits(a: &[f32], b: &[f32]) -> bool {
    a.len() == b.len() && a.iter().zip(b).all(|(x, y)| x.to_bits() == y.to_bits())
}

// ------------------------------------------------------------------ balancing
/// The mover's lore scores `balance` tries.
pub const BALANCE_LORE: std::ops::RangeInclusive<i16> = 2..=14;

/// Sets the mover's lore, the same in A and B, to the score in `BALANCE_LORE` at which the network judges the two
/// positions closest to even (the mean of its values of A and B from the mover's side, each on the knowledge re-deal
/// with a fixed seed, as a pilot's root is made), and returns it. A position far from even saturates the values, and
/// every comparison in it comes out flat whatever the fact. A construction aid applied before the reference check (lore
/// is public and equal on both sides, so the pair still differs in one fact), never a judgment of the pair.
pub fn balance(sc: &mut Scenario, net: &AzNet, enc: &Encoder) -> i16 {
    let me = sc.me;
    let value = |g: &Game| -> f32 {
        let root = g.redeal_known(me, &mut Rng::new(0xba1a_9ce));
        let mut x = vec![0f32; enc.dim()];
        enc.position(&root, me, &mut x);
        let (mut s, mut logits) = (Scratch::default(), Vec::new());
        net.eval(&x, &[], &mut s, &mut logits)
    };
    let mut best = (f32::INFINITY, sc.a.lore(me));
    for lore in BALANCE_LORE {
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

/// The opponent's lore scores `balance_combo` tries, besides the arena's 6.
pub const BALANCE_OPP_LORE: [i16; 5] = [6, 8, 10, 12, 14];

/// How near even `balance_combo` accepts without moving the opponent's lore (|value| on the [-1, 1] scale).
pub const BALANCE_NEAR: f32 = 0.3;

/// `balance` for a combination scenario (combos.rs). The mover's lore first, the same on both sides, as `balance` sets
/// it; when that leaves the positions further from even than `BALANCE_NEAR` (a strong board the arena gives the mover
/// saturates the values at any lore of its own), the opponent's lore too, the same on both sides, from
/// `BALANCE_OPP_LORE`. A `lethal` pair's fact is the mover's lore (one quest short of 20 in B), so only A's mover lore
/// moves, and stays two short of what every quest A has this turn could bring; B's is kept. Returns (the mover's lore
/// in A, the opponent's lore). A construction aid before the reference check, never a judgment of the pair.
pub fn balance_combo(sc: &mut Scenario, net: &AzNet, enc: &Encoder) -> (i16, i16) {
    let me = sc.me;
    let lethal = sc.combo.as_ref().is_some_and(|t| t.kind == "lethal");
    let value = |g: &Game| -> f32 {
        let root = g.redeal_known(me, &mut Rng::new(0xba1a_9ce));
        let mut x = vec![0f32; enc.dim()];
        enc.position(&root, me, &mut x);
        let (mut s, mut logits) = (Scratch::default(), Vec::new());
        net.eval(&x, &[], &mut s, &mut logits)
    };
    let reach: i16 = legal(&sc.a).iter().map(|m| if let Move::Quest(s) = m { sc.a.encode_character(*s).2 } else { 0 }).sum();
    let top = if lethal { (super::combos::WIN_LORE - 2 - reach).min(*BALANCE_LORE.end()) } else { *BALANCE_LORE.end() };
    let (lore0, opp0) = (sc.a.lore(me), sc.a.lore(1 - me));
    if top < *BALANCE_LORE.start() {
        return (lore0, opp0);
    }
    let gap = |lore: i16, opp: i16| -> f32 {
        let (mut a, mut b) = (sc.a.clone(), sc.b.clone());
        a.test_lore(me, lore);
        a.test_lore(1 - me, opp);
        b.test_lore(1 - me, opp);
        if lethal {
            value(&a).abs()
        } else {
            b.test_lore(me, lore);
            ((value(&a) + value(&b)) / 2.0).abs()
        }
    };
    let mut best = (f32::INFINITY, lore0, opp0);
    for lore in *BALANCE_LORE.start()..=top {
        let v = gap(lore, opp0);
        if v < best.0 {
            best = (v, lore, opp0);
        }
    }
    if best.0 > BALANCE_NEAR {
        for opp in BALANCE_OPP_LORE.into_iter().filter(|&o| o != opp0) {
            for lore in *BALANCE_LORE.start()..=top {
                let v = gap(lore, opp);
                if v < best.0 {
                    best = (v, lore, opp);
                }
            }
        }
    }
    let (_, lore, opp) = best;
    sc.a.test_lore(me, lore);
    sc.a.test_lore(1 - me, opp);
    sc.b.test_lore(1 - me, opp);
    if !lethal {
        sc.b.test_lore(me, lore);
    }
    (lore, opp)
}

// ------------------------------------------------------------------ the reference
#[derive(Clone, Copy, Debug)]
pub struct RefConfig {
    pub sims: usize,
    /// Searches per move (each its own seed; a `RefSight::Known` pair gets twice as many, each its own re-deal).
    pub seeds: usize,
    pub cpuct: f32,
    pub fpu: f32,
    /// The least shift (the X side's preference less the other side's, value units on the [-1, 1] scale) for a pair
    /// to be kept; the shift must also exceed twice its standard error over the seeds.
    pub margin: f32,
}

impl Default for RefConfig {
    fn default() -> Self {
        RefConfig { sims: 4096, seeds: 6, cpuct: 0.75, fpu: 0.2, margin: 0.01 }
    }
}

#[derive(Clone, Debug)]
pub struct RefVerdict {
    pub keep: bool,
    pub reason: String,
    /// Per side (A, B), per set (X, Y), per move: its mean value after the move over the seeds, from the mover's side
    /// (None: not legal).
    pub values: [[Vec<Option<f32>>; 2]; 2],
    /// Per side: the mean over seeds of the best of X less the best of Y (a set with no legal move counts -2).
    pub d: [f32; 2],
    /// The shift (d on the X side less d on the other) and its standard error over the seeds.
    pub shift: f32,
    pub shift_se: f32,
}

impl RefVerdict {
    pub fn to_json(&self) -> Value {
        json!({"keep": self.keep, "reason": self.reason, "d": {"A": self.d[0], "B": self.d[1]}, "shift": self.shift, "shift_se": self.shift_se,
               "values": {"A": {"x": self.values[0][0], "y": self.values[0][1]}, "B": {"x": self.values[1][0], "y": self.values[1][1]}}})
    }
}

/// The value of `g` from `me`'s side by a search of `cfg.sims` simulations on `g` as it is.
fn searched_value(g: &Game, me: u8, net: &AzNet, enc: &Encoder, cfg: AzConfig, seed: u64) -> f32 {
    match g.outcome() {
        Outcome::Win(w) => return if w == me { 1.0 } else { -1.0 },
        Outcome::Draw => return 0.0,
        Outcome::Ongoing => {}
    }
    let mut s = Search::new(net, enc, cfg, mix64(seed));
    let res = s.run_sims(g, None, cfg.sims);
    if g.to_move() == me {
        res.value
    } else {
        -res.value
    }
}

/// The reference judgment of one pair (module notes).
pub fn reference(sc: &Scenario, net: &AzNet, enc: &Encoder, cfg: &RefConfig) -> RefVerdict {
    let az = AzConfig { sims: cfg.sims, cpuct: cfg.cpuct, fpu: cfg.fpu, dirichlet_eps: 0.0, ..AzConfig::default() };
    // a knowledge re-deal adds the hidden cards' noise: twice the searches
    let seeds = if sc.sight == RefSight::Known { 2 * cfg.seeds.max(1) } else { cfg.seeds.max(1) };
    let mut values: [[Vec<Option<f32>>; 2]; 2] = Default::default();
    // per side, per seed: the best of X less the best of Y
    let mut per_seed = [vec![0f32; seeds], vec![0f32; seeds]];
    for side in 0..2 {
        let g = sc.side(side);
        let ok = legal(g);
        let mut best = [vec![-2f32; seeds], vec![-2f32; seeds]];
        for (k, set) in [&sc.x, &sc.y].into_iter().enumerate() {
            for m in set {
                if !ok.contains(m) {
                    values[side][k].push(None);
                    continue;
                }
                let mut sum = 0f32;
                for r in 0..seeds {
                    // the same seeds on both sides and for every move: paired comparisons
                    let seed = mix64(fnv(&sc.id) ^ (r as u64) << 8);
                    let mut root = match sc.sight {
                        RefSight::Oracle => g.clone(),
                        RefSight::Known => g.redeal_known(sc.me, &mut Rng::new(seed)),
                    };
                    root.set_know_tracking(false);
                    root.apply(*m);
                    let v = searched_value(&root, sc.me, net, enc, az, seed ^ 0x5eed);
                    best[k][r] = best[k][r].max(v);
                    sum += v;
                }
                values[side][k].push(Some(sum / seeds as f32));
            }
        }
        for r in 0..seeds {
            per_seed[side][r] = best[0][r] - best[1][r];
        }
    }
    let mean = |v: &[f32]| v.iter().sum::<f32>() / v.len() as f32;
    let d = [mean(&per_seed[0]), mean(&per_seed[1])];
    let (xs, os) = (sc.x_side, 1 - sc.x_side);
    let shifts: Vec<f32> = (0..seeds).map(|r| per_seed[xs][r] - per_seed[os][r]).collect();
    let shift = mean(&shifts);
    let shift_se = if seeds > 1 {
        let var = shifts.iter().map(|s| (s - shift) * (s - shift)).sum::<f32>() / (seeds - 1) as f32;
        (var / seeds as f32).sqrt()
    } else {
        0.0
    };
    let (dx, dothers) = (d[xs], d[os]);
    let side = |k: usize| ["A", "B"][k];
    let need = cfg.margin.max(2.0 * shift_se);
    let (keep, reason) = if dx <= 0.0 {
        (false, format!("the reference does not prefer X on side {} (X - Y = {dx:.3})", side(xs)))
    } else if sc.flip && dothers >= 0.0 {
        (false, format!("the reference does not prefer Y on side {} (X - Y = {dothers:.3}): no flip", side(os)))
    } else if shift <= need {
        (false, format!("the reference's shift {shift:.3} is within its margin {need:.3} (max of {:.3} and twice its standard error)", cfg.margin))
    } else {
        (true, format!("kept: X - Y = {dx:.3} on side {}, {dothers:.3} on side {}; shift {shift:.3} (se {shift_se:.3})", side(xs), side(os)))
    };
    RefVerdict { keep, reason, values, d, shift, shift_se }
}

/// `reference` for every scenario, on `threads` threads, in order.
pub fn reference_all(scs: &[Scenario], net: &AzNet, enc: &Encoder, cfg: &RefConfig, threads: usize) -> Vec<RefVerdict> {
    parallel(scs.len(), threads, |i| reference(&scs[i], net, enc, cfg))
}

/// `f(i)` for every i < n on `threads` threads, results in order.
fn parallel<T: Send, F: Fn(usize) -> T + Sync>(n: usize, threads: usize, f: F) -> Vec<T> {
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

// ------------------------------------------------------------------ running a pilot
#[derive(Clone, Debug, Default)]
pub struct SideRun {
    /// Mean over seeds of the policy's mass on X less its mass on Y.
    pub pref: f64,
    pub px: f64,
    pub py: f64,
    /// How often the chosen move was in X, and in Y.
    pub in_x: f64,
    pub in_y: f64,
    pub value: f64,
    pub chosen: Vec<String>,
}

#[derive(Clone, Debug)]
pub struct PairResult {
    pub id: String,
    pub family: Family,
    pub recipe: String,
    pub held_out: bool,
    pub x_side: usize,
    pub flip: bool,
    pub shift: f64,
    pub decision: f64,
    pub sides: [SideRun; 2],
    pub same_position: Option<bool>,
    pub same_inputs: Option<bool>,
    /// The scenario's combination tag (combos.rs), for results per combination; None for the families' pairs.
    pub combo: Option<super::combos::ComboTag>,
}

impl PairResult {
    pub fn to_json(&self, pilot: &str) -> Value {
        let side = |s: &SideRun| {
            json!({"pref": s.pref, "px": s.px, "py": s.py, "in_x": s.in_x, "in_y": s.in_y, "value": s.value, "chosen": s.chosen})
        };
        let family = self.combo.as_ref().map_or_else(|| self.family.name().to_string(), |t| t.key.clone());
        let mut j = json!({"pilot": pilot, "id": self.id, "family": family, "recipe": self.recipe, "held_out": self.held_out,
               "x_side": (["A", "B"][self.x_side]), "flip": self.flip, "shift": self.shift, "decision": self.decision,
               "expected_direction": self.shift > 0.0, "decision_expected": self.decision > 0.0,
               "A": side(&self.sides[0]), "B": side(&self.sides[1]),
               "same_position": self.same_position, "same_inputs": self.same_inputs});
        if let Some(t) = &self.combo {
            j["combo"] = t.to_json();
        }
        j
    }
}

/// Runs a pilot on one pair: `seeds` decisions per side (one for a deterministic pilot), the same seeds on both sides.
pub fn run_pair(pilot: &mut dyn Pilot, sc: &Scenario, seeds: usize, base_seed: u64) -> PairResult {
    let n = if pilot.stochastic() { seeds.max(1) } else { 1 };
    let mut sides: [SideRun; 2] = Default::default();
    let mut all: Vec<Move> = sc.x.clone();
    all.extend(sc.y.iter().copied());
    let mut inputs: [Option<Inputs>; 2] = [None, None];
    for (k, run) in sides.iter_mut().enumerate() {
        let g = sc.side(k);
        let ok = legal(g);
        let xi: Vec<usize> = sc.x.iter().filter_map(|m| ok.iter().position(|l| l == m)).collect();
        let yi: Vec<usize> = sc.y.iter().filter_map(|m| ok.iter().position(|l| l == m)).collect();
        for s in 0..n {
            let seed = mix64(base_seed ^ fnv(&sc.id) ^ (s as u64).wrapping_mul(0x9e37_79b9));
            let d = pilot.decide(g, sc.me, &ok, seed);
            let px: f64 = xi.iter().map(|&i| f64::from(d.policy[i])).sum();
            let py: f64 = yi.iter().map(|&i| f64::from(d.policy[i])).sum();
            run.px += px;
            run.py += py;
            run.in_x += f64::from(u8::from(xi.contains(&d.chosen)));
            run.in_y += f64::from(u8::from(yi.contains(&d.chosen)));
            run.value += f64::from(d.value);
            run.chosen.push(g.describe(ok[d.chosen]));
        }
        let nf = n as f64;
        run.px /= nf;
        run.py /= nf;
        run.in_x /= nf;
        run.in_y /= nf;
        run.value /= nf;
        run.pref = run.px - run.py;
        inputs[k] = pilot.inputs(g, sc.me, &ok, &all);
    }
    let (xs, os) = (sc.x_side, 1 - sc.x_side);
    let (same_position, same_inputs) = match (&inputs[0], &inputs[1]) {
        (Some(a), Some(b)) => {
            let pos = same_bits(&a.position, &b.position);
            let mv = a.moves.len() == b.moves.len() && a.moves.iter().zip(&b.moves).all(|(x, y)| same_bits(x, y));
            (Some(pos), Some(pos && mv))
        }
        _ => (None, None),
    };
    PairResult {
        id: sc.id.clone(),
        family: sc.family,
        recipe: sc.recipe.clone(),
        held_out: sc.held_out,
        x_side: xs,
        flip: sc.flip,
        shift: sides[xs].pref - sides[os].pref,
        decision: sides[xs].in_x - sides[os].in_x,
        sides,
        same_position,
        same_inputs,
        combo: sc.combo.clone(),
    }
}

/// Runs a pilot on every scenario, on `threads` threads (each with its own pilot from `make`), results in order.
pub fn run_all<'p>(scs: &[&Scenario], make: &(dyn Fn() -> Box<dyn Pilot + 'p> + Sync), seeds: usize, base_seed: u64, threads: usize)
                   -> Vec<PairResult> {
    let next = AtomicUsize::new(0);
    let out: Mutex<Vec<(usize, PairResult)>> = Mutex::new(Vec::new());
    std::thread::scope(|s| {
        for _ in 0..threads.max(1).min(scs.len().max(1)) {
            s.spawn(|| {
                let mut pilot = make();
                loop {
                    let i = next.fetch_add(1, Ordering::Relaxed);
                    if i >= scs.len() {
                        break;
                    }
                    let r = run_pair(pilot.as_mut(), scs[i], seeds, base_seed);
                    out.lock().expect("results").push((i, r));
                }
            });
        }
    });
    let mut v = out.into_inner().expect("results");
    v.sort_by_key(|x| x.0);
    v.into_iter().map(|x| x.1).collect()
}

// ------------------------------------------------------------------ summaries
/// A rate and its bootstrap interval over pairs (95%, percentile, `boot` resamples, fixed seed).
pub fn rate_ci(hits: &[bool], boot: usize, seed: u64) -> (f64, f64, f64) {
    if hits.is_empty() {
        return (f64::NAN, f64::NAN, f64::NAN);
    }
    let n = hits.len();
    let rate = hits.iter().filter(|&&h| h).count() as f64 / n as f64;
    let mut rng = Rng::new(mix64(seed));
    let mut rs: Vec<f64> = (0..boot.max(1))
        .map(|_| (0..n).filter(|_| hits[rng.gen_index(n)]).count() as f64 / n as f64)
        .collect();
    rs.sort_by(|a, b| a.partial_cmp(b).expect("rates"));
    let q = |p: f64| rs[((p * (rs.len() - 1) as f64).round() as usize).min(rs.len() - 1)];
    (rate, q(0.025), q(0.975))
}

fn group_summary(rs: &[&PairResult], boot: usize, seed: u64) -> Value {
    let pref: Vec<bool> = rs.iter().map(|r| r.shift > 0.0).collect();
    let dec: Vec<bool> = rs.iter().map(|r| r.decision > 0.0).collect();
    let (pr, plo, phi) = rate_ci(&pref, boot, seed);
    let (dr, dlo, dhi) = rate_ci(&dec, boot, seed ^ 1);
    let mean = |f: &dyn Fn(&PairResult) -> f64| if rs.is_empty() { f64::NAN } else { rs.iter().map(|r| f(r)).sum::<f64>() / rs.len() as f64 };
    let share = |f: &dyn Fn(&PairResult) -> Option<bool>| -> Value {
        let known: Vec<bool> = rs.iter().filter_map(|r| f(r)).collect();
        if known.is_empty() {
            Value::Null
        } else {
            json!(known.iter().filter(|&&b| b).count() as f64 / known.len() as f64)
        }
    };
    json!({
        "pairs": rs.len(),
        "expected_direction_rate": pr, "expected_direction_ci95": [plo, phi],
        "decision_rate": dr, "decision_ci95": [dlo, dhi],
        "ties": rs.iter().filter(|r| r.shift == 0.0).count(),
        "mean_shift": mean(&|r| r.shift), "mean_decision": mean(&|r| r.decision),
        "same_position_share": share(&|r| r.same_position), "same_inputs_share": share(&|r| r.same_inputs),
    })
}

/// Per family and overall (held-out pairs apart), for one pilot.
pub fn summarize(results: &[PairResult], boot: usize, seed: u64) -> Value {
    let mut fam = serde_json::Map::new();
    for f in Family::ALL {
        let rs: Vec<&PairResult> = results.iter().filter(|r| !r.held_out && r.family == f).collect();
        if !rs.is_empty() {
            fam.insert(f.name().into(), group_summary(&rs, boot, seed ^ fnv(f.name())));
        }
    }
    let mut recipes = serde_json::Map::new();
    let mut keys: Vec<(Family, String)> = results.iter().filter(|r| !r.held_out).map(|r| (r.family, r.recipe.clone())).collect();
    keys.sort();
    keys.dedup();
    for (f, rc) in keys {
        let rs: Vec<&PairResult> = results.iter().filter(|r| !r.held_out && r.family == f && r.recipe == rc).collect();
        let key = format!("{}/{rc}", f.name());
        recipes.insert(key.clone(), group_summary(&rs, boot, seed ^ fnv(&key)));
    }
    let all: Vec<&PairResult> = results.iter().filter(|r| !r.held_out).collect();
    let held: Vec<&PairResult> = results.iter().filter(|r| r.held_out).collect();
    json!({
        "families": fam,
        "recipes": recipes,
        "overall": group_summary(&all, boot, seed),
        "held_out": {"note": "a famous meta line, reported only; never used for training or selection",
                     "pairs": held.iter().map(|r| json!({"id": r.id, "shift": r.shift, "decision": r.decision,
                                                         "same_position": r.same_position, "same_inputs": r.same_inputs})).collect::<Vec<_>>()},
    })
}

/// `group_summary` per value of `key` (results it gives None are left out), in key order.
pub fn summarize_by(results: &[&PairResult], key: &dyn Fn(&PairResult) -> Option<String>, boot: usize, seed: u64) -> Value {
    let mut groups: std::collections::BTreeMap<String, Vec<&PairResult>> = Default::default();
    for &r in results {
        if let Some(k) = key(r) {
            groups.entry(k).or_default().push(r);
        }
    }
    groups.iter().map(|(k, rs)| (k.clone(), group_summary(rs, boot, seed ^ fnv(k)))).collect::<serde_json::Map<String, Value>>().into()
}

/// For combination scenarios (combos.rs), for one pilot: per kind, property, combination and set, and overall; the
/// `reported` set's pairs (held out: named meta examples) apart, as `summarize` keeps the held-out line apart.
pub fn summarize_combos(results: &[PairResult], boot: usize, seed: u64) -> Value {
    let tagged: Vec<&PairResult> = results.iter().filter(|r| r.combo.is_some()).collect();
    let open: Vec<&PairResult> = tagged.iter().copied().filter(|r| !r.held_out).collect();
    let held: Vec<&PairResult> = tagged.iter().copied().filter(|r| r.held_out).collect();
    let tag = |f: fn(&super::combos::ComboTag) -> String| move |r: &PairResult| r.combo.as_ref().map(f);
    json!({
        "kinds": summarize_by(&open, &tag(|t| t.kind.clone()), boot, seed),
        "properties": summarize_by(&open, &tag(|t| t.prop.clone()), boot, seed),
        "combinations": summarize_by(&open, &tag(|t| t.key.clone()), boot, seed),
        "sets": summarize_by(&open, &tag(|t| t.set.clone()), boot, seed),
        "overall": group_summary(&open, boot, seed),
        "reported": {"note": "the reported set (named meta examples): reported only, never used for training or selection",
                     "kinds": summarize_by(&held, &tag(|t| t.kind.clone()), boot, seed),
                     "pairs": held.iter().map(|r| json!({"id": r.id, "kind": r.recipe, "shift": r.shift, "decision": r.decision,
                                                         "same_position": r.same_position, "same_inputs": r.same_inputs})).collect::<Vec<_>>()},
    })
}
