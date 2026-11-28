//! CardNet as a search pilot (crate::cardnet_pilot, az.rs `PilotNet::Card`):
//! * the moves the search gives the network are exactly `Observer::moves_of`'s, with and without the effect preview, and
//!   a value-only call is the network's value of the observation;
//! * a CardNet pilot plays 200 whole games on random Core decks (a quarter with the opening mulligan answered by the
//!   value mulligan, root noise, temperature, playout cap randomization, recording) without an error, and plays the
//!   same games again from the same seeds;
//! * every recorded decision holds the observation of the real game from the mover's side (the searched copy carries
//!   the mover's knowledge), its moves as the policy reads them in the most-visited-first order, valid entity links, and
//!   the move the driver says was played;
//! * a network file is told apart from an AzNet's by its format, and a CardNet pilot can be shared between threads.

use std::sync::Arc;

use lorcana_engine::*;
use lorcana_planner::az::{AzConfig, AzPilot, MulliganMode, PilotNet, Redeal, MAX_RECORDED_MOVES};
use lorcana_planner::cardnet::model::{CardNet, CardNetConfig};
use lorcana_planner::cardnet::obs::N_SCALARS;
use lorcana_planner::cardnet::record::NO_MOVE;
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet::{move_nums, MoveObs, NO_ENTITY};
use lorcana_planner::cardnet_pilot::{self, CardDecision, CardNetPilot, CardWork};
use lorcana_planner::encode::Encoder;
use lorcana_planner::pycompat::Pcg64;

const CORE_POOL: &str = include_str!("../../../data/core_pool.txt");

fn core_pool(db: &CardDb) -> Vec<u16> {
    let mut out: Vec<u16> = CORE_POOL
        .lines()
        .map(str::trim)
        .filter(|l| !l.is_empty())
        .filter_map(|name| db.get(name))
        .filter(|&id| db.cards[id as usize].implemented && db.cards[id as usize].inks != 0)
        .collect();
    out.sort_unstable();
    out.dedup();
    out
}

/// Two inks, 60 cards from four copies of each pool card of those inks (as tests/az_redeals.rs).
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

/// A fresh network (`CardNet::init`) with its output layers drawn too, so values and priors differ between positions.
fn lively_net(tokens: &CardTokens, preview: bool, seed: u64) -> CardNet {
    let mut net = CardNet::init(CardNetConfig::new(N_SCALARS, tokens.vocabulary.len(), preview, seed), tokens).unwrap();
    let mut r = Pcg64::from_seed(seed ^ 0x5eed);
    for (name, scale) in [("wv", 0.3), ("bv", 0.1), ("wp", 0.5), ("bp", 0.2)] {
        for x in net.array_mut(name) {
            *x = (r.standard_normal() * scale) as f32;
        }
    }
    net
}

fn enc() -> &'static Encoder {
    static E: std::sync::OnceLock<Encoder> = std::sync::OnceLock::new();
    E.get_or_init(Encoder::v4)
}

fn tokens() -> &'static CardTokens {
    static T: std::sync::OnceLock<CardTokens> = std::sync::OnceLock::new();
    T.get_or_init(CardTokens::builtin)
}

fn pilot(preview: bool, seed: u64) -> CardNetPilot<'static> {
    CardNetPilot::new(&lively_net(tokens(), preview, seed), enc(), tokens(), serde_json::Value::Null).unwrap()
}

#[test]
fn a_cardnet_pilot_is_shared_between_threads() {
    fn sync<T: Sync + Send>() {}
    sync::<CardNetPilot<'static>>();
}

