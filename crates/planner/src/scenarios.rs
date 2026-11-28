//! Paired scenarios: the measuring instrument for CardNet's milestone, "a running CardNet pilot that demonstrably uses
//! previously missing information" (docs/CARDNET.md 5 and 6), and for Alex's requirement "show the bot learning when
//! an interaction helps, when to prepare it, and when to abandon it". Alex, Nov 23, 2026: "If strategically different
//! situations look identical to the learned evaluator, it cannot learn to evaluate them differently."
//!
//! A scenario is a PAIR of legal positions, A and B, identical except for one fact that should change the right
//! decision, two sets of the mover's moves, X and Y (the same moves, by identity, in both positions), and the side on
//! which X should be preferred (`Scenario::x_side`). A pilot moves in the expected direction on a pair when its
//! preference for X over Y (its policy's mass on X less its mass on Y) is higher on the X side than on the other; its
//! decision does when it chooses a move of X more often on the X side than on the other (`harness`). A `flip` pair is
//! built so that Y is the better choice on the other side; a shift pair only so that X's advantage is smaller there.
//!
//! # Rules data only
//!
//! Every family is generated from the rules data: the card token table (crates/planner/data/card-tokens.json, every
//! leaf of every compiled card program, the same programs as data/executable.min.json) and the engine's card database.
//! A generator lists every Core card whose program matches a structural pattern (for example "an ability triggered by
//! this character questing", "a condition counting characters in play", "an operation whose selector needs a damaged
//! character"), builds a pair for each with partner cards found the same way (a stat twin without abilities, a
//! defender the attacker banishes, a base with the Shift card's name), checks with the engine that the fact changes
//! what the card does there, and keeps a bounded random sample with a fixed seed. No tournament deck, meta line or
//! popularity is read (the lab's AGENTS.md). A famous meta line (Don Karnage - Debonair Pirate shifted onto Don
//! Karnage - Khan's Courier, then Prince Phillip - Vanquisher of Foes) is in a separate, clearly labelled held-out list
//! (`families::held_out`): reported only, never for training or selection.
//!
//! # Families (`Family`; each generator's notes in families.rs give the exact pattern)
//!
//! * `counted`: an ability conditioned on a count (characters in play by a printed property or a state, cards of a kind
//!   in the discard, events this turn). A is one short of the threshold, B at it. Use: X plays the card (on-play
//!   ability), Y a plain alternative, X preferred more in B. Cross: the card is in play (continuous ability); X plays a
//!   counted character, Y its stat twin outside the count, X preferred more in A, where it crosses the threshold.
//! * `copy`: two characters with the same stats, one carrying an ability triggered by its own quest or challenge, or
//!   an activated ability with an exert cost; A and B swap which copy carries it. X uses the carrier as its ability
//!   wants (a flip).
//! * `state`: a card that needs a state and a card that creates it. Help: the payoff (a selector on damaged characters)
//!   has a target in A, not in B; or a card that exerts an opposing character, with an attacker able to challenge it
//!   in A, not in B. Prepare: the creator (damage) now, with the payoff in hand in A, not in B.
//! * `discount`: a "next character costs N less this turn" (from a payment_modifier program) pending in A, not in B; X
//!   plays the card it makes affordable (a flip: X can't be played in B).
//! * `known_hand`: the mover saw a character with Rush returned to the opponent's hand (the engine's knowledge record,
//!   docs/KNOWLEDGE.md) in A; in B the same card reached that hand unseen. X quests with a character it would banish,
//!   preferred less in A.
//! * `shift`: the mover holds a Shift card whose base is in play (A) or another card (B); X trades the base away in a
//!   challenge, preferred less in A.
//!
//! The positions are built with the engine's own position loader (`Game::from_visible`) and test hooks
//! (`test_spawn`, `test_damage`, `load_history_event`, `load_reduction`), and, where a fact must come from play (the
//! knowledge family), with real moves. The bin balances each pair (`harness::balance`) and keeps it only if the
//! reference search agrees with the constructed direction (`harness::reference`).
//!
//! The champion and any later pilot (CardNet) are run through `harness::Pilot`.
use std::collections::HashMap;
use std::sync::Arc;

