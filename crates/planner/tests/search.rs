//! Unit tests for the turn search (crates/planner/src/search.rs) on small built positions.
//!
//! Synthetic cards (`CardDb::from_specs`) for the search itself; a few real catalog cards (Sudden
//! Chill) where an opponent's choice is needed.

use std::cell::RefCell;

use lorcana_engine::*;
use lorcana_planner::search::{Aggregate, LoreBoardScorer, Pilot, PlannerConfig, RecordKind, SearchInfo};
use lorcana_planner::{Scorer, WIN_VALUE};

fn spec_char(name: &str, cost: u8, s: i8, w: i8, l: i8) -> CardSpec {
    let mut c = CardSpec::character(name, cost, s, w, l);
    c.inkable = true;
    c.inks = INK_AMBER;
    c
}

/// Seat 0's main phase with both hands empty; card 0 fills both decks.
fn table(cards: Vec<CardSpec>) -> Game {
    let db = CardDb::from_specs(cards);
    let deck = vec![0u16; 20];
    let mut g = Game::begin(db, &deck, &deck, 7, Opening::Keep);
    g.test_main(0);
    g.test_empty_hand(0);
    g.test_empty_hand(1);
    g
}

fn key(g: &Game) -> Vec<u16> {
    let mut k = Vec::new();
    g.search_key(&mut k);
    k
}

fn sig(g: &Game, me: u8) -> Vec<u16> {
    let mut s = Vec::new();
    g.search_signature(me, &mut s);
    s
}

/// Let `pilot` play seat `me`'s turn to its end; returns the moves played.
fn play_turn<S: Scorer>(g: &mut Game, pilot: &mut Pilot<S>, me: u8) -> Vec<Move> {
    let mut played = Vec::new();
    while g.outcome() == Outcome::Ongoing && g.active() == me {
        assert_eq!(g.to_move(), me, "no opponent choice expected in this position");
        let legal = g.legal();
        let i = pilot.choose(g, me, legal.as_slice());
        let mv = legal.as_slice()[i];
        played.push(mv);
        g.apply(mv);
        assert!(played.len() < 100, "turn did not end");
    }
    played
}

fn terminal(g: &Game, me: u8) -> Option<f64> {
    match g.outcome() {
        Outcome::Win(w) => Some(if w == me { WIN_VALUE } else { -WIN_VALUE }),
        Outcome::Draw => Some(0.0),
        Outcome::Ongoing => None,
    }
}

/// A misleading score: it only likes removing opposing permanents, so a narrow beam spends my
/// questers on challenges.
struct Brawler;

impl Scorer for Brawler {
    fn value(&self, g: &Game, me: u8) -> f64 {
        terminal(g, me).unwrap_or_else(|| -(g.board_slots(1 - me).len() as f64))
    }
}

/// Three ready questers (1 lore each) at 17 lore, and three exerted opposing characters any of
/// them can banish in a challenge.
fn lethal_table() -> Game {
    let mut g = table(vec![
        spec_char("Filler", 1, 1, 1, 1),
        spec_char("Quester", 1, 1, 1, 1),
        spec_char("Target", 1, 0, 1, 1),
    ]);
    for _ in 0..3 {
        g.test_spawn(0, 1, false, false).unwrap();
    }
    for _ in 0..3 {
        g.test_spawn(1, 2, true, false).unwrap();
    }
    g.test_lore(0, 17);
    g
}

#[test]
fn defaults_are_v4s_settings() {
    let c = PlannerConfig::default();
    assert_eq!((c.width, c.depth, c.lethal_width, c.lethal_depth, c.quiet_budget), (8, 12, 32, 20, 8));
    assert!(c.lethal && c.dedupe && c.quiesce);
    // Options v4 does not have are off.
    assert_eq!((c.samples, c.aggregate, c.keep_looked_at, c.hide_all), (1, Aggregate::Mean, false, false));
}

#[test]
fn win_check_finds_the_lethal_line_a_narrow_beam_misses() {
    // The beam alone, one line wide, challenges with every quester and ends the turn at 17.
    let mut g = lethal_table();
    let mut beam_only = Pilot::new(PlannerConfig { lethal: false, width: 1, ..PlannerConfig::default() }, Brawler);
    let played = play_turn(&mut g, &mut beam_only, 0);
    assert_eq!(g.outcome(), Outcome::Ongoing, "{played:?}");
    assert_eq!(g.lore(0), 17);
    assert!(played.iter().any(|m| matches!(m, Move::Challenge { .. })));

    // The lore-first win check finds the three quests and the pilot plays them.
    let mut g = lethal_table();
    let mut pilot = Pilot::new(PlannerConfig { width: 1, ..PlannerConfig::default() }, Brawler);
    let played = play_turn(&mut g, &mut pilot, 0);
    assert_eq!(g.outcome(), Outcome::Win(0), "{played:?}");
    assert!(played.iter().all(|m| matches!(m, Move::Quest(_))), "{played:?}");
    let s = pilot.stats();
    assert_eq!((s.searches, s.lethal_searches, s.lethal_found, s.replans, s.greedy), (1, 1, 1, 0, 0));
}

#[test]
fn win_check_is_skipped_when_the_board_cannot_reach_20() {
    let mut g = lethal_table();
    g.test_lore(0, 10); // 10 short, 3 lore on the board: 10 > 3 + 6
    let mut pilot = Pilot::new(PlannerConfig::default(), LoreBoardScorer);
    pilot.search(&g, 0);
    assert_eq!(pilot.stats().lethal_searches, 0);
    g.test_lore(0, 11); // 9 short: 9 <= 3 + 6, tried (and fails)
    pilot.search(&g, 0);
    assert_eq!((pilot.stats().lethal_searches, pilot.stats().lethal_found), (1, 0));
}

