//! The no-peeking checks of planner/test_planner.py, in this engine: the pilot reads the true
//! position only to build a re-dealt copy, so moving the cards it cannot see (its own deck order;
//! the opponent's hand and deck, pooled) must change neither the copy nor any decision.
//!
//! Positions come from random play with random Core decks (as `_midgame_states` does): seat 0 to
//! move in its own turn, with hidden cards on both sides.

use lorcana_engine::*;
use lorcana_planner::search::{Aggregate, LoreBoardScorer, Pilot, PlannerConfig};
use lorcana_planner::Scorer;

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

/// search.py `random_deck`: two inks, 60 cards from four copies of each pool card of those inks.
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

fn hand(g: &Game, seat: u8) -> Vec<u16> {
    (0..g.hand_len(seat)).map(|i| g.hand_card(seat, i)).collect()
}

/// test_planner.py `_midgame_states`: seat-0 decision points in seat 0's turn with hidden cards on
/// both sides.
fn midgame_states(count: usize, seed: u64) -> Vec<Game> {
    let db = db();
    let pool = core_pool(&db);
    let mut found = Vec::new();
    let mut g_i = 0u64;
    while found.len() < count && g_i < 200 {
        let mut rng = Rng::new(seed + g_i);
        let a = random_deck(&db, &pool, &mut rng);
        let b = random_deck(&db, &pool, &mut rng);
        let mut s = Game::begin(db.clone(), &a, &b, seed + g_i, Opening::Keep);
        let steps = 20 + rng.gen_index(70);
        for _ in 0..steps {
            if s.outcome() != Outcome::Ongoing {
                break;
            }
            let legal = s.legal();
            let mv = legal.as_slice()[rng.gen_index(legal.len)];
            s.apply(mv);
        }
        g_i += 1;
        if s.outcome() == Outcome::Ongoing
            && s.active() == 0
            && s.to_move() == 0
            && s.legal().len > 1
            && s.hand_len(1) > 0
            && s.deck_len(1) > 3
            && s.deck_len(0) > 3
        {
            found.push(s);
        }
    }
    found
}

/// test_planner.py `_move_hidden_cards`: same public information and own hand, different hidden
/// truth (own deck order, the opponent's hand and deck, the engine's RNG). A deck's faceup top card
/// (Roz - Always Watching, `public_deck_top`) is public information and stays; with none, the same
/// shuffles as test_planner.py's.
fn move_hidden_cards(s: &Game, rng: &mut Rng) -> Game {
    let mut t = s.clone();
    let faceup = |seat: u8| s.public_deck_top(seat).is_some() as usize;
    let mut deck0 = t.search_deck(0);
    rng.shuffle(&mut deck0[faceup(0)..]);
    let hand0 = hand(&t, 0);
    t.set_zone_cards(0, &deck0, &hand0, None);
    let deck1 = t.search_deck(1);
    let (top1, rest1) = deck1.split_at(faceup(1));
    let mut pool = hand(&t, 1);
    let h = pool.len();
    pool.extend_from_slice(rest1);
    rng.shuffle(&mut pool);
    t.set_zone_cards(1, &[top1, &pool[h..]].concat(), &pool[..h], None);
    *t.rng_mut() = Rng::new(rng.next_u64());
    t
}

/// Everything the re-deal decides: both decks in order, the opponent's hand in order, and the
/// engine's RNG.
fn hidden(d: &Game) -> (Vec<u16>, Vec<u16>, Vec<u16>, String) {
    (d.search_deck(0), hand(d, 1), d.search_deck(1), format!("{:?}", d.seed_rng()))
}

