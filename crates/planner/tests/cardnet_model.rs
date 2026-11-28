//! CardNet's network (crate::cardnet::model; docs/CARDNET.md 3 and 4), on synthetic data:
//! * every parameter block's gradient against central finite differences (f64), on a small network and a batch with
//!   repeated cards and tokens, cards in several roles, characters at particular location copies, cards under
//!   permanents, known hidden cards (facedown under a particular copy, in a Play zone out of play), pending and
//!   resolving abilities (a keyword's ability reading its header token, one whose token is on no card's header),
//!   picks in order with roles (one past the first four), moves acting with and on copies, empty zones, sides without
//!   entities and a card the table lacks; then each path into an entity's encoding (moves, pending abilities, picks,
//!   known facedown cards) and the pending ability's own e_a checked alone; tokens on no card of the batch and no
//!   keyword it names get exactly no gradient; splitting a batch over threads changes only the sums' order;
//! * two decisions differing only in which pick came first (roles swapped with them) give different values;
//! * entity order changes nothing (links renumbered);
//! * the inference tables (`CardNetEval`) give the training forward's values and logits at the default sizes;
//! * save/load round trip, the file's layout, a damaged .bin and a foreign vocabulary refused;
//! * Adam is crate::az_train's arithmetic; training is deterministic for a seed (and a thread count), and trains the
//!   same on self-play records as on examples;
//! * a synthetic task: the value is +1 when one of MY entities both carries a card whose ability has a given token and
//!   is ready (the token also sits on the opponent's entities, on locations, in zones and on my exerted entities), and
//!   the policy must quest with that particular copy (beside an exerted twin of the same card);
//! * speed (`--ignored`): evaluations per second, against AzNet's on game positions at the champion's widths (the
//!   champion itself with CARDNET_AZ_NET and CARDNET_AZ_ENCODER set), and training decisions per second.
use std::time::Instant;

use lorcana_planner::cardnet::model::*;
use lorcana_planner::cardnet::record::ObsRecord;
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet::{CardIx, Entity, KnownCard, MoveObs, Obs, Pending, Pick, ENTITY_DYN, ENTITY_DYN_NAMES, KEYWORDS, KZ_DECK,
                               KZ_HAND, KZ_INK, KZ_PLAY_REST, KZ_UNDER, MOVE_CARDS, NO_ABILITY, NO_CARD, NO_ENTITY, NO_KEYWORD,
                               NO_POSITION, N_ZONES, PICK_ROLES};
use lorcana_planner::pycompat::{J, Pcg64};

const N: CardIx = NO_CARD;
const NE: u16 = NO_ENTITY;
/// `ENTITY_DYN_NAMES` positions the synthetic observations set.
const SIDE_ME: usize = 0;
const TYPE_CHARACTER: usize = 1;
const TYPE_LOCATION: usize = 3;
const READY: usize = 4;
const DRY: usize = 5;
const AT_LOCATION: usize = 37;

#[test]
fn the_entity_number_positions_used_here_are_the_names() {
    for (i, name) in [(SIDE_ME, "side_me"), (TYPE_CHARACTER, "type_character"), (TYPE_LOCATION, "type_location"), (READY, "ready"),
                      (DRY, "dry"), (AT_LOCATION, "at_location")] {
        assert_eq!(ENTITY_DYN_NAMES[i], name);
    }
}

struct R(Pcg64);

impl R {
    fn new(seed: u64) -> R {
        R(Pcg64::from_seed(seed))
    }

    fn f(&mut self) -> f64 {
        self.0.next_f64()
    }

    fn below(&mut self, n: usize) -> usize {
        (self.0.next_u64() % n as u64) as usize
    }

    /// lo ..= hi.
    fn range(&mut self, lo: usize, hi: usize) -> usize {
        lo + self.below(hi - lo + 1)
    }

    fn normal(&mut self) -> f64 {
        self.0.standard_normal()
    }

    fn chance(&mut self, p: f64) -> bool {
        self.f() < p
    }
}

/// A card token table of `cards` (header tokens, ability token lists) over `vocab`.
fn table(vocab: &[String], cards: &[(Vec<u32>, Vec<Vec<u32>>)]) -> CardTokens {
    let cards: Vec<serde_json::Value> = cards
        .iter()
        .enumerate()
        .map(|(i, (h, a))| serde_json::json!({"id": format!("card:{i}"), "label": format!("Synthetic {i}"), "header": h, "abilities": a}))
        .collect();
    let v = serde_json::json!({"format": "lorcana-card-tokens/1", "graph_sha256": "synthetic", "vocabulary": vocab, "cards": cards});
    CardTokens::parse(&v.to_string()).expect("a synthetic card token table")
}

fn zones(z: [&[CardIx]; N_ZONES]) -> [Vec<CardIx>; N_ZONES] {
    z.map(|cards| cards.to_vec())
}

fn known(card: CardIx, mine: bool, zones: u8, position: u8) -> KnownCard {
    KnownCard { card, mine, zones, position, entity: NE }
}

/// A known facedown card under the entity `entity`.
fn known_under(card: CardIx, mine: bool, entity: u16) -> KnownCard {
    KnownCard { card, mine, zones: KZ_UNDER, position: NO_POSITION, entity }
}

fn pending(card: CardIx, ability: u8, mine: bool, source: u16, subject: CardIx, subject_entity: u16) -> Pending {
    Pending { card, ability, keyword: NO_KEYWORD, mine, source, subject, subject_entity }
}

/// A keyword's pending ability (no ability index: it reads the keyword's header token).
fn pending_kw(card: CardIx, keyword: &str, mine: bool, source: u16) -> Pending {
    let keyword = KEYWORDS.iter().position(|k| *k == keyword).expect("a keyword") as u8;
    Pending { card, ability: NO_ABILITY, keyword, mine, source, subject: N, subject_entity: NE }
}

fn pick(order: u8, role: u8, card: CardIx, entity: u16) -> Pick {
    Pick { order, role, card, entity }
}

fn obs(scalars: Vec<f32>, entities: Vec<Entity>, zones: [Vec<CardIx>; N_ZONES]) -> Obs {
    Obs { scalars, entities, zones, known: vec![], pending: vec![], resolving: None, picked: vec![] , effects: None }
}

// ------------------------------------------------------------------ gradients
/// Eight cards over seventeen tokens: two abilities, none, three, a token twice in one bag, a header token twice; card 7
/// (tokens 14 and 15, on no other card) is in no observation. Token 3 is `kw=Support` (on two cards' headers) and token
/// 16 `kw=Shift` (on no card): pending keyword abilities read them.
fn grad_table() -> CardTokens {
    let mut vocab: Vec<String> = (0..16).map(|t| format!("t{t}")).collect();
    vocab[3] = "kw=Support".into();
    vocab.push("kw=Shift".into());
    table(&vocab, &[
        (vec![0, 1, 2], vec![vec![5, 6], vec![7, 8, 9]]),
        (vec![1, 3], vec![]),
        (vec![0, 4], vec![vec![6, 10]]),
        (vec![2, 3, 4], vec![vec![11], vec![12, 5], vec![13]]),
        (vec![0], vec![vec![9, 9]]),
        (vec![4, 4], vec![vec![7]]),
        (vec![1, 2], vec![vec![8, 13]]),
        (vec![14], vec![vec![15]]),
    ])
}

fn grad_config(seed: u64) -> CardNetConfig {
    CardNetConfig { d_tok: 4, d_card: 5, d_ent: 6, d_known: 3, d_pend: 4, d_pick: 4, h1: 7, h2: 6, p: 5, n_scalars: 3, n_dyn: ENTITY_DYN,
                    n_zones: N_ZONES, n_kinds: 4, move_nums: 3, vocab: 17, seed , effect_vocab:0 }
}

/// Continuous random numbers, about half of them zero (so no two entities tie in a max).
fn dyn_random(r: &mut R) -> [f32; ENTITY_DYN] {
    let mut d = [0f32; ENTITY_DYN];
    for x in d.iter_mut() {
        if r.chance(0.5) {
            *x = (r.f() * 2.0 - 1.0) as f32;
        }
    }
    d
}

fn ent(r: &mut R, card: CardIx, mine: bool, at: u16, under: &[CardIx]) -> Entity {
    Entity { card, mine, at, under: under.to_vec(), dyn_: dyn_random(r) }
}

fn mv(r: &mut R, kind: u8, cards: [CardIx; MOVE_CARDS], actor: u16, target: u16, nums: usize) -> MoveObs {
    MoveObs { kind, cards, actor, target, nums: (0..nums).map(|_| if r.chance(0.6) { (r.f() * 2.0 - 1.0) as f32 } else { 0.0 }).collect() }
}

