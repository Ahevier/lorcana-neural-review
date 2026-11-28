//! The turn planner: v4's search, ported from planner/pilot.py (`TurnPlannerPilot`), pilot2.py
//! (`FixedPlannerPilot`) and pilot3.py (`ValuePlannerPilot`, which is FixedPlannerPilot's search
//! with the learned board score) to this engine, generic over the board score ([`Scorer`]).
//!
//! # What a decision does (`choose`, pilot.py)
//!
//! - One legal move: take it, and drop it from the plan if it is the plan's next move.
//! - The opponent's turn (a choice the opponent's card asks of me): one-step greedy on a re-dealt
//!   copy (`greedy`, Python `_greedy`).
//! - My turn: follow the plan while its next step was planned from a position with today's
//!   signature (`search_signature`, Python `signature`) and its move is offered; otherwise search
//!   again (a replan when a plan was there). If the new plan still does not fit, greedy.
//!
//! After every search, `last_search` reports the chosen line, its value, the nodes searched and
//! whether the win check found it (`SearchInfo`).
//!
//! A search (`search`, pilot2.py) re-deals the hidden cards (`determinize`), lets the opponent make
//! the choices that interrupt my turn as badly for me as it can (`settle_opponent`), tries the win
//! check (`win_line`), then runs the beam: `depth` steps, each expanding every frontier position
//! by every legal move, keeping the `width` best children by settled score (`score`: a position
//! still resolving a card is scored after making my open choices greedily, `quiet_value`), with
//! duplicate positions removed (`search_key`, Python `_key`). A child where the turn has passed or
//! the game has ended is a finished line and competes for the best plan by `Scorer::value`. With
//! no finished line, the best unfinished one is the plan.
//!
//! # Depth and beam steps
//!
//! One beam step is one move of this engine, as one step is one action of the Python engine, and
//! the beam is cut back to `width` after every step, as in Python. `depth` 12 therefore counts
//! the same kind of unit as v4's `depth=12`: every decision of the turn, free moves and choices
//! alike, including forced ones.
//!
//! The two engines do not split a card's work into the same decisions (engine-rs lockstep.rs:
//! "This engine may split the same work into different choices"). One split is folded so that
//! the step means what Python's step means: the payment of a free move. When a move can be paid
//! with more than one split of ink drops and ready ink, or with or without a move discount,
//! Python lists each payment as its own variant of the action (engine.py `payments`, `play`
//! with `**payment`; static_rules.py `move_payment_options`), while this engine takes the move
//! and then asks `Pending::Drops` / `Pending::MoveDiscount`. The search expands the move and
//! each payment together as one step (two plan entries, one depth), so the payment variants are
//! siblings in the beam exactly as in Python, and the greedy fallback scores a move by its best
//! payment, as Python's greedy scores each variant.
//!
//! The other splits are left as they are, because no fold reproduces Python's count for them:
//! this engine resolves a lone triggered ability, and an action's effect, inside the move that
//! caused it when it needs no choice (Python spends a forced `resolve` / `resolve_action` step on
//! it), and it asks a bag order and a "may" as their own choices (Python's `resolve` carries the
//! bag index and the first choice of the effect, `_choices`, `skip` included, in one action). The
//! first makes a line here shorter than in Python, the others longer.
//!
//! Measured on the same play (`search_bench --depth-units`: recorded corpus games, planner/runs/
//! corpus-1 and corpus-2, replayed segment by segment in both engines, counting the decisions of
//! the seat that made each free move): 1,313 games, 81,925 segments. A segment takes 1.185 Python
//! actions and 1.112 moves here; 91.5% take the same number, 7.6% fewer here (mostly one fewer:
//! the forced resolves), 0.8% more. A turn takes 4.56 Python actions and 4.28 moves here, and
//! under 1% of turns are longer than 12 in either engine (0.7% and 0.3%). So `depth` 12 here
//! reaches about as far as v4's 12 (about 7% further); counting only free moves would reach
//! about 18% further (1.000 per segment), and is not what v4 counts.
//!
//! # Move order and ties
//!
//! Python's sorts are stable and its comparisons strict (`value > best_value`; `min` keeps the
//! first), so on equal scores the earlier child wins, in frontier order then `legal_actions`
//! order. This port keeps exactly that rule over this engine's `legal()` order: `sort_by` (stable)
//! on the score, descending, and strict comparisons. The orders differ:
//! - Python lists, for each hand card in turn, its ink, plays and shifts and sings; this engine
//!   lists every ink first, then every play (with shifts and sings) card by card.
//! - Python lists, for each permanent in turn, its quest, challenges, boost, moves and abilities;
//!   this engine lists all quests, then all challenges, moves, activated abilities, boosts.
//! - Python's `play_rule` moves come after `end`; here they come after the hand's plays.
//! - Payment variants are in the same order (drops ascending) in both.
//! Ties matter only between children of exactly equal score. With a learned score those are, in
//! practice, positions the duplicate check could not merge (for example two cards returned to the
//! hand in different orders): equivalent positions reached by different moves, so the order picks
//! which of two equal moves is played, not a different plan. Stand-in scores with many ties (the
//! tests' lore-and-board score) can pick differently from Python's order.
//!
//! # Hidden cards
//!
//! `determinize` is `Game::search_redeal` (crates/engine/src/game/planner_search.rs): my deck,
//! and the opponent's hand and deck pooled, are put in a canonical order and shuffled with the
//! pilot's own RNG, and the engine's RNG is re-seeded from it, so nothing the search sees depends
//! on where those cards really are (tests/search_hidden.rs). `Game::determinize` does not fit
//! (see `search_redeal`). One thing always stays, unlike v4: a deck's faceup top card (Roz -
//! Always Watching: "Each opponent plays with the top card of their deck faceup";
//! `Game::public_deck_top`) is public information (5.1.1.9, 7.1.3), so it stays on top in every
//! player's copy and only the cards under it are re-dealt. With no faceup top card the copy is v4's.
//!
//! Two options go further than v4 (both off by default; `Game::search_redeal_with`):
//!
//! - `keep_looked_at` fixes a v4 flaw. A look at the top of a deck keeps the cards in the deck
//!   while it waits for its choices (in both engines), so v4's re-deal shuffles the very cards
//!   being looked at, and the plan then answers "take position i" for cards the search never saw.
//!   With the option, the cards a waiting look or reveal shows stay where they are: the top of a
//!   deck, a deck being searched, a hand or an inkwell being looked at, the top card playrule_top
//!   decides about (Fairy Godmother - Magical Benefactor, Kristoff's Lute, Dash Parr - Super Fast).
//!   Revealed cards stay in both players' copies (6.1.14.1); cards only looked at stay in the copy
//!   of the player answering, whom the effect directs to look (7.1.3), and the other player's copy
//!   re-deals them. Where the engine cannot tell (Fairy Godmother's reveal accepted or declined),
//!   the copy errs toward knowing less (`search_redeal_with` lists every stage).
//! - `hide_all` re-deals what v4 copies as it is although no player may look at it. By the
//!   October 2026 rules (references/rules-2026-10.txt), what each player may know:
//!   - own hand: yes; the opponent's hand: no, only its size (7.3.2);
//!   - either deck: no player may look at it or change its order, either deck's size is public
//!     (7.2.2); an effect may show some of it while it resolves (a look, a search);
//!   - either inkwell, own included: no player may look at its cards, their number and ready or
//!     exerted status are public (7.5.4). A card inked as the turn action was revealed on the
//!     way in (4.2.1.1-4.2.1.3), so both players saw it; a card an effect puts there is not
//!     revealed (4.2.3.2, 7.5.6), so nobody saw it unless it came from its owner's hand;
//!   - facedown cards under a card in play, own included: no player may look at their fronts,
//!     their number is public (5.1.1.5, 5.1.1.10, 7.4.2.1, 8.4.2). Boost puts the top card of a
//!     deck there, which nobody ever saw. Faceup cards under a card (a Shift's bases) are public
//!     (5.1.1.5, 5.1.1.9), as are discards (7.6.2) and everything faceup in play (7.4.2).
//!   With the option, each player's cards that `me` may not look at are pooled and dealt back at
//!   the same sizes: my deck, inkwell and facedown cards; the opponent's hand, deck, inkwell and
//!   facedown cards. The rules forbid looking, not remembering, but the engine does not record
//!   which inkwell cards were revealed, so the option forgets those too: it errs toward knowing
//!   less. It also breaks the greedy fallback's ties in the copy's move order rather than the
//!   offered order (see `greedy`). Three things it does not remove: information the offered moves
//!   carry (when a card is named before the top card of the deck is revealed, `RV_NAME`, this
//!   engine offers only names present in the deck); the open decklist the interface exception
//!   assumes (each pool keeps its cards); and the record of the pile a card had under it when it
//!   left play (`Trail::snap`), which only that card's own leave-play abilities read.
//!
//! # Several re-deals (`samples`)
//!
//! With `samples` K > 1, each of K independent re-deals is searched exactly as v4 searches one
//! (win check, then the beam), except that a line the win check finds joins the beam's lines
//! instead of ending that re-deal's search, so every re-deal has a value for every first move it
//! kept. A re-deal's "line value" for a first move is the best value of a finished line through
//! that move (the turn passed or the game ended); a re-deal with no finished line uses v4's
//! fallback, the final beam, by score. `aggregate` then picks the first move:
//! - `Mean`: the highest mean over the K re-deals of the best line value through the move. A
//!   re-deal with no line through the move (the beam pruned all of them there, or the move was
//!   not offered in that copy) counts it at that re-deal's lowest line value: it lost the beam's
//!   competition there, so it is taken as no better than the worst line that re-deal compared.
//!   Only moves with a line in at least one re-deal compete. Values are the scorer's, so a
//!   finished game counts `±WIN_VALUE`: a move that wins in some re-deals, or loses, dominates
//!   the mean far beyond its share of re-deals.
//! - `Vote`: the move most re-deals' own best lines start with; ties go to the higher mean.
//! Remaining ties go to the move seen first (the first re-deal's move order). The plan followed
//! is that of the best re-deal (highest value) whose own best line starts with the chosen move;
//! when none does (the mean can choose a move no single re-deal ranks first), the best line
//! through the move in the re-deal where that line is best. Each plan's signatures come from its
//! own copy, so plan following works as with one re-deal. K = 1 is v4's search, unchanged.
//!
//! # Engine panics in a self-play runner
//!
//! The search does not catch panics, and a runner should not catch them on the thread that keeps
//! playing. The engine's only global mutable state is two thread-local counters in lab_exec.rs:
//! `RECURSE` (nesting depth; `recurse_enter` refuses past 32) and `IN_STATIC` (above 0 while
//! statics and listener conditions read the cards in play). Each `enter` is paired with a `leave`
//! by plain calls, not a guard, so a panic that unwinds between them leaves them raised for the
//! rest of that thread, and nothing fails afterwards: results change silently. With `IN_STATIC`
//! raised, `live_src` and `departed_snap` skip their `src_seq` check (a resolving ability takes a
//! newcomer in its card's slot for its own card); with `RECURSE` raised the 32 levels shrink, and
//! once they are used up every `recurse_enter` refuses (events are no longer noted or queued, lab
//! programs stop running, aura stats read 0). The `Game` that panicked is half-applied and must be
//! dropped. Other positions are plain values, and the card database (`Arc<CardDb>`, set once by
//! `db()`'s `OnceLock`) has no interior mutability, so they are unaffected.
//! - `catch_unwind` around a game on the same thread would be safe only if both counters were then
//!   set back to 0 (0 is right at the runner's catch point: no engine frame is left on the stack).
//!   They are private to the engine and nothing resets them; a reset would be an engine change.
//! - With today's engine, run each game on its own thread (`std::thread::spawn(..).join()` or a
//!   scoped thread) and treat an `Err` from `join` as that game's engine error: a thread's
//!   thread-locals end with it, so the next game starts at 0. A fresh process is not needed.
//!   Never hand the panicked thread another game: a pool that catches a task's panic and keeps
//!   the worker (rayon does) would carry the raised counters into later games. A build with
//!   `panic = "abort"` cannot catch at all and needs a process per game (this workspace's
//!   profiles unwind).
//! - Drop the game and both pilots (a pilot's plan and counters may be half-updated), and record
//!   the game's seed, decks and moves so the panic can be reproduced.
//!
//! # Departures from the Python, and why
//!
//! - Python skips a move whose `step` raises (in `_win_line`, `_quiet_value` and `_greedy`). An
//!   engine error here is a panic, and the engine's thread-local recursion guards (lab_exec.rs
//!   `RECURSE`, `IN_STATIC`) would be left unbalanced by catching it, changing every later
//!   result on the thread; so panics propagate (see "Engine panics in a self-play runner").
//! - A score that is NaN counts as minus infinity (Python's comparisons with NaN are all false,
//!   which no stable rule reproduces; `sort_by` needs a total order).
//! - `choose` with no legal moves returns 0 at once (Python would search, then return 0).
//! - The opponent-settling loop stops after 256 opponent choices in a row (a safety net; Python
//!   has none and never needs one).
//! - Plans name permanents by slot (`Move` does), and the signature includes slots: a caller that
//!   rebuilds the position from a referee view at every decision must keep slot numbers stable,
//!   or every decision replans.
//! - `always_ink` (FixedPlannerPilot's experiment switch, off in v4) is not ported.