#[test]
fn position_key_merges_transpositions_and_ignores_slot_numbers() {
    let mut g = table(vec![spec_char("Filler", 1, 1, 1, 1), spec_char("Quester", 1, 1, 1, 1)]);
    let a = g.test_spawn(0, 1, false, false).unwrap();
    let b = g.test_spawn(0, 1, false, false).unwrap();
    let mut ab = g.clone();
    ab.apply(Move::Quest(a));
    ab.apply(Move::Quest(b));
    let mut ba = g.clone();
    ba.apply(Move::Quest(b));
    ba.apply(Move::Quest(a));
    assert_eq!(key(&ab), key(&ba), "the same position reached in two orders");
    let mut only_a = g.clone();
    only_a.apply(Move::Quest(a));
    assert_ne!(key(&only_a), key(&ab));
    let mut hurt = ab.clone();
    hurt.test_damage(a, 1);
    assert_ne!(key(&hurt), key(&ab), "damage is part of the key");

    // A newcomer put into a slot a banished character left, or into a new slot: one position
    // (Python names permanents by uid, not by place), but two plan signatures (moves name slots).
    let mut g = table(vec![
        spec_char("Filler", 1, 1, 1, 1),
        spec_char("Fighter", 1, 2, 2, 1),
        spec_char("Foe", 1, 2, 2, 1),
        spec_char("Newcomer", 1, 1, 1, 1),
    ]);
    let fighter = g.test_spawn(0, 1, false, false).unwrap();
    let foe = g.test_spawn(1, 2, true, false).unwrap();
    g.test_hand(0, 3);
    g.test_ink(0, 1);
    let play = Move::Play { hand: 0, how: How::Cast { exerted: false } };
    let fight = Move::Challenge { attacker: fighter, defender: foe };
    assert!(g.legal().as_slice().contains(&play) && g.legal().as_slice().contains(&fight));
    let mut first = g.clone();
    first.apply(fight);
    first.apply(play);
    let mut second = g.clone();
    second.apply(play);
    second.apply(fight);
    assert_ne!(first.board_slots(0), second.board_slots(0), "the newcomer is in different slots");
    assert_eq!(key(&first), key(&second));
    assert_ne!(sig(&first, 0), sig(&second, 0));
}

/// Records the key of every position of my turn it scores.
struct Recorder {
    keys: RefCell<Vec<Vec<u16>>>,
}

impl Scorer for Recorder {
    fn value(&self, g: &Game, me: u8) -> f64 {
        if g.outcome() == Outcome::Ongoing && g.active() == me {
            self.keys.borrow_mut().push(key(g));
        }
        LoreBoardScorer.value(g, me)
    }
}

#[test]
fn duplicate_removal_scores_each_position_once() {
    let mut g = table(vec![spec_char("Filler", 1, 1, 1, 1), spec_char("Quester", 1, 1, 1, 1)]);
    for _ in 0..4 {
        g.test_spawn(0, 1, false, false).unwrap();
    }
    let duplicates = |dedupe: bool| -> (usize, usize, u64) {
        let mut pilot = Pilot::new(PlannerConfig { dedupe, ..PlannerConfig::default() }, Recorder { keys: RefCell::new(Vec::new()) });
        let plan = pilot.search(&g, 0);
        assert_eq!(plan.iter().filter(|s| matches!(s.mv, Move::Quest(_))).count(), 4, "every quester quests");
        assert_eq!(plan.last().map(|s| s.mv), Some(Move::EndTurn));
        let mut keys = pilot.scorer().keys.borrow().clone();
        let scored = keys.len();
        keys.sort();
        keys.dedup();
        (scored, keys.len(), pilot.stats().nodes)
    };
    let (scored, distinct, nodes) = duplicates(true);
    assert_eq!(scored, distinct, "with duplicate removal no position of the turn is scored twice");
    let (scored_off, distinct_off, nodes_off) = duplicates(false);
    assert!(scored_off > distinct_off, "without it the same positions come back ({scored_off} vs {distinct_off})");
    assert!(nodes < nodes_off, "{nodes} vs {nodes_off}");
}

/// Two questers, a card to play and the ink for it.
fn plan_table() -> (Game, [u8; 2]) {
    let mut g = table(vec![
        spec_char("Filler", 1, 1, 1, 1),
        spec_char("Quester", 1, 1, 1, 1),
        spec_char("Newcomer", 1, 1, 1, 1),
    ]);
    let q = [g.test_spawn(0, 1, false, false).unwrap(), g.test_spawn(0, 1, false, false).unwrap()];
    g.test_hand(0, 2);
    g.test_ink(0, 1);
    (g, q)
}

#[test]
fn the_plan_is_followed_without_searching_again() {
    let (mut g, _) = plan_table();
    let mut pilot = Pilot::new(PlannerConfig::default(), LoreBoardScorer);
    let legal = g.legal();
    let i = pilot.choose(&g, 0, legal.as_slice());
    let mut expected = vec![legal.as_slice()[i]];
    expected.extend(pilot.plan());
    assert!(expected.len() >= 3, "{expected:?}");
    g.apply(expected[0]);
    let mut played = vec![expected[0]];
    played.extend(play_turn(&mut g, &mut pilot, 0));
    assert_eq!(played, expected);
    assert!(pilot.plan().is_empty());
    let s = pilot.stats();
    assert_eq!((s.searches, s.replans, s.greedy), (1, 0, 0));
}

#[test]
fn a_changed_position_or_a_move_not_offered_replans() {
    let (mut g, q) = plan_table();
    let mut pilot = Pilot::new(PlannerConfig::default(), LoreBoardScorer);
    let legal = g.legal();
    let i = pilot.choose(&g, 0, legal.as_slice());
    g.apply(legal.as_slice()[i]);
    assert!(!pilot.plan().is_empty());

    // Something the signature sees changed (damage on a character): search again.
    g.test_damage(q[1], 1);
    let legal = g.legal();
    pilot.choose(&g, 0, legal.as_slice());
    assert_eq!((pilot.stats().searches, pilot.stats().replans), (2, 1));

    // The planned move is not among the offered ones: search again.
    let next = pilot.plan()[0];
    let legal = g.legal();
    let offered: Vec<Move> = legal.as_slice().iter().copied().filter(|m| *m != next).collect();
    assert!(offered.len() >= 2);
    let i = pilot.choose(&g, 0, &offered);
    assert!(i < offered.len());
    assert_eq!((pilot.stats().searches, pilot.stats().replans), (3, 2));
}

#[test]
fn a_forced_move_keeps_the_plan_in_step() {
    let (g, _) = plan_table();
    let mut pilot = Pilot::new(PlannerConfig::default(), LoreBoardScorer);
    let legal = g.legal();
    pilot.choose(&g, 0, legal.as_slice());
    let plan = pilot.plan();
    // Offered alone, the plan's next move is taken and dropped from the plan, with no search.
    assert_eq!(pilot.choose(&g, 0, &plan[..1]), 0);
    assert_eq!(pilot.plan(), plan[1..].to_vec());
    // A forced move that is not the plan's leaves the plan alone.
    assert_eq!(pilot.choose(&g, 0, &[Move::Decline]), 0);
    assert_eq!(pilot.plan(), plan[1..].to_vec());
    assert_eq!(pilot.stats().searches, 1);
}