use lorcana_engine::choice::{CTX_TARGET_HARM, CTX_TARGET_HELP};
use lorcana_engine::{CType, CardDb, Game, How, Move, Outcome, Rng, SeenPlayer, MAX_SLOTS};
use serde_json::{json, Value};

use crate::cardnet::tokens::CardTokens;

pub mod combos;
pub mod families;
pub mod harness;

const CORE_POOL: &str = include_str!("../../../data/core_pool.txt");

// ------------------------------------------------------------------ cards, from the rules data
/// One Core card as the rules data describe it: its engine card index, its token table header and ability bags
/// (docs/CARDNET.md 1), and its printed numbers from the engine's card database.
#[derive(Clone, Debug)]
pub struct CardFacts {
    pub id: u16,
    pub label: String,
    pub header: Vec<String>,
    pub abilities: Vec<Vec<String>>,
    pub ctype: CType,
    pub cost: u8,
    pub strength: i8,
    pub willpower: i8,
    pub lore: i8,
    pub inkable: bool,
    /// Header keyword tokens (`kw=Evasive`, `kw:Shift=4`, ...), sorted.
    pub keywords: Vec<String>,
}

impl CardFacts {
    /// The header's values for `key` (`class`, `name`, `color`, `shift_name`, ...).
    pub fn header_values(&self, key: &str) -> Vec<&str> {
        self.header.iter().filter_map(|t| t.strip_prefix(key).and_then(|r| r.strip_prefix('='))).collect()
    }

    pub fn has_keyword(&self, kw: &str) -> bool {
        self.keywords.iter().any(|k| k == &format!("kw={kw}"))
    }

    /// The value of a keyword with a number (`kw:Shift=4` -> 4).
    pub fn keyword_value(&self, kw: &str) -> Option<i32> {
        let p = format!("kw:{kw}=");
        self.keywords.iter().find_map(|k| k.strip_prefix(&p).and_then(|v| v.parse().ok()))
    }

    /// No ability bag: nothing but its header (keywords allowed).
    pub fn is_plain(&self) -> bool {
        self.abilities.is_empty()
    }

    /// No ability and no keyword.
    pub fn is_vanilla(&self) -> bool {
        self.abilities.is_empty() && self.keywords.is_empty()
    }

    pub fn is_character(&self) -> bool {
        self.ctype == CType::Character
    }

    /// Strength, willpower, lore and keywords: what a stat twin must share.
    pub fn stat_line(&self) -> (i8, i8, i8, Vec<String>) {
        (self.strength, self.willpower, self.lore, self.keywords.clone())
    }
}

/// A token bag's first value for `key` (`key=value`).
pub fn tok<'a>(bag: &'a [String], key: &str) -> Option<&'a str> {
    bag.iter().find_map(|t| t.strip_prefix(key).and_then(|r| r.strip_prefix('=')))
}

/// Every value of `key` in a token bag.
pub fn toks<'a>(bag: &'a [String], key: &str) -> Vec<&'a str> {
    bag.iter().filter_map(|t| t.strip_prefix(key).and_then(|r| r.strip_prefix('='))).collect()
}

pub fn has_tok(bag: &[String], t: &str) -> bool {
    bag.iter().any(|x| x == t)
}

/// The Core cards the engine implements, read from the rules data (data/core_pool.txt, the engine's card database
/// and the card token table), in card index order.
pub struct Catalog {
    pub db: Arc<CardDb>,
    pub cards: Vec<CardFacts>,
    index: HashMap<u16, usize>,
}

impl Catalog {
    pub fn new(db: Arc<CardDb>, tokens: &CardTokens) -> Catalog {
        let rows: HashMap<&str, usize> = tokens.labels.iter().enumerate().map(|(i, l)| (l.as_str(), i)).collect();
        let mut ids: Vec<u16> = CORE_POOL.lines().map(str::trim).filter(|l| !l.is_empty()).filter_map(|n| db.get(n)).collect();
        ids.sort_unstable();
        ids.dedup();
        let mut cards = Vec::new();
        for id in ids {
            let def = &db.cards[id as usize];
            if !def.implemented {
                continue;
            }
            let Some(&row) = rows.get(def.full_name.as_str()) else { continue };
            let words = |list: &[u32]| -> Vec<String> { list.iter().map(|&t| tokens.vocabulary[t as usize].clone()).collect() };
            let header = words(&tokens.header[row]);
            let abilities: Vec<Vec<String>> = tokens.abilities[row].iter().map(|a| words(a)).collect();
            let mut keywords: Vec<String> = header.iter().filter(|t| t.starts_with("kw")).cloned().collect();
            keywords.sort();
            cards.push(CardFacts {
                id,
                label: def.full_name.clone(),
                inkable: header.iter().any(|t| t == "inkable=true"),
                header,
                abilities,
                ctype: def.ctype,
                cost: def.cost,
                strength: def.strength,
                willpower: def.willpower,
                lore: def.lore,
                keywords,
            });
        }
        let index = cards.iter().enumerate().map(|(i, c)| (c.id, i)).collect();
        Catalog { db, cards, index }
    }