/// Four decisions (visit counts whose shares are exact in binary, so they sum to exactly 1: the policy gradient
/// (p - pi) / B is az_net.py's, exact for shares that sum to 1):
/// (A) both sides; card 0 mine and theirs; a character at a particular location copy (entity 3), with two copies of a
///     card under it; known cards of both owners with deck positions, a float, a facedown card known under entity 3
///     and one in a Play zone out of play; two pending abilities (Support's, with no ability index) and one
///     resolving, reading source and subject copies; three picks in order with roles (the third past the first
///     four), with and without an entity; moves with actors and targets;
/// (B) no opposing entities, two characters at one location, card 0 as a location's card, a facedown card known under
///     entity 2, a Temporary Shift return pending with no ability index (it reads `kw=Shift`, on no card's header);
/// (C) no entities of mine, an entity whose card the table lacks, NO_CARD in a zone, a pick of no card, a move with no
///     cards, a move with the same card twice, a pending ability whose source is gone;
/// (D) no entities at all, a single move, a resolving ability of no source or subject, a pick of no entity.
fn grad_batch(r: &mut R) -> Vec<Example> {
    let nn = 3;
    let mut a = obs(vec![0.5, 0.0, -1.2],
                    vec![ent(r, 0, true, NE, &[]), ent(r, 2, true, 3, &[1, 1]), ent(r, 0, false, NE, &[]), ent(r, 6, true, NE, &[]),
                         ent(r, 3, false, NE, &[4])],
                    zones([&[1, 1, 4], &[], &[0], &[2, 2, 5, 5, 5], &[3, 6]]));
    a.known = vec![known(5, true, KZ_INK, NO_POSITION), known(2, false, KZ_HAND, NO_POSITION), known(0, true, KZ_DECK, 3),
                   known(4, false, KZ_DECK | KZ_HAND, NO_POSITION), known_under(6, true, 3), known(1, false, KZ_PLAY_REST, NO_POSITION),
                   known(3, false, KZ_DECK | KZ_UNDER, NO_POSITION)];
    a.pending = vec![pending(0, 1, true, 0, 2, 1), pending_kw(3, "Support", false, 4)];
    a.resolving = Some(pending(3, 2, false, 4, 0, 2));
    a.picked = vec![pick(0, 10, 2, 1), pick(1, 8, 5, NE), pick(6, 31, 0, 4)];
    let a = Example { obs: a,
                      moves: vec![mv(r, 0, [0, N, N, N, N], 0, NE, nn), mv(r, 1, [2, 6, N, 0, N], 1, 2, nn), mv(r, 3, [5, N, 2, N, 2], NE, 4, nn)],
                      visits: vec![3.0, 1.0, 4.0], z: 1.0, q: 0.3 };
    let mut b = obs(vec![0.0, 0.7, 0.2], vec![ent(r, 4, true, NE, &[]), ent(r, 5, true, 2, &[]), ent(r, 0, true, NE, &[6]), ent(r, 1, true, 2, &[])],
                    zones([&[6], &[], &[], &[], &[0, 0, 0, 2]]));
    b.known = vec![known_under(2, true, 2)];
    b.pending = vec![pending_kw(5, "Shift", true, 1)];
    let b = Example { obs: b, moves: vec![mv(r, 2, [4, N, N, N, N], 0, NE, nn), mv(r, 2, [5, 4, N, N, N], 1, 3, nn)], visits: vec![2.0, 6.0],
                      z: -1.0, q: -0.6 };
    let mut c = obs(vec![1.0, -0.3, 0.0], vec![ent(r, 2, false, NE, &[]), ent(r, 1, false, NE, &[]), ent(r, N, false, NE, &[])],
                    zones([&[], &[3, 3, N], &[], &[], &[]]));
    c.known = vec![known(6, true, KZ_HAND, NO_POSITION)];
    c.pending = vec![pending(6, 0, true, NE, 1, 1)];
    c.picked = vec![pick(0, 3, N, 0)];
    let c = Example { obs: c,
                      moves: vec![mv(r, 1, [N, N, N, N, N], NE, 0, nn), mv(r, 0, [3, 3, N, N, N], NE, NE, nn), mv(r, 3, [6, N, N, N, 0], NE, 1, nn),
                                  mv(r, 2, [1, N, N, N, N], 2, NE, nn)],
                      visits: vec![1.0, 1.0, 4.0, 2.0], z: 0.0, q: 0.9 };
    let mut d = obs(vec![0.3; 3], vec![], zones([&[], &[], &[], &[0, 1, 2, 3, 4, 5, 6], &[]]));
    d.known = vec![known(1, true, KZ_INK, NO_POSITION)];
    d.resolving = Some(pending(2, 0, true, NE, N, NE));
    d.picked = vec![pick(3, (PICK_ROLES - 1) as u8, 4, NE)];
    let d = Example { obs: d, moves: vec![mv(r, 0, [0, N, N, N, N], NE, NE, nn)], visits: vec![5.0], z: 0.4, q: 0.4 };
    vec![a, b, c, d]
}

/// A network of random weights (every array, biases and output layers too). The trunk's policy part (U_h, b_p) is
/// smaller, so a decision's moves differ in which policy units are on (where a unit is on for every move of every
/// decision, its U_h and b_p gradients are w_p * sum(p - pi) = 0 and the check would test nothing); the ability and card
/// layers are biased on (and W_a and W_c smaller, so no card's embedding is all zero), so every token of the batch's
/// cards passes a gradient.
fn random_net(tokens: &CardTokens, cfg: CardNetConfig, seed: u64, scale: f64) -> CardNet<f64> {
    let mut net = CardNet::init(cfg, tokens).expect("a network").cast::<f64>();
    let mut r = R::new(seed);
    for x in net.params.iter_mut() {
        *x = r.normal() * scale;
    }
    for (name, f) in [("uh", 0.1), ("bp", 0.1), ("wa", 0.5), ("wc", 0.3)] {
        for x in net.array_mut(name) {
            *x *= f;
        }
    }
    for (name, on) in [("ba", 0.6), ("bc", 0.3)] {
        for x in net.array_mut(name) {
            *x = x.abs() + on;
        }
    }
    net
}

fn total_loss(net: &CardNet<f64>, tokens: &CardTokens, batch: &[&Example], qw: f64, vw: f64) -> f64 {
    let s = net.stats(tokens, batch, qw, vw);
    vw * s.value_loss + s.policy_loss
}

/// One array's finite-difference check.
struct Check {
    name: &'static str,
    values: usize,
    /// Gradients above 1e-6 (rounding aside, the ones the check tests).
    live: usize,
    max_abs: f64,
    /// The largest relative error among gradients above 1e-6 and above 1e-4.
    rel6: f64,
    rel4: f64,
}