#[test]
fn a_move_and_its_payment_are_one_step() {
    let mut g = table(vec![spec_char("Filler", 1, 1, 1, 1), spec_char("Dropper", 2, 1, 1, 1)]);
    g.test_hand(0, 1);
    g.test_ink(0, 2);
    g.test_drops(0, 2);
    let play = Move::Play { hand: 0, how: How::Cast { exerted: false } };
    // This engine asks how to pay separately: 0, 1 or 2 drops.
    let mut paying = g.clone();
    paying.apply(play);
    assert!(paying.search_paying());
    assert_eq!(paying.legal().as_slice(), &[Move::Choose(0), Move::Choose(1), Move::Choose(2)]);

    // Two steps of depth hold "play and pay" and "end the turn" (unfolded it would take three).
    let mut pilot = Pilot::new(PlannerConfig { depth: 2, ..PlannerConfig::default() }, LoreBoardScorer);
    let plan: Vec<Move> = pilot.search(&g, 0).iter().map(|s| s.mv).collect();
    assert_eq!(plan, vec![play, Move::Choose(0), Move::EndTurn]);

    // The real game asks the payment as its own decision, and the plan answers it.
    let mut pilot = Pilot::new(PlannerConfig { depth: 2, ..PlannerConfig::default() }, LoreBoardScorer);
    let played = play_turn(&mut g, &mut pilot, 0);
    assert_eq!(played, vec![play, Move::Choose(0), Move::EndTurn]);
    assert_eq!(pilot.stats().searches, 1);
}

#[test]
fn search_is_deterministic_for_a_seed() {
    let (g, _) = plan_table();
    let run = |seed: u64| {
        let mut pilot = Pilot::new(PlannerConfig { seed, ..PlannerConfig::default() }, LoreBoardScorer);
        let plan = pilot.search(&g, 0);
        (plan, pilot.stats())
    };
    assert_eq!(run(3), run(3));
}

// ---- opponent's choices (real catalog cards) ----------------------------------------------

fn real_table(me_active: u8) -> (Game, u16, u16, u16) {
    let db = db();
    let filler = db.require("Mickey Mouse - True Friend");
    let chill = db.require("Sudden Chill");
    let x = db.require("Mickey Mouse - True Friend");
    let y = db.require("Olaf - Friendly Snowman");
    let deck = vec![filler; 60];
    let mut g = Game::begin(db, &deck, &deck, 11, Opening::Keep);
    g.test_main(me_active);
    g.test_empty_hand(0);
    g.test_empty_hand(1);
    (g, chill, x, y)
}

fn hand(g: &Game, seat: u8) -> Vec<u16> {
    (0..g.hand_len(seat)).map(|i| g.hand_card(seat, i)).collect()
}

/// Lore difference, minus the opponent's hand size, minus 5 while the opponent holds `x`.
struct HandWatch {
    x: u16,
}

impl Scorer for HandWatch {
    fn value(&self, g: &Game, me: u8) -> f64 {
        terminal(g, me).unwrap_or_else(|| {
            let theirs = hand(g, 1 - me);
            (g.lore(me) - g.lore(1 - me)) as f64 - theirs.len() as f64 - if theirs.contains(&self.x) { 5.0 } else { 0.0 }
        })
    }
}

#[test]
fn the_opponents_choice_in_my_turn_is_the_worst_for_me() {
    let (mut g, chill, x, y) = real_table(0);
    g.test_hand(0, chill);
    g.test_ink(0, 2);
    // The opponent holds X and Y and nothing else, so the re-dealt copy holds them too.
    g.set_zone_cards(1, &[], &[x, y], None);
    let mut pilot = Pilot::new(PlannerConfig::default(), HandWatch { x });
    pilot.set_record(true);
    let plan: Vec<Move> = pilot.search(&g, 0).iter().map(|s| s.mv).collect();
    assert_eq!(plan, vec![Move::Play { hand: 0, how: How::Cast { exerted: false } }, Move::EndTurn]);
    // Sudden Chill makes the opponent discard: assumed to keep X, the card I least want them to have.
    let records = pilot.take_records();
    let end = records.iter().find(|r| r.kind == RecordKind::TurnEnd).expect("turn-end record");
    assert_eq!(hand(&end.game, 1), vec![x]);
    assert!(records.iter().any(|r| r.kind == RecordKind::TurnStart));
}

/// Lore difference, plus 5 while I hold `x`.
struct Keeper {
    x: u16,
}

impl Scorer for Keeper {
    fn value(&self, g: &Game, me: u8) -> f64 {
        terminal(g, me).unwrap_or_else(|| {
            (g.lore(me) - g.lore(1 - me)) as f64 + if hand(g, me).contains(&self.x) { 5.0 } else { 0.0 }
        })
    }
}

#[test]
fn a_choice_in_the_opponents_turn_is_greedy() {
    let (mut g, chill, x, y) = real_table(1);
    g.test_hand(1, chill);
    g.test_ink(1, 2);
    let deck0 = g.search_deck(0);
    g.set_zone_cards(0, &deck0, &[y, x], None);
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    assert_eq!((g.active(), g.to_move()), (1, 0), "I choose a card to discard in their turn");
    let legal = g.legal();
    assert!(legal.len >= 2);
    let mut pilot = Pilot::new(PlannerConfig::default(), Keeper { x });
    let i = pilot.choose(&g, 0, legal.as_slice());
    g.apply(legal.as_slice()[i]);
    assert_eq!(hand(&g, 0), vec![x], "kept the card the score likes");
    let s = pilot.stats();
    assert_eq!((s.greedy, s.searches, s.nodes), (1, 0, 0));
}

// ---- several re-deals per search ------------------------------------------------------------

#[test]
fn several_redeals_play_a_whole_turn() {
    for aggregate in [Aggregate::Mean, Aggregate::Vote] {
        let (mut g, _) = plan_table();
        let mut pilot = Pilot::new(PlannerConfig { samples: 4, aggregate, ..PlannerConfig::default() }, LoreBoardScorer);
        let played = play_turn(&mut g, &mut pilot, 0);
        assert_eq!(played.last(), Some(&Move::EndTurn), "{played:?}");
        assert_eq!(played.iter().filter(|m| matches!(m, Move::Quest(_))).count(), 2, "{played:?}");
        let s = pilot.stats();
        assert_eq!((s.searches, s.samples, s.replans, s.greedy), (1, 4, 0, 0), "{aggregate:?}");
    }
}

#[test]
fn several_redeals_still_take_the_lethal_line() {
    for aggregate in [Aggregate::Mean, Aggregate::Vote] {
        let mut g = lethal_table();
        let cfg = PlannerConfig { width: 1, samples: 4, aggregate, ..PlannerConfig::default() };
        let mut pilot = Pilot::new(cfg, Brawler);
        let played = play_turn(&mut g, &mut pilot, 0);
        assert_eq!(g.outcome(), Outcome::Win(0), "{aggregate:?}: {played:?}");
        assert_eq!((pilot.stats().lethal_searches, pilot.stats().lethal_found), (4, 4));
    }
}