use std::collections::{HashSet, VecDeque};
use std::hash::{BuildHasherDefault, Hasher};

use lorcana_engine::{Game, Move, Outcome, Rng};

use crate::Scorer;

/// How `samples` re-deals choose the first move (see the module notes, "Several re-deals").
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Aggregate {
    /// The highest mean, over the re-deals, of the best line value reachable through the move.
    #[default]
    Mean,
    /// The move most re-deals' own best lines start with (ties: the higher mean, then the first).
    Vote,
}

/// The search's settings. `Default` is v4's (pilot3.py `ValuePlannerPilot` with pilot2.py's
/// defaults): width 8, depth 12, win check, duplicate removal and settled scores on, win-check
/// width 32 and depth 20, quiet budget 8, seed 0; and every option v4 does not have at v4's
/// behaviour (one re-deal, looked-at cards re-dealt, inkwells and facedown cards kept). A deck's
/// faceup top card is kept whatever the settings (see the module notes, "Hidden cards").
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PlannerConfig {
    /// Positions kept after each beam step.
    pub width: usize,
    /// Beam steps (moves) per search.
    pub depth: usize,
    /// Try the lore-first win check before the beam (pilot2.py fix 1).
    pub lethal: bool,
    /// Remove duplicate positions from the beam (fix 2).
    pub dedupe: bool,
    /// Score a position that is still resolving a card after my open choices (fix 3).
    pub quiesce: bool,
    /// Positions kept per step of the win check.
    pub lethal_width: usize,
    /// Steps of the win check.
    pub lethal_depth: usize,
    /// Greedy choices made at most when settling a position's score (`_quiet_value`'s budget).
    pub quiet_budget: usize,
    /// Seed of the pilot's own RNG (re-dealing hidden cards).
    pub seed: u64,
    /// Independent re-deals per search (v4: 1). With more, each re-deal is searched as v4 searches
    /// and `aggregate` picks the first move.
    pub samples: usize,
    /// How the re-deals pick the first move when `samples > 1`.
    pub aggregate: Aggregate,
    /// Keep the cards a waiting look or reveal shows me where they are (v4: off, they are
    /// re-dealt): revealed cards, and cards I was directed to look at. `Game::search_redeal_with`.
    pub keep_looked_at: bool,
    /// Also re-deal what v4 keeps although no player may look at it: inkwells and facedown cards
    /// under permanents, own ones too (v4: off). `Game::search_redeal_with`.
    pub hide_all: bool,
}