    pub fn get(&self, id: u16) -> &CardFacts {
        &self.cards[self.index[&id]]
    }

    pub fn by_name(&self, name: &str) -> Option<&CardFacts> {
        self.db.get(name).and_then(|id| self.index.get(&id)).map(|&i| &self.cards[i])
    }

    pub fn name(&self, id: u16) -> String {
        self.db.cards[id as usize].full_name.clone()
    }

    /// Characters with no ability and no keyword, inkable, whose cost is in `lo..=hi`, in card index order.
    pub fn vanilla_characters(&self, lo: u8, hi: u8) -> Vec<u16> {
        self.cards.iter().filter(|c| c.is_character() && c.is_vanilla() && c.inkable && (lo..=hi).contains(&c.cost)).map(|c| c.id).collect()
    }

    /// Plain characters (no ability bag; keywords allowed) sharing `c`'s strength, willpower, lore and keywords,
    /// other than `c`, the same cost first, then in card index order.
    pub fn stat_twins(&self, c: &CardFacts) -> Vec<u16> {
        let line = c.stat_line();
        let mut v: Vec<&CardFacts> =
            self.cards.iter().filter(|p| p.id != c.id && p.is_character() && p.is_plain() && p.stat_line() == line).collect();
        v.sort_by_key(|p| (p.cost != c.cost, p.id));
        v.into_iter().map(|p| p.id).collect()
    }

    /// Characters sharing `c`'s strength, willpower, lore and keywords whose abilities, if any, all trigger only as
    /// they are played (`trigger=played`: inert once in play), other than `c`: plain ones first, then the same cost,
    /// then in card index order.
    pub fn inert_twins(&self, c: &CardFacts) -> Vec<u16> {
        let line = c.stat_line();
        let mut v: Vec<&CardFacts> = self
            .cards
            .iter()
            .filter(|p| p.id != c.id && p.is_character() && p.stat_line() == line && p.abilities.iter().all(|a| has_tok(a, "trigger=played")))
            .collect();
        v.sort_by_key(|p| (!p.is_plain(), p.cost != c.cost, p.id));
        v.into_iter().map(|p| p.id).collect()
    }
}

// ------------------------------------------------------------------ positions
/// A permanent to put in play.
#[derive(Clone, Debug, Default)]
pub struct PermSpec {
    pub card: u16,
    pub exerted: bool,
    pub damage: u8,
    /// Played this turn (a character can't quest or challenge yet).
    pub drying: bool,
}

impl PermSpec {
    pub fn ready(card: u16) -> PermSpec {
        PermSpec { card, ..PermSpec::default() }
    }

    pub fn exerted(card: u16) -> PermSpec {
        PermSpec { card, exerted: true, ..PermSpec::default() }
    }
}

/// One seat of a position.
#[derive(Clone, Debug, Default)]
pub struct SeatSpec {
    pub lore: i16,
    /// Inkwell size, and how much of it is ready.
    pub ink: u8,
    pub ready: u8,
    /// The seat already put a card into its inkwell this turn.
    pub inked: bool,
    pub hand: Vec<u16>,
    pub discard: Vec<u16>,
    pub board: Vec<PermSpec>,
    /// The seat's other cards: its deck and its inkwell, dealt by the engine's position loader from the spec's seed.
    /// Keep its card ids apart from the hand's and the discard's: the loader removes the listed cards from the
    /// decklist one by one, and with no shared id two positions whose hands and discards differ only in which card
    /// they hold deal identical decks and inkwells.
    pub pool: Vec<u16>,
}