#[test]
fn one_redeal_is_v4s_search() {
    // samples 1 runs the very search v4 runs: same plan and counters as the default.
    let (g, _) = plan_table();
    let mut a = Pilot::new(PlannerConfig::default(), LoreBoardScorer);
    let mut b = Pilot::new(PlannerConfig { samples: 1, aggregate: Aggregate::Vote, ..PlannerConfig::default() }, LoreBoardScorer);
    assert_eq!(a.search(&g, 0), b.search(&g, 0));
    assert_eq!(a.stats(), b.stats());
}

// ---- looked-at cards ------------------------------------------------------------------------

/// Lore difference, plus 5 while I hold `prize`.
struct Prize {
    prize: u16,
}

impl Scorer for Prize {
    fn value(&self, g: &Game, me: u8) -> f64 {
        terminal(g, me).unwrap_or_else(|| {
            (g.lore(me) - g.lore(1 - me)) as f64 + if hand(g, me).contains(&self.prize) { 5.0 } else { 0.0 }
        })
    }
}

/// Develop Your Brain ("Look at the top 2 cards of your deck. Put one into your hand and the
/// other on the bottom of the deck.") played onto a deck whose second card is the only Mufasa.
fn looking_table() -> (Game, u16) {
    let db = db();
    let filler = db.require("Olaf - Friendly Snowman");
    let prize = db.require("Mufasa - King of the Pride Lands");
    let brain = db.require("Develop Your Brain");
    let deck = vec![filler; 60];
    let mut g = Game::begin(db, &deck, &deck, 13, Opening::Keep);
    g.test_main(0);
    g.test_empty_hand(0);
    g.test_empty_hand(1);
    let mut mine = g.search_deck(0);
    mine[1] = prize;
    mine.pop();
    g.set_zone_cards(0, &mine, &[brain], None);
    g.test_ink(0, 1);
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    (g, prize)
}

#[test]
fn keep_looked_at_judges_the_cards_actually_shown() {
    let (g, prize) = looking_table();
    assert_eq!(g.to_move(), 0);
    assert_eq!(g.search_shown_to(0).0, [2, 0], "the top two cards of my deck are shown to me");
    assert_eq!(g.search_shown_to(1).0, [0, 0], "and to nobody else");
    let legal = g.legal();
    assert_eq!(legal.as_slice(), &[Move::Choose(0), Move::Choose(1)]);
    let took_prize = |cfg: PlannerConfig| {
        let mut pilot = Pilot::new(cfg, Prize { prize });
        let i = pilot.choose(&g, 0, legal.as_slice());
        let mut after = g.clone();
        after.apply(legal.as_slice()[i]);
        hand(&after, 0).contains(&prize)
    };
    let mut v4_missed = 0;
    for seed in 0..8u64 {
        let keep = PlannerConfig { keep_looked_at: true, seed, ..PlannerConfig::default() };
        // The copy keeps the two shown cards on top and re-deals the rest.
        let copy = Pilot::new(keep, LoreBoardScorer).determinize(&g, 0);
        assert_eq!(copy.search_deck(0)[..2], g.search_deck(0)[..2]);
        let sorted = |mut v: Vec<u16>| {
            v.sort_unstable();
            v
        };
        assert_eq!(sorted(copy.search_deck(0)), sorted(g.search_deck(0)));
        assert!(took_prize(keep), "seed {seed}: the pilot that sees the shown cards takes Mufasa");
        v4_missed += !took_prize(PlannerConfig { seed, ..PlannerConfig::default() }) as usize;
    }
    // v4 re-deals the shown cards too and answers "take position i" for cards it never saw.
    assert!(v4_missed > 0);
}

// ---- cards nobody may look at ---------------------------------------------------------------

/// Distinct implemented cards, `n` of them from `offset`.
fn varied(db: &CardDb, offset: usize, n: usize) -> Vec<u16> {
    let ids: Vec<u16> = (0..db.cards.len() as u16).filter(|&c| db.cards[c as usize].implemented).collect();
    (0..n).map(|i| ids[(offset + i * 7) % ids.len()]).collect()
}

/// A position with facedown cards on both sides: inkwells (One Jump Ahead puts the top card of a
/// deck into its inkwell unseen) and facedown cards under a character (as Boost does), plus
/// hidden hands and decks.
fn facedown_table(variant: Option<&mut Rng>) -> (Game, [u8; 2]) {
    let db = db();
    let jump = db.require("One Jump Ahead");
    let body = db.require("Mickey Mouse - True Friend");
    let (a, b) = (varied(&db, 0, 60), varied(&db, 3, 60));
    let mut g = Game::begin(db, &a, &b, 17, Opening::Keep);
    g.test_main(0);
    let mine = g.test_spawn(0, body, false, false).unwrap();
    let theirs = g.test_spawn(1, body, false, false).unwrap();
    if let Some(rng) = variant {
        // Same public position, different hidden truth (my deck order, the opponent's hand and deck).
        let mut deck0 = g.search_deck(0);
        rng.shuffle(&mut deck0);
        let hand0 = hand(&g, 0);
        g.set_zone_cards(0, &deck0, &hand0, None);
        let mut pool = hand(&g, 1);
        let h = pool.len();
        pool.extend(g.search_deck(1));
        rng.shuffle(&mut pool);
        g.set_zone_cards(1, &pool[h..], &pool[..h], None);
    }
    g.test_put_under(mine, 2);
    g.test_put_under(theirs, 1);
    for seat in [0u8, 1] {
        g.test_main(seat);
        g.test_hand(seat, jump);
        g.test_ink(seat, 2);
        g.apply(Move::Play { hand: g.hand_len(seat) - 1, how: How::Cast { exerted: false } });
        assert_eq!(g.ink_total(seat), 3);
    }
    g.test_main(0);
    (g, [mine, theirs])
}

fn sorted(mut v: Vec<u16>) -> Vec<u16> {
    v.sort_unstable();
    v
}

/// A player's cards that player cannot see, by the rules: deck, inkwell, facedown under cards,
/// and (`with_hand`) the hand.
fn unseen(g: &Game, seat: u8, slot: u8, with_hand: bool) -> Vec<u16> {
    let mut v = g.search_deck(seat);
    v.extend(g.search_inkwell(seat));
    v.extend(g.search_under(slot).iter().filter(|e| e.1).map(|e| e.0));
    if with_hand {
        v.extend(hand(g, seat));
    }
    sorted(v)
}