impl Default for PlannerConfig {
    fn default() -> Self {
        Self {
            width: 8,
            depth: 12,
            lethal: true,
            dedupe: true,
            quiesce: true,
            lethal_width: 32,
            lethal_depth: 20,
            quiet_budget: 8,
            seed: 0,
            samples: 1,
            aggregate: Aggregate::Mean,
            keep_looked_at: false,
            hide_all: false,
        }
    }
}

/// Counters, as pilot.py / pilot2.py keep them. `nodes` counts moves applied by the search
/// (beam, win check, settling the opponent, settled scores); greedy decisions apply moves too but,
/// as in Python, are not counted as nodes. `samples` counts re-deals searched (one per search
/// unless `PlannerConfig::samples` is more); the win-check counters count per re-deal.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Stats {
    pub searches: u64,
    pub nodes: u64,
    pub replans: u64,
    pub greedy: u64,
    pub lethal_found: u64,
    pub lethal_searches: u64,
    pub samples: u64,
}

/// One step of a plan: the move, and the signature of the position it was planned from.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PlanStep {
    pub mv: Move,
    pub sig: Box<[u16]>,
}

/// What `record` mode keeps (pilot.py `record=True`): the position at the start of a searched
/// turn (after the opponent's interrupting choices) and the end position of the chosen line when
/// the game goes on. The Python records the 9 evaluation features of these positions; the
/// positions are kept here so the caller can encode them as it likes.
#[derive(Clone, Debug)]
pub struct Record {
    pub kind: RecordKind,
    pub me: u8,
    pub game: Game,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RecordKind {
    TurnStart,
    TurnEnd,
}

/// What the last search found (`Pilot::last_search`).
#[derive(Clone, Debug, PartialEq)]
pub struct SearchInfo {
    /// Which search this was: `Stats::searches` just after it. `choose` searches only when no plan
    /// fits, so a caller tells a fresh search by this number changing.
    pub search: u64,
    /// The chosen line, first move first, as the search returned it (before any of it is played;
    /// `choose` plays its first move only if the move is offered).
    pub line: Vec<Move>,
    /// The line's value. One re-deal: the value v4 ranks it by: a finished line's
    /// `Scorer::value`, a win-check line's value of the won position, or, when no line finished,
    /// the best unfinished line's settled score. Several: the aggregated value of the line's first
    /// move, the mean over the re-deals of the best line value through it (whichever aggregation
    /// chose it). None when the search found no line.
    pub value: Option<f64>,
    /// The line's own value in the re-deal it came from (with one re-deal, `value`).
    pub line_value: Option<f64>,
    /// Moves this search applied, over all its re-deals (`Stats::nodes` counted).
    pub nodes: u64,
    /// The line is one the win check found (with several re-deals: in the re-deal it came from).
    pub from_win_check: bool,
    /// Re-deals searched.
    pub samples: usize,
}

/// A line one search or `aggregate` settled on.
struct Found {
    plan: Vec<PlanStep>,
    value: Option<f64>,
    line_value: Option<f64>,
    from_win: bool,
}

/// v4's turn planner over a board score `S`.
pub struct Pilot<S: Scorer> {
    cfg: PlannerConfig,
    scorer: S,
    rng: Rng,
    plan: VecDeque<PlanStep>,
    stats: Stats,
    record: bool,
    records: Vec<Record>,
    last: Option<SearchInfo>,
    key_buf: Vec<u16>,
    sig_buf: Vec<u16>,
}

/// Opponent choices settled in a row before `settle_opponent` gives up (a safety net).
const SETTLE_LIMIT: usize = 256;
/// Parent of a line's first step.
const NO_STEP: u32 = u32::MAX;

impl<S: Scorer> Pilot<S> {
    pub fn new(cfg: PlannerConfig, scorer: S) -> Self {
        Self {
            rng: Rng::new(cfg.seed),
            cfg,
            scorer,
            plan: VecDeque::new(),
            stats: Stats::default(),
            record: false,
            records: Vec::new(),
            last: None,
            key_buf: Vec::with_capacity(512),
            sig_buf: Vec::with_capacity(256),
        }
    }

    pub fn config(&self) -> &PlannerConfig {
        &self.cfg
    }

    pub fn scorer(&self) -> &S {
        &self.scorer
    }

    pub fn stats(&self) -> Stats {
        self.stats
    }

    /// What the last search found: its line, the line's value, the nodes it searched and whether
    /// the win check found it. None before the first search.
    pub fn last_search(&self) -> Option<&SearchInfo> {
        self.last.as_ref()
    }