/// A row of this turn's history (`Game::load_history_event`): the event, its player, the permanent it names (seat and
/// index into that seat's `board`) and its card.
#[derive(Clone, Debug)]
pub struct HistSpec {
    pub event: &'static str,
    pub player: u8,
    pub perm: Option<(u8, usize)>,
    pub card: Option<u16>,
}

/// A discount on `player`'s next play this turn (`Game::load_reduction`): `amount` off any card of `matching`.
#[derive(Clone, Debug)]
pub struct DiscountSpec {
    pub player: u8,
    pub amount: u8,
    pub matching: Vec<u16>,
}

/// A position: two seats, the referee's turn number (every player's turn counts), who went first, who is to move.
#[derive(Clone, Debug)]
pub struct Spec {
    pub seats: [SeatSpec; 2],
    pub turn: u16,
    pub first: u8,
    pub active: u8,
    pub seed: u64,
    pub history: Vec<HistSpec>,
    pub discount: Option<DiscountSpec>,
}

/// A built position and the slot of each seat's `board` entries.
pub struct Built {
    pub game: Game,
    pub slots: [Vec<u8>; 2],
}

/// Builds `spec` with the engine's position loader (`Game::from_visible`: the hands and discards as listed, each
/// seat's inkwell and deck dealt from its pool), the test hooks for the permanents (`test_spawn`, `test_damage`), and
/// the loaders for this turn's history and a pending discount. The knowledge record starts empty: no player has seen
/// a hidden card.
pub fn build(db: &Arc<CardDb>, spec: &Spec) -> Result<Built, String> {
    build_with(db, spec, true)
}

/// `build` for a pair whose positions differ in which copy of a card is in hand (combos.rs `dig`: four copies of a piece
/// in the decklist, one of them in hand on one side): a pool may hold copies of a card the hand or the discard holds. The
/// loader takes the listed copies out of the decklist one by one, so the pool is exactly the deck and the inkwell dealt.
pub fn build_shared(db: &Arc<CardDb>, spec: &Spec) -> Result<Built, String> {
    build_with(db, spec, false)
}

// inlined into `build` and `build_shared`, so a position's build goes no deeper than before (debug builds' stacks)
#[inline(always)]
fn build_with(db: &Arc<CardDb>, spec: &Spec, apart: bool) -> Result<Built, String> {
    for (s, st) in spec.seats.iter().enumerate() {
        if usize::from(st.ink) > st.pool.len() {
            return Err(format!("seat {s}: an inkwell of {} from a pool of {}", st.ink, st.pool.len()));
        }
        if st.ready > st.ink {
            return Err(format!("seat {s}: {} ready ink of {}", st.ready, st.ink));
        }
        let known: Vec<u16> = st.hand.iter().chain(&st.discard).copied().collect();
        if let Some(c) = st.pool.iter().find(|c| apart && known.contains(c)) {
            return Err(format!("seat {s}: card {c} is both in the pool and in a listed zone"));
        }
    }
    let decklists = [0usize, 1].map(|s| {
        let st = &spec.seats[s];
        let mut pool = st.pool.clone();
        pool.sort_unstable();
        let mut v: Vec<u16> = st.hand.iter().chain(&st.discard).copied().collect();
        v.extend(pool);
        v
    });
    let seats = [0usize, 1].map(|s| {
        let st = &spec.seats[s];
        SeenPlayer {
            lore: st.lore,
            ink: st.ink,
            ready_ink: st.ready,
            ink_drops: 0,
            inked_this_turn: u8::from(st.inked),
            hand: st.hand.clone(),
            hand_hidden: false,
            hand_size: st.hand.len() as u8,
            deck_size: (st.pool.len() - usize::from(st.ink)) as u8,
            discard: st.discard.clone(),
            board: Vec::new(),
            public_top: None,
        }
    });
    let (mut game, _) = Game::from_visible(db.clone(), spec.active, spec.first, spec.active, spec.turn, decklists, seats, spec.seed)?;
    let mut slots: [Vec<u8>; 2] = [Vec::new(), Vec::new()];
    for seat in 0..2u8 {
        for p in &spec.seats[seat as usize].board {
            let slot = game.test_spawn(seat, p.card, p.exerted, p.drying).ok_or("the board is full")?;
            if p.damage > 0 {
                game.test_damage(slot, p.damage);
            }
            slots[seat as usize].push(slot);
        }
    }
    for h in &spec.history {
        let slot = h.perm.map(|(s, i)| slots[s as usize][i]);
        if !game.load_history_event(h.event, h.player, slot, h.card) {
            return Err(format!("history row {} was refused", h.event));
        }
    }
    if let Some(d) = &spec.discount {
        let mut universe: Vec<u16> = Vec::new();
        for st in &spec.seats {
            universe.extend(st.hand.iter().chain(&st.discard).chain(&st.pool));
            universe.extend(st.board.iter().map(|p| p.card));
        }
        universe.extend(&d.matching);
        universe.sort_unstable();
        universe.dedup();
        if !game.load_reduction(d.player, d.amount, false, &d.matching, &universe) {
            return Err("no catalog filter takes exactly the discount's cards".into());
        }
    }
    Ok(Built { game, slots })
}