#[test]
fn hide_all_redeals_inkwells_and_facedown_cards_and_keeps_the_rest() {
    let (g, [mine, theirs]) = facedown_table(None);
    assert_eq!(g.search_under(mine).iter().filter(|e| e.1).count(), 2);
    assert_eq!(g.search_under(theirs).iter().filter(|e| e.1).count(), 1);
    let cfg = PlannerConfig { hide_all: true, ..PlannerConfig::default() };
    let copy = Pilot::new(cfg, LoreBoardScorer).determinize(&g, 0);
    // What I may see stays: my hand, both boards and discards, every count.
    assert_eq!(hand(&copy, 0), hand(&g, 0));
    let public = |x: &Game| {
        let v = x.summary();
        (v["players"][0]["board"].clone(), v["players"][1]["board"].clone(), v["players"][0]["discard"].clone(), v["players"][1]["discard"].clone())
    };
    assert_eq!(public(&copy), public(&g));
    for seat in [0u8, 1] {
        assert_eq!((copy.hand_len(seat), copy.deck_len(seat), copy.ink_total(seat), copy.ink_ready(seat)), (g.hand_len(seat), g.deck_len(seat), g.ink_total(seat), g.ink_ready(seat)));
    }
    for slot in [mine, theirs] {
        let flags = |x: &Game| x.search_under(slot).iter().map(|e| e.1).collect::<Vec<_>>();
        assert_eq!(flags(&copy), flags(&g), "the same piles, facedown where they were");
    }
    // Each player's unseen cards are the same cards, dealt again.
    assert_eq!(unseen(&copy, 0, mine, false), unseen(&g, 0, mine, false));
    assert_eq!(unseen(&copy, 1, theirs, true), unseen(&g, 1, theirs, true));
    assert_ne!(
        (copy.search_inkwell(0), copy.search_inkwell(1), copy.search_under(mine), copy.search_under(theirs)),
        (g.search_inkwell(0), g.search_inkwell(1), g.search_under(mine), g.search_under(theirs)),
        "inkwells and facedown cards were re-dealt"
    );
    // v4 copies them as they are.
    let v4 = Pilot::new(PlannerConfig::default(), LoreBoardScorer).determinize(&g, 0);
    assert_eq!((v4.search_inkwell(0), v4.search_inkwell(1)), (g.search_inkwell(0), g.search_inkwell(1)));
    assert_eq!((v4.search_under(mine), v4.search_under(theirs)), (g.search_under(mine), g.search_under(theirs)));
}

#[test]
fn hide_all_copies_ignore_where_facedown_cards_really_are() {
    let (g, [mine, theirs]) = facedown_table(None);
    let mut rng = Rng::new(3);
    let hidden = |x: &Game| {
        (x.search_deck(0), x.search_inkwell(0), x.search_under(mine), hand(x, 1), x.search_deck(1), x.search_inkwell(1), x.search_under(theirs), format!("{:?}", x.seed_rng()))
    };
    let mut v4_leaked = 0;
    for trial in 0..4u64 {
        let (variant, _) = facedown_table(Some(&mut rng));
        assert_ne!((variant.search_inkwell(0), variant.search_under(mine)), (g.search_inkwell(0), g.search_under(mine)), "the variant moves facedown cards");
        let cfg = PlannerConfig { hide_all: true, seed: 40 + trial, ..PlannerConfig::default() };
        let copies: Vec<Game> = [&g, &variant].iter().map(|s| Pilot::new(cfg, LoreBoardScorer).determinize(s, 0)).collect();
        assert_eq!(hidden(&copies[0]), hidden(&copies[1]), "a copy depended on where unseen cards really are");
        let v4 = PlannerConfig { seed: 40 + trial, ..PlannerConfig::default() };
        let v4_copies: Vec<Game> = [&g, &variant].iter().map(|s| Pilot::new(v4, LoreBoardScorer).determinize(s, 0)).collect();
        v4_leaked += (hidden(&v4_copies[0]) != hidden(&v4_copies[1])) as usize;
    }
    assert_eq!(v4_leaked, 4, "v4's copy keeps the true inkwells and facedown cards");
}

/// A score that peeks at what nobody may look at: the stand-in plus a small term mixing both
/// inkwells and every facedown card under a permanent with what my moves change (lore, ink,
/// board, my hand), so different facedown cards rank the moves differently.
struct FacedownPeeker;

impl Scorer for FacedownPeeker {
    fn value(&self, g: &Game, me: u8) -> f64 {
        let base = LoreBoardScorer.value(g, me);
        if g.outcome() != Outcome::Ongoing {
            return base;
        }
        let ink: u64 = [0u8, 1].iter().flat_map(|&s| g.search_inkwell(s)).map(|c| c as u64 * 13).sum();
        let under: u64 = (0..MAX_SLOTS as u8).flat_map(|s| g.search_under(s)).filter(|e| e.1).map(|e| e.0 as u64 * 7).sum();
        let held: u64 = hand(g, me).iter().map(|&c| c as u64).sum();
        let mine = 7 * g.lore(me).max(0) as u64 + 3 * g.ink_total(me) as u64 + g.board_slots(me).len() as u64 + 5 * held;
        base + 0.02 * ((ink + under + mine) % 13) as f64
    }
}

#[test]
fn with_hide_all_facedown_cards_never_change_a_decision() {
    let (g, _) = facedown_table(None);
    let mut rng = Rng::new(9);
    let mut v4_differed = 0;
    for trial in 0..6u64 {
        let (variant, _) = facedown_table(Some(&mut rng));
        let decide = |cfg: PlannerConfig, s: &Game| {
            let legal = s.legal();
            let mut pilot = Pilot::new(cfg, FacedownPeeker);
            (pilot.choose(s, 0, legal.as_slice()), pilot.plan())
        };
        for samples in [1usize, 4] {
            let cfg = PlannerConfig { hide_all: true, seed: 60 + trial, samples, width: 6, depth: 8, ..PlannerConfig::default() };
            assert_eq!(decide(cfg, &g), decide(cfg, &variant), "samples {samples}: a decision depended on facedown cards");
        }
        let v4 = PlannerConfig { seed: 60 + trial, width: 6, depth: 8, ..PlannerConfig::default() };
        v4_differed += (decide(v4, &g) != decide(v4, &variant)) as usize;
    }
    assert!(v4_differed > 0, "v4's decisions can follow the true facedown cards");
}

// ---- cards a player may see: faceup, revealed, looked at -----------------------------------

/// A re-deal of `g` for `me` with `cfg` and seed `seed`.
fn copy_for(g: &Game, me: u8, cfg: PlannerConfig, seed: u64) -> Game {
    Pilot::new(PlannerConfig { seed, ..cfg }, LoreBoardScorer).determinize(g, me)
}

/// Every zone a re-deal deals: both decks (top first), both hands, both inkwells, and the engine's
/// RNG.
type Dealt = (Vec<u16>, Vec<u16>, Vec<u16>, Vec<u16>, Vec<u16>, Vec<u16>, String);

fn dealt(x: &Game) -> Dealt {
    (x.search_deck(0), hand(x, 0), x.search_deck(1), hand(x, 1), x.search_inkwell(0), x.search_inkwell(1), format!("{:?}", x.seed_rng()))
}

fn keeping() -> PlannerConfig {
    PlannerConfig { keep_looked_at: true, ..PlannerConfig::default() }
}

