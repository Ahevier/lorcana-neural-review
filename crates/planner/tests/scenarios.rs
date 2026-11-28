//! The paired scenario suite (src/scenarios.rs):
//!
//! * every family's generator gives legal positions: the game goes on, the mover is to move at a free decision, the
//!   engine's own audit passes, the knowledge record is true, X and Y are legal moves, and a knowledge re-deal offers
//!   the mover the same moves;
//! * each pair differs in exactly the intended fact, read with the engine's own state readers (`summary`, the hidden
//!   zones, the knowledge record, the history and discount readers);
//! * the same seed gives the same scenarios, position for position; another seed another sample;
//! * the harness runs end to end with the champion (when its files are on this machine) and with any `Pilot`.

use std::path::PathBuf;
use std::sync::Arc;

use lorcana_engine::{db, Game, Move, Outcome, Rng, MAX_SLOTS};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::scenarios::harness::{self, Decision, Pilot, RefConfig};
use lorcana_planner::scenarios::{self, families, legal, Catalog, Family, Scenario};
use serde_json::Value;

const SEED: u64 = 20_261_123;

fn catalog() -> Catalog {
    Catalog::new(db(), &CardTokens::builtin())
}

fn all_scenarios(cat: &Catalog, seed: u64, max: usize) -> Vec<Scenario> {
    let (mut scs, _) = scenarios::generate(cat, &Family::ALL, max, seed);
    scs.extend(families::held_out(cat, seed));
    scs
}

/// The players' fields of `summary` (lore, ink, ready ink, drops, inked, hand, deck, discard, inkwell, board).
fn fields(g: &Game) -> Vec<(usize, String, Value)> {
    let s = g.summary();
    let mut v = Vec::new();
    for p in 0..2usize {
        for (k, x) in s["players"][p].as_object().expect("a player").iter() {
            v.push((p, k.clone(), x.clone()));
        }
    }
    v
}

/// The (player, field) pairs whose `summary` values differ between the positions, and the rest of `summary` equal.
fn differing(a: &Game, b: &Game) -> Vec<(usize, String)> {
    let (sa, sb) = (a.summary(), b.summary());
    assert_eq!(sa["turn"], sb["turn"]);
    assert_eq!(sa["active"], sb["active"]);
    fields(a).into_iter().zip(fields(b)).filter(|(x, y)| x.2 != y.2).map(|(x, _)| (x.0, x.1)).collect()
}

/// The two lists differ by exactly one entry each way (as multisets).
fn one_entry_swapped(a: &Value, b: &Value) -> bool {
    let (mut x, mut y): (Vec<String>, Vec<String>) = (
        a.as_array().unwrap().iter().map(|v| v.to_string()).collect(),
        b.as_array().unwrap().iter().map(|v| v.to_string()).collect(),
    );
    if x.len() != y.len() {
        return false;
    }
    x.sort();
    y.sort();
    let mut only_x = Vec::new();
    let mut yy = y.clone();
    for e in &x {
        if let Some(i) = yy.iter().position(|f| f == e) {
            yy.remove(i);
        } else {
            only_x.push(e.clone());
        }
    }
    only_x.len() == 1 && yy.len() == 1
}

fn field(g: &Game, p: usize, k: &str) -> Value {
    g.summary()["players"][p][k].clone()
}

fn sorted_hidden(g: &Game, p: u8) -> Vec<u16> {
    let h = g.test_hidden_cards(p);
    let mut v: Vec<u16> = h.iter().flatten().copied().collect();
    v.sort_unstable();
    v
}

#[test]
fn every_family_gives_legal_positions() {
    let cat = catalog();
    let scs = all_scenarios(&cat, SEED, 12);
    let mut per: std::collections::BTreeMap<String, usize> = Default::default();
    for sc in &scs {
        *per.entry(sc.family.name().to_string()).or_default() += 1;
        for k in 0..2 {
            let g = sc.side(k);
            let tag = format!("{} side {k}", sc.id);
            assert_eq!(g.outcome(), Outcome::Ongoing, "{tag}");
            assert_eq!(g.to_move(), sc.me, "{tag}");
            assert!(g.is_settled(), "{tag}: not at a free main-phase decision");
            g.audit().unwrap_or_else(|e| panic!("{tag}: engine audit: {e}"));
            let mut c = g.clone();
            assert_eq!(c.know_audit(), 0, "{tag}: {:?}", c.know_problems());
            let ok = legal(g);
            assert!(ok.len() >= 2, "{tag}: a single move");
            assert!(sc.y.iter().any(|m| ok.contains(m)), "{tag}: no move of Y is legal");
            if k == sc.x_side {
                assert!(sc.x.iter().any(|m| ok.contains(m)), "{tag}: no move of X is legal on the X side");
            }
            // the pilot's view: a knowledge re-deal offers the same moves
            let copy = g.redeal_known(sc.me, &mut Rng::new(7 + k as u64));
            assert_eq!(legal(&copy), ok, "{tag}: the re-dealt copy offers other moves");
        }
    }
    for f in Family::ALL {
        assert!(per.get(f.name()).copied().unwrap_or(0) >= 3, "family {} built {:?}", f.name(), per);
    }
    assert!(scs.iter().any(|s| s.held_out), "the held-out list");
}