    /// The moves still planned, next first.
    pub fn plan(&self) -> Vec<Move> {
        self.plan.iter().map(|s| s.mv).collect()
    }

    /// The plan with the signatures it was made from.
    pub fn plan_steps(&self) -> impl Iterator<Item = &PlanStep> {
        self.plan.iter()
    }

    /// Forget the plan (a new game). The RNG and the counters carry on.
    pub fn clear_plan(&mut self) {
        self.plan.clear();
    }

    /// Keep `Record`s of searched turns (pilot.py `record`).
    pub fn set_record(&mut self, on: bool) {
        self.record = on;
    }

    pub fn take_records(&mut self) -> Vec<Record> {
        std::mem::take(&mut self.records)
    }

    /// Pick one of the offered moves for seat `me` in position `g` (pilot.py `choose`); returns
    /// its index in `legal`. `g` is the true position: the search only ever reads a re-dealt copy
    /// of it, plus my own hand and the public board through the plan's signature.
    pub fn choose(&mut self, g: &Game, me: u8, legal: &[Move]) -> usize {
        if legal.is_empty() {
            return 0;
        }
        if legal.len() == 1 {
            // Forced steps are part of the plan too; keep the plan in step.
            if self.plan.front().is_some_and(|s| s.mv == legal[0]) {
                self.plan.pop_front();
            }
            return 0;
        }
        if g.active() != me {
            return self.greedy(g, me, legal);
        }
        let mut sig = Vec::with_capacity(128);
        g.search_signature(me, &mut sig);
        if !self.plan_fits(&sig, legal) {
            if !self.plan.is_empty() {
                self.stats.replans += 1;
            }
            self.plan = self.search(g, me).into();
        }
        if self.plan_fits(&sig, legal) {
            let step = self.plan.pop_front().expect("plan_fits saw a step");
            return legal.iter().position(|m| *m == step.mv).expect("plan_fits saw the move");
        }
        self.plan.clear();
        self.greedy(g, me, legal)
    }

    fn plan_fits(&self, sig: &[u16], legal: &[Move]) -> bool {
        self.plan.front().is_some_and(|s| &*s.sig == sig && legal.contains(&s.mv))
    }

    /// pilot.py `determinize`: a copy of `g` with every card `me` cannot see re-dealt from a
    /// canonical order with the pilot's RNG (`Game::search_redeal`; with `keep_looked_at` or
    /// `hide_all`, `Game::search_redeal_with`).
    pub fn determinize(&mut self, g: &Game, me: u8) -> Game {
        g.search_redeal_with(me, &mut self.rng, self.cfg.keep_looked_at, self.cfg.hide_all)
    }

    /// The board score, from `me`'s side. NaN counts as minus infinity.
    fn value(&self, g: &Game, me: u8) -> f64 {
        let v = self.scorer.value(g, me);
        if v.is_nan() {
            f64::NEG_INFINITY
        } else {
            v
        }
    }

    /// pilot.py `_settle_opponent`: while it is my turn but the opponent must choose (an effect
    /// of mine asks them, or theirs interrupts), the opponent takes the choice worst for me (the
    /// first of equal ones).
    fn settle_opponent(&mut self, mut st: Game, me: u8) -> Game {
        for _ in 0..SETTLE_LIMIT {
            if !(ongoing(&st) && st.active() == me && st.to_move() != me) {
                break;
            }
            let legal = st.legal();
            let mut worst: Option<(f64, Game)> = None;
            for &m in legal.as_slice() {
                let mut child = st.clone();
                child.apply(m);
                self.stats.nodes += 1;
                let v = self.value(&child, me);
                if worst.as_ref().map_or(true, |w| v < w.0) {
                    worst = Some((v, child));
                }
            }
            match worst {
                Some((_, child)) => st = child,
                None => break,
            }
        }
        st
    }

    /// pilot2.py `_quiet_value`: the score after making my open choices greedily (the opponent's
    /// worst for me), at most `quiet_budget` of them.
    fn quiet_value(&mut self, st: &Game, me: u8) -> f64 {
        let mut cur: Option<Game> = None;
        for _ in 0..self.cfg.quiet_budget {
            let best = {
                let s = cur.as_ref().unwrap_or(st);
                if !(ongoing(s) && s.active() == me && s.search_open() && s.to_move() == me) {
                    break;
                }
                let legal = s.legal();
                let mut best: Option<(f64, Game)> = None;
                for &m in legal.as_slice() {
                    let mut child = s.clone();
                    child.apply(m);
                    self.stats.nodes += 1;
                    let child = if ongoing(&child) && child.active() == me {
                        self.settle_opponent(child, me)
                    } else {
                        child
                    };
                    let v = self.value(&child, me);
                    if best.as_ref().map_or(true, |b| v > b.0) {
                        best = Some((v, child));
                    }
                }
                best
            };
            match best {
                Some((_, child)) => cur = Some(child),
                None => break,
            }
        }
        self.value(cur.as_ref().unwrap_or(st), me)
    }

    /// pilot2.py `_score`: a position still resolving something of my turn is scored settled.
    fn score(&mut self, st: &Game, me: u8) -> f64 {
        if self.cfg.quiesce && ongoing(st) && st.active() == me && st.search_open() {
            self.quiet_value(st, me)
        } else {
            self.value(st, me)
        }
    }

    /// pilot2.py `search`: the plan for my turn from `g` (empty if there is none). With
    /// `samples > 1`, that many independent re-deals are searched and `aggregate` picks the plan.
    pub fn search(&mut self, g: &Game, me: u8) -> Vec<PlanStep> {
        self.stats.searches += 1;
        let nodes = self.stats.nodes;
        let k = self.cfg.samples.max(1);
        let found = if k == 1 {
            self.search_one(g, me, None)
        } else {
            let mut samples = Vec::with_capacity(k);
            for _ in 0..k {
                let mut sample = Sample::default();
                self.search_one(g, me, Some(&mut sample));
                samples.push(sample);
            }
            aggregate(&samples, self.cfg.aggregate)
        };
        self.last = Some(SearchInfo {
            search: self.stats.searches,
            line: found.plan.iter().map(|s| s.mv).collect(),
            value: found.value,
            line_value: found.line_value,
            nodes: self.stats.nodes - nodes,
            from_win_check: found.from_win,
            samples: k,
        });
        found.plan
    }