// ------------------------------------------------------------------ reading and playing positions
pub fn legal(g: &Game) -> Vec<Move> {
    g.legal().as_slice().to_vec()
}

/// The index of `card` in `seat`'s hand.
pub fn hand_index(g: &Game, seat: u8, card: u16) -> Option<u8> {
    g.encode_hand(seat).iter().position(|&c| c == card).map(|i| i as u8)
}

/// Casting `card` from the mover's hand, if that is legal now.
pub fn cast_move(g: &Game, card: u16) -> Option<Move> {
    let me = g.to_move();
    let h = hand_index(g, me, card)?;
    let m = Move::Play { hand: h, how: How::Cast { exerted: false } };
    legal(g).contains(&m).then_some(m)
}

/// Shifting hand card `card` onto `slot`, if that is legal now.
pub fn shift_move(g: &Game, card: u16, slot: u8) -> Option<Move> {
    let me = g.to_move();
    let h = hand_index(g, me, card)?;
    legal(g).into_iter().find(|m| matches!(m, Move::Play { hand, how: How::Shift { onto, exerted: false } } if *hand == h && *onto == slot))
}

/// Answers the decisions after a move with a fixed rule, until the mover may make a free move again, the turn
/// passes, or the game ends (at most `limit` answers): the mover says yes to a "may", targets an opposing permanent
/// for a harmful effect and its own for a helpful one, and otherwise takes the first move; the other player takes its
/// first move. For the generators' engine checks only (does this move do something here?), never for a pilot.
pub fn settle(g: &mut Game, me: u8, limit: usize) {
    for _ in 0..limit {
        if g.outcome() != Outcome::Ongoing || g.is_settled() {
            return;
        }
        let ms = legal(g);
        if ms.is_empty() {
            return;
        }
        let mover = g.to_move();
        let pick = if mover == me {
            let ctx = g.choice_context();
            let targets = g.choice_targets(me, &ms);
            let owner = |i: usize| targets[i].state.map(|s| s.owner).or(targets[i].pick.map(|p| p.owner));
            let want = match ctx {
                CTX_TARGET_HARM => Some(1 - me),
                CTX_TARGET_HELP => Some(me),
                _ => None,
            };
            want.and_then(|w| (0..ms.len()).find(|&i| owner(i) == Some(w)))
                .or_else(|| ms.iter().position(|m| *m == Move::Choose(1)))
                .or_else(|| ms.iter().position(|m| matches!(m, Move::Choose(_))))
                .unwrap_or(0)
        } else {
            0
        };
        g.apply(ms[pick]);
    }
}

/// Plays `m` and settles (`settle`) on a copy.
pub fn after(g: &Game, m: Move) -> Game {
    let me = g.to_move();
    let mut c = g.clone();
    c.set_know_tracking(false);
    c.apply(m);
    settle(&mut c, me, 60);
    c
}