#[test]
fn each_pair_differs_in_exactly_the_intended_fact() {
    let cat = catalog();
    let scs = all_scenarios(&cat, SEED, 40);
    let mut checked = 0usize;
    for sc in &scs {
        let (a, b) = (&sc.a, &sc.b);
        let me = sc.me;
        let tag = sc.id.as_str();
        let diff = differing(a, b);
        let only = |want: &[(usize, &str)]| {
            let mut w: Vec<(usize, String)> = want.iter().map(|(p, k)| (*p, k.to_string())).collect();
            w.sort();
            let mut d = diff.clone();
            d.sort();
            assert_eq!(d, w, "{tag}: the positions differ in {diff:?}");
        };
        // the hidden zones are the same everywhere but where the recipe moves a card (and the knowledge family)
        if sc.family != Family::KnownHand {
            for p in 0..2u8 {
                if !diff.iter().any(|(q, k)| *q == p as usize && k == "hand") {
                    assert_eq!(a.test_hidden_cards(p), b.test_hidden_cards(p), "{tag}: seat {p}'s hidden cards differ");
                }
            }
            assert_eq!(a.know_view(me), b.know_view(me), "{tag}: the mover's knowledge differs");
        }
        match (sc.family, sc.recipe.as_str()) {
            (Family::Counted, r) if r.ends_with("board") => {
                let p = diff.first().map(|d| d.0).expect("a difference");
                only(&[(p, "board")]);
                let (mut ba, mut bb) = (field(a, p, "board"), field(b, p, "board"));
                if r.starts_with("cross") {
                    // the source's continuous ability is on in B: its stats are the fact's consequence; apart from them,
                    // one counted permanent differs
                    let source = &sc.cards.iter().find(|(role, _)| role == "source").expect("a source").1;
                    let is_source = |v: &Value| v.as_str().unwrap().split('|').next() == Some(source.as_str());
                    let strip = |v: &Value| -> String { v.as_str().unwrap().rsplit_once('|').unwrap().0.to_string() };
                    let sa: Vec<String> = ba.as_array().unwrap().iter().filter(|v| is_source(v)).map(strip).collect();
                    let sb: Vec<String> = bb.as_array().unwrap().iter().filter(|v| is_source(v)).map(strip).collect();
                    assert_eq!(sa, sb, "{tag}: the source differs beyond its stats");
                    ba = Value::Array(ba.as_array().unwrap().iter().filter(|v| !is_source(v)).cloned().collect());
                    bb = Value::Array(bb.as_array().unwrap().iter().filter(|v| !is_source(v)).cloned().collect());
                }
                assert!(one_entry_swapped(&ba, &bb), "{tag}: more than one permanent differs");
            }
            (Family::Counted, "use/discard") => {
                only(&[(0, "discard")]);
                assert!(one_entry_swapped(&field(a, 0, "discard"), &field(b, 0, "discard")), "{tag}");
            }
            (Family::Counted, r) => {
                let ev = r.strip_prefix("use/history_").unwrap_or_else(|| panic!("{tag}: recipe {r}"));
                only(&[]);
                assert_eq!(a.scenario_history_count(ev, me) + 1, b.scenario_history_count(ev, me), "{tag}: the history rows");
            }
            (Family::Copy, _) => {
                only(&[]);
                // the same two cards in play; the first and second slots swap them, with the same stat lines
                let mine: Vec<u8> = (0..MAX_SLOTS as u8).filter(|&s| a.slot_owner(s) == Some(me)).collect();
                assert!(mine.len() >= 2, "{tag}");
                for &s in &mine[2..] {
                    assert_eq!(a.encode_perm(s), b.encode_perm(s), "{tag}: another permanent differs");
                }
                assert_eq!(a.encode_perm(mine[0]).0, b.encode_perm(mine[1]).0, "{tag}: the carrier moved");
                assert_eq!(a.encode_perm(mine[1]).0, b.encode_perm(mine[0]).0, "{tag}");
                assert_ne!(a.encode_perm(mine[0]).0, b.encode_perm(mine[0]).0, "{tag}");
                for &s in &mine {
                    assert_eq!(a.encode_character(s), b.encode_character(s), "{tag}: the stat lines differ");
                }
            }
            (Family::State, "help") | (Family::State, "held_out_help") => {
                only(&[(1, "board")]);
                let (x, y) = (field(a, 1, "board").to_string(), field(b, 1, "board").to_string());
                assert!(x.contains("dmg1") && !y.contains("dmg1"), "{tag}: damage");
            }
            (Family::State, "help_exerted") => {
                only(&[(0, "board")]);
                assert!(field(a, 0, "board").to_string().contains("|dry|") && field(b, 0, "board").to_string().contains("|new|"), "{tag}");
            }
            (Family::State, _) | (Family::Shift, _) => {
                only(&[(0, "hand")]);
                assert!(one_entry_swapped(&field(a, 0, "hand"), &field(b, 0, "hand")), "{tag}: more than one hand card differs");
            }
            (Family::Discount, _) => {
                only(&[]);
                assert_eq!(a.scenario_pending_discounts(me).len(), 1, "{tag}: the discount in A");
                assert!(b.scenario_pending_discounts(me).is_empty(), "{tag}: a discount in B");
                assert!(!sc.x.iter().any(|m| legal(b).contains(m)), "{tag}: the discounted card is playable without the discount");
            }
            (Family::KnownHand, _) => {
                // the same public position, the same cards in each seat's hidden zones, the mover's own hand the same;
                // only the mover's knowledge differs: it knows the returned card in A
                assert_eq!(scenarios::public_text(a, me), scenarios::public_text(b, me), "{tag}: the positions as the mover sees them differ");
                for p in 0..2u8 {
                    assert_eq!(sorted_hidden(a, p), sorted_hidden(b, p), "{tag}: seat {p}'s hidden cards differ");
                }
                assert_eq!(field(a, me as usize, "hand"), field(b, me as usize, "hand"), "{tag}");
                assert_eq!(a.know_hand_facts(me, 1 - me).len(), 1, "{tag}: the returned card is not known in A");
                assert!(b.know_hand_facts(me, 1 - me).is_empty(), "{tag}: B knows a hand card");
                assert!(b.know_floats(me, 1 - me).is_empty(), "{tag}");
                assert_eq!(a.scenario_history_count("played", me), b.scenario_history_count("played", me), "{tag}");
                assert_eq!(legal(a), legal(b), "{tag}");
            }
        }
        checked += 1;
    }
    assert_eq!(checked, scs.len());
}