    /// One re-deal searched as v4 searches (pilot2.py `search`). With `track`, also the best line
    /// through each first move, for `aggregate`; then a line the win check finds joins the beam's
    /// lines instead of ending the search.
    fn search_one(&mut self, g: &Game, me: u8, mut track: Option<&mut Sample>) -> Found {
        self.stats.samples += 1;
        let copy = self.determinize(g, me);
        let root = self.settle_opponent(copy, me);
        let mine = ongoing(&root) && root.active() == me;
        let mut win: Option<(Vec<PlanStep>, f64)> = None;
        if mine && self.cfg.lethal {
            if let Some((line, value)) = self.win_line(&root, me) {
                if track.is_none() {
                    return Found { plan: line, value: Some(value), line_value: Some(value), from_win: true };
                }
                win = Some((line, value));
            }
        }
        if self.record && mine {
            self.records.push(Record { kind: RecordKind::TurnStart, me, game: root.clone() });
        }
        let mut lines = Lines::default();
        let mut seen = KeySet::default();
        let mut best = Best { value: f64::NEG_INFINITY, leaf: None, end: None, track: track.is_some(), ..Best::default() };
        let mut beam = Beam::default();
        let mut frontier: Vec<(Game, u32, f64)> = vec![(root, NO_STEP, f64::NEG_INFINITY)];
        for _ in 0..self.cfg.depth {
            beam.clear();
            for (st, path, _) in &frontier {
                st.search_signature(me, &mut self.sig_buf);
                let sig = lines.sig(&self.sig_buf);
                let legal = st.legal();
                for &m in legal.as_slice() {
                    let mut child = st.clone();
                    child.apply(m);
                    self.stats.nodes += 1;
                    let step = lines.step(m, sig, *path);
                    if paying(&child, me) {
                        child.search_signature(me, &mut self.sig_buf);
                        let pay_sig = lines.sig(&self.sig_buf);
                        let pays = child.legal();
                        for &k in pays.as_slice() {
                            let mut paid = child.clone();
                            paid.apply(k);
                            self.stats.nodes += 1;
                            let pay_step = lines.step(k, pay_sig, step);
                            self.consider(paid, pay_step, me, &lines, &mut best, &mut seen, &mut beam);
                        }
                    } else {
                        self.consider(child, step, me, &lines, &mut best, &mut seen, &mut beam);
                    }
                }
            }
            frontier = beam.take_top(self.cfg.width);
            if frontier.is_empty() {
                break;
            }
        }
        let leaf = best.leaf.or_else(|| frontier.first().map(|f| f.1));
        if self.record {
            if let Some(end) = best.end.take().filter(ongoing) {
                self.records.push(Record { kind: RecordKind::TurnEnd, me, game: end });
            }
        }
        let plan = leaf.map(|l| lines.plan(l)).unwrap_or_default();
        let value = if best.leaf.is_some() { Some(best.value) } else { frontier.first().map(|f| f.2) };
        if let Some(sample) = track.as_deref_mut() {
            sample.fill(&lines, &best, &frontier, &plan, value, win.as_ref().map(|(l, v)| (l.as_slice(), *v)));
        }
        match win {
            Some((line, v)) => Found { plan: line, value: Some(v), line_value: Some(v), from_win: true },
            None => Found { plan, value, line_value: value, from_win: false },
        }
    }

    /// One child of the beam (the body of pilot2.py `search`'s inner loop).
    #[allow(clippy::too_many_arguments)]
    fn consider(&mut self, child: Game, step: u32, me: u8, lines: &Lines, best: &mut Best, seen: &mut KeySet, beam: &mut Beam) {
        let child = if ongoing(&child) && child.active() == me {
            self.settle_opponent(child, me)
        } else {
            child
        };
        if !ongoing(&child) || child.active() != me {
            let value = self.value(&child, me);
            if best.track {
                best.note_finished(lines.first_of(step), value, step);
            }
            if value > best.value {
                best.value = value;
                best.leaf = Some(step);
                best.end = if self.record { Some(child) } else { None };
            }
            return;
        }
        if self.cfg.dedupe {
            child.search_key(&mut self.key_buf);
            if !seen.insert(&self.key_buf) {
                return;
            }
        }
        let score = self.score(&child, me);
        beam.push(score, child, step);
    }

    /// pilot2.py `_win_line`: a wide, lore-first search for a line that wins this turn, skipping
    /// end-turn moves and duplicate positions. Tried only when my characters' lore could get
    /// within 6 of the 20 needed.
    fn win_line(&mut self, root: &Game, me: u8) -> Option<(Vec<PlanStep>, f64)> {
        // Python's literal 20 (engine `LORE_TO_WIN`).
        let need = 20 - root.lore(me) as i32;
        if need > root.search_lethal_reach(me) + 6 {
            return None;
        }
        self.stats.lethal_searches += 1;
        let mut lines = Lines::default();
        let mut seen = KeySet::default();
        let mut beam = Beam::default();
        let mut frontier: Vec<(Game, u32, f64)> = vec![(root.clone(), NO_STEP, f64::NEG_INFINITY)];
        for _ in 0..self.cfg.lethal_depth {
            beam.clear();
            for (st, path, _) in &frontier {
                st.search_signature(me, &mut self.sig_buf);
                let sig = lines.sig(&self.sig_buf);
                let legal = st.legal();
                for &m in legal.as_slice() {
                    if m == Move::EndTurn {
                        continue;
                    }
                    let mut child = st.clone();
                    child.apply(m);
                    self.stats.nodes += 1;
                    let step = lines.step(m, sig, *path);
                    if paying(&child, me) {
                        child.search_signature(me, &mut self.sig_buf);
                        let pay_sig = lines.sig(&self.sig_buf);
                        let pays = child.legal();
                        for &k in pays.as_slice() {
                            let mut paid = child.clone();
                            paid.apply(k);
                            self.stats.nodes += 1;
                            let pay_step = lines.step(k, pay_sig, step);
                            if let Some(v) = self.lethal_child(paid, pay_step, me, &mut seen, &mut beam) {
                                return Some((lines.plan(pay_step), v));
                            }
                        }
                    } else if let Some(v) = self.lethal_child(child, step, me, &mut seen, &mut beam) {
                        return Some((lines.plan(step), v));
                    }
                }
            }
            if beam.is_empty() {
                break;
            }
            frontier = beam.take_top(self.cfg.lethal_width);
        }
        None
    }

    /// One child of the win check; the won position's value when it wins.
    fn lethal_child(&mut self, child: Game, step: u32, me: u8, seen: &mut KeySet, beam: &mut Beam) -> Option<f64> {
        let child = if ongoing(&child) && child.active() == me {
            self.settle_opponent(child, me)
        } else {
            child
        };
        if child.outcome() == Outcome::Win(me) {
            self.stats.lethal_found += 1;
            return Some(self.value(&child, me));
        }
        if !ongoing(&child) || child.active() != me {
            return None;
        }
        child.search_key(&mut self.key_buf);
        if !seen.insert(&self.key_buf) {
            return None;
        }
        let score = child.search_lethal_score(me);
        beam.push(score, child, step);
        None
    }