#[test]
fn redealt_copy_ignores_where_hidden_cards_really_are() {
    let mut rng = Rng::new(8);
    let states = midgame_states(6, 1200);
    assert!(states.len() >= 4, "found {}", states.len());
    for s in &states {
        for trial in 0..3u64 {
            let variant = move_hidden_cards(s, &mut rng);
            assert_ne!(hidden(s), hidden(&variant), "the variant must move hidden cards");
            let copies: Vec<Game> = [s, &variant]
                .iter()
                .map(|state| Pilot::new(PlannerConfig { seed: 500 + trial, ..PlannerConfig::default() }, LoreBoardScorer).determinize(state, 0))
                .collect();
            assert_eq!(hidden(&copies[0]), hidden(&copies[1]), "re-dealt copy depended on the true hidden arrangement");
            assert_eq!(copies[0].summary(), copies[1].summary());
            // My hand and everything public is kept; hidden zones keep their cards and sizes.
            assert_eq!(hand(&copies[0], 0), hand(s, 0));
            let pub_view = |g: &Game| {
                let v = g.summary();
                let p = |i: usize| (v["players"][i]["board"].clone(), v["players"][i]["discard"].clone(), v["players"][i]["inkwell"].clone(), v["players"][i]["lore"].clone());
                (p(0), p(1), v["turn"].clone(), v["active"].clone())
            };
            assert_eq!(pub_view(&copies[0]), pub_view(s));
            let sorted = |mut v: Vec<u16>| {
                v.sort_unstable();
                v
            };
            assert_eq!(sorted(copies[0].search_deck(0)), sorted(s.search_deck(0)));
            let pool = |g: &Game| sorted([hand(g, 1), g.search_deck(1)].concat());
            assert_eq!(pool(&copies[0]), pool(s));
            assert_eq!((copies[0].hand_len(1), copies[0].deck_len(1)), (s.hand_len(1), s.deck_len(1)));
        }
    }
}

/// A score that peeks: the stand-in plus a small term mixing the hidden zones of the position it
/// is given (the top of my deck, the opponent's first hand cards) with what my moves change (lore,
/// ink, board, my hand), so different hidden cards rank the moves differently. The search only ever gives
/// it re-dealt copies, so if a copy depended on where the hidden cards really are, its decisions
/// would show it.
struct Peeker;

impl Scorer for Peeker {
    fn value(&self, g: &Game, me: u8) -> f64 {
        let base = LoreBoardScorer.value(g, me);
        if g.outcome() != Outcome::Ongoing {
            return base;
        }
        let top = g.search_deck(me).first().copied().unwrap_or(0) as u64;
        let theirs: u64 = hand(g, 1 - me).iter().take(2).map(|&c| c as u64).sum();
        let held: u64 = hand(g, me).iter().map(|&c| c as u64).sum();
        let mine = 7 * g.lore(me).max(0) as u64 + 3 * g.ink_total(me) as u64 + g.board_slots(me).len() as u64 + 5 * held;
        base + 0.02 * ((top * 31 + theirs * 17 + mine) % 13) as f64
    }
}

#[test]
fn hidden_cards_never_change_a_decision() {
    let mut rng = Rng::new(5);
    let states = midgame_states(6, 900);
    assert!(states.len() >= 4, "found {}", states.len());
    let mut plans = 0;
    for s in &states {
        for trial in 0..2u64 {
            let variant = move_hidden_cards(s, &mut rng);
            let decisions: Vec<((usize, Vec<Move>), (usize, Vec<Move>))> = [s, &variant]
                .iter()
                .map(|state| {
                    let cfg = PlannerConfig { seed: 77 + trial, width: 6, depth: 6, ..PlannerConfig::default() };
                    let legal = state.legal();
                    let mut pilot = Pilot::new(cfg, LoreBoardScorer);
                    let plain = (pilot.choose(state, 0, legal.as_slice()), pilot.plan());
                    let mut pilot = Pilot::new(cfg, Peeker);
                    let peeking = (pilot.choose(state, 0, legal.as_slice()), pilot.plan());
                    (plain, peeking)
                })
                .collect();
            assert_eq!(decisions[0], decisions[1], "planner decision depended on hidden cards");
            plans += (!decisions[0].0 .1.is_empty()) as usize;
        }
    }
    assert!(plans > 0, "no decision left a plan to compare");
}

#[test]
fn hidden_cards_never_change_a_decision_with_several_redeals() {
    // The same check with four re-deals per search, for both ways of combining them.
    let mut rng = Rng::new(6);
    let states = midgame_states(6, 900);
    assert!(states.len() >= 4, "found {}", states.len());
    let mut plans = 0;
    for s in &states {
        for aggregate in [Aggregate::Mean, Aggregate::Vote] {
            let variant = move_hidden_cards(s, &mut rng);
            type Hidden = (Vec<u16>, Vec<u16>, Vec<u16>, String);
            let decisions: Vec<((usize, Vec<Move>), (usize, Vec<Move>), Vec<Hidden>)> = [s, &variant]
                .iter()
                .map(|state| {
                    let cfg = PlannerConfig { seed: 31, width: 6, depth: 6, samples: 4, aggregate, ..PlannerConfig::default() };
                    let legal = state.legal();
                    let mut pilot = Pilot::new(cfg, LoreBoardScorer);
                    pilot.set_record(true);
                    let plain = (pilot.choose(state, 0, legal.as_slice()), pilot.plan());
                    // Every re-deal's copy, as each re-deal's search recorded it at the start of the turn.
                    let starts: Vec<Hidden> = pilot
                        .take_records()
                        .iter()
                        .filter(|r| r.kind == lorcana_planner::search::RecordKind::TurnStart)
                        .map(|r| hidden(&r.game))
                        .collect();
                    let mut pilot = Pilot::new(cfg, Peeker);
                    let peeking = (pilot.choose(state, 0, legal.as_slice()), pilot.plan());
                    (plain, peeking, starts)
                })
                .collect();
            assert!(decisions[0].2.is_empty() || decisions[0].2.len() == 4, "one copy per re-deal");
            assert_eq!(decisions[0].2, decisions[1].2, "{aggregate:?}: a re-deal's copy depended on hidden cards");
            assert_eq!(decisions[0], decisions[1], "{aggregate:?}: a decision depended on hidden cards");
            plans += (!decisions[0].1 .1.is_empty()) as usize;
        }
    }
    assert!(plans > 0, "no decision left a plan to compare");
}