#[test]
fn the_same_seed_gives_the_same_scenarios() {
    let cat = catalog();
    let one = all_scenarios(&cat, SEED, 10);
    let two = all_scenarios(&cat, SEED, 10);
    assert_eq!(one.len(), two.len());
    for (x, y) in one.iter().zip(&two) {
        assert_eq!(x.to_json(), y.to_json(), "{}", x.id);
        for k in 0..2 {
            assert_eq!(x.side(k).summary(), y.side(k).summary(), "{} side {k}", x.id);
            assert_eq!(x.side(k).fingerprint(), y.side(k).fingerprint(), "{} side {k}", x.id);
            assert_eq!(x.side(k).know_view(x.me), y.side(k).know_view(y.me), "{} side {k}", x.id);
        }
    }
    let other = all_scenarios(&cat, SEED + 1, 10);
    let a: Vec<String> = one.iter().map(|s| s.to_json().to_string()).collect();
    let b: Vec<String> = other.iter().map(|s| s.to_json().to_string()).collect();
    assert_ne!(a, b, "another seed gives another sample");
}

/// A pilot that isn't a network: the first move whose card costs the most, with a one-hot policy. Any pilot plugs in the
/// same way (CardNet will).
struct Costliest;

impl Pilot for Costliest {
    fn name(&self) -> String {
        "costliest".into()
    }

    fn decide(&mut self, g: &Game, me: u8, legal: &[Move], _seed: u64) -> Decision {
        let cost = |m: &Move| match m {
            Move::Play { hand, .. } => g.db.cards[g.hand_card(me, *hand) as usize].cost as i32,
            Move::EndTurn => -1,
            _ => 0,
        };
        let chosen = (0..legal.len()).fold(0, |b, i| if cost(&legal[i]) > cost(&legal[b]) { i } else { b });
        let mut policy = vec![0f32; legal.len()];
        policy[chosen] = 1.0;
        Decision { chosen, value: 0.0, policy }
    }

    fn stochastic(&self) -> bool {
        false
    }
}

fn champion_files() -> Option<(PathBuf, PathBuf)> {
    let lab = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../../");
    let net = std::env::var("SCENARIO_NET").map(PathBuf::from).unwrap_or(lab.join("planner/runs/az-loop-v4-20261122/b3/loop/nets/net-008.json"));
    let enc = std::env::var("SCENARIO_ENCODER").map(PathBuf::from).unwrap_or(lab.join("planner/runs/az-scale-20261120/encoder/encoder.json"));
    (net.exists() && enc.exists()).then_some((net, enc))
}