    /// pilot.py `_greedy`: the offered move whose result scores best on a re-dealt copy (the first
    /// of equal ones). A move this engine pays for as a separate choice scores its best payment.
    ///
    /// "First" is the offered order, as in v4. With `hide_all` it is the copy's own move order
    /// instead: the offered list is built from the true position, and one engine stage orders it
    /// by hidden cards (naming a card before the top card of the deck is revealed, `RV_NAME`,
    /// lists the names in the deck from the top down), so v4's tie-break can follow the true
    /// top card. Moves the copy does not offer come last, in the offered order.
    fn greedy(&mut self, g: &Game, me: u8, legal: &[Move]) -> usize {
        self.stats.greedy += 1;
        let copy = self.determinize(g, me);
        let order: Vec<usize> = if self.cfg.hide_all {
            let own = copy.legal();
            let rank = |m: &Move| own.as_slice().iter().position(|x| x == m).unwrap_or(usize::MAX);
            let mut order: Vec<usize> = (0..legal.len()).collect();
            order.sort_by_key(|&i| rank(&legal[i]));
            order
        } else {
            (0..legal.len()).collect()
        };
        let mut best = (order[0], f64::NEG_INFINITY);
        for &i in &order {
            let m = legal[i];
            let mut child = copy.clone();
            child.apply(m);
            let v = if paying(&child, me) {
                let mut top = f64::NEG_INFINITY;
                for &k in child.legal().as_slice() {
                    let mut paid = child.clone();
                    paid.apply(k);
                    top = top.max(self.value(&paid, me));
                }
                top
            } else {
                self.value(&child, me)
            };
            if v > best.1 {
                best = (i, v);
            }
        }
        best.0
    }
}

fn ongoing(g: &Game) -> bool {
    g.outcome() == Outcome::Ongoing
}

/// The child waits for the payment of the free move I just made (folded into the move's step).
fn paying(g: &Game, me: u8) -> bool {
    ongoing(g) && g.active() == me && g.to_move() == me && g.search_paying()
}

/// The best finished line so far; with `track`, also the best finished line through each first
/// move and the lowest finished value (for `aggregate`).
#[derive(Default)]
struct Best {
    value: f64,
    leaf: Option<u32>,
    end: Option<Game>,
    track: bool,
    /// Per first move (`Lines::roots` index): the best finished value and its leaf.
    firsts: Vec<Option<(f64, u32)>>,
    /// The lowest finished value (+inf before any).
    floor: Option<f64>,
}

impl Best {
    fn note_finished(&mut self, first: u32, value: f64, leaf: u32) {
        let i = first as usize;
        if self.firsts.len() <= i {
            self.firsts.resize(i + 1, None);
        }
        if self.firsts[i].map_or(true, |(v, _)| value > v) {
            self.firsts[i] = Some((value, leaf));
        }
        self.floor = Some(self.floor.map_or(value, |f| f.min(value)));
    }
}

/// One re-deal's result for `aggregate`: its own plan (as v4 would play it), the best line through
/// each first move it found, and the lowest value of its lines.
#[derive(Default)]
struct Sample {
    /// The re-deal's own best line (as v4 would play it).
    best: Option<FirstLine>,
    /// First moves with a line, in the root's move order.
    firsts: Vec<FirstLine>,
    /// The lowest value among the lines the re-deal compared (`aggregate` gives it to a first
    /// move the re-deal has no line through).
    floor: f64,
}

#[derive(Clone)]
struct FirstLine {
    mv: Move,
    value: f64,
    plan: Vec<PlanStep>,
    /// The line is the win check's.
    from_win: bool,
}

impl Sample {
    /// Fill from a finished `search_one`. The lines compared are the finished ones (the turn
    /// passed or the game ended) and a win check's line; with none, v4's fallback set: the final
    /// beam, by score.
    #[allow(clippy::too_many_arguments)]
    fn fill(
        &mut self,
        lines: &Lines,
        best: &Best,
        frontier: &[(Game, u32, f64)],
        plan: &[PlanStep],
        value: Option<f64>,
        win: Option<(&[PlanStep], f64)>,
    ) {
        let mut firsts: Vec<Option<(f64, u32)>> = best.firsts.clone();
        let mut floor = best.floor;
        if best.leaf.is_none() {
            for &(_, leaf, score) in frontier {
                if leaf == NO_STEP {
                    continue;
                }
                let i = lines.first_of(leaf) as usize;
                if firsts.len() <= i {
                    firsts.resize(i + 1, None);
                }
                if firsts[i].map_or(true, |(v, _)| score > v) {
                    firsts[i] = Some((score, leaf));
                }
                floor = Some(floor.map_or(score, |f: f64| f.min(score)));
            }
        }
        self.firsts = firsts
            .iter()
            .enumerate()
            .filter_map(|(i, e)| e.map(|(value, leaf)| FirstLine { mv: lines.roots[i], value, plan: lines.plan(leaf), from_win: false }))
            .collect();
        let own_value = value.unwrap_or(f64::NEG_INFINITY);
        self.best = plan.first().map(|s| FirstLine { mv: s.mv, value: own_value, plan: plan.to_vec(), from_win: false });
        if let Some((line, value)) = win {
            let mv = line[0].mv;
            let won = FirstLine { mv, value, plan: line.to_vec(), from_win: true };
            match self.firsts.iter_mut().find(|f| f.mv == mv) {
                Some(f) if f.value >= value => {}
                Some(f) => *f = won.clone(),
                None => self.firsts.push(won.clone()),
            }
            floor = Some(floor.map_or(value, |f| f.min(value)));
            self.best = Some(won);
        }
        self.floor = floor.unwrap_or(f64::NEG_INFINITY);
    }

