//! CardNet's parts reader (crate::cardnet::model `Reader::Parts`; docs/CARDNET.md 9.1), on synthetic tables and the
//! built-in ones:
//! * every parameter array's gradient against central finite differences (f64), on a batch whose cards' abilities are
//!   leaves of zero to four operations, repeated leaves, leaves shared between abilities and cards, with and without
//!   numbers, pending abilities reading e_a (and a keyword's token); the same with a residual drop (the dropped cards'
//!   residual rows get exactly nothing) and with the residual switched off (E_full gets nothing); rows of parts and tokens
//!   on no card of the batch get exactly no gradient;
//! * binding: "deal 1 damage to each opposing character; banish chosen damaged character" against "banish each opposing
//!   character; deal 1 damage to chosen damaged character", built from parts, read differently at initialisation, also
//!   in a version where every part occurs as often in both (a bag of parts would read them alike);
//! * the inference tables give the training forward at the default sizes on the built-in tables, residual on and off;
//! * a parts network's save/load round trip; a lorcana-cardnet/2 file loads with the token reader;
//! * the residual: zero at initialisation, its decoupled decay, its drop (rate, determinism, nothing learned under a
//!   full drop), and its settings refused for a network that reads tokens.
use std::collections::BTreeMap;
use std::sync::Arc;

use lorcana_planner::cardnet::model::*;
use lorcana_planner::cardnet::parts::CardParts;
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet::{CardIx, Entity, KnownCard, MoveObs, Obs, Pending, Pick, ENTITY_DYN, KEYWORDS, KZ_DECK, KZ_HAND, KZ_INK,
                               KZ_UNDER, MOVE_CARDS, NO_ABILITY, NO_CARD, NO_ENTITY, NO_KEYWORD, NO_POSITION, N_ZONES, PICK_ROLES};
use lorcana_planner::pycompat::{J, Pcg64};
use serde_json::json;

const N: CardIx = NO_CARD;
const NE: u16 = NO_ENTITY;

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

// ------------------------------------------------------------------ synthetic tables
/// A card token table of `cards` (header tokens, ability token lists) over `vocab`.
fn token_table(vocab: &[String], cards: &[(Vec<u32>, Vec<Vec<u32>>)]) -> CardTokens {
    let cards: Vec<serde_json::Value> = cards
        .iter()
        .enumerate()
        .map(|(i, (h, a))| json!({"id": format!("card:{i}"), "label": format!("Synthetic {i}"), "header": h, "abilities": a}))
        .collect();
    let v = json!({"format": "lorcana-card-tokens/1", "graph_sha256": "synthetic", "vocabulary": vocab, "cards": cards});
    CardTokens::parse(&v.to_string()).expect("a synthetic card token table")
}

/// One leaf of a synthetic parts table: segments [verb, quant, pos, branch], role, attr, value, number, token.
#[derive(Clone, Debug, PartialEq)]
struct L {
    seg: Vec<[u32; 4]>,
    role: u32,
    attr: u32,
    value: u32,
    num: Option<f64>,
    token: u32,
}

/// A parts table (lorcana-card-parts/1) of `cards` (per card, per ability, its leaves) over `vocab` (`PART_KINDS`
/// order), for the cards "card:0", "card:1", ...
fn parts_table(vocab: &[Vec<String>; 7], cards: &[Vec<Vec<L>>]) -> Arc<CardParts> {
    let names = ["verb", "quant", "pos", "branch", "role", "attr", "value"];
    let v: serde_json::Map<String, serde_json::Value> = names.iter().zip(vocab).map(|(k, x)| (k.to_string(), json!(x))).collect();
    let cards: Vec<serde_json::Value> = cards
        .iter()
        .enumerate()
        .map(|(i, abilities)| {
            let abilities: Vec<Vec<serde_json::Value>> = abilities
                .iter()
                .map(|a| a.iter().map(|l| json!({"seg": l.seg, "role": l.role, "attr": l.attr, "value": l.value, "num": l.num, "token": l.token})).collect())
                .collect();
            json!({"id": format!("card:{i}"), "label": format!("Synthetic {i}"), "abilities": abilities})
        })
        .collect();
    let t = json!({"format": "lorcana-card-parts/1", "graph_sha256": "synthetic", "tokens_sha256": "synthetic", "max_segments": 4,
                   "vocab": v, "cards": cards});
    Arc::new(CardParts::parse(&t.to_string()).expect("a synthetic parts table"))
}

fn vocab_of(sizes: [usize; 7]) -> [Vec<String>; 7] {
    let names = ["v", "q", "p", "b", "r", "a", "x"];
    std::array::from_fn(|k| (0..sizes[k]).map(|i| format!("{}{i}", names[k])).collect())
}