/// Public counters of a position from `me`'s side, for the generators' "does this move do something here" checks:
/// lore, hand, deck and discard sizes (both), inkwell, ready ink and ink drops (me), characters, exerted characters
/// and damage on characters (both), items and locations (both), and cards under permanents.
pub fn counters(g: &Game, me: u8) -> Vec<i32> {
    let opp = 1 - me;
    let (lm, im, rm, hm, dm, xm, _) = g.encode_player(me);
    let (lo, _, _, ho, dop, xo, _) = g.encode_player(opp);
    let mut v = vec![i32::from(lm), i32::from(lo), i32::from(hm), i32::from(ho), i32::from(dm), i32::from(dop), i32::from(xm), i32::from(xo),
                     i32::from(im), i32::from(rm), i32::from(g.ink_drops(me))];
    let mut board = [0i32; 9];
    for s in 0..MAX_SLOTS as u8 {
        let Some(owner) = g.slot_owner(s) else { continue };
        let side = usize::from(owner != me);
        let (card, ready, _dry, damage, _at, _seq) = g.encode_perm(s);
        match g.db.cards[card as usize].ctype {
            CType::Character => {
                board[side] += 1;
                board[2 + side] += i32::from(!ready);
                board[4 + side] += i32::from(damage);
            }
            _ => board[6 + side] += 1,
        }
        board[8] += i32::from(g.encode_under(s).0);
    }
    v.extend(board);
    v
}

/// What playing `m` changes in the public counters (`counters` after the move and `settle`, less before).
pub fn effect_of(g: &Game, m: Move) -> Vec<i32> {
    let me = g.to_move();
    let before = counters(g, me);
    let a = after(g, m);
    counters(&a, me).iter().zip(&before).map(|(x, y)| x - y).collect()
}

/// The slot holding `card` for `seat`, the first one.
pub fn slot_of(g: &Game, seat: u8, card: u16) -> Option<u8> {
    (0..MAX_SLOTS as u8).find(|&s| g.slot_owner(s) == Some(seat) && g.encode_perm(s).0 == card)
}

/// The position as `me` sees it, as text: `summary` with both decks and inkwells and the other player's hand as counts.
pub fn public_text(g: &Game, me: u8) -> String {
    let mut s = g.summary();
    for p in 0..2 {
        let pl = &mut s["players"][p];
        let zones: &[&str] = if p == usize::from(me & 1) { &["deck", "inkwell"] } else { &["deck", "inkwell", "hand"] };
        for zone in zones {
            let n = pl[*zone].as_array().map_or(0, |a| a.len());
            pl[*zone] = json!(n);
        }
    }
    s.to_string()
}

// ------------------------------------------------------------------ scenarios
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum Family {
    Counted,
    Copy,
    State,
    Discount,
    KnownHand,
    Shift,
}

impl Family {
    pub const ALL: [Family; 6] = [Family::Counted, Family::Copy, Family::State, Family::Discount, Family::KnownHand, Family::Shift];

    pub fn name(&self) -> &'static str {
        match self {
            Family::Counted => "counted",
            Family::Copy => "copy",
            Family::State => "state",
            Family::Discount => "discount",
            Family::KnownHand => "known_hand",
            Family::Shift => "shift",
        }
    }

    pub fn parse(s: &str) -> Option<Family> {
        Family::ALL.iter().copied().find(|f| f.name() == s)
    }
}

/// How the reference search (`harness::reference`) sees hidden cards for a scenario.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RefSight {
    /// The engine's oracle: no re-deal, every card where it really is (a diagnostic, never a pilot).
    Oracle,
    /// The knowledge re-deal (`Game::redeal_known`), averaged over re-deals: for a pair whose positions hold the same
    /// cards everywhere and differ only in what the mover knows, the oracle would see two identical positions.
    Known,
}

/// A paired scenario (module notes).
#[derive(Clone)]
pub struct Scenario {
    pub id: String,
    pub family: Family,
    /// Which construction of the family made it (for example "use/board", "quest_trigger", "help", "prepare").
    pub recipe: String,
    /// A famous meta line: reported only, never used for training or selection.
    pub held_out: bool,
    /// The cards the generator found, by role.
    pub cards: Vec<(String, String)>,
    /// The one fact that differs between A and B, in words.
    pub fact: String,
    /// The expected direction, in words.
    pub expect: String,
    /// The seat to move in both positions.
    pub me: u8,
    pub a: Game,
    pub b: Game,
    /// The relevant moves (the same moves, by identity, in both positions; a move illegal in one counts as never
    /// chosen there).
    pub x: Vec<Move>,
    pub y: Vec<Move>,
    /// The side on which X should be preferred: 0 = A, 1 = B.
    pub x_side: usize,
    /// By construction Y is the better choice on the other side (a flip), not merely X's advantage gone (a shift).
    pub flip: bool,
    pub sight: RefSight,
    /// A combination scenario (combos.rs, docs/CARDNET.md 9.7 interface 4): its combination, kind, mechanism keys and
    /// cards. Its family is then the combination (`family_name`), `recipe` the kind; `family` stays `Family::State`.
    /// None for the families' pairs.
    pub combo: Option<combos::ComboTag>,
}