/// The four ways to set the two re-deal options.
fn every_option() -> [PlannerConfig; 4] {
    let d = PlannerConfig::default();
    [d, PlannerConfig { keep_looked_at: true, ..d }, PlannerConfig { hide_all: true, ..d }, PlannerConfig { keep_looked_at: true, hide_all: true, ..d }]
}

/// `g` with the cards at positions `a` and `b` (from the top) of `seat`'s deck swapped: another
/// arrangement of cards nobody may see, everything else the same.
fn swap_in_deck(g: &Game, seat: u8, a: usize, b: usize) -> Game {
    let mut t = g.clone();
    let mut d = t.search_deck(seat);
    d.swap(a, b);
    let h = hand(&t, seat);
    t.set_zone_cards(seat, &d, &h, None);
    t
}

/// A deck, top card first: `top`, then `rest`.
fn on_top(top: &[u16], rest: &[u16]) -> Vec<u16> {
    [top, rest].concat()
}

/// Plays `card` from the hand of the player to move.
fn cast(g: &mut Game, card: u16) {
    let me = g.to_move();
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Cast { exerted: false } } if g.hand_card(me, *hand) == card))
        .expect("the card can be played");
    g.apply(m);
}

/// Uses the activated ability of the permanent in `slot`.
fn activate(g: &mut Game, slot: u8) {
    let m = g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot)).expect("the ability can be used");
    g.apply(m);
}

/// Roz - Always Watching, ALWAYS: "Each opponent plays with the top card of their deck faceup." The
/// card's text supersedes the facedown deck (1.2.1, 7.2.2) and a faceup card is publicly known to
/// all players, its owner included (5.1.1.9); only that card of the deck stops being private (7.1.3).
/// So every re-deal keeps it on top, for both players and whatever the options, and re-deals the
/// cards under it; once no Roz watches a deck, its top card is re-dealt again. v4 (pilot.py
/// `determinize`) re-deals it like any other card.
#[test]
fn a_faceup_top_card_stays_on_top_in_both_players_copies() {
    let db = db();
    let roz = db.require("Roz - Always Watching");
    let (a, b) = (varied(&db, 0, 30), varied(&db, 3, 30));
    let mut g = Game::from_setup(db.clone(), [&a[..27], &b[..27]], [&a[27..], &b[27..]], 0);
    let tops = |x: &Game| [x.search_deck(0)[0], x.search_deck(1)[0]];
    let truth = tops(&g);
    assert_eq!([g.public_deck_top(0), g.public_deck_top(1)], [None, None]);
    for me in [0u8, 1] {
        for p in 0..2 {
            assert!((0..12).any(|seed| tops(&copy_for(&g, me, PlannerConfig::default(), seed))[p] != truth[p]), "me {me}: deck {p}'s facedown top card is re-dealt");
        }
    }
    // Roz on both sides: both decks play with their top card faceup.
    g.test_spawn(0, roz, false, false).unwrap();
    let watcher = g.test_spawn(1, roz, false, false).unwrap();
    assert_eq!([g.public_deck_top(0), g.public_deck_top(1)], [Some(truth[0]), Some(truth[1])]);
    for me in [0u8, 1] {
        let them = 1 - me;
        for cfg in every_option() {
            let mut under_moved = [false; 2];
            for seed in 0..12 {
                let c = copy_for(&g, me, cfg, seed);
                assert_eq!(tops(&c), truth, "me {me}, seed {seed}, {cfg:?}: the faceup top cards stay on top");
                // The rest is the same cards, dealt again: my deck; the opponent's deck with their hand.
                assert_eq!(hand(&c, me), hand(&g, me));
                assert_eq!(sorted(c.search_deck(me)), sorted(g.search_deck(me)));
                assert_eq!(sorted([c.search_deck(them), hand(&c, them)].concat()), sorted([g.search_deck(them), hand(&g, them)].concat()));
                for (p, moved) in under_moved.iter_mut().enumerate() {
                    *moved |= c.search_deck(p as u8)[1] != g.search_deck(p as u8)[1];
                }
            }
            assert_eq!(under_moved, [true, true], "me {me}, {cfg:?}: the cards under a faceup top card are re-dealt");
        }
    }
    // Player 1's Roz leaves play: player 0's top card is facedown again, player 1's is still faceup.
    g.test_banish(watcher);
    assert_eq!([g.public_deck_top(0), g.public_deck_top(1)], [None, Some(truth[1])]);
    for me in [0u8, 1] {
        assert!((0..12).all(|seed| tops(&copy_for(&g, me, PlannerConfig::default(), seed))[1] == truth[1]), "me {me}");
        assert!((0..12).any(|seed| tops(&copy_for(&g, me, PlannerConfig::default(), seed))[0] != truth[0]), "me {me}: hidden again, re-dealt again");
    }
}