#[test]
fn the_search_codes_the_observers_moves() {
    let db: Arc<CardDb> = db();
    let pool = core_pool(&db);
    let (plain, preview) = (pilot(false, 3), pilot(true, 4));
    assert_eq!((plain.moves_version(), preview.moves_version()), (4, 5));
    let mut w = CardWork::new();
    let (mut positions, mut moves) = (0usize, 0usize);
    for k in 0..12u64 {
        let mut rng = Rng::new(71_000 + k);
        let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
        let mut g = Game::begin(db.clone(), &a, &b, 71_000 + k, if k % 3 == 0 { Opening::Mulligan } else { Opening::Keep });
        for _ in 0..400 {
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            let legal = g.legal();
            let legal = legal.as_slice().to_vec();
            let me = g.to_move();
            if legal.len() > 1 {
                // the searched copy, as a CardNet search makes it
                let copy = g.redeal_known_tracked(me, &mut rng);
                for cp in [&plain, &preview] {
                    let want: Vec<MoveObs> = cp.observer.moves(&copy, me, cp.preview).into_iter().map(|(_, _, o)| o).collect();
                    cp.moves_into(&copy, me, &legal, &mut w);
                    assert_eq!(w.n_moves, legal.len());
                    assert_eq!(&w.moves[..w.n_moves], &want[..], "game {k}: the search's moves are not the observer's");
                    // a value-only call is the network's value of the observation
                    let mut logits = Vec::new();
                    let v = cp.evaluate(&copy, me, None, &mut w, &mut logits);
                    assert!(logits.is_empty());
                    assert_eq!(v, cp.eval.evaluate(&cp.observer.observe(&copy, me), &[]).0);
                    let v2 = cp.evaluate(&copy, me, Some(&legal), &mut w, &mut logits);
                    let (v3, l3) = cp.eval.evaluate(&cp.observer.observe(&copy, me), &want);
                    assert_eq!((v2, &logits), (v3, &l3));
                }
                positions += 1;
                moves += legal.len();
            }
            let pick = rng.gen_index(legal.len());
            g.apply(legal[pick]);
        }
    }
    assert!(positions > 500 && moves > 5_000, "coverage: {positions} positions, {moves} moves");
}

/// One game of two CardNet pilots made by `make`; returns the moves picked and both seats' recorded decisions, after
/// checking every recorded decision against the real game.
fn play<'p>(db: &Arc<CardDb>, cp: &'p CardNetPilot<'p>, a: &[u16], b: &[u16], seed: u64, opening: Opening, make: &dyn Fn(u64) -> AzPilot<'p>)
        -> (Vec<u16>, Vec<CardDecision>, bool) {
    let mut pilots = [make(2 * seed), make(2 * seed + 1)];
    let mut g = Game::begin(db.clone(), a, b, seed, opening);
    let mut moves = Vec::new();
    while g.outcome() == Outcome::Ongoing && moves.len() < 3000 {
        let legal = g.legal();
        let legal = legal.as_slice().to_vec();
        let me = g.to_move();
        let p = &mut pilots[me as usize];
        let before = p.card_decisions.len();
        let k = p.choose(&g, me, &legal);
        assert!(k < legal.len(), "game {seed}: pick {k} of {}", legal.len());
        assert!(p.decisions.is_empty(), "a CardNet pilot recorded an AzNet decision");
        if p.card_decisions.len() > before {
            let d = p.card_decisions.last_mut().unwrap();
            d.ply = moves.len() as u32;
            d.set_played(k, false);
            // the recorded observation is the real game's, from the mover's side
            assert_eq!(d.obs, cp.observer.observe(&g, me), "game {seed} ply {}: the recorded observation is not the game's", moves.len());
            assert_eq!(usize::from(d.legal), legal.len());
            assert_eq!(d.moves.len(), legal.len().min(MAX_RECORDED_MOVES));
            assert!(d.visits.iter().map(|&v| u32::from(v)).sum::<u32>() > 0);
            assert!(d.visits.windows(2).all(|w| w[0] >= w[1]), "most visited first");
            assert!(d.root_value.is_finite() && d.root_value.abs() <= 1.0 + 1e-6);
            let ne = d.obs.entities.len();
            for m in &d.moves {
                assert_eq!(m.nums.len(), move_nums(cp.preview));
                assert!(m.actor == NO_ENTITY || usize::from(m.actor) < ne);
                assert!(m.target == NO_ENTITY || usize::from(m.target) < ne);
            }
            // the recorded moves are the legal moves' MoveObs, by their legal index
            let all: Vec<MoveObs> = cp.observer.moves(&g, me, cp.preview).into_iter().map(|(_, _, o)| o).collect();
            for (m, &i) in d.moves.iter().zip(&d.legal_index) {
                assert_eq!(m, &all[usize::from(i)], "game {seed}: a recorded move is not its legal move's");
            }
            if legal.len() <= MAX_RECORDED_MOVES {
                assert_ne!(d.played, NO_MOVE);
                assert_eq!(usize::from(d.legal_index[usize::from(d.played)]), k);
            }
        }
        g.apply(legal[k]);
        moves.push(k as u16);
    }
    let finished = g.outcome() != Outcome::Ongoing;
    let [p0, p1] = pilots;
    let mut decisions = p0.card_decisions;
    decisions.extend(p1.card_decisions);
    (moves, decisions, finished)
}