/// What every player may see stays, and nothing else leaks. Roz - Always Watching on both sides
/// makes both decks play with their top card faceup (public: 5.1.1.9, 7.1.3). In random positions
/// moving the hidden cards (my deck under its top card; the opponent's hand and the rest of their
/// deck) changes neither the copy, with any setting of the options, nor a decision; every copy keeps
/// both faceup top cards; and over many re-deals a hidden card lands where it really is only about
/// as often as chance says, while the copies vary.
#[test]
fn faceup_top_cards_stay_and_hidden_cards_still_never_matter() {
    let db = db();
    let roz = db.require("Roz - Always Watching");
    let mut rng = Rng::new(23);
    let states: Vec<Game> = midgame_states(6, 1500)
        .into_iter()
        .filter_map(|mut s| {
            s.test_spawn(0, roz, false, false)?;
            s.test_spawn(1, roz, false, false)?;
            Some(s)
        })
        .collect();
    assert!(states.len() >= 4, "found {}", states.len());
    let d = PlannerConfig::default();
    let options = [d, PlannerConfig { keep_looked_at: true, ..d }, PlannerConfig { hide_all: true, ..d }, PlannerConfig { keep_looked_at: true, hide_all: true, ..d }];
    let mut plans = 0;
    for s in &states {
        let tops = [s.search_deck(0)[0], s.search_deck(1)[0]];
        assert_eq!([s.public_deck_top(0), s.public_deck_top(1)], [Some(tops[0]), Some(tops[1])]);
        for trial in 0..3u64 {
            let variant = move_hidden_cards(s, &mut rng);
            assert_ne!(hidden(s), hidden(&variant), "the variant must move hidden cards");
            assert_eq!([variant.search_deck(0)[0], variant.search_deck(1)[0]], tops, "and only hidden ones");
            for cfg in options {
                let copies: Vec<Game> = [s, &variant].iter().map(|x| Pilot::new(PlannerConfig { seed: 900 + trial, ..cfg }, LoreBoardScorer).determinize(x, 0)).collect();
                assert_eq!(hidden(&copies[0]), hidden(&copies[1]), "{cfg:?}: a copy depended on the true hidden arrangement");
                assert_eq!(copies[0].summary(), copies[1].summary(), "{cfg:?}");
                assert_eq!([copies[0].search_deck(0)[0], copies[0].search_deck(1)[0]], tops, "{cfg:?}: both faceup top cards stay on top");
            }
            // The peeking score reads the top card of my deck, which every player sees here.
            let decisions: Vec<(usize, Vec<Move>)> = [s, &variant]
                .iter()
                .map(|state| {
                    let cfg = PlannerConfig { seed: 300 + trial, width: 6, depth: 6, ..d };
                    let legal = state.legal();
                    let mut pilot = Pilot::new(cfg, Peeker);
                    (pilot.choose(state, 0, legal.as_slice()), pilot.plan())
                })
                .collect();
            assert_eq!(decisions[0], decisions[1], "a decision depended on hidden cards");
            plans += (!decisions[0].1.is_empty()) as usize;
        }
    }
    assert!(plans > 0, "no decision left a plan to compare");
    // Where the hidden cards land: the card under my faceup top card, and the opponent's first hand
    // card, against the share of their pool that is that card.
    let n = 400u64;
    for s in &states {
        let (mine, theirs) = (s.search_deck(0), hand(s, 1));
        let their_pool = [theirs.clone(), s.search_deck(1)[1..].to_vec()].concat();
        let (mut hits, mut seen) = ([0u64; 2], std::collections::BTreeSet::new());
        for seed in 0..n {
            let c = Pilot::new(PlannerConfig { seed: 5000 + seed, ..d }, LoreBoardScorer).determinize(s, 0);
            hits[0] += (c.search_deck(0)[1] == mine[1]) as u64;
            hits[1] += (hand(&c, 1)[0] == theirs[0]) as u64;
            seen.insert(c.search_deck(0)[1]);
        }
        let share = |pool: &[u16], card: u16| pool.iter().filter(|&&c| c == card).count() as f64 / pool.len() as f64;
        for (k, p, what) in [(0, share(&mine[1..], mine[1]), "the card under my faceup top card"), (1, share(&their_pool, theirs[0]), "the opponent's first hand card")] {
            let (mean, sd) = (n as f64 * p, (n as f64 * p * (1.0 - p)).sqrt());
            // Too often would follow the truth, too rarely would avoid it: either way it leaks.
            assert!((hits[k] as f64 - mean).abs() <= 4.0 * sd + 2.0, "{what}: where it really is in {} of {n} re-deals, chance {mean:.1}", hits[k]);
        }
        let kinds = mine[1..].iter().collect::<std::collections::BTreeSet<_>>().len();
        assert!(seen.len() >= kinds.min(3), "the re-deals vary: {} different cards under the top card", seen.len());
    }
}