    fn value_of(&self, mv: Move) -> Option<f64> {
        self.firsts.iter().find(|f| f.mv == mv).map(|f| f.value)
    }
}

/// Choose the plan from several re-deals (`PlannerConfig::samples`).
///
/// - `Mean`: for each first move, the mean over the re-deals of the best line value reachable
///   through it. A re-deal with no line through the move (the beam pruned every line through it,
///   or the move was not offered in that copy) counts it at that re-deal's lowest line value: it
///   lost the beam's competition there, so it is taken as no better than the worst line that
///   re-deal compared. Only moves with a line in at least one re-deal compete.
/// - `Vote`: the first move of most re-deals' own best lines; ties go to the higher mean.
/// Remaining ties go to the move seen first (the first re-deal's move order).
///
/// The plan is then that of the best re-deal (highest value) whose own best line starts with the
/// chosen move; when none does (the mean can choose a move no single re-deal ranks first), the
/// best line through the move in the re-deal where that line is best. Ties go to the earlier
/// re-deal.
fn aggregate(samples: &[Sample], how: Aggregate) -> Found {
    let mut moves: Vec<Move> = Vec::new();
    for s in samples {
        for f in &s.firsts {
            if !moves.contains(&f.mv) {
                moves.push(f.mv);
            }
        }
    }
    if moves.is_empty() {
        return Found { plan: Vec::new(), value: None, line_value: None, from_win: false };
    }
    let counted: Vec<&Sample> = samples.iter().filter(|s| !s.firsts.is_empty()).collect();
    let finite = |v: f64| if v.is_nan() { f64::NEG_INFINITY } else { v };
    let means: Vec<f64> = moves
        .iter()
        .map(|&m| finite(counted.iter().map(|s| s.value_of(m).unwrap_or(s.floor)).sum::<f64>() / counted.len() as f64))
        .collect();
    let mut chosen = 0usize;
    match how {
        Aggregate::Mean => {
            for i in 1..moves.len() {
                if means[i] > means[chosen] {
                    chosen = i;
                }
            }
        }
        Aggregate::Vote => {
            let votes: Vec<usize> = moves
                .iter()
                .map(|&m| samples.iter().filter(|s| s.best.as_ref().is_some_and(|b| b.mv == m)).count())
                .collect();
            for i in 1..moves.len() {
                if votes[i] > votes[chosen] || (votes[i] == votes[chosen] && means[i] > means[chosen]) {
                    chosen = i;
                }
            }
        }
    }
    let mv = moves[chosen];
    let mut pick: Option<&FirstLine> = None;
    for s in samples {
        if let Some(b) = &s.best {
            if b.mv == mv && pick.map_or(true, |p| finite(b.value) > finite(p.value)) {
                pick = Some(b);
            }
        }
    }
    if pick.is_none() {
        for s in samples {
            if let Some(f) = s.firsts.iter().find(|f| f.mv == mv) {
                if pick.map_or(true, |p| finite(f.value) > finite(p.value)) {
                    pick = Some(f);
                }
            }
        }
    }
    match pick {
        Some(line) => Found { plan: line.plan.clone(), value: Some(means[chosen]), line_value: Some(line.value), from_win: line.from_win },
        None => Found { plan: Vec::new(), value: None, line_value: None, from_win: false },
    }
}

/// Every line of one search as a tree of steps (each child points at its parent), so a child's
/// plan is not copied: pilot.py builds `path + [(a, before)]` lists. Each step also knows the
/// first move of its line (`roots`, in the root's move order).
#[derive(Default)]
struct Lines {
    steps: Vec<Step>,
    sigs: Vec<Box<[u16]>>,
    roots: Vec<Move>,
}

#[derive(Clone, Copy)]
struct Step {
    mv: Move,
    sig: u32,
    parent: u32,
    first: u32,
}

impl Lines {
    fn sig(&mut self, s: &[u16]) -> u32 {
        self.sigs.push(s.into());
        (self.sigs.len() - 1) as u32
    }

    fn step(&mut self, mv: Move, sig: u32, parent: u32) -> u32 {
        let first = if parent == NO_STEP {
            self.roots.push(mv);
            (self.roots.len() - 1) as u32
        } else {
            self.steps[parent as usize].first
        };
        self.steps.push(Step { mv, sig, parent, first });
        (self.steps.len() - 1) as u32
    }

    /// The first move (`roots` index) of the line ending with `leaf`.
    fn first_of(&self, leaf: u32) -> u32 {
        self.steps[leaf as usize].first
    }

    /// The plan ending with `leaf`, first step first.
    fn plan(&self, mut leaf: u32) -> Vec<PlanStep> {
        let mut out = Vec::new();
        while leaf != NO_STEP {
            let s = self.steps[leaf as usize];
            out.push(PlanStep { mv: s.mv, sig: self.sigs[s.sig as usize].clone() });
            leaf = s.parent;
        }
        out.reverse();
        out
    }
}

/// The children of one beam step, cut back to the best `width` by a stable sort on the score
/// (Python `nxt.sort(key=lambda t: -t[0]); nxt[:width]`). Positions are not moved by the sort.
#[derive(Default)]
struct Beam {
    scores: Vec<f64>,
    games: Vec<Option<Game>>,
    steps: Vec<u32>,
    order: Vec<u32>,
}

impl Beam {
    fn clear(&mut self) {
        self.scores.clear();
        self.games.clear();
        self.steps.clear();
    }

    fn is_empty(&self) -> bool {
        self.scores.is_empty()
    }

    fn push(&mut self, score: f64, game: Game, step: u32) {
        self.scores.push(score);
        self.games.push(Some(game));
        self.steps.push(step);
    }

    /// The best `width` children, best first: (position, step, score).
    fn take_top(&mut self, width: usize) -> Vec<(Game, u32, f64)> {
        self.order.clear();
        self.order.extend(0..self.scores.len() as u32);
        let scores = &self.scores;
        // Stable, descending; scores are never NaN (`Pilot::value`), so this is a total order.
        self.order.sort_by(|&a, &b| {
            scores[b as usize].partial_cmp(&scores[a as usize]).unwrap_or(std::cmp::Ordering::Equal)
        });
        let n = width.min(self.order.len());
        let mut out = Vec::with_capacity(n);
        for &i in &self.order[..n] {
            let game = self.games[i as usize].take().expect("each child is taken once");
            out.push((game, self.steps[i as usize], self.scores[i as usize]));
        }
        out
    }
}

/// The positions one search has seen (Python's `seen` set of `_key` tuples). Keys are kept
/// whole, so two positions are duplicates exactly when their keys are equal.
#[derive(Default)]
struct KeySet {
    set: HashSet<Box<[u16]>, BuildHasherDefault<KeyHasher>>,
}

impl KeySet {
    /// True when `key` is new (and now seen).
    fn insert(&mut self, key: &[u16]) -> bool {
        if self.set.contains(key) {
            return false;
        }
        self.set.insert(key.into());
        true
    }
}

/// A fast hash for the position keys (word at a time, then a final mix).
#[derive(Default, Clone, Copy)]
struct KeyHasher(u64);

const MIX: u64 = 0x9e37_79b9_7f4a_7c15;

impl Hasher for KeyHasher {
    fn finish(&self) -> u64 {
        let mut x = self.0;
        x ^= x >> 33;
        x = x.wrapping_mul(0xff51_afd7_ed55_8ccd);
        x ^= x >> 33;
        x = x.wrapping_mul(0xc4ce_b9fe_1a85_ec53);
        x ^ (x >> 33)
    }

    fn write(&mut self, bytes: &[u8]) {
        let mut h = self.0;
        let mut chunks = bytes.chunks_exact(8);
        for c in &mut chunks {
            let w = u64::from_le_bytes([c[0], c[1], c[2], c[3], c[4], c[5], c[6], c[7]]);
            h = (h.rotate_left(23) ^ w).wrapping_mul(MIX);
        }
        let rest = chunks.remainder();
        if !rest.is_empty() {
            let mut buf = [0u8; 8];
            buf[..rest.len()].copy_from_slice(rest);
            h = (h.rotate_left(23) ^ u64::from_le_bytes(buf) ^ (rest.len() as u64) << 59).wrapping_mul(MIX);
        }
        self.0 = h;
    }