/// Revealed cards are shown to every player (6.1.14.1) and stay revealed while the effect applies
/// (6.1.14.2), so with `keep_looked_at` they stay where they are in both players' copies, while v4
/// re-deals them: Monterey Jack - Watchful Ranger's revealed top card (reveal_top), both top cards
/// Mike Wazowski - Heroic Climber has each player reveal (reveal_both: the other player's card
/// waits on its deck while the first player chooses), the top card Kristoff's Lute reveals
/// (playrule_top), Russell - Finding Adventure's revealed cards on their way to the bottom
/// (reveal_many), and the hand Mowgli - Man Cub has the opponent reveal while they choose a card
/// to discard (reveal_hand: Mowgli's player keeps that hand too).
#[test]
fn revealed_cards_stay_in_both_players_copies() {
    let db = db();
    let alan = db.require("Alan-a-Dale - Loyal Bard"); // a character
    let abuelita = db.require("Abuelita - Loving Grandmother"); // a character
    let lantern = db.require("Lantern"); // an item
    let honey = db.require("Pot of Honey"); // an item
    let (a, b) = (varied(&db, 0, 30), varied(&db, 3, 30));
    // Shown to both players: `top` cards of each deck, kept in both copies; v4 re-deals them.
    let both_keep = |g: &Game, what: &str, top: [usize; 2]| {
        for me in [0u8, 1] {
            assert_eq!(g.search_shown_to(me).0, top, "{what}: shown to player {me}");
            let mut v4_moved = false;
            for seed in 0..8 {
                let c = copy_for(g, me, keeping(), seed);
                let v4 = copy_for(g, me, PlannerConfig::default(), seed);
                for p in 0..2u8 {
                    let k = top[p as usize];
                    assert_eq!(c.search_deck(p)[..k], g.search_deck(p)[..k], "{what}: player {me}'s copy, deck {p}, seed {seed}");
                    v4_moved |= v4.search_deck(p)[..k] != g.search_deck(p)[..k];
                }
            }
            assert!(v4_moved, "{what}: v4's copy for player {me} re-deals the revealed cards");
        }
    };

    let jack = db.require("Monterey Jack - Watchful Ranger");
    let mut g = Game::from_setup(db.clone(), [&on_top(&[alan], &a), &b], [&[jack], &[]], 0);
    g.test_ink(0, 3);
    cast(&mut g, jack);
    assert!(g.legal().as_slice().contains(&Move::Choose(1)), "you may reveal the top card");
    g.apply(Move::Choose(1));
    both_keep(&g, "Monterey Jack's revealed top card", [1, 0]);

    let mike = db.require("Mike Wazowski - Heroic Climber");
    let mut g = Game::from_setup(db.clone(), [&on_top(&[alan], &a), &on_top(&[abuelita], &b)], [&[], &[]], 0);
    let m = g.test_spawn(0, mike, false, false).unwrap();
    g.apply(Move::Quest(m));
    assert_eq!(g.to_move(), 0, "the first player chooses first");
    both_keep(&g, "Mike Wazowski: each player's revealed top card", [1, 1]);

    let lute = db.require("Kristoff's Lute");
    let mut g = Game::from_setup(db.clone(), [&on_top(&[alan], &a), &b], [&[], &[]], 0);
    g.test_ink(0, 4);
    let l = g.test_spawn(0, lute, false, false).unwrap();
    activate(&mut g, l);
    both_keep(&g, "Kristoff's Lute's revealed top card", [1, 0]);

    let russell = db.require("Russell - Finding Adventure");
    let mut g = Game::from_setup(db.clone(), [&on_top(&[lantern, honey], &a), &b], [&[], &[]], 0);
    let r = g.test_spawn(0, russell, false, false).unwrap();
    activate(&mut g, r);
    both_keep(&g, "Russell's revealed cards, put on the bottom in any order", [2, 0]);

    let mowgli = db.require("Mowgli - Man Cub");
    let mut g = Game::from_setup(db.clone(), [&a, &b], [&[mowgli], &[lantern, abuelita, honey]], 0);
    g.test_ink(0, 2);
    cast(&mut g, mowgli);
    assert_eq!(g.to_move(), 1, "the revealing player chooses the card to discard");
    for me in [0u8, 1] {
        assert_eq!(g.search_shown_to(me).2, [false, true], "Mowgli: the revealed hand is shown to player {me}");
    }
    let mut v4_moved = false;
    for seed in 0..8 {
        assert_eq!(hand(&copy_for(&g, 0, keeping(), seed), 1), hand(&g, 1), "seed {seed}: Mowgli's player keeps the revealed hand");
        v4_moved |= hand(&copy_for(&g, 0, PlannerConfig::default(), seed), 1) != hand(&g, 1);
    }
    assert!(v4_moved, "v4 re-deals the revealed hand");
}

/// A card only looked at is seen by the player the effect directs to look (7.1.3) and by nobody
/// else: hands, decks and inkwells are private (7.1.3.1, 7.2.2, 7.5.4). With `keep_looked_at` it
/// stays in that player's copy only, and the other player's copy is the same wherever it really
/// is. Monterey Jack - Watchful Ranger's reveal declined, his player still decides about the top
/// card (the program's `private` reveal_top). Minnie Mouse - Urban Visionary: "you may look at the
/// cards in your inkwell and then you may return one to your hand": an inkwell its player chose not
/// to look at stays unseen, even in their own copy (with `hide_all`, which re-deals inkwells).
#[test]
fn looked_at_cards_stay_only_in_the_lookers_copy() {
    let db = db();
    let alan = db.require("Alan-a-Dale - Loyal Bard");
    let (a, b) = (varied(&db, 0, 30), varied(&db, 3, 30));

    let jack = db.require("Monterey Jack - Watchful Ranger");
    let mut g = Game::from_setup(db.clone(), [&on_top(&[alan], &a), &b], [&[jack], &[]], 0);
    g.test_ink(0, 3);
    cast(&mut g, jack);
    g.apply(Move::Decline); // don't reveal; Alan is still decided about
    assert_eq!(g.to_move(), 0);
    assert_eq!((g.search_shown_to(0).0, g.search_shown_to(1).0), ([1, 0], [0, 0]));
    let elsewhere = swap_in_deck(&g, 0, 0, 9);
    for seed in 0..8 {
        assert_eq!(copy_for(&g, 0, keeping(), seed).search_deck(0)[0], alan, "seed {seed}: his player looked at Alan");
        assert_eq!(dealt(&copy_for(&g, 1, keeping(), seed)), dealt(&copy_for(&elsewhere, 1, keeping(), seed)), "seed {seed}: the other player's copy ignores it");
    }

    let minnie = db.require("Minnie Mouse - Urban Visionary");
    let looked = |look: bool| {
        let mut g = Game::from_setup(db.clone(), [&a, &b], [&[], &[]], 0);
        g.test_ink(0, 4);
        g.test_spawn(0, minnie, true, false).unwrap();
        g.apply(Move::EndTurn);
        assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "you may look at the cards in your inkwell");
        g.apply(Move::Choose(look as u16));
        assert!(g.legal().as_slice().contains(&Move::Choose(0)), "you may return one to your hand");
        g
    };
    let hiding = PlannerConfig { keep_looked_at: true, hide_all: true, ..PlannerConfig::default() };
    let g = looked(false);
    assert_eq!(g.search_shown_to(0).3, [false, false], "not looked at: nobody saw the inkwell");
    assert!((0..8).any(|seed| copy_for(&g, 0, hiding, seed).search_inkwell(0) != g.search_inkwell(0)));
    let g = looked(true);
    assert_eq!((g.search_shown_to(0).3, g.search_shown_to(1).3), ([true, false], [false, false]));
    for seed in 0..8 {
        assert_eq!(copy_for(&g, 0, hiding, seed).search_inkwell(0), g.search_inkwell(0), "seed {seed}: its player looked at it");
    }
    assert!((0..8).any(|seed| copy_for(&g, 1, hiding, seed).search_inkwell(0) != g.search_inkwell(0)), "the other player didn't");
}