/// grad_table's eight cards over seventeen tokens (as tests/cardnet_model.rs): token 3 is `kw=Support` (on two
/// headers), 16 `kw=Shift` (on none); card 7 is in no observation.
fn grad_tokens() -> CardTokens {
    let mut vocab: Vec<String> = (0..16).map(|t| format!("t{t}")).collect();
    vocab[3] = "kw=Support".into();
    vocab.push("kw=Shift".into());
    token_table(&vocab, &[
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

/// The synthetic part vocabularies' sizes: 5 verbs, 4 quantifiers, 3 positions, 3 branches, 4 roles, 5 attributes, 8
/// values (the last of each kind on no leaf, so its row must get no gradient).
const GRAD_SIZES: [usize; 7] = [5, 4, 3, 3, 4, 5, 8];

/// Leaves for grad_tokens' cards: each ability one to five leaves of zero to four operations (one of four, one of none
/// at least), a leaf repeated, a leaf shared by cards 0 and 3, numbers on some; each leaf keyed by one of its ability's
/// tokens (card 7's by token 15, on no other card).
fn grad_leaves(tokens: &CardTokens) -> Vec<Vec<Vec<L>>> {
    let mut r = R::new(71);
    let used = |k: usize| GRAD_SIZES[k] as u32 - 1; // the last row of each kind stays unused
    let mut out: Vec<Vec<Vec<L>>> = Vec::new();
    for (i, abilities) in tokens.abilities.iter().enumerate() {
        let mut card = Vec::new();
        for (a, toks) in abilities.iter().enumerate() {
            let mut leaves: Vec<L> = Vec::new();
            for k in 0..r.range(1, 5) {
                let n_seg = if i == 0 && a == 0 && k == 0 { 4 } else if k == 1 { 0 } else { r.range(0, 4) };
                let seg = (0..n_seg)
                    .map(|_| [r.below(used(0) as usize) as u32, r.below(used(1) as usize) as u32, r.below(used(2) as usize) as u32,
                              r.below(used(3) as usize) as u32])
                    .collect();
                let num = r.chance(0.4).then(|| r.range(0, 7) as f64 - 2.0);
                leaves.push(L { seg, role: r.below(used(4) as usize) as u32, attr: r.below(used(5) as usize) as u32,
                                value: r.below(used(6) as usize) as u32, num, token: toks[r.below(toks.len())] });
                if r.chance(0.25) {
                    leaves.push(leaves.last().unwrap().clone());
                }
            }
            card.push(leaves);
        }
        out.push(card);
    }
    let shared = out[0][0][0].clone();
    out[3][1].push(shared);
    out
}

fn grad_table() -> CardTokens {
    let tokens = grad_tokens();
    let leaves = grad_leaves(&tokens);
    tokens.with_parts(parts_table(&vocab_of(GRAD_SIZES), &leaves)).expect("the synthetic tables agree")
}

fn grad_config(seed: u64) -> CardNetConfig {
    CardNetConfig { d_tok: 4, d_card: 5, d_ent: 6, d_known: 3, d_pend: 4, d_pick: 4, h1: 7, h2: 6, p: 5, n_scalars: 3, n_dyn: ENTITY_DYN,
                    n_zones: N_ZONES, n_kinds: 4, move_nums: 3, vocab: 17, seed , effect_vocab:0 }
}

fn parts_reader(tokens: &CardTokens, d_part: usize, d_seg: usize) -> Reader {
    Reader::Parts(PartsReader::new(tokens.parts.as_deref().unwrap(), d_part, d_seg))
}

// ------------------------------------------------------------------ observations (as tests/cardnet_model.rs)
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

fn obs(scalars: Vec<f32>, entities: Vec<Entity>, zones: [Vec<CardIx>; N_ZONES]) -> Obs {
    Obs { scalars, entities, zones, known: vec![], pending: vec![], resolving: None, picked: vec![] , effects: None }
}

fn zones(z: [&[CardIx]; N_ZONES]) -> [Vec<CardIx>; N_ZONES] {
    z.map(|cards| cards.to_vec())
}

fn pending(card: CardIx, ability: u8, mine: bool, source: u16, subject: CardIx, subject_entity: u16) -> Pending {
    Pending { card, ability, keyword: NO_KEYWORD, mine, source, subject, subject_entity }
}

fn pending_kw(card: CardIx, keyword: &str, mine: bool, source: u16) -> Pending {
    let keyword = KEYWORDS.iter().position(|k| *k == keyword).expect("a keyword") as u8;
    Pending { card, ability: NO_ABILITY, keyword, mine, source, subject: N, subject_entity: NE }
}

/// Three decisions over cards 0-6: entities of both sides (one at a location copy, cards under one), zones, known
/// cards (one facedown under a copy), pending abilities reading e_a (cards 0, 3 and 6), a keyword's (Support), a
/// resolving one, picks, moves with actors and targets.
fn grad_batch(r: &mut R) -> Vec<Example> {
    let nn = 3;
    let mut a = obs(vec![0.5, 0.0, -1.2],
                    vec![ent(r, 0, true, NE, &[]), ent(r, 2, true, 3, &[1, 1]), ent(r, 0, false, NE, &[]), ent(r, 6, true, NE, &[]),
                         ent(r, 3, false, NE, &[4])],
                    zones([&[1, 1, 4], &[], &[0], &[2, 2, 5, 5, 5], &[3, 6]]));
    a.known = vec![KnownCard { card: 5, mine: true, zones: KZ_INK, position: NO_POSITION, entity: NE },
                   KnownCard { card: 0, mine: true, zones: KZ_DECK, position: 3, entity: NE },
                   KnownCard { card: 6, mine: true, zones: KZ_UNDER, position: NO_POSITION, entity: 3 }];
    a.pending = vec![pending(0, 1, true, 0, 2, 1), pending_kw(3, "Support", false, 4)];
    a.resolving = Some(pending(3, 2, false, 4, 0, 2));
    a.picked = vec![Pick { order: 0, role: 10, card: 2, entity: 1 }, Pick { order: 1, role: 8, card: 5, entity: NE }];
    let a = Example { obs: a,
                      moves: vec![mv(r, 0, [0, N, N, N, N], 0, NE, nn), mv(r, 1, [2, 6, N, 0, N], 1, 2, nn), mv(r, 3, [5, N, 2, N, 2], NE, 4, nn)],
                      visits: vec![3.0, 1.0, 4.0], z: 1.0, q: 0.3 };
    let mut b = obs(vec![0.0, 0.7, 0.2], vec![ent(r, 4, true, NE, &[]), ent(r, 5, true, NE, &[]), ent(r, 3, false, NE, &[6])],
                    zones([&[6], &[], &[], &[], &[0, 0, 2]]));
    b.known = vec![KnownCard { card: 4, mine: false, zones: KZ_HAND, position: NO_POSITION, entity: NE }];
    b.pending = vec![pending(6, 0, true, NE, 1, 1)];
    let b = Example { obs: b, moves: vec![mv(r, 2, [4, N, N, N, N], 0, NE, nn), mv(r, 2, [5, 4, N, N, N], 1, 2, nn)], visits: vec![2.0, 6.0],
                      z: -1.0, q: -0.6 };
    let mut c = obs(vec![0.3; 3], vec![], zones([&[], &[3, 3], &[], &[0, 1, 2, 3, 4, 5, 6], &[]]));
    c.resolving = Some(pending(2, 0, true, NE, N, NE));
    c.picked = vec![Pick { order: 3, role: (PICK_ROLES - 1) as u8, card: 4, entity: NE }];
    let c = Example { obs: c, moves: vec![mv(r, 0, [0, N, N, N, N], NE, NE, nn), mv(r, 1, [3, N, N, N, N], NE, NE, nn)], visits: vec![5.0, 3.0],
                      z: 0.4, q: 0.4 };
    vec![a, b, c]
}

/// A parts network of random weights (every array), its ReLU layers biased on and its trunk's policy part smaller (as
/// tests/cardnet_model.rs `random_net`), so every array passes a gradient.
fn random_net(tokens: &CardTokens, cfg: CardNetConfig, seed: u64, scale: f64) -> CardNet<f64> {
    let mut net = CardNet::init_reader(cfg, parts_reader(tokens, 3, 4), tokens).expect("a network").cast::<f64>();
    let mut r = R::new(seed);
    for x in net.params.iter_mut() {
        *x = r.normal() * scale;
    }
    for (name, f) in [("uh", 0.1), ("bp", 0.1), ("wa", 0.5), ("wc", 0.3), ("wl", 0.6)] {
        for x in net.array_mut(name) {
            *x *= f;
        }
    }
    for (name, on) in [("ba", 0.6), ("bc", 0.3), ("bs", 0.3), ("bl", 0.3)] {
        for x in net.array_mut(name) {
            *x = x.abs() + on;
        }
    }
    net
}

/// Central differences (eps 1e-6, f64) of value_weight * value loss + policy loss with the residual drop `drop`, for
/// every value of `names`, against the backward pass; panics on a mismatch beyond 1e-8 + 1e-5 |numeric|. Returns per
/// array (name, values with a gradient above 1e-6, the largest absolute error).
fn fd_check(net: &mut CardNet<f64>, tokens: &CardTokens, batch: &[&Example], qw: f64, vw: f64, drop: Option<ResidualDrop>, names: &[&'static str])
            -> Vec<(&'static str, usize, f64)> {
    let (_, g) = net.loss_and_grads_with(tokens, batch, qw, vw, 1, drop);
    let loss = |net: &CardNet<f64>| {
        let s = net.stats_with(tokens, batch, qw, vw, drop);
        vw * s.value_loss + s.policy_loss
    };
    let eps = 1e-6;
    names
        .iter()
        .map(|&name| {
            let range = net.layout.range(Layout::index(name).unwrap());
            let (mut live, mut worst) = (0usize, 0f64);
            for i in range.clone() {
                let old = net.params[i];
                net.params[i] = old + eps;
                let up = loss(net);
                net.params[i] = old - eps;
                let down = loss(net);
                net.params[i] = old;
                let num = (up - down) / (2.0 * eps);
                let err = (num - g[i]).abs();
                assert!(err <= 1e-8 + 1e-5 * num.abs(), "{name}[{}]: numeric {num}, backward {}", i - range.start, g[i]);
                worst = worst.max(err);
                live += usize::from(num.abs().max(g[i].abs()) > 1e-6);
            }
            (name, live, worst)
        })
        .collect()
}

/// The rows of array `name` ([rows][width]) with any nonzero gradient.
fn live_rows(net: &CardNet<f64>, g: &[f64], name: &str) -> Vec<usize> {
    let k = Layout::index(name).unwrap();
    let (rows, width) = net.layout.dims[k];
    let range = net.layout.range(k);
    (0..rows).filter(|&r| g[range.start + r * width..range.start + (r + 1) * width].iter().any(|&x| x != 0.0)).collect()
}

#[test]
fn parts_gradients_match_finite_differences() {
    let tokens = grad_table();
    let mut r = R::new(17);
    let examples = grad_batch(&mut r);
    let batch: Vec<&Example> = examples.iter().collect();
    let (qw, vw) = (0.3, 0.7);
    let mut net = random_net(&tokens, grad_config(1), 23, 0.6);
    assert!(net.layout.range(Layout::index("ea").unwrap()).is_empty(), "the parts reader has no E_a");
    let names = net.arrays();
    let checks = fd_check(&mut net, &tokens, &batch, qw, vw, None, names);
    println!("every array of the parts reader, the whole batch:");
    for (name, live, worst) in &checks {
        println!("  {name:<8} {live:>5} values with a gradient, max |analytic - numeric| {worst:.3e}");
        if !net.layout.range(Layout::index(name).unwrap()).is_empty() { assert!(*live > 0, "{name}: no gradient above rounding, so the check tested nothing"); }
    }
    // rows on no card of the batch get exactly nothing: card 7's token (15) in E_full, the last row of each part kind
    let parts = tokens.parts.as_deref().unwrap();
    let (_, g) = net.loss_and_grads_with(&tokens, &batch, qw, vw, 1, None);
    let batch_cards = 0..7usize;
    let keyed: std::collections::BTreeSet<usize> =
        batch_cards.clone().flat_map(|i| parts.abilities[i].iter().flatten().map(|&l| parts.leaves[l as usize].token as usize)).collect();
    assert_eq!(live_rows(&net, &g, "efull").into_iter().collect::<std::collections::BTreeSet<_>>(), keyed, "E_full: the batch's leaves' rows");
    for (name, size) in ["everb", "equant", "epos", "ebranch", "erole", "eattr", "evalue"].iter().zip(GRAD_SIZES) {
        let rows = live_rows(&net, &g, name);
        assert!(!rows.is_empty() && !rows.contains(&(size - 1)), "{name}: rows {rows:?} (the last is on no leaf)");
    }
    // a residual drop: the dropped cards' leaves add no residual, so a token keyed only by them gets nothing
    let drop = (1..200u64).map(|salt| ResidualDrop { p: 0.5, salt }).find(|d| (0..7).filter(|&i| d.dropped(i)).count() == 3).unwrap();
    let dropped: Vec<usize> = (0..7).filter(|&i| drop.dropped(i)).collect();
    let kept_tokens: std::collections::BTreeSet<usize> = batch_cards
        .filter(|i| !dropped.contains(i))
        .flat_map(|i| parts.abilities[i].iter().flatten().map(|&l| parts.leaves[l as usize].token as usize))
        .collect();
    let checks = fd_check(&mut net, &tokens, &batch, qw, vw, Some(drop), &["efull", "wl", "ws", "evalue", "wa"]);
    println!("with cards {dropped:?} dropped: {checks:?}");
    let (_, g) = net.loss_and_grads_with(&tokens, &batch, qw, vw, 1, Some(drop));
    assert_eq!(live_rows(&net, &g, "efull").into_iter().collect::<std::collections::BTreeSet<_>>(), kept_tokens);
    assert!(kept_tokens.len() < keyed.len(), "the drop left out a token");
    // the residual switched off: E_full gets nothing, and the rest still matches
    let mut off = net.clone();
    assert!(off.set_residual(false));
    let checks = fd_check(&mut off, &tokens, &batch, qw, vw, None, &["efull", "wl", "bl", "ws", "bs", "everb", "eattr"]);
    println!("the residual off: {checks:?}");
    assert_eq!(checks[0].1, 0, "E_full has no gradient with the residual off");
    assert!(checks[1..].iter().all(|c| c.1 > 0));
    // threads change only the order of the sums
    let (s1, g1) = net.loss_and_grads_with(&tokens, &batch, qw, vw, 1, Some(drop));
    let (s3, g3) = net.loss_and_grads_with(&tokens, &batch, qw, vw, 3, Some(drop));
    assert!((s1.value_loss - s3.value_loss).abs() < 1e-12);
    assert!(g1.iter().zip(&g3).all(|(a, b)| (a - b).abs() <= 1e-12 * (1.0 + a.abs())));
}

// ------------------------------------------------------------------ binding
/// The built-in part vocabularies' index of `s` in kind `k`.
fn ix(parts: &CardParts, k: usize, s: &str) -> u32 {
    parts.vocab[k].iter().position(|x| x == s).unwrap_or_else(|| panic!("no {s:?} in vocabulary {k}")) as u32
}

/// e_a of every ability of a two-card parts table (`a`, `b`: one ability each), read by a fresh parts network over the
/// built-in part vocabularies at the default sizes; also with the residual off.
fn read_pair(a: Vec<L>, b: Vec<L>, seed: u64) -> (Vec<f32>, Vec<f32>, Vec<f32>, Vec<f32>) {
    let builtin = CardParts::builtin();
    let vocab: Vec<String> = (0..8).map(|t| format!("t{t}")).collect();
    let tokens = token_table(&vocab, &[(vec![0], vec![vec![1, 2, 3]]), (vec![0], vec![vec![4, 5, 6]])]);
    let tokens = tokens.with_parts(parts_table(&builtin.vocab, &[vec![a], vec![b]])).unwrap();
    let cfg = CardNetConfig::new(9, vocab.len(), false, seed);
    let mut net = CardNet::init_parts(cfg, &tokens).unwrap();
    let (e, ab0) = net.ability_embeddings(&tokens);
    assert_eq!(ab0, vec![0, 1, 2]);
    let dt = net.cfg.d_tok;
    let (ea, eb) = (e[..dt].to_vec(), e[dt..2 * dt].to_vec());
    net.set_residual(false);
    let (e, _) = net.ability_embeddings(&tokens);
    (ea, eb, e[..dt].to_vec(), e[dt..2 * dt].to_vec())
}

/// Every part of an ability, counted (kind, index) over its leaves: what a bag of parts would sum.
fn bag(leaves: &[L]) -> BTreeMap<(usize, u32), usize> {
    let mut m = BTreeMap::new();
    for l in leaves {
        for s in &l.seg {
            for (k, &x) in s.iter().enumerate() {
                *m.entry((k, x)).or_insert(0) += 1;
            }
        }
        for (k, x) in [(4, l.role), (5, l.attr), (6, l.value)] {
            *m.entry((k, x)).or_insert(0) += 1;
        }
    }
    m
}

#[test]
fn which_operation_a_selector_binds_to_changes_the_ability() {
    let p = CardParts::builtin();
    let (damage, banish, all, one) = (ix(&p, 0, "damage"), ix(&p, 0, "banish"), ix(&p, 1, "all"), ix(&p, 1, "one"));
    let none = ix(&p, 3, "none");
    let (empty_r, selector) = (ix(&p, 4, ""), ix(&p, 4, "selector"));
    let (empty_a, amount, side, state, typ) = (ix(&p, 5, ""), ix(&p, 5, "amount"), ix(&p, 5, "side"), ix(&p, 5, "state"), ix(&p, 5, "type"));
    let (empty_v, v1, opponent, damaged, character) = (ix(&p, 6, ""), ix(&p, 6, "1"), ix(&p, 6, "opponent"), ix(&p, 6, "damaged"),
                                                       ix(&p, 6, "Character"));
    let leaf = |seg: [u32; 4], role, attr, value, num: Option<f64>| L { seg: vec![seg], role, attr, value, num, token: 0 };
    let op = |seg: [u32; 4]| leaf(seg, empty_r, empty_a, empty_v, None);
    // "deal 1 damage to each opposing character; banish chosen damaged character" against "banish each opposing
    // character; deal 1 damage to chosen damaged character"
    let each = |verb| [verb, all, 0, none];
    let chosen = |verb| [verb, one, 1, none];
    let a = vec![op(each(damage)), leaf(each(damage), empty_r, amount, v1, Some(1.0)), leaf(each(damage), empty_r, side, opponent, None),
                 op(chosen(banish)), leaf(chosen(banish), selector, state, damaged, None), leaf(chosen(banish), selector, typ, character, None)];
    let b = vec![op(each(banish)), leaf(each(banish), empty_r, side, opponent, None), op(chosen(damage)),
                 leaf(chosen(damage), empty_r, amount, v1, Some(1.0)), leaf(chosen(damage), selector, state, damaged, None),
                 leaf(chosen(damage), selector, typ, character, None)];
    // the same with every part as often in both: only which verb holds which quantifier, position and fields differs
    let swap = |l: &L| L { seg: l.seg.iter().map(|s| [if s[0] == damage { banish } else { damage }, s[1], s[2], s[3]]).collect(), ..l.clone() };
    let b_same: Vec<L> = a.iter().map(swap).collect();
    assert_eq!(bag(&a), bag(&b_same), "a bag of parts reads these alike");
    assert_ne!(bag(&a), bag(&b));
    for seed in [1, 2, 3] {
        for (what, other) in [("the swap", &b), ("the swap, every part as often", &b_same)] {
            let (ea, eb, ea_off, eb_off) = read_pair(a.clone(), other.clone(), seed);
            let diff: f32 = ea.iter().zip(&eb).map(|(x, y)| (x - y).abs()).sum();
            let size: f32 = ea.iter().map(|x| x.abs()).sum();
            println!("seed {seed}, {what}: |e_a(A) - e_a(B)| = {diff:.4} (|e_a(A)| = {size:.4})");
            assert!(diff > 1e-3 * size.max(1e-3), "{what}: the two abilities read alike at initialisation");
            assert_eq!((ea, eb), (ea_off, eb_off), "E_full starts at zero: the residual changes nothing yet");
        }
    }
}

// ------------------------------------------------------------------ the built-in tables
/// A fresh default-size parts network with its zero arrays made nonzero (output layers, biases and the residual), so
/// values and logits are not trivially zero and the residual counts.
fn lively(tokens: &CardTokens, cfg: CardNetConfig, seed: u64) -> CardNet {
    let mut net = CardNet::init_parts(cfg, tokens).expect("a network");
    let mut r = R::new(seed);
    for (name, scale) in [("wv", 0.05), ("bv", 0.1), ("wp", 0.3), ("ba", 0.1), ("bc", 0.1), ("be", 0.1), ("bknown", 0.1), ("bpend", 0.1),
                          ("bpick", 0.1), ("b1", 0.1), ("b2", 0.1), ("bp", 0.1), ("bs", 0.1), ("bl", 0.1), ("efull", 0.05)] {
        for x in net.array_mut(name) {
            *x = (r.normal() * scale) as f32;
        }
    }
    net
}

/// A position shaped like a game's, from two random 15-card decks (tests/cardnet_model.rs `realistic`, condensed):
/// entities with characters at their side's location and cards under some, zones, known cards, pending and resolving
/// abilities of real ability indexes (some a keyword's), picks, moves acting with and on copies.
fn realistic(r: &mut R, cfg: &CardNetConfig, tokens: &CardTokens, moves: usize) -> (Obs, Vec<MoveObs>) {
    let n = tokens.len();
    let decks: [Vec<CardIx>; 2] = std::array::from_fn(|_| (0..15).map(|_| r.below(n) as CardIx).collect());
    let ne = r.range(0, 14);
    let mut entities: Vec<Entity> = Vec::new();
    for e in 0..ne {
        let mine = e % 2 == 0;
        let deck = &decks[usize::from(!mine)];
        let at = if e >= 2 && r.chance(0.25) { (e % 2) as u16 } else { NE };
        let under: Vec<CardIx> = if r.chance(0.15) { vec![deck[r.below(15)]] } else { vec![] };
        let mut d = dyn_random(r);
        d[0] = f32::from(u8::from(mine));
        entities.push(Entity { card: deck[r.below(15)], mine, at, under, dyn_: d });
    }
    let zones: [Vec<CardIx>; N_ZONES] = std::array::from_fn(|k| {
        let mut v: Vec<CardIx> = (0..r.range(0, [8, 12, 12, 40, 45][k])).map(|_| decks[k % 2][r.below(15)]).collect();
        v.sort_unstable();
        v
    });
    let known = (0..r.range(0, 6))
        .map(|_| {
            let e = if ne > 0 && r.chance(0.2) { r.below(ne) as u16 } else { NE };
            let zones = if e != NE { KZ_UNDER } else { [KZ_INK, KZ_HAND, KZ_DECK, KZ_DECK | KZ_HAND][r.below(4)] };
            let position = if zones == KZ_DECK { r.range(0, 5) as u8 } else { NO_POSITION };
            KnownCard { card: decks[r.below(2)][r.below(15)], mine: r.chance(0.5), zones, position, entity: e }
        })
        .collect();
    let pend = |r: &mut R| -> Pending {
        let card = decks[r.below(2)][r.below(15)];
        let count = tokens.abilities[usize::from(card)].len();
        let source = if ne > 0 && r.chance(0.6) { r.below(ne) as u16 } else { NE };
        let subject_entity = if ne > 0 && r.chance(0.4) { r.below(ne) as u16 } else { NE };
        let subject = if subject_entity != NE { entities[usize::from(subject_entity)].card } else { N };
        if count == 0 || r.chance(0.2) {
            return Pending { card, ability: NO_ABILITY, keyword: r.below(KEYWORDS.len()) as u8, mine: r.chance(0.5), source, subject, subject_entity };
        }
        pending(card, r.below(count) as u8, r.chance(0.5), source, subject, subject_entity)
    };
    let pending_list = (0..r.range(0, 3)).map(|_| pend(r)).collect();
    let resolving = r.chance(0.5).then(|| pend(r));
    let picked = (0..r.range(0, 5))
        .map(|k| {
            let e = if ne > 0 && r.chance(0.6) { r.below(ne) as u16 } else { NE };
            let card = if e != NE { entities[usize::from(e)].card } else { decks[0][r.below(15)] };
            Pick { order: k as u8, role: r.below(PICK_ROLES) as u8, card, entity: e }
        })
        .collect();
    let moves = (0..moves)
        .map(|_| {
            let mut cards = [NO_CARD; MOVE_CARDS];
            for (s, p) in [(0, 0.9), (1, 0.3), (2, 0.15), (3, 0.25), (4, 0.1)] {
                if r.chance(p) {
                    cards[s] = decks[r.below(2)][r.below(15)];
                }
            }
            let actor = if ne > 0 && r.chance(0.5) { r.below(ne) as u16 } else { NE };
            let target = if ne > 0 && r.chance(0.3) { r.below(ne) as u16 } else { NE };
            MoveObs { kind: r.below(cfg.n_kinds) as u8, cards, actor, target,
                      nums: (0..cfg.move_nums).map(|_| if r.chance(0.15) { r.f() as f32 } else { 0.0 }).collect() }
        })
        .collect();
    let scalars = (0..cfg.n_scalars).map(|_| if r.chance(0.4) { r.f() as f32 } else { 0.0 }).collect();
    (Obs { scalars, entities, zones, known, pending: pending_list, resolving, picked , effects: None }, moves)
}

#[test]
fn inference_tables_give_the_training_forward_with_and_without_the_residual() {
    let tokens = CardTokens::builtin();
    let cfg = CardNetConfig::new(120, tokens.vocabulary.len(), false, 11);
    let mut net = lively(&tokens, cfg.clone(), 5);
    let mut r = R::new(77);
    let positions: Vec<(Obs, Vec<MoveObs>)> = (0..48)
        .map(|k| {
            let moves = if k % 11 == 0 { 0 } else { r.range(1, 30) };
            realistic(&mut r, &cfg, &tokens, moves)
        })
        .collect();
    let batch: Vec<(&Obs, &[MoveObs])> = positions.iter().map(|(o, m)| (o, m.as_slice())).collect();
    assert!(positions.iter().any(|(o, _)| o.pending.iter().chain(o.resolving.iter()).any(|p| p.ability != NO_ABILITY)), "pending abilities read e_a");
    let mut outputs = Vec::new();
    for residual in [true, false] {
        net.set_residual(residual);
        let t0 = std::time::Instant::now();
        let eval = net.evaluator(&tokens).expect("the tables");
        let built = t0.elapsed().as_secs_f64();
        let (values, logits) = net.forward_batch(&tokens, &batch);
        let (mut dv, mut dl, mut big) = (0f32, 0f32, 0f32);
        for (k, (o, m)) in positions.iter().enumerate() {
            let (v, l) = eval.evaluate(o, m);
            dv = dv.max((v - values[k]).abs());
            for (a, b) in l.iter().zip(&logits[k]) {
                dl = dl.max((a - b).abs());
                big = big.max(b.abs());
            }
        }
        println!("residual {residual}: tables built in {:.0} ms; max |value difference| {dv:.3e}, max |logit difference| {dl:.3e} (logits up to {big:.3})",
                 built * 1e3);
        assert!(dv <= 1e-5 && dl <= 1e-5, "inference and training disagree: {dv} {dl}");
        assert!(big > 0.1, "outputs too small to compare");
        outputs.push(values);
    }
    let moved = outputs[0].iter().zip(&outputs[1]).filter(|(a, b)| a != b).count();
    assert!(moved > positions.len() / 2, "switching the residual off changes the values ({moved} of {})", positions.len());
    let (shared, residual) = net.residual_report(&tokens).unwrap();
    println!("mean leaf norms: shared {shared:.4}, residual {residual:.4}");
    assert!(shared > 0.0 && residual > 0.0);
}

#[test]
fn parts_save_and_load_round_trip() {
    let tokens = CardTokens::builtin();
    let cfg = CardNetConfig::new(57, tokens.vocabulary.len(), true, 99);
    let net = lively(&tokens, cfg.clone(), 6);
    let dir = std::env::temp_dir().join(format!("cardnet-parts-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let path = dir.join("net.json");
    net.save(&path, vec![("made_by".into(), J::str("tests/cardnet_parts.rs"))]).expect("saved");
    let back = CardNet::load(&path).expect("loaded");
    assert_eq!(back.cfg, cfg);
    assert_eq!(back.reader, net.reader);
    assert_eq!(back.layout, net.layout);
    assert!(back.params.iter().zip(&net.params).all(|(a, b)| a.to_bits() == b.to_bits()));
    let h = read_header(&path).unwrap();
    assert_eq!(h["format"], FORMAT);
    assert_eq!(h["reader"]["kind"], "parts");
    let Reader::Parts(p) = &net.reader else { panic!("a parts network") };
    assert_eq!(h["reader"]["vocab"]["value"].as_array().unwrap().len(), p.vocab[6].len());
    assert_eq!(h["reader"]["parts_sha256"], lorcana_planner::cardnet::parts::parts_sha256());
    assert!(h["arrays"].get("ea").is_none(), "no E_a");
    assert_eq!(h["shapes"]["wl"], json!([cfg.d_tok, p.leaf_in()]));
    assert_eq!(h["shapes"]["ws"], json!([p.d_seg, p.seg_in()]));
    assert_eq!(h["shapes"]["efull"], json!([cfg.vocab, cfg.d_tok]));
    assert_eq!(h["shapes"]["everb"], json!([p.vocab[0].len(), p.d_part]));
    let (a, b) = (net.evaluator(&tokens).unwrap(), back.evaluator(&tokens).unwrap());
    let mut r = R::new(3);
    for _ in 0..8 {
        let (o, m) = realistic(&mut r, &cfg, &tokens, 12);
        let ((v1, l1), (v2, l2)) = (a.evaluate(&o, &m), b.evaluate(&o, &m));
        assert_eq!(v1.to_bits(), v2.to_bits());
        assert!(l1.iter().zip(&l2).all(|(x, y)| x.to_bits() == y.to_bits()));
    }
    // a card table without the parts table, or with other part vocabularies, is refused
    let bare = CardTokens::parse(lorcana_planner::cardnet_pilot::TOKENS_JSON).unwrap();
    assert!(back.check_tokens(&bare).unwrap_err().contains("no parts table"));
    let mut other = back.clone();
    if let Reader::Parts(p) = &mut other.reader {
        p.vocab[6][1] = "not a value".into();
    }
    assert!(other.check_tokens(&tokens).unwrap_err().contains("value vocabulary"));
    assert!(lorcana_planner::cardnet_pilot::is_cardnet(&path).unwrap());
    std::fs::remove_dir_all(&dir).ok();
}

#[test]
fn a_version_2_file_loads_with_the_token_reader() {
    let tokens = CardTokens::builtin();
    let cfg = CardNetConfig::new(57, tokens.vocabulary.len(), false, 3);
    let mut net = CardNet::init(cfg, &tokens).unwrap();
    let mut r = R::new(4);
    for name in ["wv", "wp"] {
        for x in net.array_mut(name) {
            *x = (r.normal() * 0.3) as f32;
        }
    }
    assert_eq!(net.arrays(), &ARRAYS[..]);
    let dir = std::env::temp_dir().join(format!("cardnet-v2-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let path = dir.join("net.json");
    net.save(&path, vec![]).unwrap();
    // the file as format 2 wrote it: its format, no reader, the same 24 arrays
    let mut h = read_header(&path).unwrap();
    assert_eq!(h["reader"]["kind"], "tokens");
    assert_eq!(h["arrays"].as_object().unwrap().len(), ARRAYS.len());
    h["format"] = json!(FORMAT_V2);
    h.as_object_mut().unwrap().remove("reader");
    std::fs::write(&path, serde_json::to_string(&h).unwrap()).unwrap();
    assert!(lorcana_planner::cardnet_pilot::is_cardnet(&path).unwrap());
    let back = CardNet::load(&path).expect("a format 2 file loads");
    assert_eq!(back.reader, Reader::Tokens);
    assert!(back.params.iter().zip(&net.params).all(|(a, b)| a.to_bits() == b.to_bits()));
    let (a, b) = (net.evaluator(&tokens).unwrap(), back.evaluator(&tokens).unwrap());
    let (o, m) = realistic(&mut r, &net.cfg, &tokens, 10);
    assert_eq!(a.evaluate(&o, &m).0.to_bits(), b.evaluate(&o, &m).0.to_bits());
    // format 3 without a reader, or an unknown format, is refused
    h["format"] = json!(FORMAT);
    std::fs::write(&path, serde_json::to_string(&h).unwrap()).unwrap();
    assert!(CardNet::load(&path).unwrap_err().contains("no reader"));
    h["format"] = json!("lorcana-cardnet/1");
    std::fs::write(&path, serde_json::to_string(&h).unwrap()).unwrap();
    assert!(CardNet::load(&path).is_err());
    std::fs::remove_dir_all(&dir).ok();
}

// ------------------------------------------------------------------ the residual in training
#[test]
fn residual_decay_drop_and_settings() {
    // the drop's rate and determinism
    let d = ResidualDrop { p: 0.3, salt: 12345 };
    let n = 20_000;
    let share = (0..n).filter(|&i| d.dropped(i)).count() as f64 / n as f64;
    assert!((share - 0.3).abs() < 0.015, "dropped {share}");
    assert_eq!((0..100).map(|i| d.dropped(i)).collect::<Vec<_>>(), (0..100).map(|i| d.dropped(i)).collect::<Vec<_>>());
    assert_ne!((0..100).map(|i| d.dropped(i)).collect::<Vec<_>>(), (0..100).map(|i| ResidualDrop { salt: 7, ..d }.dropped(i)).collect::<Vec<_>>());
    assert!(!(0..1000).any(|i| ResidualDrop { p: 0.0, salt: 1 }.dropped(i)));
    assert!((0..1000).all(|i| ResidualDrop { p: 1.0, salt: 1 }.dropped(i)));
    // the decay: decoupled, E_full alone
    let tokens = grad_table();
    let mut net = CardNet::init_reader(grad_config(2), parts_reader(&tokens, 3, 4), &tokens).unwrap();
    for x in net.array_mut("efull") {
        *x = 1.0;
    }
    let before = net.clone();
    let mut adam = Adam::new(&net);
    let mut g = vec![0f32; net.params.len()];
    adam.update_with(&mut net, &mut g, 1e-2, 0.0, 0.5);
    assert!(net.array("efull").iter().all(|&x| x == 1.0 - (1e-2f64 * 0.5) as f32), "each value shrinks by lr x decay x itself");
    let e = net.layout.range(Layout::index("efull").unwrap());
    assert!(net.params.iter().zip(&before.params).enumerate().all(|(i, (a, b))| e.contains(&i) || a == b), "nothing else moves");
    // training: a full drop teaches the residual nothing; a partial drop trains deterministically
    let mut r = R::new(9);
    let examples: Vec<Example> = (0..6).flat_map(|_| grad_batch(&mut r)).collect();
    let o = TrainOpts { steps: 6, batch: 4, lr: 1e-2, wd: 1e-4, value_weight: 1.0, q_weight: 0.5, seed: 3, threads: 2 };
    let run = |drop: f64, decay: f64| -> CardNet {
        let mut net = CardNet::init_reader(grad_config(2), parts_reader(&tokens, 3, 4), &tokens).unwrap();
        let mut adam = Adam::new(&net);
        train_with(&mut net, &mut adam, &tokens, &examples, &o, &ResidualOpts { decay, drop }, &mut |_, _| {});
        net
    };
    let full = run(1.0, 0.0);
    assert!(full.array("efull").iter().all(|&x| x == 0.0), "a full drop leaves the residual at zero");
    let some = run(0.5, 0.1);
    assert!(some.array("efull").iter().any(|&x| x != 0.0), "the residual learns from the kept cards");
    let bits = |n: &CardNet| n.params.iter().map(|x| x.to_bits()).collect::<Vec<u32>>();
    assert_eq!(bits(&some), bits(&run(0.5, 0.1)), "deterministic for a seed");
    assert_ne!(bits(&some), bits(&run(0.0, 0.1)), "the drop changes training");
    let without = run(0.0, 0.0);
    let plain = {
        let mut net = CardNet::init_reader(grad_config(2), parts_reader(&tokens, 3, 4), &tokens).unwrap();
        let mut adam = Adam::new(&net);
        train(&mut net, &mut adam, &tokens, &examples, &o, &mut |_, _| {});
        net
    };
    assert_eq!(bits(&without), bits(&plain), "no residual settings: train's arithmetic");
    // settings for a network without a residual are refused
    let tok = CardNet::init(grad_config(2), &tokens).unwrap();
    assert!(ResidualOpts { decay: 0.1, drop: 0.0 }.check(&tok.reader).is_err());
    assert!(ResidualOpts::default().check(&tok.reader).is_ok());
    assert!(ResidualOpts { decay: 0.0, drop: 1.5 }.check(&full.reader).is_err());
    assert!(!tok.clone().set_residual(false), "a token network has no residual to switch");
}