#[test]
fn a_choice_in_the_opponents_turn_ignores_hidden_cards() {
    // The opponent plays Sudden Chill ("Each opponent chooses and discards a card"): I choose in
    // their turn, which is the greedy one-step decision on a re-dealt copy.
    let db = db();
    let pool = core_pool(&db);
    let chill = db.require("Sudden Chill");
    let mut rng = Rng::new(21);
    let mut checked = 0;
    for game in 0..6u64 {
        let a = random_deck(&db, &pool, &mut rng);
        let b = random_deck(&db, &pool, &mut rng);
        let mut g = Game::begin(db.clone(), &a, &b, 400 + game, Opening::Keep);
        g.test_main(1);
        g.test_hand(1, chill);
        g.test_ink(1, 2);
        let play = Move::Play { hand: g.hand_len(1) - 1, how: How::Cast { exerted: false } };
        assert!(g.legal().as_slice().contains(&play));
        g.apply(play);
        assert_eq!((g.active(), g.to_move()), (1, 0));
        let legal = g.legal();
        assert!(legal.len > 1);
        for trial in 0..3u64 {
            let variant = move_hidden_cards(&g, &mut rng);
            let picks: Vec<(usize, usize)> = [&g, &variant]
                .iter()
                .map(|state| {
                    let cfg = PlannerConfig { seed: 9 + trial, ..PlannerConfig::default() };
                    let plain = Pilot::new(cfg, LoreBoardScorer).choose(state, 0, legal.as_slice());
                    let peeking = Pilot::new(cfg, Peeker).choose(state, 0, legal.as_slice());
                    (plain, peeking)
                })
                .collect();
            assert_eq!(picks[0], picks[1], "a choice in the opponent's turn depended on hidden cards");
            checked += 1;
        }
    }
    assert_eq!(checked, 18);
}

#[test]
fn self_play_games_finish() {
    // test_planner.py `test_games_finish_legally`, with both seats planning.
    let db = db();
    let pool = core_pool(&db);
    let mut rng = Rng::new(11);
    for game in 0..2u64 {
        let a = random_deck(&db, &pool, &mut rng);
        let b = random_deck(&db, &pool, &mut rng);
        let mut g = Game::begin(db.clone(), &a, &b, 31 + game, Opening::Keep);
        let cfg = PlannerConfig { width: 6, depth: 8, ..PlannerConfig::default() };
        let mut pilots = [Pilot::new(cfg, LoreBoardScorer), Pilot::new(PlannerConfig { seed: 1, ..cfg }, LoreBoardScorer)];
        let mut moves = 0;
        while g.outcome() == Outcome::Ongoing {
            let seat = g.to_move();
            let legal = g.legal();
            assert!(legal.len > 0, "no legal move in an ongoing game");
            let i = pilots[seat as usize].choose(&g, seat, legal.as_slice());
            assert!(i < legal.len);
            g.apply(legal.as_slice()[i]);
            moves += 1;
            assert!(moves < 5000, "game did not finish");
        }
        assert!(g.audit().is_ok(), "{:?}", g.audit());
    }
}