    fn write_usize(&mut self, i: usize) {
        self.0 = (self.0.rotate_left(23) ^ i as u64).wrapping_mul(MIX);
    }
}

/// A stand-in board score for tests and benchmarks, NOT v4's score: the lore difference, plus a
/// tenth of the difference in permanents in play and a twentieth of the difference in ink, and
/// `±WIN_VALUE` for a finished game (0 for a draw).
#[derive(Clone, Copy, Debug, Default)]
pub struct LoreBoardScorer;

impl Scorer for LoreBoardScorer {
    fn value(&self, g: &Game, me: u8) -> f64 {
        match g.outcome() {
            Outcome::Win(w) => {
                return if w == me { crate::WIN_VALUE } else { -crate::WIN_VALUE };
            }
            Outcome::Draw => return 0.0,
            Outcome::Ongoing => {}
        }
        let lore = g.lore(me) as f64 - g.lore(1 - me) as f64;
        let mut board = 0i32;
        for s in 0..lorcana_engine::MAX_SLOTS as u8 {
            match g.slot_owner(s) {
                Some(o) if o == me => board += 1,
                Some(_) => board -= 1,
                None => {}
            }
        }
        let ink = g.ink_total(me) as f64 - g.ink_total(1 - me) as f64;
        lore + 0.1 * board as f64 + 0.05 * ink
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const A: Move = Move::Quest(0);
    const B: Move = Move::Quest(1);
    const C: Move = Move::Quest(2);

    /// A plan whose second step names it (`Choose(tag)`).
    fn plan(first: Move, tag: u16) -> Vec<PlanStep> {
        vec![PlanStep { mv: first, sig: Box::new([]) }, PlanStep { mv: Move::Choose(tag), sig: Box::new([]) }]
    }

    /// A re-deal with lines through `firsts` (move, value, tag); its own best is the best of them.
    fn sample(firsts: &[(Move, f64, u16)], floor: f64) -> Sample {
        let lines: Vec<FirstLine> =
            firsts.iter().map(|&(mv, value, tag)| FirstLine { mv, value, plan: plan(mv, tag), from_win: false }).collect();
        let mut best: Option<FirstLine> = None;
        for f in &lines {
            if best.as_ref().map_or(true, |b| f.value > b.value) {
                best = Some(f.clone());
            }
        }
        Sample { best, firsts: lines, floor }
    }

    fn tag(plan: &[PlanStep]) -> (Move, Move) {
        (plan[0].mv, plan[1].mv)
    }

    fn plan_of(samples: &[Sample], how: Aggregate) -> Vec<PlanStep> {
        aggregate(samples, how).plan
    }

    #[test]
    fn mean_counts_a_pruned_move_at_its_samples_lowest_line() {
        let pruned_low = [sample(&[(A, 1.0, 1), (B, 3.0, 2)], -10.0), sample(&[(A, 1.0, 3), (B, 3.0, 4)], -10.0), sample(&[(A, 1.0, 5)], -10.0)];
        // B: (3 + 3 - 10) / 3 < A: 1.
        assert_eq!(tag(&plan_of(&pruned_low, Aggregate::Mean)).0, A);
        let pruned_high = [sample(&[(A, 1.0, 1), (B, 3.0, 2)], -10.0), sample(&[(A, 1.0, 3), (B, 3.0, 4)], -10.0), sample(&[(A, 1.0, 5)], 0.5)];
        // B: (3 + 3 + 0.5) / 3 > A: 1.
        assert_eq!(tag(&plan_of(&pruned_high, Aggregate::Mean)).0, B);
    }

    #[test]
    fn vote_takes_the_first_move_most_samples_rank_best() {
        let s = [sample(&[(A, 1.0, 1), (B, 3.0, 2)], 0.0), sample(&[(A, 1.0, 3), (B, 3.0, 4)], 0.0), sample(&[(A, 5.0, 5), (B, 0.0, 6)], 0.0)];
        // Votes: B 2, A 1. Means: A 7/3 > B 2, so the mean picks A.
        assert_eq!(tag(&plan_of(&s, Aggregate::Vote)), (B, Move::Choose(2)), "the better of the two samples ranking B first, the earlier on a tie");
        assert_eq!(tag(&plan_of(&s, Aggregate::Mean)), (A, Move::Choose(5)), "the sample whose own best line starts with A");
    }

    #[test]
    fn a_tied_vote_goes_to_the_higher_mean() {
        let s = [sample(&[(A, 2.0, 1), (B, 1.0, 2)], 0.0), sample(&[(A, 1.5, 3), (B, 4.0, 4)], 0.0)];
        // One vote each; means: A 1.75, B 2.5.
        assert_eq!(tag(&plan_of(&s, Aggregate::Vote)), (B, Move::Choose(4)));
        let even = [sample(&[(A, 2.0, 1), (B, 1.0, 2)], 0.0), sample(&[(A, 1.0, 3), (B, 2.0, 4)], 0.0)];
        // Votes and means tie: the move seen first.
        assert_eq!(tag(&plan_of(&even, Aggregate::Vote)), (A, Move::Choose(1)));
        assert_eq!(tag(&plan_of(&even, Aggregate::Mean)), (A, Move::Choose(1)));
    }

    #[test]
    fn a_mean_choice_no_sample_ranks_first_follows_its_best_line() {
        // A is every sample's second choice: B and C each win one sample and are pruned in the other.
        let s = [sample(&[(B, 10.0, 1), (A, 4.0, 2)], -10.0), sample(&[(C, 10.0, 3), (A, 4.5, 4)], -10.0)];
        // Means: B 0, A 4.25, C 0. No sample's own best starts with A: the best line through A.
        assert_eq!(tag(&plan_of(&s, Aggregate::Mean)), (A, Move::Choose(4)));
        // Its value is the aggregated one; the line's own value is that sample's.
        let found = aggregate(&s, Aggregate::Mean);
        assert_eq!((found.value, found.line_value, found.from_win), (Some(4.25), Some(4.5), false));
        // The vote: B and C have one vote each and equal means, so B (seen first), valued at its mean.
        let voted = aggregate(&s, Aggregate::Vote);
        assert_eq!((voted.plan[0].mv, voted.value, voted.line_value), (B, Some(0.0), Some(10.0)));
    }

    #[test]
    fn no_lines_no_plan() {
        assert!(aggregate(&[Sample::default(), Sample::default()], Aggregate::Mean).plan.is_empty());
        let only_second = [Sample::default(), sample(&[(A, 1.0, 7)], 0.0)];
        assert_eq!(tag(&plan_of(&only_second, Aggregate::Vote)), (A, Move::Choose(7)), "a sample without lines is not counted");
    }
}