impl Scenario {
    /// The family as reported: the combination's key for a combination scenario, else the family's name.
    pub fn family_name(&self) -> String {
        match &self.combo {
            Some(t) => t.key.clone(),
            None => self.family.name().to_string(),
        }
    }

    pub fn side(&self, k: usize) -> &Game {
        if k == 0 {
            &self.a
        } else {
            &self.b
        }
    }

    pub fn describe_moves(&self, k: usize, set: &[Move]) -> Vec<String> {
        let g = self.side(k);
        let ok = legal(g);
        set.iter().map(|m| if ok.contains(m) { g.describe(*m) } else { format!("({}: not legal)", g.describe(*m)) }).collect()
    }

    /// The scenario's description, without the positions (with its `combo` tag when it has one).
    pub fn to_json(&self) -> Value {
        let mut j = json!({
            "id": self.id, "family": self.family_name(), "recipe": self.recipe, "held_out": self.held_out,
            "cards": self.cards.iter().map(|(r, c)| json!({"role": r, "card": c})).collect::<Vec<_>>(),
            "fact": self.fact, "expect": self.expect, "me": self.me,
            "x_side": (["A", "B"][self.x_side]), "flip": self.flip,
            "x": {"A": self.describe_moves(0, &self.x), "B": self.describe_moves(1, &self.x)},
            "y": {"A": self.describe_moves(0, &self.y), "B": self.describe_moves(1, &self.y)},
            "reference_sight": match self.sight { RefSight::Oracle => "oracle", RefSight::Known => "known" },
            "seen_a": public_text(&self.a, self.me), "seen_b": public_text(&self.b, self.me),
        });
        if let Some(t) = &self.combo {
            j["combo"] = t.to_json();
        }
        j
    }
}

/// What a generator found: how many cards matched its pattern, how many pairs it built, why the others failed.
#[derive(Clone, Debug, Default)]
pub struct GenStats {
    pub matched: usize,
    pub built: usize,
    pub sampled: usize,
    pub rejected: std::collections::BTreeMap<String, usize>,
    /// Up to five cards per reason.
    pub examples: std::collections::BTreeMap<String, Vec<String>>,
}

impl GenStats {
    pub fn reject(&mut self, why: &str, card: &str) {
        *self.rejected.entry(why.to_string()).or_default() += 1;
        let e = self.examples.entry(why.to_string()).or_default();
        if e.len() < 5 {
            e.push(card.to_string());
        }
    }

    pub fn to_json(&self) -> Value {
        json!({"matched": self.matched, "built": self.built, "sampled": self.sampled, "rejected": self.rejected, "examples": self.examples})
    }
}

/// Every family's scenarios (at most `max_per_family` each, a random sample with `seed` when more were built), and the
/// held-out list.
pub fn generate(cat: &Catalog, families: &[Family], max_per_family: usize, seed: u64) -> (Vec<Scenario>, Vec<(Family, GenStats)>) {
    let mut out = Vec::new();
    let mut stats = Vec::new();
    for &f in families {
        let mut rng = Rng::new(seed ^ fnv(f.name()));
        let mut st = GenStats::default();
        let mut all = families::generate_family(cat, f, &mut rng, &mut st);
        st.built = all.len();
        if all.len() > max_per_family {
            rng.shuffle(&mut all);
            all.truncate(max_per_family);
            all.sort_by(|a, b| a.id.cmp(&b.id));
        }
        st.sampled = all.len();
        out.extend(all);
        stats.push((f, st));
    }
    (out, stats)
}

/// FNV-1a of a string (stable seeds per family and per scenario).
pub fn fnv(s: &str) -> u64 {
    let mut h: u64 = 0xcbf2_9ce4_8422_2325;
    for b in s.bytes() {
        h ^= u64::from(b);
        h = h.wrapping_mul(0x0100_0000_01b3);
    }
    h
}