/// Central differences (eps 1e-6, f64) for every value of the named arrays against the backward pass; panics on a
/// mismatch beyond 1e-8 + 1e-5 * |numeric|.
fn fd_check(net: &mut CardNet<f64>, tokens: &CardTokens, batch: &[&Example], qw: f64, vw: f64, names: &[&'static str]) -> Vec<Check> {
    let (_, g) = net.loss_and_grads(tokens, batch, qw, vw);
    let eps = 1e-6;
    names
        .iter()
        .map(|&name| {
            let range = net.layout.range(Layout::index(name).unwrap());
            let mut c = Check { name, values: range.len(), live: 0, max_abs: 0.0, rel6: 0.0, rel4: 0.0 };
            for i in range.clone() {
                let old = net.params[i];
                net.params[i] = old + eps;
                let up = total_loss(net, tokens, batch, qw, vw);
                net.params[i] = old - eps;
                let down = total_loss(net, tokens, batch, qw, vw);
                net.params[i] = old;
                let num = (up - down) / (2.0 * eps);
                let got = g[i];
                let err = (num - got).abs();
                assert!(err <= 1e-8 + 1e-5 * num.abs(), "{name}[{}]: numeric {num}, backward {got}", i - range.start);
                c.max_abs = c.max_abs.max(err);
                let m = num.abs().max(got.abs());
                if m > 1e-6 {
                    c.rel6 = c.rel6.max(err / m);
                    c.live += 1;
                }
                if m > 1e-4 {
                    c.rel4 = c.rel4.max(err / m);
                }
            }
            c
        })
        .collect()
}

fn print_checks(title: &str, checks: &[Check]) {
    println!("{title}");
    println!("  block    values  |grad| > 1e-6  max |analytic - numeric|  max relative, |grad| > 1e-6  |grad| > 1e-4");
    for c in checks {
        println!("  {:<8} {:>6} {:>13}  {:>24.3e}  {:>28.3e}  {:>13.3e}", c.name, c.values, c.live, c.max_abs, c.rel6, c.rel4);
    }
}

#[test]
fn gradients_match_finite_differences() {
    let tokens = grad_table();
    let mut r = R::new(17);
    let examples = grad_batch(&mut r);
    let batch: Vec<&Example> = examples.iter().collect();
    let (qw, vw) = (0.3, 0.7);
    let mut net = random_net(&tokens, grad_config(1), 23, 0.6);
    let checks = fd_check(&mut net, &tokens, &batch, qw, vw, &ARRAYS);
    print_checks("every array, the whole batch:", &checks);
    for c in &checks {
        if c.values>0 { assert!(c.live > 0, "{}: no gradient above rounding, so the check tested nothing", c.name); }
    }
    let worst = checks.iter().fold((0f64, 0f64), |a, c| (a.0.max(c.max_abs), a.1.max(c.rel4)));
    println!("largest error over all blocks: {:.3e} absolute, {:.3e} relative (|grad| > 1e-4); finite differences of eps 1e-6 in \
              f64 round at about 3e-10", worst.0, worst.1);
    // Sparse token gradients: a token on no card of the batch (14, 15), or used only in the other table, gets exactly 0;
    // `kw=Shift` (16), on no header, gets one through the pending Shift return that reads it.
    let (_, g) = net.loss_and_grads(&tokens, &batch, qw, vw);
    let dt = net.cfg.d_tok;
    let (eh, ea) = (net.layout.range(Layout::index("eh").unwrap()), net.layout.range(Layout::index("ea").unwrap()));
    let (header_used, ability_used) = ([0usize, 1, 2, 3, 4, 16], [5usize, 6, 7, 8, 9, 10, 11, 12, 13]);
    let (mut h_live, mut a_live) = (0, 0);
    for t in 0..17 {
        let (h, a) = (&g[eh.start + t * dt..eh.start + (t + 1) * dt], &g[ea.start + t * dt..ea.start + (t + 1) * dt]);
        let (hz, az) = (h.iter().any(|&x| x != 0.0), a.iter().any(|&x| x != 0.0));
        if !header_used.contains(&t) {
            assert!(!hz, "eh row {t} is on no header of the batch: {h:?}");
        }
        if !ability_used.contains(&t) {
            assert!(!az, "ea row {t} is on no ability of the batch: {a:?}");
        }
        h_live += usize::from(hz);
        a_live += usize::from(az);
    }
    println!("token rows with a gradient: header {h_live} of {}, ability {a_live} of {}", header_used.len(), ability_used.len());
    assert!(h_live == header_used.len() && a_live == ability_used.len(), "a token of the batch's cards got no gradient");
}

/// The batch with the entity links the moves, the pending abilities, the picks and the known facedown cards carry removed
/// as asked.
fn strip(examples: &[Example], moves: bool, pending: bool, picks: bool, known: bool) -> Vec<Example> {
    examples
        .iter()
        .map(|ex| {
            let mut ex = ex.clone();
            if moves {
                for m in ex.moves.iter_mut() {
                    m.actor = NE;
                    m.target = NE;
                }
            }
            if pending {
                for p in ex.obs.pending.iter_mut().chain(ex.obs.resolving.iter_mut()) {
                    p.source = NE;
                    p.subject_entity = NE;
                }
            }
            if picks {
                for p in ex.obs.picked.iter_mut() {
                    p.entity = NE;
                }
            }
            if known {
                for k in ex.obs.known.iter_mut() {
                    k.entity = NE;
                }
            }
            ex
        })
        .collect()
}

/// W1's rows for the entity pools set to zero: the pools then reach no output, so an entity's encoding counts only
/// where the remaining links read it.
fn without_pools(net: &CardNet<f64>) -> CardNet<f64> {
    let mut net = net.clone();
    let (x, h1, de) = (net.cfg.x_parts(), net.cfg.h1, net.cfg.d_ent);
    let w1 = net.array_mut("w1");
    for i in x.pools..x.pools + 4 * de {
        w1[i * h1..(i + 1) * h1].fill(0.0);
    }
    net
}

/// Each path into an entity's encoding checked alone (the pools cut, the other links removed), and the pending
/// ability's own e_a alone (the card layer's ability columns cut).
#[test]
fn each_path_into_an_encoding_matches_finite_differences() {
    let tokens = grad_table();
    let mut r = R::new(17);
    let examples = grad_batch(&mut r);
    let base = random_net(&tokens, grad_config(1), 23, 0.6);
    let (qw, vw) = (0.3, 0.7);
    let entity = ["we", "be"];
    let cases: [(&str, [bool; 4]); 5] = [
        ("moves only (actor and target)", [false, true, true, true]),
        ("pending abilities only (source and subject)", [true, false, true, true]),
        ("picks only", [true, true, false, true]),
        ("known facedown cards only (the permanent they are under)", [true, true, true, false]),
        ("no link at all", [true, true, true, true]),
    ];
    for (title, [m, p, k, f]) in cases {
        let mut net = without_pools(&base);
        let exs = strip(&examples, m, p, k, f);
        let batch: Vec<&Example> = exs.iter().collect();
        let checks = fd_check(&mut net, &tokens, &batch, qw, vw, &entity);
        print_checks(&format!("the entity layer through {title}:"), &checks);
        let live: usize = checks.iter().map(|c| c.live).sum();
        if title == "no link at all" {
            let (_, g) = net.loss_and_grads(&tokens, &batch, qw, vw);
            let we = net.layout.range(Layout::index("we").unwrap());
            assert!(g[we].iter().all(|&x| x == 0.0), "the entity layer got a gradient with every path to it cut");
        } else {
            assert!(live > 0, "{title}: no gradient reached the entity layer");
        }
    }
    // the pending ability's e_a alone: the card layer's ability-sum columns cut, so e_a reaches the loss only through
    // the pending abilities that read it
    let mut net = base.clone();
    let (dt, dc) = (net.cfg.d_tok, net.cfg.d_card);
    let wc = net.array_mut("wc");
    for i in dt..2 * dt {
        wc[i * dc..(i + 1) * dc].fill(0.0);
    }
    let batch: Vec<&Example> = examples.iter().collect();
    let checks = fd_check(&mut net, &tokens, &batch, qw, vw, &["wa", "ba", "ea"]);
    print_checks("the ability layer through the pending abilities only:", &checks);
    assert!(checks.iter().all(|c| c.live > 0), "the pending abilities' e_a passed no gradient");
}

#[test]
fn threads_change_only_the_order_of_the_sums() {
    let tokens = grad_table();
    let mut r = R::new(4);
    let examples = grad_batch(&mut r);
    let batch: Vec<&Example> = examples.iter().collect();
    let net = random_net(&tokens, grad_config(2), 8, 0.6);
    let (s1, g1) = net.loss_and_grads(&tokens, &batch, 0.5, 1.0);
    for threads in [2, 3, 4, 9] {
        let (s, g) = net.loss_and_grads_threads(&tokens, &batch, 0.5, 1.0, threads);
        for (a, b) in s1.values().iter().zip(s.values()) {
            assert!((a - b).abs() < 1e-12, "{threads} threads: statistics {a} vs {b}");
        }
        for (i, (a, b)) in g1.iter().zip(&g).enumerate() {
            assert!((a - b).abs() <= 1e-12 * (1.0 + a.abs()), "{threads} threads: gradient {i}: {a} vs {b}");
        }
        let (_, again) = net.loss_and_grads_threads(&tokens, &batch, 0.5, 1.0, threads);
        assert!(g.iter().zip(&again).all(|(a, b)| a.to_bits() == b.to_bits()));
    }
}

#[test]
fn f32_agrees_with_f64() {
    let tokens = grad_table();
    let mut r = R::new(31);
    let examples = grad_batch(&mut r);
    let batch: Vec<&Example> = examples.iter().collect();
    let net = random_net(&tokens, grad_config(3), 9, 0.6);
    let (s64, g64) = net.loss_and_grads(&tokens, &batch, 0.25, 1.3);
    let (s32, g32) = net.cast::<f32>().loss_and_grads(&tokens, &batch, 0.25, 1.3);
    for (a, b) in s64.values().iter().zip(s32.values()) {
        assert!((a - b).abs() < 1e-5, "{a} {b}");
    }
    for (i, (a, &b)) in g64.iter().zip(&g32).enumerate() {
        assert!((a - f64::from(b)).abs() < 1e-5 + 1e-4 * a.abs(), "gradient {i}: {a} {b}");
    }
}

/// The observation with its entities in another order (`perm[new] = old`) and every entity link renumbered.
fn permute(o: &Obs, moves: &[MoveObs], perm: &[usize]) -> (Obs, Vec<MoveObs>) {
    let mut inv = vec![0u16; perm.len()];
    for (new, &old) in perm.iter().enumerate() {
        inv[old] = new as u16;
    }
    let map = |e: u16| if e == NE { NE } else { inv[usize::from(e)] };
    let mut out = o.clone();
    out.entities = perm.iter().map(|&old| o.entities[old].clone()).collect();
    for e in out.entities.iter_mut() {
        e.at = map(e.at);
    }
    for p in out.pending.iter_mut().chain(out.resolving.iter_mut()) {
        p.source = map(p.source);
        p.subject_entity = map(p.subject_entity);
    }
    for p in out.picked.iter_mut() {
        p.entity = map(p.entity);
    }
    for k in out.known.iter_mut() {
        k.entity = map(k.entity);
    }
    let moves = moves.iter().map(|m| MoveObs { actor: map(m.actor), target: map(m.target), ..m.clone() }).collect();
    (out, moves)
}

#[test]
fn entity_order_changes_nothing() {
    let tokens = grad_table();
    let mut r = R::new(5);
    let examples = grad_batch(&mut r);
    let net = random_net(&tokens, grad_config(4), 10, 0.6);
    for ex in &examples {
        let n = ex.obs.entities.len();
        let perm: Vec<usize> = (0..n).rev().collect();
        let (o2, m2) = permute(&ex.obs, &ex.moves, &perm);
        let (v1, l1) = net.forward_batch(&tokens, &[(&ex.obs, ex.moves.as_slice())]);
        let (v2, l2) = net.forward_batch(&tokens, &[(&o2, m2.as_slice())]);
        assert!((v1[0] - v2[0]).abs() < 1e-12, "{} vs {}", v1[0], v2[0]);
        for (a, b) in l1[0].iter().zip(&l2[0]) {
            assert!((a - b).abs() < 1e-12, "{a} vs {b}");
        }
    }
}

/// The value and logits of one decision, by the training forward (f64) and by the inference tables (f32).
fn outputs(net: &CardNet<f64>, eval: &CardNetEval, tokens: &CardTokens, o: &Obs, moves: &[MoveObs]) -> (f64, Vec<f64>, f32, Vec<f32>) {
    let (v, l) = net.forward_batch(tokens, &[(o, moves)]);
    let (ve, le) = eval.evaluate(o, moves);
    (v[0], l[0].clone(), ve, le)
}

/// Two observations the network must read differently: the training forward and the inference tables both give
/// another value or logits.
fn assert_read_differently(net: &CardNet<f64>, eval: &CardNetEval, tokens: &CardTokens, a: &Obs, b: &Obs, moves: &[MoveObs], what: &str) {
    let (va, la, ea, lea) = outputs(net, eval, tokens, a, moves);
    let (vb, lb, eb, leb) = outputs(net, eval, tokens, b, moves);
    let train = (va - vb).abs() + la.iter().zip(&lb).map(|(x, y)| (x - y).abs()).sum::<f64>();
    let infer = f64::from((ea - eb).abs()) + lea.iter().zip(&leb).map(|(x, y)| f64::from((x - y).abs())).sum::<f64>();
    println!("{what}: |output difference| {train:.3e} (training forward), {infer:.3e} (inference tables)");
    assert!(train > 1e-6 && infer > 1e-6, "{what}: the network reads both alike ({train:.3e}, {infer:.3e})");
}

/// Gap 1 (an outside review): two decisions that differ only in which pick came first, the roles staying with the
/// order ("move damage from A to B" against "from B to A": the first pick is the origin, a `target_other` decision,
/// the second the destination, `target_harm`), reach the network as different inputs; the same picks listed in another
/// order of the list (each keeping its own order and role) read the same. Gap 2: a waiting Support reads differently
/// from an ability the table has no index for, and from a Shift return. Gap 3: a facedown card known under one copy
/// reads differently from the same card known under another copy, and from a float.
#[test]
fn picks_keywords_and_known_facedown_cards_reach_the_network() {
    let tokens = grad_table();
    let mut r = R::new(41);
    let examples = grad_batch(&mut r);
    // The design's widths (a 32-unit pick layer: with a handful of units all active, a sum of ReLU layers is linear in
    // its inputs and could not tell which pick has which role; a trained layer learns units that fire on a combination).
    let cfg = CardNetConfig { n_scalars: 3, n_kinds: 4, move_nums: 3, ..CardNetConfig::new(3, tokens.vocabulary.len(), false, 6) };
    let net = random_net(&tokens, cfg, 29, 0.3);
    let eval = net.cast::<f32>().evaluator(&tokens).expect("the tables");
    let base = &examples[0];
    let (target_other, target_harm) = (10u8, 8u8);
    let mut from_to = base.obs.clone();
    from_to.picked = vec![pick(0, target_other, 2, 1), pick(1, target_harm, 0, 4)];
    let mut to_from = base.obs.clone();
    to_from.picked = vec![pick(0, target_other, 0, 4), pick(1, target_harm, 2, 1)];
    assert_read_differently(&net, &eval, &tokens, &from_to, &to_from, &base.moves, "picks: from A to B against from B to A");
    let mut listed = from_to.clone();
    listed.picked.reverse();
    let (a, b) = (outputs(&net, &eval, &tokens, &from_to, &base.moves), outputs(&net, &eval, &tokens, &listed, &base.moves));
    assert!((a.0 - b.0).abs() < 1e-12 && (a.2 - b.2).abs() < 1e-6, "the list's order is not the picks' order");
    // the same cards in the same order with the roles swapped
    let mut roles = from_to.clone();
    roles.picked = vec![pick(0, target_harm, 2, 1), pick(1, target_other, 0, 4)];
    assert_read_differently(&net, &eval, &tokens, &from_to, &roles, &base.moves, "picks: roles swapped");
    // the fifth and later picks share one order slot ("later"), each still with its own role
    let mut late = from_to.clone();
    late.picked[1].order = 7;
    let mut later = from_to.clone();
    later.picked[1].order = 4;
    let (x, y) = (outputs(&net, &eval, &tokens, &late, &base.moves), outputs(&net, &eval, &tokens, &later, &base.moves));
    assert!((x.0 - y.0).abs() < 1e-12, "picks past the first four read alike by order");
    assert_read_differently(&net, &eval, &tokens, &from_to, &later, &base.moves, "picks: second against later");

    // gap 2: the pending abilities
    let mut support = base.obs.clone();
    support.pending = vec![pending_kw(3, "Support", false, 4)];
    let mut unknown = support.clone();
    unknown.pending[0].keyword = NO_KEYWORD;
    let mut shift = support.clone();
    shift.pending[0].keyword = KEYWORDS.iter().position(|k| *k == "Shift").unwrap() as u8;
    assert_read_differently(&net, &eval, &tokens, &support, &unknown, &base.moves, "pending: Support against no keyword");
    assert_read_differently(&net, &eval, &tokens, &support, &shift, &base.moves, "pending: Support against a Shift return");
    // an ability with its own index reads its e_a, whatever keyword it is said to be
    let mut indexed = support.clone();
    indexed.pending[0].ability = 1;
    let mut indexed_kw = indexed.clone();
    indexed_kw.pending[0].keyword = NO_KEYWORD;
    let (p, q) = (outputs(&net, &eval, &tokens, &indexed, &base.moves), outputs(&net, &eval, &tokens, &indexed_kw, &base.moves));
    assert!((p.0 - q.0).abs() < 1e-12, "an indexed ability reads its own e_a");

    // gap 3: a facedown card known under one copy, under another, or as a float
    let mut under3 = base.obs.clone();
    under3.known = vec![known_under(6, true, 3)];
    let mut under0 = under3.clone();
    under0.known[0].entity = 0;
    let mut float = under3.clone();
    float.known[0] = known(6, true, KZ_UNDER, NO_POSITION);
    let mut rest = under3.clone();
    rest.known[0] = known(6, true, KZ_PLAY_REST, NO_POSITION);
    assert_read_differently(&net, &eval, &tokens, &under3, &under0, &base.moves, "known: under one copy against another");
    assert_read_differently(&net, &eval, &tokens, &under3, &float, &base.moves, "known: under a copy against somewhere under");
    assert_read_differently(&net, &eval, &tokens, &float, &rest, &base.moves, "known: under against the Play zone out of play");
}

// ------------------------------------------------------------------ inference against training
/// Two random 15-card decks.
fn decks(r: &mut R, n_cards: usize) -> (Vec<CardIx>, Vec<CardIx>) {
    let mut deck = || -> Vec<CardIx> { (0..15).map(|_| r.below(n_cards) as CardIx).collect() };
    (deck(), deck())
}

/// The shape of a realistic observation.
#[derive(Clone, Copy)]
struct Shape {
    /// Entities, alternating sides; the last two are locations (one each), and characters may be at their side's.
    ents: usize,
    /// hand_me, discard_me, discard_opp, unseen_me, unseen_opp.
    sizes: [usize; N_ZONES],
    known: usize,
    pending: usize,
    resolving: bool,
    picked: usize,
    moves: usize,
}

const GAME: Shape = Shape { ents: 12, sizes: [7, 10, 10, 40, 45], known: 8, pending: 1, resolving: true, picked: 0, moves: 20 };

/// An observation shaped like a game position, from two 15-card decks (so copies repeat): entities with numbers like an
/// encoder's, some characters at their side's location, some with a card under them; sorted zones; known cards
/// (own inks, own deck positions, their known hand cards); pending abilities of real ability indexes; picks; moves
/// acting with my characters and on others.
fn realistic(r: &mut R, cfg: &CardNetConfig, tokens: &CardTokens, (mine_deck, their_deck): &(Vec<CardIx>, Vec<CardIx>), s: Shape)
             -> (Obs, Vec<MoveObs>) {
    let scalars: Vec<f32> = (0..cfg.n_scalars).map(|_| if r.chance(0.4) { r.f() as f32 } else { 0.0 }).collect();
    let ne = s.ents;
    let locations = if ne >= 4 { [ne - 2, ne - 1] } else { [usize::MAX, usize::MAX] };
    let mut entities = Vec::new();
    for e in 0..ne {
        let mine = e % 2 == 0;
        let pool = if mine { mine_deck } else { their_deck };
        let is_loc = locations.contains(&e);
        let own_loc = locations.iter().copied().find(|&l| l != usize::MAX && (l % 2 == 0) == mine);
        let at = match own_loc {
            Some(l) if !is_loc && r.chance(0.3) => l as u16,
            _ => NE,
        };
        let mut d = [0f32; ENTITY_DYN];
        d[SIDE_ME] = f32::from(u8::from(mine));
        d[if is_loc { TYPE_LOCATION } else { TYPE_CHARACTER }] = 1.0;
        d[READY] = f32::from(u8::from(r.chance(0.6)));
        d[DRY] = f32::from(u8::from(r.chance(0.8)));
        for i in 6..12 {
            d[i] = (r.range(0, 8) as f32) / 10.0;
        }
        for i in 12..22 {
            if r.chance(0.12) {
                d[i] = 1.0;
            }
        }
        for i in 22..37 {
            if r.chance(0.04) {
                d[i] = 1.0;
            }
        }
        d[AT_LOCATION] = f32::from(u8::from(at != NE));
        let under: Vec<CardIx> = if !is_loc && r.chance(0.15) { (0..r.range(1, 2)).map(|_| pool[r.below(15)]).collect() } else { vec![] };
        entities.push(Entity { card: pool[r.below(15)], mine, at, under, dyn_: d });
    }
    let from = |r: &mut R, pool: &[CardIx], n: usize| -> Vec<CardIx> {
        let mut v: Vec<CardIx> = (0..n).map(|_| pool[r.below(pool.len())]).collect();
        v.sort_unstable();
        v
    };
    let mine_zone = [true, true, false, true, false];
    let zones: [Vec<CardIx>; N_ZONES] = std::array::from_fn(|k| from(r, if mine_zone[k] { mine_deck } else { their_deck }, s.sizes[k]));
    let mut known_cards: Vec<KnownCard> = (0..s.known)
        .map(|_| {
            if ne > 0 && r.chance(0.15) {
                // a facedown card known under a particular permanent
                let e = r.below(ne);
                let mine = entities[e].mine;
                known_under(if mine { mine_deck[r.below(15)] } else { their_deck[r.below(15)] }, mine, e as u16)
            } else if r.chance(0.7) {
                let (zones, position) = if r.chance(0.7) { (KZ_INK, NO_POSITION) } else { (KZ_DECK, r.range(0, 5) as u8) };
                known(mine_deck[r.below(15)], true, zones, position)
            } else {
                let zones = [KZ_HAND, KZ_DECK | KZ_HAND, KZ_PLAY_REST, KZ_DECK | KZ_UNDER][r.below(4)];
                known(their_deck[r.below(15)], false, zones, NO_POSITION)
            }
        })
        .collect();
    known_cards.sort_by_key(|k| (k.mine, k.card, k.zones, k.position, k.entity));
    let ability_of = |r: &mut R, card: CardIx| -> u8 {
        let n = tokens.abilities[usize::from(card)].len();
        if n == 0 { NO_ABILITY } else { r.below(n) as u8 }
    };
    let pend = |r: &mut R| -> Pending {
        let mine = r.chance(0.5);
        let card = if mine { mine_deck[r.below(15)] } else { their_deck[r.below(15)] };
        let ability = ability_of(r, card);
        let source = if ne > 0 && r.chance(0.6) { r.below(ne) as u16 } else { NE };
        let (subject, subject_entity) = if ne > 0 && r.chance(0.5) {
            let e = r.below(ne);
            (entities[e].card, e as u16)
        } else if r.chance(0.5) {
            (their_deck[r.below(15)], NE)
        } else {
            (N, NE)
        };
        if ability == NO_ABILITY && r.chance(0.5) {
            // Support, say: a keyword's ability with no index of its own
            return Pending { keyword: r.below(KEYWORDS.len()) as u8, ..pending(card, ability, mine, source, subject, subject_entity) };
        }
        pending(card, ability, mine, source, subject, subject_entity)
    };
    let pending_list: Vec<Pending> = (0..s.pending).map(|_| pend(r)).collect();
    let resolving = if s.resolving { Some(pend(r)) } else { None };
    let picked: Vec<Pick> = (0..s.picked)
        .map(|k| {
            let role = r.below(PICK_ROLES) as u8;
            if ne > 0 && r.chance(0.7) {
                let e = r.below(ne);
                pick(k as u8, role, entities[e].card, e as u16)
            } else {
                pick(k as u8, role, mine_deck[r.below(15)], NE)
            }
        })
        .collect();
    let my_chars: Vec<usize> = (0..ne).filter(|&e| e % 2 == 0 && !locations.contains(&e)).collect();
    let moves = (0..s.moves)
        .map(|_| {
            let mut cards = [NO_CARD; MOVE_CARDS];
            let mut actor = NE;
            if !my_chars.is_empty() && r.chance(0.7) {
                let e = my_chars[r.below(my_chars.len())];
                actor = e as u16;
                cards[0] = entities[e].card;
            } else if r.chance(0.9) {
                cards[0] = mine_deck[r.below(15)];
            }
            let target = if ne > 0 && r.chance(0.3) { r.below(ne) as u16 } else { NE };
            if target != NE {
                cards[1] = entities[usize::from(target)].card;
            }
            for (s, p) in [(2, 0.15), (3, 0.25), (4, 0.1)] {
                if r.chance(p) {
                    cards[s] = if r.chance(0.7) { mine_deck[r.below(15)] } else { their_deck[r.below(15)] };
                }
            }
            MoveObs { kind: r.below(cfg.n_kinds) as u8, cards, actor, target,
                      nums: (0..cfg.move_nums).map(|_| if r.chance(0.15) { r.f() as f32 } else { 0.0 }).collect() }
        })
        .collect();
    (Obs { scalars, entities, zones, known: known_cards, pending: pending_list, resolving, picked , effects: None }, moves)
}

/// A fresh default-size network with its zero arrays (output layers, biases) made nonzero, so values and logits are not
/// trivially zero.
fn lively(tokens: &CardTokens, cfg: CardNetConfig, seed: u64) -> CardNet {
    let mut net = CardNet::init(cfg, tokens).expect("a network");
    let mut r = R::new(seed);
    for (name, scale) in [("wv", 0.05), ("bv", 0.1), ("wp", 0.3), ("ba", 0.1), ("bc", 0.1), ("be", 0.1), ("bknown", 0.1), ("bpend", 0.1),
                          ("bpick", 0.1), ("b1", 0.1), ("b2", 0.1), ("bp", 0.1)] {
        for x in net.array_mut(name) {
            *x = (r.normal() * scale) as f32;
        }
    }
    net
}

#[test]
fn inference_tables_give_the_training_forward() {
    let tokens = CardTokens::builtin();
    let cfg = CardNetConfig::new(120, tokens.vocabulary.len(), false, 11);
    let net = lively(&tokens, cfg.clone(), 5);
    let t0 = Instant::now();
    let eval = net.evaluator(&tokens).expect("the tables");
    println!("CardNetEval::new: {:.1} ms, tables {:.1} MB", t0.elapsed().as_secs_f64() * 1e3, eval.table_bytes() as f64 / 1e6);
    let mut r = R::new(77);
    let positions: Vec<(Obs, Vec<MoveObs>)> = (0..64)
        .map(|k| {
            let d = decks(&mut r, tokens.len());
            let shape = Shape { ents: if k % 9 == 0 { 0 } else { r.range(1, 16) },
                                sizes: std::array::from_fn(|z| r.range(0, [9, 12, 12, 45, 50][z])),
                                known: r.range(0, 10), pending: r.range(0, 3), resolving: r.chance(0.5), picked: r.range(0, 6),
                                moves: if k % 13 == 0 { 0 } else { r.range(1, 32) } };
            realistic(&mut r, &cfg, &tokens, &d, shape)
        })
        .collect();
    let batch: Vec<(&Obs, &[MoveObs])> = positions.iter().map(|(o, m)| (o, m.as_slice())).collect();
    let (values, logits) = net.forward_batch(&tokens, &batch);
    let (mut dv, mut dl, mut max_logit, mut n_logits) = (0f32, 0f32, 0f32, 0usize);
    for (k, (o, m)) in positions.iter().enumerate() {
        let (v, l) = eval.evaluate(o, m);
        assert_eq!(l.len(), m.len());
        dv = dv.max((v - values[k]).abs());
        for (a, b) in l.iter().zip(&logits[k]) {
            dl = dl.max((a - b).abs());
            max_logit = max_logit.max(b.abs());
            n_logits += 1;
        }
        // a batch of one reads its cards exactly as the whole batch does
        let (v1, l1) = net.forward_batch(&tokens, &[(o, m.as_slice())]);
        assert_eq!(v1[0].to_bits(), values[k].to_bits());
        assert!(l1[0].iter().zip(&logits[k]).all(|(a, b)| a.to_bits() == b.to_bits()));
    }
    let spread = values.iter().fold(0f32, |a, v| a.max(v.abs()));
    let with = |f: &dyn Fn(&Obs) -> bool| positions.iter().filter(|(o, _)| f(o)).count();
    println!("{} positions ({} with known cards, {} with a known facedown card under a permanent, {} with pending abilities, {} with a \
              keyword's, {} resolving, {} with picks, {} with five or more picks, {} with location links), {n_logits} logits: max \
              |value difference| {dv:.3e} (values up to {spread:.3}), max |logit difference| {dl:.3e} (logits up to {max_logit:.3})",
             positions.len(), with(&|o| !o.known.is_empty()), with(&|o| o.known.iter().any(|k| k.entity != NE)), with(&|o| !o.pending.is_empty()),
             with(&|o| o.pending.iter().chain(o.resolving.iter()).any(|p| p.keyword != NO_KEYWORD)), with(&|o| o.resolving.is_some()),
             with(&|o| !o.picked.is_empty()), with(&|o| o.picked.len() >= 5), with(&|o| o.entities.iter().any(|e| e.at != NE)));
    assert!(with(&|o| o.known.iter().any(|k| k.entity != NE)) > 3 && with(&|o| o.picked.len() >= 5) > 3
                && with(&|o| o.pending.iter().chain(o.resolving.iter()).any(|p| p.keyword != NO_KEYWORD)) > 3,
            "the positions exercise every new input");
    assert!(spread > 0.05 && max_logit > 0.5, "outputs too small to compare");
    assert!(dv <= 1e-5, "value difference {dv}");
    assert!(dl <= 1e-5, "logit difference {dl}");
    assert!(eval.card_embedding(NO_CARD).iter().all(|&x| x == 0.0));
}

// ------------------------------------------------------------------ the file
#[test]
fn save_and_load_round_trip() {
    let tokens = CardTokens::builtin();
    let cfg = CardNetConfig::new(57, tokens.vocabulary.len(), true, 99);
    let net = lively(&tokens, cfg.clone(), 6);
    let dir = std::env::temp_dir().join(format!("cardnet-model-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let path = dir.join("net.json");
    net.save(&path, vec![("made_by".into(), J::str("tests/cardnet_model.rs"))]).expect("saved");
    let back = CardNet::load(&path).expect("loaded");
    assert_eq!(back.cfg, cfg);
    assert_eq!(back.vocabulary, tokens.vocabulary);
    assert_eq!(back.graph_sha256, tokens.graph_sha256);
    assert_eq!(back.layout, net.layout);
    assert!(back.params.iter().zip(&net.params).all(|(a, b)| a.to_bits() == b.to_bits()));
    let h = read_header(&path).unwrap();
    assert_eq!(h["format"], FORMAT);
    assert_eq!(h["config"]["seed"], 99);
    assert_eq!(h["config"]["d_known"], cfg.d_known);
    assert_eq!(h["config"]["d_pend"], cfg.d_pend);
    assert_eq!(h["config"]["d_pick"], cfg.d_pick);
    assert_eq!(h["config"]["move_nums"], cfg.move_nums);
    assert_eq!(h["vocabulary"].as_array().unwrap().len(), tokens.vocabulary.len());
    assert_eq!(h["made_by"], "tests/cardnet_model.rs");
    let x = cfg.x_parts().len;
    assert_eq!(h["shapes"]["w1"], serde_json::json!([cfg.h1, x]));
    assert_eq!(h["shapes"]["wpend"], serde_json::json!([cfg.d_pend, cfg.pend_parts().len]));
    assert_eq!(h["shapes"]["wpick"], serde_json::json!([cfg.d_pick, cfg.pick_parts().len]));
    assert_eq!(h["shapes"]["wknown"], serde_json::json!([cfg.d_known, cfg.known_parts().len]));
    assert_eq!(h["shapes"]["eh"], serde_json::json!([cfg.vocab, cfg.d_tok]));
    // the file holds weight matrices [out][in]: w1's (j, i) is the memory layout's [i][j]
    let bin = std::fs::read(dir.join("net.bin")).unwrap();
    let off = h["arrays"]["w1"][0].as_u64().unwrap() as usize;
    let file = |k: usize| f32::from_le_bytes(bin[4 * k..4 * k + 4].try_into().unwrap());
    let w1 = net.array("w1");
    for (j, i) in [(0, 0), (3, 17), (cfg.h1 - 1, x - 1)] {
        assert_eq!(file(off + j * x + i).to_bits(), w1[i * cfg.h1 + j].to_bits());
    }
    let (a, b) = (net.evaluator(&tokens).unwrap(), back.evaluator(&tokens).unwrap());
    let mut r = R::new(3);
    for _ in 0..8 {
        let d = decks(&mut r, tokens.len());
        let (o, m) = realistic(&mut r, &cfg, &tokens, &d, Shape { moves: 12, ..GAME });
        let ((v1, l1), (v2, l2)) = (a.evaluate(&o, &m), b.evaluate(&o, &m));
        assert_eq!(v1.to_bits(), v2.to_bits());
        assert!(l1.iter().zip(&l2).all(|(x, y)| x.to_bits() == y.to_bits()));
    }
    let mut bad = bin.clone();
    bad[1234] ^= 1;
    std::fs::write(dir.join("net.bin"), &bad).unwrap();
    let e = CardNet::load(&path).unwrap_err();
    assert!(e.contains("sha256"), "{e}");
    std::fs::write(dir.join("net.bin"), &bin).unwrap();
    assert!(CardNet::load(&path).is_ok());
    let other = table(&(0..tokens.vocabulary.len()).map(|t| format!("x{t}")).collect::<Vec<_>>(), &[(vec![0], vec![])]);
    assert!(back.evaluator(&other).is_err());
    assert!(CardNet::init(cfg.clone(), &grad_table()).is_err(), "a vocabulary of another size");
    assert!(net.save(&dir.join("x.json"), vec![("config".into(), J::Null)]).is_err());
    std::fs::remove_dir_all(&dir).ok();
}

// ------------------------------------------------------------------ Adam and determinism
#[test]
fn adam_is_az_train_s_arithmetic() {
    use lorcana_planner::az_train::{Adam as AzAdam, Net};
    let tokens = grad_table();
    let mut net = CardNet::init(grad_config(5), &tokens).unwrap();
    let mut az = Net::<f32>::zeros(1, 1, 1, 1, 1);
    // wa is a decayed matrix (as az's w1), ba a bias (as az's b1)
    net.array_mut("wa")[0] = 2.0;
    net.array_mut("ba")[0] = 2.0;
    az.w1t[0] = 2.0;
    az.b1[0] = 2.0;
    let (wa, ba) = (net.layout.range(Layout::index("wa").unwrap()).start, net.layout.range(Layout::index("ba").unwrap()).start);
    let (eh_before, wa1_before) = (net.array("eh").to_vec(), net.array("wa")[1]);
    let (mut a, mut b) = (Adam::new(&net), AzAdam::new(&az));
    for gv in [0.5f32, -0.25, 0.125, 3.0] {
        let mut g = vec![0f32; net.params.len()];
        g[wa] = gv;
        g[ba] = gv;
        let mut ga = Net::<f32>::zeros(1, 1, 1, 1, 1);
        ga.w1t[0] = gv;
        ga.b1[0] = gv;
        a.update(&mut net, &mut g, 1e-3, 1e-4);
        b.update(&mut az, &mut ga, 1e-3, 1e-4);
        assert_eq!(net.array("wa")[0].to_bits(), az.w1t[0].to_bits());
        assert_eq!(net.array("ba")[0].to_bits(), az.b1[0].to_bits());
        assert_eq!(g[wa].to_bits(), ga.w1t[0].to_bits(), "the decay is added to the gradient, as az_train does");
    }
    assert_ne!(net.array("wa")[1], wa1_before);
    assert_eq!(net.array("eh"), &eh_before[..]);
}

/// The synthetic task's card table: 48 cards, header tokens h:0..h:29, ability tokens a:0..a:39; cards 0-9 carry a:STAR
/// in an ability.
struct Task {
    tokens: CardTokens,
    star: Vec<bool>,
}

fn task_table(seed: u64) -> Task {
    let mut r = R::new(seed);
    let mut vocab: Vec<String> = (0..30).map(|t| format!("h:{t}")).collect();
    vocab.extend((0..40).map(|t| format!("a:{t}")));
    vocab.push("a:STAR".into());
    let star_tok = 70u32;
    let n = 48;
    let mut cards = Vec::new();
    let mut star = vec![false; n];
    for (i, is_star) in star.iter_mut().enumerate() {
        let pick = |r: &mut R, lo: u32, count: u32, k: usize| -> Vec<u32> {
            let mut v: Vec<u32> = Vec::new();
            while v.len() < k {
                let t = lo + r.below(count as usize) as u32;
                if !v.contains(&t) {
                    v.push(t);
                }
            }
            v
        };
        let k = r.range(3, 5);
        let header = pick(&mut r, 0, 30, k);
        let mut abilities: Vec<Vec<u32>> = (0..r.range(0, 2)).map(|_| { let k = r.range(2, 4); pick(&mut r, 30, 40, k) }).collect();
        if i < 10 {
            if abilities.is_empty() {
                abilities.push(pick(&mut r, 30, 40, 2));
            }
            let a = r.below(abilities.len());
            abilities[a].push(star_tok);
            *is_star = true;
        }
        cards.push((header, abilities));
    }
    Task { tokens: table(&vocab, &cards), star }
}

#[derive(Clone, Copy, PartialEq, Debug)]
enum Case {
    /// One of my STAR cards is ready; the policy must quest with that copy.
    Positive,
    /// A positive with an exerted twin (the same card) beside the ready copy: their moves have the same kind and cards,
    /// so only the actor's encoding tells them apart.
    Twin,
    /// A STAR card of mine exerted beside a ready card of mine without it: +1 for a network that does not bind the
    /// token to the entity.
    Split,
    Negative,
}

fn task_entity(r: &mut R, card: CardIx, mine: bool, ready: bool) -> Entity {
    let mut d = [0f32; ENTITY_DYN];
    d[SIDE_ME] = f32::from(u8::from(mine));
    d[TYPE_CHARACTER] = 1.0;
    d[READY] = f32::from(u8::from(ready));
    d[DRY] = f32::from(u8::from(r.chance(0.7)));
    d[6] = (r.f() * 0.3) as f32;
    d[7] = (r.f() * 0.6) as f32;
    d[8] = (r.f() * 0.8) as f32;
    d[10] = (r.f() * 0.6) as f32;
    d[11] = (r.f() * 0.8) as f32;
    for i in 12..19 {
        if r.chance(0.1) {
            d[i] = 1.0;
        }
    }
    Entity { card, mine, at: NE, under: vec![], dyn_: d }
}

/// One decision of the synthetic task: the value target is +1 when exactly one of my entities carries a STAR card and
/// is ready, else -1 (none); the moves quest with each of my entities (kind 0, its card, it as the actor) or pass
/// (kind 1); the visits go to the ready STAR copy's quest in a positive, to the pass otherwise.
fn task_example(r: &mut R, t: &Task, cfg: &CardNetConfig) -> (Example, Case) {
    let n = t.tokens.len();
    let stars: Vec<CardIx> = (0..n).filter(|&i| t.star[i]).map(|i| i as CardIx).collect();
    let plain: Vec<CardIx> = (0..n).filter(|&i| !t.star[i]).map(|i| i as CardIx).collect();
    let label = r.chance(0.5);
    let (n_mine, n_opp) = (r.range(1, 5), r.range(0, 5));
    let mut entities: Vec<Entity> = (0..n_mine + n_opp)
        .map(|e| {
            let card = r.below(n) as CardIx;
            let ready = r.chance(0.5);
            task_entity(r, card, e < n_mine, ready)
        })
        .collect();
    let star_ready = |e: &Entity| t.star[usize::from(e.card)] && e.dyn_[READY] == 1.0;
    // no qualifying entity of mine, then add what the case needs
    for e in entities.iter_mut().take(n_mine) {
        if star_ready(e) {
            e.dyn_[READY] = 0.0;
        }
    }
    let case;
    if label {
        let i = r.below(n_mine);
        entities[i].card = stars[r.below(stars.len())];
        entities[i].dyn_[READY] = 1.0;
        if n_mine >= 2 && r.chance(0.5) {
            let j = (i + 1 + r.below(n_mine - 1)) % n_mine;
            entities[j].card = entities[i].card;
            entities[j].dyn_[READY] = 0.0;
            case = Case::Twin;
        } else {
            case = Case::Positive;
        }
    } else if n_mine >= 2 && r.chance(0.6) {
        let a = r.below(n_mine);
        let b = (a + 1 + r.below(n_mine - 1)) % n_mine;
        entities[a].card = stars[r.below(stars.len())];
        entities[a].dyn_[READY] = 0.0;
        entities[b].card = plain[r.below(plain.len())];
        entities[b].dyn_[READY] = 1.0;
        case = Case::Split;
    } else {
        case = Case::Negative;
    }
    let qualifying: Vec<usize> = (0..n_mine).filter(|&e| star_ready(&entities[e])).collect();
    assert_eq!(qualifying.len(), usize::from(label));
    let sizes = [r.range(3, 7), r.range(0, 8), r.range(0, 8), r.range(10, 30), r.range(10, 30)];
    let zones: [Vec<CardIx>; N_ZONES] = std::array::from_fn(|k| {
        let mut v: Vec<CardIx> = (0..sizes[k]).map(|_| r.below(n) as CardIx).collect();
        v.sort_unstable();
        v
    });
    let nums = |r: &mut R| -> Vec<f32> { (0..cfg.move_nums).map(|_| if r.chance(0.05) { r.f() as f32 } else { 0.0 }).collect() };
    let mut moves: Vec<MoveObs> = (0..n_mine)
        .map(|e| MoveObs { kind: 0, cards: [entities[e].card, N, N, N, N], actor: e as u16, target: NE, nums: nums(r) })
        .collect();
    moves.push(MoveObs { kind: 1, cards: [N; MOVE_CARDS], actor: NE, target: NE, nums: nums(r) });
    let target = qualifying.first().copied().unwrap_or(n_mine);
    let visits = (0..moves.len()).map(|m| if m == target { 20.0 } else { 1.0 }).collect();
    let z = if label { 1.0 } else { -1.0 };
    let scalars = (0..cfg.n_scalars).map(|_| r.f() as f32).collect();
    (Example { obs: Obs { scalars, entities, zones, known: vec![], pending: vec![], resolving: None, picked: vec![] , effects: None }, moves, visits, z,
               q: 0.8 * z }, case)
}

#[test]
fn training_is_deterministic_for_a_seed() {
    let task = task_table(1);
    let cfg = CardNetConfig { d_tok: 8, d_card: 12, d_ent: 16, d_known: 8, d_pend: 8, d_pick: 8, h1: 32, h2: 16, p: 8,
                              ..CardNetConfig::new(8, task.tokens.vocabulary.len(), false, 4) };
    let mut r = R::new(2);
    let examples: Vec<Example> = (0..120).map(|_| task_example(&mut r, &task, &cfg).0).collect();
    let run = |cfg: &CardNetConfig, seed: u64, threads: usize| -> CardNet {
        let mut net = CardNet::init(cfg.clone(), &task.tokens).unwrap();
        let mut adam = Adam::new(&net);
        let o = TrainOpts { steps: 12, batch: 16, lr: 1e-3, wd: 1e-4, value_weight: 1.0, q_weight: 0.5, seed, threads };
        train(&mut net, &mut adam, &task.tokens, &examples, &o, &mut |_, _| {});
        net
    };
    let bits = |n: &CardNet| n.params.iter().map(|x| x.to_bits()).collect::<Vec<u32>>();
    let a = run(&cfg, 7, 1);
    assert_eq!(bits(&a), bits(&run(&cfg, 7, 1)), "same seed, same data, same parameters");
    assert_eq!(bits(&run(&cfg, 7, 3)), bits(&run(&cfg, 7, 3)), "and for a given thread count");
    assert_ne!(bits(&a), bits(&run(&cfg, 8, 1)), "another batch seed");
    let other = CardNetConfig { seed: 5, ..cfg.clone() };
    assert_ne!(bits(&a), bits(&run(&other, 7, 1)), "another initialisation seed");
    assert_ne!(bits(&a), bits(&CardNet::init(cfg.clone(), &task.tokens).unwrap()), "training changed the parameters");
    // self-play records train exactly as the same decisions given as examples
    let records: Vec<ObsRecord> = examples
        .iter()
        .enumerate()
        .map(|(k, e)| ObsRecord { game: k as u64, ply: 0, mover: 0, legal: e.moves.len() as u16, root_value: e.q, z: e.z, played: 0, origin: Default::default(), obs: e.obs.clone(),
                                  moves: e.moves.clone(), visits: e.visits.iter().map(|&v| v as u16).collect() })
        .collect();
    let mut net = CardNet::init(cfg.clone(), &task.tokens).unwrap();
    let mut adam = Adam::new(&net);
    let o = TrainOpts { steps: 12, batch: 16, lr: 1e-3, wd: 1e-4, value_weight: 1.0, q_weight: 0.5, seed: 7, threads: 1 };
    train(&mut net, &mut adam, &task.tokens, &records, &o, &mut |_, _| {});
    assert_eq!(bits(&a), bits(&net), "records and examples train alike");
}

// ------------------------------------------------------------------ learning
#[test]
fn learns_which_entity_carries_an_ability() {
    let task = task_table(42);
    let cfg = CardNetConfig::new(8, task.tokens.vocabulary.len(), false, 13);
    let mut r = R::new(1);
    let train_set: Vec<Example> = (0..3000).map(|_| task_example(&mut r, &task, &cfg).0).collect();
    let held: Vec<(Example, Case)> = (0..1000).map(|_| task_example(&mut r, &task, &cfg)).collect();
    let held_ex: Vec<&Example> = held.iter().map(|(e, _)| e).collect();
    let mut net = CardNet::init(cfg.clone(), &task.tokens).unwrap();
    let before = net.stats(&task.tokens, &held_ex, 0.0, 1.0);
    let mut adam = Adam::new(&net);
    let o = TrainOpts { steps: 600, batch: 64, lr: 2e-3, wd: 1e-4, value_weight: 1.0, q_weight: 0.0, seed: 9, threads: 2 };
    let t0 = Instant::now();
    let running = train(&mut net, &mut adam, &task.tokens, &train_set, &o, &mut |step, s| {
        if step % 100 == 0 {
            println!("  step {step}: value {:.4} policy {:.4} top-1 {:.3}", s.value_loss, s.policy_loss, s.top1_agree);
        }
    });
    let secs = t0.elapsed().as_secs_f64();
    let after = net.stats(&task.tokens, &held_ex, 0.0, 1.0);
    let eval = net.evaluator(&task.tokens).unwrap();
    // per case: the value's sign, and the policy's top move against the visited one
    let mut by_case = [(0usize, 0usize, 0usize); 4];
    for (ex, case) in &held {
        let (v, l) = eval.evaluate(&ex.obs, &ex.moves);
        let best = (0..l.len()).fold(0, |b, m| if l[m] > l[b] { m } else { b });
        let want = (0..ex.visits.len()).fold(0, |b, m| if ex.visits[m] > ex.visits[b] { m } else { b });
        let k = *case as usize;
        by_case[k].0 += usize::from((v > 0.0) == (ex.z > 0.0));
        by_case[k].1 += usize::from(best == want);
        by_case[k].2 += 1;
    }
    let acc = |k: usize, i: usize| [by_case[k].0, by_case[k].1][i] as f64 / by_case[k].2.max(1) as f64;
    let all = by_case.iter().map(|c| c.0).sum::<usize>() as f64 / held.len() as f64;
    println!("trained {} steps of {} in {secs:.1} s ({:.0} decisions/s; running value {:.4})", o.steps, o.batch,
             (o.steps * o.batch) as f64 / secs, running.value_loss);
    println!("held out (1000): value loss {:.4} -> {:.4}; policy loss {:.4} -> {:.4} (target entropy {:.4})", before.value_loss,
             after.value_loss, before.policy_loss, after.policy_loss, after.target_entropy);
    for (k, name) in ["positives", "twins (exerted copy beside)", "split negatives", "other negatives"].iter().enumerate() {
        println!("  {name:<28} {:>4}: value sign {:.3}, policy picks the visited move {:.3}", by_case[k].2, acc(k, 0), acc(k, 1));
    }
    assert!(after.value_loss < 0.25 * before.value_loss, "value loss {} -> {}", before.value_loss, after.value_loss);
    assert!(all > 0.9 && acc(Case::Split as usize, 0) > 0.85, "accuracy {all}, split negatives {}", acc(Case::Split as usize, 0));
    assert!(acc(Case::Twin as usize, 1) > 0.9, "the twins' quests: {}", acc(Case::Twin as usize, 1));
    assert!(after.policy_loss < before.policy_loss - 0.5, "policy loss {} -> {}", before.policy_loss, after.policy_loss);
}

// ------------------------------------------------------------------ speed
mod speed {
    use super::*;
    use lorcana_engine::{CardDb, Game, Opening, Outcome, Rng};
    use lorcana_planner::az::{move_codes, move_dim, AzNet, MoveCode, Scratch, MOVES_V4, NET_FORMAT};
    use lorcana_planner::encode::Encoder;
    use std::sync::Arc;

    const CORE_POOL: &str = include_str!("../../../data/core_pool.txt");

    /// Two inks, 60 cards from four copies of each Core pool card of those inks (tests/az_eval_exact.rs).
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
            return copies;
        }
    }

    /// Positions with at least `moves` legal moves from random-play games, encoded, with their first `moves` codes.
    fn az_positions(enc: &Encoder, want: usize, moves: usize) -> Vec<(Vec<f32>, Vec<MoveCode>)> {
        let db: Arc<CardDb> = lorcana_engine::db();
        let mut pool: Vec<u16> = CORE_POOL
            .lines()
            .map(str::trim)
            .filter(|l| !l.is_empty())
            .filter_map(|name| db.get(name))
            .filter(|&id| db.cards[id as usize].implemented && db.cards[id as usize].inks != 0)
            .collect();
        pool.sort_unstable();
        pool.dedup();
        let mut out = Vec::new();
        let mut seed = 0x5eed_0001u64;
        while out.len() < want {
            let mut rng = Rng::new(seed);
            let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
            let mut g = Game::begin(db.clone(), &a, &b, seed, Opening::Keep);
            seed += 1;
            for _ in 0..400 {
                if g.outcome() != Outcome::Ongoing || out.len() >= want {
                    break;
                }
                let legal = g.legal();
                if legal.len >= moves && rng.gen_index(3) == 0 {
                    let me = g.to_move();
                    let mut x = vec![0f32; enc.dim()];
                    enc.position(&g, me, &mut x);
                    let mut codes = Vec::new();
                    move_codes(&g, me, enc, legal.as_slice(), MOVES_V4, &mut codes);
                    codes.truncate(moves);
                    out.push((x, codes));
                }
                let m = legal.as_slice()[rng.gen_index(legal.len)];
                g.apply(m);
            }
        }
        out
    }

    /// A random network file of the champion's widths (256, 128, p 64, move features 4) for `enc`.
    fn write_az_net(dir: &std::path::Path, enc: &Encoder) -> std::path::PathBuf {
        let (d, md, h1, h2, p) = (enc.dim(), move_dim(enc.card_dim(), MOVES_V4), 256, 128, 64);
        let mut r = R::new(0xa2);
        let mut v = |n: usize, scale: f64| -> Vec<f32> { (0..n).map(|_| (r.normal() * scale) as f32).collect() };
        let arrays: Vec<(&str, Vec<f32>)> = vec![
            ("mean", vec![0.0; d]),
            ("std", vec![1.0; d]),
            ("w1", v(h1 * d, (2.0 / d as f64).sqrt())),
            ("b1", v(h1, 0.1)),
            ("w2", v(h2 * h1, (2.0 / h1 as f64).sqrt())),
            ("b2", v(h2, 0.1)),
            ("wv", v(h2, 0.05)),
            ("bv", v(1, 0.1)),
            ("ua", v(p * md, (2.0 / md as f64).sqrt())),
            ("uh", v(p * h2, (2.0 / h2 as f64).sqrt())),
            ("bp", v(p, 0.1)),
            ("w2p", v(p, 0.3)),
            ("b2p", v(1, 0.1)),
        ];
        let mut blob: Vec<u8> = Vec::new();
        let mut index = serde_json::Map::new();
        let mut off = 0usize;
        for (n, vals) in &arrays {
            index.insert(n.to_string(), serde_json::json!([off, vals.len()]));
            off += vals.len();
            for x in vals {
                blob.extend_from_slice(&x.to_le_bytes());
            }
        }
        let header = serde_json::json!({"format": NET_FORMAT, "dim": d, "h1": h1, "h2": h2, "p": p, "card_dim": enc.card_dim(),
            "move_dim": md, "moves": MOVES_V4, "schema_id": enc.schema_id(), "arrays": index, "bin": "az.bin"});
        std::fs::write(dir.join("az.bin"), blob).unwrap();
        let path = dir.join("az.json");
        std::fs::write(&path, header.to_string()).unwrap();
        path
    }

    /// Microseconds per call of `f` over `n` calls, `reps` times (sorted).
    fn per_call(reps: usize, n: usize, mut f: impl FnMut(usize) -> f32) -> Vec<f64> {
        let mut out = Vec::new();
        let mut sink = 0f32;
        for _ in 0..reps {
            let t0 = Instant::now();
            for k in 0..n {
                sink += f(k);
            }
            out.push(t0.elapsed().as_secs_f64() * 1e6 / n as f64);
        }
        std::hint::black_box(sink);
        out.sort_by(|a, b| a.partial_cmp(b).unwrap());
        out
    }

    /// Evaluations per second at the default sizes on 64 positions of one game (two decks): 12 entities (two
    /// locations, characters at them, cards under some), zones of 7, 10, 10, 40 and 45 cards, 8 known cards, a pending
    /// and a resolving ability, 20 moves (most acting with a character), against AzNet::eval on game positions with 20
    /// legal moves. Run alone:
    /// `cargo test --profile planner -p lorcana-planner --test cardnet_model -- --ignored --nocapture --test-threads=1`.
    #[test]
    #[ignore]
    fn eval_speed() {
        let tokens = CardTokens::builtin();
        let env = |k: &str, d: usize| -> usize { std::env::var(k).ok().and_then(|s| s.parse().ok()).unwrap_or(d) };
        let n_scalars = env("CARDNET_SCALARS", 200);
        let base = CardNetConfig::new(n_scalars, tokens.vocabulary.len(), false, 21);
        // sizes other than the design's, to measure what they cost (CARDNET_H1, CARDNET_D_ENT, CARDNET_D_KNOWN, CARDNET_D_PEND)
        let cfg = CardNetConfig { h1: env("CARDNET_H1", base.h1), d_ent: env("CARDNET_D_ENT", base.d_ent), d_known: env("CARDNET_D_KNOWN", base.d_known),
                                  d_pend: env("CARDNET_D_PEND", base.d_pend), ..base };
        println!("sizes: d_ent {}, d_known {}, d_pend {}, h1 {}, h2 {}, p {}", cfg.d_ent, cfg.d_known, cfg.d_pend, cfg.h1, cfg.h2, cfg.p);
        let net = lively(&tokens, cfg.clone(), 8);
        let t0 = Instant::now();
        let eval = net.evaluator(&tokens).unwrap();
        println!("CardNet: {} parameters; tables built in {:.0} ms, {:.1} MB", net.params.len(), t0.elapsed().as_secs_f64() * 1e3,
                 eval.table_bytes() as f64 / 1e6);
        let mut r = R::new(12);
        let game = decks(&mut r, tokens.len());
        let obs: Vec<(Obs, Vec<MoveObs>)> = (0..64).map(|_| realistic(&mut r, &cfg, &tokens, &game, GAME)).collect();
        let nz_scalars: usize = obs.iter().map(|(o, _)| o.scalars.iter().filter(|&&x| x != 0.0).count()).sum();
        let actors: usize = obs.iter().map(|(_, m)| m.iter().filter(|x| x.actor != NE).count()).sum();
        println!("  observations: {n_scalars} scalars ({:.0} nonzero), 12 entities, zones 7/10/10/40/45, 8 known, 1 pending + 1 resolving, \
                  20 moves of {} numbers ({:.0} with an actor)", nz_scalars as f64 / 64.0, cfg.move_nums, actors as f64 / 64.0);
        let dir = std::env::temp_dir().join(format!("cardnet-speed-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let (enc, net_path, what) = match (std::env::var("CARDNET_AZ_NET"), std::env::var("CARDNET_AZ_ENCODER")) {
            (Ok(n), Ok(e)) => (Encoder::load(&e), std::path::PathBuf::from(n), "the champion's network and encoder"),
            _ => {
                let enc = Encoder::v4();
                let p = write_az_net(&dir, &enc);
                (enc, p, "a random network of the champion's widths on v4's encoder")
            }
        };
        let az = AzNet::load(&net_path, &enc).expect("the AzNet");
        let positions = az_positions(&enc, 64, 20);
        let nz: usize = positions.iter().map(|(x, _)| x.iter().filter(|&&v| v != 0.0).count()).sum();
        println!("AzNet: {what}: dim {}, moves {}; {} positions with 20 legal moves, {:.0} nonzero inputs on average", enc.dim(),
                 az.moves(), positions.len(), nz as f64 / positions.len() as f64);
        let (mut cs, mut cl) = (EvalScratch::default(), Vec::new());
        let (mut s, mut l) = (Scratch::default(), Vec::new());
        let (reps, n) = (9, 20_000);
        per_call(1, 2000, |k| eval.evaluate_with(&obs[k % 64].0, &obs[k % 64].1, &mut cs, &mut cl));
        per_call(1, 2000, |k| az.eval(&positions[k % 64].0, &positions[k % 64].1, &mut s, &mut l));
        let (mut c_all, mut a_all) = (Vec::new(), Vec::new());
        for _ in 0..reps {
            c_all.extend(per_call(1, n, |k| eval.evaluate_with(&obs[k % 64].0, &obs[k % 64].1, &mut cs, &mut cl)));
            a_all.extend(per_call(1, n, |k| az.eval(&positions[k % 64].0, &positions[k % 64].1, &mut s, &mut l)));
        }
        c_all.sort_by(|a, b| a.partial_cmp(b).unwrap());
        a_all.sort_by(|a, b| a.partial_cmp(b).unwrap());
        let thread_local = per_call(3, n, |k| eval.evaluate(&obs[k % 64].0, &obs[k % 64].1).0);
        let (cmin, cmed, amin, amed) = (c_all[0], c_all[reps / 2], a_all[0], a_all[reps / 2]);
        println!("CardNetEval::evaluate_with: {cmin:.2} us best, {cmed:.2} us median ({:.0} evaluations/s median)", 1e6 / cmed);
        println!("CardNetEval::evaluate (thread-local work space, logits allocated): {:.2} us median", thread_local[1]);
        println!("AzNet::eval:                {amin:.2} us best, {amed:.2} us median ({:.0} evaluations/s median)", 1e6 / amed);
        println!("CardNet / AzNet time: {:.2}x best, {:.2}x median (design target: at most 1.5x)", cmin / amin, cmed / amed);
        // where CardNet's time goes: the same observations without one part each
        let variant = |f: &dyn Fn(&mut Obs, &mut Vec<MoveObs>)| -> Vec<(Obs, Vec<MoveObs>)> {
            obs.iter()
                .cloned()
                .map(|(mut o, mut m)| {
                    f(&mut o, &mut m);
                    (o, m)
                })
                .collect()
        };
        let parts: Vec<(&str, Vec<(Obs, Vec<MoveObs>)>)> = vec![
            ("no moves (value only)", variant(&|_, m| m.clear())),
            ("no entities", variant(&|o, m| {
                o.entities.clear();
                o.pending.iter_mut().chain(o.resolving.iter_mut()).for_each(|p| {
                    p.source = NE;
                    p.subject_entity = NE;
                });
                m.iter_mut().for_each(|x| {
                    x.actor = NE;
                    x.target = NE;
                });
            })),
            ("no actors or targets", variant(&|_, m| m.iter_mut().for_each(|x| {
                x.actor = NE;
                x.target = NE;
            }))),
            ("no zone cards", variant(&|o, _| o.zones.iter_mut().for_each(|z| z.clear()))),
            ("no pending or resolving", variant(&|o, _| {
                o.pending.clear();
                o.resolving = None;
            })),
            ("no known cards", variant(&|o, _| o.known.clear())),
            ("no nonzero scalars", variant(&|o, _| o.scalars.iter_mut().for_each(|x| *x = 0.0))),
            ("no move numbers", variant(&|_, m| m.iter_mut().for_each(|mv| mv.nums.iter_mut().for_each(|x| *x = 0.0)))),
        ];
        for (name, v) in &parts {
            let t = per_call(reps, n, |k| eval.evaluate_with(&v[k % 64].0, &v[k % 64].1, &mut cs, &mut cl));
            println!("  {name:<24} {:.2} us median ({:+.2} us)", t[reps / 2], t[reps / 2] - cmed);
        }
        std::fs::remove_dir_all(&dir).ok();
    }

    /// Training throughput (forward, backward and Adam) at the default sizes on batches of 512 observations like
    /// `eval_speed`'s (positions of 16 games), on 1 and 4 threads.
    #[test]
    #[ignore]
    fn train_speed() {
        let tokens = CardTokens::builtin();
        let cfg = CardNetConfig::new(200, tokens.vocabulary.len(), false, 21);
        let mut net = lively(&tokens, cfg.clone(), 8);
        let mut r = R::new(13);
        let games: Vec<_> = (0..16).map(|_| decks(&mut r, tokens.len())).collect();
        let examples: Vec<Example> = (0..512)
            .map(|k| {
                let (obs, moves) = realistic(&mut r, &cfg, &tokens, &games[k % 16], GAME);
                let visits = (0..moves.len()).map(|_| r.range(0, 9) as f32 + 0.5).collect();
                Example { obs, moves, visits, z: if r.chance(0.5) { 1.0 } else { -1.0 }, q: r.f() as f32 * 2.0 - 1.0 }
            })
            .collect();
        let batch: Vec<&Example> = examples.iter().collect();
        let mut adam = Adam::new(&net);
        for threads in [1, 4] {
            let mut best = f64::MAX;
            for _ in 0..4 {
                let t0 = Instant::now();
                let (_, mut g) = net.loss_and_grads_threads(&tokens, &batch, 0.5, 1.0, threads);
                adam.update(&mut net, &mut g, 1e-4, 1e-4);
                best = best.min(t0.elapsed().as_secs_f64());
            }
            println!("training step of 512 on {threads} thread(s): {:.1} ms best ({:.0} decisions/s)", best * 1e3, 512.0 / best);
        }
    }
}