/// Fairy Godmother - Magical Benefactor, STUNNING TRANSFORMATION: "Whenever you put a card under
/// this character, you may banish chosen opposing character. If you do, their player may reveal the
/// top card of their deck. If that card is a character or item card, they may play it for free.
/// Otherwise, they put it on the bottom of their deck." With `keep_looked_at`:
/// - at the reveal question nobody has seen the card, so both copies re-deal it;
/// - declined, the later sentences still direct their player to check the card and play it or put it
///   on the bottom (B11, 6.1.4), so that player looks at it (7.1.3; lab f0606d1, D24) and Fairy
///   Godmother's player doesn't (7.2.2, 6.1.14.1): it stays in the deciding player's copy only;
/// - accepted, it is revealed to both (6.1.14.1); the engine keeps no record of which way the reveal
///   went, so Fairy Godmother's player's copy re-deals it: knowing less, never more.
/// Seeing the card, the deciding player plays it every time; v4's copy shuffles it away and declines
/// whenever an action card lands on top of it.
#[test]
fn fairy_godmothers_top_card_is_kept_for_whom_the_rules_let_look() {
    let db = db();
    let fairy = db.require("Fairy Godmother - Magical Benefactor");
    let abuelita = db.require("Abuelita - Loving Grandmother");
    let alan = db.require("Alan-a-Dale - Loyal Bard"); // a character: may be played for free
    let visions = db.require("Hen Wen's Visions"); // an action card: may not
    let mut theirs = vec![alan];
    theirs.extend(vec![visions; 12]);
    let mut g = Game::from_setup(db.clone(), [&varied(&db, 0, 30), &theirs], [&[], &[visions, visions]], 0);
    g.test_ink(0, 3);
    let f = g.test_spawn(0, fairy, false, false).unwrap();
    let t = g.test_spawn(1, abuelita, false, false).unwrap();
    g.apply(Move::Boost(f));
    // "you may banish chosen opposing character": yes, Abuelita.
    for _ in 0..4 {
        if g.is_settled() || g.to_move() != 0 {
            break;
        }
        let m = if g.legal().as_slice() == [Move::Choose(1), Move::Decline] { Move::Choose(1) } else { Move::Choose(t as u16) };
        g.apply(m);
    }
    assert_eq!((g.to_move(), g.legal().as_slice()), (1, &[Move::Decline, Move::Choose(1)][..]), "their player may reveal");
    assert_eq!((g.search_shown_to(0).0, g.search_shown_to(1).0), ([0, 0], [0, 0]), "nobody has seen it");
    let elsewhere = swap_in_deck(&g, 1, 0, 6);
    for me in [0u8, 1] {
        for seed in 0..8 {
            assert_eq!(dealt(&copy_for(&g, me, keeping(), seed)), dealt(&copy_for(&elsewhere, me, keeping(), seed)), "the reveal question, player {me}, seed {seed}");
        }
    }
    for reveal in [false, true] {
        let mut g = g.clone();
        g.apply(if reveal { Move::Choose(1) } else { Move::Decline });
        let path = if reveal { "revealed" } else { "not revealed" };
        let legal = g.legal();
        assert_eq!((g.to_move(), legal.as_slice()), (1, &[Move::Decline, Move::Choose(0)][..]), "{path}: play Alan for free, or not");
        assert_eq!((g.search_shown_to(1).0, g.search_shown_to(0).0), ([0, 1], [0, 0]), "{path}");
        let elsewhere = swap_in_deck(&g, 1, 0, 6);
        for seed in 0..8 {
            assert_eq!(copy_for(&g, 1, keeping(), seed).search_deck(1)[0], alan, "{path}, seed {seed}: the deciding player's copy keeps the card");
            assert_eq!(dealt(&copy_for(&g, 0, keeping(), seed)), dealt(&copy_for(&elsewhere, 0, keeping(), seed)), "{path}, seed {seed}: Fairy Godmother's player's copy ignores it");
        }
        let mut v4_declined = 0;
        for seed in 0..8 {
            let plays = |cfg: PlannerConfig| {
                let mut pilot = Pilot::new(PlannerConfig { seed, ..cfg }, LoreBoardScorer);
                legal.as_slice()[pilot.choose(&g, 1, legal.as_slice())] == Move::Choose(0)
            };
            assert!(plays(keeping()), "{path}, seed {seed}: the player who sees Alan plays him");
            v4_declined += !plays(PlannerConfig::default()) as usize;
        }
        assert!(v4_declined > 0, "{path}: v4 decides about a card it re-dealt");
    }
}

// ---- what the last search found -------------------------------------------------------------

#[test]
fn last_search_reports_the_line_its_value_and_its_nodes() {
    let (mut g, _) = plan_table();
    let mut pilot = Pilot::new(PlannerConfig::default(), LoreBoardScorer);
    assert!(pilot.last_search().is_none());
    let legal = g.legal();
    let i = pilot.choose(&g, 0, legal.as_slice());
    let info: SearchInfo = pilot.last_search().cloned().expect("a search ran");
    let mut line = vec![legal.as_slice()[i]];
    line.extend(pilot.plan());
    assert_eq!(info.line, line, "the whole chosen line, the move played first");
    assert_eq!((info.search, info.samples, info.from_win_check), (1, 1, false));
    assert_eq!(info.nodes, pilot.stats().nodes);
    // The value is the finished line's value: the position after playing the line out.
    let mut end = g.clone();
    for &m in &info.line {
        end.apply(m);
    }
    assert_ne!(end.active(), 0, "the line ends the turn");
    assert_eq!(info.value, Some(LoreBoardScorer.value(&end, 0)));
    assert_eq!(info.line_value, info.value);
    // Following the plan searches no more: the report stays that of search 1.
    g.apply(legal.as_slice()[i]);
    let legal = g.legal();
    pilot.choose(&g, 0, legal.as_slice());
    assert_eq!(pilot.last_search().map(|s| s.search), Some(1));
}

#[test]
fn last_search_says_when_the_win_check_found_the_line() {
    for samples in [1usize, 4] {
        let g = lethal_table();
        let mut pilot = Pilot::new(PlannerConfig { width: 1, samples, ..PlannerConfig::default() }, Brawler);
        pilot.search(&g, 0);
        let info = pilot.last_search().unwrap();
        assert!(info.from_win_check, "samples {samples}");
        assert_eq!(info.line.len(), 3);
        assert_eq!((info.value, info.line_value), (Some(WIN_VALUE), Some(WIN_VALUE)), "samples {samples}");
        assert_eq!((info.samples, info.nodes), (samples, pilot.stats().nodes));
    }
}

#[test]
fn last_search_gives_the_aggregated_value_with_several_redeals() {
    for aggregate in [Aggregate::Mean, Aggregate::Vote] {
        let (g, _) = plan_table();
        let mut pilot = Pilot::new(PlannerConfig { samples: 4, aggregate, ..PlannerConfig::default() }, LoreBoardScorer);
        let plan = pilot.search(&g, 0);
        let info = pilot.last_search().unwrap();
        assert_eq!(info.line, plan.iter().map(|s| s.mv).collect::<Vec<_>>());
        assert_eq!((info.samples, info.nodes, info.from_win_check), (4, pilot.stats().nodes, false));
        // Nothing here depends on hidden cards, so every re-deal values the chosen line alike and
        // the mean equals the line's own value.
        assert!(info.value.is_some() && info.value == info.line_value, "{aggregate:?}: {info:?}");
    }
}