#[test]
fn a_cardnet_pilot_plays_200_games_and_repeats_them() {
    let db: Arc<CardDb> = db();
    let pool = core_pool(&db);
    let cp = pilot(false, 9);
    let cfg = AzConfig { sims: 8, dirichlet_alpha: 1.0, ..AzConfig::default() };
    let make = |seed: u64| {
        let mut p = AzPilot::card(&cp, cfg, seed);
        (p.noise, p.temp_moves, p.record, p.fast_sims, p.full_prob) = (true, 15, true, 4, 0.5);
        p.mulligan = MulliganMode::Value { screen: 2, finalists: 2, samples: 2 };
        assert_eq!(p.redeal, Redeal::Known);
        assert!(p.net().is_card());
        p
    };
    let deals: Vec<(Vec<u16>, Vec<u16>, u64, Opening)> = (0..200u64)
        .map(|k| {
            let mut rng = Rng::new(72_000 + k);
            let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
            (a, b, 72_000 + k, if k % 4 == 3 { Opening::Mulligan } else { Opening::Keep })
        })
        .collect();
    let threads = 4;
    let results: Vec<(usize, Vec<u16>, Vec<CardDecision>, bool)> = std::thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|t| {
                let (deals, db, cp, make) = (&deals, &db, &cp, &make);
                s.spawn(move || {
                    (t..deals.len()).step_by(threads).map(|i| {
                        let (a, b, seed, opening) = &deals[i];
                        let (m, d, f) = play(db, cp, a, b, *seed, *opening, make);
                        (i, m, d, f)
                    }).collect::<Vec<_>>()
                })
            })
            .collect();
        handles.into_iter().flat_map(|h| h.join().expect("a game panicked")).collect()
    });
    assert_eq!(results.len(), 200);
    let finished = results.iter().filter(|r| r.3).count();
    let plies: usize = results.iter().map(|r| r.1.len()).sum();
    let recorded: usize = results.iter().map(|r| r.2.len()).sum();
    eprintln!("200 games: {finished} finished, {plies} plies, {recorded} recorded decisions");
    assert_eq!(finished, 200, "every game ends");
    assert!(recorded > 2_000, "only {recorded} recorded decisions");
    // the same seeds play the same games
    for r in results.iter().filter(|r| r.0 % 10 == 0) {
        let (a, b, seed, opening) = &deals[r.0];
        let (m, d, _) = play(&db, &cp, a, b, *seed, *opening, &make);
        assert_eq!(m, r.1, "game {seed}: the same seeds played another game");
        assert_eq!(d, r.2, "game {seed}: the same seeds recorded other decisions");
    }
}