#[test]
fn the_harness_runs_end_to_end() {
    let cat = catalog();
    let scs = all_scenarios(&cat, SEED, 2);
    let refs: Vec<&Scenario> = scs.iter().collect();
    // any pilot through the trait
    let make = || -> Box<dyn Pilot> { Box::new(Costliest) };
    let res = harness::run_all(&refs, &make, 3, 1, 2);
    assert_eq!(res.len(), scs.len());
    for r in &res {
        assert!(r.shift.is_finite() && r.decision.is_finite(), "{}", r.id);
        assert_eq!(r.same_position, None, "a pilot without inputs reports none");
    }
    let sum = harness::summarize(&res, 200, 3);
    assert!(sum["overall"]["pairs"].as_u64().unwrap() > 0);
    // the champion, when its files are here
    let Some((net_path, enc_path)) = champion_files() else {
        eprintln!("the champion's files are not on this machine: its part of the test is skipped");
        return;
    };
    let enc = lorcana_planner::encode::Encoder::try_load(&enc_path).expect("the champion's encoder");
    let net = lorcana_planner::az::AzNet::load(&net_path, &enc).expect("the champion's network");
    let few: Vec<Scenario> = Family::ALL
        .iter()
        .filter_map(|f| scs.iter().find(|s| s.family == *f && !s.held_out).cloned())
        .collect();
    let verdicts = harness::reference_all(&few, &net, &enc, &RefConfig { sims: 24, seeds: 2, ..RefConfig::default() }, 2);
    assert_eq!(verdicts.len(), few.len());
    for v in &verdicts {
        assert!(v.d.iter().all(|d| d.is_finite()) && v.shift.is_finite(), "{}", v.reason);
    }
    // balancing sets the mover's lore, the same on both sides, and changes nothing else
    let mut few = few;
    for sc in few.iter_mut() {
        let before = differing(&sc.a, &sc.b);
        let lore = harness::balance(sc, &net, &enc);
        assert!(harness::BALANCE_LORE.contains(&lore), "{}: lore {lore}", sc.id);
        assert_eq!((sc.a.lore(sc.me), sc.b.lore(sc.me)), (lore, lore), "{}", sc.id);
        assert_eq!(differing(&sc.a, &sc.b), before, "{}: balancing changed what differs", sc.id);
        assert_eq!(sc.a.lore(1 - sc.me), sc.b.lore(1 - sc.me), "{}", sc.id);
    }
    let few_refs: Vec<&Scenario> = few.iter().collect();
    for sims in [0usize, 8] {
        let cfg = lorcana_planner::az::AzConfig { sims, cpuct: 0.75, fpu: 0.2, dirichlet_eps: 0.0, ..Default::default() };
        let make = || -> Box<dyn Pilot + '_> { Box::new(harness::AzScenarioPilot::new(&net, &enc, cfg, "champion")) };
        let res = harness::run_all(&few_refs, &make, 2, 5, 2);
        assert_eq!(res.len(), few.len());
        for (r, sc) in res.iter().zip(&few) {
            for s in &r.sides {
                assert!((-1.0..=1.0).contains(&s.value), "{}: value {}", r.id, s.value);
                assert!(s.px >= 0.0 && s.py >= 0.0 && s.px + s.py <= 1.0 + 1e-5, "{}: policy mass", r.id);
                assert_eq!(s.chosen.len(), 2, "{}: two seeds", r.id);
            }
            assert!(r.same_position.is_some() && r.same_inputs.is_some(), "{}", r.id);
            // what the champion's evaluator reads, by construction of the families
            match sc.family {
                Family::Copy | Family::KnownHand | Family::Discount => assert_eq!(r.same_position, Some(true), "{}", r.id),
                Family::Shift => assert_eq!(r.same_position, Some(false), "{}: the hands differ", r.id),
                _ => {}
            }
            if sc.family == Family::KnownHand {
                assert_eq!(r.same_inputs, Some(true), "{}: the champion's network reads nothing of the knowledge record", r.id);
            }
            if sc.family == Family::Copy {
                assert_eq!(r.same_inputs, Some(false), "{}: its move features carry the actor's card", r.id);
            }
        }
        let sum = harness::summarize(&res, 100, 1);
        assert_eq!(sum["overall"]["pairs"].as_u64().unwrap() as usize, few.len());
    }
    let _ = Arc::clone(&cat.db);
}

#[test]
fn bootstrap_intervals_hold_the_rate() {
    let hits: Vec<bool> = (0..40).map(|i| i % 4 != 0).collect();
    let (r, lo, hi) = harness::rate_ci(&hits, 2000, 9);
    assert!((r - 0.75).abs() < 1e-9);
    assert!(lo <= r && r <= hi && lo > 0.5 && hi < 0.95, "{lo} {r} {hi}");
    assert_eq!(harness::rate_ci(&[true; 10], 100, 1), (1.0, 1.0, 1.0));
}