#[test]
fn network_files_are_told_apart_by_their_format() {
    let dir = std::path::Path::new(env!("CARGO_TARGET_TMPDIR")).join("cardnet_pilot_format");
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let net = lively_net(tokens(), false, 5);
    let path = dir.join("net.json");
    net.save(&path, vec![("made_by".into(), lorcana_planner::pycompat::J::str("test"))]).unwrap();
    assert!(cardnet_pilot::is_cardnet(&path).unwrap());
    let cp = CardNetPilot::load(&path, enc(), tokens()).unwrap();
    assert!(cp.header.get("vocabulary").is_none() && cp.header["made_by"] == "test");
    assert_eq!(cp.cfg, net.cfg);
    let az = dir.join("az.json");
    std::fs::write(&az, r#"{"format": "lorcana-az-net/1"}"#).unwrap();
    assert!(!cardnet_pilot::is_cardnet(&az).unwrap());
    assert!(cardnet_pilot::is_cardnet(&dir.join("missing.json")).is_err());
    // the CardNet pilot's search and an AzNet's differ only in the network
    let p = AzPilot::card(&cp, AzConfig::default(), 1);
    assert!(matches!(p.net(), PilotNet::Card(_)) && p.net().moves() == 4);
    assert_eq!(cardnet_pilot::tokens_sha256().len(), 64);
    let _ = std::fs::remove_dir_all(&dir);
}

/// The inference tables' speed-up, measured (docs/CARDNET.md 4.3: "the cached-table speed-up is measured, not assumed"):
/// on the decisions of 12 games (random moves, Core decks; every position with two or more moves, observed from the
/// mover's side with all its legal moves), microseconds per decision of `CardNetEval::evaluate_with` (every card's
/// products precomputed) against the training forward `CardNet::forward_batch` (each batch's cards read through the
/// card reader first) in batches of 1 and of 512, single-threaded, and the values agree. Run alone:
/// `cargo test --profile planner -p lorcana-planner --test cardnet_pilot -- --ignored --nocapture table_speedup`.
#[test]
#[ignore]
fn table_speedup() {
    use std::time::Instant;
    let db: Arc<CardDb> = db();
    let pool = core_pool(&db);
    let net = lively_net(tokens(), false, 31);
    let cp = CardNetPilot::new(&net, enc(), tokens(), serde_json::Value::Null).unwrap();
    let mut data: Vec<(lorcana_planner::cardnet::Obs, Vec<MoveObs>)> = Vec::new();
    for k in 0..12u64 {
        let mut rng = Rng::new(73_000 + k);
        let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
        let mut g = Game::begin(db.clone(), &a, &b, 73_000 + k, Opening::Keep);
        for _ in 0..400 {
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            let legal = g.legal();
            let legal = legal.as_slice().to_vec();
            let me = g.to_move();
            if legal.len() > 1 {
                let moves: Vec<MoveObs> = cp.observer.moves(&g, me, false).into_iter().map(|(_, _, o)| o).collect();
                data.push((cp.observer.observe(&g, me), moves));
            }
            g.apply(legal[rng.gen_index(legal.len())]);
        }
    }
    let n = data.len();
    let moves: usize = data.iter().map(|d| d.1.len()).sum();
    let mut s = lorcana_planner::cardnet::model::EvalScratch::default();
    let mut logits = Vec::new();
    let mut best = |f: &mut dyn FnMut() -> f32| -> f64 {
        let mut t = f64::MAX;
        for _ in 0..3 {
            let t0 = Instant::now();
            std::hint::black_box(f());
            t = t.min(t0.elapsed().as_secs_f64());
        }
        t * 1e6 / n as f64
    };
    let t_eval = best(&mut || data.iter().map(|(o, m)| cp.eval.evaluate_with(o, m, &mut s, &mut logits)).sum());
    let t_one = best(&mut || data.iter().map(|(o, m)| net.forward_batch(tokens(), &[(o, &m[..])]).0[0]).sum());
    let t_512 = best(&mut || {
        let pairs: Vec<(&lorcana_planner::cardnet::Obs, &[MoveObs])> = data.iter().map(|(o, m)| (o, &m[..])).collect();
        pairs.chunks(512).map(|c| net.forward_batch(tokens(), c).0.iter().sum::<f32>()).sum()
    });
    let (v_eval, _) = cp.eval.evaluate(&data[0].0, &data[0].1);
    let (v_fwd, _) = net.forward_batch(tokens(), &[(&data[0].0, &data[0].1[..])]);
    assert!((v_eval - v_fwd[0]).abs() < 1e-4, "{v_eval} {}", v_fwd[0]);
    println!("{n} decisions ({:.1} moves each): CardNetEval {t_eval:.1} us/decision; training forward {t_one:.1} us (batches of 1), \
              {t_512:.1} us (batches of 512); the tables are {:.1}x and {:.1}x faster", moves as f64 / n as f64, t_one / t_eval, t_512 / t_eval);
}
